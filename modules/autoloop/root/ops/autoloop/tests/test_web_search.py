"""search_broker web-search 单测（替身 runner，不联网）：python -m unittest discover -s ops/autoloop/tests"""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True

import search_broker  # noqa: E402

CRASH = 0xC0000409
ASSERT_MSG = 'Assertion failed: !(handle->flags & UV_HANDLE_CLOSING), file src\\win\\async.c, line 94'
RESULT = '关键词：ribbon dynamics\n1. **A**\n   URL: https://example.org/a\n2. **B**\n   URL: https://example.org/b\n'


class FakeRunner:
    def __init__(self, returncode=0, stdout='', stderr=''):
        self.rc, self.out, self.err = returncode, stdout, stderr
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        return SimpleNamespace(returncode=self.rc, stdout=self.out, stderr=self.err)


def ok_line(action='search', result=RESULT):
    return json.dumps({'ok': True, 'action': action, 'result': result, 'ms': 5}, ensure_ascii=False) + '\n'


class WebSearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        cfg = {'modules': {'autoloop': {'config': {'search_broker': {
            'mode': 'readonly_api', 'approved_by': 'test', 'cli': 'X:/fake/firecrawl-cli.mjs'}}}}}
        (self.tmp / 'project.json').write_text(json.dumps(cfg), encoding='utf-8')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def search(self, runner, query='ribbon dynamics', limit=2):
        return search_broker.web_call(self.tmp, 'search', {'query': query, 'limit': limit}, runner=runner, sleep=lambda s: None)

    def log(self):
        return [json.loads(x) for x in (self.tmp / 'auto' / 'search_log.jsonl').read_text(encoding='utf-8').splitlines()]

    def test_command_and_params(self):
        r = FakeRunner(stdout=ok_line())
        out = self.search(r, query='  ribbon dynamics ', limit=99)
        cmd, kw = r.calls[0]
        self.assertEqual(cmd[:4], ['node', 'X:/fake/firecrawl-cli.mjs', 'search', '--json'])
        self.assertEqual(json.loads(cmd[4]), {'query': 'ribbon dynamics', 'limit': 10})
        self.assertIs(kw['shell'], False)
        self.assertEqual(kw['encoding'], 'utf-8')
        self.assertTrue(out['ok'])
        self.assertEqual(out['hits'], 2)
        self.assertNotIn('exit_note', out)
        self.assertTrue(Path(out['raw_path']).is_file())
        e = self.log()[-1]
        self.assertEqual((e['action'], e['query'], e['ok'], e['hits']), ('search', 'ribbon dynamics', True, 2))

    def test_chinese_query_json(self):
        r = FakeRunner(stdout=ok_line())
        self.search(r, query='缆绳 动力学', limit=2)
        self.assertEqual(json.loads(r.calls[0][0][4])['query'], '缆绳 动力学')
        self.assertIn('缆绳', r.calls[0][0][4])  # ensure_ascii=False，不转义

    def test_nonzero_exit_is_failure(self):
        r = FakeRunner(returncode=1, stdout='', stderr='boom')
        out = self.search(r)
        self.assertFalse(out['ok'])
        self.assertEqual(out['code'], 'exit_1')
        self.assertEqual(out['raw_path'], '')
        e = self.log()[-1]
        self.assertFalse(e['ok'])
        self.assertEqual(e['hits'], 0)

    def test_crash_without_output_is_failure(self):
        out = self.search(FakeRunner(returncode=CRASH, stdout='', stderr=ASSERT_MSG))
        self.assertFalse(out['ok'])
        self.assertEqual(out['code'], f'exit_{CRASH}')
        self.assertFalse(self.log()[-1]['ok'])

    def test_crash_with_failed_payload_is_failure(self):
        line = json.dumps({'ok': False, 'code': 'upstream', 'message': 'x'}) + '\n'
        out = self.search(FakeRunner(returncode=CRASH, stdout=line, stderr=ASSERT_MSG))
        self.assertFalse(out['ok'])
        self.assertEqual(out['code'], 'upstream')

    def test_crash_other_stderr_is_failure(self):
        out = self.search(FakeRunner(returncode=CRASH, stdout=ok_line(), stderr='some other fatal error'))
        self.assertFalse(out['ok'])

    def test_crash_wrong_action_is_failure(self):
        out = self.search(FakeRunner(returncode=CRASH, stdout=ok_line(action='scrape'), stderr=ASSERT_MSG))
        self.assertFalse(out['ok'])

    def test_other_exit_code_with_ok_payload_is_failure(self):
        out = self.search(FakeRunner(returncode=3, stdout=ok_line(), stderr=ASSERT_MSG))
        self.assertFalse(out['ok'])
        self.assertEqual(out['code'], 'exit_3')

    def test_exit_crash_after_full_output_accepted_and_marked(self):
        for rc in (CRASH, CRASH - (1 << 32)):
            out = self.search(FakeRunner(returncode=rc, stdout=ok_line(), stderr=ASSERT_MSG))
            self.assertTrue(out['ok'], rc)
            self.assertEqual(out['exit_note'], 'node_exit_crash_after_output')
            self.assertEqual(out['hits'], 2)
            e = self.log()[-1]
            self.assertTrue(e['ok'])
            self.assertEqual(e['exit_note'], 'node_exit_crash_after_output')

    def test_timeout_is_failure(self):
        def boom(cmd, **kw):
            raise search_broker.subprocess.TimeoutExpired(cmd, 1)
        out = self.search(boom)
        self.assertFalse(out['ok'])
        self.assertEqual(out['code'], 'timeout')

    def test_bad_query_rejected_before_call(self):
        r = FakeRunner(stdout=ok_line())
        with self.assertRaises(ValueError):
            self.search(r, query='x; import os')
        self.assertEqual(r.calls, [])


if __name__ == '__main__':
    unittest.main()
