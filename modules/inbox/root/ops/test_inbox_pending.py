"""inbox.py 新功能的测试：去重键、收件人、待决清单、在场判断和回来后的汇总、共享区检查。在临时项目里跑。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'inbox.py'
CLOUD = Path(__file__).resolve().parents[1] / 'knowledge' / 'tools' / 'cloudsafe.py'


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'inbox.py')
        self.cfg()

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, **extra):
        data = {'name': '示例网店', 'slug': 'shop', 'inbox': {'dir': 'ops/inbox', 'batch_wait_s': 0}}
        data.update(extra)
        (self.root / 'project.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def run_cmd(self, *args):
        e = dict(os.environ)
        e.pop('INBOX_SUPPRESS', None)
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'inbox.py'), *args], capture_output=True, timeout=30, env=e)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def send(self, task, status, summary, *more):
        rc, out, err = self.run_cmd('send', '--task', task, '--status', status, '--summary', summary, *more)
        self.assertEqual(rc, 0, err)

    def test_same_key_only_latest(self):
        self.send('导出修复', 'BLOCKED', '第一次卡住')
        self.send('导出修复', 'BLOCKED', '第二次卡住')
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(rc, 0)
        self.assertNotIn('第一次', out)
        self.assertIn('第二次', out)

    def test_to_routes_only_to_that_consumer(self):
        self.send('对表', 'NEED_DECISION', '请 line-b 看一下', '--to', 'line-b')
        rc, out, _ = self.run_cmd('wait', '--once', '--consumer', 'coordinator')
        self.assertEqual(rc, 3)
        rc, out, _ = self.run_cmd('wait', '--once', '--consumer', 'line-b')
        self.assertEqual(rc, 0)
        self.assertIn('请 line-b 看一下', out)

    def test_need_decision_goes_pending_done_closes(self):
        self.send('包邮', 'NEED_DECISION', '门槛定 99 还是 129', '--recommend', '99')
        self.send('包邮', 'NEED_DECISION', '门槛定 99 还是 129（补充了运费数据）', '--recommend', '99')
        d = json.loads((self.root / 'ops' / 'inbox' / 'pending.json').read_text(encoding='utf-8'))
        self.assertEqual(len(d['items']), 1)
        self.assertEqual(d['items']['包邮']['count'], 2)
        self.send('包邮', 'DONE', '已按 99 改好')
        rc, out, _ = self.run_cmd('pending')
        self.assertIn('待决 0 项', out)

    def test_away_then_back_summary(self):
        self.run_cmd('turn', '--kind', 'user')
        self.send('报表', 'NEED_DECISION', '要不要加周报', '--recommend', '加')
        rc, out, _ = self.run_cmd('turn', '--kind', 'event')
        self.assertIn('新增 1 项待决，已记入清单', out)
        self.send('导出', 'DONE', '导出修好了')
        self.run_cmd('ask', '--key', '发版时间', '--question', '周五能不能发版', '--recommend', '不发')
        self.send('报表', 'NEED_DECISION', '要不要加周报（再问一次）')
        rc, out, _ = self.run_cmd('turn', '--kind', 'event')
        self.assertIn('新增 1 项待决', out)          # 只算新的“发版时间”，重复的“报表”不再算
        self.assertNotIn('要不要加周报', out)
        rc, out, _ = self.run_cmd('turn', '--kind', 'event')
        self.assertIn('待决无新增（共 2 项未决）', out)
        rc, out, _ = self.run_cmd('turn', '--kind', 'user')
        self.assertIn('您不在时的汇总', out)
        self.assertIn('推荐：加', out)
        self.assertIn('导出修好了', out)
        rc, out, _ = self.run_cmd('answer', '--key', '报表', '--answer', '按推荐')
        self.assertEqual(rc, 0)
        rc, out, _ = self.run_cmd('turn', '--kind', 'user')
        self.assertEqual(out.strip(), '')               # 回来后的汇总只给一次，答过的不再出现
        rc, out, _ = self.run_cmd('pending')
        self.assertIn('待决 1 项', out)
        self.assertNotIn('周报', out)

    def test_collab_inbox_refuses_oral_summary(self):
        (self.root / 'knowledge' / 'tools').mkdir(parents=True)
        shutil.copy(CLOUD, self.root / 'knowledge' / 'tools' / 'cloudsafe.py')
        bad = '好吧，就这样，见 D:/x/y.md'
        self.cfg(collab={'enabled': True, 'dir': 'collab'})
        self.send('t', 'DONE', bad)                      # 收件箱在个人区：不查
        (self.root / 'collab').mkdir()
        self.cfg(collab={'enabled': True, 'dir': 'collab'}, inbox={'dir': 'ops/inbox', 'batch_wait_s': 0, 'file': 'collab/inbox.jsonl'})
        rc, _, err = self.run_cmd('send', '--task', 't', '--status', 'DONE', '--summary', bad)
        self.assertEqual(rc, 1)
        self.assertIn('CLOUD_REFUSED', err)
        self.send('t', 'DONE', '已完成，见 docs/a.md')


if __name__ == '__main__':
    unittest.main()
