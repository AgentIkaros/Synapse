"""外部审稿钩子、审稿意见三路分流、B 类缺实验回流 autoloop 假设池与成稿打包（纯 Python 标准库，零网络请求）。

设计原则（遵循 D2 与补实验回流约束）：
- 外部审稿钩子（external_review_hook）缺省关闭（enabled=false）；仅当项目显式启用、层 A 全绿且
  用户明确说出触发词（默认“审稿”）时才生成标准钩子请求 JSON；模板本身绝不含外部无许可证审稿资产。
- 审稿意见按 A（文字/结构/澄清）、B（缺实验/消融/对照）、C（核心主张或范围分歧交用户裁决）三路分流，
  循环受 max_review_rounds（默认 3）硬上限约束。
- B 类缺实验意见通过 push-back 写入 autoloop 假设池（origin="reviewer_major"），自动获得最高调度优先级。

子命令：
  review_bridge.py external-review-hook --audit <audit.json> --pdf <draft.pdf> [--owner-trigger "<原话>"] [--out <hook.json>]
  review_bridge.py triage --review-md <review.md> --round r1 [--out paper/reviews/r1/tasks.json] [--max-rounds 3]
  review_bridge.py push-back --tasks paper/reviews/r1/tasks.json --pool auto/hypotheses.jsonl [--db auto/results.sqlite]
  review_bridge.py pack --ver v1.0 --audit <audit.json> --latex-dir paper/latex [--pdf <draft.pdf>] [--out-dir paper/deliverables/v1.0]
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import paper_bind  # noqa: E402
import paper_common as pc  # noqa: E402

ROUND_NUM_RE = re.compile(r'(\d+)')
ITEM_TAG_RE = re.compile(r'^\s*(?:[-*]|\d+[.)]|#{2,4})\s*\[([ABCabc])(?:\s*[-/：:]\s*([^\]]+))?\]\s*(.+?)\s*$')
SECTION_CAT_RE = re.compile(r'^#{1,4}\s*(?:.*?)\b([ABC])\s*类|^#{1,4}\s*Category\s+([ABC])\b', re.I)
BULLET_RE = re.compile(r'^\s*(?:[-*]|\d+[.)])\s+(.+?)\s*$')

B_KEYWORDS = (
    '补实验', '补充实验', '缺实验', '消融', '对照实验', '额外实验', '压力测试', '重跑', '统计检验',
    'ablation', 'additional experiment', 'missing experiment', 're-run', 'control experiment', 'baseline comparison',
)
C_KEYWORDS = (
    '删除核心', '撤回主张', '核心主张', '研究范围', '分歧', '过度声明', '范围变更',
    'core claim', 'retract', 'scope change', 'out of scope', 'fundamental disagreement',
)

LATEX_SKIP_SUFFIXES = {'.aux', '.log', '.out', '.toc', '.fls', '.fdb_latexmk', '.synctex', '.gz', '.bbl', '.blg', '.nav', '.snm', '.pyc'}


def check_external_review_hook(project_root, audit_path, pdf_path, *, owner_trigger='', out_path=None):
    """三道硬门控评估外部审稿钩子：缺省关闭；仅开启 + 层 A 全绿 + 用户显式说“审稿”时才放行。"""
    project_root = Path(project_root).resolve()
    cfg = pc.load_paper_config(project_root)
    hook_cfg = cfg.get('external_review_hook') or {}

    enabled = bool(hook_cfg.get('enabled', False))
    provider = str(hook_cfg.get('provider') or 'none').strip()
    req_owner = bool(hook_cfg.get('require_owner_trigger', True))
    keyword = str(hook_cfg.get('trigger_keyword') or '审稿').strip() or '审稿'
    req_layer_a = bool(hook_cfg.get('require_layer_a_pass', True))

    pdf_p = pc.resolve_path(project_root, pdf_path)
    audit_p = pc.resolve_path(project_root, audit_path)

    base = {
        'checked_at': pc.utc_now(),
        'enabled': enabled,
        'provider': provider,
        'require_owner_trigger': req_owner,
        'trigger_keyword': keyword,
        'pdf_path': pdf_p.as_posix(),
        'audit_path': audit_p.as_posix(),
        'triggered': False,
    }

    if not enabled or provider.lower() in ('', 'none', 'disabled'):
        res = dict(
            base,
            status='DISABLED',
            reason='外部审稿钩子缺省关闭（external_review_hook.enabled=false 或 provider=none）',
            next_step='继续使用模板内置层 A 体检与跨模型对抗自审；如需接入外部审稿能力，须由用户在项目本地 project.json 显式开启',
        )
        if out_path:
            pc.write_json_atomic(out_path, res)
        return res

    if req_layer_a:
        if not audit_p.is_file():
            res = dict(base, status='LAYER_A_MISSING', reason=f'缺少层 A 体检报告：{audit_p.as_posix()}')
            if out_path:
                pc.write_json_atomic(out_path, res)
            return res
        audit_obj = json.loads(audit_p.read_text(encoding='utf-8-sig'))
        if not audit_obj.get('passed'):
            res = dict(
                base,
                status='LAYER_A_NOT_PASSED',
                reason='层 A 机械体检未全绿，禁止触发外部审稿',
                failed_checks=audit_obj.get('failed_checks') or [],
            )
            if out_path:
                pc.write_json_atomic(out_path, res)
            return res

    if not pdf_p.is_file():
        res = dict(base, status='PDF_MISSING', reason=f'待审稿件文件不存在：{pdf_p.as_posix()}')
        if out_path:
            pc.write_json_atomic(out_path, res)
        return res

    trig_text = str(owner_trigger or '').strip()
    if req_owner and (not trig_text or keyword not in trig_text):
        res = dict(
            base,
            status='AWAITING_OWNER_TRIGGER',
            reason=f'等待用户明确发出“{keyword}”指令后方可触发外部审稿钩子',
            owner_prompt=f'层 A 体检已全绿，稿件路径：{pdf_p.as_posix()}。是否启动外部审稿（{provider}）？请明确回复包含“{keyword}”的指令并确认目标刊物与语种。',
        )
        if out_path:
            pc.write_json_atomic(out_path, res)
        return res

    res = dict(
        base,
        triggered=True,
        status='READY_FOR_EXTERNAL_PROVIDER',
        owner_trigger=trig_text,
        compliance_note='仅将待审稿件路径提交外部审稿能力，严禁将任何外部无许可证审稿资产复制进本项目仓库或成稿交付包',
    )
    if out_path:
        pc.write_json_atomic(out_path, res)
    return res


def _parse_round_number(round_name):
    m = ROUND_NUM_RE.search(str(round_name or ''))
    return int(m.group(1)) if m else 1


def _infer_category(text, default_cat='A'):
    low = text.lower()
    if any(k in low for k in B_KEYWORDS):
        return 'B'
    if any(k in low for k in C_KEYWORDS):
        return 'C'
    return default_cat


def triage_review(review_md_path, round_name, out_path, *, max_rounds=3):
    """解析审稿意见 Markdown，按 A/B/C 三路结构化分流，受 max_rounds 硬上限约束。"""
    rnum = _parse_round_number(round_name)
    if rnum > int(max_rounds):
        payload = {
            'round': str(round_name),
            'round_number': rnum,
            'max_review_rounds': int(max_rounds),
            'status': 'MAX_ROUNDS_REACHED',
            'stopped_by_round_cap': True,
            'tasks': [],
            'message': f'已超过审稿-修订循环硬上限（当前第 {rnum} 轮 > 上限 {max_rounds} 轮），停止自动修订并交用户裁决未解分歧',
        }
        pc.write_json_atomic(out_path, payload)
        return payload

    p = Path(review_md_path)
    if not p.is_file():
        raise FileNotFoundError(f'审稿意见文件不存在：{p.as_posix()}')

    text = p.read_text(encoding='utf-8-sig', errors='replace')
    tasks = []
    cur_section_cat = None
    seq = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        ms = SECTION_CAT_RE.search(line)
        if ms:
            cur_section_cat = (ms.group(1) or ms.group(2)).upper()
            continue

        mt = ITEM_TAG_RE.match(raw_line)
        if mt:
            cat = mt.group(1).upper()
            sev = (mt.group(2) or ('major' if cat in ('B', 'C') else 'minor')).strip()
            body = mt.group(3).strip()
        else:
            mb = BULLET_RE.match(raw_line)
            if not mb:
                continue
            body = mb.group(1).strip()
            cat = cur_section_cat or _infer_category(body, default_cat='A')
            sev = 'major' if cat in ('B', 'C') else 'minor'

        seq += 1
        tid = f'R{rnum}-{seq:02d}'
        scope_m = re.search(r'(?:scope|写入集|目录)\s*[:：]\s*([A-Za-z0-9_./,-]+)', body, re.I)
        write_scope = [s.strip() for s in scope_m.group(1).split(',') if s.strip()] if scope_m else []
        tasks.append({
            'task_id': tid,
            'category': cat,
            'severity': sev,
            'summary': body,
            'falsifiable_claim': f'验证并响应审稿意见 {tid}：{body[:120]}',
            'suggested_write_scope': write_scope,
            'status': 'need_owner' if cat == 'C' else 'open',
            'pushed_hyp_id': None,
        })

    counts = {k: sum(1 for t in tasks if t['category'] == k) for k in ('A', 'B', 'C')}
    payload = {
        'round': str(round_name),
        'round_number': rnum,
        'max_review_rounds': int(max_rounds),
        'source_review': p.as_posix(),
        'triaged_at': pc.utc_now(),
        'status': 'TRIAGED',
        'stopped_by_round_cap': False,
        'counts': counts,
        'tasks': tasks,
    }
    pc.write_json_atomic(out_path, payload)
    return payload


def _load_autoloop_module(project_root, mod_name, autoloop_dir=None):
    base = Path(autoloop_dir).resolve() if autoloop_dir else (Path(project_root).resolve() / 'ops' / 'autoloop')
    mod_file = base / f'{mod_name}.py'
    if not mod_file.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f'_paper_autoloop_{mod_name}', str(mod_file))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fallback_add_hypothesis(pool_path, payload):
    """未定位到 autoloop/hyp_pool.py 时的同构 JSONL 追加实现（与 hyp_pool.py schema 一致）。"""
    p = Path(pool_path)
    items = []
    if p.is_file():
        for ln in p.read_text(encoding='utf-8-sig').splitlines():
            if ln.strip():
                items.append(json.loads(ln))
    mx = 0
    for it in items:
        m = re.fullmatch(r'H-(\d+)', str(it.get('hyp_id') or ''))
        if m:
            mx = max(mx, int(m.group(1)))
    now = pc.utc_now()
    rec = {
        'hyp_id': f'H-{mx + 1:03d}',
        'origin': payload.get('origin') or 'reviewer_major',
        'title': payload['title'],
        'falsifiable_claim': payload['falsifiable_claim'],
        'priority': payload.get('priority') or {
            'info_gain': 5.0, 'feasibility': 4.0, 'unblocks_downstream': 3.0,
            'cost_penalty': 1.0, 'score': 9.0, 'elo': 1500.0,
        },
        'depends_on': list(payload.get('depends_on') or []),
        'blocked_reason': '',
        'write_scope': list(payload.get('write_scope') or []),
        'status': 'queued',
        'branch_runs': [],
        'claim_ids': [],
        'repro_verified': False,
        'created_at': now,
        'updated_at': now,
    }
    items.append(rec)
    pc.write_text_atomic(p, '\n'.join(json.dumps(x, ensure_ascii=False) for x in items) + '\n')
    return rec


def push_back_to_pool(project_root, tasks_path, pool_path, *, db_path=None, autoloop_dir=None):
    """把 tasks.json 中的 B 类（缺实验）意见幂等回流写入 autoloop 假设池（origin=reviewer_major）。"""
    tp = Path(tasks_path)
    if not tp.is_file():
        raise FileNotFoundError(f'分流任务表不存在：{tp.as_posix()}')
    data = json.loads(tp.read_text(encoding='utf-8-sig'))
    tasks = data.get('tasks') or []

    hp_mod = _load_autoloop_module(project_root, 'hyp_pool', autoloop_dir=autoloop_dir)
    rdb_mod = _load_autoloop_module(project_root, 'results_db', autoloop_dir=autoloop_dir)

    pushed = []
    skipped = []
    for t in tasks:
        if str(t.get('category') or '').upper() != 'B':
            continue
        if t.get('pushed_hyp_id'):
            skipped.append({'task_id': t['task_id'], 'hyp_id': t['pushed_hyp_id']})
            continue
        payload = {
            'origin': 'reviewer_major',
            'title': f'[{t["task_id"]}] 审稿补实验：{str(t.get("summary") or "")[:64]}',
            'falsifiable_claim': str(t.get('falsifiable_claim') or t.get('summary') or ''),
            'status': 'queued',
            'write_scope': list(t.get('suggested_write_scope') or []),
            'priority': {
                'info_gain': 5.0,
                'feasibility': 4.0,
                'unblocks_downstream': 3.0,
                'cost_penalty': 1.0,
                'score': 9.0,
            },
        }
        rec = hp_mod.add_hypothesis(pool_path, payload) if hp_mod else _fallback_add_hypothesis(pool_path, payload)
        t['pushed_hyp_id'] = rec['hyp_id']
        t['status'] = 'pushed_to_autoloop'
        pushed.append({'task_id': t['task_id'], 'hyp_id': rec['hyp_id'], 'origin': rec['origin']})

    pc.write_json_atomic(tp, data)

    db_synced = False
    if db_path and Path(db_path).is_file() and rdb_mod:
        rdb_mod.sync_hypotheses(db_path, pool_path)
        db_synced = True

    return {
        'pool_path': Path(pool_path).as_posix(),
        'pushed_count': len(pushed),
        'pushed': pushed,
        'skipped_already_pushed': skipped,
        'db_synced': db_synced,
    }


def _collect_responses(reviews_dir, out_md):
    rdir = Path(reviews_dir) if reviews_dir else None
    parts = ['# 审稿意见逐条回复汇总（Response to Reviewers）', '']
    found = []
    if rdir and rdir.is_dir():
        for f in sorted(rdir.rglob('response*.md')):
            found.append(f)
            parts.append(f'## 来源：`{f.relative_to(rdir).as_posix()}`')
            parts.append('')
            parts.append(f.read_text(encoding='utf-8-sig', errors='replace').strip())
            parts.append('')
    if not found:
        parts.append('（尚无修订回复文件；若为初版交付包，待首轮审稿后补充。）')
    pc.write_text_atomic(out_md, '\n'.join(parts).rstrip() + '\n')
    return len(found)


def pack_deliverable(project_root, ver, audit_path, latex_dir, out_dir, *, pdf_path=None,
                     release_dir=None, db_path=None, bib_verified_path=None, reviews_dir=None):
    """生成阶段 9 成稿交付包（强制要求层 A 体检全绿，永不自动投稿或 git push）。"""
    project_root = Path(project_root).resolve()
    audit_p = pc.resolve_path(project_root, audit_path)
    if not audit_p.is_file():
        raise ValueError(f'PACK_REFUSED: 缺少层 A 体检报告 {audit_p.as_posix()}')
    audit_obj = json.loads(audit_p.read_text(encoding='utf-8-sig'))
    if not audit_obj.get('passed'):
        raise ValueError(f'PACK_REFUSED: 层 A 体检未通过（失败项：{audit_obj.get("failed_checks")}），禁止打包')

    latex_p = pc.resolve_path(project_root, latex_dir)
    if not latex_p.is_dir():
        raise ValueError(f'PACK_REFUSED: LaTeX 目录不存在 {latex_p.as_posix()}')

    out_p = pc.resolve_path(project_root, out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    artifacts = {}

    # 1) latex_source.zip（纯净源码包）
    zip_p = out_p / 'latex_source.zip'
    zipped = 0
    with zipfile.ZipFile(zip_p, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(latex_p.rglob('*')):
            if not f.is_file():
                continue
            if '__pycache__' in f.parts or f.suffix.lower() in LATEX_SKIP_SUFFIXES:
                continue
            rel = f.relative_to(latex_p).as_posix()
            zf.write(f, arcname=rel)
            zipped += 1
    artifacts['latex_source.zip'] = {'sha256': pc.file_sha256(zip_p), 'files': zipped}

    # 2) manuscript.pdf（若已编译存在）
    if pdf_path:
        pdf_src = pc.resolve_path(project_root, pdf_path)
        if pdf_src.is_file():
            pdf_dst = out_p / 'manuscript.pdf'
            shutil.copy2(pdf_src, pdf_dst)
            artifacts['manuscript.pdf'] = {'sha256': pc.file_sha256(pdf_dst)}

    # 3) release_<Rxx>/ 快照
    rid, _ = paper_bind.load_release_values(project_root, release_dir=release_dir)
    rdir = paper_bind._release_dir(project_root, release_dir)
    if rid and (rdir / rid).is_dir():
        rel_dst = out_p / f'release_{rid}'
        rel_dst.mkdir(parents=True, exist_ok=True)
        for fn in ('values.json', 'manifest.json', 'retired.json'):
            src = rdir / rid / fn
            if src.is_file():
                shutil.copy2(src, rel_dst / fn)
                artifacts[f'release_{rid}/{fn}'] = {'sha256': pc.file_sha256(rel_dst / fn)}

    # 4) 自动核对表
    chk_p = out_p / '核对表_自动生成.md'
    db_p = pc.resolve_path(project_root, db_path) if db_path else pc.resolve_path(project_root, pc.load_paper_config(project_root)['results_db'])
    bib_v = pc.resolve_path(project_root, bib_verified_path) if bib_verified_path else None
    paper_bind.generate_checklist(db_p, latex_p, chk_p, project_root=project_root, release_id=rid, release_dir=release_dir, bib_verified_path=bib_v)
    artifacts['核对表_自动生成.md'] = {'sha256': pc.file_sha256(chk_p)}

    # 5) 审稿回复汇总
    resp_p = out_p / 'response_to_reviewers.md'
    resp_n = _collect_responses(pc.resolve_path(project_root, reviews_dir) if reviews_dir else None, resp_p)
    artifacts['response_to_reviewers.md'] = {'sha256': pc.file_sha256(resp_p), 'merged_files': resp_n}

    # 6) MANIFEST.json
    manifest = {
        'version': str(ver),
        'packed_at': pc.utc_now(),
        'release_id': rid,
        'audit_round': audit_obj.get('round'),
        'audit_passed': True,
        'auto_submit': False,
        'auto_git_push': False,
        'owner_confirmation_required': True,
        'artifacts': artifacts,
    }
    pc.write_json_atomic(out_p / 'MANIFEST.json', manifest)
    return {'out_dir': pc.rel_posix(project_root, out_p), 'manifest': manifest}


def main(argv=None):
    pc.configure_stdio()
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else pc.find_project_root()
    cfg = pc.load_paper_config(project_root)

    ap = argparse.ArgumentParser(description='paper 模块：外部审稿钩子、意见分流、补实验回流与成稿打包')
    ap.add_argument('--project-root', help='指定项目根目录')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_ext = sub.add_parser('external-review-hook', help='检查外部审稿钩子门控（缺省关闭，仅显式触发才开）')
    p_ext.add_argument('--audit', required=True)
    p_ext.add_argument('--pdf', required=True)
    p_ext.add_argument('--owner-trigger', default='', help='用户明确要求审稿的原话')
    p_ext.add_argument('--out')

    p_tri = sub.add_parser('triage', help='将审稿意见按 A/B/C 三路结构化分流')
    p_tri.add_argument('--review-md', required=True)
    p_tri.add_argument('--round', dest='round_name', default='r1')
    p_tri.add_argument('--max-rounds', type=int, default=int(cfg.get('max_review_rounds', 3)))
    p_tri.add_argument('--out', required=True)

    p_pb = sub.add_parser('push-back', help='将 B 类缺实验审稿任务回流到 autoloop 假设池')
    p_pb.add_argument('--tasks', required=True)
    p_pb.add_argument('--pool', default=cfg['hypotheses_pool'])
    p_pb.add_argument('--db', default=cfg['results_db'])
    p_pb.add_argument('--autoloop-dir')

    p_pk = sub.add_parser('pack', help='生成成稿交付包（仅限层 A 全绿，永不自动投稿）')
    p_pk.add_argument('--ver', required=True)
    p_pk.add_argument('--audit', required=True)
    p_pk.add_argument('--latex-dir', default=cfg['latex_dir'])
    p_pk.add_argument('--pdf')
    p_pk.add_argument('--release-dir')
    p_pk.add_argument('--db', default=cfg['results_db'])
    p_pk.add_argument('--bib-verified', default=f'{cfg["paper_dir"]}/bib_verified.csv')
    p_pk.add_argument('--reviews-dir', default=cfg['reviews_dir'])
    p_pk.add_argument('--out-dir')

    a = ap.parse_args(argv)
    try:
        if a.cmd == 'external-review-hook':
            out_p = pc.resolve_path(project_root, a.out) if a.out else None
            res = check_external_review_hook(project_root, a.audit, a.pdf, owner_trigger=a.owner_trigger, out_path=out_p)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['triggered'] else 2

        if a.cmd == 'triage':
            res = triage_review(
                pc.resolve_path(project_root, a.review_md),
                a.round_name,
                pc.resolve_path(project_root, a.out),
                max_rounds=a.max_rounds,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 2 if res.get('stopped_by_round_cap') else 0

        if a.cmd == 'push-back':
            res = push_back_to_pool(
                project_root,
                pc.resolve_path(project_root, a.tasks),
                pc.resolve_path(project_root, a.pool),
                db_path=pc.resolve_path(project_root, a.db) if a.db else None,
                autoloop_dir=a.autoloop_dir,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if a.cmd == 'pack':
            out_d = a.out_dir or f'{cfg["deliverables_dir"]}/{a.ver}'
            res = pack_deliverable(
                project_root,
                a.ver,
                a.audit,
                a.latex_dir,
                out_d,
                pdf_path=a.pdf,
                release_dir=a.release_dir,
                db_path=a.db,
                bib_verified_path=a.bib_verified,
                reviews_dir=a.reviews_dir,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except (ValueError, OSError, RuntimeError) as exc:
        sys.stderr.write(f'REVIEW_BRIDGE_ERROR: {exc}\n')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
