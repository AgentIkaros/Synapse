"""显式 Git 操作的合成测试。不需要 Git，禁止启动子进程。"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


def load_module():
    path = Path(__file__).with_name('autocommit.py')
    spec = importlib.util.spec_from_file_location('local_commit', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BASE, SAVE, AFTER = '1' * 40, '2' * 40, '3' * 40


def records(paths):
    return ''.join(name + '\0' for name in paths)


class FakeGit:
    """模拟索引、工作区、提交树与回退状态转换。文件内容只用虚构值。"""
    def __init__(self, root):
        self.root = self.top = root
        self.changes, self.index, self.plan = [], [], []
        self.head, self.tree = BASE, 'baseline'
        self.identity = True
        self.calls = []
        self.fail = None
        self.no_repo = self.hidden = self.residual = self.unsafe = False
        self.tracked = True

    @property
    def writes(self):
        return [c[0] for c in self.calls if c[0] in ('add', 'commit', 'restore', 'config', 'reset', 'write-tree')]

    def __call__(self, *args, check=False, input=None):
        self.calls.append(args)
        op = args[0]
        if op == self.fail:
            if check:
                raise RuntimeError(f'git {op} failed')
            return 128, ''
        if op == 'rev-parse':
            if args[1] == '--show-toplevel':
                return (128, '') if self.no_repo else (0, str(self.top))
            if args[1] in ('--absolute-git-dir', '--git-common-dir'):
                return 0, str(self.root / '.git')
            if args[1] == '--verify':
                return 0, self.head if args[-1] == 'HEAD^{commit}' else BASE
            return 0, 'baseline' if args[1].startswith(BASE) else self.tree
        if op == 'var':
            return (0 if self.identity else 1), ''
        if op in ('log', 'check-ignore'):
            return 0, ''
        if op == 'diff':
            if '--cached' in args:
                return 0, records(self.index)
            if '--quiet' in args:
                return int(bool(self.changes)), ''
            return 0, records(self.plan)
        if op == 'ls-files':
            if '-v' in args:
                return 0, records(['S a'] if self.hidden else ['H a'])
            if '--stage' in args and self.tracked:
                return 0, records(['100644 saved 0\ta'])
            return 0, ''
        if op == 'status':
            return 0, records(self.changes)
        if op in ('add', 'restore'):
            assert '--pathspec-file-nul' in args
            self.index = input.decode().rstrip('\0').split('\0')
            self.changes = []
            self.tree = 'saved' if op == 'add' else 'baseline'
            return 0, ''
        if op == 'ls-tree':
            return 0, records(['100644 blob other 3\ta'])
        if op == 'hash-object':
            return 0, 'different' if self.unsafe else 'saved'
        if op == 'write-tree':
            return 0, self.tree
        if op == 'commit':
            self.head = SAVE if self.tree == 'saved' else AFTER
            self.index = []
            if self.residual:
                self.changes = [' M a']
            return 0, ''
        raise AssertionError(args)


class AutocommitTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        ctx = self.stack.enter_context
        ctx(patch.object(subprocess, 'run', side_effect=AssertionError('不允许启动子进程')))
        self.app = load_module()
        self.root = Path(ctx(tempfile.TemporaryDirectory())).resolve()
        self.app.ROOT = self.root
        self.app.STATE = self.root / 'ops' / 'autocommit' / 'state.json'
        self.config = {'autocommit': {'enabled': True, 'max_file_mb': 20}}
        self.app.pconf = lambda: self.config
        self.app.SYNCED = ('not-a-real-cloud-folder',)
        ctx(patch.dict(os.environ, {}, clear=True))
        self.fake = self.app.git = FakeGit(self.root)
        (self.root / 'a').write_text('abc', encoding='utf-8')

    def cli(self, *args, code=0):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = self.app.main(list(args))
        self.assertEqual(rc, code, buf.getvalue())
        return buf.getvalue()

    def test_parent_repo_disabled_and_absent(self):
        f = self.fake
        f.top = self.root.parent
        f.index, f.changes = ['other'], [' M a']
        for args in [('snapshot', '--what', 'test'), ('daily',), ('done', '--line', 'x', '--what', 'y'),
                     ('undo', '--to', 'HEAD'), ('list',)]:
            self.assertIn('父仓', self.cli(*args, code=1))
        self.assertFalse(json.loads(self.cli('status', '--json'))['enabled'])
        f.no_repo = True
        self.assertIn('不在 git', self.cli('daily', code=1))
        self.config['autocommit'] = False
        self.assertIn('关着', self.cli('daily', code=1))
        self.assertFalse(f.writes)
        self.assertFalse(self.app.STATE.exists())

    def test_protect_staged_partial_and_redirected(self):
        f = self.fake
        f.changes = [' M a']
        for name in ('a', 'other'):
            f.index = [name]
            self.assertIn('已有暂存', self.cli('undo', '--to', 'HEAD', code=1))
            self.assertEqual(f.index, [name])
        os.environ['GIT_INDEX_FILE'] = 'unrelated'
        self.assertIn('重定向', self.cli('daily', code=1))
        self.assertFalse(f.writes)

    def test_too_large_or_hidden(self):
        f = self.fake
        f.changes = [' M a', '?? small']
        stat = Path.lstat

        def size(path):
            if path == self.root / 'a':
                return os.stat_result((0, 0, 0, 0, 0, 0, 21 * 1024 * 1024, 0, 0, 0))
            return stat(path)
        with patch.object(Path, 'lstat', size):
            for args in [('snapshot', '--what', 'test'), ('daily',), ('undo', '--to', 'HEAD')]:
                self.assertIn('超过 20 MiB', self.cli(*args, code=1))
        self.assertFalse(self.app.STATE.exists())
        f.hidden = True
        self.assertIn('完整性', self.cli('undo', '--to', 'HEAD', code=1))
        self.assertFalse(f.writes)

    def test_no_identity_or_failed_inventory(self):
        f = self.fake
        f.changes = [' M a']
        f.identity = False
        self.assertIn('身份', self.cli('daily', code=1))
        f.fail = 'diff'
        self.assertIn('failed', self.cli('snapshot', '--what', 'x', code=1))
        self.assertFalse(f.writes)
        self.assertFalse(self.app.STATE.exists())

    def test_status_done_and_daily(self):
        f = self.fake
        f.changes = [' M a']
        self.assertTrue(json.loads(self.cli('status', '--json'))['enabled'])
        self.assertFalse(f.writes)
        self.assertIn('已提交', self.cli('done', '--line', 'demo', '--what', 'test'))
        self.assertIn('没有改动', self.cli('daily'))
        self.assertIn('今天已经', self.cli('daily'))
        self.assertEqual(f.writes, ['add', 'write-tree', 'commit'])

    def test_snapshot_undo(self):
        f = self.fake
        self.assertIn('记成快照点', self.cli('snapshot', '--what', 'test'))
        f.changes, f.plan = [' M a'], ['a']
        self.assertIn('退回前的改动已留底', self.cli('undo'))
        self.assertEqual(f.writes, ['add', 'write-tree', 'commit', 'restore', 'write-tree', 'write-tree', 'commit'])
        self.assertIn('--source=' + BASE, next(c for c in f.calls if c[0] == 'restore'))

    def test_ignored_path_and_lossy_filter(self):
        f = self.fake
        f.plan = ['a']
        f.tracked = False
        self.assertIn('忽略', self.cli('undo', '--to', BASE, code=1))
        f.tracked, f.unsafe = True, True
        self.assertIn('字节不一致', self.cli('undo', '--to', BASE, code=1))
        self.assertFalse(f.writes)

    def test_incomplete_snapshot_never_restores(self):
        f = self.fake
        f.changes, f.plan, f.residual = [' M a'], ['a'], True
        self.assertIn('一致性', self.cli('undo', '--to', BASE, code=1))
        self.assertNotIn('restore', f.writes)

    def test_skipped_precommit_cannot_authorize_undo(self):
        self.fake.plan = ['a']
        with patch.object(self.app, 'commit', return_value={'committed': False, 'skipped': 'incomplete'}):
            self.assertIn('未完整', self.cli('undo', '--to', BASE, code=1))
            self.assertIn('未完整', self.cli('snapshot', '--what', 'test', code=1))
        self.assertFalse(self.app.STATE.exists())
        self.assertFalse(self.fake.writes)

    def test_failed_restore_is_not_success(self):
        f = self.fake
        f.plan = ['a']
        f.fail = 'restore'
        self.assertIn('恢复可能未完成', self.cli('undo', '--to', BASE, code=1))
        self.assertNotIn('commit', f.writes)


if __name__ == '__main__':
    unittest.main()
