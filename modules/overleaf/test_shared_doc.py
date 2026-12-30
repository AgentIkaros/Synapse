"""overleaf 模块的测试：在临时目录里建远端、别人的 clone、项目，走一遍改、推、冲突、冻结、页数、空壳。不联网。"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
HAS_GIT = shutil.which('git') is not None
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='t',
           GIT_COMMITTER_EMAIL='t@example.invalid', GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0')


def g(cwd, *args):
    p = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, env=ENV)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode('utf-8', 'replace'))
    return p.stdout.decode('utf-8').strip()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.proj = t / 'proj'
        tools = self.proj / 'modules' / 'overleaf' / 'tools'
        tools.mkdir(parents=True)
        shutil.copy(HERE / 'tools' / 'shared_doc.py', tools / 'shared_doc.py')
        self.tool = tools / 'shared_doc.py'
        self.t = t

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, **c):
        conf = {'repo': '', 'remote': 'origin', 'branch': 'main', 'worktree_root': 'ops/shared-doc/worktrees', 'retries': 3,
                'backup_dir': 'ops/shared-doc/backups', 'main_file': 'main.tex', 'remote_url': '', 'compile_cmd': ''}
        conf.update(c)
        (self.proj / 'project.json').write_text(json.dumps({'name': 'x', 'modules': {'overleaf': {'version': '1.0.0', 'config': conf}}}),
                                                encoding='utf-8')

    def run_tool(self, *args):
        p = subprocess.run([sys.executable, '-I', str(self.tool), *args], capture_output=True, env=ENV, timeout=60)
        return p.returncode, p.stdout.decode('utf-8', 'replace'), p.stderr.decode('utf-8', 'replace')


@unittest.skipUnless(HAS_GIT, '没有 git')
class Flow(Base):
    def setUp(self):
        super().setUp()
        self.origin = self.t / 'origin.git'
        subprocess.run(['git', 'init', '--bare', '-b', 'main', str(self.origin)], capture_output=True, env=ENV, check=True)
        seed = self.t / 'seed'
        subprocess.run(['git', 'clone', str(self.origin), str(seed)], capture_output=True, env=ENV, check=True)
        g(seed, 'checkout', '-b', 'main')
        (seed / 'main.tex').write_text('\\documentclass{article}\n\\begin{document}\n第一段。\n\n第二段。\n\\end{document}\n', encoding='utf-8')
        g(seed, 'add', '.')
        g(seed, 'commit', '-m', 'init')
        g(seed, 'push', 'origin', 'main')
        self.seed = seed
        self.mine = self.t / 'my-clone'
        subprocess.run(['git', 'clone', str(self.origin), str(self.mine)], capture_output=True, env=ENV, check=True)
        (self.mine / 'main.tex').write_text('用户自己没提交的改动\n', encoding='utf-8')     # 不许碰
        self.cfg(repo=str(self.mine))

    def edit_commit(self, wt, old, new, msg):
        f = Path(wt) / 'main.tex'
        f.write_text(f.read_text(encoding='utf-8').replace(old, new), encoding='utf-8')
        g(wt, 'commit', '-am', msg)

    def remote_change(self, old, new):
        g(self.seed, 'pull', 'origin', 'main')
        self.edit_commit(self.seed, old, new, 'remote')
        g(self.seed, 'push', 'origin', 'main')

    def test_prepare_push_with_remote_advance(self):
        rc, out, err = self.run_tool('prepare', '--who', 'line-a')
        self.assertEqual(rc, 0, err)
        wt = self.proj / 'ops' / 'shared-doc' / 'worktrees' / 'line-a'
        self.assertTrue((wt / 'main.tex').is_file())
        backups = list((self.proj / 'ops' / 'shared-doc' / 'backups').glob('*.zip'))
        self.assertEqual(len(backups), 1)
        self.assertIn('回退', next((self.proj / 'ops' / 'shared-doc' / 'backups').glob('*.md')).read_text(encoding='utf-8'))
        rc, _, err = self.run_tool('prepare', '--who', 'line-b')
        self.assertEqual(rc, 1)
        self.assertIn('写锁在 line-a', err)
        self.edit_commit(wt, '第一段。', '第一段（改）。', 'mine')
        self.remote_change('第二段。', '第二段（别人改）。')                  # 远端先动了，不冲突
        rc, out, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 0, err)
        g(self.seed, 'pull', 'origin', 'main')
        text = (self.seed / 'main.tex').read_text(encoding='utf-8')
        self.assertIn('第一段（改）', text)
        self.assertIn('第二段（别人改）', text)
        self.assertEqual((self.mine / 'main.tex').read_text(encoding='utf-8'), '用户自己没提交的改动\n')
        self.assertEqual(self.run_tool('lock', 'release', '--who', 'line-a')[0], 0)

    def test_conflict_stops_without_push(self):
        self.run_tool('prepare', '--who', 'line-a')
        wt = self.proj / 'ops' / 'shared-doc' / 'worktrees' / 'line-a'
        self.edit_commit(wt, '第一段。', '第一段（我）。', 'mine')
        self.remote_change('第一段。', '第一段（别人）。')
        rc, _, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 2, err)
        self.assertIn('冲突', err)
        g(self.seed, 'pull', 'origin', 'main')
        self.assertIn('第一段（别人）', (self.seed / 'main.tex').read_text(encoding='utf-8'))
        self.assertEqual(g(wt, 'status', '--porcelain'), '')                    # rebase 已退回，worktree 干净

    def test_freeze_blocks_after_deadline(self):
        self.run_tool('prepare', '--who', 'line-a')
        wt = self.proj / 'ops' / 'shared-doc' / 'worktrees' / 'line-a'
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%MZ')
        rc, out, err = self.run_tool('freeze', 'set', '--deadline', past, '--worktree', str(wt))
        self.assertEqual(rc, 0, err)
        self.edit_commit(wt, '第一段。', '第一段（晚了）。', 'late')
        rc, _, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 4, err)

    def test_check_reports_missing_then_ok(self):
        rc, out, _ = self.run_tool('check')
        self.assertEqual(rc, 0)
        self.assertIn('还差远端地址', out)
        self.assertIn('还差编译命令', out)
        self.cfg(repo=str(self.mine), remote_url=str(self.origin), compile_cmd='latexmk -pdf main.tex')
        rc, out, _ = self.run_tool('check', '--remote-test')
        self.assertNotIn('要处理', out, out)
        self.cfg(repo=str(self.mine), remote_url='https://user:secret@example.invalid/x', compile_cmd='x')
        rc, out, _ = self.run_tool('check')
        self.assertIn('带了用户名或令牌', out)

    def fake_compiler(self, pages_body):
        """假编译命令：写 aux/toc/log，像编译了一样（不需要装 LaTeX）。"""
        f = self.t / 'fake_tex.py'
        f.write_text('import sys\nfrom pathlib import Path\n'
                     "Path('main.aux').write_text('\\\\newlabel{pagecheck-start}{{}{1}}\\n\\\\newlabel{pagecheck-end}{{}{%d}}\\n', encoding='utf-8')\n"
                     "Path('main.toc').write_text('\\\\contentsline {section}{\\\\numberline {1}引言}{1}{section.1}%%\\n', encoding='utf-8')\n"
                     "Path('main.log').write_text('Output written on main.pdf (%d pages, 1 bytes).\\n', encoding='utf-8')\n" % (pages_body, pages_body),
                     encoding='utf-8')
        return f'"{sys.executable}" "{f}"'

    def test_owners_prepush_build_and_record(self):
        self.cfg(repo=str(self.mine), owners={'main.tex': 'line-b'}, prepush=['build'], page_budget={'body': 3},
                 compile_cmd=self.fake_compiler(5), backup_mode='tag')
        rc, out, err = self.run_tool('prepare', '--who', 'line-a')
        self.assertEqual(rc, 0, err)
        self.assertIn('bk/', g(self.mine, 'tag', '--list'))
        wt = self.proj / 'ops' / 'shared-doc' / 'worktrees' / 'line-a'
        self.edit_commit(wt, '第一段。', '第一段（改）。', 'mine d-20260101-000000-demo')
        rc, _, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 5, err)
        self.assertIn('归 line-b', err)
        self.cfg(repo=str(self.mine), owners={'main.tex': 'line-a'}, prepush=['build'], page_budget={'body': 3},
                 compile_cmd=self.fake_compiler(5), backup_mode='tag')
        rc, _, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 5, err)
        self.assertIn('超页数预算', err)
        self.cfg(repo=str(self.mine), owners={'main.tex': 'line-a'}, prepush=['build'], page_budget={'body': 6},
                 compile_cmd=self.fake_compiler(5), backup_mode='tag')
        rc, out, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertEqual(rc, 0, err)
        row = json.loads((self.proj / 'ops' / 'shared-doc' / 'pushes.jsonl').read_text(encoding='utf-8').splitlines()[-1])
        self.assertEqual((row['files'], row['checks'], row['decisions']), (['main.tex'], {'build': True}, ['d-20260101-000000-demo']))

    def test_build_from_rev_adds_markers_only_in_export(self):
        f = self.t / 'fake_tex2.py'
        f.write_text('import os, sys\nfrom pathlib import Path\n'
                     "s = Path('main.tex').read_text(encoding='utf-8')\n"
                     "ok = '\\\\bodystart' in s and '\\\\bodyend' in s and '\\\\usepackage{pagecheck}' in s and os.environ.get('SHARED_DOC_STUBS')\n"
                     "Path('main.log').write_text('Output written on main.pdf (4 pages, 1 bytes).\\n', encoding='utf-8')\n"
                     "Path('main.aux').write_text('\\\\newlabel{pagecheck-start}{{}{1}}\\n\\\\newlabel{pagecheck-end}{{}{3}}\\n', encoding='utf-8')\n"
                     "sys.exit(0 if ok else 7)\n", encoding='utf-8')
        self.cfg(repo=str(self.mine), compile_cmd=f'"{sys.executable}" "{f}"',
                 markers={'start_before': '^第一段', 'end_after': '^第二段'})
        rc, out, err = self.run_tool('build', '--rev', 'origin/main', '--json')
        self.assertEqual(rc, 0, out + err)
        r = json.loads(out)
        self.assertEqual((r['pages']['body_start'], r['pages']['body_end']), (1, 3))
        self.assertIn('/ops/shared-doc/builds/', r['dir'])
        self.assertEqual((self.mine / 'main.tex').read_text(encoding='utf-8'), '用户自己没提交的改动\n')   # clone 没被碰

    def test_check_reports_missing_git_identity(self):
        self.cfg(repo=str(self.mine), remote_url=str(self.origin), compile_cmd='x')
        env = {k: v for k, v in ENV.items() if not k.startswith(('GIT_AUTHOR', 'GIT_COMMITTER'))}
        env.update(HOME=str(self.t), USERPROFILE=str(self.t), XDG_CONFIG_HOME=str(self.t), GIT_CONFIG_GLOBAL=str(self.t / 'none.gitconfig'))
        p = subprocess.run([sys.executable, '-I', str(self.tool), 'check'], capture_output=True, env=env, timeout=60)
        out = p.stdout.decode('utf-8', 'replace')
        if 'git 身份' in out and '没配 git 身份' not in out:
            self.skipTest('这台机器的 git 能自己推出身份，测不了缺身份的情况')
        self.assertIn('没配 git 身份', out)
        g(self.mine, 'config', 'user.name', '演示')
        g(self.mine, 'config', 'user.email', 'demo@example.invalid')
        p = subprocess.run([sys.executable, '-I', str(self.tool), 'check'], capture_output=True, env=env, timeout=60)
        self.assertIn('git 身份 演示', p.stdout.decode('utf-8', 'replace'))

    def test_push_needs_lock_and_clean_tree(self):
        self.run_tool('prepare', '--who', 'line-a')
        wt = self.proj / 'ops' / 'shared-doc' / 'worktrees' / 'line-a'
        rc, _, err = self.run_tool('push', '--who', 'line-b', '--worktree', str(wt))
        self.assertIn('没拿写锁', err)
        (wt / 'main.tex').write_text('没提交\n', encoding='utf-8')
        rc, _, err = self.run_tool('push', '--who', 'line-a', '--worktree', str(wt))
        self.assertIn('没提交的改动', err)


class Pages(Base):
    def test_pages_from_aux_toc_log(self):
        self.cfg()
        d = self.t / 'build'
        d.mkdir()
        (d / 'main.aux').write_text('\\relax\n\\newlabel{pagecheck-start}{{}{3}{}{page.3}{}}\n\\pagecheckfill{start}{0.0pt}{16383.99998pt}\n'
                                    '\\newlabel{pagecheck-end}{{}{12}{}{page.12}{}}\n\\pagecheckfill{end}{300.0pt}{600.0pt}\n', encoding='utf-8')
        (d / 'main.toc').write_text('\\contentsline {chapter}{目录}{i}{chapter*.1}%\n'
                                    '\\contentsline {chapter}{\\numberline {1}引言}{3}{chapter.1}%\n'
                                    '\\contentsline {section}{\\numberline {1.1}背景}{3}{section.1.1}%\n'
                                    '\\contentsline {chapter}{\\numberline {2}方法{\\textbf {A}}}{6}{chapter.2}%\n'
                                    '\\contentsline {chapter}{\\numberline {3}结论}{10}{chapter.3}%\n'
                                    '\\contentsline {chapter}{附录}{13}{appendix.A}%\n', encoding='utf-8')
        (d / 'main.log').write_text('...\nOutput written on main.pdf (15 pages, 12345 bytes).\n', encoding='utf-8')
        rc, out, err = self.run_tool('pages', '--aux', str(d / 'main.aux'), '--json')
        self.assertEqual(rc, 0, err)
        r = json.loads(out)
        self.assertEqual((r['total_pages'], r['body_start'], r['body_end'], r['body_pages'], r['last_page_fill']), (15, 3, 12, 10, 0.5))
        self.assertEqual([(x['title'], x['pages']) for x in r['sections']], [('1 引言', 3), ('2 方法A', 4), ('3 结论', 3)])
        rc, out, _ = self.run_tool('pages', '--aux', str(d / 'main.aux'))
        self.assertIn('印刷页第 3 页到第 12 页', out)

    def test_missing_markers_reported(self):
        self.cfg()
        (self.t / 'a.aux').write_text('\\relax\n', encoding='utf-8')
        rc, out, _ = self.run_tool('pages', '--aux', str(self.t / 'a.aux'))
        self.assertEqual(rc, 0)
        self.assertIn('\\bodystart', out)


class Stub(Base):
    def test_stub_writes_empty_packages(self):
        self.cfg()
        log = self.t / 'main.log'
        log.write_text("! LaTeX Error: File `fancywidget.sty' not found.\n! LaTeX Error: File `odd.cls' not found.\n", encoding='utf-8')
        rc, out, err = self.run_tool('stub', '--log', str(log))
        self.assertEqual(rc, 0, err)
        f = self.proj / 'ops' / 'shared-doc' / 'stubs' / 'fancywidget.sty'
        self.assertIn('\\ProvidesPackage{fancywidget}', f.read_text(encoding='utf-8'))
        self.assertIn('不自动下载', out)
        self.assertIn('odd', out)


if __name__ == '__main__':
    unittest.main()
