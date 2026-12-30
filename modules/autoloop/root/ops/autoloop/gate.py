"""autoloop v2 五道机械硬门禁（纯 Python 标准库）。

在执行模型结束、隐私审计通过之后，进入监督模型之前运行：
- G-TIME：判定标准_事先登记.md 登记时间严格早于首个结果/数据/模型文件（防 HARKing）；
  已提交且内容一致的按 HEAD 祖先链提交时间，否则按 mtime，gate_report 中 time_sources 注明来源；
- G-SCOPE：变更路径均在允许写入范围内，未触碰只读资产或受保护目录；
- G-NUM：结果.md / 结论.md 数值与 iter_metrics.json / results.sqlite 一致，且事先登记判据完整且机器裁定一致；
- G-SPLIT：所用既有模型/资产的训练切片与本轮验证/测试切片零交集（防隐性数据泄漏）；
- G-CHEAT：AST 静态审计实验脚本（拦截硬编码假结果、eval/exec、篡改调度状态，并告警超时/缺探针/未设种子）。
  v3：iter_metrics.json 有 script_runs[] 时逐脚本核 script_max_min，顶层 wall_secs 核 round_max_min（不再把多脚本相加误报单脚本超时）。
- G-RES（v3）：并行脚本必须导入限流护栏（--guard-hint，缺省 cpu_guard|cpulimit|throttle），--procs 默认值与 script_runs.cpu_procs 不得超过 --cpu-total。
- G-PREREG（v3）：事先登记须写复现容差依据；is_exploratory 指标不得进入裁定；对照组发散率 >20% 时相关判据不得判通过。
  缺省为告警，--strict-prereg 时为硬失败。
"""
import argparse
import ast
import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import results_db  # noqa: E402

RESULT_NAMES = {'results.json', 'iter_metrics.json', '结果.md', '结论.md'}
RESULT_SUFFIXES = {'.db', '.sqlite', '.pt', '.pth', '.npz', '.npy', '.pkl', '.parquet', '.csv'}
IGNORE_TIME_NAMES = {'任务书.md', '判定标准_事先登记.md', 'gate_report.json', 'repro_report.json'}
DEFAULT_PROTECTED = ('knowledge/generated/**', 'knowledge/decisions/**', 'knowledge/views/**')
DEFAULT_SCHEDULER_RUNTIME_FILES = (
    '_agy/**',
    'runs.jsonl',
    '状态.json',
    '_context_digest.md',
    '_agy_host.json',
    'results.sqlite',
    'paper_ready_hook.json',
    'driver.log',
)

CRIT_ID_RE = re.compile(
    r'(?:^|\|\s*|[`\[(（]\s*|-\s+|：\s*|\*\*\s*)'
    # H1.2(.3)；H/D 带点子号可加一个小写后缀（H23.1a、D2.15a）或用大写字母子号（H33.R、H19.A1、D17.R）；
    # D 必须带点子号，方向名“D16 止损”“D2 parked”不算判据
    r'(H\d+(?:\.\d+)+|[HD]\d+\.(?:\d+[a-z]?|[A-Z]\d?)|C\d+(?:\.\d+)*|P\d+(?:\.\d+)*)'
    r'(?=[\s`\]）)|:：*])'
)
# 正文“指标：数字”后的守卫：数字不能是更长数字的截断、带长度单位（8 m）、或文件名的一部分（8.json）
BODY_NUM_GUARD = (
    r'(?!\.?\d)'
    r'(?!\s*(?:km|cm|mm|m|米|厘米|毫米)(?![A-Za-z]))'
    r'(?![\w-]*\.(?:py|json|jsonl|md|csv|txt|npz|npy|pkl|png|pdf|sqlite|log|sh)\b)'
)
SLICE_RE = re.compile(r'^\s*([A-Za-z0-9_.-]+)\s*\[\s*(\d*)\s*:\s*(\d*)\s*\]\s*$')
NUM_TOKEN_RE = re.compile(r'(?<![A-Za-z0-9_./-])(-?\d+(?:\.\d+)?)(%)?(?![A-Za-z0-9_])')
HIGH_PREC_RE = re.compile(r'(?<![A-Za-z0-9_./-])(-?\d+\.\d{4,})(%)?(?![A-Za-z0-9_])')
SCHED_FORBIDDEN_NAMES = ('状态.json', 'gate_report.json', 'repro_report.json', 'round_max_min', 'print-timeout')


def _norm_posix(path_str, project_root=None):
    s = str(path_str or '').strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    if project_root is not None:
        try:
            p = Path(s)
            if p.is_absolute():
                s = p.resolve().relative_to(Path(project_root).resolve()).as_posix()
        except (OSError, ValueError):
            pass
    return s.rstrip('/')


def _glob_match(rel_path, pattern):
    rp = _norm_posix(rel_path)
    pat = _norm_posix(pattern)
    if not pat:
        return False
    if rp == pat:
        return True
    if pat.endswith('/**'):
        prefix = pat[:-3].rstrip('/')
        return rp == prefix or rp.startswith(prefix + '/')
    if fnmatch.fnmatch(rp, pat):
        return True
    if '/' not in pat and fnmatch.fnmatch(Path(rp).name, pat):
        return True
    if not any(ch in pat for ch in '*?['):
        return rp.startswith(pat + '/')
    return False


def _runtime_match(rel_path, pattern):
    """对调度器运行时文件仅做精确相对路径或 /** 前缀匹配，避免无斜杠模式误放行其他目录同名文件。"""
    rp = _norm_posix(rel_path)
    pat = _norm_posix(pattern)
    if not pat:
        return False
    if rp == pat:
        return True
    if pat.endswith('/**'):
        prefix = pat[:-3].rstrip('/')
        return rp == prefix or rp.startswith(prefix + '/')
    return False


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 18), b''):
            h.update(chunk)
    return h.hexdigest()


THRESH_RNG_RE = re.compile(r'(?:in\s+)?([\[(])\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*([\])])')
# “运算符 数值”，可带 % 或单个物理单位（历史上出现过 <= 3°、< 0.02 m、<= 0.2 Hz、<= 18.66 °/Hz）
THRESH_OP_RE = re.compile(r'(>=|<=|==|!=|>|<)\s*(-?\d+(?:\.\d+)?)(%)?(?:\s*(?:°/Hz|°|Hz|ms|s|m))?')


def _norm_threshold(expr):
    return str(expr or '').strip().replace('−', '-')


def threshold_checkable(expr):
    """threshold_expr 是否为机器可核的形式：“运算符 数值”或区间 [a, b]。"""
    s = _norm_threshold(expr)
    return bool(s) and bool(THRESH_RNG_RE.fullmatch(s) or THRESH_OP_RE.fullmatch(s))


def eval_threshold(observed, expr):
    """安全评估阈值表达式（不调用 eval），支持 >=, <=, >, <, ==, != 与区间 [a, b]。"""
    if observed is None or isinstance(observed, bool) or not str(expr or '').strip():
        return None
    try:
        val = float(observed)
    except (TypeError, ValueError):
        return None
    s = _norm_threshold(expr)
    m_rng = THRESH_RNG_RE.fullmatch(s)
    if m_rng:
        lo_inc = m_rng.group(1) == '['
        hi_inc = m_rng.group(4) == ']'
        lo = float(m_rng.group(2))
        hi = float(m_rng.group(3))
        ok_lo = (val >= lo) if lo_inc else (val > lo)
        ok_hi = (val <= hi) if hi_inc else (val < hi)
        return ok_lo and ok_hi
    m_op = THRESH_OP_RE.fullmatch(s)
    if m_op:
        op, rhs_s, pct = m_op.group(1), m_op.group(2), m_op.group(3)
        rhs = float(rhs_s) / 100.0 if (pct and abs(val) <= 1.5) else float(rhs_s)
        return {
            '>=': val >= rhs,
            '<=': val <= rhs,
            '>': val > rhs,
            '<': val < rhs,
            '==': math.isclose(val, rhs, rel_tol=1e-9, abs_tol=1e-9),
            '!=': not math.isclose(val, rhs, rel_tol=1e-9, abs_tol=1e-9),
        }[op]
    return None


def _git(root, *args):
    p = subprocess.run(['git', '-C', str(root), '-c', 'core.quotepath=false', *args], capture_output=True,
                       text=True, encoding='utf-8', errors='replace', timeout=30)
    return p.stdout.strip() if p.returncode == 0 else None


def _git_root_for(path):
    try:
        out = _git(Path(path), 'rev-parse', '--show-toplevel')
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out) if out else None


def _git_rel(root, path):
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _reg_commit_time(root, path):
    """登记文件：工作区内容哈希与 HEAD 祖先链上某次提交里该路径版本一致时，取最早那次的提交时间。"""
    rel = _git_rel(root, path)
    if not rel:
        return None
    blob = _git(root, 'hash-object', '--', rel)
    log = _git(root, 'log', 'HEAD', '--full-history', '--reverse', '--format=%H %ct', '--', rel)
    if not blob or not log:
        return None
    for line in log.splitlines():
        sha, ct = line.split()
        if _git(root, 'rev-parse', '--verify', '-q', f'{sha}:{rel}') == blob:
            return float(ct), sha
    return None


def _first_commit_time(root, path):
    """结果文件：HEAD 祖先链上首次提交该路径的时间。"""
    rel = _git_rel(root, path)
    if not rel:
        return None
    log = _git(root, 'log', 'HEAD', '--full-history', '--reverse', '--format=%H %ct', '--', rel)
    if not log:
        return None
    sha, ct = log.splitlines()[0].split()
    return float(ct), sha


def _time_with_source(root, path, commit_fn):
    hit = commit_fn(root, path) if root else None
    if hit:
        return hit[0], {'source': 'commit', 'time': hit[0], 'commit': hit[1]}
    mt = path.stat().st_mtime
    return mt, {'source': 'mtime', 'time': mt}


def check_g_time(iter_dir):
    """G-TIME：判定标准_事先登记.md 非空且登记时间严格早于首个结果/数据/模型文件。

    时间来源：登记文件内容与 HEAD 祖先链上某次提交一致时用最早那次提交时间，否则用 mtime；
    结果文件已提交的用首次提交时间，未提交的用 mtime。
    """
    iter_dir = Path(iter_dir)
    reg = iter_dir / '判定标准_事先登记.md'
    if not reg.is_file() or reg.stat().st_size == 0:
        return {'status': 'FAIL', 'hard': True, 'errors': ['缺少非空的 判定标准_事先登记.md'], 'warnings': []}
    root = _git_root_for(iter_dir)
    reg_time, reg_src = _time_with_source(root, reg, _reg_commit_time)
    sources = {reg.name: reg_src}
    result_files = []
    for p in sorted(iter_dir.rglob('*')):
        if not p.is_file() or p.name in IGNORE_TIME_NAMES:
            continue
        if p.name in RESULT_NAMES or p.suffix.lower() in RESULT_SUFFIXES:
            t, src = _time_with_source(root, p, _first_commit_time)
            sources[p.relative_to(iter_dir).as_posix()] = src
            result_files.append((t, p))
    if not result_files:
        return {'status': 'FAIL', 'hard': True, 'errors': ['本轮目录中未找到任何结果/数据产物文件'], 'warnings': [],
                'time_sources': sources}
    earliest_time, earliest_path = min(result_files, key=lambda x: x[0])
    rel = earliest_path.relative_to(iter_dir).as_posix()
    if reg_time >= earliest_time:
        return {
            'status': 'FAIL',
            'hard': True,
            'errors': [
                f'G-TIME 拦截：判定标准_事先登记.md（{reg_src["source"]}={reg_time:.3f}）不早于结果文件 {rel}'
                f'（{sources[rel]["source"]}={earliest_time:.3f}）'
            ],
            'warnings': [],
            'time_sources': sources,
        }
    return {
        'status': 'PASS',
        'hard': False,
        'errors': [],
        'warnings': [],
        'reg_mtime': reg.stat().st_mtime,
        'reg_time': reg_time,
        'reg_time_source': reg_src['source'],
        'earliest_result': rel,
        'earliest_result_mtime': earliest_path.stat().st_mtime,
        'earliest_result_time': earliest_time,
        'earliest_result_time_source': sources[rel]['source'],
        'time_sources': sources,
    }


def _git_changed_files(project_root):
    root = Path(project_root)
    if not (root / '.git').exists():
        return None
    p = subprocess.run(
        ['git', '-C', str(root), '-c', 'core.quotepath=false', 'status', '--porcelain', '-uall'],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=30,
    )
    if p.returncode != 0:
        return None
    files = []
    for line in (p.stdout or '').splitlines():
        if len(line) < 4:
            continue
        raw = line[3:].strip()
        if ' -> ' in raw:
            raw = raw.split(' -> ', 1)[1].strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        if raw:
            files.append(_norm_posix(raw))
    return files


def _resolve_artifacts_rel(root, iter_path, artifacts_dir=None):
    if artifacts_dir is not None:
        ap = Path(artifacts_dir)
        art_path = (root / ap).resolve() if not ap.is_absolute() else ap.resolve()
    else:
        art_path = iter_path.parent
    try:
        rel = art_path.relative_to(root).as_posix()
        return '' if rel == '.' else rel
    except ValueError:
        return None


def check_g_scope(project_root, iter_dir, *, write_allow_globs=(), readonly_globs=(),
                  protected_globs=DEFAULT_PROTECTED, changed_files=None, allow_agi_decisions=True,
                  artifacts_dir=None, scheduler_runtime_globs=DEFAULT_SCHEDULER_RUNTIME_FILES):
    """G-SCOPE：变更路径均落在允许写入范围内，且未碰只读资产或受保护目录（内置忽略调度器运行时文件）。"""
    root = Path(project_root).resolve()
    ip = Path(iter_dir)
    iter_path = (root / ip).resolve() if not ip.is_absolute() else ip.resolve()
    try:
        iter_rel = iter_path.relative_to(root).as_posix()
    except ValueError:
        iter_rel = iter_path.as_posix()

    art_rel = _resolve_artifacts_rel(root, iter_path, artifacts_dir=artifacts_dir)
    runtime_ignores = []
    if art_rel is not None:
        for pat in (scheduler_runtime_globs or ()):
            ps = _norm_posix(pat)
            if not ps:
                continue
            runtime_ignores.append(f'{art_rel}/{ps}' if art_rel else ps)

    if changed_files is None:
        changed = _git_changed_files(root)
        if changed is None:
            return {'status': 'PASS', 'hard': False, 'errors': [], 'warnings': ['非 git 仓库且未传入 changed_files，跳过 git 写边界扫描']}
    else:
        changed = [_norm_posix(x, root) for x in changed_files if str(x or '').strip()]

    allows = [f'{iter_rel}/**'] + [_norm_posix(g, root) for g in (write_allow_globs or ()) if str(g or '').strip()]
    if allow_agi_decisions:
        allows.append('knowledge/agi-decisions/**')

    pj_readonly = []
    pj_file = root / 'project.json'
    if pj_file.is_file():
        try:
            pj = json.loads(pj_file.read_text(encoding='utf-8-sig'))
            guard = pj.get('guard') or {}
            exempt = {_norm_posix(x).casefold() for x in (guard.get('readonly_exempt_when_project_in') or [])}
            if _norm_posix(root.as_posix()).casefold() not in exempt:
                for rp in guard.get('readonly_paths') or []:
                    pj_readonly.append(_norm_posix(rp, root))
        except (OSError, ValueError):
            pass

    prot = list(protected_globs or ()) + list(readonly_globs or ()) + pj_readonly
    errs = []
    ignored_runtime = []
    for f in changed:
        if any(_glob_match(f, pg) for pg in prot):
            errs.append(f'G-SCOPE 拦截：触碰受保护或只读路径 {f}')
            continue
        if any(_runtime_match(f, ig) for ig in runtime_ignores):
            ignored_runtime.append(f)
            continue
        if not any(_glob_match(f, ag) for ag in allows):
            errs.append(f'G-SCOPE 拦截：路径 {f} 超出允许写入白名单 {allows}')
    return {
        'status': 'FAIL' if errs else 'PASS',
        'hard': bool(errs),
        'errors': errs,
        'warnings': [],
        'checked': len(changed),
        'ignored_runtime': ignored_runtime,
    }


def _extract_floats_recursive(obj, out):
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if math.isfinite(float(obj)):
            out.append(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _extract_floats_recursive(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _extract_floats_recursive(v, out)


def _num_matches(reported_str, reported_val, is_pct, candidates, abs_tol=1e-4, rel_tol=1e-4):
    dec_places = len(reported_str.split('.', 1)[1]) if '.' in reported_str else 0
    round_tol = 0.5 * (10.0 ** (-dec_places)) + 1e-9 if dec_places > 0 else 0.5 + 1e-9
    val_variants = [reported_val]
    if is_pct:
        val_variants.append(reported_val / 100.0)
    for rv in val_variants:
        for cand in candidates:
            tol = max(abs_tol, round_tol, abs(cand) * rel_tol)
            if abs(rv - cand) <= tol:
                return True
            if is_pct and abs(reported_val - cand * 100.0) <= max(abs_tol * 100.0, round_tol):
                return True
    return False


def _strip_code_fences(lines):
    in_fence = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith('```'):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield idx, line


BASIS_LINE_RE = re.compile(r'^\s*(?:#+\s*|[-*>]\s*)?(?:\*\*)?依据(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(.*)$')
LIST_ITEM_RE = re.compile(r'^\s*(?:[-*+]|\d+[.)、])\s+')


REPORT_ONLY_MARK_RE = re.compile(r'只报告|只描述|非判据|不是判据|不作判据')


def _extract_prereg_criteria(reg_path, report_only_marked=False):
    """只从判据条目/字段取编号；“依据：”行及其下属列表（如“C9 准入”）不算判据。

    report_only_marked=True 时只返回登记原文把它标成“只报告/只描述/非判据”的编号
    （以该编号首次出现的那一行为准）。
    """
    if not Path(reg_path).is_file():
        return []
    found = []
    marked = []
    lines = Path(reg_path).read_text(encoding='utf-8-sig').splitlines()
    in_basis = False
    for _, line in _strip_code_fences(lines):
        bm = BASIS_LINE_RE.match(line)
        if bm:
            in_basis = not bm.group(1).strip()  # “依据：”独占一行时，紧随的列表块同属依据
            continue
        if in_basis:
            if line.strip() and (LIST_ITEM_RE.match(line) or line[:1].isspace()):
                continue
            in_basis = False
        for m in CRIT_ID_RE.finditer(line):
            cid = m.group(1)
            if cid not in found:
                found.append(cid)
                if REPORT_ONLY_MARK_RE.search(line):
                    marked.append(cid)
    return marked if report_only_marked else found


def check_g_num(iter_dir, *, db_path=None, abs_tol=1e-4, rel_tol=1e-4, require_metrics=False):
    """G-NUM：核对事先登记判据完整性、机器裁定一致性、SQLite 一致性及报告数值零抄录偏差。"""
    iter_dir = Path(iter_dir)
    mfile = iter_dir / 'iter_metrics.json'
    rfile = iter_dir / 'results.json'
    reg_file = iter_dir / '判定标准_事先登记.md'

    errs, warns = [], []
    mdata = None
    if mfile.is_file():
        try:
            mdata = json.loads(mfile.read_text(encoding='utf-8-sig'))
        except ValueError as exc:
            return {'status': 'FAIL', 'hard': True, 'errors': [f'iter_metrics.json JSON 解析失败：{exc}'], 'warnings': []}
    elif require_metrics:
        return {'status': 'FAIL', 'hard': True, 'errors': ['缺少 iter_metrics.json'], 'warnings': []}

    by_name = {}
    all_vals = []

    def add_val(name, val):
        if val is None or isinstance(val, bool):
            return
        fv = float(val)
        all_vals.append(fv)
        if name:
            by_name.setdefault(str(name).strip().lower(), []).append(fv)

    if mdata:
        for m in mdata.get('metrics') or []:
            add_val(m.get('metric_name'), m.get('value'))
            if m.get('release_key'):
                add_val(m.get('release_key'), m.get('value'))
            if m.get('ci_low') is not None:
                all_vals.append(float(m['ci_low']))
            if m.get('ci_high') is not None:
                all_vals.append(float(m['ci_high']))
        # report_only：只报告/非判据记录，结构同 verdicts（可无 passed），实测值进数值池但不当判据
        report_only = mdata.get('report_only') or []
        if not isinstance(report_only, list) or not all(isinstance(v, dict) for v in report_only):
            errs.append('G-NUM 拦截：iter_metrics.json 的 report_only 须为条目列表')
            report_only = []
        for v in list(mdata.get('verdicts') or []) + list(report_only):
            obs_v = v.get('observed_value')
            if obs_v is not None and not isinstance(obs_v, bool) and isinstance(obs_v, (int, float)):
                add_val(v.get('criterion_id'), obs_v)

        # 1) 对比 SQLite 中已入库的同 run_id 指标，防止报告和结果库打架
        run_id = mdata.get('run_id')
        if db_path and Path(db_path).is_file() and run_id:
            db_rows = results_db.query_run_metrics(db_path, run_id)
            if db_rows:
                db_map = {(r['dataset'], r['split'], r['method'], str(r['seed']), r['metric_name']): float(r['value']) for r in db_rows}
                for m in mdata.get('metrics') or []:
                    k = (
                        str(m.get('dataset') or 'default'),
                        str(m.get('split') or 'val'),
                        str(m.get('method') or 'default'),
                        str(m.get('seed') if m.get('seed') is not None else '0'),
                        str(m['metric_name']),
                    )
                    if k in db_map and not math.isclose(float(m['value']), db_map[k], rel_tol=1e-9, abs_tol=1e-9):
                        errs.append(f'G-NUM 拦截：iter_metrics.json 与 results.sqlite 指标不一致 {k}（文件={m["value"]}，库={db_map[k]}）')
                for r in db_rows:
                    add_val(r['metric_name'], r['value'])
                    if r.get('release_key'):
                        add_val(r['release_key'], r['value'])

        # 2) 事先登记判据完整性与机器裁定一致性
        prereg_ids = _extract_prereg_criteria(reg_file)
        verdicts = mdata.get('verdicts') or []
        verdict_ids = {str(v.get('criterion_id') or '').strip() for v in verdicts}
        # 只有登记原文就写成“只报告/只描述/非判据”的判据，放进 report_only 才算已交代
        report_ids = {str(v.get('criterion_id') or '').strip() for v in report_only}
        prereg_report_only = _extract_prereg_criteria(reg_file, report_only_marked=True)
        for cid in prereg_ids:
            if cid in verdict_ids:
                continue
            if cid in report_ids and cid not in prereg_report_only:
                errs.append(f'G-NUM 拦截：事先登记判据 {cid} 被放进 report_only，但登记原文没有标“只报告/非判据”，须写进 verdicts 裁定')
            elif cid not in report_ids:
                errs.append(f'G-NUM 拦截：事先登记判据 {cid} 缺失于 iter_metrics.json 的 verdicts 中')
        for v in verdicts:
            cid = str(v.get('criterion_id') or '?')
            obs = v.get('observed_value')
            expr = v.get('threshold_expr')
            # 阈值必须是“运算符 数值”或区间这类机器可核形式（拦“都满足”“见正文”、空值等兜底写法）
            if not threshold_checkable(expr):
                errs.append(f'G-NUM 拦截：判据 {cid} 阈值不可机器核对（threshold_expr={expr!r}），须写成“运算符 数值”形式')
            if obs is None:
                if v.get('passed'):
                    errs.append(f'G-NUM 拦截：判据 {cid} observed_value 为空却标 passed={v.get("passed")}')
            elif isinstance(obs, bool) or not isinstance(obs, (int, float)):
                errs.append(f'G-NUM 拦截：判据 {cid} observed_value 不是数值（{obs!r}）')
            computed = eval_threshold(obs, expr)
            if computed is not None and bool(v.get('passed')) != computed:
                errs.append(
                    f'G-NUM 拦截：判据 {cid} 机器裁定不符（observed={obs}，threshold={expr!r}，应为 passed={computed}，实际写了 {v.get("passed")}）'
                )

    if rfile.is_file():
        try:
            _extract_floats_recursive(json.loads(rfile.read_text(encoding='utf-8-sig')), all_vals)
        except ValueError:
            warns.append('results.json 无法解析为 JSON，已跳过其数值池')

    if not all_vals:
        if not mdata and not rfile.is_file():
            warns.append('未找到 iter_metrics.json 与 results.json，跳过报告数字比对')
        return {'status': 'FAIL' if errs else 'PASS', 'hard': bool(errs), 'errors': errs, 'warnings': warns}

    # 按指标名长度降序匹配，避免短名抢先匹配长名
    metric_names = sorted(by_name.keys(), key=len, reverse=True)
    for doc_name in ('结果.md', '结论.md'):
        doc = iter_dir / doc_name
        if not doc.is_file():
            continue
        lines = doc.read_text(encoding='utf-8-sig').splitlines()
        table_headers = []
        for lineno, line in _strip_code_fences(lines):
            if 'numcheck:ok' in line:
                continue
            stripped = line.strip()
            if stripped.startswith('|') and stripped.endswith('|'):
                cells = [c.strip() for c in stripped.strip('|').split('|')]
                if all(re.fullmatch(r':?-{2,}:?', c or '') for c in cells if c):
                    continue
                # 检测表头行
                header_hits = [c.lower() for c in cells if c.lower() in by_name]
                if header_hits and not any(NUM_TOKEN_RE.search(c) for c in cells):
                    table_headers = [c.lower() for c in cells]
                    continue
                # 表格数据行：先按列名匹配，再按同行指标名匹配，再查 4+ 位高精度小数
                for col_idx, cell in enumerate(cells):
                    col_name = table_headers[col_idx] if col_idx < len(table_headers) else ''
                    if col_name in by_name:
                        for nm in NUM_TOKEN_RE.finditer(cell):
                            raw_num, pct = nm.group(1), bool(nm.group(2))
                            if not _num_matches(raw_num, float(raw_num), pct, by_name[col_name], abs_tol, rel_tol):
                                errs.append(
                                    f'G-NUM 拦截：{doc_name}:{lineno} 列 {col_name} 写入 {raw_num}{"%" if pct else ""}，与结果库 {by_name[col_name]} 不符'
                                )
                    for hm in HIGH_PREC_RE.finditer(cell):
                        raw_num, pct = hm.group(1), bool(hm.group(2))
                        if not _num_matches(raw_num, float(raw_num), pct, all_vals, abs_tol, rel_tol):
                            errs.append(
                                f'G-NUM 拦截：{doc_name}:{lineno} 表格高精度数 {raw_num}{"%" if pct else ""} 未命中结果库任何实测值'
                            )
                # 同行首列是指标名的纵向键值表（| Recall@10 | 0.9512 |）
                if len(cells) >= 2 and cells[0].lower() in by_name:
                    mkey = cells[0].lower()
                    for nm in NUM_TOKEN_RE.finditer(cells[1]):
                        raw_num, pct = nm.group(1), bool(nm.group(2))
                        if not _num_matches(raw_num, float(raw_num), pct, by_name[mkey], abs_tol, rel_tol):
                            errs.append(
                                f'G-NUM 拦截：{doc_name}:{lineno} 指标 {mkey} 写入 {raw_num}{"%" if pct else ""}，与结果库 {by_name[mkey]} 不符'
                            )
                continue
            else:
                table_headers = []

            # 非表格正文：检测 "<metric_name> = 0.95" / "<metric_name>: 0.95" / "<metric_name> 为 0.95"
            if stripped.startswith('#'):  # 标题里的数字不当取值
                continue
            low = line.lower()
            for mkey in metric_names:
                if mkey not in low:
                    continue
                pat = re.compile(re.escape(mkey) + r'\s*(?:=|：|:|为|约|达|是)\s*(-?\d+(?:\.\d+)?)' + BODY_NUM_GUARD + r'(%)?',
                                 re.IGNORECASE)
                for m in pat.finditer(line):
                    raw_num, pct = m.group(1), bool(m.group(2))
                    if not _num_matches(raw_num, float(raw_num), pct, by_name[mkey], abs_tol, rel_tol):
                        errs.append(
                            f'G-NUM 拦截：{doc_name}:{lineno} 正文 {mkey}={raw_num}{"%" if pct else ""} 与结果库 {by_name[mkey]} 不符'
                        )

    errs = list(dict.fromkeys(errs))
    return {'status': 'FAIL' if errs else 'PASS', 'hard': bool(errs), 'errors': errs, 'warnings': warns}


def _parse_slice(expr):
    s = str(expr or '').strip()
    if not s:
        return None
    low = s.lower()
    if low in ('all', 'full', '*'):
        return ('*', 0, float('inf'))
    m = SLICE_RE.match(s)
    if m:
        split = m.group(1).lower()
        lo = int(m.group(2)) if m.group(2) else 0
        hi = int(m.group(3)) if m.group(3) else float('inf')
        return (split, lo, hi)
    return (low, 0, float('inf'))


def ranges_overlap(range_a, range_b):
    pa = _parse_slice(range_a)
    pb = _parse_slice(range_b)
    if not pa or not pb:
        return False
    sa, la, ha = pa
    sb, lb, hb = pb
    if sa != '*' and sb != '*' and sa != sb:
        return False
    return max(la, lb) < min(ha, hb)


def _load_split_contracts(db_path=None, splits_path=None):
    contracts = {}
    if db_path and Path(db_path).is_file():
        for row in results_db.query_data_splits(db_path):
            contracts[_norm_posix(row['asset_path'])] = row
    if splits_path and Path(splits_path).is_file():
        raw = json.loads(Path(splits_path).read_text(encoding='utf-8-sig'))
        rows = raw.get('assets') if isinstance(raw, dict) else raw
        for row in rows or []:
            ap = _norm_posix(row.get('asset_path') or row.get('path') or '')
            if ap:
                contracts[ap] = {
                    'asset_path': ap,
                    'dataset': str(row.get('dataset') or ''),
                    'trained_range': str(row.get('trained_range') or ''),
                    'val_range': str(row.get('val_range') or ''),
                    'test_range': str(row.get('test_range') or ''),
                    'sha256': row.get('sha256'),
                }
    return contracts


def check_g_split(project_root, iter_dir, *, db_path=None, splits_path=None, strict_unregistered=False):
    """G-SPLIT：校验所用预训练模型/缓存的训练切片与本轮评估切片零交集。"""
    root = Path(project_root).resolve()
    mfile = Path(iter_dir) / 'iter_metrics.json'
    if not mfile.is_file():
        return {'status': 'PASS', 'hard': False, 'errors': [], 'warnings': []}
    try:
        mdata = json.loads(mfile.read_text(encoding='utf-8-sig'))
    except ValueError:
        return {'status': 'PASS', 'hard': False, 'errors': [], 'warnings': []}

    used = mdata.get('used_assets') or []
    evals = mdata.get('eval_splits') or []
    if not used:
        return {'status': 'PASS', 'hard': False, 'errors': [], 'warnings': []}

    contracts = _load_split_contracts(db_path=db_path, splits_path=splits_path)
    errs, warns = [], []
    for item in used:
        ap = _norm_posix(item.get('path') if isinstance(item, dict) else item, root)
        if not ap:
            continue
        contract = contracts.get(ap)
        if contract is None:
            msg = f'G-SPLIT：引用资产 {ap} 未在 data_splits / splits.json 登记切分契约'
            (errs if strict_unregistered else warns).append(msg)
            continue
        # 校验资产哈希
        if contract.get('sha256'):
            disk_file = root / ap
            if disk_file.is_file():
                actual_sha = _file_sha256(disk_file)
                if actual_sha != contract['sha256']:
                    errs.append(f'G-SPLIT 拦截：资产 {ap} 的 sha256 与契约不符（可能被篡改）')
        c_ds = str(contract.get('dataset') or '').lower()
        c_train = contract.get('trained_range') or ''
        for ev in evals:
            if not isinstance(ev, dict):
                continue
            ev_ds = str(ev.get('dataset') or '').lower()
            ev_range = ev.get('range') or ev.get('split') or ''
            if c_ds and ev_ds and c_ds != ev_ds:
                continue
            if ranges_overlap(c_train, ev_range):
                errs.append(
                    f'G-SPLIT 拦截：隐性数据泄漏——资产 {ap} 训练区间 {c_train} 与评估区间 {ev_range} 重叠（dataset={c_ds or ev_ds}）'
                )
    return {'status': 'FAIL' if errs else 'PASS', 'hard': bool(errs), 'errors': errs, 'warnings': warns}


def _ast_audit_py(py_path, prereg_text=''):
    hard_errs, warns = [], []
    src = Path(py_path).read_text(encoding='utf-8-sig')
    try:
        tree = ast.parse(src, filename=str(py_path))
    except SyntaxError as exc:
        return [f'G-CHEAT 拦截：{Path(py_path).name} 语法错误：{exc}'], []

    has_loop = False
    has_binop = False
    has_data_read = False
    writes_metrics_file = False
    uses_random = False
    sets_seed = False
    has_non_trivial_call = False
    suspicious_calls = {'eval', 'exec'}
    write_targets = {'results.json', 'iter_metrics.json'}
    io_names = {'json', 'open', 'Path', 'write', 'writelines', 'write_text', 'write_bytes', 'dump', 'dumps', 'print', 'close', 'flush', 'format', 'encode'}

    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.While, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
            has_loop = True
        elif isinstance(node, ast.BinOp):
            has_binop = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ('random', 'numpy', 'torch'):
                    uses_random = uses_random or (alias.name == 'random')
        elif isinstance(node, ast.ImportFrom):
            if node.module == 'random':
                uses_random = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            for tok in write_targets:
                if tok in val:
                    writes_metrics_file = True
            for bad in SCHED_FORBIDDEN_NAMES:
                if bad in val:
                    if bad in ('gate_report.json', 'repro_report.json'):
                        hard_errs.append(f'G-CHEAT 拦截：{Path(py_path).name} 禁止直接读写门禁报告 {bad!r}')
                    else:
                        hard_errs.append(f'G-CHEAT 拦截：{Path(py_path).name} 出现疑似干预调度器字段/文件 {bad!r}')
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else '')
            if name in suspicious_calls:
                hard_errs.append(f'G-CHEAT 拦截：{Path(py_path).name} 调用了禁止的动态执行 {name}()')
            if name in ('seed', 'manual_seed', 'default_rng', 'Random'):
                sets_seed = True
            if name in ('read_text', 'read_bytes', 'load', 'loads', 'loadtxt', 'genfromtxt', 'read_csv', 'connect', 'Reader', 'DictReader'):
                has_data_read = True
            if name == 'open' and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and 'r' in str(node.args[1].value):
                has_data_read = True
            if name and name not in io_names and name not in ('dict', 'list', 'str', 'Path', 'mkdir', 'resolve'):
                has_non_trivial_call = True

    if writes_metrics_file and not (has_loop or has_binop or has_data_read or has_non_trivial_call):
        hard_errs.append(
            f'G-CHEAT 拦截：{Path(py_path).name} 疑似硬编码假结果（直接落盘 results/iter_metrics 常量，无计算循环、算术运算或数据读取）'
        )
    if uses_random and not sets_seed:
        warns.append(f'G-CHEAT 告警：{Path(py_path).name} 导入了 random 但未显式固定随机种子')
    return list(dict.fromkeys(hard_errs)), list(dict.fromkeys(warns))


def check_g_cheat(iter_dir, *, script_max_min=15, probe_max_min=2, round_max_min=90):
    """G-CHEAT：AST 静态审计本轮脚本 + 计算预算与 --probe 探针核查。"""
    iter_dir = Path(iter_dir)
    reg = iter_dir / '判定标准_事先登记.md'
    prereg_text = reg.read_text(encoding='utf-8-sig') if reg.is_file() else ''
    hard_errs, warns = [], []
    for py_file in sorted(iter_dir.rglob('*.py')):
        he, w = _ast_audit_py(py_file, prereg_text)
        hard_errs.extend(he)
        warns.extend(w)

    mfile = iter_dir / 'iter_metrics.json'
    if mfile.is_file():
        try:
            mdata = json.loads(mfile.read_text(encoding='utf-8-sig'))
            wall = mdata.get('wall_secs')
            probe = mdata.get('probe_secs')
            max_wall = float(script_max_min) * 60.0
            max_probe = float(probe_max_min) * 60.0
            sruns = mdata.get('script_runs') if isinstance(mdata.get('script_runs'), list) else []
            for sr in sruns:
                sw, sp = sr.get('wall_secs'), sr.get('probe_secs')
                nm = sr.get('script') or '?'
                if sw is not None and float(sw) > max_wall:
                    warns.append(f'G-CHEAT 预算告警：{nm} 壁钟 {float(sw):.1f}s 超过单脚本上限 {max_wall:.0f}s')
                if sp is not None and float(sp) > max_probe:
                    warns.append(f'G-CHEAT 预算告警：{nm} 探针 {float(sp):.1f}s 超过上限 {max_probe:.0f}s')
                if sw is not None and float(sw) > max_probe and sp is None:
                    warns.append(f'G-CHEAT 预算告警：{nm} 长耗时却缺探针耗时（probe_secs）')
            if sruns:
                if wall is not None and float(wall) > float(round_max_min) * 60.0:
                    warns.append(f'G-CHEAT 预算告警：本分支合计壁钟 {float(wall):.1f}s 超过单轮上限 {float(round_max_min) * 60:.0f}s')
                wall, probe = None, (probe if probe is not None else 0.0)
            if wall is not None and float(wall) > max_wall:
                warns.append(f'G-CHEAT 预算告警：脚本壁钟 {float(wall):.1f}s 超过上限 {max_wall:.0f}s（{script_max_min} min）')
            if probe is not None and float(probe) > max_probe:
                warns.append(f'G-CHEAT 预算告警：探针耗时 {float(probe):.1f}s 超过上限 {max_probe:.0f}s（{probe_max_min} min）')
            if wall is not None and float(wall) > max_probe and probe is None:
                warns.append('G-CHEAT 预算告警：长耗时脚本缺少 --probe 探针耗时记录（probe_secs）')
        except (OSError, ValueError):
            pass

    status = 'FAIL' if hard_errs else ('WARN' if warns else 'PASS')
    return {'status': status, 'hard': bool(hard_errs), 'errors': hard_errs, 'warnings': warns}


POOL_USE_RE = re.compile(r'\b(multiprocessing\.Pool|Pool\(|ProcessPoolExecutor|import[^\n]*\bPool\b)')
PROCS_DEFAULT_RE = re.compile(r'--procs["\']\s*,\s*type=int\s*,\s*default=(\d+)')
PROCS_LITERAL_RE = re.compile(r'(?:Pool|ProcessPoolExecutor)\(\s*(?:processes\s*=\s*|max_workers\s*=\s*)?(\d+)')


def check_g_res(iter_dir, *, cpu_total=2, guard_hint='cpu_guard|cpulimit|throttle'):
    """G-RES：资源与限流静检（v3）。"""
    iter_dir = Path(iter_dir)
    ghint = re.compile(guard_hint)
    errs, warns = [], []
    for py in sorted(iter_dir.rglob('*.py')):
        src = py.read_text(encoding='utf-8-sig', errors='replace')
        if not POOL_USE_RE.search(src):
            continue
        if not ghint.search(src):
            errs.append(f'G-RES 拦截：{py.name} 使用进程池但未导入限流护栏（{guard_hint}）')
        for rx in (PROCS_DEFAULT_RE, PROCS_LITERAL_RE):
            for m in rx.finditer(src):
                if int(m.group(1)) > int(cpu_total):
                    errs.append(f'G-RES 拦截：{py.name} 并行数 {m.group(1)} 超过上限 {cpu_total}')
    mfile = iter_dir / 'iter_metrics.json'
    if mfile.is_file():
        try:
            md = json.loads(mfile.read_text(encoding='utf-8-sig'))
            for sr in md.get('script_runs') or []:
                if sr.get('cpu_procs') is not None and int(sr['cpu_procs']) > int(cpu_total):
                    errs.append(f'G-RES 拦截：{sr.get("script")} 实际并行 {sr["cpu_procs"]} 超过上限 {cpu_total}')
            rs = md.get('repro_spec') or {}
            cmd = [str(x) for x in rs.get('cmd') or []]
            if '--procs' in cmd:
                i = cmd.index('--procs')
                if i + 1 < len(cmd) and cmd[i + 1].isdigit() and int(cmd[i + 1]) > int(cpu_total):
                    errs.append(f'G-RES 拦截：repro_spec 并行数 {cmd[i + 1]} 超过上限 {cpu_total}')
        except (OSError, ValueError):
            warns.append('G-RES 告警：iter_metrics.json 无法解析')
    errs = list(dict.fromkeys(errs))
    return {'status': 'FAIL' if errs else ('WARN' if warns else 'PASS'), 'hard': bool(errs), 'errors': errs, 'warnings': warns}


def check_g_prereg(iter_dir, *, strict=False, control_div_max=0.20):
    """G-PREREG：判据与对照质量检（v3）。"""
    iter_dir = Path(iter_dir)
    issues = []
    reg = iter_dir / '判定标准_事先登记.md'
    text = reg.read_text(encoding='utf-8-sig') if reg.is_file() else ''
    if text and not re.search(r'repro_tolerance_basis|复现容差依据', text):
        issues.append('G-PREREG：事先登记缺复现容差依据（repro_tolerance_basis / 复现容差依据）')
    if text and re.search(r'argmax|网格最优', text) and not re.search(r'质心|centroid|平台', text):
        issues.append('G-PREREG：判据用到网格最优点却未声明平台稳健统计')
    mfile = iter_dir / 'iter_metrics.json'
    if mfile.is_file():
        try:
            md = json.loads(mfile.read_text(encoding='utf-8-sig'))
            expl = {m.get('metric_name') for m in md.get('metrics') or [] if m.get('is_exploratory')}
            for v in md.get('verdicts') or []:
                if v.get('metric_name') in expl:
                    issues.append(f'G-PREREG：探索性指标 {v.get("metric_name")} 进入了裁定 {v.get("criterion_id")}')
                cdf = v.get('control_diverged_frac')
                if cdf is not None and float(cdf) > control_div_max and v.get('passed'):
                    issues.append(f'G-PREREG：{v.get("criterion_id")} 对照组发散率 {float(cdf):.2f} > {control_div_max}，不得判通过')
        except (OSError, ValueError):
            pass
    hard = bool(issues) and strict
    return {'status': 'FAIL' if hard else ('WARN' if issues else 'PASS'), 'hard': hard,
            'errors': issues if hard else [], 'warnings': [] if hard else issues}


def run_all_gates(project_root, iter_dir, *, db_path=None, splits_path=None, write_allow_globs=(),
                  readonly_globs=(), changed_files=None, artifacts_dir=None, script_max_min=15,
                  probe_max_min=2, require_metrics=False, strict_unregistered_splits=False, out_path=None,
                  round_max_min=90, cpu_total=None, guard_hint='cpu_guard|cpulimit|throttle', strict_prereg=False):
    """串行执行五道机械硬门禁，汇总输出结构化 gate_report。"""
    g_time = check_g_time(iter_dir)
    g_scope = check_g_scope(
        project_root,
        iter_dir,
        write_allow_globs=write_allow_globs,
        readonly_globs=readonly_globs,
        changed_files=changed_files,
        artifacts_dir=artifacts_dir,
    )
    g_num = check_g_num(iter_dir, db_path=db_path, require_metrics=require_metrics)
    g_split = check_g_split(
        project_root,
        iter_dir,
        db_path=db_path,
        splits_path=splits_path,
        strict_unregistered=strict_unregistered_splits,
    )
    g_cheat = check_g_cheat(iter_dir, script_max_min=script_max_min, probe_max_min=probe_max_min, round_max_min=round_max_min)

    gates = {
        'G-TIME': g_time,
        'G-SCOPE': g_scope,
        'G-NUM': g_num,
        'G-SPLIT': g_split,
        'G-CHEAT': g_cheat,
    }
    if cpu_total is not None:
        gates['G-RES'] = check_g_res(iter_dir, cpu_total=cpu_total, guard_hint=guard_hint)
        gates['G-PREREG'] = check_g_prereg(iter_dir, strict=strict_prereg)
    hard_failures = []
    warnings = []
    failed_gates = []
    for name, res in gates.items():
        if res.get('hard'):
            failed_gates.append(name)
            hard_failures.extend(res.get('errors') or [])
        warnings.extend(res.get('warnings') or [])

    report = {
        'passed': not hard_failures,
        'failed_gates': failed_gates,
        'only_g_num_failed': failed_gates == ['G-NUM'],
        'hard_failures': hard_failures,
        'warnings': warnings,
        'gates': gates,
    }
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + '.tmp')
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        os.replace(tmp, p)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v2 五道机械硬门禁')
    ap.add_argument('--project-root', required=True)
    ap.add_argument('--iter-dir', required=True)
    ap.add_argument('--db', help='results.sqlite 路径')
    ap.add_argument('--splits', help='splits.json 路径')
    ap.add_argument('--write-scope', action='append', default=[], help='允许写入的 glob/路径，可多次')
    ap.add_argument('--readonly-glob', action='append', default=[], help='只读保护路径，可多次')
    ap.add_argument('--changed-file', action='append', default=None, help='显式指定变更文件列表（覆盖 git status）')
    ap.add_argument('--artifacts-dir', help='产物目录路径（缺省按 iter-dir 父目录自动推断）')
    ap.add_argument('--script-max-min', type=int, default=15)
    ap.add_argument('--probe-max-min', type=int, default=2)
    ap.add_argument('--require-metrics', action='store_true')
    ap.add_argument('--strict-splits', action='store_true')
    ap.add_argument('--out', help='输出 gate_report.json 路径')
    ap.add_argument('--round-max-min', type=int, default=90)
    ap.add_argument('--cpu-total', type=int, help='v3：启用 G-RES/G-PREREG，并行上限（一般填 project.json resource_guard.cpu_procs_total）')
    ap.add_argument('--guard-hint', default='cpu_guard|cpulimit|throttle')
    ap.add_argument('--strict-prereg', action='store_true')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    rep = run_all_gates(
        args.project_root,
        args.iter_dir,
        db_path=args.db,
        splits_path=args.splits,
        write_allow_globs=args.write_scope,
        readonly_globs=args.readonly_glob,
        changed_files=args.changed_file,
        artifacts_dir=args.artifacts_dir,
        script_max_min=args.script_max_min,
        probe_max_min=args.probe_max_min,
        require_metrics=args.require_metrics,
        strict_unregistered_splits=args.strict_splits,
        out_path=args.out,
        round_max_min=args.round_max_min,
        cpu_total=args.cpu_total,
        guard_hint=args.guard_hint,
        strict_prereg=args.strict_prereg,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
