"""参考文献核实关（Bib-Verify Gate）：纯离线工具，绝不含任何联网请求代码。

设计原则（遵循 D6）：
- 探索与起草期全程离线；未核实文献统一写 \\cite{UNVERIFIED:<短键>} 并登记到分节 bib_todo；
- 定稿前用本工具 collect 生成统一待核清单 paper/bib_todo.jsonl，再由配置指定的执行者
  （如 coordinator 或 independent_verifier，或用户提供本地 .bib）执行一次性只读联网元数据核对
  （仅查 CrossRef / arXiv / Semantic Scholar：作者、标题、年份、DOI），未核页码不写；
- 核实完成后落盘 references.bib 与 bib_verified.csv，本工具 scan 确认 0 UNVERIFIED 与台账完备。

子命令：
  bib_check.py collect --tex-dir paper/latex --out paper/bib_todo.jsonl [--work-dir paper/work]
  bib_check.py scan --tex-dir paper/latex --bib paper/latex/references.bib --ledger paper/bib_verified.csv [--todo paper/bib_todo.jsonl] [--out paper/bib_report.json]
  bib_check.py verify-ledger --ledger paper/bib_verified.csv
  bib_check.py prompt-brief --todo paper/bib_todo.jsonl [--executor coordinator] [--out paper/bib_verify_brief.md]
"""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import paper_common as pc  # noqa: E402

CITE_RE = re.compile(
    r'\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|parencite|textcite|autocite)\*?(?:\[[^\]]*\])*\{([^{}]+)\}'
)
BIB_ENTRY_RE = re.compile(r'^\s*@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,', re.M)
NON_ENTRY_TYPES = {'comment', 'preamble', 'string'}
REQUIRED_LEDGER_COLS = ('bib_key', 'authors', 'title', 'year', 'doi_or_id', 'source_url', 'verified_date')
BAD_PLACEHOLDERS = {'tbd', 'todo', 'unknown', 'unverified', 'n/a', '待核', '待填'}


def _iter_tex_files(tex_dir):
    base = Path(tex_dir)
    if not base.is_dir():
        return []
    return [p for p in sorted(base.rglob('*.tex')) if p.name != 'values.tex']


def extract_citations(tex_dir):
    """提取正文中全部引用键及出现位置、上下文。"""
    base = Path(tex_dir)
    citations = []
    for f in _iter_tex_files(base):
        rel = f.relative_to(base).as_posix()
        for lineno, raw_line in enumerate(f.read_text(encoding='utf-8-sig', errors='replace').splitlines(), 1):
            code = re.sub(r'(?<!\\)%.*$', '', raw_line).strip()
            if not code:
                continue
            for m in CITE_RE.finditer(code):
                for raw_k in m.group(1).split(','):
                    key = raw_k.strip()
                    if key:
                        citations.append({
                            'key': key,
                            'file': rel,
                            'line': lineno,
                            'context': code[:200],
                        })
    return citations


def _load_jsonl(path):
    p = Path(path)
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding='utf-8-sig').splitlines():
        s = line.strip()
        if not s:
            continue
        obj = json.loads(s)
        if isinstance(obj, dict) and obj.get('key'):
            rows.append(obj)
    return rows


def collect_unverified(tex_dir, out_path, *, work_dir=None, existing_todo=None, cfg=None):
    """扫描正文 \\cite{UNVERIFIED:...} 并合并分节 bib_todo_*.jsonl，生成待核清单 paper/bib_todo.jsonl。"""
    cfg = cfg or pc.DEFAULT_CONFIG
    bib_cfg = cfg.get('bib_verify') or {}
    executor = str(bib_cfg.get('executor') or 'coordinator')
    allowed_sources = list(bib_cfg.get('allowed_sources') or ['CrossRef', 'arXiv', 'Semantic Scholar'])

    records = {}

    def _merge_item(obj):
        key = str(obj.get('key') or '').strip()
        if not key:
            return
        if not key.startswith('UNVERIFIED:'):
            key = 'UNVERIFIED:' + key
        cur = records.setdefault(key, {
            'key': key,
            'short_key': key.split(':', 1)[1],
            'status': 'pending',
            'locations': [],
            'claim_context': '',
            'memory_hint': '',
            'verify_sources': allowed_sources,
            'executor': executor,
            'updated_at': pc.utc_now(),
        })
        if obj.get('status') in ('pending', 'verified', 'dropped'):
            cur['status'] = obj['status']
        if obj.get('claim_context') and not cur['claim_context']:
            cur['claim_context'] = str(obj['claim_context']).strip()
        if obj.get('memory_hint') and not cur['memory_hint']:
            cur['memory_hint'] = str(obj['memory_hint']).strip()
        for loc in obj.get('locations') or []:
            if loc not in cur['locations']:
                cur['locations'].append(loc)

    # 先读已有总清单（保留线索与状态）
    existing_p = Path(existing_todo) if existing_todo else Path(out_path)
    before_keys = set()
    if existing_p.is_file():
        for row in _load_jsonl(existing_p):
            _merge_item(row)
            before_keys.add(str(row.get('key') or '').strip())

    # 合并分节写作线产出的 bib_todo_*.jsonl
    if work_dir and Path(work_dir).is_dir():
        for wf in sorted(Path(work_dir).rglob('bib_todo*.jsonl')):
            if wf.resolve() == Path(out_path).resolve():
                continue
            for row in _load_jsonl(wf):
                _merge_item(row)

    # 扫描正文 .tex 中全部 UNVERIFIED: 占位
    for c in extract_citations(tex_dir):
        if not c['key'].startswith('UNVERIFIED:'):
            continue
        loc = f'{c["file"]}:{c["line"]}'
        _merge_item({
            'key': c['key'],
            'locations': [loc],
            'claim_context': c['context'],
        })

    ordered = [records[k] for k in sorted(records)]
    lines = [json.dumps(r, ensure_ascii=False) for r in ordered]
    pc.write_text_atomic(out_path, ('\n'.join(lines) + '\n') if lines else '')

    new_added = [r['key'] for r in ordered if r['key'] not in before_keys]
    pending_count = sum(1 for r in ordered if r.get('status') == 'pending')
    return {
        'out': Path(out_path).as_posix(),
        'total_unverified': len(ordered),
        'pending_count': pending_count,
        'new_added': new_added,
        'executor': executor,
        'allowed_sources': allowed_sources,
        'auto_fetch': False,
    }


def parse_bib_keys(bib_path):
    p = Path(bib_path)
    if not p.is_file():
        return set(), False
    text = p.read_text(encoding='utf-8-sig', errors='replace')
    keys = set()
    for m in BIB_ENTRY_RE.finditer(text):
        etype = m.group(1).strip().lower()
        if etype in NON_ENTRY_TYPES:
            continue
        keys.add(m.group(2).strip())
    return keys, True


def verify_ledger(ledger_path):
    """校验 paper/bib_verified.csv 格式与必填列完整性（不联网）。"""
    p = Path(ledger_path)
    if not p.is_file():
        return {'passed': False, 'exists': False, 'verified_keys': [], 'errors': [f'核实台账不存在：{p.as_posix()}']}

    with open(p, encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh)
        cols = reader.fieldnames or []
        missing_cols = [c for c in REQUIRED_LEDGER_COLS if c not in cols]
        if missing_cols:
            return {
                'passed': False,
                'exists': True,
                'verified_keys': [],
                'errors': [f'bib_verified.csv 缺少必填列：{"、".join(missing_cols)}'],
            }
        errors = []
        verified_keys = []
        seen = set()
        for row_idx, row in enumerate(reader, 2):
            key = str(row.get('bib_key') or '').strip()
            if not key:
                errors.append(f'bib_verified.csv:{row_idx} 缺少 bib_key')
                continue
            if key.startswith('UNVERIFIED:'):
                errors.append(f'bib_verified.csv:{row_idx} bib_key 仍带 UNVERIFIED 前缀：{key}')
            if key in seen:
                errors.append(f'bib_verified.csv:{row_idx} 重复 bib_key：{key}')
            seen.add(key)

            for col in REQUIRED_LEDGER_COLS:
                val = str(row.get(col) or '').strip()
                if not val or val.lower() in BAD_PLACEHOLDERS:
                    errors.append(f'bib_verified.csv:{row_idx}（{key}）字段 {col} 为空或为未核占位值')
            yr = str(row.get('year') or '').strip()
            if yr and not re.fullmatch(r'(?:19|20)\d{2}', yr):
                errors.append(f'bib_verified.csv:{row_idx}（{key}）年份格式异常：{yr}')
            verified_keys.append(key)

    return {
        'passed': not errors,
        'exists': True,
        'verified_keys': sorted(set(verified_keys)),
        'errors': errors,
    }


def scan_bib(tex_dir, bib_path, ledger_path, *, todo_path=None, out_path=None):
    """全面核查 Bib-Verify 门禁：0 UNVERIFIED、0 缺 bib 定义、0 未入核实台账、0 台账错误。"""
    cits = extract_citations(tex_dir)
    unverified_in_tex = [c for c in cits if c['key'].startswith('UNVERIFIED:')]
    normal_keys = sorted({c['key'] for c in cits if not c['key'].startswith('UNVERIFIED:')})

    bib_keys, bib_exists = parse_bib_keys(bib_path)
    ledger_res = verify_ledger(ledger_path) if (normal_keys or Path(ledger_path).is_file()) else {
        'passed': True, 'exists': False, 'verified_keys': [], 'errors': [],
    }
    verified_set = set(ledger_res['verified_keys'])

    missing_in_bib = [k for k in normal_keys if k not in bib_keys]
    unverified_in_ledger = [k for k in normal_keys if k not in verified_set]

    pending_in_todo = []
    if todo_path and Path(todo_path).is_file():
        pending_in_todo = [r['key'] for r in _load_jsonl(todo_path) if r.get('status') == 'pending']

    errors = []
    if unverified_in_tex:
        errors.append(f'正文残留 {len(unverified_in_tex)} 处 UNVERIFIED 引用占位，须先完成 Bib-Verify 核实并替换')
    if normal_keys and not bib_exists:
        errors.append(f'正文引用了 {len(normal_keys)} 条文献，但找不到 {Path(bib_path).as_posix()}')
    if missing_in_bib:
        errors.append(f'以下引用键未在 references.bib 定义：{"、".join(missing_in_bib[:12])}')
    if unverified_in_ledger:
        errors.append(f'以下引用键尚未在 bib_verified.csv 完成核实登记：{"、".join(unverified_in_ledger[:12])}')
    errors.extend(ledger_res['errors'])

    rep = {
        'passed': not errors,
        'checked_at': pc.utc_now(),
        'total_citations': len(cits),
        'unique_normal_keys': len(normal_keys),
        'unverified_in_tex': unverified_in_tex,
        'missing_in_bib': missing_in_bib,
        'unverified_in_ledger': unverified_in_ledger,
        'pending_in_todo': pending_in_todo,
        'ledger_errors': ledger_res['errors'],
        'errors': errors,
    }
    if out_path:
        pc.write_json_atomic(out_path, rep)
    return rep


def generate_verify_brief(todo_path, out_path, *, executor=None, cfg=None):
    """生成发给总协调或 独立核查员 的一次性只读联网元数据核实简报（本工具本身不联网）。"""
    cfg = cfg or pc.DEFAULT_CONFIG
    bib_cfg = cfg.get('bib_verify') or {}
    exec_who = str(executor or bib_cfg.get('executor') or 'coordinator')
    sources = ', '.join(bib_cfg.get('allowed_sources') or ['CrossRef', 'arXiv', 'Semantic Scholar'])
    rows = [r for r in _load_jsonl(todo_path) if r.get('status') == 'pending']

    lines = [
        '# 参考文献元数据核实简报（Bib-Verify，只读一次性核对）',
        '',
        f'- 执行者配置：`{exec_who}`（可在 `project.json` 的 `modules.paper.config.bib_verify.executor` 调整）',
        f'- 允许检索的公开学术元数据来源：{sources}',
        '- 核对字段：作者（authors）、完整标题（title）、年份（year）、DOI 或 arXiv ID（doi_or_id）、来源 URL（source_url）、核实日期（verified_date）',
        '- 硬约束：仅核对元数据，未核实的页码/卷期留空不猜；严禁虚构不存在的论文；核完写入 `paper/latex/references.bib` 与 `paper/bib_verified.csv` 并替换正文 `\\cite{UNVERIFIED:...}`。',
        '',
        f'## 待核清单（共 {len(rows)} 条）',
        '',
        '| 占位键 | 出现位置 | 记忆线索 | 拟佐证上下文 |',
        '|---|---|---|---|',
    ]
    if not rows:
        lines.append('| — | — | （当前无待核条目） | — |')
    for r in rows:
        locs = ', '.join(r.get('locations') or []) or '—'
        hint = str(r.get('memory_hint') or '—').replace('|', '/')
        ctx = str(r.get('claim_context') or '—').replace('|', '/')[:120]
        lines.append(f'| `{r["key"]}` | {locs} | {hint} | {ctx} |')

    pc.write_text_atomic(out_path, '\n'.join(lines) + '\n')
    return {'out': Path(out_path).as_posix(), 'pending_count': len(rows), 'executor': exec_who}


def main(argv=None):
    pc.configure_stdio()
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else pc.find_project_root()
    cfg = pc.load_paper_config(project_root)

    ap = argparse.ArgumentParser(description='paper 模块：离线参考文献核实关（Bib-Verify，不联网）')
    ap.add_argument('--project-root', help='指定项目根目录')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_col = sub.add_parser('collect', help='收集正文 UNVERIFIED 占位并合并分节清单，生成 paper/bib_todo.jsonl')
    p_col.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_col.add_argument('--work-dir', default=f'{cfg["paper_dir"]}/work')
    p_col.add_argument('--existing-todo')
    p_col.add_argument('--out', default=f'{cfg["paper_dir"]}/bib_todo.jsonl')

    p_sc = sub.add_parser('scan', help='核查 UNVERIFIED 清零、references.bib 定义与 bib_verified.csv 台账')
    p_sc.add_argument('--tex-dir', default=cfg['latex_dir'])
    p_sc.add_argument('--bib', default=f'{cfg["latex_dir"]}/references.bib')
    p_sc.add_argument('--ledger', default=f'{cfg["paper_dir"]}/bib_verified.csv')
    p_sc.add_argument('--todo', default=f'{cfg["paper_dir"]}/bib_todo.jsonl')
    p_sc.add_argument('--out', default=f'{cfg["paper_dir"]}/bib_report.json')

    p_vl = sub.add_parser('verify-ledger', help='单独校验 bib_verified.csv 格式与必填列')
    p_vl.add_argument('--ledger', default=f'{cfg["paper_dir"]}/bib_verified.csv')

    p_br = sub.add_parser('prompt-brief', help='按配置生成交总协调或 独立核查员 执行的一次性核实简报')
    p_br.add_argument('--todo', default=f'{cfg["paper_dir"]}/bib_todo.jsonl')
    p_br.add_argument('--executor')
    p_br.add_argument('--out', default=f'{cfg["paper_dir"]}/bib_verify_brief.md')

    a = ap.parse_args(argv)
    try:
        if a.cmd == 'collect':
            res = collect_unverified(
                pc.resolve_path(project_root, a.tex_dir),
                pc.resolve_path(project_root, a.out),
                work_dir=pc.resolve_path(project_root, a.work_dir) if a.work_dir else None,
                existing_todo=pc.resolve_path(project_root, a.existing_todo) if a.existing_todo else None,
                cfg=cfg,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if a.cmd == 'scan':
            res = scan_bib(
                pc.resolve_path(project_root, a.tex_dir),
                pc.resolve_path(project_root, a.bib),
                pc.resolve_path(project_root, a.ledger),
                todo_path=pc.resolve_path(project_root, a.todo) if a.todo else None,
                out_path=pc.resolve_path(project_root, a.out) if a.out else None,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['passed'] else 1

        if a.cmd == 'verify-ledger':
            res = verify_ledger(pc.resolve_path(project_root, a.ledger))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['passed'] else 1

        if a.cmd == 'prompt-brief':
            res = generate_verify_brief(
                pc.resolve_path(project_root, a.todo),
                pc.resolve_path(project_root, a.out),
                executor=a.executor,
                cfg=cfg,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except (ValueError, OSError) as exc:
        sys.stderr.write(f'BIB_CHECK_ERROR: {exc}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
