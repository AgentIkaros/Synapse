"""guard.py 的测试。禁区一律用虚构盘符 Q: 的路径字符串，不访问真实目录。"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard  # noqa: E402

GUARD = os.path.join(HERE, 'guard.py')
TEMPLATE_PROJECT = os.path.normpath(os.path.join(HERE, '..', '..', 'project.json'))

DENY = 'Q:\\示例\\persona\\总控\\私密'
BRIDGE = 'Q:\\示例\\persona\\**\\_bridge\\**'
ZK = 'Q:\\示例\\persona\\总控'          # 禁区的上级
OTHER = 'Q:\\别的项目'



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

class Base(unittest.TestCase):
    guard_cfg = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        cls.cfg_path = os.path.join(cls.root, 'project.json')
        with open(cls.cfg_path, 'w', encoding='utf-8') as f:
            json.dump({'name': 'x', 'guard': cls.guard_cfg or {
                'deny_paths': [DENY],
                'deny_globs': [BRIDGE],
                'protect_paths': ['knowledge/generated/**', 'knowledge/decisions/**', 'knowledge/views/**'],
                'protect_allow_commands': ['kb.py'],
                'deny_commands': [{'pattern': r'\bgit\s+stash\b', 'reason': '不用 git stash'}],
                'ancestor_search': 'deny',
            }}, f, ensure_ascii=False)
        cls.cfg = guard.load_config(cls.cfg_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ev(self, tool, cwd=OTHER, **ti):
        return guard.evaluate({'tool_name': tool, 'tool_input': ti, 'cwd': cwd}, self.cfg)

    def deny(self, tool, cwd=OTHER, contains=None, **ti):
        r = self.ev(tool, cwd, **ti)
        self.assertIsNotNone(r, f'应拒绝：{tool} {ti} cwd={cwd}')
        if contains:
            self.assertIn(contains, r)
        return r

    def allow(self, tool, cwd=OTHER, **ti):
        r = self.ev(tool, cwd, **ti)
        self.assertIsNone(r, f'应放行：{tool} {ti} cwd={cwd} -> {r}')

    def bash(self, cmd, cwd=OTHER):
        return self.ev('Bash', cwd, command=cmd)

    def ps(self, cmd, cwd=OTHER):
        return self.ev('PowerShell', cwd, command=cmd)


class DenyPaths(Base):
    def test_four_forms_and_case(self):
        for p in ['Q:\\示例\\persona\\总控\\私密\\a.txt', 'Q:/示例/persona/总控/私密/a.txt',
                  '/q/示例/persona/总控/私密/a.txt', '//q/示例/persona/总控/私密/a.txt',
                  'q:\\示例\\PERSONA\\总控\\私密\\A.TXT', 'Q:\\示例\\persona\\总控\\私密',
                  'Q:/示例/persona/总控/私密/', 'Q:\\示例\\persona\\总控\\公开\\..\\私密\\x']:
            r = self.deny('Read', file_path=p, contains='是禁区，不读、不列、不搜、不复制、不改')
            self.assertIn(p.rstrip('/'), r)

    def test_siblings_allowed(self):
        self.allow('Read', file_path='Q:\\示例\\persona\\总控\\公开\\a.md')
        self.allow('Read', file_path='Q:\\示例\\persona\\总控\\私密2\\a.md')
        self.allow('Read', file_path='Q:\\示例\\persona\\总控\\README.md')
        self.allow('Read', file_path='/q/示例/persona/x/bridge/a.json')

    def test_bridge_glob(self):
        self.deny('Read', file_path='Q:/示例/persona/a/b/_bridge/c.json')
        self.deny('Read', file_path='Q:\\示例\\persona\\_bridge')
        self.deny('Read', file_path='//q/示例/persona/总控/_bridge/x/y')
        self.deny('Bash', command='cat /q/示例/persona/甲/_bridge/out.json')

    def test_relative_by_cwd(self):
        self.deny('Read', cwd=ZK, file_path='私密\\a.txt')
        self.deny('Read', cwd=ZK + '\\公开', file_path='..\\私密\\a.txt')
        self.allow('Read', cwd=ZK, file_path='公开\\a.txt')
        self.assertIsNotNone(self.bash('cat 私密/a.txt', cwd=ZK))
        self.assertIsNotNone(self.bash('cat "./私密/a b.txt"', cwd='/q/示例/persona/总控'))
        self.assertIsNone(self.bash('cat 公开/a.txt', cwd=ZK))

    def test_cwd_inside_deny(self):
        self.assertIsNotNone(self.bash('ls', cwd=DENY))
        self.deny('Grep', cwd=DENY, pattern='x')

    def test_write_edit_targets(self):
        self.deny('Write', file_path=DENY + '\\new.md', content='hi')
        self.deny('Edit', file_path='Q:/示例/persona/总控/私密/a.md', old_string='a', new_string='b')
        self.deny('NotebookEdit', notebook_path='/q/示例/persona/总控/私密/n.ipynb', new_source='x')
        self.deny('MultiEdit', file_path=DENY + '\\m.md', edits=[{'old_string': 'a', 'new_string': 'b'}])

    def test_text_mentions_allowed(self):
        self.allow('Write', file_path=OTHER + '\\说明.md', content='禁区是 ' + DENY + '，别碰')
        self.allow('Edit', file_path=OTHER + '\\a.md', old_string=DENY, new_string='x')
        self.allow('Grep', path=OTHER, pattern='私密')

    def test_nested_and_other_tools(self):
        self.deny('mcp__x__read', args={'paths': ['ok', DENY + '\\k.txt']})
        self.deny('mcp__x__open', target='Q:/示例/persona/总控/私密/k.txt')          # 参数名不认识，但整个值就是一条路径
        self.allow('Agent', prompt='随便', extra='see Q:/示例/persona/总控/私密/k.txt please')   # 一句话里提到路径，不是访问（详见 test_guard_mentions.py）

    def test_commands_bash(self):
        for c in ['cat "Q:\\示例\\persona\\总控\\私密\\a.txt"',
                  'head -5 /q/示例/persona/总控/私密/a.txt',
                  'cp //q/示例/persona/总控/私密/a.txt /tmp/',
                  'cd /q/示例/persona/总控 && cat 私密/a.txt',
                  'cd Q:/示例/persona && cd 总控; ls 私密',
                  'python -c "print(open(\'Q:/示例/persona/总控/私密/k\').read())"',
                  'python -c "open(r\'Q:\\\\示例\\\\persona\\\\总控\\\\私密\\\\k\')"',
                  'ls /q/示例/persona/总控/私*',
                  'tar czf x.tgz --directory=/q/示例/persona/总控/私密 .',
                  'echo hi > /q/示例/persona/总控/私密/x.txt',
                  'bash -c "cat /q/示例/persona/总控/私密/a"']:
            self.assertIsNotNone(self.bash(c), c)

    def test_commands_powershell(self):
        for c in ["Get-Content 'Q:\\示例\\persona\\总控\\私密\\a.txt'",
                  'Get-Content -Path Q:\\示例\\persona\\总控\\私密\\a.txt',
                  'Get-Content -LiteralPath:Q:\\示例\\persona\\总控\\私密\\a.txt',
                  'Set-Location Q:\\示例\\persona\\总控; Get-ChildItem 私密',
                  'Copy-Item Q:\\示例\\persona\\总控\\私密\\a.txt C:\\temp\\',
                  'cmd /c type Q:\\示例\\persona\\总控\\私密\\a.txt']:
            self.assertIsNotNone(self.ps(c), c)

    def test_commands_allowed(self):
        for c in ['cat Q:/示例/persona/总控/README.md', 'ls Q:/示例/persona/总控', 'ls -la /q/示例/persona/总控',
                  'ls /q/示例/persona/总控/*.md', 'echo 私密', 'git status', 'python tools/x.py --out build/a.txt']:
            self.assertIsNone(self.bash(c), c)
        self.assertIsNone(self.ps('Get-ChildItem Q:\\示例\\persona\\总控'))
        self.assertIsNone(self.ps('Get-Content Q:\\示例\\persona\\总控\\公开\\a.md'))


class AncestorSearch(Base):
    def test_grep_tool(self):
        r = self.deny('Grep', path='Q:\\示例', pattern='x', contains='上级')
        self.assertIn('具体子目录', r)
        self.deny('Grep', path=ZK, pattern='x')
        self.deny('Grep', path='/q/示例/persona', pattern='x')
        self.deny('Grep', cwd='Q:\\', pattern='x')
        self.deny('Grep', cwd='Q:\\示例', path='persona', pattern='x')
        self.allow('Grep', path=OTHER, pattern='x')
        self.allow('Grep', cwd=OTHER, pattern='TODO', glob='**/*.py')
        self.allow('Grep', path='Q:\\示例\\其他', pattern='x')

    def test_bridge_glob_ancestor(self):
        # ** 通配：persona 下任何目录都可能含 _bridge，递归搜索一律拒绝（宁严勿漏）
        self.deny('Grep', path=ZK + '\\公开', pattern='x')
        self.allow('Grep', path='Q:\\示例\\personal', pattern='x')

    def test_glob_tool(self):
        self.deny('Glob', path='Q:\\示例', pattern='**/*.md')
        self.deny('Glob', cwd='Q:\\', pattern='*.md')
        self.deny('Glob', path='Q:\\示例', pattern='persona/**')
        self.deny('Glob', pattern='Q:/示例/persona/总控/私密/*')
        self.deny('Glob', pattern='/q/示例/**/*.json')
        self.allow('Glob', path=OTHER, pattern='src/**/*.py')
        self.allow('Glob', cwd=OTHER, pattern='**/*.md')
        self.allow('Glob', pattern='Q:/别的项目/**/*.md')

    def test_bash_recursive(self):
        deny = ['rg foo Q:/示例', 'rg foo', 'rg -n -g "*.md" foo /q/示例/persona', 'rg -e foo -e bar //q/示例',
                'rg --files /q/示例', 'grep -rn foo /q/示例', 'grep -R foo .', 'grep -r --include=*.py foo',
                'grep --recursive foo Q:/示例/persona/总控', 'find /q/示例 -name x', 'find . -name "*.md"',
                'find -L /q/示例/persona -type f', 'ls -R /q/示例', 'ls -laR', 'tree /q/示例', 'tree',
                'cp -r /q/示例/persona /tmp/bak', 'du -sh /q/示例/persona', 'cd /q/示例 && rg foo',
                'bash -c "grep -r x /q/示例"', 'echo a; grep -rl x Q:\\示例 | head']
        for c in deny:
            self.assertIsNotNone(self.bash(c, cwd='Q:\\'), c)
        allow = ['ls /q/示例/persona/总控', 'ls', 'ls -la', 'ls -r /q/示例', 'grep foo /q/示例/a.txt',
                 'grep -n foo Q:/示例/persona/总控/README.md', 'cat /q/示例/README.md',
                 'find /q/示例 -maxdepth 1 -name x', 'rg foo /q/别的项目', 'find /q/别的项目/src -name x',
                 'grep -i foo a.txt', 'tree -L 1 /q/示例']
        for c in allow:
            self.assertIsNone(self.bash(c, cwd='Q:\\'), c)

    def test_bash_other_project(self):
        for c in ['rg TODO', 'rg TODO src', 'grep -rn TODO .', 'find 子目录 -name x', 'find . -name "*.py"',
                  'ls -R', 'tree src', 'cp -r src build']:
            self.assertIsNone(self.bash(c, cwd=OTHER), c)

    def test_powershell_recursive(self):
        deny = ['Get-ChildItem -Recurse Q:\\示例', 'Get-ChildItem Q:\\示例 -Recurse -Filter *.md',
                'gci -r', 'gci -Path Q:\\示例\\persona -rec', 'dir -Recurse Q:\\示例', 'ls -r Q:\\示例',
                'Get-ChildItem -Path Q:\\示例 -Recurse | Select-String x', 'Get-ChildItem Q:\\示例 -Depth 3',
                'cmd /c dir /s Q:\\示例', 'cmd /c "dir /b /s Q:\\示例"', 'dir /s', 'findstr /s foo *.txt',
                'findstr /s /i foo Q:\\示例\\*.md', 'Select-String -Path Q:\\示例\\* -Pattern x -Recurse',
                'Copy-Item Q:\\示例\\persona C:\\bak -Recurse', 'robocopy Q:\\示例 C:\\bak /mir',
                'powershell -Command "gci -r Q:\\示例"', 'Set-Location Q:\\示例; gci -r']
        for c in deny:
            self.assertIsNotNone(self.ps(c, cwd='Q:\\'), c)
        allow = ['Get-ChildItem Q:\\示例\\persona\\总控', 'dir Q:\\示例', 'Get-ChildItem', 'gci -File',
                 'Get-Content Q:\\示例\\persona\\总控\\README.md', 'Select-String -Path Q:\\别的项目\\*.md -Pattern x',
                 'Get-ChildItem -Recurse Q:\\别的项目', 'findstr foo Q:\\示例\\a.txt']
        for c in allow:
            self.assertIsNone(self.ps(c, cwd='Q:\\'), c)


class AncestorAllow(Base):
    guard_cfg = {'deny_paths': [DENY], 'ancestor_search': 'allow'}

    def test_allow_mode(self):
        self.allow('Grep', cwd='Q:\\', pattern='x')
        self.allow('Glob', path='Q:\\示例', pattern='**/*.md')
        self.assertIsNone(self.bash('rg foo /q/示例'))
        self.deny('Read', file_path=DENY + '\\a')


class DenyPathOnly(Base):
    """只有 deny_paths（没有 ** 通配）时，禁区兄弟目录里的递归搜索放行。"""
    guard_cfg = {'deny_paths': [DENY]}

    def test_sibling_search(self):
        self.allow('Grep', path=ZK + '\\公开', pattern='x')
        self.assertIsNone(self.bash('find 公开 -name x', cwd=ZK))
        self.assertIsNone(self.bash('rg foo 公开', cwd=ZK))
        self.assertIsNotNone(self.bash('rg foo', cwd=ZK))
        self.assertIsNotNone(self.bash('find . -name x', cwd=ZK))
        self.allow('Grep', path=ZK + '\\README.md', pattern='x')

    def test_relative_config_path(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, 'g.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump({'deny_paths': ['secret']}, f)
            cfg = guard.load_config(p)
            r = guard.evaluate({'tool_name': 'Read', 'tool_input': {'file_path': os.path.join(d, 'secret', 'a')},
                                'cwd': d}, cfg)
            self.assertIsNotNone(r)
            r = guard.evaluate({'tool_name': 'Read', 'tool_input': {'file_path': os.path.join(d, 'pub', 'a')},
                                'cwd': d}, cfg)
            self.assertIsNone(r)
        finally:
            os.remove(p)
            os.rmdir(d)


class Protect(Base):
    def p(self, rel):
        return os.path.join(self.root, rel)

    def test_edit_write(self):
        self.deny('Write', cwd=self.root, file_path=self.p('knowledge/generated/a.md'), content='x',
                  contains='只能经工具写')
        self.deny('Edit', cwd=self.root, file_path=self.p('knowledge\\decisions\\D-1.json'), old_string='a', new_string='b')
        self.deny('Write', cwd=self.root, file_path='knowledge/views/v.html', content='x')
        self.deny('NotebookEdit', cwd=self.root, notebook_path=self.p('knowledge/generated/n.ipynb'), new_source='x')
        self.allow('Write', cwd=self.root, file_path=self.p('knowledge/entries/e.md'), content='x')
        self.allow('Read', cwd=self.root, file_path=self.p('knowledge/generated/a.md'))
        self.allow('Grep', cwd=self.root, path=self.p('knowledge/generated'), pattern='x')

    def test_commands(self):
        deny = ['echo x > knowledge/generated/a.md', 'echo x >> knowledge/decisions/d.json',
                'rm knowledge/decisions/d.json', 'mv knowledge/views/a.html /tmp/', 'cp new.md knowledge/views/v.md',
                'sed -i s/a/b/ knowledge/generated/a.md', 'cat a | tee knowledge/generated/a.md', 'mv knowledge old',
                'touch knowledge/generated/x', 'rm knowledge/generated/*']
        for c in deny:
            r = self.bash(c, cwd=self.root)
            self.assertIsNotNone(r, c)
            self.assertIn('只能经工具写', r)
        allow = ['cat knowledge/generated/a.md', 'cp knowledge/views/v.md /tmp/', 'sed -n 1p knowledge/generated/a.md',
                 'ls knowledge/generated 2>/dev/null', 'grep -n x knowledge/decisions/d.json 2>&1 | head',
                 'python knowledge/tools/kb.py render > knowledge/generated/a.md',
                 'python knowledge/tools/kb.py decide --x 1', 'echo x > knowledge/entries/e.md', 'rm build/x.o']
        for c in allow:
            self.assertIsNone(self.bash(c, cwd=self.root), c)

    def test_powershell(self):
        for c in ['Set-Content knowledge/generated/a.md x', 'Set-Content -Path knowledge\\generated\\a.md -Value x',
                  "'x' | Out-File knowledge\\views\\a.html", 'Add-Content knowledge/decisions/d.json x',
                  'Remove-Item knowledge\\generated\\a.md', 'Move-Item knowledge\\views\\a.html C:\\t\\',
                  'Copy-Item a.md -Destination knowledge\\views\\a.md']:
            self.assertIsNotNone(self.ps(c, cwd=self.root), c)
        for c in ['Get-Content knowledge\\generated\\a.md', 'Copy-Item knowledge\\views\\a.html C:\\t\\',
                  'python knowledge\\tools\\kb.py render | Out-File knowledge\\generated\\a.md']:
            self.assertIsNone(self.ps(c, cwd=self.root), c)


class DenyCommands(Base):
    def test_custom(self):
        r = self.bash('git stash')
        self.assertEqual(r, '不用 git stash')

    def test_template_defaults(self):
        # 这条测的是模板出厂的缺省配置。项目生成以后会填自己的禁区、改自己的禁用命令，那时这里的断言就不该再成立，所以只在模板仓库里跑。
        with open(TEMPLATE_PROJECT, encoding='utf-8-sig') as f:
            if '{{PROJECT_NAME}}' not in f.read():
                self.skipTest('只在模板仓库里跑：这里的 project.json 已经是某个项目自己的配置')
        cfg = guard.load_config(TEMPLATE_PROJECT)
        self.assertEqual(cfg['deny'], [])

        def ev(tool, cmd):
            return guard.evaluate({'tool_name': tool, 'tool_input': {'command': cmd}, 'cwd': OTHER}, cfg)
        for c in ['rm -rf build', 'rm -r -f x', 'rm -fr x', 'rm -f -r x', 'rm --recursive x', 'sudo rm -Rf /tmp/x',
                  'cd a && rm -rf b', 'git stash', 'git stash pop', 'git -C x stash', 'git reset --hard',
                  'git reset --hard HEAD~1', 'git clean -fd', 'git clean -f', 'git clean --force -d']:
            self.assertIsNotNone(ev('Bash', c), c)
        for c in ['Remove-Item -Recurse -Force x', 'Remove-Item x -Recurse', 'rm x -r', 'ri -rec x',
                  'cmd /c rd /s /q x', 'rmdir /s x', 'del /s x -recurse']:
            self.assertIsNotNone(ev('PowerShell', c), c)
        for c in ['rm a.txt', 'rm -f a.txt', 'git rm -r --cached x', 'git stash list', 'git reset HEAD~1',
                  'git clean -n', 'ls -R', 'grep -rn rm src', 'firm -r x', 'rm a.txt; ls -R']:
            self.assertIsNone(ev('Bash', c), c)
        for c in ['Remove-Item x.txt', 'Get-ChildItem -Recurse', 'rd x']:
            self.assertIsNone(ev('PowerShell', c), c)
        r = ev('Bash', 'rm -rf x')
        self.assertIn('递归删除', r)
        # 薄核心不带保护路径；装了 kb 模块才把生成物目录登记进 guard（module.json 的 guard）
        gen = os.path.join(os.path.dirname(TEMPLATE_PROJECT), 'knowledge', 'generated', 'x.md')
        self.assertIsNone(guard.evaluate({'tool_name': 'Write', 'tool_input': {'file_path': gen}, 'cwd': OTHER}, cfg))
        lib = os.environ.get('MODULES_LIBRARY') or os.path.join(HERE, '..', '..', '..', 'modules')
        kb_meta = os.path.join(lib, 'kb', 'module.json')
        if not os.path.isfile(kb_meta):
            self.skipTest('找不到 kb 模块（MODULES_LIBRARY）')
        with open(kb_meta, encoding='utf-8') as f:
            kb_guard = json.load(f)['guard']
        with open(TEMPLATE_PROJECT, encoding='utf-8-sig') as f:
            pj = json.load(f)
        for k, items in kb_guard.items():
            pj['guard'][k] = pj['guard'].get(k, []) + items
        with tempfile.TemporaryDirectory() as td:
            merged = os.path.join(td, 'project.json')
            with open(merged, 'w', encoding='utf-8') as f:
                json.dump(pj, f, ensure_ascii=False)
            cfg2 = guard.load_config(merged)
        gen2 = os.path.join(td, 'knowledge', 'generated', 'x.md')
        self.assertIsNotNone(guard.evaluate({'tool_name': 'Write', 'tool_input': {'file_path': gen2}, 'cwd': OTHER}, cfg2))


class Process(Base):
    """端到端：真的起进程，看输出格式和耗时。"""

    def run_guard(self, payload, cfg=None):
        data = payload if isinstance(payload, bytes) else json.dumps(_host_event(payload), ensure_ascii=False).encode('utf-8')
        t = time.perf_counter()
        p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', cfg or self.cfg_path], input=data,
                           capture_output=True, timeout=10)
        return p, time.perf_counter() - t

    def assert_denied(self, p):
        self.assertEqual(p.returncode, 2)
        out = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(out['schema'], 'synapse-host-decision/1')
        self.assertEqual(out['decision'], 'deny')
        return out

    def assert_unavailable(self, p):
        out = self.assert_denied(p)
        self.assertEqual(out['reason'], 'invalid event or unavailable guard configuration')

    def test_deny_format(self):
        p, dt = self.run_guard({'tool_name': 'Read', 'tool_input': {'file_path': DENY + '\\a'}, 'cwd': OTHER})
        out = self.assert_denied(p)
        self.assertIn('是禁区', out['reason'])
        self.assertLess(dt, 0.5)

    def test_allow_is_explicit(self):
        p, dt = self.run_guard({'tool_name': 'Bash', 'tool_input': {'command': 'ls -la'}, 'cwd': OTHER})
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(out['schema'], 'synapse-host-decision/1')
        self.assertEqual(out['decision'], 'allow')
        self.assertLess(dt, 0.5)

    def test_bad_input_denies(self):
        p, _ = self.run_guard(b'not json{')
        self.assert_unavailable(p)

    def test_missing_config_denies(self):
        p, _ = self.run_guard({'tool_name': 'Read', 'tool_input': {'file_path': DENY}},
                              cfg=os.path.join(self.root, 'nope.json'))
        self.assert_unavailable(p)

    def test_broken_config_denies(self):
        bad = os.path.join(self.root, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('{"guard": [')
        p, _ = self.run_guard({'tool_name': 'Read', 'tool_input': {'file_path': 'a'}}, cfg=bad)
        self.assert_unavailable(p)

    def test_bad_regex_config_denies(self):
        bad = os.path.join(self.root, 'badre.json')
        with open(bad, 'w', encoding='utf-8') as f:
            json.dump({'deny_commands': [{'pattern': '(', 'reason': 'x'}]}, f)
        p, _ = self.run_guard({'tool_name': 'Bash', 'tool_input': {'command': 'ls'}}, cfg=bad)
        self.assert_unavailable(p)

    def test_whole_file_config(self):
        g = os.path.join(self.root, 'privacy.json')
        with open(g, 'w', encoding='utf-8') as f:
            json.dump({'deny_paths': [DENY], 'ancestor_search': 'deny'}, f, ensure_ascii=False)
        p, _ = self.run_guard({'tool_name': 'Bash', 'tool_input': {'command': 'cat /q/示例/persona/总控/私密/a'},
                               'cwd': OTHER}, cfg=g)
        self.assertIn('是禁区', self.assert_denied(p)['reason'])

    def test_bare_event_is_refused(self):
        raw = json.dumps({'tool_name': 'Read', 'tool_input': {'file_path': 'public.txt'}, 'cwd': OTHER}).encode('utf-8')
        p, _ = self.run_guard(raw)
        self.assert_unavailable(p)

    def test_wrong_schema_or_source_is_refused(self):
        row = _host_event({'tool_name': 'Read', 'tool_input': {'file_path': 'public.txt'}, 'cwd': OTHER})
        for key, value in [('schema', 'unsupported/1'), ('source', 'untrusted')]:
            p, _ = self.run_guard(dict(row, **{key: value}))
            self.assert_unavailable(p)


if __name__ == '__main__':
    unittest.main()
