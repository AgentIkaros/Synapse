"""外部代码仓适配与 G-SCOPE-EXT 单测（纯标准库，虚构仓库，不联网）：python -m unittest discover -s ops/autoloop/tests

临时仓库建在系统临时目录，测试不做递归删除（留给系统清理）。
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True

import auto_driver  # noqa: E402
import ext_repo  # noqa: E402

# tmp_root 要求纯英文路径；系统临时目录和 LOCALAPPDATA/Temp 都不是纯英文时跳过相关用例
def _ascii_tmp():
    import os
    for c in (tempfile.gettempdir(), os.path.join(os.environ.get('LOCALAPPDATA') or '', 'Temp')):
        q = Path(c)
        if c and q.is_dir() and q.as_posix().isascii():
            return q
    return Path('__no_ascii_tmp__')


ASCII_TMP = _ascii_tmp()


def git(repo, *args):
    p = subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t', *args],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return p.stdout.strip()


def make_repo():
    base = Path(tempfile.mkdtemp(prefix='extrepo_'))
    repo = base / 'Repo'
    (repo / 'src').mkdir(parents=True)
    (repo / 'tools' / 'benchmarks').mkdir(parents=True)
    (repo / 'src' / 'core.py').write_text('x = 1\n', encoding='utf-8')
    (repo / 'tools' / 'benchmarks' / 'b.py').write_text('y = 1\n', encoding='utf-8')
    git(base, 'init', '-q', str(repo))
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'init')
    git(repo, 'branch', 'opt/base')
    cfg = ext_repo.load_cfg({'external_repo': {'repo': repo.as_posix(), 'base_ref': 'opt/base',
                                               'worktree_root': (base / 'Repo-wt').as_posix(),
                                               'branch_prefix': 'auto/t-',
                                               'tmp_root': (ASCII_TMP / 'autoloop_selftest').as_posix()}})
    return base, repo, cfg


@unittest.skipUnless(ASCII_TMP.is_dir() and ASCII_TMP.as_posix().isascii(), '没有纯英文临时目录')
class ExtRepoTests(unittest.TestCase):
    def test_split_scope(self):
        proj, ext = ext_repo.split_scope(['auto/r1/x', 'ext:src/core.py', 'ext:tools/benchmarks/**', ''])
        self.assertEqual(proj, ['auto/r1/x'])
        self.assertEqual(ext, ['src/core.py', 'tools/benchmarks/**'])

    def test_cfg_rejects_worktree_root_inside_repo(self):
        with self.assertRaises(ValueError):
            ext_repo.load_cfg({'external_repo': {'repo': 'X:/DemoRepo', 'worktree_root': 'X:/DemoRepo/wt'}})
        self.assertIsNone(ext_repo.load_cfg({}))

    def test_create_scope_commit_and_main_untouched(self):
        base, repo, cfg = make_repo()
        fp0 = ext_repo.main_status_fingerprint(repo)
        info = ext_repo.create(cfg, ext_repo.plan_for(cfg, 'run-1', 'iter_01_b1', ['src/core.py']))
        wt = Path(info['worktree'])
        self.assertTrue(wt.is_dir())
        self.assertTrue(info['branch'].startswith('auto/t-'))
        # 主工作区分支不变
        self.assertEqual(git(repo, 'rev-parse', '--abbrev-ref', 'HEAD') in ('master', 'main'), True)
        with self.assertRaises(RuntimeError):
            ext_repo.create(cfg, ext_repo.plan_for(cfg, 'run-1', 'iter_01_b1', ['src/core.py']))
        (wt / 'src' / 'core.py').write_text('x = 2\n', encoding='utf-8')
        res = ext_repo.check_scope(wt, info['base_sha'], ['src/core.py'], main_fp_before=fp0, repo=repo)
        self.assertEqual(res['status'], 'PASS', res)
        self.assertEqual(res['changed_files'], ['src/core.py'])
        self.assertIsNone(res['main_worktree_diff'])
        c = ext_repo.commit_in_scope(wt, res['changed_files'], 'msg')
        self.assertTrue(c['committed'])
        # 已提交的改动仍计入（相对基线）
        res2 = ext_repo.check_scope(wt, info['base_sha'], ['src/core.py'])
        self.assertEqual(res2['changed_files'], ['src/core.py'])
        # 越界：已提交 + 未跟踪都会被拦
        (wt / 'tools' / 'benchmarks' / 'b.py').write_text('y = 2\n', encoding='utf-8')
        git(wt, 'add', '-A')
        git(wt, 'commit', '-q', '-m', 'out of scope')
        (wt / 'new.txt').write_text('n', encoding='utf-8')
        res3 = ext_repo.check_scope(wt, info['base_sha'], ['src/core.py'])
        self.assertEqual(res3['status'], 'FAIL')
        self.assertTrue(any('tools/benchmarks/b.py' in e for e in res3['errors']))
        self.assertTrue(any('new.txt' in e for e in res3['errors']))
        # 主工作区出现改动只告警
        (repo / 'other.txt').write_text('o', encoding='utf-8')
        res4 = ext_repo.check_scope(wt, info['base_sha'], ['src/core.py', 'tools/**', 'new.txt'],
                                    main_fp_before=fp0, repo=repo)
        self.assertEqual(res4['status'], 'PASS')
        self.assertTrue(res4['warnings'])
        self.assertIn('?? other.txt', res4['main_worktree_diff']['added'])

    def test_exec_env_and_tmp(self):
        base, repo, cfg = make_repo()
        fake_py = base / 'py.exe'
        fake_py.write_text('', encoding='utf-8')
        cfg = ext_repo.load_cfg({'external_repo': {'repo': repo.as_posix(), 'base_ref': 'opt/base',
                                                   'worktree_root': (base / 'Repo-wt').as_posix(),
                                                   'python': fake_py.as_posix(),
                                                   'tmp_root': (ASCII_TMP / 'autoloop_selftest').as_posix()}})
        plan = ext_repo.plan_for(cfg, 'run-2', 'iter_01_b1', ['x/**'])
        self.assertTrue(plan['python_exists'])
        info = ext_repo.create(cfg, plan)
        self.assertTrue(Path(info['tmp_dir']).is_dir())
        env = ext_repo.exec_env(info)
        self.assertEqual(env['TMP'], info['tmp_dir'])
        self.assertEqual(env['AUTOLOOP_EXT_PYTHON'], fake_py.as_posix())
        self.assertEqual(env['AUTOLOOP_EXT_EXT_WORKTREE'], info['worktree'])
        self.assertIn(fake_py.as_posix(), ext_repo.prompt_block(info))
        with self.assertRaises(ValueError):
            ext_repo.load_cfg({'external_repo': {'repo': 'X:/DemoRepo', 'worktree_root': 'X:/DemoRepo-wt',
                                                 'tmp_root': 'X:/临时'}})
        bad = dict(ext_repo.plan_for(cfg, 'run-3', 'iter_01_b1', ['x/**']), python='X:/none/py.exe', python_exists=False)
        with self.assertRaises(RuntimeError):
            ext_repo.create(cfg, bad)

    def test_dry_run_id_not_reused(self):
        import contextlib
        import io
        base = Path(tempfile.mkdtemp(prefix='extdry_'))
        (base / 'project.json').write_text(json.dumps({'name': 't'}), encoding='utf-8')
        args = ['--project-root', str(base), '--artifacts', 'auto', '--dry', '--hours', '1']
        with contextlib.redirect_stdout(io.StringIO()):
            auto_driver.main(args + ['--run-id', 'run-dry-1'])
        st = json.loads((base / 'auto' / '状态.json').read_text(encoding='utf-8'))
        self.assertTrue(st['dry_run'])
        # 第二次空跑（不给 run-id）不应沿用上次空跑的 run_id
        with contextlib.redirect_stdout(io.StringIO()):
            auto_driver.main(args)
        st2 = json.loads((base / 'auto' / '状态.json').read_text(encoding='utf-8'))
        self.assertNotEqual(st2['run_id'], 'run-dry-1')
        src = (HERE.parent / 'auto_driver.py').read_text(encoding='utf-8')
        self.assertIn("prev_run_id = None if pure_dry else raw_state.get('run_id')", src)

    def test_env_prefix_and_default_off(self):
        self.assertIsNone(ext_repo.load_cfg({'external_repo': {'repo': ''}}))
        base, repo, cfg = make_repo()
        cfg = dict(cfg, env_prefix='DEMO')
        info = ext_repo.plan_for(cfg, 'run-4', 'iter_01_b1', ['x/**'])
        env = ext_repo.exec_env(dict(info, python='X:/py.exe'))
        self.assertIn('DEMO_PYTHON', env)
        self.assertIn('DEMO_EXT_WORKTREE', env)

    def test_merge_into_report(self):
        rep = {'passed': True, 'failed_gates': [], 'hard_failures': [], 'warnings': [], 'gates': {}, 'only_g_num_failed': False}
        out = ext_repo.merge_into_report(rep, {'hard': True, 'errors': ['e'], 'warnings': []})
        self.assertFalse(out['passed'])
        self.assertIn('G-SCOPE-EXT', out['failed_gates'])

    def test_settings_and_prompt(self):
        base = Path(tempfile.mkdtemp(prefix='extset_'))
        s = auto_driver.build_settings(base, base / 'auto', extra_write_roots=['X:/DemoRepo-wt/auto-x'])
        allow = s['permissions']['allow']
        self.assertIn('write_file(X:/DemoRepo-wt/auto-x)', allow)
        self.assertFalse(any('write_file(X:/DemoRepo)' == a for a in allow))
        writes = [a for a in allow if a.startswith('write_file(')]
        plain = [a for a in auto_driver.build_settings(base, base / 'auto')['permissions']['allow'] if a.startswith('write_file(')]
        self.assertIn(f'write_file({base.resolve().as_posix()})', plain)
        self.assertEqual(sorted(writes), sorted(plain + ['write_file(X:/DemoRepo-wt/auto-x)']))  # 只多出外部 worktree
        info = {'repo': 'X:/DemoRepo', 'base_ref': 'opt/b', 'base_sha': 'abc', 'worktree': 'X:/DemoRepo-wt/auto-x',
                'branch': 'auto/x', 'ext_scope': ['src/core.py']}
        p = auto_driver.make_exe_prompt(model='m', project_root=base, artifacts_rel='auto', outline_rel='auto/总纲.md',
                                        iter_name='iter_01', run_id='r', it_num=1, user_decisions=['d-1'],
                                        round_max_min=90, python_exe=sys.executable,
                                        write_scope=['auto/iter_01', 'ext:src/core.py'], ext_info=info)
        self.assertIn('X:/DemoRepo-wt/auto-x', p)
        self.assertIn('允许写入：auto/iter_01', p)
        self.assertNotIn('允许写入：auto/iter_01、ext:', p)


if __name__ == '__main__':
    unittest.main()
