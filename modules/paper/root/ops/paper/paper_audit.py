"""层 A 内置本地机械体检与跨模型自审门禁。体检脚本使用 Python 标准库，编译等外部步骤取决于项目配置。

串行检查项：
  1. approval_gate          校验 paper/APPROVED.json（存在时必为已批准状态）
  2. claims_gate            校验主声明仅引用已复现 confirmed 结论，且全部 \\V{}/\\Vn{} 宏已定义
  3. values_tex_gate        校验 paper/latex/values.tex 与现行 release 发布包逐键数值一致（防手改）
  4. release_scan_gate      调用 modules/release/tools/release.py scan --strict 拦截旧数与数值不符
  5. bib_gate               调用 bib_check.py scan 确认 0 UNVERIFIED 与核实台账完整
  6. figures_gate           校验 figure_plan.json 绑定与图表产物齐全（存在计划时必查）
  7. cross_family_model_gate 校验起草模型与层 A 对抗自审模型属于不同家族（D4）
  8. compile_gate           调用 modules/overleaf/tools/shared_doc.py build（未配编译命令或 --skip-compile 时如实标 SKIP）
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bib_check  # noqa: E402
import paper_bind  # noqa: E402
import paper_common as pc  # noqa: E402


def _fmt_release_value(entry):
    v, f = entry.get('value'), entry.get('fmt')
    if f and isinstance(v, (int, float)):
        try:
            return format(v, f)
        except ValueError:
            pass
    return str(v)


def _tex_escape_unit(u):
    return str(u).replace('%', '\\%')


def check_values_tex_consistency(project_root, values_tex_path, *, release_id=None, release_dir=None):
    """核对 values.tex 中的 \\ReleaseId 与每个宏定义是否与现行 release 发布包逐键一致。"""
    rid, rel_vals = paper_bind.load_release_values(project_root, release_id=release_id, release_dir=release_dir)
    vtex = paper_bind.parse_values_tex(values_tex_path)
    errors = []
    if not rid:
        return {'status': 'FAIL', 'errors': ['尚未建立任何 release 发布包（请先运行 paper_bind.py freeze）'], 'release_id': None}
    if not vtex['exists']:
        return {'status': 'FAIL', 'errors': [f'缺少单一数源宏文件：{Path(values_tex_path).as_posix()}'], 'release_id': rid}
    if vtex['release_id'] != rid:
        errors.append(f'values.tex 的 ReleaseId={vtex["release_id"]} 与现行发布包 {rid} 不一致（请重新 export）')
    for k, entry in sorted(rel_vals.items()):
        want_num = _fmt_release_value(entry)
        unit = entry.get('unit')
        want_both = want_num + ('\\,' + _tex_escape_unit(unit) if unit else '')
        got_num = vtex['relvn'].get(k)
        got_both = vtex['relv'].get(k)
        if got_num != want_num:
            errors.append(f'values.tex 中 \\Vn{{{k}}}={got_num!r} 与发布包 {rid} 现行值 {want_num!r} 不一致')
        if got_both != want_both:
            errors.append(f'values.tex 中 \\V{{{k}}}={got_both!r} 与发布包 {rid} 现行值 {want_both!r} 不一致')
    return {'status': 'PASS' if not errors else 'FAIL', 'release_id': rid, 'checked_keys': len(rel_vals), 'errors': errors}


def run_release_scan(project_root, tex_dir, *, release_id=None, strict=True, fail_on_nosource=False,
                     release_script=None, python_exe=None):
    """调用 release.py scan 拦截正文中的旧数、标签值不符及（可选）无源数。"""
    project_root = Path(project_root).resolve()
    rel_tool = Path(release_script).resolve() if release_script else (project_root / 'modules' / 'release' / 'tools' / 'release.py')
    if not rel_tool.is_file():
        return {'status': 'FAIL', 'errors': [f'缺少 release.py：{rel_tool.as_posix()}'], 'warnings': [], 'rows': []}

    tex_files = [str(p.resolve()) for p in sorted(Path(tex_dir).rglob('*.tex')) if p.name != 'values.tex']
    if not tex_files:
        return {'status': 'PASS', 'errors': [], 'warnings': ['未扫描到正文 .tex 文件'], 'rows': []}

    py = str(python_exe or pc.project_python(project_root))
    cmd = [py, '-I', str(rel_tool), 'scan', *tex_files, '--json']
    if release_id:
        cmd += ['--id', str(release_id)]
    if strict:
        cmd.append('--strict')

    p = subprocess.run(cmd, cwd=str(project_root), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    if p.returncode == 2:
        return {'status': 'FAIL', 'errors': [f'release.py scan 执行失败：{p.stderr.strip() or p.stdout.strip()}'], 'warnings': [], 'rows': []}

    try:
        rows = json.loads(p.stdout or '[]')
    except ValueError:
        return {'status': 'FAIL', 'errors': [f'release.py scan 输出非 JSON：{(p.stdout or p.stderr)[-200:]}'], 'warnings': [], 'rows': []}

    errors, warnings = [], []
    for r in rows:
        if r.get('known'):
            continue
        kind = r.get('kind')
        msg = f'{r.get("file")}:{r.get("line")} [{kind}] {r.get("text")}' + (f'（现行 {r.get("now")}）' if r.get('now') else '')
        if kind in ('old', 'mismatch'):
            errors.append(msg)
        elif kind == 'nosource':
            if fail_on_nosource:
                errors.append(msg)
            else:
                warnings.append(msg)

    return {
        'status': 'PASS' if not errors else 'FAIL',
        'scanned_files': len(tex_files),
        'old_count': sum(1 for r in rows if r.get('kind') == 'old' and not r.get('known')),
        'mismatch_count': sum(1 for r in rows if r.get('kind') == 'mismatch' and not r.get('known')),
        'nosource_count': sum(1 for r in rows if r.get('kind') == 'nosource' and not r.get('known')),
        'errors': errors,
        'warnings': warnings,
        'rows': rows,
    }


def run_compile_check(project_root, latex_dir, *, overleaf_script=None, python_exe=None, skip_compile=False):
    """调用 overleaf 模块 shared_doc.py build；未配置编译命令时如实标 SKIP（未实测）。"""
    if skip_compile:
        return {'status': 'SKIP', 'errors': [], 'warnings': ['已按 --skip-compile 跳过本地编译（未实测）']}
    pj = pc.load_project_config(project_root)
    ov_cfg = ((pj.get('modules') or {}).get('overleaf') or {}).get('config') or {}
    if not str(ov_cfg.get('compile_cmd') or '').strip():
        return {'status': 'SKIP', 'errors': [], 'warnings': ['overleaf.compile_cmd 未配置，本地编译检查未实测']}

    tool = Path(overleaf_script).resolve() if overleaf_script else (Path(project_root).resolve() / 'modules' / 'overleaf' / 'tools' / 'shared_doc.py')
    if not tool.is_file():
        return {'status': 'FAIL', 'errors': [f'找不到 overleaf 编译工具：{tool.as_posix()}'], 'warnings': []}

    py = str(python_exe or pc.project_python(project_root))
    p = subprocess.run([py, '-I', str(tool), 'build', '--dir', str(Path(latex_dir).resolve()), '--json'],
                       cwd=str(project_root), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    try:
        rep = json.loads(p.stdout or '{}')
    except ValueError:
        return {'status': 'FAIL', 'errors': [f'shared_doc.py build 输出异常：{(p.stderr or p.stdout)[-200:]}'], 'warnings': []}

    if rep.get('ok'):
        warns = [f'Overfull hbox {rep.get("overfull_hbox")} 处'] if rep.get('overfull_hbox') else []
        return {'status': 'PASS', 'errors': [], 'warnings': warns, 'build': rep}
    return {'status': 'FAIL', 'errors': list(rep.get('problems') or ['本地编译检查未通过']), 'warnings': [], 'build': rep}


def run_audit(project_root, *, round_name='r1', tex_dir=None, db_path=None, approved_path=None,
              figure_plan_path=None, bib_path=None, ledger_path=None, todo_path=None,
              release_id=None, release_dir=None, draft_model=None, review_model=None,
              strict_nosource=False, skip_compile=False, release_script=None, overleaf_script=None,
              out_path=None, python_exe=None):
    """运行全部层 A 机械体检并输出汇总报告 JSON。"""
    project_root = Path(project_root).resolve()
    cfg = pc.load_paper_config(project_root)

    tex_p = pc.resolve_path(project_root, tex_dir or cfg['latex_dir'])
    db_p = pc.resolve_path(project_root, db_path or cfg['results_db'])
    app_p = pc.resolve_path(project_root, approved_path or f'{cfg["paper_dir"]}/APPROVED.json')
    fig_p = pc.resolve_path(project_root, figure_plan_path) if figure_plan_path else pc.resolve_path(project_root, f'{cfg["paper_dir"]}/figure_plan.json')
    bib_p = pc.resolve_path(project_root, bib_path or f'{cfg["latex_dir"]}/references.bib')
    led_p = pc.resolve_path(project_root, ledger_path or f'{cfg["paper_dir"]}/bib_verified.csv')
    todo_p = pc.resolve_path(project_root, todo_path or f'{cfg["paper_dir"]}/bib_todo.jsonl')
    vtex_p = tex_p / 'values.tex'

    checks = {}

    # 1) approval_gate
    if app_p.is_file():
        try:
            app_obj = json.loads(app_p.read_text(encoding='utf-8-sig'))
            ok_app = bool(app_obj.get('approved')) and bool(app_obj.get('approved_main_claims'))
            checks['approval_gate'] = {
                'status': 'PASS' if ok_app else 'FAIL',
                'errors': [] if ok_app else ['APPROVED.json 缺少有效的 approved=true 或 approved_main_claims'],
            }
        except ValueError as exc:
            checks['approval_gate'] = {'status': 'FAIL', 'errors': [f'APPROVED.json 解析失败：{exc}']}
    else:
        checks['approval_gate'] = {'status': 'FAIL', 'errors': [f'缺少用户立项批准凭证：{pc.rel_posix(project_root, app_p)}']}

    # 2) claims_gate
    cl_res = paper_bind.check_claims(
        tex_p, db_p,
        approved_path=app_p if app_p.is_file() else None,
        values_tex_path=vtex_p,
        only_confirmed_in_main=bool(cfg.get('only_confirmed_in_main', True)),
        allow_preliminary_in_main=bool(cfg.get('allow_preliminary_in_main', False)),
        require_repro=bool(cfg.get('require_repro_verified', True)),
    )
    checks['claims_gate'] = {
        'status': 'PASS' if cl_res['passed'] else 'FAIL',
        'anchors_count': cl_res['anchors_count'],
        'macros_count': cl_res['macros_count'],
        'errors': cl_res['errors'],
        'warnings': cl_res['warnings'],
    }

    # 3) values_tex_gate
    checks['values_tex_gate'] = check_values_tex_consistency(project_root, vtex_p, release_id=release_id, release_dir=release_dir)

    # 4) release_scan_gate
    checks['release_scan_gate'] = run_release_scan(
        project_root, tex_p,
        release_id=release_id, strict=True, fail_on_nosource=strict_nosource,
        release_script=release_script, python_exe=python_exe,
    )

    # 5) bib_gate
    b_res = bib_check.scan_bib(tex_p, bib_p, led_p, todo_path=todo_p if todo_p.is_file() else None)
    checks['bib_gate'] = {
        'status': 'PASS' if b_res['passed'] else 'FAIL',
        'unverified_count': len(b_res['unverified_in_tex']),
        'missing_in_bib': b_res['missing_in_bib'],
        'unverified_in_ledger': b_res['unverified_in_ledger'],
        'errors': b_res['errors'],
    }

    # 6) figures_gate
    if fig_p.is_file():
        fg_res = paper_bind.check_figures(fig_p, tex_p, project_root=project_root, release_dir=release_dir)
        checks['figures_gate'] = {
            'status': 'PASS' if fg_res['passed'] else 'FAIL',
            'checked_items': fg_res['checked_items'],
            'errors': fg_res['errors'],
            'warnings': fg_res['warnings'],
        }
    else:
        checks['figures_gate'] = {'status': 'SKIP', 'errors': [], 'warnings': ['未找到 figure_plan.json，跳过图表绑定核查']}

    # 7) cross_family_model_gate (D4)
    mcfg = cfg.get('models') or {}
    d_mod = str(draft_model or mcfg.get('draft_en') or '')
    r_mod = str(review_model or mcfg.get('self_review') or '')
    req_xf = bool(mcfg.get('require_cross_family_review', True))
    ok_xf, fa, fb = pc.is_cross_family(d_mod, r_mod)
    if req_xf and not ok_xf:
        checks['cross_family_model_gate'] = {
            'status': 'FAIL',
            'draft_model': d_mod,
            'review_model': r_mod,
            'families': [fa, fb],
            'errors': [f'起草模型（{d_mod}，家族={fa}）与层 A 自审模型（{r_mod}，家族={fb}）同家族，违反 D4 跨模型家族隔离'],
        }
    else:
        checks['cross_family_model_gate'] = {
            'status': 'PASS',
            'draft_model': d_mod,
            'review_model': r_mod,
            'families': [fa, fb],
            'errors': [],
        }

    # 8) compile_gate
    checks['compile_gate'] = run_compile_check(
        project_root, tex_p, overleaf_script=overleaf_script, python_exe=python_exe, skip_compile=skip_compile,
    )

    failed_checks = [name for name, c in checks.items() if c.get('status') == 'FAIL']
    passed = not failed_checks
    report = {
        'layer': 'A',
        'round': str(round_name),
        'audited_at': pc.utc_now(),
        'passed': passed,
        'failed_checks': failed_checks,
        'checks': checks,
        'next_step': (
            '层 A 机械体检全绿：可派异家族模型执行层 A 对抗自审；仅当用户明确说“审稿”且项目启用外部钩子时才可触发外部审稿'
            if passed else f'层 A 机械体检未通过（失败项：{"、".join(failed_checks)}），请先修复后复跑'
        ),
    }
    target_out = pc.resolve_path(project_root, out_path or f'{cfg["reviews_dir"]}/self_{round_name}/audit_report.json')
    pc.write_json_atomic(target_out, report)
    report['out'] = pc.rel_posix(project_root, target_out)
    return report


def main(argv=None):
    pc.configure_stdio()
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else pc.find_project_root()
    cfg = pc.load_paper_config(project_root)

    ap = argparse.ArgumentParser(description='paper 模块：层 A 内置本地机械体检')
    ap.add_argument('--project-root', help='指定项目根目录')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_run = sub.add_parser('run', help='执行全部层 A 机械体检')
    p_run.add_argument('--round', dest='round_name', default='r1')
    p_run.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_run.add_argument('--db', default=cfg['results_db'])
    p_run.add_argument('--approved')
    p_run.add_argument('--figure-plan')
    p_run.add_argument('--bib')
    p_run.add_argument('--ledger')
    p_run.add_argument('--todo')
    p_run.add_argument('--release-id')
    p_run.add_argument('--release-dir')
    p_run.add_argument('--draft-model')
    p_run.add_argument('--review-model')
    p_run.add_argument('--strict-nosource', action='store_true')
    p_run.add_argument('--skip-compile', action='store_true')
    p_run.add_argument('--release-script')
    p_run.add_argument('--overleaf-script')
    p_run.add_argument('--out')

    a = ap.parse_args(argv)
    try:
        if a.cmd == 'run':
            rep = run_audit(
                project_root,
                round_name=a.round_name,
                tex_dir=a.tex_dir,
                db_path=a.db,
                approved_path=a.approved,
                figure_plan_path=a.figure_plan,
                bib_path=a.bib,
                ledger_path=a.ledger,
                todo_path=a.todo,
                release_id=a.release_id,
                release_dir=a.release_dir,
                draft_model=a.draft_model,
                review_model=a.review_model,
                strict_nosource=a.strict_nosource,
                skip_compile=a.skip_compile,
                release_script=a.release_script,
                overleaf_script=a.overleaf_script,
                out_path=a.out,
            )
            print(json.dumps(rep, ensure_ascii=False, indent=2))
            return 0 if rep['passed'] else 1
    except (ValueError, OSError, RuntimeError) as exc:
        sys.stderr.write(f'PAPER_AUDIT_ERROR: {exc}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
