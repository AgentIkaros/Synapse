"""协作开关的测试：个人项目照旧；开了协作才有正式表述必填、原话只存本机、上云检查、协作日志和扫描。临时目录里跑。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloudsafe  # noqa: E402
import decisions as dec  # noqa: E402
import fixture_shop  # noqa: E402
import kb  # noqa: E402
import worklog  # noqa: E402

SV = {'statement': '演示端口固定为 8080。', 'values': '端口 8080；适用本地演示'}


def proj_json(root, **extra):
    data = {'name': '演示', 'slug': 'demo', **extra}
    (Path(root) / 'project.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmp.name) / 'p'
        self.root, self.ids = fixture_shop.make(self.proj)
        os.environ.pop('KB_PRIVATE_DIR', None)

    def tearDown(self):
        os.environ.pop('KB_PRIVATE_DIR', None)
        self.tmp.cleanup()


class Personal(Base):
    def test_decide_without_statement_keeps_quote_in_record(self):
        r = dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='就八零八零吧')
        raw = Path(r['path']).read_text(encoding='utf-8')
        self.assertIn('就八零八零吧', raw)
        self.assertFalse((self.root / '_private').exists())
        self.assertEqual(worklog.all_rows(self.proj), [])           # 个人项目不记协作日志
        self.assertFalse((self.proj / 'collab').exists())

    def test_collab_only_commands_refuse(self):
        with self.assertRaisesRegex(ValueError, '没装 collab 模块'):
            worklog.scan(self.proj)
        with self.assertRaisesRegex(ValueError, '没装 collab 模块'):
            dec.migrate_private(self.root)

    def test_personal_index_has_no_log_pages(self):
        kb.build(self.root)
        idx = self.root / 'views' / 'index'
        self.assertTrue((idx / 'by-decision.md').is_file())
        self.assertFalse((idx / 'by-file.md').exists())


class Collab(Base):
    def setUp(self):
        super().setUp()
        self.priv = Path(self.tmp.name) / 'private-outside'
        self.cdir = Path(self.tmp.name) / 'shared-area'
        self.cdir.mkdir()
        os.environ['KB_PRIVATE_DIR'] = str(self.priv)
        proj_json(self.proj, modules={'collab': {'version': '1.0.0', 'config': {'dir': str(self.cdir), 'member': 'm1'}}})

    def test_statement_and_values_required(self):
        with self.assertRaisesRegex(ValueError, '--statement'):
            dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='q', values='x')
        with self.assertRaisesRegex(ValueError, '--values'):
            dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='q', statement='x')

    def test_quote_goes_private_and_log_in_collab_area(self):
        r = dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='就八零八零吧', **SV)
        raw = Path(r['path']).read_text(encoding='utf-8')
        self.assertNotIn('就八零八零吧', raw)
        self.assertIn('"local_ref"', raw)
        self.assertIn('就八零八零吧', (self.priv / f'{r["id"]}.md').read_text(encoding='utf-8'))
        self.assertTrue(list((self.cdir / 'log').glob('*.jsonl')))
        self.assertTrue(any(r['id'] in x['decisions'] for x in worklog.all_rows(self.proj)))

    def test_oral_and_local_path_refused(self):
        with self.assertRaisesRegex(ValueError, 'CLOUD_REFUSED'):
            dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='q',
                       statement='就八零八零吧，好吧', values='8080')
        with self.assertRaisesRegex(ValueError, 'CLOUD_REFUSED'):
            dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='coordinator', basis='见 D:/x/y.md', **SV)

    def test_private_dir_inside_collab_refused(self):
        os.environ['KB_PRIVATE_DIR'] = str(self.cdir / 'p')
        with self.assertRaisesRegex(ValueError, 'PRIVATE_DIR_BAD'):
            dec.decide(self.root, topic='demo/port', new_topic='端口', title='8080', authority='user', quote='q', **SV)

    def test_old_records_error_until_migrated(self):
        _, _, errors, _, _ = kb.validate_all(self.root)
        self.assertTrue(any('user_quote' in e for e in errors))
        res = dec.migrate_private(self.root)
        self.assertIn(self.ids['coupon'], res['ids'])
        raw = Path(next(r for r in dec.load(self.root)[0] if r['id'] == self.ids['coupon'])['record_path']).read_text(encoding='utf-8')
        self.assertNotIn('别叠加', raw)
        self.assertIn('# 正式表述', raw)
        self.assertIn('别叠加', (self.priv / f'{self.ids["coupon"]}.md').read_text(encoding='utf-8'))
        _, _, errors, _, _ = kb.validate_all(self.root)
        self.assertEqual(errors, [])

    def test_marker_and_cloudcheck(self):
        self.assertEqual(cloudsafe.scan_text('摘录：好吧这样 cloudsafe:ok', root=self.proj), [])
        (self.cdir / 'a.md').write_text('# 说明\n用户原话：就这样\n', encoding='utf-8')
        (self.cdir / 'b.md').write_text('# 说明\n门槛 99 元。\n', encoding='utf-8')
        bad = cloudsafe.check_files(self.cdir, ['a.md', 'b.md'])
        self.assertEqual(list(bad), ['a.md'])

    def test_scan_only_collab_area(self):
        self.assertTrue(worklog.scan(self.proj)['baseline'])
        (self.proj / 'docs' / 'SPEC.md').write_text('个人区手改', encoding='utf-8')     # 个人区：不管
        (self.cdir / 'plan.md').write_text('# 协作区手改\n', encoding='utf-8')
        res = worklog.scan(self.proj)
        self.assertEqual([u['file'] for u in res['unknown']], ['plan.md'])
        (self.cdir / 'plan.md').write_text('# 协作区手改\n再改\n', encoding='utf-8')
        worklog.backfill(self.proj, 'plan.md', '补登：成员手改计划', human=True)
        self.assertEqual(worklog.scan(self.proj)['unknown'], [])

    def test_index_pages_with_log_and_chain(self):
        dec.migrate_private(self.root)
        kb.build(self.root)
        idx = self.root / 'views' / 'index'
        for name in ('by-decision.md', 'by-topic.md', 'by-file.md', 'by-person.md', 'by-date.md', 'inbox.md', 'tasks.md', 'README.md'):
            self.assertTrue((idx / name).is_file(), name)
        page = (idx / 'by-decision.md').read_text(encoding='utf-8')
        self.assertIn(f'版本链：{self.ids["ship59"]} → {self.ids["ship99"]}（现行）', page)
        self.assertNotIn('生成时间', page)


class LegacyCollab(Base):
    def test_old_collab_switch_still_counts(self):
        cdir = Path(self.tmp.name) / 'old-shared'
        cdir.mkdir()
        proj_json(self.proj, collab={'enabled': True, 'dir': str(cdir)})
        self.assertTrue(cloudsafe.enabled(self.proj))
        self.assertEqual(cloudsafe.collab_dir(self.proj), cdir.resolve())


class Find(Base):
    def test_find_by_status_topic(self):
        recs, _ = dec.load(self.root)
        rows = worklog.find(self.proj, recs, status='superseded', kinds=['decision'])
        self.assertEqual([r['id'] for r in rows], [self.ids['ship59']])
        rows = worklog.find(self.proj, recs, topic='release', kinds=['decision'])
        self.assertEqual(len(rows), 2)


if __name__ == '__main__':
    unittest.main()
