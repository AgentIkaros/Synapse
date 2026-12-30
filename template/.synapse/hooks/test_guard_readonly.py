"""guard.py “只读路径”的测试：别的项目的会话可以读、可以运行里面的脚本，不能写；维护它的会话（项目目录在豁免目录里）不受限。

路径全用虚构盘符 Q:，只做字符串比对，不访问文件系统。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard  # noqa: E402

GUARD = os.path.join(HERE, 'guard.py')
TPL = 'Q:\\模板'
MINE = 'Q:\\我的项目'
REASON = '是模板正本，只读'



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

class Readonly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg_path = os.path.join(cls.tmp.name, 'project.json')
        with open(cls.cfg_path, 'w', encoding='utf-8') as f:
            json.dump({'guard': {'readonly_paths': [TPL + '\\**'], 'readonly_exempt_when_project_in': [TPL],
                                 'readonly_reason': REASON, 'protect_paths': ['knowledge/generated/**'],
                                 'protect_allow_commands': ['kb.py']}}, f, ensure_ascii=False)
        cls.cfg = guard.load_config(cls.cfg_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self._old = os.environ.pop('SYNAPSE_PROJECT_ROOT', None)

    def tearDown(self):
        os.environ.pop('SYNAPSE_PROJECT_ROOT', None)
        if self._old is not None:
            os.environ['SYNAPSE_PROJECT_ROOT'] = self._old

    def ev(self, tool, cwd=MINE, project=None, **ti):
        if project:
            os.environ['SYNAPSE_PROJECT_ROOT'] = project
        return guard.evaluate({'tool_name': tool, 'tool_input': ti, 'cwd': cwd}, self.cfg)

    def denied(self, tool, **kw):
        r = self.ev(tool, **kw)
        self.assertIsInstance(r, str, f'应拒绝：{tool} {kw}')
        self.assertIn(REASON, r)

    def allowed(self, tool, **kw):
        self.assertIsNone(self.ev(tool, **kw), f'应放行：{tool} {kw}')

    def test_other_project_cannot_write_template(self):
        self.denied('Write', file_path=TPL + '\\template\\AGENTS.md', content='x')
        self.denied('Edit', file_path='Q:/模板/README.md', old_string='a', new_string='b')
        self.denied('Write', file_path=TPL + '\\新文件.md', content='x')
        self.denied('Bash', command='echo x > /q/模板/template/AGENTS.md')
        self.denied('Bash', command='cp mine.py /q/模板/tools/scaffold.py')
        self.denied('Bash', command="sed -i 's/a/b/' /q/模板/template/HOST.md")
        self.denied('PowerShell', command='Set-Content -Path Q:\\模板\\README.md -Value x')
        self.denied('PowerShell', command='Remove-Item Q:\\模板\\legacy\\MIGRATION.md')
        self.denied('Bash', command='mv /q/模板/template /q/模板/template.bak')

    def test_cd_into_template_does_not_help(self):
        self.denied('Bash', command='cd /q/模板 && echo x > README.md')
        self.denied('Write', cwd=TPL, project=MINE, file_path='README.md', content='x')      # 壳里 cd 进去了，项目目录仍是自己的

    def test_other_project_can_read_run_and_copy_out(self):
        self.allowed('Read', file_path=TPL + '\\README.md')
        self.allowed('Grep', pattern='x', path=TPL)
        self.allowed('Bash', command='cat /q/模板/legacy/MIGRATION.md')
        self.allowed('PowerShell', command="powershell -NoProfile -ExecutionPolicy Bypass -File Q:\\模板\\tools\\new_project.ps1 -Name 新项目 -Path Q:\\我的项目 -Slug mine")
        self.allowed('Bash', command='python /q/模板/legacy/migrate_report.py /q/我的项目/knowledge > report.json')
        self.allowed('Bash', command='cp /q/模板/template/knowledge/tools/kb.py /q/我的项目/knowledge/tools/kb.py')
        self.allowed('Write', file_path=MINE + '\\AGENTS.md', content='x')

    def test_maintainer_session_is_exempt(self):
        self.allowed('Write', cwd=TPL, file_path=TPL + '\\template\\AGENTS.md', content='x')
        self.allowed('Write', cwd=MINE, project=TPL, file_path=TPL + '\\template\\AGENTS.md', content='x')
        self.allowed('Bash', cwd=TPL + '\\template', command='echo x > AGENTS.md')

    def test_project_dir_env_beats_cwd(self):
        # 环境变量说这是别的项目的会话：即使 hook 输入的 cwd 在模板里也不豁免
        self.denied('Write', cwd=TPL, project=MINE, file_path=TPL + '\\README.md', content='x')

    def test_similar_name_is_not_the_template(self):
        self.allowed('Write', file_path='Q:\\模板2\\README.md', content='x')
        self.allowed('Write', file_path='Q:\\我的项目\\模板\\README.md', content='x')

    def test_own_protect_paths_still_work(self):
        r = self.ev('Write', file_path='knowledge/generated/x.json', cwd=os.path.dirname(self.cfg_path), content='{}')
        self.assertIsInstance(r, str)
        self.assertIn('只能经工具写', r)

    def test_no_readonly_config_means_no_rule(self):
        path = os.path.join(self.tmp.name, 'plain.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'deny_paths': []}, f)
        cfg = guard.load_config(path)
        self.assertIsNone(guard.evaluate({'tool_name': 'Write', 'tool_input': {'file_path': TPL + '\\a.md', 'content': 'x'}, 'cwd': MINE}, cfg))

    def test_cli_uses_project_dir_env(self):
        event = {'tool_name': 'Write', 'tool_input': {'file_path': TPL + '\\README.md', 'content': 'x'}, 'cwd': TPL}
        env = dict(os.environ, SYNAPSE_PROJECT_ROOT=MINE)
        p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', self.cfg_path],
                           input=json.dumps(_host_event(event, project_root=MINE), ensure_ascii=False).encode('utf-8'),
                           capture_output=True, timeout=20, env=env)
        out = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(out['decision'], 'deny')
        self.assertIn(REASON, out['reason'])
        env = dict(os.environ, SYNAPSE_PROJECT_ROOT=TPL)
        p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', self.cfg_path],
                           input=json.dumps(_host_event(event, project_root=TPL), ensure_ascii=False).encode('utf-8'),
                           capture_output=True, timeout=20, env=env)
        self.assertEqual(json.loads(p.stdout.decode('utf-8'))['decision'], 'allow')
        # A tool's shell directory cannot change the trusted project identity.
        p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', self.cfg_path],
                           input=json.dumps(_host_event(event, project_root=TPL), ensure_ascii=False).encode('utf-8'),
                           capture_output=True, timeout=20, env=dict(os.environ, SYNAPSE_PROJECT_ROOT=MINE))
        self.assertEqual(json.loads(p.stdout.decode('utf-8'))['decision'], 'deny')


OLD = 'Q:\\旧库'
OLD_REASON = '旧库已冻结，只读'
NEW = 'Q:\\新库'


class ReadonlyGit(unittest.TestCase):
    """只读区里的 git：按 git 实际作用的仓库判断（cwd、cd、git -C、--git-dir），读命令放行，写命令拦。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg_path = os.path.join(cls.tmp.name, 'project.json')
        with open(cls.cfg_path, 'w', encoding='utf-8') as f:
            json.dump({'guard': {'readonly_paths': [{'path': OLD + '\\**', 'reason': OLD_REASON}, TPL + '\\**'],
                                 'readonly_exempt_when_project_in': [TPL], 'readonly_reason': REASON}}, f, ensure_ascii=False)
        cls.cfg = guard.load_config(cls.cfg_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self._old = os.environ.pop('SYNAPSE_PROJECT_ROOT', None)
        os.environ['SYNAPSE_PROJECT_ROOT'] = NEW

    def tearDown(self):
        os.environ.pop('SYNAPSE_PROJECT_ROOT', None)
        if self._old is not None:
            os.environ['SYNAPSE_PROJECT_ROOT'] = self._old

    def run_cmd(self, cmd, cwd=NEW, tool='Bash'):
        return guard.evaluate({'tool_name': tool, 'tool_input': {'command': cmd}, 'cwd': cwd}, self.cfg)

    def denied(self, cmd, cwd=NEW, tool='Bash', reason=OLD_REASON):
        r = self.run_cmd(cmd, cwd, tool)
        self.assertIsInstance(r, str, f'应拒绝：{cmd}（cwd={cwd}）')
        self.assertIn(reason, r)

    def allowed(self, cmd, cwd=NEW, tool='Bash'):
        self.assertIsNone(self.run_cmd(cmd, cwd, tool), f'应放行：{cmd}（cwd={cwd}）')

    # 问题 1：git 写命令
    def test_git_write_commands_in_readonly_repo(self):
        for c in ('git -C /q/旧库 add -A', 'git -C /q/旧库 commit -m x', 'git -C Q:/旧库 checkout main',
                  'git -C Q:\\旧库 reset --hard', 'git -C /q/旧库 stash', 'git -C /q/旧库 stash push', 'git -C /q/旧库 gc',
                  'git -C /q/旧库 fetch', 'git -C /q/旧库 tag v1', 'git -C /q/旧库 branch 新分支', 'git -C /q/旧库 branch -D main',
                  'git -C /q/旧库 hash-object -w a.txt', 'git -C /q/旧库 config user.name x', 'git -C "Q:\\旧库" commit -m x',
                  'git -C /q/旧库 --no-optional-locks commit -m x', 'git -C /q/旧库 some-alias'):
            self.denied(c)

    def test_status_needs_no_optional_locks(self):
        self.denied('git -C /q/旧库 status')
        self.denied('git -C /q/旧库 status --porcelain')
        self.allowed('git --no-optional-locks -C /q/旧库 status --porcelain')
        self.allowed('git -C /q/旧库 --no-optional-locks status')

    def test_git_read_commands_allowed(self):
        for c in ('git -C /q/旧库 --no-optional-locks diff', 'git -C /q/旧库 log --oneline -5', 'git -C /q/旧库 show HEAD',
                  'git -C /q/旧库 ls-files', 'git -C /q/旧库 rev-parse HEAD', 'git -C /q/旧库 branch', 'git -C /q/旧库 branch -a',
                  'git -C /q/旧库 branch --contains HEAD', 'git -C /q/旧库 stash list', 'git -C /q/旧库 tag -l',
                  'git -C /q/旧库 hash-object a.txt', 'git -C /q/旧库 cat-file --batch-check', 'git -C /q/旧库 count-objects -v',
                  'git -C /q/旧库 config --get user.name', 'git -C /q/旧库 remote -v', 'git --version'):
            self.allowed(c)

    # 问题 2：cwd、cd X &&、git -C、--git-dir 决定目标仓库
    def test_session_cwd_in_readonly_repo(self):
        self.denied('git checkout -- .', cwd=OLD)
        self.denied('git commit -m x', cwd=OLD + '\\子目录')
        self.denied('git status', cwd=OLD)
        self.allowed('git --no-optional-locks status', cwd=OLD)
        self.allowed('git log -1', cwd=OLD)

    def test_cd_then_git(self):
        self.denied('cd /q/旧库 && git gc')
        self.denied('cd Q:/旧库; git add .')
        self.denied('Set-Location Q:\\旧库; git status', tool='PowerShell')
        self.denied('pushd /q/旧库 && git reset --hard')
        self.denied('bash -c "cd /q/旧库 && git commit -m x"')
        self.denied('cd /q && git -C 旧库 commit -m x')        # -C 相对 cwd
        self.allowed('cd /q/旧库 && git --no-optional-locks status')

    def test_git_dir_option(self):
        self.denied('git --git-dir=/q/旧库/.git commit -m x')
        self.denied('git --work-tree /q/旧库 checkout .')
        self.allowed('git --git-dir=/q/旧库/.git log -1')

    def test_cwd_readonly_but_git_C_elsewhere(self):
        self.allowed('git -C /q/新库 commit -m x', cwd=OLD)
        self.allowed('cd /q/新库 && git add .', cwd=OLD)

    # 问题 3：按路径给原因；缺省话术不默许运行脚本
    def test_per_path_reason(self):
        self.denied('git -C /q/旧库 commit -m x', reason=OLD_REASON)
        r = self.run_cmd('echo x > /q/旧库/a.txt')
        self.assertIn(OLD_REASON, r)
        r = guard.evaluate({'tool_name': 'Write', 'tool_input': {'file_path': OLD + '\\a.txt', 'content': 'x'}, 'cwd': NEW}, self.cfg)
        self.assertIn(OLD_REASON, r)
        r = guard.evaluate({'tool_name': 'Write', 'tool_input': {'file_path': TPL + '\\a.txt', 'content': 'x'}, 'cwd': NEW}, self.cfg)
        self.assertIn(REASON, r)
        self.assertNotIn(OLD_REASON, r)

    def test_default_reason_does_not_invite_running_scripts(self):
        cfg = guard.build_config({'readonly_paths': [OLD + '\\**']}, self.tmp.name)
        r = guard.evaluate({'tool_name': 'Bash', 'tool_input': {'command': 'git -C /q/旧库 commit -m x'}, 'cwd': NEW}, cfg)
        self.assertIsInstance(r, str)
        self.assertIn('只读', r)
        self.assertNotIn('可以运行', r)
        self.assertIn('不要在里面运行脚本', guard.DEFAULT_READONLY_REASON)

    # 问题 4：提到只读路径、git 写操作作用于别的仓库，不误拦
    def test_mention_but_other_repo(self):
        self.allowed('git -C /q/新库 commit -m "冻结 Q:/旧库 之前的补丁"')
        self.allowed('git -C /q/新库 add docs/旧库清单.md && git -C /q/新库 commit -m 记录')
        self.allowed('git --no-optional-locks -C /q/旧库 status && git -C /q/新库 commit -m x')
        self.allowed('git -C /q/旧库 --no-optional-locks diff > /q/新库/patch.diff')
        self.allowed('git clone /q/旧库 /q/新库/副本')
        self.allowed('cat /q/旧库/README.md && git add . && git commit -m x')
        self.denied('git -C /q/新库 commit -m x && git -C /q/旧库 commit -m y')

    def test_maintainer_exempt_for_git(self):
        os.environ['SYNAPSE_PROJECT_ROOT'] = TPL
        self.allowed('git -C /q/模板 commit -m x', cwd=TPL)

    def test_cli_version(self):
        p = subprocess.run([sys.executable, GUARD, '--version'], capture_output=True, timeout=20)
        self.assertEqual(p.stdout.decode().strip(), guard.GUARD_VERSION)


if __name__ == '__main__':
    unittest.main()
