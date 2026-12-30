"""单一数源冻结、Claim-Evidence 强绑定核查、图表绑定核查与自动核对表生成（纯 Python 标准库，零网络请求）。

子命令：
  paper_bind.py freeze --db auto/results.sqlite --release-id R01 [--tex-out paper/latex/values.tex]
  paper_bind.py check-claims --tex-dir paper/latex --db auto/results.sqlite [--approved paper/APPROVED.json] [--values-tex paper/latex/values.tex]
  paper_bind.py check-figures --figure-plan paper/figure_plan.json --tex-dir paper/latex
  paper_bind.py checklist --db auto/results.sqlite --tex-dir paper/latex --out paper/deliverables/v1.0/核对表_自动生成.md
"""
import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import paper_common as pc  # noqa: E402

SECTION_RE = re.compile(r'\\(?:chapter|section|subsection)\*?\{([^{}]*)\}')
CLAIM_COMMENT_RE = re.compile(r'(?<!\\)%[^\n]*?\bclaim\s*:\s*([A-Za-z0-9_.,\s-]+)')
CLAIM_ID_TOKEN_RE = re.compile(r'\b([A-Za-z][A-Za-z0-9_-]*\d+)\b')
MACRO_REF_RE = re.compile(r'\\Vn?\{([^{}]+)\}')
RELV_DEF_RE = re.compile(r'\\expandafter\\def\\csname\s+(relvn?)@([^{}]+)\\endcsname\{([^{}]*)\}')
RELEASE_ID_RE = re.compile(r'\\def\\ReleaseId\{([^{}]+)\}')
INCLUDEGRAPHICS_RE = re.compile(r'\\includegraphics(?:\[[^\]]*\])?\{([^{}]+)\}')
INPUT_TABLE_RE = re.compile(r'\\input\{([^{}]*tables/[^{}]+)\}')

NON_MAIN_KEYWORDS = (
    'limitation', 'limitations', 'future', 'discussion', 'ablation',
    'failure', 'negative', 'negatives', 'boundary', 'appendix',
    '局限', '未来', '讨论', '消融', '失败', '负结果', '边界', '附录',
)
PRELIM_HINTS = ('初步观察', '初步支持', '探索性', 'preliminary', 'exploratory')


def _is_non_main_context(rel_path, section_title):
    s = f'{rel_path} {section_title}'.lower()
    return any(k in s for k in NON_MAIN_KEYWORDS)


def _iter_tex_files(tex_dir):
    base = Path(tex_dir)
    if not base.is_dir():
        return []
    out = []
    for p in sorted(base.rglob('*.tex')):
        if p.name == 'values.tex':
            continue
        out.append(p)
    return out


def parse_values_tex(tex_path):
    """解析 release.py export --format tex 产出的 values.tex。"""
    p = Path(tex_path)
    if not p.is_file():
        return {'exists': False, 'release_id': None, 'relv': {}, 'relvn': {}}
    text = p.read_text(encoding='utf-8-sig', errors='replace')
    m_id = RELEASE_ID_RE.search(text)
    relv, relvn = {}, {}
    for m in RELV_DEF_RE.finditer(text):
        kind, key, val = m.group(1), m.group(2).strip(), m.group(3)
        if kind == 'relv':
            relv[key] = val
        else:
            relvn[key] = val
    return {
        'exists': True,
        'release_id': m_id.group(1).strip() if m_id else None,
        'relv': relv,
        'relvn': relvn,
    }


def export_values_from_db(db_path, out_path, *, statuses=('confirmed', 'conditional'), only_repro_verified=True):
    """从 results.sqlite 导出 modules/release 标准 JSON 值文件（仅取已核验结论绑定指标）。"""
    claims = pc.fetch_claims(db_path)
    metrics = pc.fetch_metrics(db_path)
    allowed = {s.strip() for s in statuses if s.strip()}
    exported = {}

    for c in claims:
        if str(c.get('superseded_by') or '').strip():
            continue
        if c['status'] not in allowed:
            continue
        if c['status'] == 'confirmed' and only_repro_verified and not c['repro_verified']:
            continue
        ev_runs = set(c.get('evidence_runs') or [])
        for rk in c.get('metric_keys') or []:
            cand = [m for m in metrics if m.get('release_key') == rk and (not ev_runs or m.get('run_id') in ev_runs)]
            if not cand:
                cand = [m for m in metrics if m.get('release_key') == rk]
            if not cand:
                continue
            row = cand[-1]
            entry = {
                'value': row['value'],
                'source': f'{row["run_id"]} / {c["claim_id"]}',
                'label': f'{row["dataset"]} {row["method"]} {row["metric_name"]}',
            }
            if row.get('unit'):
                entry['unit'] = row['unit']
            if row.get('fmt'):
                entry['fmt'] = row['fmt']
            exported[rk] = entry

    pc.write_json_atomic(out_path, exported)
    return exported


def _resolve_release_script(project_root, release_script=None):
    if release_script:
        return Path(release_script).resolve()
    return (Path(project_root).resolve() / 'modules' / 'release' / 'tools' / 'release.py').resolve()


def _release_dir(project_root, release_dir=None):
    if release_dir:
        return pc.resolve_path(project_root, release_dir)
    pj = pc.load_project_config(project_root)
    rel_cfg = ((pj.get('modules') or {}).get('release') or {}).get('config') or {}
    return pc.resolve_path(project_root, rel_cfg.get('releases_dir') or 'releases')


def load_release_values(project_root, release_id=None, release_dir=None):
    rdir = _release_dir(project_root, release_dir)
    if not release_id:
        cur = rdir / 'CURRENT'
        release_id = cur.read_text(encoding='utf-8').strip() if cur.is_file() else None
    if not release_id:
        return None, {}
    vf = rdir / release_id / 'values.json'
    if not vf.is_file():
        return release_id, {}
    return release_id, json.loads(vf.read_text(encoding='utf-8-sig'))


def freeze_release(project_root, db_path, release_id, *, values_out=None, tex_out=None, map_out=None,
                   inputs=(), note='', statuses=('confirmed', 'conditional'), only_repro_verified=True,
                   release_script=None, python_exe=None):
    """冻结单一数源：导出 values JSON → release.py make → release.py export tex → 写 claim_evidence_map。"""
    project_root = Path(project_root).resolve()
    cfg = pc.load_paper_config(project_root)
    py = str(python_exe or pc.project_python(project_root))
    rel_tool = _resolve_release_script(project_root, release_script)
    if not rel_tool.is_file():
        raise FileNotFoundError(f'找不到 release 工具：{rel_tool.as_posix()}（请先安装 release 模块）')

    val_p = pc.resolve_path(project_root, values_out or f'{cfg["paper_dir"]}/values_{release_id}.json')
    tex_p = pc.resolve_path(project_root, tex_out or f'{cfg["latex_dir"]}/values.tex')
    map_p = pc.resolve_path(project_root, map_out or f'{cfg["paper_dir"]}/claim_evidence_map.json')

    exported = export_values_from_db(db_path, val_p, statuses=statuses, only_repro_verified=only_repro_verified)
    if not exported:
        raise ValueError('结果库中没有可导出的已核验 release_key 指标（请检查 claims.metric_keys 与 metrics.release_key）')

    all_inputs = [str(Path(db_path).resolve())] + [str(pc.resolve_path(project_root, x)) for x in (inputs or ())]
    make_cmd = [py, '-I', str(rel_tool), 'make', '--id', str(release_id), '--values', str(val_p), '--inputs', *all_inputs]
    if note:
        make_cmd += ['--note', str(note)]
    p_mk = subprocess.run(make_cmd, cwd=str(project_root), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    if p_mk.returncode != 0:
        raise RuntimeError(f'release.py make 失败：{p_mk.stderr.strip() or p_mk.stdout.strip()}')

    exp_cmd = [py, '-I', str(rel_tool), 'export', '--id', str(release_id), '--format', 'tex', '--out', str(tex_p)]
    p_ex = subprocess.run(exp_cmd, cwd=str(project_root), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    if p_ex.returncode != 0:
        raise RuntimeError(f'release.py export 失败：{p_ex.stderr.strip() or p_ex.stdout.strip()}')

    claims = pc.fetch_claims(db_path)
    cmap = {
        'generated_at': pc.utc_now(),
        'release_id': str(release_id),
        'values_tex': pc.rel_posix(project_root, tex_p),
        'keys_count': len(exported),
        'claims': {
            c['claim_id']: {
                'status': c['status'],
                'repro_verified': c['repro_verified'],
                'repro_run_id': c.get('repro_run_id'),
                'topic': c['topic'],
                'condition_scope': c.get('condition_scope') or '',
                'evidence_runs': c['evidence_runs'],
                'metric_keys': c['metric_keys'],
            }
            for c in claims
        },
    }
    pc.write_json_atomic(map_p, cmap)
    return {
        'release_id': str(release_id),
        'values_file': pc.rel_posix(project_root, val_p),
        'values_tex': pc.rel_posix(project_root, tex_p),
        'claim_map': pc.rel_posix(project_root, map_p),
        'keys_count': len(exported),
        'make_output': p_mk.stdout.strip(),
    }


def check_claims(tex_dir, db_path, *, approved_path=None, values_tex_path=None,
                 only_confirmed_in_main=True, allow_preliminary_in_main=False,
                 require_repro=True, map_out=None):
    """核心硬约束检查：仅允许 confirmed（且已复现）结论进入主声明，且所有 \\V{}/\\Vn{} 宏均已定义。"""
    tex_base = Path(tex_dir)
    if not tex_base.is_dir():
        return {'passed': False, 'errors': [f'LaTeX 目录不存在：{tex_base.as_posix()}'], 'warnings': [], 'anchors': [], 'macros': []}

    claims_by_id = {c['claim_id']: c for c in pc.fetch_claims(db_path)}
    approved_main = None
    approved_cond = None
    if approved_path and Path(approved_path).is_file():
        app = json.loads(Path(approved_path).read_text(encoding='utf-8-sig'))
        if app.get('approved'):
            approved_main = set(app.get('approved_main_claims') or [])
            approved_cond = set(app.get('approved_conditional_claims') or [])

    vtex_p = Path(values_tex_path) if values_tex_path else (tex_base / 'values.tex')
    vtex = parse_values_tex(vtex_p)
    defined_macros = set(vtex['relv'].keys()) | set(vtex['relvn'].keys())

    errors, warnings = [], []
    anchors, macros_used = [], []

    for f in _iter_tex_files(tex_base):
        rel = f.relative_to(tex_base).as_posix()
        lines = f.read_text(encoding='utf-8-sig', errors='replace').splitlines()
        cur_section = ''
        for idx, line in enumerate(lines, 1):
            msec = SECTION_RE.search(line)
            if msec:
                cur_section = msec.group(1).strip()
            non_main = _is_non_main_context(rel, cur_section)

            # 1) 检查正文 \V{key} / \Vn{key} 宏（去掉注释部分）
            code_part = re.sub(r'(?<!\\)%.*$', '', line)
            for mm in MACRO_REF_RE.finditer(code_part):
                key = mm.group(1).strip()
                macros_used.append({'file': rel, 'line': idx, 'key': key})
                if vtex['exists'] and key not in defined_macros:
                    errors.append(f'{rel}:{idx} 引用了 values.tex 中未定义的单一数源宏 \\V{{{key}}}')

            # 2) 解析 % claim:A12 锚点
            mc = CLAIM_COMMENT_RE.search(line)
            if not mc:
                continue
            raw_segment = mc.group(1)
            # 截断 run: / note: 等附加键值段，仅取 claim 编号
            raw_segment = re.split(r'\b(?:run|note|ref|fig)\s*:', raw_segment, maxsplit=1)[0]
            cids = CLAIM_ID_TOKEN_RE.findall(raw_segment)
            if not cids:
                warnings.append(f'{rel}:{idx} 发现 claim: 注释但未解析到结论编号')
                continue

            window_text = '\n'.join(lines[max(0, idx - 3): min(len(lines), idx + 2)]).lower()
            for cid in cids:
                c = claims_by_id.get(cid)
                anchors.append({
                    'file': rel,
                    'line': idx,
                    'section': cur_section,
                    'zone': 'non_main' if non_main else 'main',
                    'claim_id': cid,
                    'status': c['status'] if c else 'MISSING',
                    'repro_verified': c['repro_verified'] if c else False,
                })
                if c is None:
                    errors.append(f'{rel}:{idx} 锚定了结果库中不存在的结论 {cid}')
                    continue
                if str(c.get('superseded_by') or '').strip():
                    errors.append(f'{rel}:{idx} 锚定了已被 {c["superseded_by"]} 替代的结论 {cid}')
                    continue

                st = c['status']
                if not non_main:
                    if st == 'preliminary' and not allow_preliminary_in_main:
                        errors.append(f'{rel}:{idx} 主声明区禁止引用 preliminary 结论 {cid}（仅允许放入 Limitations/Future Work）')
                        continue
                    if st == 'refuted':
                        errors.append(f'{rel}:{idx} 主声明区禁止将已证伪（refuted）结论 {cid} 作为主结论')
                        continue
                    if only_confirmed_in_main and st != 'confirmed':
                        errors.append(f'{rel}:{idx} 主声明区只允许引用 confirmed（成立）结论，但 {cid} 状态为 {st}')
                        continue
                    if st == 'confirmed':
                        if require_repro and not c['repro_verified']:
                            errors.append(f'{rel}:{idx} 主声明结论 {cid} 尚未通过独立复现关卡（repro_verified=0）')
                        elif approved_main is not None and cid not in approved_main:
                            errors.append(f'{rel}:{idx} 主声明结论 {cid} 不在 APPROVED.json 批准名单内')
                    elif st == 'conditional':
                        if approved_cond is not None and cid not in approved_cond:
                            warnings.append(f'{rel}:{idx} 附条件结论 {cid} 不在 APPROVED.json 附条件名单内')
                else:
                    if st == 'preliminary' and not any(h in window_text for h in PRELIM_HINTS):
                        warnings.append(f'{rel}:{idx} 非主区引用 preliminary 结论 {cid}，建议在同段明示“初步观察 / preliminary”')

    if macros_used and not vtex['exists']:
        errors.append(f'正文使用了 {len(macros_used)} 处 \\V{{}} 宏，但找不到 {vtex_p.as_posix()}')

    res = {
        'passed': not errors,
        'release_id': vtex.get('release_id'),
        'anchors_count': len(anchors),
        'macros_count': len(macros_used),
        'errors': errors,
        'warnings': warnings,
        'anchors': anchors,
        'macros': macros_used,
    }
    if map_out:
        pc.write_json_atomic(map_out, {
            'checked_at': pc.utc_now(),
            'release_id': vtex.get('release_id'),
            'passed': res['passed'],
            'anchors': anchors,
            'macros': macros_used,
            'errors': errors,
        })
    return res


def check_figures(figure_plan_path, tex_dir, *, project_root=None, release_dir=None):
    """核查阶段 3/4 图表绑定：产物文件存在、数源键在发布包内、正文引用图/表均已登记。"""
    fp = Path(figure_plan_path)
    if not fp.is_file():
        return {'passed': False, 'errors': [f'图表规划文件不存在：{fp.as_posix()}'], 'warnings': [], 'checked_items': 0}
    raw = json.loads(fp.read_text(encoding='utf-8-sig'))
    items = raw.get('items') if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return {'passed': False, 'errors': ['figure_plan.json 须为数组或含 items 数组的对象'], 'warnings': [], 'checked_items': 0}

    root = Path(project_root).resolve() if project_root else fp.resolve().parent.parent
    tex_base = Path(tex_dir).resolve()
    rel_id, rel_vals = load_release_values(root, release_dir=release_dir)

    errors, warnings = [], []
    registered_paths = set()
    registered_stems = set()

    for it in items:
        fid = str(it.get('fig_id') or '').strip() or '(未命名)'
        ds = it.get('data_source')
        if not isinstance(ds, dict) or not (ds.get('release_keys') or ds.get('sqlite_query') or ds.get('query')):
            errors.append(f'图表 {fid} 缺少 data_source 绑定（禁止手填无源图表）')
        else:
            for rk in ds.get('release_keys') or []:
                if rel_vals and rk not in rel_vals:
                    errors.append(f'图表 {fid} 绑定的数源键 {rk} 不在现行发布包 {rel_id} 中')
        out_raw = str(it.get('output_path') or '').strip()
        if not out_raw:
            errors.append(f'图表 {fid} 缺少 output_path')
            continue
        out_p = pc.resolve_path(root, out_raw)
        if not out_p.is_file():
            out_alt = (tex_base / out_raw).resolve()
            if out_alt.is_file():
                out_p = out_alt
        if not out_p.is_file() or out_p.stat().st_size == 0:
            errors.append(f'图表 {fid} 产物文件缺失或为空：{out_raw}')
        else:
            registered_paths.add(out_p.as_posix())
            registered_stems.add(out_p.stem)
            try:
                rel_t = out_p.relative_to(tex_base).as_posix()
                registered_paths.add(rel_t)
                registered_paths.add(str(Path(rel_t).with_suffix('')).replace('\\', '/'))
            except ValueError:
                pass

    # 扫描正文引用图/表是否均有登记与实体文件
    for f in _iter_tex_files(tex_base):
        rel = f.relative_to(tex_base).as_posix()
        for idx, line in enumerate(f.read_text(encoding='utf-8-sig', errors='replace').splitlines(), 1):
            code = re.sub(r'(?<!\\)%.*$', '', line)
            for m in INCLUDEGRAPHICS_RE.finditer(code):
                ref = m.group(1).strip().replace('\\', '/')
                cand_list = [tex_base / ref, tex_base / (ref + '.pdf'), tex_base / (ref + '.png'), tex_base / (ref + '.svg')]
                found = next((c for c in cand_list if c.is_file()), None)
                if not found:
                    errors.append(f'{rel}:{idx} 引用的图片文件不存在：{ref}')
                elif ref not in registered_paths and found.resolve().as_posix() not in registered_paths and found.stem not in registered_stems:
                    errors.append(f'{rel}:{idx} 引用的图片 {ref} 未在 figure_plan.json 登记数源绑定')
            for m in INPUT_TABLE_RE.finditer(code):
                ref = m.group(1).strip().replace('\\', '/')
                cand_list = [tex_base / ref, tex_base / (ref + '.tex')]
                found = next((c for c in cand_list if c.is_file()), None)
                if not found:
                    errors.append(f'{rel}:{idx} 引用的自动表格不存在：{ref}')
                elif ref not in registered_paths and found.resolve().as_posix() not in registered_paths and found.stem not in registered_stems:
                    warnings.append(f'{rel}:{idx} 引用的表格 {ref} 未在 figure_plan.json 登记')

    return {'passed': not errors, 'release_id': rel_id, 'checked_items': len(items), 'errors': errors, 'warnings': warnings}


def generate_checklist(db_path, tex_dir, out_path, *, project_root=None, release_id=None, release_dir=None, bib_verified_path=None):
    """自动生成三合一核对表（数字溯源 + Claim-Evidence 映射 + 参考文献核实状态）。"""
    root = Path(project_root).resolve() if project_root else Path(tex_dir).resolve().parent.parent
    rid, rel_vals = load_release_values(root, release_id=release_id, release_dir=release_dir)
    claim_res = check_claims(tex_dir, db_path, only_confirmed_in_main=False, require_repro=False)
    claims_by_id = {c['claim_id']: c for c in pc.fetch_claims(db_path)} if Path(db_path).is_file() else {}

    lines = [
        '# 论文数字、结论与参考文献自动核对表',
        '',
        f'- 生成时间：{pc.utc_now()}',
        f'- 单一数源发布包：`{rid or "未冻结"}`',
        f'- 结果库：`{Path(db_path).as_posix()}`',
        '',
        '## 一、正文单一数源宏（`\\V{}` / `\\Vn{}`）溯源表',
        '',
        '| 数源键 | 现行值 | 单位 | 来源（运行/结论） | 正文引用位置 |',
        '|---|---|---|---|---|',
    ]
    by_key = {}
    for m in claim_res['macros']:
        by_key.setdefault(m['key'], []).append(f'{m["file"]}:{m["line"]}')
    if not by_key:
        lines.append('| — | — | — | — | （正文暂无宏引用） |')
    for k in sorted(by_key):
        entry = rel_vals.get(k) or {}
        val = entry.get('value', '未定义')
        unit = entry.get('unit', '') or '—'
        src = entry.get('source', '—')
        locs = ', '.join(by_key[k][:8]) + (f' 等 {len(by_key[k])} 处' if len(by_key[k]) > 8 else '')
        lines.append(f'| `{k}` | {val} | {unit} | {src} | {locs} |')

    lines += [
        '',
        '## 二、Claim-Evidence 结论映射表',
        '',
        '| 结论编号 | 状态 | 独立复现 | 区域 | 引用位置 | 结论摘要 |',
        '|---|---|---|---|---|---|',
    ]
    if not claim_res['anchors']:
        lines.append('| — | — | — | — | — | （正文暂无 claim 锚点） |')
    for a in claim_res['anchors']:
        c = claims_by_id.get(a['claim_id']) or {}
        stmt = str(c.get('statement') or '（缺失）').replace('|', '/')
        rv = '是' if a['repro_verified'] else '否'
        lines.append(f'| {a["claim_id"]} | {a["status"]} | {rv} | {a["zone"]} | {a["file"]}:{a["line"]} | {stmt} |')

    lines += [
        '',
        '## 三、参考文献核实台账（Bib-Verify）',
        '',
        '| bib_key | 年份 | 标题 | DOI / ID | 来源 URL | 核实日期 |',
        '|---|---|---|---|---|---|',
    ]
    bp = Path(bib_verified_path) if bib_verified_path else None
    if bp and bp.is_file():
        with open(bp, encoding='utf-8-sig', newline='') as fh:
            rows = list(csv.DictReader(fh))
        if not rows:
            lines.append('| — | — | （台账为空） | — | — | — |')
        for r in rows:
            lines.append(
                f'| `{r.get("bib_key", "")}` | {r.get("year", "")} | {str(r.get("title", "")).replace("|", "/")} | '
                f'{r.get("doi_or_id", "")} | {r.get("source_url", "")} | {r.get("verified_date", "")} |'
            )
    else:
        lines.append('| — | — | （尚未生成 bib_verified.csv） | — | — | — |')

    text = '\n'.join(lines) + '\n'
    pc.write_text_atomic(out_path, text)
    return {'out': Path(out_path).as_posix(), 'macros': len(by_key), 'anchors': len(claim_res['anchors'])}


def main(argv=None):
    pc.configure_stdio()
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else pc.find_project_root()
    cfg = pc.load_paper_config(project_root)

    ap = argparse.ArgumentParser(description='paper 模块：数源冻结、结论绑定、图表绑定与核对表')
    ap.add_argument('--project-root', help='指定项目根目录')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_fr = sub.add_parser('freeze', help='从结果库冻结单一数源并导出 values.tex')
    p_fr.add_argument('--db', default=cfg['results_db'])
    p_fr.add_argument('--release-id', required=True)
    p_fr.add_argument('--values-out')
    p_fr.add_argument('--tex-out', default=f'{cfg["latex_dir"]}/values.tex')
    p_fr.add_argument('--map-out', default=f'{cfg["paper_dir"]}/claim_evidence_map.json')
    p_fr.add_argument('--inputs', nargs='*', default=[])
    p_fr.add_argument('--note', default='论文数源冻结')
    p_fr.add_argument('--status', default='confirmed,conditional')
    p_fr.add_argument('--include-unverified', action='store_true')
    p_fr.add_argument('--release-script')

    p_cc = sub.add_parser('check-claims', help='校验正文 claim 锚点与 \\V{} 宏合法性')
    p_cc.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_cc.add_argument('--db', default=cfg['results_db'])
    p_cc.add_argument('--approved')
    p_cc.add_argument('--values-tex')
    p_cc.add_argument('--allow-conditional-in-main', action='store_true')
    p_cc.add_argument('--no-repro-check', action='store_true')
    p_cc.add_argument('--map-out')

    p_cf = sub.add_parser('check-figures', help='校验图表绑定与产物文件完整性')
    p_cf.add_argument('--figure-plan', default=f'{cfg["paper_dir"]}/figure_plan.json')
    p_cf.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_cf.add_argument('--release-dir')

    p_cl = sub.add_parser('checklist', help='生成自动数字/结论/参考文献核对表')
    p_cl.add_argument('--db', default=cfg['results_db'])
    p_cl.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_cl.add_argument('--release-id')
    p_cl.add_argument('--release-dir')
    p_cl.add_argument('--bib-verified', default=f'{cfg["paper_dir"]}/bib_verified.csv')
    p_cl.add_argument('--out', required=True)

    a = ap.parse_args(argv)
    try:
        if a.cmd == 'freeze':
            res = freeze_release(
                project_root,
                pc.resolve_path(project_root, a.db),
                a.release_id,
                values_out=a.values_out,
                tex_out=a.tex_out,
                map_out=a.map_out,
                inputs=a.inputs,
                note=a.note,
                statuses=[s.strip() for s in a.status.split(',') if s.strip()],
                only_repro_verified=not a.include_unverified,
                release_script=a.release_script,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if a.cmd == 'check-claims':
            only_conf = (not a.allow_conditional_in_main) and bool(cfg.get('only_confirmed_in_main', True))
            req_rep = (not a.no_repro_check) and bool(cfg.get('require_repro_verified', True))
            res = check_claims(
                pc.resolve_path(project_root, a.tex_dir),
                pc.resolve_path(project_root, a.db),
                approved_path=pc.resolve_path(project_root, a.approved) if a.approved else None,
                values_tex_path=pc.resolve_path(project_root, a.values_tex) if a.values_tex else None,
                only_confirmed_in_main=only_conf,
                allow_preliminary_in_main=bool(cfg.get('allow_preliminary_in_main', False)),
                require_repro=req_rep,
                map_out=pc.resolve_path(project_root, a.map_out) if a.map_out else None,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['passed'] else 1

        if a.cmd == 'check-figures':
            res = check_figures(
                pc.resolve_path(project_root, a.figure_plan),
                pc.resolve_path(project_root, a.tex_dir),
                project_root=project_root,
                release_dir=a.release_dir,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['passed'] else 1

        if a.cmd == 'checklist':
            res = generate_checklist(
                pc.resolve_path(project_root, a.db),
                pc.resolve_path(project_root, a.tex_dir),
                pc.resolve_path(project_root, a.out),
                project_root=project_root,
                release_id=a.release_id,
                release_dir=a.release_dir,
                bib_verified_path=pc.resolve_path(project_root, a.bib_verified) if a.bib_verified else None,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except (ValueError, OSError, RuntimeError) as exc:
        sys.stderr.write(f'PAPER_BIND_ERROR: {exc}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
