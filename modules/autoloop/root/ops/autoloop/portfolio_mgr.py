"""autoloop v3 方向组合管理（portfolio_mgr，纯 Python 标准库）。

台账 auto/portfolio.json（schema autoloop-portfolio/1），同步到 results.sqlite 的 directions / portfolio_evals 表。

子命令：
  init          --file <portfolio.json> [--db]              建台账（已存在则拒绝，除非 --force）
  add-direction --file <dir.json>                            新方向（期权试用：1 槽、权重 1.0、status=option）
  record-round  --round 3 --branch D2:H-D2-01 [--branch ...] 记录本轮各方向消耗的槽位
  status        [--json]
  eval-draft    --cycle C1 --round-start 3 --round-end 5 --db --pool [--j-file j.json] --out eval.json
  apply-eval    --eval eval.json [--pool] [--notify]         写回权重/配额/状态；大转向写 pending 并（--notify 时）发 NEED_DECISION
  approve       --pending auto/portfolio_pending_approval.json --decision <d-id>
  cpu-free      [--total 2] [--project-root .] [--json]     统计本项目在跑的计算进程，给出剩余并行额度

打分（研究方向组合-v1 §2.2）：S = 0.45E + 0.25V + 0.30J；E 由结论状态与是否真实数据查表（纯仿真/合成封顶 6.0），
V = clip(2 + 2·净跃迁分/k, 0, 10)，J 由监督按 J1–J4 填（未填标 j_pending、按 5.0 暂计且不触发止损）。
阈值：scale_up ≥7.0（且 E≥5、V≥5）；hold ≥5.0；pivot ≥3.5；否则 stop_loss。
大转向（需用户拍板）：止损任一方向；新增/替换顶级方向（admit 非期权）。
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

SCHEMA = 'autoloop-portfolio/1'
DEFAULTS = {
    'schema_version': SCHEMA, 'eval_every_rounds': 3, 'deep_retro_every_rounds': 6, 'max_active_directions': 5,
    'max_scaled_up': 2, 'cycle_slots_budget': 6, 'weights': {'E': 0.45, 'V': 0.25, 'J': 0.30},
    'thresholds': {'scale_up': 7.0, 'hold': 5.0, 'pivot': 3.5}, 'current_cycle': 1, 'rounds': [], 'directions': [],
}
DIR_STATUSES = ('active', 'option', 'scaled_up', 'probation', 'parked', 'pending_approval')
DECISION_EFFECT = {
    'scale_up': {'status': 'scaled_up', 'weight': 1.35, 'quota_slots': 3},
    'hold': {'status': 'active', 'weight': 1.00, 'quota_slots': 2},
    'pivot': {'status': 'probation', 'weight': 0.70, 'quota_slots': 1},
    'stop_loss': {'status': 'parked', 'weight': 0.0, 'quota_slots': 0},
}


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    for k, v in DEFAULTS.items():
        data.setdefault(k, v if not isinstance(v, (dict, list)) else json.loads(json.dumps(v)))
    return data


def save(path, data, db_path=None):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, p)
    if db_path:
        sync_db(data, db_path)


def sync_db(data, db_path):
    import results_db
    results_db.init_db(db_path)
    con = results_db.connect(db_path)
    try:
        for d in data['directions']:
            con.execute("""INSERT INTO directions (direction_id, name, status, quota_slots, weight, stalled_cycles, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(direction_id) DO UPDATE SET name=excluded.name,
                           status=excluded.status, quota_slots=excluded.quota_slots, weight=excluded.weight,
                           stalled_cycles=excluded.stalled_cycles, updated_at=excluded.updated_at""",
                        (d['direction_id'], d['name'], d['status'], int(d['quota_slots']), float(d['weight']),
                         int(d.get('stalled_cycles', 0)), utc_now()))
        con.commit()
    finally:
        con.close()


def norm_direction(d, *, option=False):
    did = str(d.get('direction_id') or '').strip()
    if not re.fullmatch(r'D\d+', did):
        raise ValueError(f'direction_id 须形如 D1：{did!r}')
    st = str(d.get('status') or ('option' if option else 'active'))
    if st not in DIR_STATUSES:
        raise ValueError(f'status 须为 {DIR_STATUSES}')
    return {
        'direction_id': did, 'name': str(d.get('name') or did), 'status': st,
        'quota_slots': int(d.get('quota_slots', 1)), 'weight': float(d.get('weight', 1.0)),
        'role': str(d.get('role') or ''), 'resource_cap': d.get('resource_cap') or {'cpu_procs_per_slot': 3, 'gpu_min_per_cycle': 0},
        'stalled_cycles': int(d.get('stalled_cycles', 0)), 'slots_used_cycle': int(d.get('slots_used_cycle', 0)),
        'last_eval': d.get('last_eval'),
    }


def init(path, payload, *, db_path=None, force=False):
    if Path(path).exists() and not force:
        raise ValueError(f'{path} 已存在（--force 覆盖）')
    data = json.loads(json.dumps(DEFAULTS))
    data.update({k: v for k, v in payload.items() if k != 'directions'})
    data['directions'] = [norm_direction(d) for d in payload.get('directions') or []]
    _check_caps(data)
    save(path, data, db_path)
    return data


def _check_caps(data):
    active = [d for d in data['directions'] if d['status'] not in ('parked',)]
    if len(active) > int(data['max_active_directions']):
        raise ValueError(f'活跃方向 {len(active)} 超过上限 {data["max_active_directions"]}')
    if sum(1 for d in data['directions'] if d['status'] == 'scaled_up') > int(data['max_scaled_up']):
        raise ValueError('加码方向超过上限')


def add_direction(path, payload, *, db_path=None):
    data = load(path)
    nd = norm_direction({**payload, 'quota_slots': 1, 'weight': 1.0}, option=True)
    if any(d['direction_id'] == nd['direction_id'] for d in data['directions']):
        raise ValueError(f'方向重复：{nd["direction_id"]}')
    data['directions'].append(nd)
    _check_caps(data)
    save(path, data, db_path)
    return nd


def record_round(path, round_num, branches, *, db_path=None):
    data = load(path)
    by = {d['direction_id']: d for d in data['directions']}
    rec = {'round': int(round_num), 'branches': [], 'at': utc_now()}
    for b in branches:
        did, _, hid = b.partition(':')
        if did not in by:
            raise ValueError(f'未知方向 {did}')
        by[did]['slots_used_cycle'] = int(by[did].get('slots_used_cycle', 0)) + 1
        rec['branches'].append({'direction_id': did, 'hyp_id': hid})
    data['rounds'] = [r for r in data['rounds'] if r['round'] != rec['round']] + [rec]
    save(path, data, db_path)
    return rec


def score_E(claims):
    """claims: [{'status','repro_verified','evidence_kind'}]；纯仿真/合成封顶 6.0。"""
    real_conf = sum(1 for c in claims if c['status'] == 'confirmed' and c['repro_verified'] and c.get('evidence_kind') == 'real')
    real_pre = sum(1 for c in claims if c['status'] in ('preliminary', 'confirmed') and c.get('evidence_kind') == 'real')
    sim_conf = sum(1 for c in claims if c['status'] == 'confirmed' and c['repro_verified'])
    pre = sum(1 for c in claims if c['status'] == 'preliminary')
    if real_conf >= 2:
        return 9.0
    if real_conf == 1:
        return 7.5
    if sim_conf or real_pre:
        return 6.0 if sim_conf else 5.5
    if pre:
        return 3.5
    return 1.0 if claims else 0.0


def score_V(net, k):
    if k <= 0:
        return None
    return round(min(10.0, max(0.0, 2.0 + 2.0 * float(net) / k)), 3)


def decide(total, E, V, data, *, j_pending=False, hard_flags=()):
    th = data['thresholds']
    if 'core_mve_refuted_no_alt' in hard_flags or 'hard_boundary_blocked' in hard_flags:
        return 'stop_loss'
    if total >= th['scale_up'] and E >= 5.0 and V >= 5.0:
        return 'scale_up'
    if total >= th['hold']:
        return 'hold'
    if total >= th['pivot'] or j_pending:
        return 'pivot' if not j_pending or total >= th['pivot'] else 'hold'
    return 'stop_loss'


def evidence_kind(claim, metric_rows):
    """按证据的数据来源字段判断结论是否真实数据：看 evidence_runs 里 metrics.split。
    有 metric_keys 时只看这些指标；任一为 split == 'real' 记 'real'，否则 'sim'。不再读 condition_scope 文字。"""
    ev = set(json.loads(claim.get('evidence_runs') or '[]'))
    keys = set(json.loads(claim.get('metric_keys') or '[]'))
    rows = [m for m in metric_rows if m['run_id'] in ev]
    if keys:
        rows = [m for m in rows if m['metric_name'] in keys]
    return 'real' if any((m.get('split') or '').lower() == 'real' for m in rows) else 'sim'


def eval_draft(path, cycle_id, round_start, round_end, db_path, pool_path, j_scores=None, adjust=None):
    import results_db
    import hyp_pool
    data = load(path)
    w = data['weights']
    results_db.init_db(db_path)
    if pool_path:
        results_db.sync_hypotheses(db_path, pool_path)
    con = results_db.connect(db_path)
    try:
        claims = [dict(r) for r in con.execute('SELECT * FROM claims').fetchall()]
        runs = {r['run_id']: dict(r) for r in con.execute('SELECT run_id, iter_num, gate_passed FROM runs').fetchall()}
        msplit = [dict(r) for r in con.execute('SELECT run_id, metric_name, split FROM metrics').fetchall()]
    finally:
        con.close()
    pool = hyp_pool.load_pool(pool_path) if pool_path else []
    hyp_dir = {h['hyp_id']: h.get('direction_id', '') for h in pool}
    slots = {}
    for r in data['rounds']:
        if round_start <= r['round'] <= round_end:
            for b in r['branches']:
                slots[b['direction_id']] = slots.get(b['direction_id'], 0) + 1
    rows = []
    for d in data['directions']:
        did = d['direction_id']
        dc = []
        for c in claims:
            cd = c.get('direction_id') or ''
            if cd != did:
                continue
            ev = json.loads(c.get('evidence_runs') or '[]')
            it = max([runs[e]['iter_num'] for e in ev if e in runs] or [0])
            kind = evidence_kind(c, msplit)
            dc.append({'claim_id': c['claim_id'], 'status': c['status'], 'repro_verified': bool(c['repro_verified']), 'iter': it, 'evidence_kind': kind})
        E = score_E(dc)
        k = slots.get(did, 0)
        inc = [c for c in dc if round_start <= c['iter'] <= round_end]
        net = 4.0 * sum(1 for c in inc if c['status'] == 'confirmed' and c['repro_verified']) \
            + 2.0 * sum(1 for c in inc if c['status'] == 'preliminary')
        adj = (adjust or {}).get(did, {})
        net += 1.5 * float(adj.get('negative_closures', 0)) - 1.5 * float(adj.get('gate_hard_fails', 0)) - 1.0 * float(adj.get('external_blocks', 0))
        V = score_V(net, k)
        carried = V is None
        if carried:
            V = float((d.get('last_eval') or {}).get('score_V', 2.0))
        js = (j_scores or {}).get(did)
        j_pending = js is None
        J = 5.0 if j_pending else round(sum(float(js.get(x, 0)) for x in ('J1', 'J2', 'J3', 'J4')), 3)
        total = round(w['E'] * E + w['V'] * V + w['J'] * J, 3)
        flags = list(adj.get('red_flags', []))
        if k == 0 and not carried:
            flags.append('no_slot')
        if int(d.get('stalled_cycles', 0)) >= 1 and V <= 2.0 and not inc:
            flags.append('stalled_2_cycles')
        dec = 'hold' if d['status'] == 'option' and k == 0 else decide(total, E, V, data, j_pending=j_pending, hard_flags=flags)
        if 'stalled_2_cycles' in flags and dec != 'scale_up':
            dec = 'stop_loss'
        if d['status'] == 'probation' and total < data['thresholds']['hold']:
            dec = 'stop_loss'
        owner = dec == 'stop_loss'
        rows.append({
            'cycle_id': cycle_id, 'round_range': f'R{round_start}-R{round_end}', 'direction_id': did, 'name': d['name'],
            'prev_status': d['status'], 'slots_used': k, 'claims': dc, 'new_in_cycle': [c['claim_id'] for c in inc],
            'has_real_data_confirmed': any(c['evidence_kind'] == 'real' and c['status'] == 'confirmed' for c in dc),
            'score_E': E, 'score_V': V, 'V_carried': carried, 'score_J': J, 'j_pending': j_pending,
            'j_breakdown': js or {}, 'score_total': total, 'red_flags': flags, 'decision': dec,
            'next_quota_slots': DECISION_EFFECT[dec]['quota_slots'], 'next_weight': DECISION_EFFECT[dec]['weight'],
            'approval_level': 'owner_approval' if owner else 'auto_notify',
        })
    # 配额总和不超过 cycle_slots_budget：按 total 降序截断
    budget = int(data['cycle_slots_budget'])
    for r in sorted(rows, key=lambda r: -r['score_total']):
        r['next_quota_slots'] = min(r['next_quota_slots'], budget)
        budget -= r['next_quota_slots']
    return {'cycle_id': cycle_id, 'round_start': round_start, 'round_end': round_end, 'created_at': utc_now(), 'rows': rows}


def render_eval_md(ev):
    lines = [f'# 阶段组合评估 {ev["cycle_id"]}（R{ev["round_start"]}–R{ev["round_end"]}）', '',
             '| 方向 | 槽位 | E | V | J | 总分 | 决定 | 审批 | 红灯 |', '|---|---|---|---|---|---|---|---|---|']
    for r in ev['rows']:
        lines.append(f'| {r["direction_id"]} {r["name"]} | {r["slots_used"]} | {r["score_E"]:.1f} | {r["score_V"]:.1f}{"（沿用）" if r["V_carried"] else ""} | '
                     f'{r["score_J"]:.1f}{"（待填）" if r["j_pending"] else ""} | {r["score_total"]:.2f} | {r["decision"]} | {r["approval_level"]} | {",".join(r["red_flags"]) or "-"} |')
    return '\n'.join(lines) + '\n'


def apply_eval(path, ev, *, pool_path=None, db_path=None, notify=False, project_root='.'):
    data = load(path)
    by = {d['direction_id']: d for d in data['directions']}
    pending, applied = [], []
    for r in ev['rows']:
        d = by.get(r['direction_id'])
        if d is None:
            continue
        if r['approval_level'] == 'owner_approval':
            pending.append(r)
            continue
        eff = DECISION_EFFECT[r['decision']]
        d.update({'status': eff['status'], 'weight': eff['weight'], 'quota_slots': r['next_quota_slots']})
        d['stalled_cycles'] = int(d.get('stalled_cycles', 0)) + 1 if (r['score_V'] <= 2.0 and not r['new_in_cycle']) else 0
        d['slots_used_cycle'] = 0
        d['last_eval'] = {k: r[k] for k in ('cycle_id', 'score_E', 'score_V', 'score_J', 'score_total', 'decision')}
        applied.append((r['direction_id'], r['decision']))
        if pool_path and r['decision'] == 'stop_loss':
            import hyp_pool
            hyp_pool.park_direction(pool_path, r['direction_id'], f'portfolio_stop_loss:{ev["cycle_id"]}')
        if pool_path and r['decision'] == 'pivot':
            import hyp_pool
            items = hyp_pool.load_pool(pool_path)
            for h in items:
                if h.get('direction_id') == r['direction_id'] and h['status'] == 'queued':
                    h['status'], h['blocked_reason'] = 'blocked', f'awaiting_pivot_search:{ev["cycle_id"]}'
            hyp_pool.save_pool(pool_path, items)
    data['current_cycle'] = int(data.get('current_cycle', 1)) + 1
    save(path, data, db_path)
    if db_path:
        _store_eval(ev, db_path)
    res = {'applied': applied, 'pending': [p['direction_id'] for p in pending]}
    if pending:
        pp = Path(path).with_name('portfolio_pending_approval.json')
        pp.write_text(json.dumps({'cycle_id': ev['cycle_id'], 'rows': pending, 'created_at': utc_now()}, ensure_ascii=False, indent=1), encoding='utf-8')
        res['pending_file'] = pp.as_posix()
        if notify:
            summ = '；'.join(f'{p["direction_id"]} 建议 {p["decision"]}（总分 {p["score_total"]}）' for p in pending)
            subprocess.run([sys.executable, str(Path(project_root) / 'ops/inbox.py'), 'send', '--task', f'autoloop-portfolio-{ev["cycle_id"]}',
                            '--status', 'NEED_DECISION', '--summary', f'组合评估大转向待拍板：{summ}', '--file', pp.as_posix()], check=False)
    return res


def _store_eval(ev, db_path):
    import results_db
    con = results_db.connect(db_path)
    try:
        for r in ev['rows']:
            con.execute("""INSERT INTO portfolio_evals (cycle_id, round_end, direction_id, slots_used, score_E, score_V, score_J, score_total,
                           j_breakdown_json, red_flags_json, decision, approval_level, rationale, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(cycle_id, direction_id) DO UPDATE SET score_E=excluded.score_E, score_V=excluded.score_V,
                           score_J=excluded.score_J, score_total=excluded.score_total, decision=excluded.decision,
                           approval_level=excluded.approval_level, rationale=excluded.rationale""",
                        (ev['cycle_id'], ev['round_end'], r['direction_id'], r['slots_used'], r['score_E'], r['score_V'], r['score_J'],
                         r['score_total'], json.dumps(r['j_breakdown'], ensure_ascii=False), json.dumps(r['red_flags'], ensure_ascii=False),
                         r['decision'], r['approval_level'], str((r['j_breakdown'] or {}).get('reason', '')), utc_now()))
        con.commit()
    finally:
        con.close()


def approve(path, pending_path, decision_id, *, db_path=None, pool_path=None):
    if not re.fullmatch(r'd-\d{8}-\d{6}-[\w-]+', decision_id):
        raise ValueError('须给出用户决定 id（kb.py decide 记录的 d-YYYYMMDD-HHMMSS-...）')
    pend = json.loads(Path(pending_path).read_text(encoding='utf-8-sig'))
    for r in pend['rows']:
        r['approval_level'] = 'approved:' + decision_id
    ev = {'cycle_id': pend['cycle_id'], 'round_start': 0, 'round_end': 0, 'rows': [dict(r, approval_level='auto_notify') for r in pend['rows']]}
    data = load(path)
    data['current_cycle'] = int(data['current_cycle']) - 1  # apply_eval 会再 +1
    save(path, data)
    res = apply_eval(path, ev, pool_path=pool_path, db_path=db_path)
    Path(pending_path).rename(Path(pending_path).with_suffix(f'.approved-{decision_id}.json'))
    return res


def count_project_procs(project_root):
    """数本项目在跑的计算进程（叶子进程；排除 venv 启动器与进程池父进程）。Windows 用 PowerShell/CIM 查询。"""
    root = str(Path(project_root).resolve())
    ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ForEach-Object { "
          "'{0}|{1}|{2}' -f $_.ProcessId, $_.ParentProcessId, $_.CommandLine }")
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    procs = []
    for line in out.splitlines():
        parts = line.split('|', 2)
        if len(parts) == 3 and parts[0].strip().isdigit():
            procs.append({'pid': int(parts[0]), 'ppid': int(parts[1] or 0), 'cmd': parts[2]})
    by = {p['pid']: p for p in procs}

    def in_proj(p, depth=0):
        if depth > 6 or p is None:
            return False
        c = p['cmd'].replace('\\', '/')
        r = root.replace('\\', '/')
        if r.lower() in c.lower() or re.search(r'(^|\s)auto/[\w/.-]+\.py', c):
            return True
        return in_proj(by.get(p['ppid']), depth + 1)
    proj = [p for p in procs if in_proj(p)]
    parents = {p['ppid'] for p in proj}
    # 排队器与本管理脚本只轮询、不计算，不占额度
    leaves = [p for p in proj if p['pid'] not in parents and not re.search(r'run_when_free\.py|portfolio_mgr\.py', p['cmd'])]
    # 进程池父进程（有 spawn_main 子进程）不计；其余叶子各算 1
    return {'count': len(leaves), 'leaves': [{'pid': p['pid'], 'cmd': p['cmd'][:120]} for p in leaves]}


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v3 方向组合管理')
    ap.add_argument('--portfolio', default='auto/portfolio.json')
    ap.add_argument('--db', default='auto/results.sqlite')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('init'); p.add_argument('--file', required=True); p.add_argument('--force', action='store_true')
    p = sub.add_parser('add-direction'); p.add_argument('--file', required=True)
    p = sub.add_parser('record-round'); p.add_argument('--round', type=int, required=True); p.add_argument('--branch', action='append', default=[])
    p = sub.add_parser('status'); p.add_argument('--json', action='store_true')
    p = sub.add_parser('eval-draft'); p.add_argument('--cycle', required=True); p.add_argument('--round-start', type=int, required=True)
    p.add_argument('--round-end', type=int, required=True); p.add_argument('--pool', default='auto/hypotheses.jsonl')
    p.add_argument('--j-file'); p.add_argument('--adjust-file'); p.add_argument('--out', required=True)
    p = sub.add_parser('apply-eval'); p.add_argument('--eval', required=True); p.add_argument('--pool', default='auto/hypotheses.jsonl'); p.add_argument('--notify', action='store_true')
    p = sub.add_parser('approve'); p.add_argument('--pending', required=True); p.add_argument('--decision', required=True); p.add_argument('--pool', default='auto/hypotheses.jsonl')
    p = sub.add_parser('cpu-free'); p.add_argument('--total', type=int, default=2); p.add_argument('--project-root', default='.'); p.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        if a.cmd == 'init':
            res = init(a.portfolio, json.loads(Path(a.file).read_text(encoding='utf-8-sig')), db_path=a.db, force=a.force)
            print(json.dumps({'directions': [d['direction_id'] for d in res['directions']]}, ensure_ascii=False))
        elif a.cmd == 'add-direction':
            print(json.dumps(add_direction(a.portfolio, json.loads(Path(a.file).read_text(encoding='utf-8-sig')), db_path=a.db), ensure_ascii=False))
        elif a.cmd == 'record-round':
            print(json.dumps(record_round(a.portfolio, a.round, a.branch, db_path=a.db), ensure_ascii=False))
        elif a.cmd == 'status':
            data = load(a.portfolio)
            if a.json:
                print(json.dumps(data, ensure_ascii=False, indent=1))
            else:
                print(f'周期 C{data["current_cycle"]}，已记录轮次 {[r["round"] for r in data["rounds"]]}')
                for d in data['directions']:
                    print(f'- {d["direction_id"]} {d["name"]}：{d["status"]}，配额 {d["quota_slots"]}（本周期已用 {d["slots_used_cycle"]}），权重 {d["weight"]}')
        elif a.cmd == 'eval-draft':
            js = json.loads(Path(a.j_file).read_text(encoding='utf-8-sig')) if a.j_file else None
            adj = json.loads(Path(a.adjust_file).read_text(encoding='utf-8-sig')) if a.adjust_file else None
            ev = eval_draft(a.portfolio, a.cycle, a.round_start, a.round_end, a.db, a.pool, js, adj)
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding='utf-8')
            md = Path(a.out).with_name(f'阶段评估-周期{a.cycle.lstrip("C")}.md')
            md.write_text(render_eval_md(ev), encoding='utf-8')
            print(render_eval_md(ev))
        elif a.cmd == 'apply-eval':
            ev = json.loads(Path(a.eval).read_text(encoding='utf-8-sig'))
            print(json.dumps(apply_eval(a.portfolio, ev, pool_path=a.pool, db_path=a.db, notify=a.notify), ensure_ascii=False))
        elif a.cmd == 'approve':
            print(json.dumps(approve(a.portfolio, a.pending, a.decision, db_path=a.db, pool_path=a.pool), ensure_ascii=False))
        elif a.cmd == 'cpu-free':
            r = count_project_procs(a.project_root)
            if r is None:
                print('CPU_FREE_ERROR: 进程查询失败', file=sys.stderr)
                return 1
            r['total'], r['free'] = a.total, max(0, a.total - r['count'])
            print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else f'本项目计算进程 {r["count"]}，额度 {a.total}，剩余 {r["free"]}')
    except (ValueError, OSError, KeyError) as exc:
        print(f'PORTFOLIO_ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
