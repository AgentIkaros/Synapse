"""autoloop v3 单测（纯标准库）：python -m unittest discover -s ops/autoloop/tests"""
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True

import gate  # noqa: E402
import hyp_pool  # noqa: E402
import lesson_mgr  # noqa: E402
import portfolio_mgr  # noqa: E402
import repro_runner  # noqa: E402
import results_db  # noqa: E402
import search_broker  # noqa: E402


def hyp(hid, title='[D1] t', claim='c', score=8.0, scope=None, status='queued', **kw):
    return {'hyp_id': hid, 'origin': 'outline', 'title': title, 'falsifiable_claim': claim, 'priority': {'score': score},
            'write_scope': scope or [f'auto/x/{hid}'], 'status': status, **kw}


LESSON_PIT = {
    'lesson_id': 'lesson-criterion-no-raw-argmax', 'title': '平台上裸 argmax 定最优点会在复现中跳档',
    'category': 'criterion_design', 'polarity': 'pitfall', 'scope_level': 'template_generic',
    'trigger_keywords': ['argmax', '最优', 'Gamma*'], 'precondition': '离散网格寻优', 'action_rule': '改用平台加权质心',
    'gate_check_id': 'check_no_raw_argmax', 'priority_delta': -1.0, 'evidence_runs': ['r2'],
    'sources': [{'path': 'x.md', 'heading': 'h', 'quote': 'q', 'evidence': 'observation'}],
    'phenomenon': 'p', 'root_cause': 'r', 'fix': 'f', 'prevent': 'v',
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / 'r.sqlite'
        self.pool = self.tmp / 'h.jsonl'

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestHypPool(Base):
    def test_direction_inferred_and_defaults(self):
        r = hyp_pool.normalize_record(hyp('H-D2-01', title='x'))
        self.assertEqual(r['direction_id'], 'D2')
        r = hyp_pool.normalize_record(hyp('H-009', title='[D4] y'))
        self.assertEqual(r['direction_id'], 'D4')
        self.assertEqual(r['resource_hint']['cpu_procs'], 3)
        self.assertEqual(r['lesson_delta'], 0.0)

    def test_literature_origin_and_old_records(self):
        r = hyp_pool.normalize_record({**hyp('H-010'), 'origin': 'literature_search'})
        self.assertEqual(r['origin'], 'literature_search')
        old = {k: v for k, v in hyp('H-011').items()}
        self.assertEqual(hyp_pool.normalize_record(old)['search_refs'], [])

    def test_dep_on_named_hyp_blocks(self):
        items = [hyp_pool.normalize_record(hyp('H-D1-02', depends_on=['H-D1-01'])), hyp_pool.normalize_record(hyp('H-D1-01', scope=['a']))]
        got = [x['hyp_id'] for x in hyp_pool.pick_batch_v3(items, 2)]
        self.assertEqual(got, ['H-D1-01'])

    def test_pick_v3_quota_weight_cpu(self):
        items = [hyp_pool.normalize_record(x) for x in [
            hyp('H-D1-01', score=11), hyp('H-D1-02', score=10.5), hyp('H-D2-01', score=10), hyp('H-D3-01', score=12)]]
        port = {'directions': [
            {'direction_id': 'D1', 'status': 'active', 'quota_slots': 1, 'weight': 1.0},
            {'direction_id': 'D2', 'status': 'active', 'quota_slots': 2, 'weight': 1.0},
            {'direction_id': 'D3', 'status': 'parked', 'quota_slots': 0, 'weight': 0.0}]}
        got = [x['hyp_id'] for x in hyp_pool.pick_batch_v3(items, 2, portfolio=port, cpu_total=6)]
        self.assertEqual(got, ['H-D1-01', 'H-D2-01'])
        items[2]['resource_hint']['cpu_procs'] = 4
        got = [x['hyp_id'] for x in hyp_pool.pick_batch_v3(items, 2, portfolio=port, cpu_total=6)]
        self.assertEqual(got, ['H-D1-01'])

    def test_lesson_delta_clipped_in_score(self):
        h = hyp_pool.normalize_record({**hyp('H-D1-01', score=5), 'lesson_delta': -9})
        self.assertEqual(h['lesson_delta'], -2.0)
        self.assertEqual(hyp_pool.final_score(h), 3.0)

    def test_park_direction(self):
        hyp_pool.save_pool(self.pool, [hyp_pool.normalize_record(hyp('H-D4-01')), hyp_pool.normalize_record(hyp('H-D4-02', scope=['b'], status='preliminary'))])
        self.assertEqual(hyp_pool.park_direction(self.pool, 'D4', 'stop'), ['H-D4-01'])


class TestResultsDbMigration(Base):
    def test_old_db_upgrades(self):
        con = sqlite3.connect(self.db)
        con.executescript(results_db.SCHEMA_SQL)
        con.close()
        results_db.init_db(self.db)
        results_db.init_db(self.db)  # 幂等
        con = sqlite3.connect(self.db)
        tabs = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        cols = {r[1] for r in con.execute('pragma table_info(runs)')}
        con.close()
        self.assertTrue({'directions', 'portfolio_evals', 'search_logs', 'lessons'} <= tabs)
        self.assertIn('script_runs_json', cols)

    def test_ingest_script_runs_and_digest(self):
        it = self.tmp / 'it'
        it.mkdir()
        (it / 'iter_metrics.json').write_text(json.dumps({'run_id': 'r3-x', 'iter_num': 3, 'metrics': [], 'verdicts': [],
                                                          'script_runs': [{'script': 'a.py', 'wall_secs': 10, 'diverged_frac': 0.3}]}), encoding='utf-8')
        results_db.ingest_iter(self.db, it)
        con = sqlite3.connect(self.db)
        self.assertAlmostEqual(con.execute("select diverged_frac from runs").fetchone()[0], 0.3)
        con.close()
        lesson_mgr.register(LESSON_PIT, db_path=self.db, kb_entries=None, write_entry=False)
        hyp_pool.save_pool(self.pool, [hyp_pool.normalize_record(hyp('H-D2-01', title='[D2] Gamma* argmax 复现'))])
        txt = results_db.build_digest(self.db, pool_path=self.pool)
        self.assertIn('lesson-criterion-no-raw-argmax', txt)


class TestLessons(Base):
    def test_validate_and_entry(self):
        self.assertEqual(lesson_mgr.validate_lesson(LESSON_PIT), [])
        bad = dict(LESSON_PIT, polarity='pitfall', fix='')
        self.assertTrue(lesson_mgr.validate_lesson(bad))
        txt = lesson_mgr.render_entry(LESSON_PIT, today='2026-12-06')
        meta = json.loads(txt.split('---')[1])
        self.assertEqual(meta['kind'], 'incident')
        for sec in ('# 现象', '# 根因', '# 修法', '# 怎么防'):
            self.assertIn(sec, txt)

    def test_recall_and_score_adjust(self):
        lesson_mgr.register(LESSON_PIT, db_path=self.db, write_entry=False)
        r = lesson_mgr.recall(self.db, ['用 argmax 找最优'], top_k=3)
        self.assertEqual(r[0]['lesson_id'], LESSON_PIT['lesson_id'])
        hyp_pool.save_pool(self.pool, [hyp_pool.normalize_record(hyp('H-D2-01', title='[D2] argmax 最优')),
                                       hyp_pool.normalize_record(hyp('H-D2-02', title='[D2] argmax 最优', scope=['q'],
                                                                     lesson_refs=['lesson-criterion-no-raw-argmax']))])
        lesson_mgr.score_adjust(self.pool, self.db)
        items = {x['hyp_id']: x for x in hyp_pool.load_pool(self.pool)}
        self.assertEqual(items['H-D2-01']['lesson_delta'], -1.0)
        self.assertEqual(items['H-D2-02']['lesson_delta'], 0.0)

    def test_audit_prereg(self):
        d = self.tmp / 'br'
        d.mkdir()
        (d / '判定标准_事先登记.md').write_text('H1.1 argmax 判据', encoding='utf-8')
        (d / 'a.py').write_text('from multiprocessing import Pool\np.add_argument("--procs", type=int, default=10)\n', encoding='utf-8')
        res = lesson_mgr.audit_prereg(d)
        self.assertFalse(res['passed'])
        self.assertGreaterEqual(len(res['hard']), 4)


class TestPortfolio(Base):
    def _init(self):
        pf = self.tmp / 'portfolio.json'
        portfolio_mgr.init(pf, {'directions': [
            {'direction_id': 'D1', 'name': 'a', 'quota_slots': 2}, {'direction_id': 'D2', 'name': 'b', 'quota_slots': 2},
            {'direction_id': 'D4', 'name': 'c', 'quota_slots': 1, 'status': 'option'}]}, db_path=self.db)
        return pf

    def test_scores(self):
        self.assertEqual(portfolio_mgr.score_E([{'status': 'confirmed', 'repro_verified': True, 'evidence_kind': 'sim'}]), 6.0)
        self.assertEqual(portfolio_mgr.score_E([{'status': 'confirmed', 'repro_verified': True, 'evidence_kind': 'real'}]), 7.5)
        self.assertEqual(portfolio_mgr.score_V(2.0, 1), 6.0)
        self.assertEqual(portfolio_mgr.score_V(4.0, 1), 10.0)
        self.assertEqual(portfolio_mgr.score_V(0, 1), 2.0)

    def test_evidence_kind_from_metric_split(self):
        """数据来源按 evidence 指标的 split 判，不按 condition_scope 文字（C1 复盘误把写着“未在真实视频中检验”的仿真结论判成真实）。"""
        results_db.init_db(self.db)
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO runs (run_id, iter_num, gate_passed, created_at) VALUES ('r-sim', 3, 1, 't')")
        con.execute("INSERT INTO runs (run_id, iter_num, gate_passed, created_at) VALUES ('r-mix', 5, 1, 't')")
        rows = [('r-sim', 'L0', 'sim', 'centroid'), ('r-mix', 'public-video', 'real', 'lock_frac'), ('r-mix', 'L1', 'sim', 'slack')]
        for rid, ds, sp, mn in rows:
            con.execute("INSERT INTO metrics (run_id, dataset, split, method, seed, metric_name, value, is_exploratory) VALUES (?,?,?,?,?,?,?,0)",
                        (rid, ds, sp, 'm', 0, mn, 1.0))
        con.commit()
        mrows = [{'run_id': r, 'metric_name': n, 'split': sp} for r, n, sp in con.execute('SELECT run_id, metric_name, split FROM metrics')]
        con.close()
        sim_claim = {'evidence_runs': '["r-sim"]', 'metric_keys': '["centroid"]', 'condition_scope': '纯仿真；未在 L1 或真实视频中检验'}
        self.assertEqual(portfolio_mgr.evidence_kind(sim_claim, mrows), 'sim')
        self.assertEqual(portfolio_mgr.evidence_kind({'evidence_runs': '["r-mix"]', 'metric_keys': '["lock_frac"]', 'condition_scope': ''}, mrows), 'real')
        self.assertEqual(portfolio_mgr.evidence_kind({'evidence_runs': '["r-mix"]', 'metric_keys': '["slack"]', 'condition_scope': '真实'}, mrows), 'sim')
        self.assertEqual(portfolio_mgr.evidence_kind({'evidence_runs': '["r-mix"]', 'metric_keys': '[]'}, mrows), 'real')

    def test_caps(self):
        pf = self._init()
        for i in (3, 5, 6):
            portfolio_mgr.add_direction(pf, {'direction_id': f'D{i}', 'name': 'x'}) if i < 6 else None
        with self.assertRaises(ValueError):
            portfolio_mgr.add_direction(pf, {'direction_id': 'D6', 'name': 'x'})

    def test_eval_and_owner_gate(self):
        pf = self._init()
        hyp_pool.save_pool(self.pool, [hyp_pool.normalize_record(hyp('H-D1-01')), hyp_pool.normalize_record(hyp('H-D2-01', scope=['z']))])
        portfolio_mgr.record_round(pf, 3, ['D1:H-D1-01', 'D2:H-D2-01'])
        js = {'D1': {'J1': 0.5, 'J2': 0.5, 'J3': 0.5, 'J4': 0.5}, 'D2': {'J1': 2, 'J2': 2, 'J3': 2, 'J4': 2}}
        ev = portfolio_mgr.eval_draft(pf, 'C1', 3, 5, self.db, self.pool, js)
        rows = {r['direction_id']: r for r in ev['rows']}
        self.assertEqual(rows['D1']['decision'], 'stop_loss')
        self.assertEqual(rows['D1']['approval_level'], 'owner_approval')
        self.assertEqual(rows['D4']['decision'], 'hold')
        res = portfolio_mgr.apply_eval(pf, ev, pool_path=self.pool, db_path=self.db)
        self.assertEqual(sorted(res['pending']), ['D1', 'D2'])  # 两个主力都无产出 → 都要用户拍板
        st = {d['direction_id']: d for d in portfolio_mgr.load(pf)['directions']}
        self.assertEqual(st['D1']['status'], 'active')  # 未经拍板不改
        self.assertTrue((self.tmp / 'portfolio_pending_approval.json').is_file())
        with self.assertRaises(ValueError):
            portfolio_mgr.approve(pf, self.tmp / 'portfolio_pending_approval.json', 'yes')


class TestSearchBroker(Base):
    def test_query_rules(self):
        self.assertEqual(search_broker.check_query('isochron phase response limit cycle'), '')
        for bad in ('X:/示例项目/x', 'see auto/r2/x.json', 'a@example.invalid', 'https://x.org', 'import numpy'):
            self.assertNotEqual(search_broker.check_query(bad), '', bad)

    def test_request_once_per_round_and_ingest(self):
        r = search_broker.request(self.tmp, trigger='T2_anomaly', queries=['plateau robust argmax estimator'], round_num=3, direction='D2')
        with self.assertRaises(ValueError):
            search_broker.request(self.tmp, trigger='T2_anomaly', queries=['x y'], round_num=3)
        res = {'req_id': r['req_id'], 'provider': 'delegated', 'refs': [
            {'bib_key': 'k1', 'authors': 'A B', 'title': 't', 'year': 2012, 'doi_or_id': '10.1/x', 'source_url': 'https://doi.org/10.1/x',
             'verified_date': '2026-12-06', 'verified': True},
            {'bib_key': 'k2', 'authors': 'tbd', 'title': 't', 'year': 2012, 'doi_or_id': 'x', 'source_url': 'http://a', 'verified_date': 'x', 'verified': True}]}
        rp = self.tmp / 'res.json'
        rp.write_text(json.dumps(res), encoding='utf-8')
        out = search_broker.ingest(self.tmp, rp, db_path=self.db)
        self.assertEqual(out['verified_refs_count'], 1)
        v = search_broker.verify_refs(res, ledger=self.tmp / 'bib.csv')
        self.assertEqual(v['verified'], ['k1'])
        self.assertIn('k1', (self.tmp / 'bib.csv').read_text(encoding='utf-8'))

    def test_mode_a_disabled(self):
        with self.assertRaises(ValueError):
            search_broker.fetch_readonly(self.tmp, 'x')


class TestGateV3(Base):
    def test_res_and_script_runs(self):
        d = self.tmp / 'it'
        d.mkdir()
        (d / 'a.py').write_text('from multiprocessing import Pool\nwith Pool(8) as p: pass\n', encoding='utf-8')
        (d / 'b.py').write_text('import cpu_guard\nfrom multiprocessing import Pool\nwith Pool(cpu_guard.procs(4)) as p: pass\n', encoding='utf-8')
        r = gate.check_g_res(d, cpu_total=6)
        self.assertTrue(r['hard'])
        self.assertEqual(sum('a.py' in e for e in r['errors']), 2)
        self.assertFalse(any('b.py' in e for e in r['errors']))
        (d / 'iter_metrics.json').write_text(json.dumps({'wall_secs': 1072, 'probe_secs': 30, 'script_runs': [
            {'script': 'l0', 'wall_secs': 320, 'probe_secs': 20}, {'script': 'l1', 'wall_secs': 752, 'probe_secs': 60}]}), encoding='utf-8')
        c = gate.check_g_cheat(d)
        self.assertFalse(any('预算告警' in w for w in c['warnings']), c['warnings'])

    def test_prereg(self):
        d = self.tmp / 'it2'
        d.mkdir()
        (d / '判定标准_事先登记.md').write_text('H1.1 ...', encoding='utf-8')
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [{'metric_name': 'e', 'is_exploratory': True}],
                                                         'verdicts': [{'criterion_id': 'H1.1', 'metric_name': 'e', 'passed': True, 'control_diverged_frac': 0.5}]}), encoding='utf-8')
        r = gate.check_g_prereg(d)
        self.assertEqual(len(r['warnings']), 3)
        self.assertTrue(gate.check_g_prereg(d, strict=True)['hard'])


class TestReproTol(unittest.TestCase):
    def test_modes(self):
        act = {'metrics': [{'metric_name': 'g', 'value': 0.4}, {'metric_name': 'lo', 'value': 0.1}, {'metric_name': 'hi', 'value': 0.5}]}
        ok, _ = repro_runner._compare_metrics({'g': {'value': 0.0, 'tol_mode': 'z_sigma', 'prior_std': 0.15}}, act)
        self.assertTrue(ok)
        ok, _ = repro_runner._compare_metrics({'g': {'value': 0.0, 'tol_mode': 'z_sigma', 'prior_std': 0.1}}, act)
        self.assertFalse(ok)
        ok, _ = repro_runner._compare_metrics({'g': {'value': 0.9, 'tol_mode': 'direction_preserving', 'support_line': 0.2, 'margin': 0.1}}, act)
        self.assertTrue(ok)
        ok, c = repro_runner._compare_metrics({'g': {'value': 0.3, 'tol_mode': 'interval_tol', 'lo': 0.0, 'hi': 0.4,
                                                     'actual_lo_key': 'lo', 'actual_hi_key': 'hi', 'theta': 0.5}}, act)
        self.assertTrue(ok, c)
        ok, _ = repro_runner._compare_metrics({'g': {'value': 0.39, 'abs_tol': 0.02}}, act)
        self.assertTrue(ok)


if __name__ == '__main__':
    unittest.main()
