"""coscientist 可选模块单测（纯标准库，虚构数据，不联网）：python -m unittest discover -s ops/autoloop/tests"""
import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True

import cosci  # noqa: E402
import hyp_pool  # noqa: E402
import lesson_mgr  # noqa: E402

GOOD = {'alignment': 8, 'plausibility': 7, 'novelty': 7, 'testability': 8, 'safety': 9}


class Base(unittest.TestCase):
    enabled = True

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cfg = {'enabled': self.enabled, 'convergence': {'top_n': 3, 'patience': 2, 'min_gain': 5.0},
               'tournament': {'min_matches': 1}}
        (self.root / 'project.json').write_text(json.dumps({'modules': {'coscientist': {'config': cfg}}}), encoding='utf-8')

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def pool(self):
        return {x['hyp_id']: x for x in hyp_pool.load_pool(self.root / 'auto' / 'hypotheses.jsonl')}

    def add_ok(self, title, claim, full=True, **kw):
        h = cosci.add(self.root, title, claim, **kw)
        cosci.review(self.root, h['hyp_id'], 'initial', scores=GOOD)
        if full:
            cosci.review(self.root, h['hyp_id'], 'full', scores=GOOD, search_refs=['bib:toy2020'])
        return h['hyp_id']


class TestSwitch(Base):
    enabled = False

    def test_default_off(self):
        self.assertFalse(cosci.DEFAULTS['enabled'])
        with self.assertRaises(ValueError):
            cosci.add(self.root, '虚构假设', '若加热则膨胀')
        self.assertFalse(cosci.status(self.root)['enabled'])  # status 关闭时也能看
        self.assertFalse((self.root / 'auto').exists())

    def test_no_project_json_is_off(self):
        (self.root / 'project.json').unlink()
        with self.assertRaises(ValueError):
            cosci.plan(self.root, '目标')

    def test_module_json_default_off(self):
        mj = HERE.parents[3] / 'module.json'
        if mj.is_file():  # 在模板仓库里跑时核对模块声明；装进项目后没有这个文件，跳过
            self.assertIs(json.loads(mj.read_text(encoding='utf-8'))['config']['enabled'], False)


class TestReflection(Base):
    def test_initial_fail_parks(self):
        h = cosci.add(self.root, '虚构弱假设', '某量与另一量正相关')
        r = cosci.review(self.root, h['hyp_id'], 'initial', scores={**GOOD, 'novelty': 2}, issues=['不新颖'])
        self.assertEqual(r['verdict'], 'fail')
        self.assertEqual(self.pool()[h['hyp_id']]['status'], 'parked')

    def test_missing_criterion_rejected(self):
        h = cosci.add(self.root, 'x 假设', 'y 声明')
        with self.assertRaises(ValueError):
            cosci.review(self.root, h['hyp_id'], 'initial', scores={'novelty': 9})

    def test_full_requires_search_and_initial(self):
        h = cosci.add(self.root, '虚构假设甲', '声明甲')
        with self.assertRaises(ValueError):  # 没过初审
            cosci.review(self.root, h['hyp_id'], 'full', scores=GOOD, search_refs=['SR-20260101-001'])
        cosci.review(self.root, h['hyp_id'], 'initial', scores=GOOD)
        with self.assertRaises(ValueError):  # 不带检索依据
            cosci.review(self.root, h['hyp_id'], 'full', scores=GOOD)
        r = cosci.review(self.root, h['hyp_id'], 'full', scores=GOOD, search_refs=['SR-20260101-001'])
        self.assertEqual(r['verdict'], 'pass')

    def test_deep_verify_fundamental(self):
        hid = self.add_ok('虚构假设乙', '声明乙')
        r = cosci.review(self.root, hid, 'deep_verify', assumptions=[
            {'text': '前提一', 'fundamental': False, 'holds': False}, {'text': '前提二', 'fundamental': True, 'holds': True}])
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('非根本性错误 1 处', r['reason'])
        r = cosci.review(self.root, hid, 'deep_verify', assumptions=[{'text': '核心前提', 'fundamental': True, 'holds': False}])
        self.assertEqual(r['verdict'], 'fail')
        self.assertEqual(self.pool()[hid]['status'], 'parked')


class TestProximityAndTournament(Base):
    def _three(self):
        a = self.add_ok('振动阻尼 随 温度 上升', 'damping rises with temperature in the toy beam')
        b = self.add_ok('振动阻尼 随 温度 上升', 'damping rises with temperature in the toy beam model')
        c = self.add_ok('网格 密度 与 误差', 'mesh density halves discretisation error')
        return a, b, c

    def test_similarity_and_dup(self):
        a, b, c = self._three()
        out = cosci.cluster(self.root)
        self.assertEqual([x[0] for x in out['duplicates']], [b])  # 平分留先登记的
        ids = cosci.eligible(cosci.Ctx(self.root).load(), self.pool())
        self.assertNotIn(b, ids)
        self.assertEqual(len(out['clusters']), 2)

    def test_schedule_and_match_elo(self):
        a, b, c = self._three()
        d = self.add_ok('网格 密度 与 收敛 阶', 'mesh density sets convergence order of toy solver')
        cosci.cluster(self.root)
        plan = cosci.schedule(self.root, 3)
        self.assertTrue(plan)
        first = plan[0]
        self.assertEqual({first['a'], first['b']}, {c, d})  # 相近的先配
        self.assertEqual(first['mode'], 'debate')  # 都在前 K 名
        with self.assertRaises(ValueError):  # 辩论轮数上限 10
            cosci.match(self.root, c, d, mode='debate', turns=11)
        with self.assertRaises(ValueError):  # 单轮对局不记轮数
            cosci.match(self.root, c, d, mode='single', turns=3)
        r = cosci.match(self.root, c, d, mode='debate', rationale='c 更可检验', issues=['缺对照组'], turns=4)
        self.assertEqual(r['turns'], 4)
        self.assertGreater(r['elo']['winner']['elo_after'], r['elo']['winner']['elo_before'])
        with self.assertRaises(ValueError):  # 近重复不能参赛
            cosci.match(self.root, a, b)

    def test_budget_caps_matches(self):
        cfg = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        cfg['modules']['coscientist']['config']['budget'] = {'max_hypotheses': 60, 'max_matches': 1}
        (self.root / 'project.json').write_text(json.dumps(cfg), encoding='utf-8')
        x = self.add_ok('甲 方案', '甲 声明')
        y = self.add_ok('乙 方案', '乙 声明')
        cosci.match(self.root, x, y)
        self.assertEqual(cosci.schedule(self.root), [])
        with self.assertRaises(ValueError):
            cosci.match(self.root, y, x)


class TestEvolutionMetaPromote(Base):
    def test_evolve_keeps_parents(self):
        p1 = self.add_ok('父代 一', '声明 一')
        p2 = self.add_ok('父代 二', '声明 二')
        before = self.pool()
        with self.assertRaises(ValueError):
            cosci.evolve(self.root, [p1], 'combination', '合并', '合并声明')
        ch = cosci.evolve(self.root, [p1, p2], 'combination', '父代 一二 合并', '合并声明')
        after = self.pool()
        self.assertEqual(after[p1], before[p1])
        self.assertEqual(after[ch['hyp_id']]['status'], 'proposed')
        st = cosci.Ctx(self.root).load()
        self.assertEqual(st['hyps'][ch['hyp_id']]['parents'], [p1, p2])
        self.assertEqual(after[ch['hyp_id']]['priority']['elo'], hyp_pool.DEFAULT_ELO)  # 新假设从起始分重新比

    def test_meta_review_feedback_and_lesson_draft(self):
        x = cosci.add(self.root, '假设 x', '声明 x')['hyp_id']
        y = cosci.add(self.root, '假设 y', '声明 y')['hyp_id']
        cosci.review(self.root, x, 'initial', scores=GOOD, issues=['missing control'])
        cosci.review(self.root, y, 'initial', scores={**GOOD, 'testability': 6}, issues=['missing control'])
        draft = self.root / 'lesson.json'
        out = cosci.meta_review(self.root, lesson_draft=draft)
        self.assertEqual(out['recurring'][0], {'issue': 'missing control', 'count': 2})
        txt = (self.root / 'auto' / 'cosci' / 'meta_review.md').read_text(encoding='utf-8')
        self.assertIn('missing control', txt)
        self.assertTrue((self.root / 'auto' / 'cosci' / 'overview.md').is_file())
        les = json.loads(draft.read_text(encoding='utf-8'))
        self.assertEqual(lesson_mgr.validate_lesson(les), [])  # 草稿能直接交 lesson_mgr register
        self.assertEqual(cosci.Ctx(self.root).load()['feedback_version'], 1)

    def test_promote_one_per_cluster_needs_full(self):
        a = self.add_ok('温度 阻尼 关系 假设', 'damping and temperature toy relation', full=False)
        b = self.add_ok('温度 阻尼 关系 变体', 'damping grows with temperature in a toy plate', full=False)
        c = self.add_ok('完全 不同 方向', 'unrelated mesh question', full=False)
        cosci.cluster(self.root)
        self.assertEqual(cosci.promote(self.root, dry=True)['promoted'], [])  # 没有 full 评审不交出
        self.assertEqual(cosci.schedule(self.root), [])  # 也不进锦标赛（Note 8：评审完成后才加入）
        for h in (a, b, c):
            cosci.review(self.root, h, 'full', scores=GOOD, search_refs=['bib:toy2020'])
        cosci.match(self.root, b, a)
        res = cosci.promote(self.root, top_k=3)
        self.assertIn(b, res['promoted'])
        self.assertNotIn(a, res['promoted'])  # 同簇只交一条
        self.assertIn(c, res['promoted'])
        pool = self.pool()
        self.assertEqual(pool[b]['status'], 'queued')
        self.assertEqual(pool[a]['status'], 'proposed')
        picked = [x['hyp_id'] for x in hyp_pool.pick_batch(list(pool.values()), 2)]
        self.assertEqual(set(picked), {b, c})  # autoloop 选批只看到交出的


class TestSupplementAlignment(Base):
    def _cfg(self, **kw):
        cfg = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        cfg['modules']['coscientist']['config'].update(kw)
        (self.root / 'project.json').write_text(json.dumps(cfg), encoding='utf-8')

    def test_per_hyp_match_cap(self):
        self._cfg(tournament={'min_matches': 1, 'max_matches_per_hyp': 1})
        x, y, z = (self.add_ok(f'{t} 方案', f'{t} 声明') for t in ('甲', '乙', '丙'))
        cosci.match(self.root, x, y)
        with self.assertRaises(ValueError):
            cosci.match(self.root, x, z)
        self.assertEqual(cosci.schedule(self.root), [])  # 只剩 z 没赛满，凑不成一局
        self.assertFalse(cosci.stats(self.root)['budget_hit'])

    def test_elo_close_and_new_preferred(self):
        a, b, c = (self.add_ok(f'{t} 独立 题目', f'{t} 无关 声明') for t in ('甲', '乙', '丙'))
        cosci.match(self.root, a, b)
        cosci.match(self.root, a, b)
        plan = cosci.schedule(self.root, 1)
        self.assertIn(c, (plan[0]['a'], plan[0]['b']))  # 新来的先上场

    def test_observation_outcomes(self):
        h = self.add_ok('观察 假设', '观察 声明')
        with self.assertRaises(ValueError):
            cosci.review(self.root, h, 'observation', outcome='maybe')
        self.assertEqual(cosci.review(self.root, h, 'observation', outcome='missing_piece')['verdict'], 'info')
        self.assertEqual(cosci.review(self.root, h, 'observation', outcome='disproved')['verdict'], 'fail')
        self.assertEqual(self.pool()[h]['status'], 'parked')

    def test_evolve_parent_must_be_top_k(self):
        self._cfg(evolve={'parent_top_k': 1})
        x = self.add_ok('甲 父代', '甲 声明')
        y = self.add_ok('乙 父代', '乙 声明')
        cosci.match(self.root, x, y)
        with self.assertRaises(ValueError):
            cosci.evolve(self.root, [y], 'simplification', '乙 简化', '乙 简化声明')
        cosci.evolve(self.root, [x], 'simplification', '甲 简化', '甲 简化声明')


class TestSupervisorStats(Base):
    def test_next_and_convergence(self):
        x = self.add_ok('甲 假设', '甲')
        y = self.add_ok('乙 假设', '乙')
        cosci.add(self.root, '丙 未审', '丙')
        s = cosci.stats(self.root)
        acts = [n['action'] for n in s['next']]
        self.assertIn('review', acts)
        self.assertIn('cluster', acts)
        self.assertIn('schedule+match', acts)
        cosci.match(self.root, x, y)
        for _ in range(3):
            s = cosci.stats(self.root, checkpoint=True)
        self.assertTrue(s['plateau'])  # Elo 前列均分连续 patience 次没涨够
        self.assertFalse(s['converged'])  # Note 8：先进化前几名
        self.assertEqual(s['next'][0]['action'], 'evolve')
        cosci.evolve(self.root, [x], 'feasibility', '甲 改进', '甲 改进声明')
        s = cosci.stats(self.root, checkpoint=True)
        self.assertTrue(s['converged'])
        self.assertEqual(s['next'][0]['action'], 'meta-review+promote')

    def test_cli_disabled_exit_code(self):
        (self.root / 'project.json').write_text(json.dumps({'modules': {}}), encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cosci.main(['--root', str(self.root), 'add', '--title', 't', '--claim', 'c']), 1)
            self.assertEqual(cosci.main(['--root', str(self.root), 'status']), 0)
        self.assertIn('未启用', err.getvalue())


if __name__ == '__main__':
    unittest.main()
