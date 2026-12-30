"""checks.py 的测试：临时项目里登记两个检查，看计数口径。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'checks.py'


class ChecksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'checks.py')

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, *args):
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'checks.py'), *args], capture_output=True, timeout=60)
        return p.returncode, p.stdout.decode('utf-8')

    def test_no_checks_registered(self):
        (self.root / 'project.json').write_text('{}', encoding='utf-8')
        rc, out = self.run_cmd('run')
        self.assertEqual(rc, 2)
        self.assertIn('还没登记', out)
        self.assertNotIn('通过', out)
        rc, out = self.run_cmd('list')
        self.assertEqual(rc, 0)
        self.assertIn('还没登记', out)

    def test_unknown_rejects_entire_request(self):
        config = {'checks': [{'name': 'valid', 'cmd': 'echo must-not-run > marker'}]}
        (self.root / 'project.json').write_text(json.dumps(config), encoding='utf-8')
        for args in [('typo',), ('valid', 'typo'), ('valid', 'typo', '--json')]:
            with self.subTest(args=args):
                rc, out = self.run_cmd('run', *args)
                self.assertEqual(rc, 2)
                self.assertIn('typo', out)
                self.assertNotIn('通过', out)
                self.assertFalse((self.root / 'marker').exists())
                self.assertFalse((self.root / 'ops' / 'checks' / 'last.json').exists())
                if '--json' in args:
                    self.assertFalse(json.loads(out)['ok'])

    def test_invalid_configuration_never_runs_a_subset(self):
        valid = {'name': 'valid', 'cmd': 'echo must-not-run > marker'}
        for content in [None, '{', '[]', '{"checks": null}', '{"checks": []}',
                        json.dumps({'checks': [valid, valid]}),
                        json.dumps({'checks': [valid, {'name': 'bad', 'cmd': ' '}]}),
                        json.dumps({'checks': [valid, {'name': 'bad', 'cmd': 'echo', 'count': '('}]})]:
            with self.subTest(content=content):
                if content is not None:
                    (self.root / 'project.json').write_text(content, encoding='utf-8')
                rc, out = self.run_cmd('run', '--json')
                self.assertEqual(rc, 2)
                self.assertFalse(json.loads(out)['ok'])
                self.assertFalse((self.root / 'marker').exists())

    def test_count_requires_positive_total(self):
        for pattern in [r'Ran (\d+) tests', r'Other (\d+) tests']:
            with self.subTest(pattern=pattern):
                config = {'checks': [{'name': 'sample', 'cmd': 'echo Ran 0 tests', 'count': pattern}]}
                (self.root / 'project.json').write_text(json.dumps(config), encoding='utf-8')
                rc, out = self.run_cmd('run', 'sample', '--json')
                self.assertEqual(rc, 1)
                self.assertFalse(json.loads(out)[0]['ok'])

    def test_explicit_exit_code_only(self):
        config = {'checks': [{'name': 'valid', 'cmd': 'echo ok'}, {'name': 'other', 'cmd': 'echo skipped'}]}
        (self.root / 'project.json').write_text(json.dumps(config), encoding='utf-8')
        rc, out = self.run_cmd('run', 'valid')
        self.assertEqual(rc, 0)
        self.assertIn('检查 1/1 通过', out)
        self.assertNotIn('other', out)

    def test_counts_and_summary(self):
        py = sys.executable.replace('\\', '/')
        good = f'"{py}" -c "print(\'Ran 12 tests\')"'
        bad = f'"{py}" -c "import sys; print(\'Ran 3 tests\'); print(\'FAILED (failures=1)\'); sys.exit(1)"'
        (self.root / 'project.json').write_text(json.dumps({'checks': [
            {'name': '单元测试', 'cmd': good, 'count': r'Ran (\d+) tests?', 'fail': r'FAILED \((?:failures|errors)=(\d+)'},
            {'name': '集成', 'cmd': bad, 'count': r'Ran (\d+) tests?', 'fail': r'FAILED \((?:failures|errors)=(\d+)'}]}), encoding='utf-8')
        rc, out = self.run_cmd('run')
        self.assertEqual(rc, 1)
        self.assertIn('- 单元测试：通过，共 12 条，失败 0 条（退出码 0）', out)
        self.assertIn('- 集成：失败，共 3 条，失败 1 条（退出码 1）', out)
        self.assertIn('检查 1/2 通过', out)
        self.assertTrue((self.root / 'ops' / 'checks' / 'last.json').is_file())


if __name__ == '__main__':
    unittest.main()
