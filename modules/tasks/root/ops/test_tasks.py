"""tasks.py 的测试：把脚本拷进临时项目里跑。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / 'tasks.py'
sys.path.insert(0, str(HERE))
import tasks  # noqa: E402


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


class ParseTime(unittest.TestCase):
    def test_forms(self):
        now = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)
        p = lambda s: iso(tasks.parse_time(s, now))  # noqa: E731
        self.assertEqual(p('2026-11-23T07:00Z'), '2026-11-23T07:00:00Z')
        self.assertEqual(p('2026-11-23T07:00:30Z'), '2026-11-23T07:00:30Z')
        self.assertEqual(p('2026-11-23 07:00'), '2026-11-23T07:00:00Z')
        self.assertEqual(p('2026-11-23T08:00+01:00'), '2026-11-23T07:00:00Z')
        self.assertEqual(p('+2h'), '2026-11-21T12:00:00Z')
        self.assertEqual(p('+30m'), '2026-11-21T10:30:00Z')
        self.assertEqual(p('+1d'), '2026-11-22T10:00:00Z')
        for bad in ('明天', '2026-13-01 07:00', '+2w', ''):
            with self.assertRaises(tasks.Fail):
                tasks.parse_time(bad, now)


class TasksCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'tasks.py')
        (self.root / 'project.json').write_text('{"name": "示例网店"}', encoding='utf-8')
        self.file = self.root / 'ops' / 'tasks.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, *args):
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'tasks.py'), *args],
                           capture_output=True, timeout=30)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def ok(self, *args):
        rc, out, err = self.run_cmd(*args)
        self.assertEqual(rc, 0, err)
        return out

    def rows(self):
        return [json.loads(x) for x in self.file.read_text(encoding='utf-8').splitlines() if x.strip()]

    def test_add_fields_and_ids(self):
        out = self.ok('add', '--due', '+2h', '--what', '给示例网店备份订单', '--owner', '运维')
        self.ok('add', '--due', '2030-01-01 07:00', '--what', '续域名', '--earliest', '2029-12-25T00:00Z')
        r = self.rows()
        today = datetime.now(timezone.utc).strftime('%Y%m%d')
        self.assertEqual([x['id'] for x in r], [f't-{today}-001', f't-{today}-002'])
        self.assertIn(r[0]['id'], out)
        self.assertEqual(set(r[0]), {'id', 'due', 'earliest', 'owner', 'what', 'status', 'done_at', 'note', 'created_at'})
        self.assertEqual((r[0]['status'], r[0]['owner'], r[0]['earliest']), ('todo', '运维', None))
        self.assertEqual((r[1]['due'], r[1]['earliest']), ('2030-01-01T07:00:00Z', '2029-12-25T00:00:00Z'))
        self.assertNotIn(b'\r\n', self.file.read_bytes())

    def test_add_errors(self):
        rc, _, err = self.run_cmd('add', '--due', '下周', '--what', 'x')
        self.assertEqual(rc, 1)
        self.assertIn('看不懂的时间', err)
        rc, _, err = self.run_cmd('add', '--due', '+1h', '--earliest', '+2h', '--what', 'x')
        self.assertEqual(rc, 1)

    def test_due(self):
        self.assertEqual(self.ok('due', '--brief'), '')
        self.ok('add', '--due', '+2h', '--what', '还没到')
        self.ok('add', '--due', '+2h', '--earliest', '2020-01-01T00:00Z', '--what', '可以提前做了', '--owner', 'A')
        self.ok('add', '--due', '2020-01-02T00:00Z', '--what', '早就该做完' + '长' * 40, '--owner', 'B')
        out = self.ok('due')
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn('早就该做完', lines[0])
        self.assertRegex(lines[0], r'逾期 \d+ 分钟')
        self.assertIn('可以提前做了', lines[1])
        self.assertNotIn('逾期', lines[1])
        brief = self.ok('due', '--brief').strip()
        self.assertEqual(brief, '到期待办 2 条（最早：早就该做完' + '长' * 25 + '，应完成 2020-01-02 00:00Z）')
        self.assertEqual(len(self.ok('due', '--owner', 'A').splitlines()), 1)
        self.assertEqual(len(json.loads(self.ok('due', '--json'))), 2)

    def test_done_skip(self):
        self.ok('add', '--due', '2020-01-01T00:00Z', '--what', '补做')
        self.ok('add', '--due', '+1h', '--what', '不做了')
        tid1, tid2 = [x['id'] for x in self.rows()]
        out = self.ok('done', tid1, '--note', '补上了')
        self.assertIn('迟', out)
        self.ok('skip', tid2, '--reason', '需求取消')
        r = {x['id']: x for x in self.rows()}
        self.assertEqual((r[tid1]['status'], r[tid1]['note']), ('done', '补上了'))
        self.assertEqual((r[tid2]['status'], r[tid2]['note']), ('skipped', '需求取消'))
        self.assertTrue(r[tid1]['done_at'])
        rc, _, err = self.run_cmd('done', tid1)
        self.assertEqual(rc, 1)
        self.assertIn('已是 done', err)
        rc, _, err = self.run_cmd('done', 't-19990101-001')
        self.assertIn('没有这条待办', err)
        rc, _, _ = self.run_cmd('skip', tid1)
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.ok('due'), '没有到期待办\n')

    def test_list_and_board(self):
        self.ok('add', '--due', '+3h', '--what', '甲1', '--owner', '甲')
        self.ok('add', '--due', '+1h', '--what', '甲2', '--owner', '甲')
        self.ok('add', '--due', '+2h', '--what', '乙1', '--owner', '乙')
        self.ok('add', '--due', '+4h', '--what', '无主')
        self.ok('add', '--due', '+5h', '--what', '甲3', '--owner', '甲')
        self.ok('add', '--due', '+6h', '--what', '甲4', '--owner', '甲')
        tid = self.rows()[0]['id']
        self.ok('done', tid)
        self.assertEqual(len(self.ok('list').splitlines()), 5)
        self.assertEqual(len(self.ok('list', '--all').splitlines()), 6)
        board = self.ok('board')
        self.assertIn('甲：待做 3，已做 1，跳过 0', board)
        self.assertIn('乙：待做 1，已做 0，跳过 0', board)
        self.assertIn('（未指定）：待做 1', board)
        jia = board.split('甲：')[1].split('\n（')[0]
        self.assertEqual(jia.count('应完成'), 3, jia)
        self.assertLess(jia.index('甲2'), jia.index('甲3'))
        self.assertNotIn('甲1', jia)

    def test_archive_old_finished(self):
        old = iso(datetime.now(timezone.utc) - timedelta(days=8))
        recent = iso(datetime.now(timezone.utc) - timedelta(days=2))
        base = {'earliest': None, 'owner': '', 'note': '', 'created_at': old, 'due': old}
        rows = [dict(base, id='t-20200101-001', what='旧完成', status='done', done_at=old),
                dict(base, id='t-20200101-002', what='旧跳过', status='skipped', done_at=old),
                dict(base, id='t-20200101-003', what='近完成', status='done', done_at=recent),
                dict(base, id='t-20200101-004', what='旧待做', status='todo', done_at=None)]
        self.file.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
        self.ok('list')                                  # 只读不归档
        self.assertEqual(len(self.rows()), 4)
        self.ok('add', '--due', '+1h', '--what', '新')
        self.assertEqual([r['what'] for r in self.rows()], ['近完成', '旧待做', '新'])
        arch = (self.root / 'ops' / 'tasks-archive.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(x)['what'] for x in arch], ['旧完成', '旧跳过'])

    def test_concurrent_adds(self):
        ps = [subprocess.Popen([sys.executable, '-I', str(self.root / 'ops' / 'tasks.py'), 'add', '--due', '+1h',
                                '--what', f'并发{i}'], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(6)]
        for p in ps:
            p.communicate(timeout=30)
            self.assertEqual(p.returncode, 0)
        r = self.rows()
        self.assertEqual(len(r), 6)
        self.assertEqual(len({x['id'] for x in r}), 6)

    def test_bad_file(self):
        self.file.write_text('{坏\n', encoding='utf-8')
        rc, _, err = self.run_cmd('due')
        self.assertEqual(rc, 1)
        self.assertIn('不是 JSON', err)


if __name__ == '__main__':
    unittest.main()
