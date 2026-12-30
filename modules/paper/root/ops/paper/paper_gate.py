"""论文立项门禁、立项建议包生成、用户批准凭证与大纲/图表蓝图校验（纯 Python 标准库，零网络请求）。

子命令：
  paper_gate.py check --db auto/results.sqlite [--min-confirmed 3] [--min-retro-rounds 1] [--no-repro-check] [--out paper/readiness.json]
  paper_gate.py propose --db auto/results.sqlite [--outline auto/总纲.md] [--out paper/PROPOSAL.md]
  paper_gate.py approve --db auto/results.sqlite --claims A1,A2,A3 [--conditional A4] --venue "..." --lang en --page-budget 8 [--decision-id d-...] [--out paper/APPROVED.json]
  paper_gate.py validate-outline --outline paper/outline.json --db auto/results.sqlite [--figure-plan paper/figure_plan.json] [--approved paper/APPROVED.json]
"""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import paper_common as pc  # noqa: E402


MAIN_SECTION_ROLES = {'abstract', 'intro', 'introduction', 'contributions', 'main', 'results', 'conclusion'}


def check_readiness(db_path, *, min_confirmed=3, min_retro_rounds=1, require_repro=True):
    """核验结果库是否满足转写论文成熟度门槛（兼容 autoloop v2 paper_hook JSON 协议）。"""
    db_p = Path(db_path)
    if not db_p.is_file():
        return {
            'ready': False,
            'db_path': db_p.as_posix(),
            'confirmed_count': 0,
            'repro_confirmed_count': 0,
            'confirmed_ids': [],
            'repro_confirmed_ids': [],
            'conditional_ids': [],
            'preliminary_ids': [],
            'refuted_ids': [],
            'retro_rounds': 0,
            'negatives_count': 0,
            'unclosed_high_risk': [],
            'missing': [f'结果库不存在（{db_p.as_posix()}），需至少 {min_confirmed} 条已复现 confirmed 结论'],
            'checked_at': pc.utc_now(),
        }

    claims = pc.fetch_claims(db_p)
    runs = pc.fetch_runs(db_p)
    negatives = pc.fetch_negatives(db_p)
    runs_by_id = {r['run_id']: r for r in runs}

    active_claims = [c for c in claims if not str(c.get('superseded_by') or '').strip()]
    confirmed = [c for c in active_claims if c['status'] == 'confirmed']
    repro_confirmed = [c for c in confirmed if c['repro_verified']]
    conditional = [c for c in active_claims if c['status'] == 'conditional']
    preliminary = [c for c in active_claims if c['status'] == 'preliminary']
    refuted = [c for c in active_claims if c['status'] == 'refuted']

    retro_rounds = sum(1 for r in runs if r.get('role') == 'retro' and r.get('gate_passed'))

    # 检查待入主声明的 confirmed 结论是否绑定了未过门禁的运行
    unclosed_high_risk = []
    target_confirmed = repro_confirmed if require_repro else confirmed
    for c in target_confirmed:
        for rid in c.get('evidence_runs') or []:
            r = runs_by_id.get(rid)
            if r is None:
                unclosed_high_risk.append(f'{c["claim_id"]} 引用的证据运行 {rid} 不在 runs 表中')
            elif not r.get('gate_passed'):
                unclosed_high_risk.append(f'{c["claim_id"]} 引用的证据运行 {rid} 未通过机械门禁')

    eligible_count = len(repro_confirmed) if require_repro else len(confirmed)
    missing = []
    if eligible_count < int(min_confirmed):
        label = '已独立复现的 confirmed 结论' if require_repro else 'confirmed 结论'
        missing.append(f'{label}不足（当前 {eligible_count}，门槛 {min_confirmed}）')
    if retro_rounds < int(min_retro_rounds):
        missing.append(f'已通过门禁的复盘轮不足（当前 {retro_rounds}，门槛 {min_retro_rounds}）')
    if unclosed_high_risk:
        missing.append(f'存在 {len(unclosed_high_risk)} 项未关闭高危证据异常')

    return {
        'ready': not missing,
        'db_path': db_p.as_posix(),
        'confirmed_count': len(confirmed),
        'repro_confirmed_count': len(repro_confirmed),
        'confirmed_ids': [c['claim_id'] for c in confirmed],
        'repro_confirmed_ids': [c['claim_id'] for c in repro_confirmed],
        'conditional_ids': [c['claim_id'] for c in conditional],
        'preliminary_ids': [c['claim_id'] for c in preliminary],
        'refuted_ids': [c['claim_id'] for c in refuted],
        'retro_rounds': int(retro_rounds),
        'negatives_count': len(negatives),
        'unclosed_high_risk': unclosed_high_risk,
        'missing': missing,
        'checked_at': pc.utc_now(),
    }


def generate_proposal(db_path, out_path, *, outline_path=None, cfg=None, min_confirmed=None, min_retro_rounds=None, require_repro=None):
    """生成论文立项建议包 paper/PROPOSAL.md（只把 confirmed 列为主声明候选，显式隔离 preliminary）。"""
    cfg = cfg or pc.DEFAULT_CONFIG
    min_c = int(cfg.get('min_confirmed_claims', 3) if min_confirmed is None else min_confirmed)
    min_r = int(cfg.get('min_retro_rounds', 1) if min_retro_rounds is None else min_retro_rounds)
    req_rep = bool(cfg.get('require_repro_verified', True) if require_repro is None else require_repro)

    readiness = check_readiness(db_path, min_confirmed=min_c, min_retro_rounds=min_r, require_repro=req_rep)
    claims = pc.fetch_claims(db_path) if Path(db_path).is_file() else []
    negatives = pc.fetch_negatives(db_path) if Path(db_path).is_file() else []
    active_claims = [c for c in claims if not str(c.get('superseded_by') or '').strip()]

    confirmed = [c for c in active_claims if c['status'] == 'confirmed' and (c['repro_verified'] or not req_rep)]
    unverified_confirmed = [c for c in active_claims if c['status'] == 'confirmed' and not c['repro_verified']]
    conditional = [c for c in active_claims if c['status'] == 'conditional']
    preliminary = [c for c in active_claims if c['status'] == 'preliminary']
    refuted = [c for c in active_claims if c['status'] == 'refuted']

    models = cfg.get('models') or {}
    bib_cfg = cfg.get('bib_verify') or {}
    ext_cfg = cfg.get('external_review_hook') or {}

    lines = [
        '# 论文立项建议包（自动生成，待用户拍板）',
        '',
        '> **硬约束**：满足成熟度门槛不会自动起草论文。用户审阅并确认本文档后，运行 `paper_gate.py approve` 写入 `paper/APPROVED.json` 才解锁大纲与起草。',
        '',
        '## 一、成熟度门禁核验结果',
        '',
        f'- 核验时间：{readiness["checked_at"]}',
        f'- 结果库：`{readiness["db_path"]}`',
        f'- 是否达标：**{"通过（READY）" if readiness["ready"] else "未通过（NOT READY）"}**',
        f'- 已独立复现 `confirmed` 结论：{readiness["repro_confirmed_count"]} 条（门槛 {min_c}）',
        f'- 已通过门禁复盘轮：{readiness["retro_rounds"]} 轮（门槛 {min_r}）',
        f'- 已归档负结果与边界记录：{readiness["negatives_count"]} 条',
    ]
    if outline_path and Path(outline_path).is_file():
        lines.append(f'- 参考自主探索总纲：`{Path(outline_path).as_posix()}`')
    if readiness['missing']:
        lines += ['', '### 尚未满足的门槛项']
        lines += [f'- {m}' for m in readiness['missing']]

    lines += [
        '',
        '## 二、可进入主声明的已成立结论（仅 `confirmed` 且已复现）',
        '',
        '| 结论编号 | 话题 | 结论表述 | 独立复现运行 | 绑定数源键 |',
        '|---|---|---|---|---|',
    ]
    if not confirmed:
        lines.append('| — | — | （暂无符合条件的 confirmed 结论） | — | — |')
    for c in confirmed:
        keys = ', '.join(c['metric_keys']) or '—'
        rep = c.get('repro_run_id') or ('已核验' if c['repro_verified'] else '未复现')
        lines.append(f'| {c["claim_id"]} | {c["topic"]} | {c["statement"]} | {rep} | {keys} |')

    lines += [
        '',
        '## 三、附条件成立结论（`conditional`，正文须写清边界）',
        '',
        '| 结论编号 | 话题 | 结论表述 | 适用边界 | 绑定数源键 |',
        '|---|---|---|---|---|',
    ]
    if not conditional:
        lines.append('| — | — | （暂无） | — | — |')
    for c in conditional:
        keys = ', '.join(c['metric_keys']) or '—'
        lines.append(f'| {c["claim_id"]} | {c["topic"]} | {c["statement"]} | {c.get("condition_scope") or "待补边界"} | {keys} |')

    lines += [
        '',
        '## 四、隔离区：不可进入主声明的观察与未复现项',
        '',
        '> 以下条目**严禁写入 Abstract、Contributions 或 Main Results**，仅可在 Limitations / Future Work 中显式标明“初步观察”或待补复现后再升格。',
        '',
    ]
    if not preliminary and not unverified_confirmed:
        lines.append('- （无）')
    for c in unverified_confirmed:
        lines.append(f'- [未复现 confirmed] {c["claim_id"]}：{c["statement"]}')
    for c in preliminary:
        lines.append(f'- [preliminary] {c["claim_id"]}：{c["statement"]}')

    lines += [
        '',
        '## 五、负结果与边界分析素材（`refuted` / `negatives`）',
        '',
    ]
    if not refuted and not negatives:
        lines.append('- （暂无；立项前请确认没有遗漏负结果）')
    for c in refuted:
        lines.append(f'- [refuted] {c["claim_id"]}：{c["statement"]}')
    for n in negatives:
        lines.append(f'- [negative] {n["neg_id"]}｜{n["title"]}（失效条件：{n["failure_condition"]}）')

    lines += [
        '',
        '## 六、需用户一次拍板的 6 项立项配置',
        '',
        '1. **论文定位与目标刊物/会议**及页数预算（写入 `overleaf` 模块 `page_budget`）；',
        '2. **输出语种与拼写规范**（英文美式/英式，或中文学术稿）；',
        f'3. **主声明结论清单**：从第二节挑选最终纳入主声明的 `confirmed` 编号（当前候选：{", ".join(c["claim_id"] for c in confirmed) or "无"}）；',
        '4. **排版模板与交付物**：目标刊物官方 LaTeX 模板来源（版权归出版商的 `.cls` 须经用户同意放入 `vendor/`）、是否需要同步出 Word；',
        f'5. **参考文献核实关（Bib-Verify）**：离线起草统一用 `\\cite{{UNVERIFIED:...}}`，定稿前由 `{bib_cfg.get("executor", "coordinator")}`（可改为 `independent_verifier` 或 `owner_local_bib`）做一次只读联网元数据核对（来源：{", ".join(bib_cfg.get("allowed_sources") or [])}）；',
        f'6. **模型分工与审稿层**：由项目指定构思、起草、修订及独立核查模型，起草与自审必须跨模型家族。外部审稿钩子 enabled={ext_cfg.get("enabled", False)}，仅在获得明确批准及审查通过后使用。',
        '',
    ]

    text = '\n'.join(lines)
    pc.write_text_atomic(out_path, text)
    return {'out': Path(out_path).as_posix(), 'readiness': readiness}


def approve_proposal(db_path, out_path, *, main_claims, conditional_claims=(), venue='', lang='en',
                     page_budget=8, decision_id='', bib_executor='coordinator', require_repro=True,
                     proposal_path=''):
    """校验用户拍板的结论清单全部合法（主声明仅允许已复现 confirmed），落盘 paper/APPROVED.json。"""
    main_ids = [x.strip() for x in (main_claims or []) if x.strip()]
    cond_ids = [x.strip() for x in (conditional_claims or []) if x.strip()]
    if not main_ids:
        raise ValueError('APPROVE_REFUSED: 必须至少批准 1 条 confirmed 主结论（--claims）')

    claims_by_id = {c['claim_id']: c for c in pc.fetch_claims(db_path)}
    errors = []
    for cid in main_ids:
        c = claims_by_id.get(cid)
        if c is None:
            errors.append(f'{cid} 不在结果库 claims 表中')
            continue
        if str(c.get('superseded_by') or '').strip():
            errors.append(f'{cid} 已被 {c["superseded_by"]} 替代，不得进入主声明')
            continue
        if c['status'] != 'confirmed':
            errors.append(f'{cid} 状态为 {c["status"]}，主声明只允许 confirmed（成立）结论')
            continue
        if require_repro and not c['repro_verified']:
            errors.append(f'{cid} 尚未通过独立复现关卡（repro_verified=0），不得进入主声明')

    for cid in cond_ids:
        c = claims_by_id.get(cid)
        if c is None:
            errors.append(f'附条件结论 {cid} 不在结果库 claims 表中')
        elif c['status'] != 'conditional':
            errors.append(f'附条件结论 {cid} 实际状态为 {c["status"]}，不是 conditional')

    if errors:
        raise ValueError('APPROVE_REFUSED: ' + '；'.join(errors))

    payload = {
        'approved': True,
        'approved_at': pc.utc_now(),
        'decision_id': str(decision_id or '').strip(),
        'proposal_path': str(proposal_path or '').strip(),
        'db_path': Path(db_path).as_posix(),
        'venue': str(venue or '').strip(),
        'lang': str(lang or 'en').strip(),
        'page_budget': int(page_budget),
        'bib_verify_executor': str(bib_executor or 'coordinator').strip(),
        'approved_main_claims': list(dict.fromkeys(main_ids)),
        'approved_conditional_claims': list(dict.fromkeys(cond_ids)),
        'require_repro_verified': bool(require_repro),
    }
    pc.write_json_atomic(out_path, payload)
    return payload


def validate_outline(outline_path, db_path, *, figure_plan_path=None, approved_path=None, require_repro=True):
    """校验阶段 2（outline.json）与阶段 3/4（figure_plan.json）的结论边界与数源绑定。"""
    op = Path(outline_path)
    if not op.is_file():
        return {'passed': False, 'errors': [f'大纲文件不存在：{op.as_posix()}'], 'warnings': []}
    outline = json.loads(op.read_text(encoding='utf-8-sig'))
    claims_by_id = {c['claim_id']: c for c in pc.fetch_claims(db_path)}

    approved_main = None
    if approved_path and Path(approved_path).is_file():
        app = json.loads(Path(approved_path).read_text(encoding='utf-8-sig'))
        if not app.get('approved'):
            return {'passed': False, 'errors': ['APPROVED.json 未处于已批准状态'], 'warnings': []}
        approved_main = set(app.get('approved_main_claims') or [])

    errors, warnings = [], []

    def _check_main_claim(cid, where):
        c = claims_by_id.get(cid)
        if c is None:
            errors.append(f'{where}: 引用了不存在的结论 {cid}')
            return
        if str(c.get('superseded_by') or '').strip():
            errors.append(f'{where}: 结论 {cid} 已被 {c["superseded_by"]} 替代')
            return
        if c['status'] != 'confirmed':
            errors.append(f'{where}: 主声明引用了非 confirmed 结论 {cid}（状态={c["status"]}）')
            return
        if require_repro and not c['repro_verified']:
            errors.append(f'{where}: 主声明结论 {cid} 未通过独立复现（repro_verified=0）')
            return
        if approved_main is not None and cid not in approved_main:
            errors.append(f'{where}: 结论 {cid} 未列入 APPROVED.json 的已批准主声明清单')

    for cid in outline.get('main_claims') or []:
        _check_main_claim(str(cid), 'outline.main_claims')
    for cid in outline.get('abstract_claims') or []:
        _check_main_claim(str(cid), 'outline.abstract_claims')
    for idx, contrib in enumerate(outline.get('contributions') or [], 1):
        cids = contrib.get('claim_ids') if isinstance(contrib, dict) else []
        if not cids:
            warnings.append(f'outline.contributions[{idx}] 未绑定 claim_ids')
        for cid in cids:
            _check_main_claim(str(cid), f'outline.contributions[{idx}]')

    for sec in outline.get('sections') or []:
        if not isinstance(sec, dict):
            continue
        sec_id = str(sec.get('id') or sec.get('title') or 'section')
        role = str(sec.get('role') or 'main').strip().lower()
        for cid in sec.get('claim_ids') or []:
            if role in MAIN_SECTION_ROLES:
                _check_main_claim(str(cid), f'outline.sections[{sec_id}]')
            else:
                if str(cid) not in claims_by_id:
                    errors.append(f'outline.sections[{sec_id}]: 引用了不存在的结论 {cid}')

    if figure_plan_path:
        fp = Path(figure_plan_path)
        if not fp.is_file():
            errors.append(f'图表规划文件不存在：{fp.as_posix()}')
        else:
            fplan = json.loads(fp.read_text(encoding='utf-8-sig'))
            items = fplan.get('items') if isinstance(fplan, dict) else fplan
            if not isinstance(items, list):
                errors.append('figure_plan.json 须为数组或含 items 数组的对象')
            else:
                seen_ids = set()
                for idx, it in enumerate(items, 1):
                    fid = str(it.get('fig_id') or '').strip()
                    if not fid:
                        errors.append(f'figure_plan[{idx}] 缺少 fig_id')
                        continue
                    if fid in seen_ids:
                        errors.append(f'figure_plan 重复 fig_id：{fid}')
                    seen_ids.add(fid)
                    ds = it.get('data_source')
                    if not isinstance(ds, dict) or not (ds.get('release_keys') or ds.get('sqlite_query') or ds.get('query')):
                        errors.append(f'figure_plan[{fid}] 缺少明确数源绑定（data_source 须含 release_keys 或 sqlite_query）')
                    if not str(it.get('output_path') or '').strip():
                        errors.append(f'figure_plan[{fid}] 缺少 output_path')
                    for cid in it.get('claim_ids') or []:
                        if str(cid) not in claims_by_id:
                            errors.append(f'figure_plan[{fid}] 引用了不存在的结论 {cid}')

    return {'passed': not errors, 'errors': errors, 'warnings': warnings}


def main(argv=None):
    pc.configure_stdio()
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else pc.find_project_root()
    cfg = pc.load_paper_config(project_root)

    ap = argparse.ArgumentParser(description='paper 模块：立项门禁、建议包、批准凭证与大纲校验')
    ap.add_argument('--project-root', help='指定项目根目录')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_chk = sub.add_parser('check', help='检查是否满足转写论文成熟度门槛')
    p_chk.add_argument('--db', default=cfg['results_db'])
    p_chk.add_argument('--min-confirmed', type=int, default=int(cfg['min_confirmed_claims']))
    p_chk.add_argument('--min-retro-rounds', type=int, default=int(cfg['min_retro_rounds']))
    p_chk.add_argument('--no-repro-check', action='store_true')
    p_chk.add_argument('--out', help='可选输出 JSON 路径（如 paper/readiness.json）')

    p_prop = sub.add_parser('propose', help='生成论文立项建议包 paper/PROPOSAL.md')
    p_prop.add_argument('--db', default=cfg['results_db'])
    p_prop.add_argument('--outline', default='auto/总纲.md')
    p_prop.add_argument('--out', default=f'{cfg["paper_dir"]}/PROPOSAL.md')
    p_prop.add_argument('--min-confirmed', type=int, default=int(cfg['min_confirmed_claims']))
    p_prop.add_argument('--min-retro-rounds', type=int, default=int(cfg['min_retro_rounds']))
    p_prop.add_argument('--no-repro-check', action='store_true')

    p_app = sub.add_parser('approve', help='记录用户立项拍板并生成 paper/APPROVED.json')
    p_app.add_argument('--db', default=cfg['results_db'])
    p_app.add_argument('--claims', required=True, help='逗号分隔的 confirmed 主结论编号，如 A1,A2,A3')
    p_app.add_argument('--conditional', default='', help='逗号分隔的附条件结论编号（可选）')
    p_app.add_argument('--venue', default='', help='目标刊物/会议')
    p_app.add_argument('--lang', default='en', choices=['en', 'zh'])
    p_app.add_argument('--page-budget', type=int, default=8)
    p_app.add_argument('--decision-id', default='', help='对应 kb.py decide 决定编号 d-...')
    p_app.add_argument('--bib-executor', default=str((cfg.get('bib_verify') or {}).get('executor', 'coordinator')))
    p_app.add_argument('--proposal', default=f'{cfg["paper_dir"]}/PROPOSAL.md')
    p_app.add_argument('--no-repro-check', action='store_true')
    p_app.add_argument('--out', default=f'{cfg["paper_dir"]}/APPROVED.json')

    p_val = sub.add_parser('validate-outline', help='校验大纲与图表规划的结论准入及数源绑定')
    p_val.add_argument('--outline', default=f'{cfg["paper_dir"]}/outline.json')
    p_val.add_argument('--figure-plan')
    p_val.add_argument('--db', default=cfg['results_db'])
    p_val.add_argument('--approved')
    p_val.add_argument('--no-repro-check', action='store_true')

    a = ap.parse_args(argv)
    try:
        if a.cmd == 'check':
            db_p = pc.resolve_path(project_root, a.db)
            req_rep = (not a.no_repro_check) and bool(cfg.get('require_repro_verified', True))
            res = check_readiness(db_p, min_confirmed=a.min_confirmed, min_retro_rounds=a.min_retro_rounds, require_repro=req_rep)
            if a.out:
                pc.write_json_atomic(pc.resolve_path(project_root, a.out), res)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['ready'] else 2

        if a.cmd == 'propose':
            db_p = pc.resolve_path(project_root, a.db)
            out_p = pc.resolve_path(project_root, a.out)
            ol_p = pc.resolve_path(project_root, a.outline) if a.outline else None
            req_rep = (not a.no_repro_check) and bool(cfg.get('require_repro_verified', True))
            res = generate_proposal(db_p, out_p, outline_path=ol_p, cfg=cfg,
                                    min_confirmed=a.min_confirmed, min_retro_rounds=a.min_retro_rounds, require_repro=req_rep)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if a.cmd == 'approve':
            db_p = pc.resolve_path(project_root, a.db)
            out_p = pc.resolve_path(project_root, a.out)
            req_rep = (not a.no_repro_check) and bool(cfg.get('require_repro_verified', True))
            res = approve_proposal(
                db_p, out_p,
                main_claims=a.claims.split(','),
                conditional_claims=a.conditional.split(',') if a.conditional else [],
                venue=a.venue, lang=a.lang, page_budget=a.page_budget,
                decision_id=a.decision_id, bib_executor=a.bib_executor,
                require_repro=req_rep, proposal_path=a.proposal,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if a.cmd == 'validate-outline':
            req_rep = (not a.no_repro_check) and bool(cfg.get('require_repro_verified', True))
            res = validate_outline(
                pc.resolve_path(project_root, a.outline),
                pc.resolve_path(project_root, a.db),
                figure_plan_path=pc.resolve_path(project_root, a.figure_plan) if a.figure_plan else None,
                approved_path=pc.resolve_path(project_root, a.approved) if a.approved else None,
                require_repro=req_rep,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['passed'] else 1
    except (ValueError, OSError) as exc:
        sys.stderr.write(f'PAPER_GATE_ERROR: {exc}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
