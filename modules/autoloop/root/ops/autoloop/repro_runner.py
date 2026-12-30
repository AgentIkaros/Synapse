"""autoloop v2 独立复现关卡（纯 Python 标准库）。

铁律：结论从 preliminary 升格为 confirmed 之前，必须由另一分支或另一种子在干净隔离目录中独立复现：
1. 读取 source_iter/iter_metrics.json 中的 repro_spec（或显式传入 spec JSON）；
2. 核验独立性：复现分支 != 原分支 或 复现种子 != 原种子（两者皆相同则拒绝）；
3. 在 <artifacts>/_repro/<claim_id>_<ts>/ 隔离目录（可选 detached git worktree）干净子进程重跑，绝不改原 iter 目录；
4. 逐项比对实测指标是否在预期容差内；通过则写入 results.sqlite 并盖戳 repro_verified=1，失败则拒绝升格并自动向假设池追加调查任务。
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import hyp_pool  # noqa: E402
import results_db  # noqa: E402


def utc_stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')


def _dir_fingerprint(directory):
    d = Path(directory)
    if not d.is_dir():
        return {}
    fp = {}
    for p in sorted(d.rglob('*')):
        if p.is_file():
            h = hashlib.sha256()
            h.update(p.read_bytes())
            fp[p.relative_to(d).as_posix()] = h.hexdigest()
    return fp


def _write_json_atomic(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def _clean_env(out_dir, seed, branch):
    keep = ('PATH', 'SYSTEMROOT', 'COMSPEC', 'TEMP', 'TMP', 'PATHEXT', 'WINDIR')
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['AUTOLOOP_REPRO'] = '1'
    env['AUTOLOOP_REPRO_OUT'] = Path(out_dir).resolve().as_posix()
    env['AUTOLOOP_REPRO_SEED'] = str(seed)
    env['AUTOLOOP_REPRO_BRANCH'] = str(branch)
    return env


TOL_MODES = ('fixed', 'z_sigma', 'interval_tol', 'direction_preserving')


def _tol_check(spec, exp_val, act_val):
    """v3 容差协议。返回 (ok, tol, extra)。
    fixed：|Δ| <= max(abs_tol, |exp|·rel_tol)（v2 缺省）；
    z_sigma：|Δ| <= k·prior_std（prior_std 来自探针多种子方差，k 缺省 3）；
    interval_tol：复现区间 [actual_lo, actual_hi]（由 actual_lo_key/actual_hi_key 给出）与登记区间 [lo, hi] 重合率 >= theta（缺省 0.5），
                  无区间时退化为 |Δ| <= half_width；
    direction_preserving：用于证伪/方向性结论，actual 与 exp 同号且 |actual - support_line| >= margin（缺省 0）。"""
    mode = str(spec.get('tol_mode') or 'fixed')
    if mode not in TOL_MODES:
        raise ValueError(f'未知 tol_mode {mode!r}')
    diff = abs(act_val - exp_val)
    if mode == 'z_sigma':
        tol = float(spec.get('k', 3.0)) * float(spec['prior_std'])
        return diff <= tol, tol, {'tol_mode': mode, 'prior_std': float(spec['prior_std'])}
    if mode == 'direction_preserving':
        line = float(spec.get('support_line', 0.0))
        margin = float(spec.get('margin', 0.0))
        same = (act_val - line) * (exp_val - line) > 0
        return same and abs(act_val - line) >= margin, margin, {'tol_mode': mode, 'support_line': line}
    if mode == 'interval_tol':
        hw = float(spec.get('half_width', 0.0))
        return diff <= hw, hw, {'tol_mode': mode}
    abs_tol = float(spec.get('abs_tol', 1e-3))
    rel_tol = float(spec.get('rel_tol', 1e-2))
    tol = max(abs_tol, abs(exp_val) * rel_tol)
    return diff <= tol, tol, {}


def _interval_overlap(a_lo, a_hi, b_lo, b_hi):
    inter = max(0.0, min(a_hi, b_hi) - max(a_lo, b_lo))
    span = max(a_hi - a_lo, b_hi - b_lo, 1e-12)
    return inter / span


def _compare_metrics(expected_metrics, actual_data):
    metrics_list = actual_data.get('metrics') or []
    by_key = {}
    for m in metrics_list:
        val = float(m['value'])
        if m.get('release_key'):
            by_key[str(m['release_key'])] = val
        by_key.setdefault(str(m.get('metric_name')), val)

    comparisons = []
    all_ok = True
    for k, spec in (expected_metrics or {}).items():
        if isinstance(spec, dict):
            exp_val = float(spec['value'])
            abs_tol = float(spec.get('abs_tol', 1e-3))
            rel_tol = float(spec.get('rel_tol', 1e-2))
        else:
            exp_val = float(spec)
            abs_tol, rel_tol = 1e-3, 1e-2
        if k not in by_key:
            all_ok = False
            comparisons.append({'metric': k, 'expected': exp_val, 'actual': None, 'passed': False, 'reason': '复现输出缺失该指标'})
            continue
        act_val = by_key[k]
        sp = spec if isinstance(spec, dict) else {'value': exp_val}
        if sp.get('tol_mode') == 'interval_tol' and sp.get('lo') is not None and sp.get('actual_lo_key') in by_key:
            ov = _interval_overlap(float(sp['lo']), float(sp['hi']), by_key[sp['actual_lo_key']], by_key[sp['actual_hi_key']])
            ok, tol, extra = ov >= float(sp.get('theta', 0.5)), float(sp.get('theta', 0.5)), {'tol_mode': 'interval_tol', 'overlap': round(ov, 6)}
        else:
            ok, tol, extra = _tol_check(sp, exp_val, act_val)
        diff = abs(act_val - exp_val)
        if not ok:
            all_ok = False
        comparisons.append({
            'metric': k,
            'expected': exp_val,
            'actual': act_val,
            'diff': round(diff, 8),
            'tol': round(tol, 8),
            'passed': ok,
            **extra,
        })
    return all_ok, comparisons


def _record_failure_followup(pool_path, claim_id, reason):
    if not pool_path:
        return None
    return hyp_pool.add_hypothesis(
        pool_path,
        {
            'origin': 'negative_followup',
            'title': f'排查结论 {claim_id} 独立复现失败根因',
            'falsifiable_claim': f'定位 {claim_id} 在独立复现中偏差的原因（{reason[:120]}），确认是否属随机波动、泄漏或实现缺陷',
            'priority': {'info_gain': 5, 'feasibility': 4, 'unblocks_downstream': 5, 'cost_penalty': 1},
            'status': 'queued',
            'write_scope': [],
            'search_refs': [],
            'lesson_refs': [],
            'resource_hint': {'cpu_procs': 1, 'gpu_vram_gb': 0, 'gpu_est_min': 0},
            # v3：复现失败属 T2 反常，提示监督考虑开检索工单（search_broker request --trigger T2_anomaly）
            'blocked_reason': 'trigger_search:T2_anomaly',
        },
    )


def run_repro(*, project_root, claim_id, artifacts_dir, source_iter=None, repro_spec=None,
              db_path=None, pool_path=None, repro_branch=None, repro_seed=None,
              python_exe=sys.executable, use_worktree=False, promote=False):
    """在隔离目录执行独立复现，校验另一分支或另一种子约束与预期容差，落盘 repro_report.json。"""
    project_root = Path(project_root).resolve()
    artifacts_dir = Path(artifacts_dir).resolve()
    orig_data = {}
    if source_iter:
        mf = Path(source_iter) / 'iter_metrics.json'
        if not mf.is_file():
            raise ValueError(f'源目录缺少 iter_metrics.json：{mf.as_posix()}')
        orig_data = json.loads(mf.read_text(encoding='utf-8-sig'))

    spec = dict(repro_spec or orig_data.get('repro_spec') or {})
    cmd_tpl = spec.get('cmd')
    if not cmd_tpl or not isinstance(cmd_tpl, list):
        raise ValueError('repro_spec 必须提供列表形式的 cmd（禁用 shell 拼接）')

    orig_branch = str(spec.get('orig_branch') or orig_data.get('branch') or 'main').strip()
    orig_seeds = {str(m.get('seed')) for m in (orig_data.get('metrics') or []) if m.get('seed') is not None}
    if spec.get('orig_seed') is not None:
        orig_seeds.add(str(spec['orig_seed']))

    chosen_branch = str(repro_branch or spec.get('repro_branch') or f'repro-{claim_id}').strip()
    chosen_seed = str(
        repro_seed if repro_seed is not None else (spec.get('repro_seed') if spec.get('repro_seed') is not None else spec.get('seed', ''))
    ).strip()

    # 独立性硬检查：必须来自另一分支或另一种子
    diff_branch = chosen_branch != orig_branch
    diff_seed = bool(chosen_seed) and (chosen_seed not in orig_seeds)
    repro_dir = artifacts_dir / '_repro' / f'{claim_id}_{utc_stamp()}'
    repro_dir.mkdir(parents=True, exist_ok=True)
    report_path = repro_dir / 'repro_report.json'

    if not (diff_branch or diff_seed):
        reason = f'独立复现要求另一分支或另一种子（当前分支 {chosen_branch} 与原分支相同，种子 {chosen_seed!r} 未区别于原种子 {sorted(orig_seeds)}）'
        report = {
            'passed': False,
            'claim_id': claim_id,
            'reason': reason,
            'orig_branch': orig_branch,
            'orig_seeds': sorted(orig_seeds),
            'repro_branch': chosen_branch,
            'repro_seed': chosen_seed,
            'report_path': report_path.as_posix(),
        }
        _write_json_atomic(report_path, report)
        return report

    src_before = _dir_fingerprint(source_iter) if source_iter else None
    wt_dir = None
    run_cwd = project_root
    try:
        if use_worktree and (project_root / '.git').exists():
            wt_dir = repro_dir / 'wt'
            p_wt = subprocess.run(
                ['git', '-C', str(project_root), 'worktree', 'add', '--detach', str(wt_dir), 'HEAD'],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=60,
            )
            if p_wt.returncode == 0:
                run_cwd = wt_dir

        py_str = str(spec.get('env_python') or python_exe)
        subs = {
            '{out_dir}': repro_dir.as_posix(),
            '{python}': py_str,
            '{seed}': chosen_seed or '999',
            '{branch}': chosen_branch,
            '{project_root}': run_cwd.as_posix(),
        }
        cmd = []
        for tok in cmd_tpl:
            s = str(tok)
            for k, v in subs.items():
                s = s.replace(k, v)
            cmd.append(s)
        if spec.get('fast_subset_flag'):
            cmd.append(str(spec['fast_subset_flag']))

        timeout_s = max(10, int(float(spec.get('timeout_min', 15)) * 60))
        t0 = time.time()
        try:
            cflags = 0x00004000 if os.name == 'nt' else 0  # v3：BELOW_NORMAL_PRIORITY_CLASS
            renv = _clean_env(repro_dir, chosen_seed or '999', chosen_branch)
            for tk in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS'):
                renv[tk] = '1'
            proc = subprocess.run(
                cmd,
                cwd=str(run_cwd),
                env=renv,
                creationflags=cflags,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout_s,
            )
            rc = proc.returncode
            out_txt, err_txt = proc.stdout or '', proc.stderr or ''
        except subprocess.TimeoutExpired as exc:
            rc = 124
            out_txt = (exc.stdout or '') if isinstance(exc.stdout, str) else ''
            err_txt = f'复现超时（>{timeout_s}s）'
        wall_secs = round(time.time() - t0, 3)

        (repro_dir / 'stdout.txt').write_text(out_txt, encoding='utf-8')
        (repro_dir / 'stderr.txt').write_text(err_txt, encoding='utf-8')

        # 确认原始 iter 目录未被污染
        if src_before is not None and _dir_fingerprint(source_iter) != src_before:
            reason = '复现过程修改了原始 iter 目录，违反只读隔离原则'
            report = {
                'passed': False,
                'claim_id': claim_id,
                'reason': reason,
                'exit_code': rc,
                'wall_secs': wall_secs,
                'repro_branch': chosen_branch,
                'repro_seed': chosen_seed,
                'report_path': report_path.as_posix(),
            }
            _write_json_atomic(report_path, report)
            _record_failure_followup(pool_path, claim_id, reason)
            return report

        metrics_file = repro_dir / str(spec.get('metrics_file') or 'iter_metrics.json')
        if rc != 0 or not metrics_file.is_file():
            reason = f'复现命令失败（exit={rc}）或未产出 {metrics_file.name}'
            report = {
                'passed': False,
                'claim_id': claim_id,
                'reason': reason,
                'exit_code': rc,
                'wall_secs': wall_secs,
                'repro_branch': chosen_branch,
                'repro_seed': chosen_seed,
                'stderr_tail': err_txt[-400:],
                'report_path': report_path.as_posix(),
            }
            _write_json_atomic(report_path, report)
            _record_failure_followup(pool_path, claim_id, reason)
            return report

        actual_data = json.loads(metrics_file.read_text(encoding='utf-8-sig'))
        expected = spec.get('expected_metrics') or {}
        if not expected:
            # 未显式给 expected_metrics 时，用源 iter_metrics 的所有非探索性指标默认 1% 容差比对
            for m in orig_data.get('metrics') or []:
                if not m.get('is_exploratory'):
                    key = str(m.get('release_key') or m['metric_name'])
                    expected[key] = {'value': float(m['value']), 'abs_tol': 1e-3, 'rel_tol': 0.02}

        ok_cmp, comparisons = _compare_metrics(expected, actual_data)
        repro_run_id = str(actual_data.get('run_id') or f'repro-{claim_id}-{utc_stamp()}')
        actual_data['run_id'] = repro_run_id
        actual_data['role'] = 'repro'
        actual_data['branch'] = chosen_branch
        actual_data['wall_secs'] = wall_secs
        actual_data['gate_passed'] = bool(ok_cmp)
        if chosen_seed:
            for m in actual_data.get('metrics') or []:
                m.setdefault('seed', chosen_seed)
        _write_json_atomic(metrics_file, actual_data)

        report = {
            'passed': ok_cmp,
            'claim_id': claim_id,
            'repro_run_id': repro_run_id,
            'repro_branch': chosen_branch,
            'repro_seed': chosen_seed,
            'orig_branch': orig_branch,
            'orig_seeds': sorted(orig_seeds),
            'independence': {'diff_branch': diff_branch, 'diff_seed': diff_seed},
            'exit_code': rc,
            'wall_secs': wall_secs,
            'comparisons': comparisons,
            'repro_dir': repro_dir.as_posix(),
            'report_path': report_path.as_posix(),
        }
        if not ok_cmp:
            report['reason'] = '复现指标超出容差范围'
            _record_failure_followup(pool_path, claim_id, report['reason'])
        _write_json_atomic(report_path, report)

        if db_path:
            results_db.ingest_iter(db_path, repro_dir, metrics_file, gate_passed=ok_cmp, project_root=project_root)
            if ok_cmp:
                results_db.record_repro_pass(
                    db_path,
                    claim_id,
                    repro_run_id,
                    repro_branch=chosen_branch,
                    repro_seed=chosen_seed,
                    promote=promote,
                )
        return report
    finally:
        if wt_dir and wt_dir.exists():
            subprocess.run(
                ['git', '-C', str(project_root), 'worktree', 'remove', '--force', str(wt_dir)],
                capture_output=True,
                timeout=60,
            )


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v2 独立复现关卡')
    ap.add_argument('--project-root', required=True)
    ap.add_argument('--claim-id', required=True)
    ap.add_argument('--artifacts', default='auto')
    ap.add_argument('--source-iter', help='原实验目录（读取 iter_metrics.json）')
    ap.add_argument('--repro-spec', help='外部 repro_spec JSON 文件')
    ap.add_argument('--db', help='results.sqlite 路径')
    ap.add_argument('--pool', help='hypotheses.jsonl 路径（失败时自动追加调查任务）')
    ap.add_argument('--repro-branch', help='复现分支名（缺省 repro-<claim_id>）')
    ap.add_argument('--repro-seed', help='复现种子')
    ap.add_argument('--use-worktree', action='store_true', help='在独立 detached git worktree 中执行')
    ap.add_argument('--promote', action='store_true', help='复现通过后顺带将结论升格为 confirmed')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    try:
        spec = json.loads(Path(args.repro_spec).read_text(encoding='utf-8-sig')) if args.repro_spec else None
        art = Path(args.artifacts)
        art_dir = art if art.is_absolute() else Path(args.project_root).resolve() / art
        rep = run_repro(
            project_root=args.project_root,
            claim_id=args.claim_id,
            artifacts_dir=art_dir,
            source_iter=args.source_iter,
            repro_spec=spec,
            db_path=args.db,
            pool_path=args.pool,
            repro_branch=args.repro_branch,
            repro_seed=args.repro_seed,
            use_worktree=args.use_worktree,
            promote=args.promote,
        )
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep['passed'] else 1
    except (ValueError, OSError) as exc:
        print(f'REPRO_ERROR: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
