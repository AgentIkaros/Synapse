"""paper 模块单元测试（纯标准库，仅用虚构示例数据，零联网）。

覆盖核心门禁与闭环：
1. 只允许已复现 confirmed 结论进主声明（approve / validate-outline / check-claims）；
2. 数字不一致时层 A 门禁拦下（旧数 / 标签值不符 / 未定义宏 / 手改 values.tex）；
3. Bib-Verify 待核清单自动生成、核实简报与离线清零门禁；
4. 外部审稿钩子缺省关闭，只有显式启用 + 层 A 全绿 + 用户明示“审稿”才触发；
5. 审稿缺实验意见按 A/B/C 分流并回流至 autoloop 假设池（reviewer_major 最高优先），循环受 3 轮硬上限约束；
6. 与 autoloop v2 paper_hook 联调、D4 跨模型家族检查、图表绑定、成稿打包、零联网静态扫描与 research 模块组安装卸载。
"""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TEMPLATE_BASE = HERE.parents[1]
AUTOLOOP_OPS = TEMPLATE_BASE / 'modules' / 'autoloop' / 'root' / 'ops' / 'autoloop'
RELEASE_SCRIPT = TEMPLATE_BASE / 'modules' / 'release' / 'tools' / 'release.py'
PAPER_OPS = HERE / 'root' / 'ops' / 'paper'

for _p in (str(PAPER_OPS), str(AUTOLOOP_OPS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import auto_driver as ad  # noqa: E402
import bib_check  # noqa: E402
import hyp_pool  # noqa: E402
import paper_audit  # noqa: E402
import paper_bind  # noqa: E402
import paper_common as pc  # noqa: E402
import paper_gate  # noqa: E402
import results_db  # noqa: E402
import review_bridge  # noqa: E402


def _build_fixture_project(root):
    """在临时目录中构造含 results.sqlite、release 工具与虚构已复现数据的研究项目。"""
    root = Path(root)
    (root / 'auto').mkdir(parents=True, exist_ok=True)
    (root / 'paper' / 'latex' / 'sections').mkdir(parents=True, exist_ok=True)
    (root / 'paper' / 'latex' / 'figures').mkdir(parents=True, exist_ok=True)
    (root / 'paper' / 'latex' / 'tables').mkdir(parents=True, exist_ok=True)
    (root / 'paper' / 'work').mkdir(parents=True, exist_ok=True)
    (root / 'paper' / 'build').mkdir(parents=True, exist_ok=True)
    (root / 'modules' / 'release' / 'tools').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RELEASE_SCRIPT, root / 'modules' / 'release' / 'tools' / 'release.py')

    pj = {
        'name': '虚构基准研究项目',
        'slug': 'demo-research',
        'python': sys.executable,
        'template_root': TEMPLATE_BASE.as_posix(),
        'modules': {
            'release': {
                'version': '1.1.0',
                'config': {
                    'releases_dir': 'releases',
                    'scan_globs': ['paper/latex/**/*.tex'],
                    'units': {},
                },
            },
            'paper': {
                'version': '1.0.0',
                'config': json.loads((HERE / 'module.json').read_text(encoding='utf-8'))['config'],
            },
        },
    }
    pj['modules']['paper']['config']['models'].update(draft_en='openai:synthetic-draft',self_review='google:synthetic-review')
    pc.write_json_atomic(root / 'project.json', pj)

    db_p = root / 'auto' / 'results.sqlite'
    results_db.init_db(db_p)

    # 3 条已独立复现的 confirmed 结论（A1/A2/A3） + 1 条未复现 confirmed（A4）
    # + 1 条 conditional（A5） + 1 条 preliminary（A6） + 1 条 refuted（A7）
    for idx, (rk, val, unit, label) in enumerate([
        ('acc_main', 92.4, '%', '主准确率'),
        ('lat_p99', 14.2, 'ms', '尾延迟'),
        ('mem_peak', 1.80, 'GB', '峰值内存'),
    ], 1):
        it_dir = root / 'auto' / f'iter_0{idx}'
        it_dir.mkdir(parents=True, exist_ok=True)
        m = {
            'run_id': f'run-1:iter_0{idx}:b1',
            'iter_num': idx,
            'branch': 'b1',
            'role': 'executor',
            'metrics': [{
                'dataset': 'Bench-A', 'split': 'val', 'method': 'Proto-X', 'seed': '42',
                'metric_name': label, 'value': val, 'unit': unit, 'fmt': '.1f' if unit != 'GB' else '.2f',
                'release_key': rk,
            }],
        }
        (it_dir / 'iter_metrics.json').write_text(json.dumps(m, ensure_ascii=False), encoding='utf-8')
        results_db.ingest_iter(db_p, it_dir, gate_passed=True)

        rm = {
            'run_id': f'run-1:repro_0{idx}:r1',
            'iter_num': idx,
            'branch': 'repro',
            'role': 'repro',
            'metrics': [{
                'dataset': 'Bench-A', 'split': 'val', 'method': 'Proto-X', 'seed': '101',
                'metric_name': label, 'value': val, 'unit': unit, 'fmt': '.1f' if unit != 'GB' else '.2f',
                'release_key': rk,
            }],
        }
        (it_dir / 'repro_metrics.json').write_text(json.dumps(rm, ensure_ascii=False), encoding='utf-8')
        results_db.ingest_iter(db_p, it_dir, it_dir / 'repro_metrics.json', gate_passed=True)

        results_db.upsert_claim(db_p, {
            'claim_id': f'A{idx}',
            'topic': f'topic-{idx}',
            'statement': f'Proto-X 在 Bench-A 上达成 {label} {val} {unit}',
            'evidence_runs': [f'run-1:iter_0{idx}:b1'],
            'metric_keys': [rk],
            'status': 'preliminary',
        })
        results_db.record_repro_pass(
            db_p, f'A{idx}', f'run-1:repro_0{idx}:r1',
            repro_branch='repro', repro_seed='101', promote=True,
        )

    # 1 轮复盘轮 + 1 条负结果
    retro_dir = root / 'auto' / 'iter_04'
    retro_dir.mkdir(parents=True, exist_ok=True)
    (retro_dir / 'iter_metrics.json').write_text(json.dumps({
        'run_id': 'run-1:iter_04:retro',
        'iter_num': 4,
        'branch': 'main',
        'role': 'retro',
        'metrics': [],
        'negatives': [{
            'neg_id': 'N1',
            'claim_id': 'A7',
            'title': '无温度缩放时低精度分支退化',
            'failure_condition': 'batch < 8 且无归一化',
            'root_cause': '方差漂移',
            'avoid_keywords': ['低精度', '无归一化'],
        }],
    }, ensure_ascii=False), encoding='utf-8')
    results_db.ingest_iter(db_p, retro_dir, gate_passed=True)

    # 未复现 confirmed（绕过 repro 写入用于测下游拦截）、conditional、preliminary、refuted
    results_db.upsert_claim(db_p, {
        'claim_id': 'A4', 'topic': 'unrepro', 'statement': '未复现的高吞吐声明',
        'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': [], 'status': 'confirmed', 'repro_verified': False,
    }, require_repro=False)
    results_db.upsert_claim(db_p, {
        'claim_id': 'A5', 'topic': 'cond', 'statement': '高稀疏场景下缓存命中率升 12%',
        'condition_scope': '仅限稀疏度 > 0.8', 'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': [], 'status': 'conditional',
    })
    results_db.upsert_claim(db_p, {
        'claim_id': 'A6', 'topic': 'prelim', 'statement': '单次试跑显示扩展至大规模可能提速',
        'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': [], 'status': 'preliminary',
    })
    results_db.upsert_claim(db_p, {
        'claim_id': 'A7', 'topic': 'refuted', 'statement': '去掉归一化仍保持精度（已证伪）',
        'evidence_runs': ['run-1:iter_01:b1'], 'metric_keys': [], 'status': 'refuted',
    })

    # 给 release.py 的单位表补 GB，便于 scan 识别
    pj['modules']['release']['config']['units'] = {'GB': ['bytes', 1e9]}
    pc.write_json_atomic(root / 'project.json', pj)
    return db_p


def _write_clean_bib(root):
    """写入一套已通过 Bib-Verify 的干净引用文件与台账。"""
    (root / 'paper' / 'latex' / 'references.bib').write_text(
        '@inproceedings{alpha2024,\n'
        '  author = {Alpha, A. and Beta, B.},\n'
        '  title = {Fast Benchmarking for Structured Models},\n'
        '  booktitle = {Proc. DemoConf},\n'
        '  year = {2024},\n'
        '  doi = {10.0000/demo.2024.001}\n'
        '}\n',
        encoding='utf-8',
    )
    (root / 'paper' / 'bib_verified.csv').write_text(
        'bib_key,authors,title,year,doi_or_id,source_url,verified_date\n'
        'alpha2024,"Alpha, A.; Beta, B.",Fast Benchmarking for Structured Models,2024,10.0000/demo.2024.001,https://api.crossref.org/works/10.0000/demo.2024.001,2026-12-03\n',
        encoding='utf-8',
    )


class PaperModuleTest(unittest.TestCase):
    def test_only_confirmed_claims_allowed_in_main(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            app_p = root / 'paper' / 'APPROVED.json'
            prop_p = root / 'paper' / 'PROPOSAL.md'

            # 1) 成熟度门禁通过并产出 PROPOSAL.md（隔离 preliminary）
            chk = paper_gate.check_readiness(db_p, min_confirmed=3, min_retro_rounds=1, require_repro=True)
            self.assertTrue(chk['ready'], chk)
            self.assertEqual(chk['repro_confirmed_ids'], ['A1', 'A2', 'A3'])

            paper_gate.generate_proposal(db_p, prop_p)
            prop_txt = prop_p.read_text(encoding='utf-8')
            self.assertIn('隔离区：不可进入主声明的观察与未复现项', prop_txt)
            self.assertIn('[preliminary] A6', prop_txt)
            self.assertIn('[未复现 confirmed] A4', prop_txt)

            # 2) approve 拒绝 preliminary / 未复现 confirmed / conditional 进主声明
            for bad_list in (['A1', 'A6'], ['A1', 'A4'], ['A1', 'A5'], ['A1', 'A7']):
                with self.assertRaisesRegex(ValueError, 'APPROVE_REFUSED'):
                    paper_gate.approve_proposal(db_p, app_p, main_claims=bad_list, venue='DemoConf')

            approved = paper_gate.approve_proposal(
                db_p, app_p, main_claims=['A1', 'A2', 'A3'], conditional_claims=['A5'],
                venue='DemoConf', lang='en', page_budget=8, decision_id='d-20261203-000001-paper',
            )
            self.assertEqual(approved['approved_main_claims'], ['A1', 'A2', 'A3'])

            # 3) validate-outline 拒绝大纲主贡献引用 preliminary (A6)
            ol_p = root / 'paper' / 'outline.json'
            ol_p.write_text(json.dumps({
                'contributions': [{'id': 'C1', 'claim_ids': ['A1', 'A6']}],
            }, ensure_ascii=False), encoding='utf-8')
            v_bad = paper_gate.validate_outline(ol_p, db_p, approved_path=app_p)
            self.assertFalse(v_bad['passed'])
            self.assertTrue(any('A6' in e for e in v_bad['errors']), v_bad)

            ol_p.write_text(json.dumps({
                'contributions': [{'id': 'C1', 'claim_ids': ['A1', 'A2']}, {'id': 'C2', 'claim_ids': ['A3']}],
            }, ensure_ascii=False), encoding='utf-8')
            v_ok = paper_gate.validate_outline(ol_p, db_p, approved_path=app_p)
            self.assertTrue(v_ok['passed'], v_ok)

            # 4) 冻结数源后，check-claims 拦截主声明中的 preliminary / 未复现 / conditional / refuted
            paper_bind.freeze_release(root, db_p, 'R01')
            sec_main = root / 'paper' / 'latex' / 'sections' / 'sec01_intro.tex'
            sec_lim = root / 'paper' / 'latex' / 'sections' / 'sec05_limitations.tex'

            sec_main.write_text(
                '\\section{Introduction}\n'
                'Our method achieves \\V{acc_main} accuracy and \\V{lat_p99} latency. % claim:A1, A2\n',
                encoding='utf-8',
            )
            sec_lim.write_text(
                '\\section{Limitations and Future Work}\n'
                'As a preliminary observation, larger scale shows promise. % claim:A6\n',
                encoding='utf-8',
            )
            res_ok = paper_bind.check_claims(root / 'paper' / 'latex', db_p, approved_path=app_p)
            self.assertTrue(res_ok['passed'], res_ok)

            # 往主声明注入 A6(preliminary)、A4(未复现)、A5(conditional)、A7(refuted) 都必须拦下
            for bad_cid in ('A6', 'A4', 'A5', 'A7'):
                sec_main.write_text(
                    '\\section{Main Results}\n'
                    f'We claim strong gain \\V{{acc_main}}. % claim:{bad_cid}\n',
                    encoding='utf-8',
                )
                res_bad = paper_bind.check_claims(root / 'paper' / 'latex', db_p, approved_path=app_p)
                self.assertFalse(res_bad['passed'], f'{bad_cid} 应被主声明门禁拦下')
                self.assertTrue(any(bad_cid in e for e in res_bad['errors']), res_bad)

    def test_numeric_mismatch_blocked_by_audit_gate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            app_p = root / 'paper' / 'APPROVED.json'
            paper_gate.approve_proposal(db_p, app_p, main_claims=['A1', 'A2', 'A3'], venue='DemoConf')
            _write_clean_bib(root)

            # 先发 R01（旧主准确率 88.5%），再更新结果库并冻结 R02（92.4%）
            v1_path = root / 'paper' / 'v_r01.json'
            v1_path.write_text(json.dumps({
                'acc_main': {'value': 88.5, 'unit': '%', 'fmt': '.1f', 'source': 'iter_00', 'label': '主准确率'},
                'lat_p99': {'value': 19.0, 'unit': 'ms', 'fmt': '.1f', 'source': 'iter_00', 'label': '尾延迟'},
                'mem_peak': {'value': 2.50, 'unit': 'GB', 'fmt': '.2f', 'source': 'iter_00', 'label': '峰值内存'},
            }, ensure_ascii=False), encoding='utf-8')
            p_mk = subprocess.run(
                [sys.executable, '-I', str(root / 'modules' / 'release' / 'tools' / 'release.py'),
                 'make', '--id', 'R01', '--values', str(v1_path), '--note', '基线版'],
                cwd=str(root), capture_output=True, text=True, encoding='utf-8',
            )
            self.assertEqual(p_mk.returncode, 0, p_mk.stderr)
            paper_bind.freeze_release(root, db_p, 'R02', note='复现定稿版')

            sec = root / 'paper' / 'latex' / 'sections' / 'sec03_results.tex'
            sec.write_text(
                '\\section{Experiments}\n'
                'Proto-X achieves \\V{acc_main} with \\V{lat_p99} \\cite{alpha2024}. % claim:A1, A2\n',
                encoding='utf-8',
            )

            # 1) 全一致时层 A 通过
            rep_ok = paper_audit.run_audit(root, round_name='r1', skip_compile=True)
            self.assertTrue(rep_ok['passed'], rep_ok)

            # 2) 正文手写 R01 旧值（88.5 %）→ release_scan_gate 拦截
            sec.write_text(
                '\\section{Experiments}\n'
                'Proto-X achieves 88.5 \\% accuracy \\cite{alpha2024}. % claim:A1\n',
                encoding='utf-8',
            )
            rep_old = paper_audit.run_audit(root, round_name='r1_old', skip_compile=True)
            self.assertFalse(rep_old['passed'])
            self.assertIn('release_scan_gate', rep_old['failed_checks'])
            self.assertGreaterEqual(rep_old['checks']['release_scan_gate']['old_count'], 1)

            # 3) 正文写与 label 冲突的错误数字（主准确率 77.7 %）→ release_scan_gate 拦截
            sec.write_text(
                '\\section{Experiments}\n'
                'Bench-A Proto-X 主准确率 77.7 \\% \\cite{alpha2024}. % claim:A1\n',
                encoding='utf-8',
            )
            rep_mis = paper_audit.run_audit(root, round_name='r1_mis', skip_compile=True)
            self.assertFalse(rep_mis['passed'])
            self.assertIn('release_scan_gate', rep_mis['failed_checks'])
            self.assertGreaterEqual(rep_mis['checks']['release_scan_gate']['mismatch_count'], 1)

            # 4) 正文引用未定义宏 \V{ghost_key} → claims_gate 拦截
            sec.write_text(
                '\\section{Experiments}\n'
                'Proto-X achieves \\V{ghost_key} \\cite{alpha2024}. % claim:A1\n',
                encoding='utf-8',
            )
            rep_ghost = paper_audit.run_audit(root, round_name='r1_ghost', skip_compile=True)
            self.assertFalse(rep_ghost['passed'])
            self.assertIn('claims_gate', rep_ghost['failed_checks'])

            # 5) 手改 values.tex 里的数字导致与 R02 发布包不一致 → values_tex_gate 拦截
            sec.write_text(
                '\\section{Experiments}\n'
                'Proto-X achieves \\V{acc_main} \\cite{alpha2024}. % claim:A1\n',
                encoding='utf-8',
            )
            vtex = root / 'paper' / 'latex' / 'values.tex'
            vtex.write_text(vtex.read_text(encoding='utf-8').replace('92.4', '99.9'), encoding='utf-8')
            rep_tamper = paper_audit.run_audit(root, round_name='r1_tamper', skip_compile=True)
            self.assertFalse(rep_tamper['passed'])
            self.assertIn('values_tex_gate', rep_tamper['failed_checks'])

    def test_bib_verify_todo_generation_and_offline_gate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            paper_gate.approve_proposal(db_p, root / 'paper' / 'APPROVED.json', main_claims=['A1', 'A2', 'A3'])
            paper_bind.freeze_release(root, db_p, 'R01')

            sec = root / 'paper' / 'latex' / 'sections' / 'sec01_intro.tex'
            sec.write_text(
                '\\section{Introduction}\n'
                'Prior baselines \\cite{UNVERIFIED:alpha2024_fast, UNVERIFIED:beta2025_bound} leave latency open.\n'
                'Proto-X reaches \\V{acc_main}. % claim:A1\n',
                encoding='utf-8',
            )
            (root / 'paper' / 'work' / 'bib_todo_sec01.jsonl').write_text(
                json.dumps({
                    'key': 'UNVERIFIED:alpha2024_fast',
                    'claim_context': 'Prior fast baseline',
                    'memory_hint': 'Alpha et al., 2024, DemoConf',
                    'status': 'pending',
                }, ensure_ascii=False) + '\n',
                encoding='utf-8',
            )

            # 1) 自动生成 paper/bib_todo.jsonl，含合并后的线索与默认执行者配置
            todo_p = root / 'paper' / 'bib_todo.jsonl'
            col = bib_check.collect_unverified(
                root / 'paper' / 'latex', todo_p,
                work_dir=root / 'paper' / 'work', cfg=pc.load_paper_config(root),
            )
            self.assertEqual(col['total_unverified'], 2)
            self.assertEqual(col['pending_count'], 2)
            self.assertEqual(col['executor'], 'coordinator')
            self.assertFalse(col['auto_fetch'])
            rows = [json.loads(x) for x in todo_p.read_text(encoding='utf-8').splitlines() if x.strip()]
            by_k = {r['key']: r for r in rows}
            self.assertEqual(by_k['UNVERIFIED:alpha2024_fast']['memory_hint'], 'Alpha et al., 2024, DemoConf')
            self.assertIn('CrossRef', by_k['UNVERIFIED:beta2025_bound']['verify_sources'])

            # 2) 可配置生成发给 独立核查员 的一次性核实简报
            brief_p = root / 'paper' / 'bib_verify_brief.md'
            br = bib_check.generate_verify_brief(todo_p, brief_p, executor='independent_verifier', cfg=pc.load_paper_config(root))
            self.assertEqual(br['pending_count'], 2)
            self.assertIn('`independent_verifier`', brief_p.read_text(encoding='utf-8'))

            # 3) 未清零前 bib_check.scan 与 paper_audit 均拦下
            sc_bad = bib_check.scan_bib(
                root / 'paper' / 'latex',
                root / 'paper' / 'latex' / 'references.bib',
                root / 'paper' / 'bib_verified.csv',
                todo_path=todo_p,
            )
            self.assertFalse(sc_bad['passed'])
            self.assertEqual(len(sc_bad['unverified_in_tex']), 2)

            aud_bad = paper_audit.run_audit(root, round_name='r1_bib', skip_compile=True)
            self.assertFalse(aud_bad['passed'])
            self.assertIn('bib_gate', aud_bad['failed_checks'])

            # 4) 替换占位但台账缺字段仍拦下；补齐完整核实记录后放行
            sec.write_text(
                '\\section{Introduction}\n'
                'Prior baselines \\cite{alpha2024} leave latency open.\n'
                'Proto-X reaches \\V{acc_main}. % claim:A1\n',
                encoding='utf-8',
            )
            _write_clean_bib(root)
            # 先测缺 doi_or_id 占位
            (root / 'paper' / 'bib_verified.csv').write_text(
                'bib_key,authors,title,year,doi_or_id,source_url,verified_date\n'
                'alpha2024,"Alpha, A.",Fast Benchmarking,2024,TBD,https://api.crossref.org/x,2026-12-03\n',
                encoding='utf-8',
            )
            sc_tbd = bib_check.scan_bib(
                root / 'paper' / 'latex',
                root / 'paper' / 'latex' / 'references.bib',
                root / 'paper' / 'bib_verified.csv',
            )
            self.assertFalse(sc_tbd['passed'])
            self.assertTrue(sc_tbd['ledger_errors'])

            _write_clean_bib(root)
            sc_ok = bib_check.scan_bib(
                root / 'paper' / 'latex',
                root / 'paper' / 'latex' / 'references.bib',
                root / 'paper' / 'bib_verified.csv',
            )
            self.assertTrue(sc_ok['passed'], sc_ok)

    def test_external_review_hook_disabled_by_default_and_explicit_trigger_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            _build_fixture_project(root)
            audit_p = root / 'paper' / 'reviews' / 'self_r1' / 'audit_report.json'
            pdf_p = root / 'paper' / 'build' / 'draft_v1.pdf'
            pdf_p.write_bytes(b'%PDF-1.4\n% demo\n')
            pc.write_json_atomic(audit_p, {'passed': True, 'round': 'r1'})

            # 1) 缺省配置：enabled=false，即使传了“审稿”也不开（CLI 返回 2）
            with contextlib.redirect_stdout(io.StringIO()):
                rc_def = review_bridge.main([
                    '--project-root', str(root), 'external-review-hook',
                    '--audit', str(audit_p), '--pdf', str(pdf_p), '--owner-trigger', '请帮我审稿',
                ])
            self.assertEqual(rc_def, 2)
            r_def = review_bridge.check_external_review_hook(root, audit_p, pdf_p, owner_trigger='请帮我审稿')
            self.assertFalse(r_def['triggered'])
            self.assertEqual(r_def['status'], 'DISABLED')

            # 2) 在项目配置显式开启，但层 A 未过 → 拦截
            pj = pc.load_project_config(root)
            pj['modules']['paper']['config']['external_review_hook'].update({
                'enabled': True, 'provider': 'local_custom_reviewer',
            })
            pc.write_json_atomic(root / 'project.json', pj)
            pc.write_json_atomic(audit_p, {'passed': False, 'failed_checks': ['bib_gate']})
            r_no_a = review_bridge.check_external_review_hook(root, audit_p, pdf_p, owner_trigger='审稿')
            self.assertFalse(r_no_a['triggered'])
            self.assertEqual(r_no_a['status'], 'LAYER_A_NOT_PASSED')

            # 3) 层 A 全绿，但用户未显式说“审稿” → 等待触发（不自动开）
            pc.write_json_atomic(audit_p, {'passed': True, 'round': 'r1'})
            r_wait1 = review_bridge.check_external_review_hook(root, audit_p, pdf_p, owner_trigger='')
            self.assertFalse(r_wait1['triggered'])
            self.assertEqual(r_wait1['status'], 'AWAITING_OWNER_TRIGGER')
            self.assertIn('审稿', r_wait1['owner_prompt'])

            r_wait2 = review_bridge.check_external_review_hook(root, audit_p, pdf_p, owner_trigger='先看下排版')
            self.assertFalse(r_wait2['triggered'])
            self.assertEqual(r_wait2['status'], 'AWAITING_OWNER_TRIGGER')

            # 4) 显式开启 + 层 A 全绿 + 用户明确说“审稿” → 放行（CLI 返回 0）
            hook_out = root / 'paper' / 'reviews' / 'external_hook_r1.json'
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ok = review_bridge.main([
                    '--project-root', str(root), 'external-review-hook',
                    '--audit', str(audit_p), '--pdf', str(pdf_p),
                    '--owner-trigger', '层 A 过了，请启动审稿', '--out', str(hook_out),
                ])
            self.assertEqual(rc_ok, 0)
            hook_obj = json.loads(hook_out.read_text(encoding='utf-8'))
            self.assertTrue(hook_obj['triggered'])
            self.assertEqual(hook_obj['status'], 'READY_FOR_EXTERNAL_PROVIDER')

    def test_missing_experiment_pushes_back_to_autoloop_pool(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            pool_p = root / 'auto' / 'hypotheses.jsonl'
            # 先放一条普通高优探索假设
            hyp_pool.add_hypothesis(pool_p, {
                'origin': 'outline',
                'title': '常规参数扫描',
                'falsifiable_claim': '调整深度后指标波动 < 1%',
                'priority': {'score': 8.5},
                'write_scope': ['src/sweep.py'],
            })

            rev_md = root / 'paper' / 'reviews' / 'r1' / 'review.md'
            rev_md.parent.mkdir(parents=True, exist_ok=True)
            rev_md.write_text(
                '# 第一轮审稿意见\n\n'
                '- [A-minor] 引言第 2 段措辞偏口语，请润色。\n'
                '- [B-major] 缺少对模块 Beta 的消融实验，请补充消融对照并验证多种子区间（scope: src/ablation_beta.py）。\n'
                '- [B-major] 需补实验验证高噪声分布下的鲁棒性。\n'
                '- [C-major] 建议把研究范围缩窄到单一架构。\n',
                encoding='utf-8',
            )
            tasks_p = root / 'paper' / 'reviews' / 'r1' / 'tasks.json'
            tri = review_bridge.triage_review(rev_md, 'r1', tasks_p, max_rounds=3)
            self.assertEqual(tri['counts'], {'A': 1, 'B': 2, 'C': 1})
            self.assertFalse(tri['stopped_by_round_cap'])

            # 超过 3 轮硬上限时拒绝继续自动修订
            tri_cap = review_bridge.triage_review(rev_md, 'r4', root / 'paper' / 'reviews' / 'r4' / 'tasks.json', max_rounds=3)
            self.assertTrue(tri_cap['stopped_by_round_cap'])
            self.assertEqual(tri_cap['status'], 'MAX_ROUNDS_REACHED')

            # B 类缺实验回流至 autoloop 假设池
            pb = review_bridge.push_back_to_pool(root, tasks_p, pool_p, db_path=db_p, autoloop_dir=AUTOLOOP_OPS)
            self.assertEqual(pb['pushed_count'], 2)
            self.assertTrue(pb['db_synced'])

            # 验证在 autoloop hyp_pool 中处于最高优先级首位（origin=reviewer_major）
            pool = hyp_pool.load_pool(pool_p)
            self.assertEqual(len(pool), 3)
            batch = hyp_pool.pick_batch(pool, max_branches=2)
            self.assertEqual(batch[0]['origin'], 'reviewer_major')
            self.assertIn('审稿补实验', batch[0]['title'])

            # 重复执行 push-back 幂等，不重复写入
            pb2 = review_bridge.push_back_to_pool(root, tasks_p, pool_p, db_path=db_p, autoloop_dir=AUTOLOOP_OPS)
            self.assertEqual(pb2['pushed_count'], 0)
            self.assertEqual(len(pb2['skipped_already_pushed']), 2)
            self.assertEqual(len(hyp_pool.load_pool(pool_p)), 3)

    def test_autoloop_v2_paper_hook_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            # 把真实 paper 模块脚本装进临时项目的 ops/paper/
            dst_ops = root / 'ops' / 'paper'
            shutil.copytree(PAPER_OPS, dst_ops)
            pool_p = root / 'auto' / 'hypotheses.jsonl'

            res = ad.run_paper_readiness_hook(
                project_root=root,
                artifacts_dir=root / 'auto',
                db_path=db_p,
                pool_path=pool_p,
                min_confirmed=3,
                repro_required=True,
                paper_hook_cfg={
                    'enabled': True,
                    'gate_script': 'ops/paper/paper_gate.py',
                    'proposal_out': 'paper/PROPOSAL.md',
                    'auto_draft': False,
                },
                python_exe=sys.executable,
            )
            self.assertTrue(res['ready'], res)
            self.assertTrue(res['paper_module_installed'])
            self.assertTrue(res['proposal_generated'])
            self.assertFalse(res['auto_draft'])
            self.assertTrue((root / 'paper' / 'PROPOSAL.md').is_file())
            self.assertIn('A1', (root / 'paper' / 'PROPOSAL.md').read_text(encoding='utf-8'))

    def test_registered_family_allowlist(self):
        self.assertEqual(pc.model_family('unregistered-model'), 'unknown')
        self.assertFalse(pc.is_cross_family('unregistered-model', 'google:synthetic')[0])
        self.assertFalse(pc.is_cross_family('openai:a', 'codex:b')[0])
        self.assertFalse(pc.is_cross_family('local:a', 'local:b')[0])
        self.assertTrue(pc.is_cross_family('openai:a', 'google:b')[0])

    def test_cross_family_review_model_gate_and_defaults(self):
        cfg = json.loads((HERE / 'module.json').read_text(encoding='utf-8'))['config']
        models = cfg['models']
        self.assertEqual(models['propose_and_outline'], '')
        self.assertEqual(models['self_review'], '')
        self.assertEqual(models['self_review_alt'], '')
        self.assertEqual(models['draft_en'], '')
        self.assertEqual(models['revise_en'], '')
        self.assertEqual(models['report_zh_and_figures'], '')
        self.assertTrue(models['require_cross_family_review'])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            paper_gate.approve_proposal(db_p, root / 'paper' / 'APPROVED.json', main_claims=['A1', 'A2', 'A3'])
            paper_bind.freeze_release(root, db_p, 'R01')
            _write_clean_bib(root)
            (root / 'paper' / 'latex' / 'sections' / 'sec01_intro.tex').write_text(
                '\\section{Intro}\nProto-X achieves \\V{acc_main} \\cite{alpha2024}. % claim:A1\n',
                encoding='utf-8',
            )

            # 同家族（同一模拟系列）拦截
            r_same = paper_audit.run_audit(
                root, round_name='r1_same', draft_model='openai:synthetic-draft', review_model='openai:synthetic-check', skip_compile=True,
            )
            self.assertFalse(r_same['passed'])
            self.assertIn('cross_family_model_gate', r_same['failed_checks'])

            # 跨家族（不同模拟系列）放行
            r_diff = paper_audit.run_audit(
                root, round_name='r1_diff', draft_model='openai:synthetic-draft', review_model='google:synthetic-check', skip_compile=True,
            )
            self.assertTrue(r_diff['passed'], r_diff)

    def test_figures_binding_and_deliverable_pack(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            db_p = _build_fixture_project(root)
            paper_gate.approve_proposal(db_p, root / 'paper' / 'APPROVED.json', main_claims=['A1', 'A2', 'A3'])
            paper_bind.freeze_release(root, db_p, 'R01')
            _write_clean_bib(root)

            fig_p = root / 'paper' / 'latex' / 'figures' / 'fig01_perf.pdf'
            fig_p.write_bytes(b'%PDF-1.4\n% vector figure\n')
            fplan_p = root / 'paper' / 'figure_plan.json'
            pc.write_json_atomic(fplan_p, {
                'items': [{
                    'fig_id': 'fig01',
                    'kind': 'figure',
                    'claim_ids': ['A1', 'A2'],
                    'data_source': {'type': 'release', 'release_keys': ['acc_main', 'lat_p99']},
                    'output_path': 'paper/latex/figures/fig01_perf.pdf',
                }],
            })
            sec = root / 'paper' / 'latex' / 'sections' / 'sec03_results.tex'
            sec.write_text(
                '\\section{Results}\n'
                'Proto-X achieves \\V{acc_main} \\cite{alpha2024}. % claim:A1\n'
                '\\includegraphics{figures/fig01_perf.pdf}\n',
                encoding='utf-8',
            )
            (root / 'paper' / 'latex' / 'main.tex').write_text(
                '\\documentclass{article}\n\\input{values}\n\\begin{document}\n\\input{sections/sec03_results}\n\\end{document}\n',
                encoding='utf-8',
            )
            pdf_draft = root / 'paper' / 'build' / 'draft_v1.pdf'
            pdf_draft.write_bytes(b'%PDF-1.4\n% draft\n')

            # 1) 未登记图被拦截
            (root / 'paper' / 'latex' / 'figures' / 'unregistered.pdf').write_bytes(b'%PDF-1.4\n')
            sec.write_text(sec.read_text(encoding='utf-8') + '\\includegraphics{figures/unregistered.pdf}\n', encoding='utf-8')
            fg_bad = paper_bind.check_figures(fplan_p, root / 'paper' / 'latex', project_root=root)
            self.assertFalse(fg_bad['passed'])

            # 恢复合法引用并跑层 A 全绿
            sec.write_text(
                '\\section{Results}\n'
                'Proto-X achieves \\V{acc_main} \\cite{alpha2024}. % claim:A1\n'
                '\\includegraphics{figures/fig01_perf.pdf}\n',
                encoding='utf-8',
            )
            aud = paper_audit.run_audit(root, round_name='r1', figure_plan_path=str(fplan_p), skip_compile=True)
            self.assertTrue(aud['passed'], aud)

            # 2) 未通过的体检报告禁止打包
            bad_aud = root / 'paper' / 'reviews' / 'bad_audit.json'
            pc.write_json_atomic(bad_aud, {'passed': False, 'failed_checks': ['claims_gate']})
            with self.assertRaisesRegex(ValueError, 'PACK_REFUSED'):
                review_bridge.pack_deliverable(root, 'v1.0', bad_aud, root / 'paper' / 'latex', root / 'paper' / 'deliverables' / 'bad')

            # 3) 层 A 全绿后成功打成稿交付包
            out_dir = root / 'paper' / 'deliverables' / 'v1.0'
            packed = review_bridge.pack_deliverable(
                root, 'v1.0', root / aud['out'], root / 'paper' / 'latex', out_dir,
                pdf_path=pdf_draft, db_path=db_p, bib_verified_path=root / 'paper' / 'bib_verified.csv',
                reviews_dir=root / 'paper' / 'reviews',
            )
            man = packed['manifest']
            self.assertTrue(man['audit_passed'])
            self.assertFalse(man['auto_submit'])
            self.assertFalse(man['auto_git_push'])
            self.assertTrue(man['owner_confirmation_required'])
            self.assertTrue((out_dir / 'manuscript.pdf').is_file())
            self.assertTrue((out_dir / 'latex_source.zip').is_file())
            self.assertTrue((out_dir / 'release_R01' / 'values.json').is_file())
            self.assertTrue((out_dir / '核对表_自动生成.md').is_file())
            self.assertIn('acc_main', (out_dir / '核对表_自动生成.md').read_text(encoding='utf-8'))
            with zipfile.ZipFile(out_dir / 'latex_source.zip') as zf:
                names = set(zf.namelist())
                self.assertIn('main.tex', names)
                self.assertIn('values.tex', names)
                self.assertIn('figures/fig01_perf.pdf', names)

    def test_no_network_imports_and_compliance_scan(self):
        # 1) AST 静态扫描：ops/paper/*.py 严禁导入任何联网模块
        net_mods = {'urllib', 'http', 'socket', 'requests', 'httpx', 'aiohttp', 'ftplib', 'smtplib', 'ssl'}
        for pyf in sorted(PAPER_OPS.glob('*.py')):
            tree = ast.parse(pyf.read_text(encoding='utf-8'), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split('.')[0]
                        self.assertNotIn(top, net_mods, f'{pyf.name} 不得导入联网模块 {top}')
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split('.')[0]
                    self.assertNotIn(top, net_mods, f'{pyf.name} 不得导入联网模块 {top}')

        # 2) 两套 skill frontmatter 校验
        skills_dir = HERE / 'root' / '.synapse' / 'skills'
        for name in ('paper-writing-pipeline', 'academic-paper-draft'):
            sk = skills_dir / name / 'SKILL.md'
            self.assertTrue(sk.is_file(), f'缺少 skill: {name}')
            txt = sk.read_text(encoding='utf-8')
            m = re.match(r'^---\n(.*?)\n---\n', txt, re.S)
            self.assertIsNotNone(m, f'{name} 缺少 YAML frontmatter')
            self.assertIn(f'name: {name}', m.group(1))

        # 3) 模板通用性扫描（与 tools/smoke.py FORBIDDEN_WORDS 对齐，不含具体项目/课程/平台旧规则名词）
        forbidden = [
            'Overleaf', '课程', '小组', '组员', '老师',
            'Teams', 'OneDrive', 'SharePoint', '如实标注', '已复核（', 'AI 使用', '共享区只写正式表述',
        ]
        targets = [p for p in HERE.rglob('*') if p.is_file() and p.name != 'test_paper.py']
        targets.append(TEMPLATE_BASE / 'modules' / '_groups' / 'research.json')
        hits = []
        for f in targets:
            txt = f.read_text(encoding='utf-8', errors='replace')
            for w in forbidden:
                if w in txt:
                    hits.append(f'{f.name}: {w}')
        self.assertEqual(hits, [], f'发现违规词：{hits}')

    def test_module_install_and_research_group_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'proj'
            shutil.copytree(
                TEMPLATE_BASE / 'template', root,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'test_*.py'),
            )
            pj_text = (root / 'project.json').read_text(encoding='utf-8')
            for k, v in {
                'PROJECT_NAME': '科研闭环测试项目',
                'PROJECT_SLUG': 'research-demo',
                'PROJECT_ROOT': json.dumps(str(root))[1:-1],
                'PYTHON': json.dumps(sys.executable)[1:-1],
                'PROJECT_ROOT_FWD': root.as_posix(),
                'PYTHON_FWD': Path(sys.executable).as_posix(),
                'TEMPLATE_ROOT': TEMPLATE_BASE.as_posix(),
            }.items():
                pj_text = pj_text.replace('{{' + k + '}}', v)
            (root / 'project.json').write_text(pj_text, encoding='utf-8')

            env = dict(os.environ, MODULES_LIBRARY=str(TEMPLATE_BASE / 'modules'), PYTHONDONTWRITEBYTECODE='1')
            p = subprocess.run(
                [sys.executable, '-I', str(root / 'ops' / 'module.py'), 'install-group', 'research'],
                cwd=str(root), env=env, capture_output=True, text=True, encoding='utf-8', timeout=120,
            )
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

            conf = json.loads((root / 'project.json').read_text(encoding='utf-8'))
            for m in ('kb', 'inbox', 'tasks', 'autocommit', 'dispatch', 'count', 'autoloop', 'release', 'overleaf', 'paper'):
                self.assertIn(m, conf.get('modules') or {}, f'research 组缺少模块 {m}')

            self.assertTrue((root / 'modules' / 'paper' / 'RULES.md').is_file())
            self.assertTrue((root / 'ops' / 'paper' / 'paper_gate.py').is_file())
            self.assertTrue((root / '.synapse' / 'skills' / 'paper-writing-pipeline' / 'SKILL.md').is_file())
            self.assertTrue((root / '.synapse' / 'skills' / 'academic-paper-draft' / 'SKILL.md').is_file())
            self.assertTrue((root / 'knowledge' / 'handover' / '_templates' / 'TASK_paper-draft.md').is_file())

            # 检查所有装入的 paper 文档占位均已替换
            for rel in (
                'modules/paper/RULES.md',
                '.synapse/skills/paper-writing-pipeline/SKILL.md',
                '.synapse/skills/academic-paper-draft/SKILL.md',
                'knowledge/handover/_templates/TASK_paper-propose.md',
                'knowledge/handover/_templates/TASK_paper-draft.md',
                'knowledge/handover/_templates/TASK_paper-bib-verify.md',
                'knowledge/handover/_templates/TASK_paper-self-review.md',
                'knowledge/handover/_templates/TASK_paper-revise.md',
            ):
                txt = (root / rel).read_text(encoding='utf-8')
                self.assertNotIn('{{', txt, f'{rel} 存在未替换占位')

            agents_txt = (root / 'AGENTS.md').read_text(encoding='utf-8')
            self.assertIn('modules/paper/RULES.md', agents_txt)
            self.assertIn('paper_gate.py', agents_txt)

            # 卸载 paper
            p_un = subprocess.run(
                [sys.executable, '-I', str(root / 'ops' / 'module.py'), 'uninstall', 'paper'],
                cwd=str(root), env=env, capture_output=True, text=True, encoding='utf-8', timeout=120,
            )
            self.assertEqual(p_un.returncode, 0, p_un.stdout + p_un.stderr)
            conf2 = json.loads((root / 'project.json').read_text(encoding='utf-8'))
            self.assertNotIn('paper', conf2.get('modules') or {})
            self.assertFalse((root / 'ops' / 'paper' / 'paper_gate.py').exists())


if __name__ == '__main__':
    unittest.main()
