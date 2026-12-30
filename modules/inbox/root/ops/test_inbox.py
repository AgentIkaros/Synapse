"""inbox.py 的测试：把脚本拷进临时项目里跑，不碰真实收件箱。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'inbox.py'


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'inbox.py')
        self.write_cfg(batch=1)
        self.dir = self.root / 'ops' / 'inbox'

    def tearDown(self):
        self.tmp.cleanup()

    def write_cfg(self, batch):
        (self.root / 'project.json').write_text(json.dumps({
            'name': '示例网店', 'slug': 'shop',
            'inbox': {'dir': 'ops/inbox', 'wake_status': ['NEED_DECISION', 'BLOCKED', 'FAILED'],
                      'batch_wait_s': batch}}, ensure_ascii=False), encoding='utf-8')

    def run_cmd(self, *args, env=None, timeout=30):
        e = dict(os.environ)
        e.pop('INBOX_SUPPRESS', None)
        e.update(env or {})
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'inbox.py'), *args],
                           capture_output=True, timeout=timeout, env=e)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def send(self, task, status, summary, *extra):
        rc, out, err = self.run_cmd('send', '--task', task, '--status', status, '--summary', summary, *extra)
        self.assertEqual(rc, 0, err)
        return out

    def box_file(self):
        return self.dir / 'inbox.jsonl'

    def lines(self, name='inbox.jsonl'):
        p = self.dir / name
        return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()] if p.exists() else []

    def digest_lines(self):
        p = self.dir / 'digest' / f'AWAY_DIGEST_{datetime.now(timezone.utc).strftime("%Y%m%d")}.md'
        return p.read_text(encoding='utf-8').splitlines() if p.exists() else []

    def test_send_fields(self):
        out = self.send('上架', 'DONE', '示例网店上架完成' + 'x' * 700, '--file', 'docs/a.md', '--from', '商品线')
        rows = self.lines()
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(set(r), {'id', 'ts', 'task', 'status', 'summary', 'file', 'from'})
        self.assertEqual(out.strip(), f"notified: {r['id']}")
        self.assertEqual(len(r['summary']), 600)
        self.assertEqual((r['file'], r['from'], r['status']), ('docs/a.md', '商品线', 'DONE'))
        self.assertRegex(r['ts'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_bad_status(self):
        rc, _, _ = self.run_cmd('send', '--task', 't', '--status', 'OK', '--summary', 's')
        self.assertNotEqual(rc, 0)

    def test_suppress(self):
        rc, out, _ = self.run_cmd('send', '--task', 't', '--status', 'DONE', '--summary', 's',
                                  env={'INBOX_SUPPRESS': '1'})
        self.assertEqual(rc, 0)
        self.assertEqual(self.lines(), [])
        self.assertEqual(len(self.lines('test_suppressed.jsonl')), 1)

    def test_once_splits_wake_and_digest(self):
        self.send('库存', 'PROGRESS', '同步到一半')
        self.send('定价', 'DONE', '请批 决定 要你 这些字样不唤醒')
        self.send('退款', 'NEED_DECISION', '要不要全额退')
        self.send('物流', 'BLOCKED', '快递接口挂了')
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines(), ['[NEED_DECISION] 退款：要不要全额退', '[BLOCKED] 物流：快递接口挂了'])
        dg = self.digest_lines()
        self.assertEqual(len(dg), 2)
        self.assertRegex(dg[0], r'^- \d\d:\d\dZ 库存：同步到一半$')
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual((rc, out), (3, ''))
        self.assertEqual(len(self.digest_lines()), 2)

    def test_file_in_output(self):
        self.send('报表', 'FAILED', '生成失败', '--file', 'logs/r.txt')
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(out.strip(), '[FAILED] 报表：生成失败（logs/r.txt）')

    def test_digest_dedup(self):
        for _ in range(3):
            self.send('库存', 'PROGRESS', '同步中')
        self.send('库存', 'PROGRESS', '同步完')
        self.assertEqual(self.run_cmd('wait', '--once')[0], 3)
        self.assertEqual(len(self.digest_lines()), 2)

    def test_timeout(self):
        t = time.time()
        rc, out, _ = self.run_cmd('wait', '--timeout-s', '1')
        self.assertEqual((rc, out), (3, ''))
        self.assertLess(time.time() - t, 4)

    def test_batch_wait(self):
        self.write_cfg(batch=3)
        e = dict(os.environ)
        e.pop('INBOX_SUPPRESS', None)
        p = subprocess.Popen([sys.executable, '-I', str(self.root / 'ops' / 'inbox.py'), 'wait', '--timeout-s', '30'],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e)
        try:
            time.sleep(0.8)
            self.send('退款', 'NEED_DECISION', '第一条')
            time.sleep(5.5)          # 轮询 5 秒内能看到第一条，进入 3 秒攒批
            self.send('支付', 'FAILED', '第二条')
            self.send('库存', 'PROGRESS', '顺带')
            out, err = p.communicate(timeout=30)
        finally:
            if p.poll() is None:
                p.kill()
        self.assertEqual(p.returncode, 0, err)
        self.assertEqual(out.decode('utf-8').splitlines(), ['[NEED_DECISION] 退款：第一条', '[FAILED] 支付：第二条'])
        self.assertEqual(len(self.digest_lines()), 1)
        self.assertEqual(self.run_cmd('unread', '--brief')[1], '')

    def test_unread(self):
        self.assertEqual(self.run_cmd('unread', '--brief')[1], '')
        self.send('a', 'DONE', 'x')
        self.send('b', 'NEED_DECISION', 'y')
        self.send('c', 'PROGRESS', 'z')
        rc, out, _ = self.run_cmd('unread', '--brief')
        self.assertEqual(out.strip(), '收件箱未读 3 条（要处理 1 条）')
        self.assertEqual(self.run_cmd('unread', '--brief')[1].strip(), '收件箱未读 3 条（要处理 1 条）')
        j = json.loads(self.run_cmd('unread', '--json')[1])
        self.assertEqual((j['unread'], j['wake']), (3, 1))
        self.assertEqual(self.run_cmd('unread', '--consumer', 'other', '--brief')[1].strip(), '收件箱未读 3 条（要处理 1 条）')
        self.run_cmd('wait', '--once')
        self.assertEqual(self.run_cmd('unread', '--brief')[1], '')
        self.assertIn('3 条', self.run_cmd('unread', '--consumer', 'other', '--brief')[1])

    def test_partial_line_not_consumed(self):
        self.send('a', 'NEED_DECISION', 'x')
        with open(self.box_file(), 'ab') as f:
            f.write('{"task": "半行", "status": "NEED_DECISION"'.encode('utf-8'))
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(out.splitlines(), ['[NEED_DECISION] a：x'])
        with open(self.box_file(), 'ab') as f:
            f.write(', "summary": "补全"}\n'.encode('utf-8'))
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(out.strip(), '[NEED_DECISION] 半行：补全')

    def test_digest_cmd(self):
        rc, out, _ = self.run_cmd('digest')
        self.assertIn('还是空的', out)
        self.send('库存', 'PROGRESS', '同步中')
        rc, out, _ = self.run_cmd('digest', '--show')          # 还没人跑过 wait：通知不在汇总里，但要看得到
        self.assertIn('还没被等待命令取走的通知 1 条', out)
        self.assertIn('库存：同步中', out)
        self.run_cmd('wait', '--once')
        rc, out, _ = self.run_cmd('digest', '--show')
        self.assertIn('（1 行）', out)
        self.assertIn('库存：同步中', out)
        self.assertNotIn('还没被等待命令取走', out)

    def test_summary_from_file(self):
        path = os.path.join(self.tmp.name, 'summary.txt') if hasattr(self, 'tmp') else os.path.join(str(self.dir), 'summary.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('脚本会打印“你好”\n')
        rc, out, err = self.run_cmd('send', '--task', 't', '--status', 'DONE', '--summary-file', path)
        self.assertEqual(rc, 0, err)
        rc, out, _ = self.run_cmd('unread')
        self.assertIn('脚本会打印“你好”', out)
        rc, _, err = self.run_cmd('send', '--task', 't', '--status', 'DONE')
        self.assertEqual(rc, 1)
        self.assertIn('--summary', err)
        rc, _, err = self.run_cmd('digest', '--date', '2026-1')
        self.assertEqual(rc, 1)
        self.assertIn('YYYYMMDD', err)

    def test_rotate_keeps_unread(self):
        self.send('a', 'DONE', '1')
        self.send('b', 'NEED_DECISION', '2')
        self.run_cmd('wait', '--once')
        self.send('c', 'NEED_DECISION', '3')
        rc, out, _ = self.run_cmd('rotate')
        self.assertEqual(rc, 0, out)
        arch = list((self.dir / 'archive').glob('inbox-*.jsonl'))
        self.assertEqual(len(arch), 1)
        self.assertEqual(len(arch[0].read_text(encoding='utf-8').splitlines()), 2)
        self.assertEqual([r['task'] for r in self.lines()], ['c'])
        self.assertEqual((self.dir / '.cursor-coordinator').read_text(), '0')
        rc, out, _ = self.run_cmd('wait', '--once')
        self.assertEqual(out.strip(), '[NEED_DECISION] c：3')

    def test_auto_rotate_over_2mb(self):
        self.dir.mkdir(parents=True)
        line = json.dumps({'id': 'x', 'ts': '2026-01-01T00:00:00Z', 'task': 'old', 'status': 'DONE',
                           'summary': 'y' * 500}) + '\n'
        data = line * (2 * 1024 * 1024 // len(line) + 5)
        (self.dir / 'inbox.jsonl').write_bytes(data.encode('utf-8'))
        (self.dir / '.cursor-coordinator').write_text(str(len(data.encode())))
        self.send('new', 'NEED_DECISION', '轮转后')
        self.assertEqual([r['task'] for r in self.lines()], ['new'])
        arch = next((self.dir / 'archive').glob('inbox-*.jsonl'))
        self.assertEqual(arch.stat().st_size, len(data.encode()))
        self.assertEqual(self.run_cmd('wait', '--once')[1].strip(), '[NEED_DECISION] new：轮转后')

    def test_concurrent_sends(self):
        self.dir.mkdir(parents=True)
        e = dict(os.environ)
        e.pop('INBOX_SUPPRESS', None)
        ps = [subprocess.Popen([sys.executable, '-I', str(self.root / 'ops' / 'inbox.py'), 'send', '--task', f't{i}',
                                '--status', 'DONE', '--summary', '并发' * 50], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=e) for i in range(8)]
        for p in ps:
            p.communicate(timeout=30)
            self.assertEqual(p.returncode, 0)
        rows = self.lines()
        self.assertEqual(sorted(r['task'] for r in rows), sorted(f't{i}' for i in range(8)))

    def test_bad_consumer(self):
        rc, _, err = self.run_cmd('unread', '--consumer', '../x')
        self.assertEqual(rc, 1)
        self.assertIn('consumer', err)


class ExternalFileTest(InboxTest):
    """inbox.file：通知读写一个不归本项目管的外部共享文件。"""

    def setUp(self):
        super().setUp()
        self.shared_dir = self.root.parent / (self.root.name + '-shared')
        self.shared_dir.mkdir()
        self.shared = self.shared_dir / 'inbox-shop.jsonl'
        self.use_external()

    def tearDown(self):
        for f in self.shared_dir.glob('*'):
            f.unlink()
        self.shared_dir.rmdir()
        super().tearDown()

    def use_external(self, path=None):
        cfg = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        cfg['inbox']['file'] = Path(path or self.shared).as_posix()
        (self.root / 'project.json').write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')

    def write_cfg(self, batch):
        super().write_cfg(batch)
        if hasattr(self, 'shared'):
            self.use_external()

    def lines(self, name='inbox.jsonl'):
        if name != 'inbox.jsonl':
            return super().lines(name)
        return [json.loads(x) for x in self.shared.read_text(encoding='utf-8').splitlines() if x.strip()] if self.shared.exists() else []

    def box_file(self):
        return self.shared

    def append_foreign(self, **item):
        """别的程序（别的项目的通知脚本）直接往共享文件末尾追加一行。"""
        row = {'ts': '2025-01-01T00:00:00Z', 'file': '', 'project': 'other', **item}
        with open(self.shared, 'ab') as f:
            f.write(json.dumps(row, ensure_ascii=False).encode('utf-8') + bytes([10]))

    # 基类里这三条测的是本项目自己的文件有哪些字段、怎么轮转；外部文件的行为不同，在这里改写
    def test_send_fields(self):
        self.send('上架', 'DONE', '上架完成', '--from', '商品线')
        r = self.lines()[0]
        self.assertEqual(set(r), {'id', 'ts', 'task', 'status', 'summary', 'file', 'from', 'project'})
        self.assertEqual(r['project'], 'shop')
        self.assertFalse((self.dir / 'inbox.jsonl').exists())      # 没有写到项目自己的文件里

    def test_rotate_keeps_unread(self):
        self.send('a', 'DONE', 'x' * 500)
        before = self.shared.read_bytes()
        rc, out, err = self.run_cmd('rotate')
        self.assertEqual(rc, 0, err)
        self.assertIn('不轮转', out)
        self.assertEqual(self.shared.read_bytes(), before)
        self.assertFalse((self.dir / 'archive').exists())

    def test_auto_rotate_over_2mb(self):
        for _ in range(3):
            with open(self.shared, 'ab') as f:
                f.write((json.dumps({'ts': '2025-01-01T00:00:00Z', 'task': 'old', 'status': 'DONE', 'summary': 'y' * 1000}).encode('utf-8') + bytes([10])) * 800)
        size = self.shared.stat().st_size
        self.assertGreater(size, 2 * 1024 * 1024)
        self.send('new', 'DONE', '新的一条')
        self.assertGreater(self.shared.stat().st_size, size)       # 只在末尾追加，前面的没动
        self.assertFalse((self.dir / 'archive').exists())

    def test_reads_lines_written_by_another_program(self):
        self.append_foreign(task='外面来的', status='NEED_DECISION', summary='请定一下')      # 没有 id、from，多一个 project
        rc, out, err = self.run_cmd('wait', '--once')
        self.assertEqual(rc, 0, err)
        self.assertIn('外面来的', out)
        self.assertTrue((self.dir / '.cursor-coordinator').exists())   # 游标在本项目目录里

    def test_skip_moves_cursor_to_end(self):
        for i in range(5):
            self.append_foreign(task=f'旧{i}', status='BLOCKED', summary='历史')
        rc, out, err = self.run_cmd('skip')
        self.assertEqual(rc, 0, err)
        rc, out, err = self.run_cmd('wait', '--once')
        self.assertEqual((rc, out), (3, ''), err)                     # 历史不再读到
        self.send('新任务', 'BLOCKED', '卡住了')
        rc, out, err = self.run_cmd('wait', '--once')
        self.assertEqual(rc, 0, err)
        self.assertIn('新任务', out)
        self.assertNotIn('旧0', out)

    def test_missing_external_dir_is_an_error(self):
        self.use_external(self.root.parent / (self.root.name + '-nowhere') / 'inbox.jsonl')
        rc, out, err = self.run_cmd('send', '--task', 't', '--status', 'DONE', '--summary', 's')
        self.assertEqual(rc, 1)
        self.assertIn('目录不存在', err)
        self.assertFalse((self.root.parent / (self.root.name + '-nowhere')).exists())   # 不替别人建目录

    def test_relative_external_path_is_under_project_root(self):
        (self.root / 'shared').mkdir()
        self.use_external('shared/box.jsonl')
        self.send('t', 'DONE', 's')
        self.assertTrue((self.root / 'shared' / 'box.jsonl').is_file())


if __name__ == '__main__':
    unittest.main()
