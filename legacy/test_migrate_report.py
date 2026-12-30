"""migrate_report.py 的测试：在临时目录里搭一个虚构的旧项目（示例网店），不碰任何真实项目。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / 'modules' / 'kb' / 'root' / 'knowledge' / 'tools'      # 知识库工具在 kb 模块里
for _p in (HERE.parent / 'template' / 'knowledge' / 'tools', HERE.parent / 'tools', TOOLS):   # 核心共享库、评测用的虚构数据
    sys.path.insert(0, str(_p))
import fixture_shop  # noqa: E402

SCRIPT = HERE / 'migrate_report.py'


class MigrateReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.root, _ = fixture_shop.make(base / 'shop')
        cls.proj = cls.root.parent
        # 与实际中性工程相同的协议和声明，仍由被测程序检查，不能跳过。
        source = HERE.parent / 'template' / '.synapse'
        host = cls.proj / '.synapse'
        host.mkdir()
        shutil.copyfile(source / 'host_protocol.py', host / 'host_protocol.py')
        cfg = json.loads((source / 'host.json').read_text(encoding='utf-8'))
        cfg.update(project_root=cls.proj.as_posix(), events={})
        (host / 'host.json').write_text(json.dumps(cfg), encoding='utf-8')
        # 一条来源在“内部”目录里的条目，摘录故意写错：只要脚本去读了原文就会多一个“摘录在原文里找不到”
        (cls.proj / 'docs' / 'secret').mkdir(parents=True)
        (cls.proj / 'docs' / 'secret' / 'note.md').write_text('# 内部\n\n## 口令\n真正的内容在这里。\n', encoding='utf-8')
        entry = {'id': 'fact-secret-note', 'title': '内部说明里的约定', 'kind': 'fact', 'status': 'confirmed', 'scope': ['内部'],
                 'aliases': [], 'tags': [], 'updated': '2025-01-01', 'relations': [],
                 'sources': [{'path': 'docs/secret/note.md', 'heading': '口令', 'quote': '原文里没有这句话', 'evidence': 'documentation'}]}
        (cls.root / 'entries' / 'fact-secret-note.md').write_text('---\n' + json.dumps(entry, ensure_ascii=False) + '\n---\n# 结论\n有一条约定。\n',
                                                                  encoding='utf-8')
        # 规则写在项目外的协作目录里，和项目根的 AGENTS.md 有一行重复
        rule = '- 退款一律原路退回，不走线下转账，谁来说都不行。\n'
        (cls.proj / 'AGENTS.md').write_text('# 规则\n\n' + rule, encoding='utf-8')
        cls.collab = base / 'shop-arch'
        (cls.collab / 'sub').mkdir(parents=True)
        (cls.collab / '派活规则.md').write_text('# 派活规则\n\n' + rule + '- 另一条只在这里出现的规则，凑够长度用的。\n', encoding='utf-8')
        (cls.collab / 'sub' / '更深一层.md').write_text(rule, encoding='utf-8')
        (cls.collab / '角色.md').write_text('# 角色\n\n' + rule, encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_report(self, *args):
        return subprocess.run([sys.executable, '-I', '-X', 'utf8', str(SCRIPT), str(self.root), *args],
                              capture_output=True, timeout=120, stdin=subprocess.DEVNULL)

    def report(self, *args):
        p = self.run_report(*args)
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace')[-800:])
        return json.loads(p.stdout.decode('utf-8'))

    def quote_errors(self, rep):
        return rep['新版校验_不加迁移配置']['按原因'].get('摘录在原文里找不到', 0)

    def test_without_deny_the_source_is_read(self):
        rep = self.report('--no-user-level-deny')
        self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 0)
        self.assertEqual(self.quote_errors(rep), 1)

    def test_report_only_uses_bundled_implementations(self):
        host = self.proj / '.synapse'
        protocol = host / 'host_protocol.py'
        hooks = host / 'hooks'
        hooks.mkdir()
        guard = hooks / 'guard.py'
        original = protocol.read_bytes()
        try:
            for file in (protocol, guard):
                file.write_text('raise AssertionError("project code must not run")\n', encoding='utf-8')
            rep = self.report('--deny', 'docs/secret')
            self.assertEqual(rep['status'], 'SOURCE_ACCESS_REQUIRED')
            self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 1)
            self.assertEqual(self.quote_errors(rep), 0)
        finally:
            protocol.write_bytes(original)
            guard.unlink(missing_ok=True)
            hooks.rmdir()

    def test_missing_protocol_rejected(self):
        protocol = self.proj / '.synapse' / 'host_protocol.py'
        original = protocol.read_bytes()
        try:
            protocol.unlink()
            p = self.run_report()
            self.assertEqual(p.returncode, 2)
            self.assertIn(b'UNMANAGED_HOST', p.stderr)
            self.assertEqual(p.stdout, b'')
        finally:
            protocol.write_bytes(original)

    def test_trial_query_only_writes_a_fresh_external_directory(self):
        def snapshot():
            return {p.relative_to(self.proj): p.read_bytes() if p.is_file() else None
                    for p in self.proj.rglob('*')}
        before = snapshot()
        trial = self.proj.parent / 'trial'
        rep = self.report('--trial', str(trial), '--query', '包邮门槛是多少')
        db = trial / 'generated' / 'index.sqlite'
        self.assertEqual(Path(rep['试建索引']['位置']), db)
        self.assertTrue(any(s.startswith('fact-free-shipping｜') for s in rep['试查'][0]['前几条']))
        old = db.read_bytes()
        for target in (trial, self.proj / 'trial'):
            p = self.run_report('--trial', str(target))
            self.assertEqual(p.returncode, 2)
            self.assertIn(b'trial must be a new external directory', p.stderr)
        self.assertEqual(db.read_bytes(), old)
        self.assertEqual(snapshot(), before)

    def test_deny_path_relative_to_project_root(self):
        rep = self.report('--deny', 'docs/secret')
        self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 1)
        self.assertEqual(self.quote_errors(rep), 0)
        self.assertNotIn('真正的内容', json.dumps(rep, ensure_ascii=False))

    def test_deny_glob(self):
        rep = self.report('--deny', '**/secret/**')
        self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 1)

    def test_deny_config_file(self):
        cfg = Path(self.tmp.name) / 'privacy.json'
        cfg.write_text(json.dumps({'deny_paths': [str(self.proj / 'docs' / 'secret')]}), encoding='utf-8')
        rep = self.report('--deny-config', str(cfg))
        self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 1)
        self.assertIn(str(cfg.resolve()), rep['禁区']['用了哪些守卫配置'])

    def test_old_project_guard_is_picked_up(self):
        pj = self.proj / 'project.json'
        pj.write_text(json.dumps({'guard': {'deny_paths': ['docs/secret']}}), encoding='utf-8')
        try:
            rep = self.report()
        finally:
            pj.unlink()
        self.assertEqual(rep['禁区']['来源在禁区里、没有读的'], 1)

    def test_user_level_config_is_applied_by_default(self):
        rep = self.report()
        user_level = HERE.parent / 'user-level' / 'privacy_guard.json'
        if user_level.is_file():
            self.assertIn(str(user_level), rep['禁区']['用了哪些守卫配置'])
        self.assertNotIn(str(user_level), self.report('--no-user-level-deny')['禁区']['用了哪些守卫配置'])

    def test_rule_docs_default_misses_the_collab_dir(self):
        rep = self.report()
        self.assertEqual(rep['规则散落']['在两份以上文档里重复出现的规则行'], 0)

    def test_rule_docs_directory_and_file(self):
        rep = self.report('--rule-docs', str(self.collab))
        seen = rep['规则散落']['查了哪些文件']
        self.assertTrue(any(x.endswith('派活规则.md') for x in seen))
        self.assertTrue(any(x.endswith('角色.md') for x in seen))
        self.assertFalse(any('更深一层' in x for x in seen))          # 目录只取第一层
        self.assertEqual(rep['规则散落']['在两份以上文档里重复出现的规则行'], 1)
        rep = self.report('--rule-docs', str(self.collab / 'sub' / '更深一层.md'))
        self.assertEqual(rep['规则散落']['在两份以上文档里重复出现的规则行'], 1)

    def test_rule_docs_in_denied_place_are_not_read(self):
        rep = self.report('--rule-docs', str(self.collab), '--deny', str(self.collab))
        self.assertEqual(rep['规则散落']['在禁区里没读的'], 1)
        self.assertFalse(any('派活规则' in x for x in rep['规则散落']['查了哪些文件']))

    def test_leaves_no_cache_in_template(self):
        self.report()
        self.assertFalse(list(TOOLS.glob('__pycache__')))


if __name__ == '__main__':
    unittest.main()
