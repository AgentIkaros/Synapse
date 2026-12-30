"""假设池管理与受控并行选批（auto/hypotheses.jsonl，纯 Python 标准库）。

支持：
- 维护可证伪假设的生命周期（proposed/queued/running/preliminary/confirmed/refuted/blocked/parked）；
- 按来源（含审稿回流 reviewer_major 优先级加成 +3.0）、综合评分、Elo 成对排名与创建时间排序；
- 依赖与外部条件门控（未满足依赖的假设不会进入可执行批）；
- 写入作用域冲突检测（write_scope 有交集时自动退化，保证并行分支互不制造代码合并冲突）。

v3 增量（向后兼容）：
- 可选字段 direction_id / search_refs / lesson_refs / pitfall_warnings / lesson_delta / resource_hint；
  旧记录缺省补默认值，direction_id 可由 hyp_id（H-D1-01）或标题前缀 [D1] 推断；
- origin 增加 literature_search（中途检索派生）；
- pick 支持 --portfolio（方向权重与槽位配额）、--db（经验有界修正）与 --cpu-total（资源总和不超限）；
- park-direction 子命令批量冻结某方向未跑假设。
"""
import argparse
from datetime import datetime, timezone
import fnmatch
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

STATUSES = (
    'proposed',
    'queued',
    'running',
    'preliminary',
    'confirmed',
    'refuted',
    'blocked',
    'parked',
)
TERMINAL_STATUSES = {'confirmed', 'refuted', 'parked'}
ORIGINS = ('outline', 'supervisor', 'negative_followup', 'user_addon', 'reviewer_major', 'literature_search')
REVIEWER_MAJOR_BONUS = 3.0
DEFAULT_ELO = 1500.0
HARD_BRANCH_CAP = 3
DEFAULT_MAX_BRANCHES = 2
HYP_ID_RE = re.compile(r'H-(\d{3,}|[A-Z]+\d*(-[A-Z]?\d+)+)')
DIR_RE = re.compile(r'^H-(D\d+)-')
DIR_TITLE_RE = re.compile(r'^\s*\[(D\d+)\]')
DEFAULT_RESOURCE_HINT = {'cpu_procs': 3, 'gpu_vram_gb': 0, 'gpu_est_min': 0}
LESSON_DELTA_MIN, LESSON_DELTA_MAX = -2.0, 1.5


def infer_direction(hyp_id, title):
    m = DIR_RE.match(str(hyp_id or '')) or DIR_TITLE_RE.match(str(title or ''))
    return m.group(1) if m else ''


def _str_list(v):
    return list(dict.fromkeys(str(x).strip() for x in (v or []) if str(x).strip()))


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def normalize_scope(scopes):
    if scopes is None:
        return []
    if isinstance(scopes, str):
        scopes = [scopes]
    out = []
    for raw in scopes:
        s = str(raw or '').strip().replace('\\', '/')
        while s.startswith('./'):
            s = s[2:]
        s = s.rstrip('/')
        if s:
            out.append(s)
    return list(dict.fromkeys(out))


def calc_priority_score(prio):
    if not isinstance(prio, dict):
        return 0.0
    if prio.get('score') is not None:
        return round(float(prio['score']), 3)
    ig = float(prio.get('info_gain', 3))
    feas = float(prio.get('feasibility', 3))
    unb = float(prio.get('unblocks_downstream', 0))
    cost = float(prio.get('cost_penalty', 1))
    return round(ig * 1.0 + feas * 0.6 + unb * 0.8 - cost * 0.5, 3)


def normalize_record(item, next_seq=1):
    if not isinstance(item, dict):
        raise ValueError('假设条目必须是 JSON 对象')
    now = utc_now()
    hyp_id = str(item.get('hyp_id') or '').strip() or f'H-{next_seq:03d}'
    origin = str(item.get('origin') or 'outline').strip()
    if origin not in ORIGINS:
        raise ValueError(f'无效 origin {origin!r}，可选 {list(ORIGINS)}')
    status = str(item.get('status') or 'queued').strip()
    if status not in STATUSES:
        raise ValueError(f'无效 status {status!r}，可选 {list(STATUSES)}')
    title = str(item.get('title') or '').strip()
    claim = str(item.get('falsifiable_claim') or '').strip()
    if not title or not claim:
        raise ValueError('假设必须包含非空 title 与 falsifiable_claim')
    raw_prio = item.get('priority') if isinstance(item.get('priority'), dict) else {}
    prio = {
        'info_gain': float(raw_prio.get('info_gain', 3)),
        'feasibility': float(raw_prio.get('feasibility', 3)),
        'unblocks_downstream': float(raw_prio.get('unblocks_downstream', 0)),
        'cost_penalty': float(raw_prio.get('cost_penalty', 1)),
        'score': calc_priority_score(raw_prio),
        'elo': round(float(raw_prio.get('elo', DEFAULT_ELO)), 2),
    }
    depends_on = [str(x).strip() for x in (item.get('depends_on') or []) if str(x).strip()]
    return {
        'hyp_id': hyp_id,
        'origin': origin,
        'title': title,
        'falsifiable_claim': claim,
        'priority': prio,
        'depends_on': list(dict.fromkeys(depends_on)),
        'blocked_reason': str(item.get('blocked_reason') or '').strip(),
        'write_scope': normalize_scope(item.get('write_scope')),
        'status': status,
        'branch_runs': list(dict.fromkeys(str(x).strip() for x in (item.get('branch_runs') or []) if str(x).strip())),
        'claim_ids': list(dict.fromkeys(str(x).strip() for x in (item.get('claim_ids') or []) if str(x).strip())),
        'repro_verified': bool(item.get('repro_verified', False)),
        'direction_id': str(item.get('direction_id') or '').strip() or infer_direction(hyp_id, title),
        'search_refs': _str_list(item.get('search_refs')),
        'lesson_refs': _str_list(item.get('lesson_refs')),
        'pitfall_warnings': _str_list(item.get('pitfall_warnings')),
        'lesson_delta': round(min(LESSON_DELTA_MAX, max(LESSON_DELTA_MIN, float(item.get('lesson_delta') or 0.0))), 3),
        'resource_hint': {**DEFAULT_RESOURCE_HINT, **(item.get('resource_hint') if isinstance(item.get('resource_hint'), dict) else {})},
        'created_at': str(item.get('created_at') or now),
        'updated_at': str(item.get('updated_at') or now),
    }


def load_pool(pool_path):
    p = Path(pool_path)
    if not p.is_file():
        return []
    items = []
    for lineno, line in enumerate(p.read_text(encoding='utf-8-sig').splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except ValueError as exc:
            raise ValueError(f'{p.name}:{lineno} JSON 解析失败：{exc}') from exc
        items.append(normalize_record(obj, next_seq=len(items) + 1))
    return items


def save_pool(pool_path, items):
    p = Path(pool_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    lines = [json.dumps(x, ensure_ascii=False) for x in items]
    tmp.write_text(('\n'.join(lines) + '\n') if lines else '', encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def next_hyp_id(items):
    mx = 0
    for it in items:
        m = re.fullmatch(r'H-(\d+)', str(it.get('hyp_id') or ''))
        if m:
            mx = max(mx, int(m.group(1)))
    return f'H-{mx + 1:03d}'


def add_hypothesis(pool_path, payload):
    items = load_pool(pool_path)
    data = dict(payload)
    if not data.get('hyp_id'):
        data['hyp_id'] = next_hyp_id(items)
    rec = normalize_record(data, next_seq=len(items) + 1)
    if any(x['hyp_id'] == rec['hyp_id'] for x in items):
        raise ValueError(f'假设编号重复：{rec["hyp_id"]}')
    items.append(rec)
    save_pool(pool_path, items)
    return rec


def update_hypothesis(pool_path, hyp_id, *, status=None, blocked_reason=None, add_run=None,
                      add_claim=None, repro_verified=None, score=None, write_scope=None,
                      depends_on=None, direction_id=None):
    items = load_pool(pool_path)
    target = next((x for x in items if x['hyp_id'] == hyp_id), None)
    if target is None:
        raise ValueError(f'假设不存在：{hyp_id}')
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f'无效 status {status!r}，可选 {list(STATUSES)}')
        target['status'] = status
        if status != 'blocked' and blocked_reason is None:
            target['blocked_reason'] = ''
    if blocked_reason is not None:
        target['blocked_reason'] = str(blocked_reason).strip()
    if add_run:
        if add_run not in target['branch_runs']:
            target['branch_runs'].append(str(add_run).strip())
    if add_claim:
        if add_claim not in target['claim_ids']:
            target['claim_ids'].append(str(add_claim).strip())
    if repro_verified is not None:
        target['repro_verified'] = bool(repro_verified)
    if score is not None:
        target['priority']['score'] = round(float(score), 3)
    if write_scope is not None:
        target['write_scope'] = normalize_scope(write_scope)
    if depends_on is not None:
        target['depends_on'] = list(dict.fromkeys(str(x).strip() for x in depends_on if str(x).strip()))
    if direction_id is not None:
        target['direction_id'] = str(direction_id).strip()
    target['updated_at'] = utc_now()
    save_pool(pool_path, items)
    return target


def _path_overlap(a, b):
    if a in ('*', '**', '.') or b in ('*', '**', '.'):
        return True
    if a == b:
        return True
    if a.startswith(b + '/') or b.startswith(a + '/'):
        return True
    if fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a):
        return True
    # 处理 glob 前缀与目录的重叠，例如 src/** 与 src/core.py
    base_a = a.split('*', 1)[0].rstrip('/')
    base_b = b.split('*', 1)[0].rstrip('/')
    if ('*' in a and base_a and (b == base_a or b.startswith(base_a + '/'))):
        return True
    if ('*' in b and base_b and (a == base_b or a.startswith(base_b + '/'))):
        return True
    return False


def scopes_conflict(scope_a, scope_b):
    """两个写入作用域是否存在交集。两者均为空（仅写各自 iter 目录）时视为无冲突。"""
    sa = normalize_scope(scope_a)
    sb = normalize_scope(scope_b)
    if not sa or not sb:
        return False
    for pa in sa:
        for pb in sb:
            if _path_overlap(pa, pb):
                return True
    return False


def deps_satisfied(item, by_id, satisfied_externals=(), satisfied_statuses=('confirmed', 'refuted')):
    ext_set = {str(x).strip() for x in (satisfied_externals or ()) if str(x).strip()}
    for dep in item.get('depends_on') or []:
        if dep in by_id:
            if by_id[dep].get('status') not in satisfied_statuses:
                return False
        elif HYP_ID_RE.fullmatch(dep):
            return False
        elif dep not in ext_set:
            return False
    return True


def effective_score(item):
    base = float((item.get('priority') or {}).get('score', 0.0))
    if item.get('origin') == 'reviewer_major':
        return round(base + REVIEWER_MAJOR_BONUS, 3)
    return round(base, 3)


def rank_key(item):
    prio = item.get('priority') or {}
    is_rev = 0 if item.get('origin') == 'reviewer_major' else 1
    return (
        is_rev,
        -effective_score(item),
        -float(prio.get('elo', DEFAULT_ELO)),
        str(item.get('created_at') or ''),
        str(item.get('hyp_id') or ''),
    )


def pick_batch(pool, max_branches=DEFAULT_MAX_BRANCHES, *, hard_cap=HARD_BRANCH_CAP,
               satisfied_externals=(), satisfied_statuses=('confirmed', 'refuted')):
    """从假设池选出最多 min(max_branches, hard_cap) 条无依赖阻塞且 write_scope 互不冲突的 queued 假设。"""
    cap = max(1, min(int(max_branches), int(hard_cap)))
    by_id = {x['hyp_id']: x for x in pool}
    candidates = [
        x for x in pool
        if x.get('status') == 'queued'
        and deps_satisfied(x, by_id, satisfied_externals=satisfied_externals, satisfied_statuses=satisfied_statuses)
    ]
    candidates.sort(key=rank_key)
    selected = []
    for cand in candidates:
        if len(selected) >= cap:
            break
        if any(scopes_conflict(cand.get('write_scope'), s.get('write_scope')) for s in selected):
            continue
        selected.append(cand)
    return selected


def load_portfolio(path):
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding='utf-8-sig'))


def direction_weights(portfolio):
    """返回 {direction_id: (weight, quota_slots_remaining)}；parked/stop_loss 方向权重 0。"""
    out = {}
    for d in (portfolio or {}).get('directions') or []:
        did = str(d.get('direction_id') or '').strip()
        if not did:
            continue
        st = str(d.get('status') or 'active')
        w = 0.0 if st in ('parked', 'stop_loss', 'pending_approval') else float(d.get('weight', 1.0))
        quota = int(d.get('quota_slots', 1))
        used = int(d.get('slots_used_cycle', 0))
        out[did] = (w, max(0, quota - used))
    return out


def final_score(item, dir_w=None):
    """score_final = clip((score_base + bonus_rev) * w_dir + Δ_lesson, 0, 20)（设计 §3.4）。"""
    w = 1.0
    if dir_w is not None and item.get('direction_id') in dir_w:
        w = dir_w[item['direction_id']][0]
    delta = min(LESSON_DELTA_MAX, max(LESSON_DELTA_MIN, float(item.get('lesson_delta') or 0.0)))
    return round(min(20.0, max(0.0, effective_score(item) * w + delta)), 3)


def pick_batch_v3(pool, max_branches=DEFAULT_MAX_BRANCHES, *, hard_cap=HARD_BRANCH_CAP,
                  satisfied_externals=(), portfolio=None, cpu_total=None,
                  satisfied_statuses=('confirmed', 'refuted')):
    """配额感知选批：方向权重 × 槽位配额 + 经验修正 + CPU 总和不超 cpu_total。
    portfolio 为 None 时退化为 v2 行为（仍按 final_score 中的 lesson_delta 排序）。"""
    cap = max(1, min(int(max_branches), int(hard_cap)))
    by_id = {x['hyp_id']: x for x in pool}
    dir_w = direction_weights(portfolio) if portfolio else None
    cands = [x for x in pool if x.get('status') == 'queued'
             and deps_satisfied(x, by_id, satisfied_externals=satisfied_externals, satisfied_statuses=satisfied_statuses)]
    if dir_w is not None:
        cands = [x for x in cands if x.get('direction_id') not in dir_w or (dir_w[x['direction_id']][0] > 0 and dir_w[x['direction_id']][1] > 0)]
    cands.sort(key=lambda x: (0 if x.get('origin') == 'reviewer_major' else 1, -final_score(x, dir_w),
                              -float((x.get('priority') or {}).get('elo', DEFAULT_ELO)), str(x.get('created_at') or ''), x['hyp_id']))
    selected, used_dir, cpu_used = [], {}, 0
    for c in cands:
        if len(selected) >= cap:
            break
        if any(scopes_conflict(c.get('write_scope'), s.get('write_scope')) for s in selected):
            continue
        did = c.get('direction_id')
        if dir_w is not None and did in dir_w and used_dir.get(did, 0) >= dir_w[did][1]:
            continue
        need = int((c.get('resource_hint') or DEFAULT_RESOURCE_HINT).get('cpu_procs', 3))
        if cpu_total is not None and cpu_used + need > int(cpu_total):
            continue
        selected.append(c)
        used_dir[did] = used_dir.get(did, 0) + 1
        cpu_used += need
    return selected


def park_direction(pool_path, direction_id, reason):
    items = load_pool(pool_path)
    changed = []
    for x in items:
        if x.get('direction_id') == direction_id and x.get('status') in ('proposed', 'queued', 'blocked'):
            x['status'] = 'parked'
            x['blocked_reason'] = str(reason or '').strip()
            x['updated_at'] = utc_now()
            changed.append(x['hyp_id'])
    save_pool(pool_path, items)
    return changed


def has_high_priority_queued(pool, *, score_floor=7.0, satisfied_externals=()):
    by_id = {x['hyp_id']: x for x in pool}
    for x in pool:
        if x.get('status') != 'queued':
            continue
        if not deps_satisfied(x, by_id, satisfied_externals=satisfied_externals):
            continue
        if x.get('origin') == 'reviewer_major' or effective_score(x) >= float(score_floor):
            return True
    return False


def pair_rank(pool_path, winner_id, loser_id, *, k_factor=32.0):
    """成对比较 Elo 更新（借鉴 AI co-scientist 锦标赛排序）。"""
    if winner_id == loser_id:
        raise ValueError('winner 与 loser 不能相同')
    items = load_pool(pool_path)
    by_id = {x['hyp_id']: x for x in items}
    if winner_id not in by_id or loser_id not in by_id:
        raise ValueError(f'假设不存在：{winner_id} 或 {loser_id}')
    w = by_id[winner_id]
    l = by_id[loser_id]
    rw = float(w['priority'].get('elo', DEFAULT_ELO))
    rl = float(l['priority'].get('elo', DEFAULT_ELO))
    exp_w = 1.0 / (1.0 + 10.0 ** ((rl - rw) / 400.0))
    exp_l = 1.0 - exp_w
    w['priority']['elo'] = round(rw + float(k_factor) * (1.0 - exp_w), 2)
    l['priority']['elo'] = round(rl + float(k_factor) * (0.0 - exp_l), 2)
    now = utc_now()
    w['updated_at'] = now
    l['updated_at'] = now
    save_pool(pool_path, items)
    return {
        'winner': {'hyp_id': winner_id, 'elo_before': rw, 'elo_after': w['priority']['elo']},
        'loser': {'hyp_id': loser_id, 'elo_before': rl, 'elo_after': l['priority']['elo']},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v3 假设池与受控并行选批')
    ap.add_argument('--pool', default='auto/hypotheses.jsonl', help='假设池 JSONL 路径')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_add = sub.add_parser('add', help='新增假设')
    p_add.add_argument('--file', help='从 JSON 文件读入假设')
    p_add.add_argument('--hyp-id', help='指定编号（缺省自动递增 H-001）')
    p_add.add_argument('--origin', default='outline', choices=list(ORIGINS))
    p_add.add_argument('--title', help='假设标题')
    p_add.add_argument('--claim', help='可证伪声明')
    p_add.add_argument('--status', default='queued', choices=list(STATUSES))
    p_add.add_argument('--write-scope', action='append', default=[], help='预计写入目录/文件，可多次')
    p_add.add_argument('--depends-on', action='append', default=[], help='前置假设或外部条件，可多次')
    p_add.add_argument('--score', type=float, help='显式优先级分')
    p_add.add_argument('--info-gain', type=float, default=3.0)
    p_add.add_argument('--feasibility', type=float, default=3.0)
    p_add.add_argument('--unblocks', type=float, default=0.0)
    p_add.add_argument('--cost-penalty', type=float, default=1.0)

    p_list = sub.add_parser('list', help='列出假设')
    p_list.add_argument('--status', choices=list(STATUSES))
    p_list.add_argument('--origin', choices=list(ORIGINS))
    p_list.add_argument('--json', action='store_true')

    p_pick = sub.add_parser('pick', help='选出一批可并行执行的假设')
    p_pick.add_argument('--max-branches', type=int, default=DEFAULT_MAX_BRANCHES)
    p_pick.add_argument('--hard-cap', type=int, default=HARD_BRANCH_CAP)
    p_pick.add_argument('--external-ready', action='append', default=[], help='已就绪外部依赖，可多次')
    p_pick.add_argument('--json', action='store_true')
    p_pick.add_argument('--portfolio', help='v3：方向组合台账 auto/portfolio.json')
    p_pick.add_argument('--db', help='v3：结果库（用于经验有界修正，需先 lesson_mgr score-adjust）')
    p_pick.add_argument('--cpu-total', type=int, help='v3：两分支 resource_hint.cpu_procs 之和上限')

    p_park = sub.add_parser('park-direction', help='v3：冻结某方向全部未跑假设')
    p_park.add_argument('direction_id')
    p_park.add_argument('--reason', required=True)

    p_upd = sub.add_parser('update', help='更新假设状态或关联')
    p_upd.add_argument('hyp_id')
    p_upd.add_argument('--status', choices=list(STATUSES))
    p_upd.add_argument('--blocked-reason')
    p_upd.add_argument('--add-run')
    p_upd.add_argument('--add-claim')
    p_upd.add_argument('--repro-verified', choices=['true', 'false'])
    p_upd.add_argument('--score', type=float)
    p_upd.add_argument('--direction')

    p_rank = sub.add_parser('pair-rank', help='成对比较更新 Elo')
    p_rank.add_argument('--winner', required=True)
    p_rank.add_argument('--loser', required=True)
    p_rank.add_argument('--k', type=float, default=32.0)

    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    try:
        if args.cmd == 'add':
            if args.file:
                payload = json.loads(Path(args.file).read_text(encoding='utf-8-sig'))
            else:
                prio = {
                    'info_gain': args.info_gain,
                    'feasibility': args.feasibility,
                    'unblocks_downstream': args.unblocks,
                    'cost_penalty': args.cost_penalty,
                }
                if args.score is not None:
                    prio['score'] = args.score
                payload = {
                    'hyp_id': args.hyp_id,
                    'origin': args.origin,
                    'title': args.title,
                    'falsifiable_claim': args.claim,
                    'status': args.status,
                    'write_scope': args.write_scope,
                    'depends_on': args.depends_on,
                    'priority': prio,
                }
            res = add_hypothesis(args.pool, payload)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == 'list':
            items = load_pool(args.pool)
            if args.status:
                items = [x for x in items if x['status'] == args.status]
            if args.origin:
                items = [x for x in items if x['origin'] == args.origin]
            items.sort(key=rank_key)
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
            else:
                if not items:
                    print('（假设池为空）')
                for x in items:
                    sc = effective_score(x)
                    elo = x['priority']['elo']
                    print(f'[{x["status"]}] {x["hyp_id"]} ({x["origin"]}, score={sc}, elo={elo}) {x["title"]}')
            return 0
        if args.cmd == 'pick':
            items = load_pool(args.pool)
            if args.portfolio or args.cpu_total is not None or args.db:
                batch = pick_batch_v3(items, args.max_branches, hard_cap=args.hard_cap,
                                      satisfied_externals=args.external_ready,
                                      portfolio=load_portfolio(args.portfolio), cpu_total=args.cpu_total)
            else:
                batch = pick_batch(items, args.max_branches, hard_cap=args.hard_cap,
                                   satisfied_externals=args.external_ready)
            if args.json:
                print(json.dumps(batch, ensure_ascii=False, indent=2))
            else:
                if not batch:
                    print('（当前无可调度 queued 假设）')
                for idx, x in enumerate(batch, 1):
                    print(f'b{idx}: {x["hyp_id"]} (score={effective_score(x)}, scope={x["write_scope"]}) {x["title"]}')
            return 0
        if args.cmd == 'update':
            rv = None if args.repro_verified is None else (args.repro_verified == 'true')
            res = update_hypothesis(
                args.pool,
                args.hyp_id,
                status=args.status,
                blocked_reason=args.blocked_reason,
                add_run=args.add_run,
                add_claim=args.add_claim,
                repro_verified=rv,
                score=args.score,
                direction_id=args.direction,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == 'park-direction':
            res = park_direction(args.pool, args.direction_id, args.reason)
            print(json.dumps({'parked': res}, ensure_ascii=False))
            return 0
        if args.cmd == 'pair-rank':
            res = pair_rank(args.pool, args.winner, args.loser, k_factor=args.k)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except (ValueError, OSError) as exc:
        print(f'HYP_POOL_ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
