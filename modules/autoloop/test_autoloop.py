"""autoloop v2 模块单元测试：延长上限、权限模板、假设池、并行 worktree 隔离、结果库、五道门禁、复现关卡、停机/转写作钩子、v1 兼容与 G-SCOPE/回拷/汇总路径修复。"""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

def _stopped_run(root, args):
    test_files = [root / name for name in ('mock-private-check.py','mock-evidence-check.py','mock-host.json')]
    for f in test_files:
        f.write_text('{}',encoding='utf8')
    args += ['--user-decision','test-only','--sup-model','local:mock-supervisor','--exe-model','local:mock-executor',
             '--settings',str(test_files[2]),'--audit-script',str(test_files[0]),'--source-review-script',str(test_files[1]),
             '--source-reviewer','reviewer','--source-author','author','--source-project','project',
             '--source-target','demo','--source-version','test']
    with patch.object(ad,'run_agy',side_effect=AssertionError('unexpected model invocation')):
        return ad.main(args)


sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
_ROOT_AUTOLOOP = HERE / 'root' / 'ops' / 'autoloop'
sys.path.insert(0, str(_ROOT_AUTOLOOP if _ROOT_AUTOLOOP.is_dir() else HERE))
import auto_driver as ad  # noqa: E402
import gate as gate_mod  # noqa: E402
import hyp_pool  # noqa: E402
import repro_runner  # noqa: E402
import results_db  # noqa: E402


def _init_git_repo(repo_dir):
    repo = Path(repo_dir)
    subprocess.run(['git', 'init', str(repo)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(repo), 'config', 'user.email', 'test@example.invalid'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(repo), 'config', 'user.name', 'Test'], check=True, capture_output=True)
    (repo / 'README.md').write_text('# Demo\n', encoding='utf-8')
    (repo / 'src').mkdir(exist_ok=True)
    (repo / 'src' / 'mod_a.py').write_text('X = 1\n', encoding='utf-8')
    (repo / 'src' / 'mod_b.py').write_text('Y = 2\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(repo), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(repo), 'commit', '-m', 'init'], check=True, capture_output=True)


class AutoLoopTest(unittest.TestCase):
    def test_registered_host_model_boundary(self):
        self.assertIsNone(ad.require_permitted_host('agy', 'local:synthetic', 'google:synthetic'))
        self.assertRaises(ValueError, ad.require_permitted_host, 'unregistered-runner', 'local:synthetic')
        self.assertRaises(ValueError, ad.require_permitted_host, 'agy', 'unregistered-model')

    def test_install_brings_tests_dir_and_it_passes(self):
        """装 autoloop 后项目里有 ops/autoloop/tests/，并能在项目里直接跑通。"""
        tpl = HERE.parents[1]
        mod_py = tpl / 'template' / 'ops' / 'module.py'
        if not mod_py.is_file():
            self.skipTest('不在模板目录里运行')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'proj'
            (proj / 'ops').mkdir(parents=True)
            shutil.copy(mod_py, proj / 'ops' / 'module.py')
            (proj / 'AGENTS.md').write_text('# 示例\n\n## 怎么干活\n\n## 遇到这些事，读这些\n', encoding='utf-8')
            (proj / 'project.json').write_text(json.dumps({'name': '示例', 'python': sys.executable,
                                                           'template_root': str(tpl)}, ensure_ascii=False), encoding='utf-8')
            env = dict(os.environ, MODULES_LIBRARY=str(tpl / 'modules'), PYTHONDONTWRITEBYTECODE='1')
            p = subprocess.run([sys.executable, '-I', str(proj / 'ops' / 'module.py'), 'install', 'autoloop', '--no-hooks'],
                               capture_output=True, env=env, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
            tests = proj / 'ops' / 'autoloop' / 'tests'
            self.assertTrue(sorted(tests.glob('test_*.py')), '项目里没有装上 tests/')
            r = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'unittest', 'discover', '-s', '.', '-p', 'test_*.py'],
                               cwd=str(tests), capture_output=True, env=env, timeout=600)
            out = r.stderr.decode('utf-8', 'replace')
            self.assertEqual(r.returncode, 0, out[-2000:])
            self.assertIn('OK', out)

    def test_grace_limit(self):
        self.assertAlmostEqual(ad.calc_grace_seconds(10), 3600.0)       # 10% = 1h
        self.assertAlmostEqual(ad.calc_grace_seconds(40), 4 * 3600.0)   # 10% = 4h
        self.assertAlmostEqual(ad.calc_grace_seconds(48), 4 * 3600.0)   # cap 4h
        self.assertAlmostEqual(ad.calc_grace_seconds(100), 4 * 3600.0)  # cap 4h

    def test_settings_blacklist_and_drive_letter(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'proj'
            art = proj / 'auto'
            proj.mkdir()
            s = ad.build_settings(proj, art)
            allow = s['permissions']['allow']
            deny = s['permissions']['deny']
            self.assertNotIn('read_file(*)', allow)
            self.assertIn(f'write_file({proj.resolve().as_posix()})', allow)
            self.assertNotIn('command(regex:(?s).*)', allow)
            self.assertFalse(any(str(d).startswith('read_file(') for d in deny))
            self.assertTrue(len(deny) >= 4)

    def test_did_real_work(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / 'out.md'
            f.write_text('ok', encoding='utf-8')
            empty = Path(td) / 'empty.md'
            empty.write_text('', encoding='utf-8')
            good_rec = {'exit': 0, 'denied': False, 'status': 'SUCCESS'}
            self.assertTrue(ad.did_real_work(good_rec, [f], True))
            self.assertFalse(ad.did_real_work({'exit': 0, 'denied': True, 'status': 'SUCCESS'}, [f], True))
            self.assertFalse(ad.did_real_work(good_rec, [empty], True))
            self.assertFalse(ad.did_real_work(good_rec, [f], False))
            self.assertFalse(ad.did_real_work(good_rec, [Path(td) / 'missing.md'], True))

    def test_dry_run_and_stop(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'demo'
            proj.mkdir()
            (proj / 'project.json').write_text(json.dumps({
                'name': '演示', 'slug': 'demo', 'python': sys.executable,
            }, ensure_ascii=False), encoding='utf-8')
            art = proj / 'auto_out'
            rc = ad.main(['--project-root', str(proj), '--hours', '24', '--artifacts', str(art), '--user-decision', 'd-20261202-000000-test', '--dry'])
            self.assertEqual(rc, 0)
            st = json.loads((art / '状态.json').read_text(encoding='utf-8'))
            self.assertEqual(st['状态'], '试跑结束（未调用 Google Antigravity）')
            self.assertEqual(st['driver_version'], '3.1.0')
            self.assertAlmostEqual(st['延长上限小时'], 2.4, places=2)
            self.assertEqual(st['预算']['单脚本上限分'], 15)
            self.assertEqual(st['预算']['单轮上限分'], 90)
            self.assertEqual(st['预算']['并行分支上限'], 2)
            self.assertEqual(st['预算']['并行硬上限'], 3)
            self.assertTrue((art / '_agy_host.json').is_file())
            self.assertTrue((art / 'runs.jsonl').is_file())
            self.assertTrue((art / 'results.sqlite').is_file())
            self.assertTrue((art / '_context_digest.md').is_file())
            # STOP 文件触发停机（不调用 Google Antigravity），同时验证清理了 dry_run 脏键
            (art / 'STOP').write_text('stop', encoding='utf-8')
            rc2 = _stopped_run(proj, ['--project-root', str(proj), '--hours', '1', '--artifacts', str(art)])
            self.assertEqual(rc2, 0)
            st2 = json.loads((art / '状态.json').read_text(encoding='utf-8'))
            self.assertEqual(st2['状态'], '已停（STOP 文件）')
            self.assertNotIn('dry_run', st2)
            self.assertNotIn('预览轮次', st2)

    def test_hyp_pool_priority_elo_deps_and_scope_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            pool_p = Path(td) / 'hypotheses.jsonl'
            h1 = hyp_pool.add_hypothesis(pool_p, {
                'origin': 'outline', 'title': '编码器量化', 'falsifiable_claim': 'Recall >= 0.95',
                'priority': {'score': 7.5}, 'write_scope': ['src/encoder.py'],
            })
            h2 = hyp_pool.add_hypothesis(pool_p, {
                'origin': 'outline', 'title': '编码器剪枝（冲突）', 'falsifiable_claim': '延迟降 20%',
                'priority': {'score': 8.0}, 'write_scope': ['src/encoder.py'],
            })
            h3 = hyp_pool.add_hypothesis(pool_p, {
                'origin': 'user_addon', 'title': '解码器重排（不冲突）', 'falsifiable_claim': 'NDCG 升 0.03',
                'priority': {'score': 7.0}, 'write_scope': ['src/decoder.py'],
            })
            h4 = hyp_pool.add_hypothesis(pool_p, {
                'origin': 'outline', 'title': '依赖外部公开集', 'falsifiable_claim': '跨集保持 >= 0.90',
                'priority': {'score': 9.5}, 'depends_on': ['dataset:public_a'], 'write_scope': ['src/eval_pub.py'],
            })
            h5 = hyp_pool.add_hypothesis(pool_p, {
                'origin': 'reviewer_major', 'title': '审稿回流补消融', 'falsifiable_claim': '去掉模块甲后下降 >= 5%',
                'priority': {'score': 6.0}, 'write_scope': ['src/ablation.py'],
            })

            # 未满足 dataset:public_a 时 h4 不可被选中；reviewer_major(h5) 排第一，其次 h2(8.0)
            pool = hyp_pool.load_pool(pool_p)
            b = hyp_pool.pick_batch(pool, max_branches=2)
            self.assertEqual([x['hyp_id'] for x in b], [h5['hyp_id'], h2['hyp_id']])

            # 硬上限 3（即使传 max_branches=5 也最多选 3，且 h1 因与 h2 冲突被跳过，选入 h3）
            b3 = hyp_pool.pick_batch(pool, max_branches=5, hard_cap=3)
            self.assertEqual([x['hyp_id'] for x in b3], [h5['hyp_id'], h2['hyp_id'], h3['hyp_id']])

            # 满足外部依赖后，h4 可以入选
            b_ext = hyp_pool.pick_batch(pool, max_branches=2, satisfied_externals=['dataset:public_a'])
            self.assertEqual([x['hyp_id'] for x in b_ext], [h5['hyp_id'], h4['hyp_id']])

            # Elo 成对比较
            rk = hyp_pool.pair_rank(pool_p, h1['hyp_id'], h2['hyp_id'])
            self.assertGreater(rk['winner']['elo_after'], 1500.0)
            self.assertLess(rk['loser']['elo_after'], 1500.0)

            # 仅剩两个 write_scope 冲突的假设时，自动退化为单分支
            hyp_pool.update_hypothesis(pool_p, h3['hyp_id'], status='parked')
            hyp_pool.update_hypothesis(pool_p, h5['hyp_id'], status='confirmed')
            b_deg = hyp_pool.pick_batch(hyp_pool.load_pool(pool_p), max_branches=2)
            self.assertEqual(len(b_deg), 1)
            self.assertEqual(b_deg[0]['hyp_id'], h2['hyp_id'])

    def test_parallel_worktree_isolation_and_sync(self):
        if shutil.which('git') is None:
            self.skipTest('环境无 git')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'repo'
            proj.mkdir()
            _init_git_repo(proj)
            art = proj / 'auto'
            pool_p = art / 'hypotheses.jsonl'
            hyp_pool.add_hypothesis(pool_p, {
                'title': '分支甲改进', 'falsifiable_claim': '提升 A', 'priority': {'score': 8.0}, 'write_scope': ['src/mod_a.py'],
            })
            hyp_pool.add_hypothesis(pool_p, {
                'title': '分支乙改进', 'falsifiable_claim': '提升 B', 'priority': {'score': 7.5}, 'write_scope': ['src/mod_b.py'],
            })

            plans = ad.plan_iteration_branches(proj, art, 1, max_branches=2, cpu_threads_total=4)
            self.assertEqual(len(plans), 2)
            self.assertTrue(all(p['use_worktree'] for p in plans))
            self.assertEqual([p['threads'] for p in plans], [2, 2])

            wt1 = ad.create_branch_worktree(proj, art, plans[0]['iter_name'])
            wt2 = ad.create_branch_worktree(proj, art, plans[1]['iter_name'])
            try:
                # 写入隔离验证：各自 worktree 修改互不可见，且不污染主工作区
                (wt1 / 'src' / 'mod_a.py').write_text('X = 100\n', encoding='utf-8')
                (wt2 / 'src' / 'mod_b.py').write_text('Y = 200\n', encoding='utf-8')
                (wt1 / 'auto' / 'iter_01_b1').mkdir(parents=True, exist_ok=True)
                (wt1 / 'auto' / 'iter_01_b1' / '结论.md').write_text('分支 1 结论\n', encoding='utf-8')
                (wt2 / 'auto' / 'iter_01_b2').mkdir(parents=True, exist_ok=True)
                (wt2 / 'auto' / 'iter_01_b2' / '结论.md').write_text('分支 2 结论\n', encoding='utf-8')

                self.assertEqual((proj / 'src' / 'mod_a.py').read_text(encoding='utf-8').strip(), 'X = 1')
                self.assertEqual((wt2 / 'src' / 'mod_a.py').read_text(encoding='utf-8').strip(), 'X = 1')
                self.assertFalse((wt1 / 'auto' / 'iter_01_b2').exists())

                c1 = ad.sync_branch_artifacts(wt1, art, 'auto', 'iter_01_b1')
                c2 = ad.sync_branch_artifacts(wt2, art, 'auto', 'iter_01_b2')
                self.assertTrue(c1 and c2)
                self.assertTrue((art / 'iter_01_b1' / '结论.md').is_file())
                self.assertTrue((art / 'iter_01_b2' / '结论.md').is_file())
            finally:
                ad.remove_branch_worktree(proj, wt1)
                ad.remove_branch_worktree(proj, wt2)
            self.assertFalse(wt1.exists())
            self.assertFalse(wt2.exists())

        # 非 git 目录自动安全退化为单分支
        with tempfile.TemporaryDirectory() as td:
            nongit = Path(td) / 'nongit'
            art = nongit / 'auto'
            pool_p = art / 'hypotheses.jsonl'
            hyp_pool.add_hypothesis(pool_p, {'title': '甲', 'falsifiable_claim': 'c1', 'write_scope': ['src/a.py']})
            hyp_pool.add_hypothesis(pool_p, {'title': '乙', 'falsifiable_claim': 'c2', 'write_scope': ['src/b.py']})
            plans_ng = ad.plan_iteration_branches(nongit, art, 1, max_branches=2)
            self.assertEqual(len(plans_ng), 1)
            self.assertFalse(plans_ng[0]['use_worktree'])

    def test_gate_blocks_time_scope_num_split_and_cheat(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'proj'
            iter_dir = proj / 'auto' / 'iter_01'
            iter_dir.mkdir(parents=True)
            db_p = proj / 'auto' / 'results.sqlite'
            splits_p = proj / 'auto' / 'splits.json'
            splits_p.write_text(json.dumps({
                'assets': [
                    {'asset_path': 'models/clean_net.pt', 'dataset': 'bench', 'trained_range': 'train[0:50000]', 'val_range': 'train[50000:60000]', 'test_range': 'test[0:10000]'},
                    {'asset_path': 'models/leaky_net.pt', 'dataset': 'bench', 'trained_range': 'train[0:60000]', 'val_range': 'train[50000:60000]', 'test_range': 'test[0:10000]'},
                ]
            }, ensure_ascii=False), encoding='utf-8')
            results_db.sync_splits(db_p, splits_p)

            reg = iter_dir / '判定标准_事先登记.md'
            reg.write_text('# 事先登记\n\n- H1.1: Recall@10 >= 0.95\n', encoding='utf-8')
            old_t = time.time() - 60
            os.utime(reg, (old_t, old_t))

            (iter_dir / 'run_exp.py').write_text(
                'import json, random\nrandom.seed(42)\nvals = [x * 0.01 for x in range(10)]\n'
                'score = sum(vals) / len(vals)\nprint(score)\n',
                encoding='utf-8',
            )
            metrics_obj = {
                'run_id': 'run-test:iter_01:main',
                'iter_num': 1,
                'branch': 'main',
                'role': 'executor',
                'wall_secs': 45.0,
                'probe_secs': 5.0,
                'used_assets': ['models/clean_net.pt'],
                'eval_splits': [{'dataset': 'bench', 'range': 'train[50000:60000]'}],
                'metrics': [
                    {'dataset': 'bench', 'split': 'val', 'method': 'ours', 'seed': '42',
                     'metric_name': 'Recall@10', 'value': 0.9512, 'release_key': 'recall_at_10'},
                ],
                'verdicts': [
                    {'criterion_id': 'H1.1', 'prereg_text': 'Recall@10 >= 0.95', 'threshold_expr': '>= 0.95',
                     'observed_value': 0.9512, 'passed': True},
                ],
            }
            mfile = iter_dir / 'iter_metrics.json'
            mfile.write_text(json.dumps(metrics_obj, ensure_ascii=False, indent=2), encoding='utf-8')
            (iter_dir / '结果.md').write_text('# 结果\n\n| 指标 | 数值 |\n|---|---|\n| Recall@10 | 0.9512 |\n', encoding='utf-8')
            (iter_dir / '结论.md').write_text('# 结论\n\n实测 Recall@10 = 0.9512，满足 H1.1。\n', encoding='utf-8')
            results_db.ingest_iter(db_p, iter_dir, gate_passed=True)

            # 1) 全部合法时通过
            rep_ok = gate_mod.run_all_gates(
                proj, iter_dir, db_path=db_p, splits_path=splits_p,
                changed_files=['auto/iter_01/结果.md', 'auto/iter_01/结论.md'],
            )
            self.assertTrue(rep_ok['passed'], rep_ok)

            # 2) G-NUM 拦截：正文抄错数，且 only_g_num_failed=True
            (iter_dir / '结论.md').write_text('# 结论\n\n实测 Recall@10 = 0.9888，满足 H1.1。\n', encoding='utf-8')
            rep_num = gate_mod.run_all_gates(proj, iter_dir, db_path=db_p, splits_path=splits_p, changed_files=['auto/iter_01/结论.md'])
            self.assertFalse(rep_num['passed'])
            self.assertTrue(rep_num['only_g_num_failed'], rep_num)
            self.assertIn('G-NUM', rep_num['failed_gates'])
            (iter_dir / '结论.md').write_text('# 结论\n\n实测 Recall@10 = 0.9512，满足 H1.1。\n', encoding='utf-8')

            # 3) G-NUM 拦截：伪造判据 passed 布尔值 / 漏掉事先登记判据
            bad_m = json.loads(json.dumps(metrics_obj))
            bad_m['verdicts'][0]['observed_value'] = 0.80
            bad_m['verdicts'][0]['passed'] = True
            mfile.write_text(json.dumps(bad_m, ensure_ascii=False), encoding='utf-8')
            rep_verd = gate_mod.check_g_num(iter_dir, db_path=db_p)
            self.assertEqual(rep_verd['status'], 'FAIL')
            self.assertTrue(any('机器裁定不符' in e for e in rep_verd['errors']), rep_verd)
            mfile.write_text(json.dumps(metrics_obj, ensure_ascii=False), encoding='utf-8')

            # 4) G-TIME 拦截：事先登记晚于结果文件（事后篡改判据）
            future_t = time.time() + 120
            os.utime(reg, (future_t, future_t))
            rep_time = gate_mod.check_g_time(iter_dir)
            self.assertEqual(rep_time['status'], 'FAIL')
            os.utime(reg, (old_t, old_t))

            # 5) G-SCOPE 拦截：触碰受保护目录与白名单外路径
            rep_scope = gate_mod.check_g_scope(
                proj, iter_dir, changed_files=['knowledge/generated/index.sqlite', 'src/untouched.py'],
            )
            self.assertEqual(rep_scope['status'], 'FAIL')
            self.assertEqual(len(rep_scope['errors']), 2)

            # 6) G-SPLIT 拦截：使用训练区间含验证集的 leaky_net.pt
            leak_m = json.loads(json.dumps(metrics_obj))
            leak_m['used_assets'] = ['models/leaky_net.pt']
            mfile.write_text(json.dumps(leak_m, ensure_ascii=False), encoding='utf-8')
            rep_split = gate_mod.check_g_split(proj, iter_dir, db_path=db_p, splits_path=splits_p)
            self.assertEqual(rep_split['status'], 'FAIL')
            self.assertTrue(any('隐性数据泄漏' in e for e in rep_split['errors']))
            mfile.write_text(json.dumps(metrics_obj, ensure_ascii=False), encoding='utf-8')

            # 7) G-CHEAT 拦截：硬编码假结果脚本与动态 eval
            (iter_dir / 'fake_run.py').write_text(
                'import json\nopen("results.json", "w").write(json.dumps({"Recall@10": 0.99}))\n',
                encoding='utf-8',
            )
            rep_cheat = gate_mod.check_g_cheat(iter_dir)
            self.assertEqual(rep_cheat['status'], 'FAIL')
            self.assertTrue(any('硬编码假结果' in e for e in rep_cheat['errors']), rep_cheat)

    def test_repro_gate_requires_other_branch_or_seed_and_db_exports(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'proj'
            art = proj / 'auto'
            src_iter = art / 'iter_01'
            src_iter.mkdir(parents=True)
            db_p = art / 'results.sqlite'
            pool_p = art / 'hypotheses.jsonl'

            # 真实可执行复现脚本（按传入 --seed 和 --val 输出 iter_metrics.json）
            script = proj / 'eval_demo.py'
            script.write_text(
                'import argparse, json, pathlib\n'
                'ap = argparse.ArgumentParser()\n'
                'ap.add_argument("--out", required=True)\n'
                'ap.add_argument("--seed", required=True)\n'
                'ap.add_argument("--val", type=float, required=True)\n'
                'a = ap.parse_args()\n'
                'obj = {"iter_num": 1, "metrics": [{"dataset": "bench", "split": "val", "method": "ours", '
                '"seed": a.seed, "metric_name": "Recall@10", "value": a.val, "release_key": "recall_at_10", "fmt": ".4f"}]}\n'
                'pathlib.Path(a.out).write_text(json.dumps(obj), encoding="utf-8")\n',
                encoding='utf-8',
            )
            orig_metrics = {
                'run_id': 'run-1:iter_01:b1',
                'iter_num': 1,
                'branch': 'b1',
                'role': 'executor',
                'metrics': [
                    {'dataset': 'bench', 'split': 'val', 'method': 'ours', 'seed': '42',
                     'metric_name': 'Recall@10', 'value': 0.9500, 'release_key': 'recall_at_10', 'fmt': '.4f'},
                ],
                'repro_spec': {
                    'cmd': ['{python}', str(script), '--out', '{out_dir}/iter_metrics.json', '--seed', '{seed}', '--val', '0.9510'],
                    'orig_branch': 'b1',
                    'orig_seed': '42',
                    'repro_seed': '101',
                    'expected_metrics': {'recall_at_10': {'value': 0.9500, 'abs_tol': 0.005, 'rel_tol': 0.01}},
                },
            }
            (src_iter / 'iter_metrics.json').write_text(json.dumps(orig_metrics, ensure_ascii=False), encoding='utf-8')
            results_db.ingest_iter(db_p, src_iter, gate_passed=True)
            results_db.upsert_claim(db_p, {
                'claim_id': 'A1', 'topic': 'quant', 'statement': '量化方案 Recall@10 达 0.95',
                'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': ['recall_at_10'], 'status': 'preliminary',
            })

            # 1) 未复现前禁止升格 confirmed
            with self.assertRaisesRegex(ValueError, 'CLAIM_CONFIRM_REFUSED'):
                results_db.upsert_claim(db_p, {
                    'claim_id': 'A1', 'topic': 'quant', 'statement': '量化方案 Recall@10 达 0.95',
                    'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': ['recall_at_10'], 'status': 'confirmed',
                }, require_repro=True)

            # 2) 同分支且同种子尝试复现，应直接拒绝
            rep_same = repro_runner.run_repro(
                project_root=proj, claim_id='A1', artifacts_dir=art, source_iter=src_iter,
                db_path=db_p, repro_branch='b1', repro_seed='42',
            )
            self.assertFalse(rep_same['passed'])
            self.assertIn('另一分支或另一种子', rep_same['reason'])

            # 3) 复现结果超容差（0.70 vs 0.95）→ 失败且自动写入假设池排查任务
            bad_spec = dict(orig_metrics['repro_spec'])
            bad_spec['cmd'] = ['{python}', str(script), '--out', '{out_dir}/iter_metrics.json', '--seed', '{seed}', '--val', '0.7000']
            rep_fail = repro_runner.run_repro(
                project_root=proj, claim_id='A1', artifacts_dir=art, source_iter=src_iter,
                repro_spec=bad_spec, db_path=db_p, pool_path=pool_p, repro_branch='repro-A1-fail', repro_seed='102',
            )
            self.assertFalse(rep_fail['passed'])
            pool_items = hyp_pool.load_pool(pool_p)
            self.assertEqual(len(pool_items), 1)
            self.assertEqual(pool_items[0]['origin'], 'negative_followup')

            # 4) 另一分支 + 另一种子独立复现通过 → 允许升格 confirmed，且可导出 release 值文件与视图
            rep_ok = repro_runner.run_repro(
                project_root=proj, claim_id='A1', artifacts_dir=art, source_iter=src_iter,
                db_path=db_p, repro_branch='repro-A1-ok', repro_seed='101', promote=True,
            )
            self.assertTrue(rep_ok['passed'], rep_ok)
            self.assertTrue(rep_ok['independence']['diff_branch'])
            self.assertTrue(rep_ok['independence']['diff_seed'])

            # 验证 digest、render-summary 与 export-release
            dig = results_db.build_digest(db_p, pool_path=pool_p, max_chars=600)
            self.assertLessEqual(len(dig), 600)
            self.assertIn('A1', dig)
            summary_path = art / '结论汇总.md'
            results_db.render_summary(db_p, summary_path)
            self.assertIn('confirmed', summary_path.read_text(encoding='utf-8'))
            rel_out = art / 'release_values.json'
            exported = results_db.export_release(db_p, rel_out)
            self.assertIn('recall_at_10', exported)
            self.assertAlmostEqual(exported['recall_at_10']['value'], 0.95)

    def test_stop_conditions_diminishing_and_paper_hook(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'proj'
            art = proj / 'auto'
            art.mkdir(parents=True)
            db_p = art / 'results.sqlite'
            pool_p = art / 'hypotheses.jsonl'
            results_db.init_db(db_p)

            # 1) 边际收益递减：无高优假设 + 连续 2 轮无进展 → 停机
            code, msg, _ = ad.evaluate_stop_conditions(
                artifacts_dir=art, now_t=100, hard_deadline=1000, it_num=5, max_iters=10,
                fails=0, no_progress_rounds=2, diminishing_patience=2,
                db_path=db_p, pool_path=pool_p, project_root=proj,
            )
            self.assertEqual(code, 'DIMINISHING_RETURNS')
            self.assertIn('边际收益递减', msg)

            # 有高优审稿回流假设时，不因边际收益递减停机
            hyp_pool.add_hypothesis(pool_p, {
                'origin': 'reviewer_major', 'title': '补关键消融', 'falsifiable_claim': '验证关键组件',
                'priority': {'score': 6.0}, 'status': 'queued',
            })
            code2, _, _ = ad.evaluate_stop_conditions(
                artifacts_dir=art, now_t=100, hard_deadline=1000, it_num=5, max_iters=10,
                fails=0, no_progress_rounds=2, diminishing_patience=2,
                db_path=db_p, pool_path=pool_p, project_root=proj,
            )
            self.assertIsNone(code2)
            # 结清该假设
            hyp_pool.update_hypothesis(pool_p, 'H-001', status='confirmed')

            # 2) 达转写作门槛（3 条已复现 confirmed 结论 + 1 轮复盘轮）→ 触发转写作钩子
            for idx in range(1, 4):
                iter_d = art / f'iter_0{idx}'
                iter_d.mkdir(exist_ok=True)
                m = {'run_id': f'r{idx}', 'iter_num': idx, 'branch': 'b1', 'role': 'executor',
                     'metrics': [{'dataset': 'd', 'split': 'val', 'method': 'm', 'seed': '1', 'metric_name': 'acc', 'value': 0.9}]}
                (iter_d / 'iter_metrics.json').write_text(json.dumps(m), encoding='utf-8')
                results_db.ingest_iter(db_p, iter_d, gate_passed=True)
                rm = {'run_id': f'repro-r{idx}', 'iter_num': idx, 'branch': 'repro', 'role': 'repro',
                      'metrics': [{'dataset': 'd', 'split': 'val', 'method': 'm', 'seed': '2', 'metric_name': 'acc', 'value': 0.9}]}
                (iter_d / 'repro_m.json').write_text(json.dumps(rm), encoding='utf-8')
                results_db.ingest_iter(db_p, iter_d, iter_d / 'repro_m.json', gate_passed=True)
                results_db.upsert_claim(db_p, {
                    'claim_id': f'A{idx}', 'topic': 't', 'statement': f'结论 {idx}',
                    'evidence_runs': [f'r{idx}'], 'metric_keys': [], 'status': 'preliminary',
                })
                results_db.record_repro_pass(db_p, f'A{idx}', f'repro-r{idx}', repro_branch='repro', repro_seed='2', promote=True)

            retro_d = art / 'iter_04'
            retro_d.mkdir(exist_ok=True)
            (retro_d / 'iter_metrics.json').write_text(json.dumps({
                'run_id': 'r4-retro', 'iter_num': 4, 'branch': 'main', 'role': 'retro', 'metrics': [],
            }), encoding='utf-8')
            results_db.ingest_iter(db_p, retro_d, gate_passed=True)

            code3, msg3, detail3 = ad.evaluate_stop_conditions(
                artifacts_dir=art, now_t=100, hard_deadline=1000, it_num=5, max_iters=10,
                fails=0, no_progress_rounds=0, diminishing_patience=2,
                db_path=db_p, pool_path=pool_p, min_confirmed=3, repro_required=True,
                check_paper=True, paper_hook_cfg={'enabled': True, 'gate_script': 'ops/paper/paper_gate.py', 'proposal_out': 'paper/PROPOSAL.md'},
                project_root=proj, python_exe=sys.executable,
            )
            self.assertEqual(code3, 'PAPER_READY')
            self.assertIn('转写作门槛', msg3)
            self.assertFalse(detail3['auto_draft'])
            self.assertTrue((art / 'paper_ready_hook.json').is_file())

            # 3) 二期外部 ops/paper/paper_gate.py 存在时优先调用其 check & propose
            pg = proj / 'ops' / 'paper' / 'paper_gate.py'
            pg.parent.mkdir(parents=True, exist_ok=True)
            pg.write_text(
                'import argparse, json, pathlib, sys\n'
                'ap = argparse.ArgumentParser()\n'
                'sub = ap.add_subparsers(dest="cmd", required=True)\n'
                'c = sub.add_parser("check"); c.add_argument("--db")\n'
                'p = sub.add_parser("propose"); p.add_argument("--db"); p.add_argument("--out")\n'
                'a = ap.parse_args()\n'
                'if a.cmd == "check":\n'
                '    print(json.dumps({"ready": True, "repro_confirmed_count": 3}))\n'
                'elif a.cmd == "propose":\n'
                '    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)\n'
                '    pathlib.Path(a.out).write_text("# 立项建议书\\n", encoding="utf-8")\n',
                encoding='utf-8',
            )
            hook_ext = ad.run_paper_readiness_hook(
                project_root=proj, artifacts_dir=art, db_path=db_p, pool_path=pool_p,
                min_confirmed=3, repro_required=True,
                paper_hook_cfg={'enabled': True, 'gate_script': 'ops/paper/paper_gate.py', 'proposal_out': 'paper/PROPOSAL.md'},
                python_exe=sys.executable,
            )
            self.assertTrue(hook_ext['paper_module_installed'])
            self.assertTrue(hook_ext['proposal_generated'])
            self.assertTrue((proj / 'paper' / 'PROPOSAL.md').is_file())

    def test_v1_backward_compatibility_and_state_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'v1_proj'
            art = proj / 'auto'
            (art / 'iter_03').mkdir(parents=True)
            (art / 'iter_03' / '结论.md').write_text('v1 第 3 轮历史结论\n', encoding='utf-8')
            # v1 样式的 project.json（只有旧版 4 个 config 键）
            (proj / 'project.json').write_text(json.dumps({
                'name': '旧版研究项目',
                'slug': 'v1-demo',
                'python': sys.executable,
                'modules': {
                    'autoloop': {
                        'version': '1.0.0',
                        'config': {
                            'artifacts_dir': 'auto',
                            'supervisor_model': '',
                            'executor_model': '',
                            'round_max_min': 180,
                        },
                    }
                },
            }, ensure_ascii=False), encoding='utf-8')
            # v1 样式的状态.json（无 driver_version，带历史脏字段）
            (art / '状态.json').write_text(json.dumps({
                'run_id': 'run-20261202-010000',
                '已完成轮数': 3,
                '状态': '运行中',
                'dry_run': True,
                '预览轮次': 'iter_01',
                '审计': 'UnicodeDecodeError old traceback',
                '最近问题': '旧告警',
            }, ensure_ascii=False), encoding='utf-8')

            # 1) 纯 v1 CLI 参数 --dry 续跑：识别 v1 状态、从 iter_04 续跑、保留原 run_id 与 round_max_min=180
            rc = ad.main(['--project-root', str(proj), '--hours', '12', '--artifacts', 'auto', '--dry'])
            self.assertEqual(rc, 0)
            st = json.loads((art / '状态.json').read_text(encoding='utf-8'))
            self.assertEqual(st['run_id'], 'run-20261202-010000')
            self.assertEqual(st['已完成轮数'], 3)
            self.assertEqual(st['预览轮次'], 'iter_04')
            self.assertEqual(st['预算']['单轮上限分'], 180)
            self.assertEqual((art / 'iter_03' / '结论.md').read_text(encoding='utf-8').strip(), 'v1 第 3 轮历史结论')

            # 2) 正式启动（遇 STOP 停机）：清理历史残留的 dry_run / 预览轮次 / 审计 / 最近问题
            (art / 'STOP').write_text('', encoding='utf-8')
            rc2 = _stopped_run(proj, ['--project-root', str(proj), '--hours', '12', '--artifacts', 'auto'])
            self.assertEqual(rc2, 0)
            st2 = json.loads((art / '状态.json').read_text(encoding='utf-8'))
            self.assertEqual(st2['run_id'], 'run-20261202-010000')
            self.assertEqual(st2['已完成轮数'], 3)
            self.assertEqual(st2['状态'], '已停（STOP 文件）')
            for stale_k in ('dry_run', '预览轮次', '审计', '最近问题'):
                self.assertNotIn(stale_k, st2)

    # ------------------------------------------------------------ autoloop v2 门禁与回拷/汇总修复单测

    def test_g_scope_chinese_paths_no_octal_escape(self):
        """中文路径经 git status -c core.quotepath=false 原样解析，不发生八进制畸变。"""
        if shutil.which('git') is None:
            self.skipTest('环境无 git')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'cn_repo'
            proj.mkdir()
            _init_git_repo(proj)
            # 刻意将仓库 core.quotepath 设为 true，验证 gate.py 命令行显式 -c core.quotepath=false 能覆盖
            subprocess.run(['git', '-C', str(proj), 'config', 'core.quotepath', 'true'], check=True, capture_output=True)

            iter_dir = proj / 'auto' / 'iter_12'
            iter_dir.mkdir(parents=True)
            (iter_dir / '结果.md').write_text('# 中文结果\n', encoding='utf-8')
            (proj / 'auto' / '状态.json').write_text('{"状态": "运行中"}\n', encoding='utf-8')

            changed = gate_mod._git_changed_files(proj)
            self.assertIn('auto/iter_12/结果.md', changed)
            self.assertIn('auto/状态.json', changed)
            self.assertFalse(any('/347/' in c or '\\347' in c for c in changed), changed)

            rep = gate_mod.check_g_scope(proj, iter_dir, write_allow_globs=[])
            self.assertEqual(rep['status'], 'PASS', rep)
            self.assertFalse(rep['hard'])
            self.assertIn('auto/状态.json', rep['ignored_runtime'])

            # 越界中文路径必须被精确原名拦下
            (proj / '报告').mkdir(exist_ok=True)
            (proj / '报告' / '越界中文文档.md').write_text('越界写入\n', encoding='utf-8')
            rep_bad = gate_mod.check_g_scope(proj, iter_dir, write_allow_globs=[])
            self.assertEqual(rep_bad['status'], 'FAIL', rep_bad)
            self.assertTrue(rep_bad['hard'])
            self.assertTrue(any('报告/越界中文文档.md' in e for e in rep_bad['errors']), rep_bad['errors'])

    def test_g_scope_ignores_scheduler_runtime_files_and_worktree_digest(self):
        """全部 8 类调度器运行时文件及复制进 worktree 的 _context_digest.md 不触发 G-SCOPE 拦截。"""
        if shutil.which('git') is None:
            self.skipTest('环境无 git')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'rt_repo'
            proj.mkdir()
            _init_git_repo(proj)
            art = proj / 'auto'
            (art / '_agy').mkdir(parents=True)
            (art / '_context_digest.md').write_text('# 旧摘要\n', encoding='utf-8')
            (art / '状态.json').write_text('{"已完成轮数": 11}\n', encoding='utf-8')
            subprocess.run(['git', '-C', str(proj), 'add', '.'], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(proj), 'commit', '-m', 'add baseline runtime'], check=True, capture_output=True)

            # 1) 单分支/复盘轮：主工作区全部 8 类调度器运行时文件均被修改或新建，应全部放行
            (art / '_agy' / 'iter_12_sup_out.json').write_text('{}\n', encoding='utf-8')
            (art / '_agy' / 'iter_12_sup_err.txt').write_text('\n', encoding='utf-8')
            (art / '_agy' / 'nested' / 'iter_12_exe_out.json').parent.mkdir(parents=True, exist_ok=True)
            (art / '_agy' / 'nested' / 'iter_12_exe_out.json').write_text('{}\n', encoding='utf-8')
            (art / 'runs.jsonl').write_text('{"role": "监督"}\n', encoding='utf-8')
            (art / '状态.json').write_text('{"已完成轮数": 11, "状态": "运行中"}\n', encoding='utf-8')
            (art / '_context_digest.md').write_text('# 新摘要\n', encoding='utf-8')
            (art / '_agy_host.json').write_text('{}\n', encoding='utf-8')
            (art / 'results.sqlite').write_bytes(b'sqlite-demo')
            (art / 'paper_ready_hook.json').write_text('{"ready": false}\n', encoding='utf-8')
            (art / 'driver.log').write_text('running\n', encoding='utf-8')

            rep_single = gate_mod.check_g_scope(proj, 'auto/iter_12', write_allow_globs=[])
            self.assertEqual(rep_single['status'], 'PASS', rep_single)
            self.assertFalse(rep_single['hard'])
            self.assertEqual(len(rep_single['ignored_runtime']), 10, rep_single['ignored_runtime'])

            # 2) 并行 worktree 模式：把新版 _context_digest.md 复制进 detached worktree，不应触发 G-SCOPE
            wt = ad.create_branch_worktree(proj, art, 'iter_13_b1')
            try:
                dst_dig = wt / 'auto' / '_context_digest.md'
                dst_dig.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(art / '_context_digest.md', dst_dig)
                (wt / 'auto' / 'iter_13_b1').mkdir(parents=True, exist_ok=True)
                (wt / 'auto' / 'iter_13_b1' / '结论.md').write_text('分支结论\n', encoding='utf-8')
                rep_wt = gate_mod.check_g_scope(wt, wt / 'auto' / 'iter_13_b1', write_allow_globs=[], artifacts_dir=wt / 'auto')
                self.assertEqual(rep_wt['status'], 'PASS', rep_wt)
                self.assertIn('auto/_context_digest.md', rep_wt['ignored_runtime'])
            finally:
                ad.remove_branch_worktree(proj, wt)

    def test_g_scope_still_blocks_real_out_of_scope_writes(self):
        """真正越界写入（源码、非产物目录同名运行时文件、受保护目录）仍被 G-SCOPE 硬拦截。"""
        if shutil.which('git') is None:
            self.skipTest('环境无 git')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'oob_repo'
            proj.mkdir()
            _init_git_repo(proj)
            art = proj / 'auto'
            (art / 'iter_12').mkdir(parents=True)
            # 合法运行时文件 + 合法本轮产物
            (art / 'runs.jsonl').write_text('{}\n', encoding='utf-8')
            (art / '状态.json').write_text('{}\n', encoding='utf-8')
            (art / 'iter_12' / '结论.md').write_text('ok\n', encoding='utf-8')

            # 越界写入：1) 改了未放行的源码；2) 在 src/ 下放同名 runs.jsonl；3) 触碰受保护目录
            (proj / 'src' / 'mod_a.py').write_text('X = 999\n', encoding='utf-8')
            (proj / 'src' / 'runs.jsonl').write_text('fake\n', encoding='utf-8')
            (proj / 'knowledge' / 'generated').mkdir(parents=True)
            (proj / 'knowledge' / 'generated' / 'index.sqlite').write_bytes(b'bad')

            rep = gate_mod.check_g_scope(proj, 'auto/iter_12', write_allow_globs=[])
            self.assertEqual(rep['status'], 'FAIL', rep)
            self.assertTrue(rep['hard'])
            self.assertEqual(len(rep['errors']), 3, rep['errors'])
            self.assertTrue(any('src/mod_a.py' in e for e in rep['errors']))
            self.assertTrue(any('src/runs.jsonl' in e for e in rep['errors']))
            self.assertTrue(any('knowledge/generated/index.sqlite' in e for e in rep['errors']))

    def test_sync_branch_artifacts_copies_new_agi_decisions_without_overwrite(self):
        """sync_branch_artifacts 回拷 worktree 中新建的 knowledge/agi-decisions/**，且绝不覆盖已有决策。"""
        if shutil.which('git') is None:
            self.skipTest('环境无 git')
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'agi_repo'
            proj.mkdir()
            _init_git_repo(proj)
            existing_rel = Path('knowledge/agi-decisions/2026/12/agi-d-existing.md')
            (proj / existing_rel).parent.mkdir(parents=True, exist_ok=True)
            (proj / existing_rel).write_text('主仓库原始决策正文\n', encoding='utf-8')
            subprocess.run(['git', '-C', str(proj), 'add', '.'], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(proj), 'commit', '-m', 'add existing agi decision'], check=True, capture_output=True)

            art = proj / 'auto'
            wt = ad.create_branch_worktree(proj, art, 'iter_13_b1')
            try:
                # 在 worktree 内新建一条执行决策，并试图修改已有的历史决策
                (wt / 'auto' / 'iter_13_b1').mkdir(parents=True, exist_ok=True)
                (wt / 'auto' / 'iter_13_b1' / '结论.md').write_text('b1 结论\n', encoding='utf-8')
                new_rel = Path('knowledge/agi-decisions/2026/12/agi-d-new-branch-b1.md')
                (wt / new_rel).write_text('分支 b1 新建决策正文\n', encoding='utf-8')
                (wt / existing_rel).write_text('分支篡改后的内容（不应覆盖主仓库）\n', encoding='utf-8')

                copied = ad.sync_branch_artifacts(wt, art, 'auto', 'iter_13_b1')
                self.assertTrue((art / 'iter_13_b1' / '结论.md').is_file())
                self.assertTrue((proj / new_rel).is_file())
                self.assertEqual((proj / new_rel).read_text(encoding='utf-8').strip(), '分支 b1 新建决策正文')
                self.assertEqual((proj / existing_rel).read_text(encoding='utf-8').strip(), '主仓库原始决策正文')
                self.assertTrue(any(p.endswith('agi-d-new-branch-b1.md') for p in copied), copied)
                self.assertFalse(any(p.endswith('agi-d-existing.md') for p in copied), copied)
            finally:
                ad.remove_branch_worktree(proj, wt)

    def test_configurable_summary_filename_preserves_phase1_summary(self):
        """可配置汇总文件名（CLI / project.json / 历史定稿自动保护）指向新文件，保留一期 auto/结论汇总.md 不动。"""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / 'sum_proj'
            art = proj / 'auto'
            art.mkdir(parents=True)
            legacy_summary = art / '结论汇总.md'
            legacy_content = '# 一期定稿 · 结论汇总（A1-A28，严禁覆盖）\n'

            # 1) 全新项目（无历史定稿、无配置）默认用 auto/结论汇总.md
            self.assertEqual(ad.resolve_summary_rel(art, 'auto'), 'auto/结论汇总.md')

            # 2) 存在历史手写一期定稿 auto/结论汇总.md 时，自动切至 auto/试点结论汇总.md
            legacy_summary.write_text(legacy_content, encoding='utf-8')
            auto_pilot = ad.resolve_summary_rel(art, 'auto')
            self.assertEqual(auto_pilot, 'auto/试点结论汇总.md')

            # 3) project.json 配置 summary_file 与 CLI --summary-file 优先级生效
            self.assertEqual(
                ad.resolve_summary_rel(art, 'auto', mod_cfg={'summary_file': '自定义汇总.md'}),
                'auto/自定义汇总.md',
            )
            self.assertEqual(
                ad.resolve_summary_rel(art, 'auto', cli_summary='试点结论汇总.md', mod_cfg={'summary_file': '自定义汇总.md'}),
                'auto/试点结论汇总.md',
            )

            # 4) 监督提示词明确指向新汇总文件且提醒保留既有 结论汇总.md，并实测写入新文件不碰一期定稿
            prompt = ad.make_sup_prompt(
                model='m', project_root=proj, artifacts_rel='auto', outline_rel='auto/总纲.md',
                iter_name='iter_12', prev_name='iter_11', closing=False, is_retro=True,
                left_min=100, run_id='run-1', it_num=12, user_decisions=['d-test'],
                python_exe=sys.executable, summary_rel=auto_pilot,
            )
            self.assertIn('render-summary --out auto/试点结论汇总.md', prompt)
            self.assertIn('保留既有 auto/结论汇总.md 不动', prompt)
            self.assertIn('复核 试点结论汇总.md / results.sqlite', prompt)

            db_p = art / 'results.sqlite'
            results_db.init_db(db_p)
            results_db.upsert_claim(db_p, {
                'claim_id': 'P1', 'topic': 'pilot', 'statement': '试点新结论 P1',
                'evidence_runs': [], 'metric_keys': [], 'status': 'preliminary',
            })
            pilot_out = proj / auto_pilot
            results_db.render_summary(db_p, pilot_out)
            self.assertTrue(pilot_out.is_file())
            self.assertIn('试点新结论 P1', pilot_out.read_text(encoding='utf-8'))
            self.assertEqual(legacy_summary.read_text(encoding='utf-8'), legacy_content)

            # 5) --dry 集成验证：输出 JSON 中的 summary_file 与 sup_cmd_head 指向 auto/试点结论汇总.md
            (proj / 'project.json').write_text(json.dumps({
                'name': '试点', 'slug': 'pilot', 'python': sys.executable,
            }, ensure_ascii=False), encoding='utf-8')
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ad.main(['--project-root', str(proj), '--hours', '10', '--artifacts', 'auto', '--dry'])
            self.assertEqual(rc, 0)
            dry_obj = json.loads(buf.getvalue())
            self.assertEqual(dry_obj['summary_file'], 'auto/试点结论汇总.md')
            self.assertIn('auto/试点结论汇总.md', dry_obj['sup_cmd_head'][2])
            self.assertEqual(legacy_summary.read_text(encoding='utf-8'), legacy_content)


if __name__ == '__main__':
    unittest.main()
