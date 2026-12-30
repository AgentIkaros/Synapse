"""知识库核心的测试：用虚构的“示例网店”（fixture_shop.py），在临时目录里跑，不碰真实项目。"""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decisions as dec  # noqa: E402
import agi_decisions as agi_dec  # noqa: E402
import fixture_shop  # noqa: E402
import kb  # noqa: E402
import search  # noqa: E402


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root, cls.ids = fixture_shop.make(Path(cls.tmp.name) / 'shop')
        kb._CONFIG_CACHE.clear()
        cls.built = kb.build(cls.root)
        cls.conf = kb.cfg(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def q(self, text, **kw):
        kw.setdefault('log', False)
        return search.query(self.root, text, conf=self.conf, **kw)

    def ids_of(self, res):
        return [x['id'] for x in res['results']]


class BuildAndValidate(Base):
    def test_build_clean(self):
        self.assertEqual(self.built['stats']['entries'], len(fixture_shop.ENTRIES))
        self.assertEqual(self.built['stats']['decisions'], 7)
        self.assertEqual(self.built['warnings'], [])

    def test_current_page_two_layers(self):
        cur = (self.root / 'decisions' / 'CURRENT.md').read_text(encoding='utf-8')
        self.assertIn(self.ids['ship99'], cur)
        self.assertNotIn(self.ids['ship59'], cur)          # 被覆盖的不在一览里
        self.assertNotIn('九十九', cur)                    # 一览不带原话
        page = (self.root / 'views' / 'decisions' / 'pricing-shipping.md').read_text(encoding='utf-8')
        self.assertIn('包邮改成九十九吧', page)            # 话题页带原话（个人项目）
        self.assertIn('包邮门槛提高到满 99 元', page)       # 写了正式表述的也带上
        self.assertFalse((self.root / '_private').exists())  # 个人项目不建私有目录
        self.assertIn(self.ids['ship59'], page)            # 话题页带沿革

    def test_decide_links_entries(self):
        head = json.loads((self.root / 'entries' / 'fact-coupon-no-stack.md').read_text(encoding='utf-8')[4:].split('\n---\n', 1)[0])
        self.assertEqual(head['decisions'], [self.ids['coupon']])

    def test_decide_refuses_without_declaring(self):
        sv = {'statement': '包邮门槛改为满 199 元。', 'values': '包邮门槛 199 元'}
        with self.assertRaisesRegex(ValueError, 'DECIDE_REFUSED: 话题 pricing/shipping 已有现行决定'):
            dec.decide(self.root, topic='pricing/shipping', title='满 199 包邮', authority='user', quote='改成一百九十九', dry_run=True, **sv)
        with self.assertRaisesRegex(ValueError, '用户决定必须带原话'):
            dec.decide(self.root, topic='pricing/shipping', title='x', authority='user', dry_run=True, **sv)
        with self.assertRaisesRegex(ValueError, '不存在'):
            dec.decide(self.root, topic='pricing/shipping', title='x', authority='user', quote='y', supersedes=[self.ids['ship99']],
                       entries=['no-such-entry'], dry_run=True, **sv)

    def _check(self, entry_id, mutate):
        entries, _ = kb.load_entries(self.root)
        item = next(e for e in entries if e['id'] == entry_id)
        mutate(item)
        return kb.validate(entries, self.root, only={entry_id})

    def test_user_decision_needs_decision_id(self):
        errors, _, _ = self._check('fact-refund-window', lambda e: e.update(decisions=[]))
        self.assertTrue(any('decisions 字段' in x for x in errors))

    def test_decision_kind_refused(self):
        errors, _, _ = self._check('fact-backup', lambda e: e.update(kind='decision'))
        self.assertTrue(any('kb.py decide' in x for x in errors))

    def test_temporary_needs_expiry_and_cannot_replace_stable(self):
        errors, _, _ = self._check('fact-spring-banner', lambda e: e.pop('expires_at'))
        self.assertTrue(any('失效时间' in x for x in errors))

        def swap(e):
            e['relations'] = [{'type': 'supersedes', 'target': 'fact-old-shipping', 'reason': 't'}]
        errors, _, _ = self._check('fact-spring-banner', swap)
        self.assertTrue(any('一时的事实不能替代一直的' in x for x in errors))

    def test_program_review_warnings(self):
        _, warnings, _ = self._check('fact-backup', lambda e: e.update(title='目前数据库每日备份'))
        self.assertTrue(any('temporary_without_expiry' in x for x in warnings))
        _, warnings, _ = self._check('fact-backup', lambda e: e.update(title='数据库总是每日备份'))
        self.assertTrue(any('generalized' in x for x in warnings))
        _, warnings, _ = self._check('incident-oversell-20250312', lambda e: e.update(body='# 现象\n卖多了。'))
        self.assertTrue(any('incident_sections' in x for x in warnings))
        _, warnings, _ = self._check('fact-price-display', lambda e: e.update(title='目前价格按含税价展示'))
        self.assertFalse(any('temporary_without_expiry' in x for x in warnings))   # 写明 durability=stable 的不报

    def test_quote_must_be_in_source(self):
        def bad(e):
            e['sources'][0]['quote'] = '原文里没有这句话'
        errors, _, _ = self._check('fact-backup', bad)
        self.assertTrue(any('未在原文找到' in x for x in errors))

    def test_validate_only_ignores_others(self):
        entries, _ = kb.load_entries(self.root)
        next(e for e in entries if e['id'] == 'fact-backup')['kind'] = 'nonsense'
        errors, _, _ = kb.validate(entries, self.root, only={'fact-sms-quota'})
        self.assertEqual(errors, [])


class Query(Base):
    def test_compact_and_show(self):
        res = self.q('包邮门槛是多少')
        self.assertIn('fact-free-shipping', self.ids_of(res)[:2])     # 现行决定和条目都对，谁先都行
        first = res['results'][0]
        self.assertEqual(set(first) - {'named', 'coverage'}, {'id', 'type', 'kind', 'head', 'currency', 'title', 'gist', 'updated', 'score', 'via'})
        self.assertLess(len(json.dumps(res, ensure_ascii=False)), 4000)      # 两步取：第一步要短
        text = kb.show('fact-free-shipping', self.root, count=False)
        self.assertIn('满 99 元包邮，偏远地区除外。', text)
        self.assertIn('docs/SPEC.md', text.replace('\\', '/'))

    def test_hard_filter_superseded_and_withdrawn(self):
        self.assertNotIn('fact-old-shipping', self.ids_of(self.q('满 59 元包邮')))
        self.assertNotIn(self.ids['ship59'], self.ids_of(self.q('满 59 元包邮')))
        self.assertIn('fact-old-shipping', self.ids_of(self.q('满 59 元包邮', include_history=True)))
        self.assertNotIn(self.ids['night'], self.ids_of(self.q('只在夜里发版')))
        self.assertTrue(self.q('旧包邮门槛')['hidden'].get('history'))        # 点名也绕不过硬过滤，只提示有隐藏的

    def test_expired_hidden_by_default(self):
        res = self.q('盘点 在架商品')
        self.assertNotIn('snapshot-stock-20250601', self.ids_of(res))
        self.assertTrue(res['hidden'].get('expired'))
        res = self.q('盘点 在架商品', include_history=True)
        hit = next(x for x in res['results'] if x['id'] == 'snapshot-stock-20250601')
        self.assertIn('2025-06-01 当时', hit['head'])
        self.assertIn('已过有效期', hit['head'])

    def test_temporary_marked_with_date(self):
        hit = self.q('首页横幅')['results'][0]
        self.assertEqual(hit['id'], 'fact-spring-banner')
        self.assertIn('当时', hit['head'])

    def test_miss_says_so(self):
        res = self.q('跨境清关税率')
        self.assertTrue(res['miss'])
        self.assertIn('未命中', search.render_text(res))

    def test_long_spoken_sentence(self):
        res = self.q('那个，呃，我想问一下，就是咱们这个要是一直不付钱，对吧，订单多久会自动关闭')
        self.assertIn('fact-payment-timeout', self.ids_of(res)[:3])

    def test_decision_found_with_statement(self):
        res = self.q('优惠券能否叠加')
        hit = next(x for x in res['results'] if x['id'] == self.ids['coupon'])
        self.assertIn('只能使用一张优惠券', hit['gist'])

    def test_expand_brings_constraint(self):
        res = self.q('结算流程')
        self.assertEqual(self.ids_of(res)[0], 'module-checkout')
        self.assertNotIn('fact-coupon-no-stack', self.ids_of(res))
        extra = {x['id']: x for x in res['expanded']}
        self.assertIn('fact-coupon-no-stack', extra)
        self.assertEqual(extra['fact-coupon-no-stack']['rel'], 'constrains')
        self.assertIn('只接受一张券', extra['fact-coupon-no-stack']['reason'])
        self.assertLessEqual(len(res['expanded']), self.conf['search']['expand_quota'])
        self.assertEqual(self.q('结算流程', expand=False)['expanded'], [])

    def test_expand_respects_hard_filter_and_hub(self):
        res = self.q('包邮门槛', include_history=False)
        self.assertNotIn('fact-old-shipping', [x['id'] for x in res['expanded']])
        conf = json.loads(json.dumps(self.conf))
        conf['search']['hub_degree_max'] = 0
        self.assertEqual(search.query(self.root, '结算流程', conf=conf, log=False)['expanded'], [])

    def test_related_code_and_docs(self):
        res = self.q('结算流程')
        self.assertTrue(any(c['path'].endswith('src/checkout.py') for c in res['related_code']))
        res = self.q('灰度发版方案')
        self.assertTrue(any('PLAN_gray_release' in d['rel'] for d in res['related_docs']))

    def test_eval_set(self):
        off = search.evaluate(self.root, self.conf, expand=False)
        on = search.evaluate(self.root, self.conf, expand=True)
        self.assertGreaterEqual(off['hit@5'], 0.8)
        self.assertEqual(on['hit@5+外扩'], 1.0, on['misses'])
        self.assertGreater(on['hit@5+外扩'], off['hit@5+外扩'])     # 外扩题只有开了外扩才答得上
        self.assertEqual(on['应未命中答对'], '2/2')

    def test_usage_cooldown(self):
        self.assertTrue(search.note_usage(self.root, 'fact-backup'))
        self.assertFalse(search.note_usage(self.root, 'fact-backup'))
        self.assertEqual(search.usage_counts(self.root)['fact-backup'], 1)


class Inject(Base):
    def run_hook(self, prompt, session='s1'):
        return search.inject(self.root, {'prompt': prompt, 'session_id': session}, self.conf)

    def test_gate_reasons(self):
        ic = self.conf['inject']
        self.assertEqual(search.gate('好的', set(), ic), (False, 'ack'))
        self.assertEqual(search.gate('批准', set(), ic), (False, 'ack'))
        self.assertEqual(search.gate('好的呀', set(), ic), (False, 'ack'))
        self.assertEqual(search.gate('停', set(), ic), (False, 'command'))
        self.assertEqual(search.gate('', set(), ic), (False, 'empty'))
        self.assertEqual(search.gate('？？', set(), ic), (False, 'emoji'))
        self.assertEqual(search.gate('<system-reminder>x', set(), ic), (False, 'off_system'))
        self.assertEqual(search.gate('帮我把这个函数改短一点', set(), ic), (False, 'no_signal'))
        self.assertEqual(search.gate('之前是怎么说的', set(), ic), (True, 'cue'))
        self.assertEqual(search.gate('好的', {'x'}, ic), (True, 'name'))

    def test_inject_on_name_then_dedupe_then_reset(self):
        text, reason = self.run_hook('包邮门槛现在是多少来着')
        self.assertEqual(reason, 'name')
        self.assertIn('fact-free-shipping', text)
        self.assertLessEqual(text.count('\n- '), self.conf['inject']['max_items'])
        self.assertEqual(self.run_hook('包邮门槛现在是多少来着'), ('', 'deduped'))
        self.assertIn('fact-free-shipping', self.run_hook('包邮门槛现在是多少来着', session='s2')[0])     # 另一个会话不受影响
        search.reset_seen(self.root, 's1')
        self.assertIn('fact-free-shipping', self.run_hook('包邮门槛现在是多少来着')[0])

    def test_no_signal_means_no_injection(self):
        self.assertEqual(self.run_hook('帮我看看这段代码哪里慢', session='s3'), ('', 'no_signal'))
        self.assertEqual(self.run_hook('可以', session='s3'), ('', 'ack'))

    def test_cue_without_match_injects_nothing(self):
        self.assertEqual(self.run_hook('之前定过跨境清关的事吗', session='s4')[0], '')


class SourceDeny(unittest.TestCase):
    """来源落在禁区里的不读：脚本读文件不经过 hook，知识库工具要自己守。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root, _ = fixture_shop.make(Path(self.tmp.name) / 'shop')
        self.proj = self.root.parent
        (self.proj / 'docs' / 'secret').mkdir(parents=True)
        (self.proj / 'docs' / 'secret' / 'note.md').write_text('# 内部\n\n## 口令\n真正的内容在这里。\n', encoding='utf-8')
        # 这条的摘录是错的：只要工具去读了原文，就会报“摘录未在原文找到”
        entry = {'id': 'fact-secret-note', 'title': '内部说明里的约定', 'kind': 'fact', 'status': 'confirmed', 'scope': ['内部'],
                 'aliases': [], 'tags': [], 'updated': '2025-01-01', 'relations': [],
                 'sources': [{'path': 'docs/secret/note.md', 'heading': '口令', 'quote': '原文里没有这句话', 'evidence': 'documentation'}],
                 'code_refs': [{'path': 'docs/secret/gone.py'}]}
        (self.root / 'entries' / 'fact-secret-note.md').write_text('---\n' + json.dumps(entry, ensure_ascii=False) + '\n---\n# 结论\n有一条约定。\n',
                                                                   encoding='utf-8')
        self.reset()

    def tearDown(self):
        kb.EXTRA_DENY[:] = []
        kb.EXTRA_DENY_CONFIGS[:] = []
        self.reset()
        self.tmp.cleanup()

    def reset(self):
        kb._CONFIG_CACHE.clear()
        kb._DENY_CACHE.clear()

    def check(self):
        self.reset()
        entries, _ = kb.load_entries(self.root)
        errors, warnings, _ = kb.validate(entries, self.root, only={'fact-secret-note'})
        return errors, warnings

    def set_kb_config(self, **extra):
        path = self.root / 'kb-config.json'
        data = json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
        data.update(extra)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def assert_not_read(self, errors, warnings):
        self.assertEqual([e for e in errors if 'fact-secret-note' in e], [])
        hits = [w for w in warnings if w.startswith('[denied_source]')]
        self.assertEqual(len(hits), 1)
        self.assertIn('docs/secret/note.md', hits[0])
        self.assertNotIn('真正的内容', ' '.join(warnings))

    def test_without_deny_the_source_is_read(self):
        errors, warnings = self.check()
        self.assertTrue(any('未在原文找到' in e for e in errors))
        self.assertTrue(any('code_refs' in e for e in errors))

    def test_project_guard_deny_paths(self):
        (self.proj / 'project.json').write_text(json.dumps({'guard': {'deny_paths': ['docs/secret']}}), encoding='utf-8')
        self.assert_not_read(*self.check())

    def test_kb_config_source_deny_glob(self):
        self.set_kb_config(source_deny=['**/secret/**'])
        self.assert_not_read(*self.check())

    def test_another_guard_config_file(self):
        other = Path(self.tmp.name) / 'privacy.json'
        other.write_text(json.dumps({'deny_paths': [str(self.proj / 'docs' / 'secret')]}), encoding='utf-8')
        self.set_kb_config(source_deny_configs=[other.as_posix()])
        self.assert_not_read(*self.check())

    def test_missing_guard_config_stops_instead_of_reading(self):
        self.set_kb_config(source_deny_configs=[(Path(self.tmp.name) / 'nope.json').as_posix()])
        with self.assertRaisesRegex(ValueError, '^SOURCE_ACCESS_REQUIRED:'):
            self.check()

    def test_caller_supplied_deny(self):
        kb.EXTRA_DENY[:] = [str(self.proj / 'docs' / 'secret')]
        self.assert_not_read(*self.check())

    def test_show_does_not_locate_denied_source(self):
        kb.EXTRA_DENY[:] = [str(self.proj / 'docs' / 'secret')]
        self.reset()
        entries, _ = kb.load_entries(self.root)
        item = next(e for e in entries if e['id'] == 'fact-secret-note')
        with self.assertRaisesRegex(ValueError, '^SOURCE_ACCESS_REQUIRED:') as exc:
            kb.locate_sources(item, self.root)
        self.assertNotIn('真正的内容', str(exc.exception))
        self.assertNotIn('located_line', str(exc.exception))

    def test_build_skips_denied_source_and_keeps_it_out_of_manifest(self):
        (self.proj / 'project.json').write_text(json.dumps({'guard': {'deny_paths': ['docs/secret']}}), encoding='utf-8')
        self.reset()
        self.assert_not_read(*self.check())
        def published():
            return {p.name: p.read_bytes() for p in (self.root / 'generated').glob('*')
                    if p.name in ('manifest.json', 'index.sqlite')}
        before = published()
        with self.assertRaisesRegex(ValueError, '^SOURCE_ACCESS_REQUIRED:') as exc:
            kb.build(self.root)
        self.assertNotIn('真正的内容', str(exc.exception))
        self.assertEqual(before, published())
        if 'manifest.json' in before:
            manifest = json.loads(before['manifest.json'])
            self.assertFalse([k for k in manifest.get('sources', {}) if 'secret' in k])


class PathsAndControlChars(unittest.TestCase):
    """交接和方案目录可以配到别处；文件里混进控制字符要报出来。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root, _ = fixture_shop.make(Path(self.tmp.name) / 'shop')
        self.proj = self.root.parent
        self.collab = Path(self.tmp.name) / 'shop-arch'
        self.reset()

    def tearDown(self):
        kb.EXTRA_DENY[:] = []
        self.reset()
        self.tmp.cleanup()

    def reset(self):
        kb._CONFIG_CACHE.clear()
        kb._DENY_CACHE.clear()

    def configure(self, **paths):
        (self.proj / 'project.json').write_text(json.dumps({'paths': paths}, ensure_ascii=False), encoding='utf-8')
        self.reset()

    def make_collab(self):
        for day in ('20250103', '20250110'):
            (self.collab / '交接' / day).mkdir(parents=True)
            (self.collab / '交接' / day / 'coordinator.md').write_text(f'# 交接 {day}\n\n## 在途\n- 满减叠加规则还在谈。\n', encoding='utf-8')
        (self.collab / '交接' / '_sessions').mkdir()
        (self.collab / '交接' / '_sessions' / 'x.md').write_text('# 会话账\n', encoding='utf-8')
        (self.collab / '方案' / '运费改版').mkdir(parents=True)
        (self.collab / '方案' / '运费改版' / 'PLAN.md').write_text('# 运费改版方案\n\n## 偏远地区怎么算\n按重量阶梯。\n', encoding='utf-8')

    def test_defaults_are_under_knowledge(self):
        pp = kb.project_paths(self.root)
        self.assertEqual(pp['handover'], self.proj / 'knowledge' / 'handover')
        self.assertEqual(pp['plans'], self.proj / 'knowledge' / 'plans')
        self.assertIn('还没有交接', kb.paths_text(self.root))

    def test_configured_absolute_and_relative(self):
        self.make_collab()
        (self.proj / 'notes').mkdir()
        self.configure(handover=(self.collab / '交接').as_posix(), plans='notes')
        pp = kb.project_paths(self.root)
        self.assertEqual(pp['handover'], self.collab / '交接')
        self.assertEqual(pp['plans'], self.proj / 'notes')

    def test_overview_picks_latest_dated_handover_and_lists_topics(self):
        self.make_collab()
        self.configure(handover=(self.collab / '交接').as_posix(), plans=(self.collab / '方案').as_posix())
        o = kb.paths_overview(self.root)
        self.assertTrue(o['latest_handover'].endswith('20250110'))
        self.assertEqual(o['latest_handover_files'], ['coordinator.md'])
        self.assertEqual(o['plan_topics'], ['运费改版'])
        text = kb.paths_text(self.root)
        self.assertIn('20250110', text)
        self.assertIn('运费改版', text)
        self.assertNotIn(chr(92), text)             # 打印出来的路径是正斜杠

    def test_dated_file_names_also_count(self):
        (self.collab / '交接').mkdir(parents=True)
        (self.collab / '交接' / '交接-20250105.md').write_text('# a\n', encoding='utf-8')
        (self.collab / '交接' / '交接-2025-02-01.md').write_text('# b\n', encoding='utf-8')
        self.configure(handover=(self.collab / '交接').as_posix())
        self.assertTrue(kb.paths_overview(self.root)['latest_handover'].endswith('交接-2025-02-01.md'))

    def test_docs_in_configured_dirs_are_indexed(self):
        self.make_collab()
        self.configure(handover=(self.collab / '交接').as_posix(), plans=(self.collab / '方案').as_posix())
        rels = [d['rel'] for d in kb.load_docs(self.root)]
        self.assertTrue(any(r.endswith('方案/运费改版/PLAN.md') for r in rels))
        self.assertTrue(any(r.endswith('交接/20250110/coordinator.md') for r in rels))
        self.assertFalse(any('_sessions' in r for r in rels))
        kb.build(self.root)
        res = search.query(self.root, '运费改版 偏远地区', conf=kb.cfg(self.root), log=False)
        self.assertTrue(any('PLAN.md' in d['rel'] for d in res['related_docs']), res['related_docs'])

    def test_configured_dir_in_denied_zone_is_not_touched(self):
        self.make_collab()
        self.configure(handover=(self.collab / '交接').as_posix(), plans=(self.collab / '方案').as_posix())
        kb.EXTRA_DENY[:] = [str(self.collab)]
        self.reset()
        self.assertFalse([d for d in kb.load_docs(self.root) if 'shop-arch' in d['path']])
        o = kb.paths_overview(self.root)
        self.assertIsNone(o['latest_handover'])
        self.assertIn('禁区', o['handover_error'])

    def test_control_chars_in_entry_are_reported(self):
        path = self.root / 'entries' / 'fact-backup.md'
        raw = path.read_text(encoding='utf-8')
        path.write_text(raw.rstrip('\n') + '\n见 X:' + chr(0) + 'sample' + chr(7) + 'rchive 目录。\n', encoding='utf-8')
        entries, load_errors = kb.load_entries(self.root)
        self.assertEqual(load_errors, [])                              # 条目照样能加载，旧项目换了工具不至于建不了索引
        errors, warnings, _ = kb.validate(entries, self.root, only={'fact-backup'})
        self.assertTrue(any(w.startswith('[control_chars] fact-backup') and '正斜杠' in w for w in warnings), warnings)
        self.assertFalse([e for e in errors if 'control_chars' in e])
        path2 = self.root / 'kb-config.json'
        conf = json.loads(path2.read_text(encoding='utf-8-sig')) if path2.is_file() else {}
        path2.write_text(json.dumps(dict(conf, strict=['control_chars']), ensure_ascii=False), encoding='utf-8')
        self.reset()
        errors, warnings, _ = kb.validate(entries, self.root, only={'fact-backup'})
        self.assertTrue(any(e.startswith('[control_chars] fact-backup') for e in errors), errors)      # 项目可以把它升成错误

    def test_control_chars_in_doc_are_a_build_warning(self):
        (self.root / 'plans' / 'x').mkdir(parents=True)
        (self.root / 'plans' / 'x' / 'NOTE.md').write_text('# 说明\n\n路径 X:' + chr(0) + 'sample\n', encoding='utf-8')
        (self.root / 'plans' / 'x' / 'OK.md').write_text('# 正常\n\n路径 X:/demo/archive\n', encoding='utf-8')
        built = kb.build(self.root)
        hits = [w for w in built['warnings'] if w.startswith('[control_chars]')]
        self.assertEqual(len(hits), 1, built['warnings'])
        self.assertIn('plans/x/NOTE.md', hits[0])


class CoverageByChar(unittest.TestCase):
    """覆盖度按字算：跨词切出来的碎片不压低覆盖度；门槛扫描命令能跑。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root, cls.ids = fixture_shop.make(Path(cls.tmp.name) / 'shop')
        # 加一条条目，再加几条“碰巧含有跨词碎片”的条目：让“接重”“启服”这种碎片在库里存在但很少见
        def put(eid, title, body, aliases=()):
            entry = {'id': eid, 'title': title, 'kind': 'fact', 'status': 'confirmed', 'scope': ['运维'], 'aliases': list(aliases), 'tags': [],
                     'updated': '2025-01-01', 'relations': [],
                     'sources': [{'path': 'docs/OPS.md', 'heading': '发布', 'quote': '合并以后不要直接重启服务。', 'evidence': 'documentation'}]}
            (cls.root / 'entries' / f'{eid}.md').write_text('---\n' + json.dumps(entry, ensure_ascii=False) + '\n---\n# 结论\n' + body + '\n', encoding='utf-8')
        (cls.root.parent / 'docs').mkdir(exist_ok=True)
        (cls.root.parent / 'docs' / 'OPS.md').write_text('# 运维\n\n## 发布\n合并以后不要直接重启服务。\n', encoding='utf-8')
        put('fact-restart-after-merge', '发布以后服务怎么重启', '代码合并进主线以后，服务要不要重启由值班的人定；不能直接动手，先在演练机上跑一遍。')
        put('fact-noise-1', '对接重点客户的流程', '对接重点客户时先建群。')
        put('fact-noise-2', '开启服装类目的条件', '开启服装类目要先交保证金。')
        # 真正的词要在库里常见（权重低），碎片才显得稀罕（权重高）：加一批都提到这几个词的普通条目
        for i in range(40):
            put(f'fact-routine-{i:02d}', f'第 {i} 号例行巡检', '每周合并一次配置；服务有改动时在后台重启，不要直接改线上，记到巡检表里。')
        kb._CONFIG_CACHE.clear()
        kb._DENY_CACHE.clear()
        kb.build(cls.root)

    @classmethod
    def tearDownClass(cls):
        kb._CONFIG_CACHE.clear()
        cls.tmp.cleanup()

    def conf(self, **patch):
        c = json.loads(json.dumps(kb.cfg(self.root)))
        c['search'].update(patch)
        return c

    def cov(self, text, item_id, **patch):
        res = search.query(self.root, text, limit=20, conf=self.conf(min_coverage=0.0, rel_cutoff=0.0, **patch), expand=False, log=False)
        return next((x['coverage'] for x in res['results'] if x['id'] == item_id), None)

    def test_cover_units_follow_the_tokenizer(self):
        units = search.cover_units('直接重启 v2')
        self.assertEqual(units, [('v2',), ('直接',), ('直接', '接重'), ('接重', '重启'), ('重启',)])
        self.assertEqual(search.cover_units('做'), [('做',)])
        flat = {g for u in search.cover_units('合并后能不能直接重启服务') for g in u}
        self.assertEqual(flat, set(search.tokens('合并后能不能直接重启服务')))

    def test_fragments_between_words_do_not_drag_coverage_down(self):
        q = '合并后能不能直接重启服务'
        by_char = self.cov(q, 'fact-restart-after-merge', coverage_unit='char')
        by_token = self.cov(q, 'fact-restart-after-merge', coverage_unit='token')
        self.assertGreater(by_char, by_token)
        self.assertGreaterEqual(by_char, 0.55)
        self.assertLess(by_token, 0.55)
        hit = search.query(self.root, q, conf=self.conf(), expand=False, log=False)       # 缺省配置下查得到
        self.assertIn('fact-restart-after-merge', [x['id'] for x in hit['results']])

    def test_unrelated_question_still_misses(self):
        for q in ('火星基地建设预算', '公司年会抽奖规则怎么定'):
            self.assertTrue(search.query(self.root, q, conf=self.conf(), expand=False, log=False)['miss'], q)

    def test_default_is_char(self):
        self.assertEqual(kb.DEFAULT_CONFIG['search']['coverage_unit'], 'char')

    def test_sweep_reports_each_floor(self):
        rows, n_pos, n_neg = search.sweep(self.root, self.conf())
        self.assertEqual([r[0] for r in rows], list(search.SWEEP_FLOORS))
        self.assertEqual((n_pos, n_neg), (17, 2))
        hits = [r[1] for r in rows]
        self.assertEqual(hits, sorted(hits, reverse=True))         # 门槛越高，命中只会少不会多
        text = search.sweep_text(self.root, self.conf())
        self.assertIn('← 现在', text)
        self.assertIn('该未命中答对', text)


class AgiDecisionsAndHypothesis(unittest.TestCase):
    """hypothesis/experiment/refutes 与 agi-decisions 新建、更新、推翻、校验、检索、视图与图谱测试。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root, self.ids = fixture_shop.make(Path(self.tmp.name) / 'shop')
        kb._CONFIG_CACHE.clear()
        kb._DENY_CACHE.clear()
        (self.root.parent / 'docs' / 'EXP.md').write_text(
            '# 实验记录\n\n## 现象\n样本 A 命中率 62%，基线 50%。\n',
            encoding='utf-8',
        )

    def tearDown(self):
        kb._CONFIG_CACHE.clear()
        kb._DENY_CACHE.clear()
        self.tmp.cleanup()

    def _put_entry(self, eid, body_obj, text='# 结论\n测试。'):
        p = self.root / 'entries' / f'{eid}.md'
        p.write_text('---\n' + json.dumps(body_obj, ensure_ascii=False, indent=2) + '\n---\n' + text + '\n', encoding='utf-8')

    def _base_agi_payload(self, **patch):
        payload = {
            'title': '第 1 轮采用分组对照策略',
            'topic': 'exp/control',
            'agent': {'role': 'supervisor', 'model': 'synthetic-test-model', 'run_id': 'run-t1', 'round': 1},
            'project_scope': ['示例网店'],
            'trigger': '基线样本命中率偏低，需要分组验证',
            'inputs': [{'path': 'docs/EXP.md', 'quote': '样本 A 命中率 62%，基线 50%。'}],
            'options': [
                {'plan': '方案 A：分组对照', 'pros': '可隔离混杂因素', 'cons': '样本减半'},
                {'plan': '方案 B：直接全量调整', 'pros': '快', 'cons': '无对照'},
            ],
            'chosen': '方案 A：分组对照',
            'rationale': '先做对照再推广，满足科研规范',
            'criteria': '两组差异 >= 8% 且 p < 0.05',
            'authority': {'basis': '自主研究总纲与用户授权', 'user_decisions': [self.ids['ship99']]},
            'reversible': True,
            'status': '提议',
            'links': {'entries': ['hyp-demo'], 'experiments': ['exp-demo'], 'supersedes': []},
        }
        payload.update(patch)
        return payload

    def test_hypothesis_mapping_experiment_and_refutes(self):
        hyp = {
            'id': 'hyp-demo', 'title': '猜想：分组策略可提升转化', 'kind': 'hypothesis',
            'hypothesis_status': '待验证', 'status': 'unresolved',
            'scope': ['示例网店'], 'aliases': ['分组猜想'], 'tags': [], 'updated': '2025-05-01',
            'sources': [{'path': 'docs/EXP.md', 'heading': '现象', 'quote': '样本 A 命中率 62%，基线 50%。', 'evidence': 'observation'}],
            'relations': [],
        }
        exp = {
            'id': 'exp-demo', 'title': '实验：分组对照验证结果', 'kind': 'experiment',
            'status': 'confirmed', 'scope': ['示例网店'], 'aliases': ['分组实验'], 'tags': [], 'updated': '2025-05-02',
            'sources': [{'path': 'docs/EXP.md', 'heading': '现象', 'quote': '样本 A 命中率 62%，基线 50%。', 'evidence': 'observation'}],
            'relations': [{'type': 'refutes', 'target': 'hyp-demo', 'reason': '对照实验未达到预设阈值'}],
        }
        self._put_entry('hyp-demo', hyp)
        self._put_entry('exp-demo', exp)
        entries, _ = kb.load_entries(self.root)
        errs, _, _ = kb.validate(entries, self.root, only={'hyp-demo', 'exp-demo'})
        self.assertEqual(errs, [])
        # 映射不一致应报错
        hyp['hypothesis_status'] = '成立'
        self._put_entry('hyp-demo', hyp)
        entries, _ = kb.load_entries(self.root)
        errs, _, _ = kb.validate(entries, self.root, only={'hyp-demo'})
        self.assertTrue(any('hypothesis_status=成立' in e for e in errs), errs)

    def test_agi_lifecycle_validate_search_views_and_render(self):
        self._put_entry('hyp-demo', {
            'id': 'hyp-demo', 'title': '猜想：分组策略有效', 'kind': 'hypothesis',
            'hypothesis_status': '初步支持', 'status': 'planned',
            'scope': ['示例网店'], 'aliases': [], 'tags': [], 'updated': '2025-05-01',
            'sources': [{'path': 'docs/EXP.md', 'heading': '现象', 'quote': '样本 A 命中率 62%，基线 50%。', 'evidence': 'observation'}],
            'relations': [],
        })
        self._put_entry('exp-demo', {
            'id': 'exp-demo', 'title': '实验：分组策略消融测试', 'kind': 'experiment',
            'status': 'confirmed', 'scope': ['示例网店'], 'aliases': [], 'tags': [], 'updated': '2025-05-02',
            'sources': [{'path': 'docs/EXP.md', 'heading': '现象', 'quote': '样本 A 命中率 62%，基线 50%。', 'evidence': 'observation'}],
            'relations': [{'type': 'refutes', 'target': 'hyp-demo', 'reason': '单变体未复现'}],
        })
        # 1) 新建决策 1（提议）
        r1 = agi_dec.decide(self.root, self._base_agi_payload())
        id1 = r1['id']
        self.assertTrue(id1.startswith('agi-d-'))
        # 2) 新建决策 2 并追加 outcome 与状态推进（提议 -> 已执行 -> 已核验），原字段保持不变
        r2 = agi_dec.decide(self.root, self._base_agi_payload(
            title='第 2 轮采用双盲评估脚本',
            topic='exp/eval',
            agent={'role': 'executor', 'model': 'synthetic-test-model', 'run_id': 'run-t1', 'round': 2},
        ))
        id2 = r2['id']
        before_rec = agi_dec.show_record(self.root, id2, as_json=True)
        agi_dec.update(self.root, id2, outcome='完成脚本实现与本地单测', evidence=['exp-demo'], new_status='已执行', by='executor')
        agi_dec.update(self.root, id2, outcome='监督核对日志无异常', new_status='已核验', by='supervisor')
        after_rec = agi_dec.show_record(self.root, id2, as_json=True)
        for k in agi_dec.IMMUTABLE_FIELDS:
            self.assertEqual(before_rec[k], after_rec[k])
        self.assertEqual(after_rec['status'], '已核验')
        self.assertEqual(len(after_rec['outcome']), 2)
        # 非法状态流转（已核验 -> 提议）拒绝
        with self.assertRaisesRegex(ValueError, '不允许状态流转'):
            agi_dec.update(self.root, id2, new_status='提议')
        # 3) 新建决策 3 推翻决策 1
        r3 = agi_dec.decide(self.root, self._base_agi_payload(
            title='推翻分组方案改用分层采样',
            topic='exp/sampling',
            agent={'role': 'supervisor', 'model': 'synthetic-test-model', 'run_id': 'run-t1', 'round': 3},
            status='已执行',
            links={'entries': ['hyp-demo'], 'experiments': ['exp-demo'], 'supersedes': [id1]},
        ))
        id3 = r3['id']
        rec1 = agi_dec.show_record(self.root, id1, as_json=True)
        self.assertEqual(rec1['status'], '被推翻')
        self.assertIn(id3, rec1['superseded_by'])

        # 校验、构建、查询、视图
        _, _, agi_recs, errs, warns, _ = kb._validate_all_with_agi(self.root)
        self.assertEqual(errs, [], errs)
        self.assertEqual(len(agi_recs), 3)
        built = kb.build(self.root)
        self.assertEqual(built['stats']['agi_decisions'], 3)

        # agi-query 筛选
        q_exec = agi_dec.query(self.root, role='executor', round_val=2, status='已核验')
        self.assertEqual([x['id'] for x in q_exec], [id2])

        # kb.query 检索：结果标明 agi 决策；被推翻的 id1 缺省隐藏，--history 可见
        res_live = search.query(self.root, '分层采样', conf=kb.cfg(self.root), log=False)
        self.assertTrue(any(x['id'] == id3 and x['type'] == 'agi 决策' and 'agi 决策' in x['head'] for x in res_live['results']), res_live)
        res_sup = search.query(self.root, '分组对照策略', conf=kb.cfg(self.root), log=False)
        self.assertNotIn(id1, [x['id'] for x in res_sup['results']])
        res_hist = search.query(self.root, '分组对照策略', include_history=True, conf=kb.cfg(self.root), log=False)
        self.assertIn(id1, [x['id'] for x in res_hist['results']])

        # views/agi-decisions/
        by_round = (self.root / 'views' / 'agi-decisions' / 'by-round.md').read_text(encoding='utf-8')
        by_agent = (self.root / 'views' / 'agi-decisions' / 'by-agent.md').read_text(encoding='utf-8')
        self.assertIn('round=2', by_round)
        self.assertIn(id2, by_round)
        self.assertIn('executor（synthetic-test-model', by_agent)

        # validate 对活跃记录错引用的校验（取活跃记录 id3，而非已终态的 rec1）
        rec3 = agi_dec.show_record(self.root, id3, as_json=True)
        bad_p = Path(rec3['record_path'])
        bad_obj = agi_dec.parse_file(bad_p)
        bad_obj['inputs'] = [{'path': 'docs/EXP.md', 'quote': '完全不存在的摘录'}]
        bad_obj['authority']['user_decisions'] = ['d-20990101-000000-none']
        agi_dec.write_atomic(bad_p, agi_dec.dump(bad_obj))
        _, _, _, bad_errs, _, _ = kb._validate_all_with_agi(self.root)
        self.assertTrue(any('未在原文找到' in e for e in bad_errs), bad_errs)
        self.assertTrue(any('不存在的决定' in e for e in bad_errs), bad_errs)

        # 1) 测试夹具 shop 未装 kbviz，调用 render_graph 应给出明确提示而非 FileNotFoundError
        with self.assertRaises(SystemExit) as cm:
            kb.render_graph(self.root)
        self.assertIn('kbviz', str(cm.exception))

        # 2) 若当前工具目录有 kbviz 资产（如 run_tests 全装项目），装入测试夹具后验证 render_graph 包含 agi 决策节点与关联边
        tools_dir = Path(__file__).resolve().parent
        kbviz_files = ('render.py', 'viewer.html', 'vendor/manifest.json', 'vendor/cytoscape.min.js', 'vendor/BUNDLE-NOTICES.txt')
        if all((tools_dir / rel).is_file() for rel in kbviz_files):
            for rel in kbviz_files:
                dst = self.root / 'tools' / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tools_dir / rel, dst)
            html_path = kb.render_graph(self.root)
            html = html_path.read_text(encoding='utf-8')
            self.assertIn(id2, html)
            self.assertIn('第三方许可', html)
            self.assertIn('OpenJS Foundation', html)
            self.assertIn('drives_experiment', html)
            self.assertIn('refutes', html)

    def test_agi_slug_trailing_hyphen(self):
        # 40 字符恰好落在连字符上（长度 39 + '-' 在第 40 位）
        topic = 'research/iter03-scale-and-length-tiered-eval'
        raw_slug = agi_dec._slug(topic)
        self.assertFalse(raw_slug.endswith('-'), raw_slug)
        self.assertLessEqual(len(raw_slug), 40)
        res = agi_dec.decide(self.root, self._base_agi_payload(
            topic=topic,
            links={'entries': [], 'experiments': [], 'supersedes': []},
        ))
        self.assertIsNotNone(agi_dec.ID_RE.fullmatch(res['id']), res['id'])
        _, _, _, errs, _, _ = kb._validate_all_with_agi(self.root)
        self.assertEqual(errs, [], errs)
        built = kb.build(self.root)
        self.assertEqual(built['stats']['agi_decisions'], 1)

    def test_agi_decide_precheck_inputs(self):
        base_dir = agi_dec.adir(self.root)
        before_files = sorted(base_dir.rglob('*.md')) if base_dir.is_dir() else []
        # 1) 路径带 :行号 后缀应拒绝且不落盘
        with self.assertRaisesRegex(ValueError, 'AGI_DECIDE_REFUSED'):
            agi_dec.decide(self.root, self._base_agi_payload(
                inputs=[{'path': 'docs/EXP.md:12', 'quote': '样本 A 命中率 62%，基线 50%。'}],
                links={'entries': [], 'experiments': [], 'supersedes': []},
            ))
        # 2) 错误摘录应拒绝且不落盘
        with self.assertRaisesRegex(ValueError, 'AGI_DECIDE_REFUSED'):
            agi_dec.decide(self.root, self._base_agi_payload(
                inputs=[{'path': 'docs/EXP.md', 'quote': '原文中根本不存在的一段话'}],
                links={'entries': [], 'experiments': [], 'supersedes': []},
            ))
        # 3) 不存在的文件应拒绝且不落盘
        with self.assertRaisesRegex(ValueError, 'AGI_DECIDE_REFUSED'):
            agi_dec.decide(self.root, self._base_agi_payload(
                inputs=[{'path': 'docs/MISSING.md', 'quote': '任意文字'}],
                links={'entries': [], 'experiments': [], 'supersedes': []},
            ))
        after_files = sorted(base_dir.rglob('*.md')) if base_dir.is_dir() else []
        self.assertEqual(before_files, after_files)

    def test_agi_validate_terminal_and_living_doc(self):
        live_file = self.root.parent / 'docs' / 'LIVE_SUMMARY.md'
        live_file.write_text('# 汇总\n\n第一版结论：方案甲命中率 62%。\n', encoding='utf-8')
        snap_file = self.root.parent / 'docs' / 'SNAP_DOC.md'
        snap_file.write_text('# 快照\n\n初始观测值 0.62。\n', encoding='utf-8')
        cfg_path = self.root / 'kb-config.json'
        cfg_data = json.loads(cfg_path.read_text(encoding='utf-8-sig')) if cfg_path.is_file() else {}
        cfg_data['living_docs'] = ['docs/LIVE_SUMMARY.md']
        cfg_path.write_text(json.dumps(cfg_data, ensure_ascii=False, indent=2), encoding='utf-8')
        kb._CONFIG_CACHE.clear()

        # 1) 终态记录（被推翻）：历史摘录失配 + 历史尾连字符 id 均降为 [终态历史] 警告，不阻断 build
        r_old = agi_dec.decide(self.root, self._base_agi_payload(
            title='旧版草稿方案',
            topic='exp/old',
            links={'entries': [], 'experiments': [], 'supersedes': []},
        ))
        r_new = agi_dec.decide(self.root, self._base_agi_payload(
            title='新版替代方案',
            topic='exp/new',
            status='已执行',
            links={'entries': [], 'experiments': [], 'supersedes': [r_old['id']]},
        ))
        old_p = Path(r_old['path'])
        old_obj = agi_dec.parse_file(old_p)
        legacy_id = old_obj['id'] + '-'
        old_obj['id'] = legacy_id
        old_obj['inputs'] = [{'path': 'docs/EXP.md', 'quote': '已被改写的历史草稿摘录'}]
        agi_dec.write_atomic(old_p, agi_dec.dump(old_obj))
        new_p = Path(r_new['path'])
        new_obj = agi_dec.parse_file(new_p)
        new_obj['links']['supersedes'] = [legacy_id]
        agi_dec.write_atomic(new_p, agi_dec.dump(new_obj))

        # 2) 已核验记录引用 living_docs，以及带 snapshot_sha256 的已核验记录：活文档更新后降为 [活文档已演进] 警告
        r_live = agi_dec.decide(self.root, self._base_agi_payload(
            title='引用活文档的决策',
            topic='exp/live',
            inputs=[
                {'path': 'docs/LIVE_SUMMARY.md', 'quote': '第一版结论：方案甲命中率 62%。'},
                {'path': 'docs/SNAP_DOC.md', 'quote': '初始观测值 0.62。', 'snapshot_sha256': kb.digest(snap_file)},
            ],
            links={'entries': [], 'experiments': [], 'supersedes': []},
        ))
        agi_dec.update(self.root, r_live['id'], outcome='已执行完', new_status='已执行', by='executor')
        agi_dec.update(self.root, r_live['id'], outcome='监督核验通过', new_status='已核验', by='supervisor')

        # 3) 未核验（提议）记录引用活文档，活文档改写后仍应报硬错，防止未审草稿漏网
        r_draft = agi_dec.decide(self.root, self._base_agi_payload(
            title='未核验的活文档引用',
            topic='exp/draft-check',
            inputs=[{'path': 'docs/LIVE_SUMMARY.md', 'quote': '第一版结论：方案甲命中率 62%。'}],
            links={'entries': [], 'experiments': [], 'supersedes': []},
        ))

        live_file.write_text('# 汇总\n\n第二版结论：方案乙命中率 71%。\n', encoding='utf-8')
        snap_file.write_text('# 快照\n\n修订后观测值 0.71。\n', encoding='utf-8')

        _, _, _, errs_all, warns_all, _ = kb._validate_all_with_agi(self.root)
        # 未核验草稿 r_draft 应报硬错；r_old 与 r_live 不报硬错，只出警告
        self.assertTrue(any(e.startswith(r_draft['id'] + ':') for e in errs_all), errs_all)
        self.assertFalse(any(e.startswith(legacy_id + ':') for e in errs_all), errs_all)
        self.assertFalse(any(e.startswith(r_live['id'] + ':') for e in errs_all), errs_all)
        self.assertTrue(any('[终态历史]' in w and legacy_id in w for w in warns_all), warns_all)
        self.assertTrue(any('[活文档已演进]' in w and r_live['id'] in w for w in warns_all), warns_all)

        # 将 r_draft 撤回后，全库 validate 零错误且 kb.build() 正常通过
        agi_dec.update(self.root, r_draft['id'], outcome='撤回草稿', new_status='撤回', by='supervisor')
        _, _, _, errs_after, _, _ = kb._validate_all_with_agi(self.root)
        self.assertEqual(errs_after, [], errs_after)
        built = kb.build(self.root)
        self.assertEqual(built['stats']['agi_decisions'], 4)

    def test_agi_external_decision_roots(self):
        with tempfile.TemporaryDirectory() as td:
            coord_kb = Path(td) / 'coord_proj' / 'knowledge'
            (coord_kb / 'decisions').mkdir(parents=True)
            ext = dec.decide(
                coord_kb,
                topic='research/budget',
                title='总控授权跨项目自主研究',
                authority='user',
                quote='这个实验按推荐参数自主运行。',
                new_topic='研究预算',
            )
            ext_id = ext['id']
            before_coord = sorted(p.relative_to(coord_kb).as_posix() for p in coord_kb.rglob('*') if p.is_file())

            # 未配置 external_decision_roots 时应拒绝
            with self.assertRaisesRegex(ValueError, 'AGI_DECIDE_REFUSED'):
                agi_dec.decide(self.root, self._base_agi_payload(
                    authority={'basis': '总控跨库授权', 'user_decisions': [ext_id]},
                    links={'entries': [], 'experiments': [], 'supersedes': []},
                ))

            # 配置 external_decision_roots 后，decide / validate / build 全部通过且只读不改外部库
            cfg_path = self.root / 'kb-config.json'
            cfg_data = json.loads(cfg_path.read_text(encoding='utf-8-sig')) if cfg_path.is_file() else {}
            cfg_data['external_decision_roots'] = [coord_kb.as_posix()]
            cfg_path.write_text(json.dumps(cfg_data, ensure_ascii=False, indent=2), encoding='utf-8')
            kb._CONFIG_CACHE.clear()

            res = agi_dec.decide(self.root, self._base_agi_payload(
                authority={'basis': '总控跨库授权', 'user_decisions': [ext_id]},
                links={'entries': [], 'experiments': [], 'supersedes': []},
            ))
            self.assertTrue(res['id'].startswith('agi-d-'))
            _, _, _, errs, _, _ = kb._validate_all_with_agi(self.root)
            self.assertEqual(errs, [], errs)
            built = kb.build(self.root)
            self.assertEqual(built['stats']['agi_decisions'], 1)
            after_coord = sorted(p.relative_to(coord_kb).as_posix() for p in coord_kb.rglob('*') if p.is_file())
            self.assertEqual(before_coord, after_coord)


if __name__ == '__main__':
    unittest.main()
