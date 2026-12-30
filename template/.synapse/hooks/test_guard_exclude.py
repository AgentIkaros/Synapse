"""guard.py “exclude 档”的测试：搜索根是禁区上级时，自动把禁区排除，其余照常；排除不了的才拒绝。

两类测试：
- 字符串层面：禁区用虚构盘符 Q: 的路径，只看守卫改写出来的请求长什么样，不访问文件系统。
- 真跑一遍：在临时目录里建一棵假目录树（里面的“禁区”是测试自己建的假目录），把守卫改写后的命令真的执行，
  确认结果里没有假禁区的内容、别的内容都在。任何情况下都不访问真实的私密目录。
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard  # noqa: E402

GUARD = os.path.join(HERE, 'guard.py')
DENY = 'Q:\\示例\\persona\\总控\\私密'
DENY2 = 'Q:\\示例\\旧版_V2\\persona\\总控\\私密'
BRIDGE = 'Q:\\示例\\persona\\**\\_bridge\\**'
TOP = 'Q:\\示例'                       # 禁区的上级
ZK = 'Q:\\示例\\persona\\总控'         # 禁区的直接上级
OTHER = 'Q:\\别的项目'


def load(tmp, cfg):
    path = os.path.join(tmp, 'g.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False)
    return guard.load_config(path), path



def _host_event(value, event="tool.before", project_root=None):
    """Synthetic fixed project identity, separately from a tool's current cwd."""
    if "schema" in value:
        return value
    import os
    cwd = value.get("cwd") or str(project_root or os.getcwd())
    root = project_root or os.environ.get("SYNAPSE_PROJECT_ROOT") or cwd
    payload = {key: item for key, item in value.items() if key not in {"tool_name", "tool_input", "cwd"}}
    payload["cwd"] = cwd
    return {"schema": "synapse-host-event/1", "event": event,
            "project_root": str(root), "source": "trusted-host",
            "tool": {"name": value.get("tool_name", "Read"), "input": value.get("tool_input") or {}},
            "payload": payload}


def _allowed_output(value):
    if not value.strip():
        return True
    row = json.loads(value)
    return row.get("schema") == "synapse-host-decision/1" and row.get("decision") == "allow"

class Exclude(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg, cls.cfg_path = load(cls.tmp.name, {'deny_paths': [DENY, DENY2], 'deny_globs': [BRIDGE], 'ancestor_search': 'exclude'})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ev(self, tool, cwd=OTHER, **ti):
        return guard.evaluate({'tool_name': tool, 'tool_input': ti, 'cwd': cwd}, self.cfg)

    def rewritten(self, tool, cwd=OTHER, **ti):
        r = self.ev(tool, cwd, **ti)
        self.assertIsInstance(r, dict, f'应改写：{tool} {ti} -> {r}')
        return r['tool_input']

    def denied(self, tool, cwd=OTHER, contains=None, **ti):
        r = self.ev(tool, cwd, **ti)
        self.assertIsInstance(r, str, f'应拒绝：{tool} {ti} -> {r}')
        if contains:
            self.assertIn(contains, r)
        return r

    # ---- 缺省档
    def test_default_mode_is_exclude(self):
        cfg, _ = load(self.tmp.name, {'deny_paths': [DENY]})
        self.assertEqual(cfg['ancestor'], 'exclude')
        with self.assertRaises(guard.ConfigError):
            load(self.tmp.name, {'deny_paths': [DENY], 'ancestor_search': 'whatever'})

    # ---- Grep 工具
    def test_grep_adds_negative_glob_and_keeps_other_fields(self):
        u = self.rewritten('Grep', pattern='TODO', path=TOP, output_mode='content', **{'-n': True})
        self.assertEqual(u['pattern'], 'TODO')
        self.assertEqual(u['path'], TOP)
        self.assertEqual(u['output_mode'], 'content')
        self.assertTrue(u['-n'])
        self.assertTrue(u['glob'].startswith('!{'))
        for part in ('**/persona/总控/私密/**', '**/旧版_V2/persona/总控/私密/**', '**/persona/**/_bridge/**'):
            self.assertIn(part, u['glob'])

    def test_grep_single_exclusion_has_no_braces(self):
        u = self.rewritten('Grep', pattern='x', path='Q:\\示例\\旧版_V2\\persona\\总控')
        self.assertEqual(u['glob'], '!**/私密/**')
        self.assertEqual(self.rewritten('Grep', pattern='x', path=ZK)['glob'], '!{**/私密/**,**/_bridge/**}')

    def test_grep_default_path_is_cwd(self):
        u = self.rewritten('Grep', cwd=TOP, pattern='x')
        self.assertIn('私密', u['glob'])
        self.assertNotIn('path', u)

    def test_grep_with_user_glob_is_denied_with_advice(self):
        r = self.denied('Grep', pattern='x', path=TOP, glob='*.md', contains='没法再合并排除条件')
        self.assertIn('去掉 glob 参数', r)

    def test_grep_not_ancestor_untouched(self):
        self.assertIsNone(self.ev('Grep', pattern='x', path=OTHER))
        self.assertIsNone(self.ev('Grep', pattern='x', path='Q:\\示例\\文档'))
        # persona 下面任何一层都可能有 _bridge（通配里是 **），所以在 persona 的子目录里搜也会带上 _bridge 的排除
        self.assertEqual(self.rewritten('Grep', pattern='x', path='Q:\\示例\\persona\\总控\\公开')['glob'], '!**/_bridge/**')

    def test_grep_direct_hit_still_denied(self):
        self.denied('Grep', pattern='x', path=DENY + '\\子目录', contains='是禁区')
        self.denied('Grep', pattern='x', path='Q:\\示例\\persona\\a\\_bridge', contains='是禁区')
        self.denied('Read', file_path=DENY + '\\a.txt', contains='是禁区')

    def test_glob_tool_denied_with_advice(self):
        self.denied('Glob', pattern='**/*.md', path=TOP, contains='Glob 工具没有排除参数')
        self.assertIsNone(self.ev('Glob', pattern='别的目录/**/*.md', path=TOP))     # 字面前缀已经避开禁区

    # ---- 命令：rg
    def test_rg_appends_iglob_last(self):
        u = self.rewritten('Bash', cwd=TOP, command="rg -n -g '*.md' TODO")
        self.assertTrue(u['command'].startswith("rg -n -g '*.md' TODO --iglob '!"))
        self.assertEqual(u['command'].count('--iglob'), 3)
        self.assertIn("--iglob '!**/persona/总控/私密/**'", u['command'])
        self.assertIn("--iglob '!**/persona/**/_bridge/**'", u['command'])

    def test_rg_explicit_root_pipe_and_redirect(self):
        u = self.rewritten('Bash', command='rg TODO /q/示例 2>/dev/null | head -5')
        self.assertRegex(u['command'], r"^rg TODO /q/示例 --iglob '.*' 2>/dev/null \| head -5$")
        u = self.rewritten('Bash', command='cd /q/示例 && rg TODO')
        self.assertTrue(u['command'].startswith('cd /q/示例 && rg TODO --iglob'))

    def test_rg_before_double_dash(self):
        u = self.rewritten('Bash', cwd=TOP, command='rg -e TODO -- .')
        self.assertRegex(u['command'], r"^rg -e TODO( --iglob '[^']+')+ -- \.$")

    def test_rg_in_powershell(self):
        u = self.rewritten('PowerShell', command='rg TODO Q:\\示例')
        self.assertIn("--iglob '!**/persona/总控/私密/**'", u['command'])

    def test_narrow_root_only_gets_its_own_exclusions(self):
        u = self.rewritten('Bash', command='rg TODO /q/示例/persona/总控')
        self.assertEqual(u['command'], "rg TODO /q/示例/persona/总控 --iglob '!**/私密/**' --iglob '!**/_bridge/**'")
        u = self.rewritten('Bash', command='rg TODO /q/示例/旧版_V2')
        self.assertEqual(u['command'], "rg TODO /q/示例/旧版_V2 --iglob '!**/persona/总控/私密/**'")

    # ---- 命令：grep / find / ls
    def test_grep_r_exclude_dir(self):
        u = self.rewritten('Bash', cwd=TOP, command='grep -rn TODO .')
        self.assertEqual(u['command'], "grep --exclude-dir='私密' --exclude-dir='_bridge' -rn TODO .")
        self.assertIsNone(self.ev('Bash', cwd=TOP, command='grep -n TODO readme.md'))        # 不递归，不动

    def test_find_inserts_prune_after_paths(self):
        u = self.rewritten('Bash', command="find /q/示例 -maxdepth 6 -name '*.md'")
        cmd = u['command']
        self.assertTrue(cmd.startswith('find /q/示例 -maxdepth 6 -not \\( -ipath '))
        self.assertTrue(cmd.endswith(" -name '*.md'"))
        for pat in ("'*/persona/总控/私密'", "'*/旧版_V2/persona/总控/私密'", "'*/persona/_bridge'", "'*/persona/*/_bridge'"):
            self.assertIn(f'-ipath {pat} -prune', cmd)

    def test_find_without_path_uses_cwd(self):
        u = self.rewritten('Bash', cwd=ZK, command='find -type f')
        self.assertEqual(u['command'], "find -not \\( -ipath '*/私密' -prune \\) -not \\( -ipath '*/_bridge' -prune \\) -type f")

    def test_find_with_actions_or_alternation_is_denied(self):
        for cmd in ("find /q/示例 -name '*.tmp' -delete", "find /q/示例 -name a -o -name b", "find /q/示例 -type f -exec cat {} +",
                    'find /q/示例 -depth -name x'):
            self.denied('Bash', command=cmd, contains='没法自动把禁区排除掉')

    def test_ls_recursive_ignore(self):
        u = self.rewritten('Bash', command='ls -R /q/示例')
        self.assertEqual(u['command'], "ls --ignore='私密' --ignore='_bridge' -R /q/示例")
        self.assertIsNone(self.ev('Bash', command='ls /q/示例'))                             # 只列一层，不动

    # ---- 命令：PowerShell
    def test_gci_recurse_gets_where_filter(self):
        u = self.rewritten('PowerShell', command='Get-ChildItem -Path Q:\\示例 -Recurse -Filter *.md | Select-String TODO')
        cmd = u['command']
        self.assertRegex(cmd, r'^Get-ChildItem -Path Q:\\示例 -Recurse -Filter \*\.md \| Where-Object \{ .* \} \| Select-String TODO$')
        for cond in ("$_.FullName -notlike '*\\persona\\总控\\私密\\*'", "$_.FullName -notlike '*\\persona\\总控\\私密'",
                     "$_.FullName -notlike '*\\persona\\_bridge\\*'", "$_.FullName -notlike '*\\persona\\*\\_bridge\\*'"):
            self.assertIn(cond, cmd)

    def test_gci_aliases_and_parens(self):
        u = self.rewritten('PowerShell', cwd=TOP, command='(gci -r).Count')
        self.assertRegex(u['command'], r'^\(gci -r \| Where-Object \{ .* \}\)\.Count$')
        self.assertIn('Where-Object', self.rewritten('PowerShell', cwd=TOP, command='ls -Recurse')['command'])

    def test_gci_name_switch_is_denied(self):
        self.denied('PowerShell', cwd=TOP, command='gci -Recurse -Name', contains='-Name')

    # ---- 改不了的照旧拒绝，并告诉怎么改
    def test_unfixable_tools_denied_with_advice(self):
        for kind, cmd in (('Bash', 'tree /q/示例'), ('Bash', 'cp -r /q/示例 /q/备份'), ('Bash', 'du -sh /q/示例'),
                          ('PowerShell', 'Copy-Item Q:\\示例 Q:\\备份 -Recurse'), ('PowerShell', 'robocopy Q:\\示例 Q:\\备份 /E'),
                          ('PowerShell', 'cmd /c dir /s Q:\\示例')):
            r = self.denied(kind, command=cmd, contains='没法自动把禁区排除掉')
            self.assertIn('rg、grep -r、find', r)

    def test_nested_or_unsafe_commands_denied(self):
        self.denied('Bash', command="bash -c 'rg TODO /q/示例'", contains='不在最外层')
        self.denied('Bash', command='sudo rg TODO /q/示例', contains='前缀后面')
        self.denied('Bash', command='rg "$(cat pat.txt)" /q/示例', contains='$( )')
        self.denied('Bash', command='rg TODO /q/示例 | grep "x', contains='引号不成对')
        self.denied('Bash', command='rg TODO > out.txt /q/示例', contains='重定向后面还有参数')

    def test_two_recursive_commands_both_rewritten(self):
        u = self.rewritten('Bash', cwd=TOP, command='rg A; grep -r B .')
        self.assertRegex(u['command'], r"^rg A( --iglob '[^']+')+; grep( --exclude-dir='[^']+')+ -r B \.$")

    def test_direct_mention_beats_rewrite(self):
        self.denied('Bash', cwd=TOP, command='rg TODO . /q/示例/persona/总控/私密/a.txt', contains='是禁区')

    def test_unsafe_characters_in_deny_path_fall_back_to_deny(self):
        cfg, _ = load(self.tmp.name, {'deny_paths': ["Q:\\示例\\it's\\私密"], 'ancestor_search': 'exclude'})
        r = guard.evaluate({'tool_name': 'Bash', 'tool_input': {'command': 'rg x /q/示例'}, 'cwd': OTHER}, cfg)
        self.assertIsInstance(r, str)
        cfg, _ = load(self.tmp.name, {'deny_paths': ['Q:\\示例\\有 空格\\私密'], 'ancestor_search': 'exclude'})
        r = guard.evaluate({'tool_name': 'Grep', 'tool_input': {'pattern': 'x', 'path': 'Q:\\示例'}, 'cwd': OTHER}, cfg)
        self.assertIsInstance(r, str)       # Grep 工具的 glob 里不放带空格的路径
        r = guard.evaluate({'tool_name': 'Bash', 'tool_input': {'command': 'rg x /q/示例'}, 'cwd': OTHER}, cfg)
        self.assertIsInstance(r, dict)      # 命令里有引号包着，可以

    def test_deny_mode_unchanged(self):
        cfg, _ = load(self.tmp.name, {'deny_paths': [DENY], 'ancestor_search': 'deny'})
        r = guard.evaluate({'tool_name': 'Grep', 'tool_input': {'pattern': 'x', 'path': TOP}, 'cwd': OTHER}, cfg)
        self.assertIsInstance(r, str)
        self.assertIn('缩到具体子目录', r)

    # ---- 进程层面的输出格式
    def test_cli_rewrite_is_not_an_allow_decision(self):
        event = {'tool_name': 'Grep', 'tool_input': {'pattern': 'x', 'path': TOP, 'output_mode': 'files_with_matches'}, 'cwd': OTHER}
        p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', self.cfg_path],
                           input=json.dumps(_host_event(event), ensure_ascii=False).encode('utf-8'), capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(out['schema'], 'synapse-host-decision/1')
        self.assertEqual(out['decision'], 'rewrite')
        self.assertNotEqual(out['decision'], 'allow')
        self.assertEqual(out['tool_input']['pattern'], 'x')
        self.assertEqual(out['tool_input']['output_mode'], 'files_with_matches')
        self.assertIn('私密', out['tool_input']['glob'])
        self.assertIn('已自动把禁区排除', out['reason'])


GIT_BIN = r'C:\Program Files\Git\usr\bin'


@unittest.skipUnless(sys.platform == 'win32' or shutil.which('find'), '需要可执行的搜索工具')
class RealRun(unittest.TestCase):
    """把守卫改写后的命令真的跑一遍。禁区是这棵临时树里的假目录。"""
    SECRET = ('proj_V2/persona/总控/秘区/s1.txt', 'proj_V2/persona/a/b/_bridge/s2.txt', 'proj_V2/persona/_bridge/s3.txt')
    OPEN = ('proj_V2/persona/总控/ok1.txt', 'other/秘区x/ok2.txt', 'other/docs/ok3.md')

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = os.path.join(cls.tmp.name, 'root')
        for rel in cls.SECRET + cls.OPEN:
            path = os.path.join(cls.root, *rel.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                f.write('MARKER ' + rel + '\n')
        cls.cfg, _ = load(cls.tmp.name, {'deny_paths': [os.path.join(cls.root, 'proj_V2', 'persona', '总控', '秘区')],
                                         'deny_globs': [os.path.join(cls.root, 'proj_V2', 'persona', '**', '_bridge', '**')],
                                         'ancestor_search': 'exclude'})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tool(self, name):
        cand = os.path.join(GIT_BIN, name + '.exe')
        return cand if os.path.isfile(cand) else shutil.which(name)

    def rewrite(self, tool, command):
        r = guard.evaluate({'tool_name': tool, 'tool_input': {'command': command}, 'cwd': self.root}, self.cfg)
        self.assertIsInstance(r, dict, f'{command} -> {r}')
        return r['tool_input']['command']

    def check(self, output):
        text = output.replace('\\', '/')
        for rel in self.SECRET:
            self.assertNotIn(rel.rsplit('/', 1)[-1], text, f'假禁区的内容漏出来了：{rel}')
        for rel in self.OPEN:
            self.assertIn(rel.rsplit('/', 1)[-1], text, f'不该被挡的没出现：{rel}')

    def run_posix(self, exe, command):
        argv = shlex.split(command)
        p = subprocess.run([exe] + argv[1:], capture_output=True, cwd=self.root, timeout=60, stdin=subprocess.DEVNULL)
        return p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')

    def test_rg(self):
        exe = shutil.which('rg')
        if not exe:
            self.skipTest('没有 rg')
        self.check(self.run_posix(exe, self.rewrite('Bash', "rg MARKER -g '*.*' .")))
        self.check(self.run_posix(exe, self.rewrite('Bash', 'rg --files .')))

    def test_grep(self):
        exe = self.tool('grep')
        if not exe:
            self.skipTest('没有 grep')
        self.check(self.run_posix(exe, self.rewrite('Bash', 'grep -r MARKER .')))

    def test_find(self):
        exe = self.tool('find') if os.path.isdir(GIT_BIN) or sys.platform != 'win32' else None
        if not exe:
            self.skipTest('没有 GNU find')
        out = self.run_posix(exe, self.rewrite('Bash', 'find . -type f'))
        self.check(out)
        dirs = self.run_posix(exe, self.rewrite('Bash', 'find . -type d')).replace('\\', '/')
        self.assertNotIn('秘区\n', dirs.replace('秘区x', ''))      # 假禁区目录本身也不列
        self.assertNotIn('_bridge', dirs)

    def test_ls(self):
        exe = self.tool('ls') if os.path.isdir(GIT_BIN) or sys.platform != 'win32' else None
        if not exe:
            self.skipTest('没有 GNU ls')
        out = self.run_posix(exe, self.rewrite('Bash', 'ls -R .'))
        self.check(out)
        self.assertNotIn('_bridge', out)

    @unittest.skipUnless(sys.platform == 'win32', '只在 Windows 上测 PowerShell')
    def test_get_childitem(self):
        cmd = self.rewrite('PowerShell', 'Get-ChildItem -Recurse | ForEach-Object { $_.FullName }')
        p = subprocess.run(['powershell', '-NoProfile', '-Command', '[Console]::OutputEncoding=[Text.Encoding]::UTF8; ' + cmd],
                           capture_output=True, cwd=self.root, timeout=120, stdin=subprocess.DEVNULL)
        out = p.stdout.decode('utf-8', 'replace')
        self.check(out)
        self.assertNotIn('_bridge', out)


if __name__ == '__main__':
    unittest.main()
