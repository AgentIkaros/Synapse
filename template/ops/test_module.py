# synapse-neutral-sync-tests/2
"""module.py 的测试：临时项目 + 临时模块库，装、更新、卸，看 AGENTS.md 和 project.json 回到原样。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'module.py'
AGENTS = '# 示例\n\n## 协作\n\n- 一条规则。\n\n## 遇到这些事，读这些\n\n| a | b |\n'


class ModuleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.root, self.lib = t / 'proj', t / 'lib'
        (self.root / 'ops').mkdir(parents=True)
        shutil.copy(SRC, self.root / 'ops' / 'module.py')
        (self.root / 'AGENTS.md').write_text(AGENTS, encoding='utf-8')
        self.pj = {'name': '示例', 'python': sys.executable, 'template_root': str(t / 'nowhere')}
        (self.root / 'project.json').write_text(json.dumps(self.pj, ensure_ascii=False), encoding='utf-8')
        (self.root / '.synapse').mkdir()
        shutil.copyfile(SRC.parents[1] / '.synapse' / 'host_protocol.py', self.root / '.synapse' / 'host_protocol.py')
        (self.root / 'HOST.md').write_text('Neutral project instructions.\n',encoding='utf-8')
        (self.root / '.synapse' / 'host.json').write_text(json.dumps({'schema':'synapse-host-config/1','project_root':self.root.as_posix(),'automatic_host_binding':False,'documents':['AGENTS.md','HOST.md'],'events':{}}),encoding='utf-8')
        self.make_module('1.0.0', '第一版规则')

    def tearDown(self):
        self.tmp.cleanup()

    def make_module(self, version, rule):
        m = self.lib / 'demo-mod'
        (m / 'tools').mkdir(parents=True, exist_ok=True)
        (m / 'RULES.md').write_text(f'# 规则\n{rule}\n用 {{{{PYTHON}}}} 跑\n', encoding='utf-8')
        (m / 'tools' / 'x.py').write_text('print(1)\n', encoding='utf-8')
        (m / 'module.json').write_text(json.dumps({'name': 'demo-mod', 'version': version, 'summary': '演示模块',
                                                   'files': ['RULES.md', 'tools/x.py'], 'config': {'a': 1, 'b': 'x'}}, ensure_ascii=False),
                                       encoding='utf-8')

    def run_cmd(self, *args):
        env = dict(os.environ, MODULES_LIBRARY=str(self.lib))
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'module.py'), *args], capture_output=True, env=env, timeout=30)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def pjson(self):
        return json.loads((self.root / 'project.json').read_text(encoding='utf-8'))

    def test_install_update_uninstall_roundtrip(self):
        rc, out, _ = self.run_cmd('list')
        self.assertIn('- demo-mod —— 演示模块 —— 未装', out)
        rc, out, err = self.run_cmd('install', 'demo-mod')
        self.assertEqual(rc, 0, err)
        self.assertFalse((self.root / '.synapse' / '__pycache__').exists())
        rules = (self.root / 'modules' / 'demo-mod' / 'RULES.md').read_text(encoding='utf-8')
        self.assertNotIn('{{PYTHON}}', rules)
        agents = (self.root / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('modules/demo-mod/RULES.md', agents)
        self.assertLess(agents.index('modules:begin'), agents.index('## 遇到这些事'))
        self.assertEqual(self.pjson()['modules']['demo-mod']['version'], '1.0.0')
        conf = self.pjson()
        conf['modules']['demo-mod']['config']['a'] = 99          # 用户填过的值
        (self.root / 'project.json').write_text(json.dumps(conf, ensure_ascii=False), encoding='utf-8')
        self.make_module('1.1.0', '第二版规则')
        rc, out, _ = self.run_cmd('status', '--brief')
        self.assertIn('不是最新（1.0.0 → 1.1.0）', out)
        rc, out, err = self.run_cmd('install', 'demo-mod')
        self.assertEqual(rc, 0, err)
        self.assertIn('第二版规则', (self.root / 'modules' / 'demo-mod' / 'RULES.md').read_text(encoding='utf-8'))
        self.assertTrue((self.root / 'modules' / 'demo-mod' / 'RULES.md.bak-1.0.0').is_file())
        self.assertEqual(self.pjson()['modules']['demo-mod']['config']['a'], 99)
        self.assertEqual((self.root / 'AGENTS.md').read_text(encoding='utf-8').count('modules/demo-mod/RULES.md'), 1)
        rc, out, _ = self.run_cmd('status', '--brief')
        self.assertEqual(out.strip(), '')
        rc, out, err = self.run_cmd('uninstall', 'demo-mod')
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.root / 'AGENTS.md').read_text(encoding='utf-8'), AGENTS)      # 一行都不多
        self.assertNotIn('modules', self.pjson())
        self.assertFalse((self.root / 'modules' / 'demo-mod').exists())
        self.assertTrue(list((self.root / 'modules' / '_removed').glob('demo-mod-*')))

    def test_setup_runs_isolated_without_bytecode(self):
        module = self.lib / 'demo-mod'
        meta = module / 'module.json'
        doc = json.loads(meta.read_text(encoding='utf-8'))
        doc['setup'] = 'setup.py'
        doc['files'].append('setup.py')
        meta.write_text(json.dumps(doc), encoding='utf-8')
        (module / 'setup.py').write_text(
            'import sys\nassert sys.flags.isolated and sys.dont_write_bytecode\nprint("checked", sys.argv[1])\n',
            encoding='utf-8')
        rc, out, err = self.run_cmd('install', 'demo-mod')
        self.assertEqual(rc, 0, err)
        self.assertIn('checked install', out)

    def test_list_scans_library(self):
        extra = self.lib / 'new-mod'                      # 只有 module.json 的新模块，不改任何别的地方也会列出
        extra.mkdir()
        (extra / 'module.json').write_text(json.dumps({'name': 'new-mod', 'version': '0.1.0', 'summary': '新加的模块'}, ensure_ascii=False), encoding='utf-8')
        (self.lib / 'bare').mkdir()
        (self.lib / 'bare' / 'module.json').write_text('{"name": "bare", "version": "0.1.0"}', encoding='utf-8')
        rc, out, err = self.run_cmd('install', 'demo-mod')
        self.assertEqual(rc, 0, err)
        rc, out, _ = self.run_cmd('list')
        self.assertEqual(rc, 0)
        self.assertIn('- demo-mod —— 演示模块 —— 已装 1.0.0', out)
        self.assertIn('- new-mod —— 新加的模块 —— 未装', out)
        self.assertIn('- bare —— （module.json 缺一句话简介 summary）', out)
        rows = json.loads(self.run_cmd('list', '--json')[1])['modules']
        self.assertEqual([r['name'] for r in rows], ['bare', 'demo-mod', 'new-mod'])

    def test_unknown_module(self):
        rc, _, err = self.run_cmd('install', 'no-such')
        self.assertEqual(rc, 1)
        self.assertIn('没有模块', err)

    def root_module(self, name, requires=(), detect=None, agents=None, hooks=None, project=None, files=None):
        d = self.lib / name
        for rel, text in (files or {f'ops/{name}.py': 'print(1)\n'}).items():
            p = d / 'root' / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding='utf-8')
        (d / 'root' / 'ops' / f'test_{name}.py').write_text('x\n', encoding='utf-8')     # 测试留在模板里
        m = {'name': name, 'version': '1.0.0', 'summary': f'{name} 模块', 'requires': list(requires), 'root': True}
        if detect:
            m['detect'] = detect
        if agents:
            (d / 'AGENTS.part.md').write_text(agents, encoding='utf-8')
            m['agents'] = 'AGENTS.part.md'
            m['agents_marker'] = agents.splitlines()[1][2:12]
        if hooks:
            m['hooks'] = hooks
        if project:
            m['project'] = project
        (d / 'module.json').write_text(json.dumps(m, ensure_ascii=False), encoding='utf-8')

    def test_root_tests_dir_installed(self):
        # tests/ 目录里的测试随模块装进项目；root 下其余位置的 test_*.py 仍留在模板里
        self.root_module('with-tests', files={'ops/wt/tool.py': 'print(1)\n',
                                              'ops/wt/tests/test_tool.py': 'import unittest\n'})
        rc, out, err = self.run_cmd('install', 'with-tests')
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.root / 'ops' / 'wt' / 'tests' / 'test_tool.py').is_file())
        self.assertFalse((self.root / 'ops' / 'test_with-tests.py').exists())

    def test_requires_groups_root_hooks_agents(self):
        (self.root / 'AGENTS.md').write_text('# 示例\n\n## 协作\n\n<!-- modules:协作 -->\n<!-- /modules:协作 -->\n', encoding='utf-8')
        self.root_module('base-a', agents='## 协作\n- 用 base-a 回报\n', project={'aconf': {'x': 1}},
                         hooks={'tool.after':[{'id':'base-a.after','handler':'{{PROJECT_ROOT_FWD}}/ops/base-a.py','args':[],'timeout_s':5}]})
        self.root_module('top-b', requires=['base-a'])
        (self.lib / '_groups').mkdir()
        (self.lib / '_groups' / 'g1.json').write_text(json.dumps({'summary': '一组', 'modules': ['top-b', 'demo-mod']}, ensure_ascii=False), encoding='utf-8')
        rc, out, err = self.run_cmd('install', 'top-b')
        self.assertEqual(rc, 0, err)
        self.assertIn('依赖', out)                                     # 先装依赖并说明
        self.assertTrue((self.root / 'ops' / 'base-a.py').is_file())
        self.assertFalse((self.root / 'ops' / 'test_base-a.py').exists())
        self.assertEqual(sorted(self.pjson()['modules']), ['base-a', 'top-b'])
        self.assertEqual(self.pjson()['aconf'], {'x': 1})
        st = (self.root / '.synapse' / 'host.json').read_text(encoding='utf-8')
        self.assertIn(self.root.as_posix() + '/ops/base-a.py', st)
        self.assertIn('- 用 base-a 回报', (self.root / 'AGENTS.md').read_text(encoding='utf-8'))
        rc, out, _ = self.run_cmd('uninstall', 'base-a')
        self.assertEqual(rc, 1)
        self.assertIn('top-b', out)                                     # 有依赖，拒绝
        rc, out, err = self.run_cmd('install-group', 'g1')
        self.assertEqual(rc, 0, err)
        self.assertIn('demo-mod', self.pjson()['modules'])
        rc, out, _ = self.run_cmd('list')
        self.assertIn('- g1 —— 一组 —— top-b、demo-mod（已全装）', out)
        for n in ('top-b', 'base-a'):
            rc, out, err = self.run_cmd('uninstall', n)
            self.assertEqual(rc, 0, out + err)
        self.assertFalse((self.root / 'ops' / 'base-a.py').exists())
        self.assertTrue(list((self.root / 'modules' / '_removed').glob('base-a-*/root/ops/base-a.py')))
        self.assertNotIn('base-a', (self.root / '.synapse' / 'host.json').read_text(encoding='utf-8'))
        self.assertNotIn('用 base-a 回报', (self.root / 'AGENTS.md').read_text(encoding='utf-8'))

    def test_no_hooks_switch(self):
        hook = {'tool.after':[{'id':'hk-e.after','handler':'{{PROJECT_ROOT_FWD}}/ops/hk-e.py','args':[],'timeout_s':5}]}
        self.root_module('hk-e', hooks=hook)
        self.root_module('hk-f', requires=['hk-e'], hooks={'tool.after': [dict(hook['tool.after'][0], id='hk-f.after', handler='{{PROJECT_ROOT_FWD}}/ops/hk-f.py')]})
        settings = self.root / '.synapse' / 'host.json'
        rc, out, err = self.run_cmd('install', 'hk-f', '--no-hooks')
        self.assertEqual(rc, 0, err)
        self.assertFalse(settings.exists() and 'hk-' in settings.read_text(encoding='utf-8'))     # 依赖也不登记
        self.assertEqual(self.pjson()['modules']['hk-e']['hooks'], 'off')
        self.assertEqual(self.pjson()['modules']['hk-f']['hooks'], 'off')
        rc, out, err = self.run_cmd('install', 'hk-e')                                            # 更新时照记下的状态办
        self.assertFalse(settings.exists() and 'hk-e' in settings.read_text(encoding='utf-8'))
        rc, out, err = self.run_cmd('hooks', 'hk-e', 'on')
        self.assertEqual(rc, 0, err)
        self.assertIn('ops/hk-e.py', settings.read_text(encoding='utf-8'))
        self.assertNotIn('hooks', self.pjson()['modules']['hk-e'])
        rc, out, err = self.run_cmd('hooks', 'hk-e', 'off')
        self.assertNotIn('hk-e', settings.read_text(encoding='utf-8'))
        rc, out, err = self.run_cmd('hooks', 'demo-mod', 'on')
        self.assertEqual(rc, 1)                                                                   # 没装的不能开

    def test_legacy_files_count_as_installed(self):
        self.root_module('old-c', detect=['ops/old-c.py'], agents='## 协作\n- 旧规则 old-c 回报\n')
        self.root_module('new-d', requires=['old-c'])
        (self.root / 'ops' / 'old-c.py').write_text('print("项目自己的版本")\n', encoding='utf-8')
        (self.root / 'AGENTS.md').write_text(AGENTS.replace('- 一条规则。', '- 旧规则 old-c 回报'), encoding='utf-8')
        rc, out, _ = self.run_cmd('list')
        self.assertIn('- old-c —— old-c 模块 —— 已装（旧项目，文件在）', out)
        rc, out, _ = self.run_cmd('uninstall', 'old-c')
        self.assertEqual(rc, 1)                                         # 没登记的旧文件不动
        self.assertTrue((self.root / 'ops' / 'old-c.py').is_file())
        rc, out, err = self.run_cmd('install', 'new-d')
        self.assertEqual(rc, 0, err)
        self.assertNotIn('old-c', self.pjson()['modules'])              # 依赖已在，不重装
        self.assertIn('项目自己的版本', (self.root / 'ops' / 'old-c.py').read_text(encoding='utf-8'))
        rc, out, err = self.run_cmd('install', 'old-c')                 # 登记：项目自己的同名文件不覆盖，模块版另存；AGENTS 已有规则不重复加
        self.assertEqual(rc, 0, err)
        self.assertIn('项目自己的版本', (self.root / 'ops' / 'old-c.py').read_text(encoding='utf-8'))
        self.assertEqual((self.root / 'ops' / 'old-c.py.old-c-1.0.0').read_text(encoding='utf-8'), 'print(1)\n')
        self.assertIn('old-c.py.old-c-1.0.0', out)
        rc, out, _ = self.run_cmd('status', '--brief')
        self.assertIn('项目自己的版本', out)                              # 开工自检也提示
        self.assertEqual((self.root / 'AGENTS.md').read_text(encoding='utf-8').count('旧规则 old-c 回报'), 1)
        rc, out, err = self.run_cmd('uninstall', 'new-d')
        rc, out, err = self.run_cmd('uninstall', 'old-c')               # 卸载：项目自己的文件留在原地，挪走的是另存的模块版
        self.assertEqual(rc, 0, out + err)
        self.assertTrue((self.root / 'ops' / 'old-c.py').is_file())
        self.assertFalse((self.root / 'ops' / 'old-c.py.old-c-1.0.0').exists())
        rc, out, err = self.run_cmd('install', 'old-c', '--overwrite')  # 用户确认要换：旧的改名 .bak 留着
        self.assertTrue((self.root / 'ops' / 'old-c.py.bak-旧项目').is_file())
        self.assertEqual((self.root / 'ops' / 'old-c.py').read_text(encoding='utf-8'), 'print(1)\n')

    def test_update_replaces_own_unchanged_files_only(self):
        self.root_module('own-g', files={'ops/own-g.py': 'v1\n', 'ops/own-g2.py': 'a1\n'})
        rc, out, err = self.run_cmd('install', 'own-g')
        (self.root / 'ops' / 'own-g2.py').write_text('项目改过\n', encoding='utf-8')
        self.root_module('own-g', files={'ops/own-g.py': 'v2\n', 'ops/own-g2.py': 'a2\n'})
        m = json.loads((self.lib / 'own-g' / 'module.json').read_text(encoding='utf-8'))
        m['version'] = '1.1.0'
        (self.lib / 'own-g' / 'module.json').write_text(json.dumps(m), encoding='utf-8')
        rc, out, err = self.run_cmd('install', 'own-g')
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.root / 'ops' / 'own-g.py').read_text(encoding='utf-8'), 'v2\n')         # 上次装的、没改过：更新
        self.assertEqual((self.root / 'ops' / 'own-g2.py').read_text(encoding='utf-8'), '项目改过\n')  # 项目改过：不覆盖
        self.assertEqual((self.root / 'ops' / 'own-g2.py.own-g-1.1.0').read_text(encoding='utf-8'), 'a2\n')


    def test_missing_protocol_refused_without_write(self):
        (self.root / '.synapse' / 'host_protocol.py').unlink()
        before = (self.root / 'project.json').read_bytes()
        rc, out, err = self.run_cmd('install', 'demo-mod')
        self.assertEqual(rc, 1)
        self.assertIn('UNMANAGED_HOST: neutral project required', err)
        self.assertEqual((self.root / 'project.json').read_bytes(), before)
        self.assertFalse((self.root / 'modules' / 'demo-mod').exists())

    def test_unknown_host_marker_refused_without_write(self):
        marker=self.root/'.unsupported-host'
        marker.mkdir()
        before=(self.root/'project.json').read_bytes()
        rc,out,err=self.run_cmd('install','demo-mod')
        self.assertNotEqual(rc,0)
        self.assertIn('UNMANAGED_HOST: unreviewed integration entry', err)
        self.assertEqual((self.root/'project.json').read_bytes(),before)
        self.assertFalse((self.root/'modules'/'demo-mod').exists())

    def test_neutral_event_config_schema(self):
        self.root_module('neutral-hook',hooks={'tool.after':[{'id':'neutral.after','handler':'{{PROJECT_ROOT_FWD}}/ops/neutral-hook.py','args':[],'timeout_s':5}]})
        rc,out,err=self.run_cmd('install','neutral-hook')
        self.assertEqual(rc,0,out+err)
        rc,out,err=self.run_cmd('rebuild')
        self.assertEqual(rc,0,out+err)
        doc=json.loads((self.root/'.synapse'/'host.json').read_text(encoding='utf-8'))
        self.assertEqual(doc['schema'],'synapse-host-config/1')
        self.assertIn('tool.after',doc['events'])
        self.assertEqual(len(doc['events']['tool.after']), 1)
        self.assertEqual(doc['events']['tool.after'][0]['id'],'neutral.after')

    def test_unsupported_host_schema_refused_without_write(self):
        host=self.root/'.synapse'/'host.json'
        host.write_text(json.dumps({'schema':'unsupported-host/0','events':{}}),encoding='utf-8')
        before=(self.root/'project.json').read_bytes()
        rc,out,err=self.run_cmd('install','demo-mod')
        self.assertNotEqual(rc,0)
        self.assertIn('UNMANAGED_HOST: unsupported integration format', err)
        self.assertEqual((self.root/'project.json').read_bytes(),before)
        self.assertFalse((self.root/'modules'/'demo-mod').exists())


if __name__ == '__main__':
    unittest.main()
