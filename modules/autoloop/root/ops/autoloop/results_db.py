"""结构化实验结果库（auto/results.sqlite，纯 Python 标准库 sqlite3）。

职责：
1. 7 张核心表：runs / hypotheses / metrics / verdicts / negatives / claims / data_splits；
2. 每轮由 iter_metrics.json 幂等入库，消除跨轮 JSON 格式漂移；
3. 独立复现强约束：结论升级为 confirmed 前必须通过另一分支或另一种子的独立复现；
4. 自动生成定长上下文摘要（digest，默认 <= 8000 字）与 结论汇总.md 视图；
5. 一键导出 modules/release 标准格式值文件（export-release）；
6. 成熟度评估（check-maturity），为二期 paper_gate.py 预留标准接口。

v3 增量（幂等迁移，旧库无损升级）：directions / portfolio_evals / search_logs / lessons 四张表；
hypotheses、claims 补 direction_id；runs 补 script_runs_json、diverged_frac；
digest 增“方向组合与配额”“历史经验召回 Top-5”“未闭环检索工单”三节；check-maturity 增分方向统计。
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import hyp_pool  # noqa: E402

CLAIM_STATUSES = ('preliminary', 'confirmed', 'conditional', 'refuted', 'code_fact')
RUN_ROLES = ('executor', 'repro', 'retro')

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  iter_num INTEGER NOT NULL,
  branch TEXT NOT NULL DEFAULT 'main',
  hyp_id TEXT,
  role TEXT NOT NULL DEFAULT 'executor',
  model TEXT,
  script_path TEXT,
  script_sha256 TEXT,
  git_commit TEXT,
  probe_secs REAL,
  wall_secs REAL,
  peak_ram_mib REAL,
  disk_delta_mib REAL,
  gate_passed INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hypotheses (
  hyp_id TEXT PRIMARY KEY,
  origin TEXT NOT NULL,
  title TEXT NOT NULL,
  falsifiable_claim TEXT NOT NULL,
  priority_score REAL NOT NULL DEFAULT 0,
  elo REAL NOT NULL DEFAULT 1500,
  status TEXT NOT NULL,
  write_scope TEXT NOT NULL DEFAULT '[]',
  depends_on TEXT NOT NULL DEFAULT '[]',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  dataset TEXT NOT NULL,
  split TEXT NOT NULL,
  method TEXT NOT NULL,
  seed TEXT NOT NULL,
  metric_name TEXT NOT NULL,
  value REAL NOT NULL,
  unit TEXT DEFAULT '',
  ci_low REAL,
  ci_high REAL,
  is_exploratory INTEGER NOT NULL DEFAULT 0,
  release_key TEXT,
  fmt TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS verdicts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  criterion_id TEXT NOT NULL,
  prereg_text TEXT NOT NULL,
  threshold_expr TEXT NOT NULL,
  observed_value REAL,
  passed INTEGER NOT NULL,
  UNIQUE(run_id, criterion_id)
);

CREATE TABLE IF NOT EXISTS negatives (
  neg_id TEXT PRIMARY KEY,
  claim_id TEXT,
  run_id TEXT NOT NULL,
  title TEXT NOT NULL,
  failure_condition TEXT NOT NULL,
  root_cause TEXT NOT NULL,
  avoid_keywords TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claims (
  claim_id TEXT PRIMARY KEY,
  topic TEXT NOT NULL,
  statement TEXT NOT NULL,
  condition_scope TEXT DEFAULT '',
  evidence_runs TEXT NOT NULL,
  metric_keys TEXT NOT NULL,
  status TEXT NOT NULL,
  repro_verified INTEGER NOT NULL DEFAULT 0,
  repro_run_id TEXT,
  repro_branch TEXT,
  repro_seed TEXT,
  superseded_by TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_splits (
  asset_path TEXT PRIMARY KEY,
  dataset TEXT NOT NULL,
  trained_range TEXT NOT NULL,
  val_range TEXT NOT NULL,
  test_range TEXT NOT NULL,
  sha256 TEXT,
  note TEXT DEFAULT ''
);
"""


SCHEMA_V3_SQL = """
CREATE TABLE IF NOT EXISTS directions (
  direction_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  status TEXT NOT NULL,
  quota_slots INTEGER NOT NULL DEFAULT 1,
  weight REAL NOT NULL DEFAULT 1.0,
  stalled_cycles INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS portfolio_evals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cycle_id TEXT NOT NULL,
  round_end INTEGER NOT NULL,
  direction_id TEXT NOT NULL,
  slots_used INTEGER NOT NULL,
  score_E REAL NOT NULL,
  score_V REAL NOT NULL,
  score_J REAL NOT NULL,
  score_total REAL NOT NULL,
  j_breakdown_json TEXT DEFAULT '{}',
  red_flags_json TEXT DEFAULT '[]',
  decision TEXT NOT NULL,
  approval_level TEXT NOT NULL,
  rationale TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(cycle_id, direction_id)
);
CREATE TABLE IF NOT EXISTS search_logs (
  req_id TEXT PRIMARY KEY,
  trigger_type TEXT NOT NULL,
  round_num INTEGER,
  direction_id TEXT DEFAULT '',
  source_hyp_id TEXT DEFAULT '',
  queries_json TEXT NOT NULL,
  provider TEXT NOT NULL,
  verified_refs_count INTEGER NOT NULL DEFAULT 0,
  spawned_hyps_json TEXT DEFAULT '[]',
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lessons (
  lesson_id TEXT PRIMARY KEY,
  kb_path TEXT NOT NULL,
  category TEXT NOT NULL,
  polarity TEXT NOT NULL,
  scope_level TEXT NOT NULL DEFAULT 'project_specific',
  trigger_keywords_json TEXT NOT NULL,
  precondition TEXT DEFAULT '',
  action_rule TEXT NOT NULL,
  gate_check_id TEXT DEFAULT '',
  priority_delta REAL NOT NULL DEFAULT 0.0,
  evidence_runs_json TEXT DEFAULT '[]',
  hit_count INTEGER NOT NULL DEFAULT 0,
  prevented_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'confirmed',
  updated_at TEXT NOT NULL
);
"""


def _add_col(con, table, col, decl):
    cols = {r['name'] for r in con.execute(f'PRAGMA table_info({table})').fetchall()}
    if col not in cols:
        con.execute(f'ALTER TABLE {table} ADD COLUMN {col} {decl}')


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def connect(db_path):
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON;')
    return con


def init_db(db_path):
    con = connect(db_path)
    try:
        con.executescript(SCHEMA_SQL)
        # 兼容早期草稿建库缺少 repro_branch/repro_seed/fmt 字段的情况
        cols_claims = {r['name'] for r in con.execute('PRAGMA table_info(claims)').fetchall()}
        if 'repro_branch' not in cols_claims:
            con.execute('ALTER TABLE claims ADD COLUMN repro_branch TEXT')
        if 'repro_seed' not in cols_claims:
            con.execute('ALTER TABLE claims ADD COLUMN repro_seed TEXT')
        cols_metrics = {r['name'] for r in con.execute('PRAGMA table_info(metrics)').fetchall()}
        if 'fmt' not in cols_metrics:
            con.execute("ALTER TABLE metrics ADD COLUMN fmt TEXT DEFAULT ''")
        con.executescript(SCHEMA_V3_SQL)
        _add_col(con, 'hypotheses', 'direction_id', "TEXT DEFAULT ''")
        _add_col(con, 'claims', 'direction_id', "TEXT DEFAULT ''")
        _add_col(con, 'runs', 'script_runs_json', "TEXT DEFAULT '[]'")
        _add_col(con, 'runs', 'diverged_frac', 'REAL')
        con.commit()
    finally:
        con.close()
    return Path(db_path)


def _file_sha256(path):
    p = Path(path)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 18), b''):
            h.update(chunk)
    return h.hexdigest()


def _write_text_atomic(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(text, encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def sync_hypotheses(db_path, pool_path):
    init_db(db_path)
    items = hyp_pool.load_pool(pool_path)
    con = connect(db_path)
    try:
        for it in items:
            con.execute(
                """
                INSERT INTO hypotheses
                  (hyp_id, origin, title, falsifiable_claim, priority_score, elo, status, write_scope, depends_on, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hyp_id) DO UPDATE SET
                  origin=excluded.origin,
                  title=excluded.title,
                  falsifiable_claim=excluded.falsifiable_claim,
                  priority_score=excluded.priority_score,
                  elo=excluded.elo,
                  status=excluded.status,
                  write_scope=excluded.write_scope,
                  depends_on=excluded.depends_on,
                  updated_at=excluded.updated_at
                """,
                (
                    it['hyp_id'],
                    it['origin'],
                    it['title'],
                    it['falsifiable_claim'],
                    float((it.get('priority') or {}).get('score', 0.0)),
                    float((it.get('priority') or {}).get('elo', 1500.0)),
                    it['status'],
                    json.dumps(it.get('write_scope') or [], ensure_ascii=False),
                    json.dumps(it.get('depends_on') or [], ensure_ascii=False),
                    it.get('updated_at') or utc_now(),
                ),
            )
            con.execute('UPDATE hypotheses SET direction_id = ? WHERE hyp_id = ?',
                        (it.get('direction_id') or '', it['hyp_id']))
            for cid in it.get('claim_ids') or []:
                con.execute("UPDATE claims SET direction_id = ? WHERE claim_id = ? AND (direction_id IS NULL OR direction_id = '')",
                            (it.get('direction_id') or '', cid))
        con.commit()
    finally:
        con.close()
    return len(items)


def sync_splits(db_path, splits_path):
    init_db(db_path)
    p = Path(splits_path)
    if not p.is_file():
        return 0
    raw = json.loads(p.read_text(encoding='utf-8-sig'))
    rows = raw.get('assets') if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise ValueError('splits.json 须为数组或含 assets 数组的对象')
    con = connect(db_path)
    try:
        for row in rows:
            ap = str(row.get('asset_path') or row.get('path') or '').strip().replace('\\', '/')
            if not ap:
                continue
            con.execute(
                """
                INSERT INTO data_splits (asset_path, dataset, trained_range, val_range, test_range, sha256, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_path) DO UPDATE SET
                  dataset=excluded.dataset,
                  trained_range=excluded.trained_range,
                  val_range=excluded.val_range,
                  test_range=excluded.test_range,
                  sha256=excluded.sha256,
                  note=excluded.note
                """,
                (
                    ap,
                    str(row.get('dataset') or ''),
                    str(row.get('trained_range') or ''),
                    str(row.get('val_range') or ''),
                    str(row.get('test_range') or ''),
                    row.get('sha256'),
                    str(row.get('note') or ''),
                ),
            )
        con.commit()
    finally:
        con.close()
    return len(rows)


def ingest_iter(db_path, iter_dir, metrics_path=None, *, gate_passed=None, project_root=None):
    """将单轮/单分支的 iter_metrics.json 幂等写入 runs / metrics / verdicts / negatives。"""
    init_db(db_path)
    iter_dir = Path(iter_dir)
    mfile = Path(metrics_path) if metrics_path else (iter_dir / 'iter_metrics.json')
    if not mfile.is_file():
        raise ValueError(f'缺少结构化指标文件：{mfile.as_posix()}')
    data = json.loads(mfile.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('iter_metrics.json 须为 JSON 对象')

    run_id = str(data.get('run_id') or '').strip()
    if not run_id:
        raise ValueError('iter_metrics.json 缺少非空 run_id')
    iter_num = int(data.get('iter_num', 1))
    branch = str(data.get('branch') or 'main').strip()
    role = str(data.get('role') or 'executor').strip()
    if role not in RUN_ROLES:
        raise ValueError(f'无效 role {role!r}，可选 {list(RUN_ROLES)}')
    script_path = str(data.get('script_path') or '').strip().replace('\\', '/')
    script_sha = data.get('script_sha256')
    if not script_sha and script_path:
        base = Path(project_root) if project_root else iter_dir
        cand = Path(script_path) if Path(script_path).is_absolute() else (base / script_path)
        if not cand.is_file():
            cand = iter_dir / script_path
        script_sha = _file_sha256(cand)
    gp = int(bool(gate_passed)) if gate_passed is not None else int(bool(data.get('gate_passed', 0)))
    created_at = str(data.get('created_at') or utc_now())

    con = connect(db_path)
    try:
        con.execute(
            """
            INSERT INTO runs
              (run_id, iter_num, branch, hyp_id, role, model, script_path, script_sha256, git_commit,
               probe_secs, wall_secs, peak_ram_mib, disk_delta_mib, gate_passed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
              iter_num=excluded.iter_num,
              branch=excluded.branch,
              hyp_id=excluded.hyp_id,
              role=excluded.role,
              model=excluded.model,
              script_path=excluded.script_path,
              script_sha256=excluded.script_sha256,
              git_commit=excluded.git_commit,
              probe_secs=excluded.probe_secs,
              wall_secs=excluded.wall_secs,
              peak_ram_mib=excluded.peak_ram_mib,
              disk_delta_mib=excluded.disk_delta_mib,
              gate_passed=excluded.gate_passed,
              created_at=excluded.created_at
            """,
            (
                run_id,
                iter_num,
                branch,
                data.get('hyp_id'),
                role,
                data.get('model'),
                script_path,
                script_sha,
                data.get('git_commit'),
                data.get('probe_secs'),
                data.get('wall_secs'),
                data.get('peak_ram_mib'),
                data.get('disk_delta_mib'),
                gp,
                created_at,
            ),
        )
        sruns = data.get('script_runs') if isinstance(data.get('script_runs'), list) else []
        dfr = data.get('diverged_frac')
        if dfr is None and sruns:
            vals = [float(x.get('diverged_frac')) for x in sruns if isinstance(x, dict) and x.get('diverged_frac') is not None]
            dfr = max(vals) if vals else None
        con.execute('UPDATE runs SET script_runs_json = ?, diverged_frac = ? WHERE run_id = ?',
                    (json.dumps(sruns, ensure_ascii=False), dfr, run_id))
        con.execute('DELETE FROM metrics WHERE run_id = ?', (run_id,))
        metrics = data.get('metrics') or []
        for m in metrics:
            con.execute(
                """
                INSERT INTO metrics
                  (run_id, dataset, split, method, seed, metric_name, value, unit, ci_low, ci_high,
                   is_exploratory, release_key, fmt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    str(m.get('dataset') or 'default'),
                    str(m.get('split') or 'val'),
                    str(m.get('method') or 'default'),
                    str(m.get('seed') if m.get('seed') is not None else '0'),
                    str(m['metric_name']),
                    float(m['value']),
                    str(m.get('unit') or ''),
                    float(m['ci_low']) if m.get('ci_low') is not None else None,
                    float(m['ci_high']) if m.get('ci_high') is not None else None,
                    int(bool(m.get('is_exploratory', False))),
                    m.get('release_key'),
                    str(m.get('fmt') or ''),
                ),
            )
        con.execute('DELETE FROM verdicts WHERE run_id = ?', (run_id,))
        verdicts = data.get('verdicts') or []
        for v in verdicts:
            con.execute(
                """
                INSERT INTO verdicts
                  (run_id, criterion_id, prereg_text, threshold_expr, observed_value, passed)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    str(v['criterion_id']),
                    str(v.get('prereg_text') or ''),
                    str(v.get('threshold_expr') or ''),
                    float(v['observed_value']) if v.get('observed_value') is not None else None,
                    int(bool(v.get('passed', False))),
                ),
            )
        negatives = data.get('negatives') or []
        for neg in negatives:
            con.execute(
                """
                INSERT INTO negatives
                  (neg_id, claim_id, run_id, title, failure_condition, root_cause, avoid_keywords, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(neg_id) DO UPDATE SET
                  claim_id=excluded.claim_id,
                  run_id=excluded.run_id,
                  title=excluded.title,
                  failure_condition=excluded.failure_condition,
                  root_cause=excluded.root_cause,
                  avoid_keywords=excluded.avoid_keywords
                """,
                (
                    str(neg['neg_id']),
                    neg.get('claim_id'),
                    run_id,
                    str(neg.get('title') or ''),
                    str(neg.get('failure_condition') or ''),
                    str(neg.get('root_cause') or ''),
                    ','.join(neg['avoid_keywords']) if isinstance(neg.get('avoid_keywords'), list) else str(neg.get('avoid_keywords') or ''),
                    str(neg.get('created_at') or created_at),
                ),
            )
        con.commit()
    finally:
        con.close()
    return {
        'run_id': run_id,
        'metrics_count': len(metrics),
        'verdicts_count': len(verdicts),
        'negatives_count': len(negatives),
        'gate_passed': bool(gp),
    }


def _run_branches_and_seeds(con, run_ids):
    branches, seeds = set(), set()
    for rid in run_ids or ():
        row = con.execute('SELECT branch FROM runs WHERE run_id = ?', (rid,)).fetchone()
        if row and row['branch']:
            branches.add(str(row['branch']))
        for m in con.execute('SELECT DISTINCT seed FROM metrics WHERE run_id = ?', (rid,)).fetchall():
            if m['seed'] is not None:
                seeds.add(str(m['seed']))
    return branches, seeds


def _check_independent_repro(con, evidence_runs, repro_run_id, repro_branch='', repro_seed=''):
    """核验复现运行确实通过了门禁，且与原证据运行相比来自另一分支或另一种子。"""
    if not repro_run_id:
        return False, '缺少 repro_run_id'
    row = con.execute('SELECT run_id, branch, role, gate_passed FROM runs WHERE run_id = ?', (repro_run_id,)).fetchone()
    if row is None:
        return False, f'复现运行 {repro_run_id} 未入库'
    if not row['gate_passed']:
        return False, f'复现运行 {repro_run_id} 未通过门禁'
    if repro_run_id in set(evidence_runs or ()):
        return False, '复现运行不能与原始证据运行为同一次 run_id'
    orig_branches, orig_seeds = _run_branches_and_seeds(con, evidence_runs)
    rb = str(repro_branch or row['branch'] or '').strip()
    r_seeds = {str(m['seed']) for m in con.execute('SELECT DISTINCT seed FROM metrics WHERE run_id = ?', (repro_run_id,)).fetchall()}
    if repro_seed:
        r_seeds.add(str(repro_seed))
    diff_branch = bool(rb) and (not orig_branches or rb not in orig_branches)
    diff_seed = bool(r_seeds) and (not orig_seeds or bool(r_seeds - orig_seeds))
    if not (diff_branch or diff_seed):
        return False, f'独立复现须由另一分支或另一种子完成（原分支={sorted(orig_branches)}，原种子={sorted(orig_seeds)}；复现分支={rb}，复现种子={sorted(r_seeds)}）'
    return True, 'ok'


def upsert_claim(db_path, claim, *, require_repro=True):
    """写入或更新审核结论；当 require_repro=True 且目标状态为 confirmed 时强制校验独立复现。"""
    init_db(db_path)
    cid = str(claim.get('claim_id') or '').strip()
    status = str(claim.get('status') or 'preliminary').strip()
    if not cid:
        raise ValueError('claim_id 不能为空')
    if status not in CLAIM_STATUSES:
        raise ValueError(f'无效结论状态 {status!r}，可选 {list(CLAIM_STATUSES)}')
    evidence_runs = list(claim.get('evidence_runs') or [])
    metric_keys = list(claim.get('metric_keys') or [])

    con = connect(db_path)
    try:
        existing = con.execute('SELECT * FROM claims WHERE claim_id = ?', (cid,)).fetchone()
        repro_verified = int(bool(claim.get('repro_verified', existing['repro_verified'] if existing else 0)))
        repro_run_id = claim.get('repro_run_id') or (existing['repro_run_id'] if existing else None)
        repro_branch = claim.get('repro_branch') or (existing['repro_branch'] if existing else None)
        repro_seed = claim.get('repro_seed') or (existing['repro_seed'] if existing else None)

        if status == 'confirmed' and require_repro:
            if not repro_verified or not repro_run_id:
                raise ValueError(f'CLAIM_CONFIRM_REFUSED: {cid} 升格 confirmed 前必须先通过独立复现关卡（repro_runner.py）')
            ok, reason = _check_independent_repro(con, evidence_runs, repro_run_id, repro_branch or '', repro_seed or '')
            if not ok:
                raise ValueError(f'CLAIM_CONFIRM_REFUSED: {cid} {reason}')

        now = utc_now()
        con.execute(
            """
            INSERT INTO claims
              (claim_id, topic, statement, condition_scope, evidence_runs, metric_keys, status,
               repro_verified, repro_run_id, repro_branch, repro_seed, superseded_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(claim_id) DO UPDATE SET
              topic=excluded.topic,
              statement=excluded.statement,
              condition_scope=excluded.condition_scope,
              evidence_runs=excluded.evidence_runs,
              metric_keys=excluded.metric_keys,
              status=excluded.status,
              repro_verified=excluded.repro_verified,
              repro_run_id=excluded.repro_run_id,
              repro_branch=excluded.repro_branch,
              repro_seed=excluded.repro_seed,
              superseded_by=excluded.superseded_by,
              updated_at=excluded.updated_at
            """,
            (
                cid,
                str(claim.get('topic') or 'general'),
                str(claim.get('statement') or ''),
                str(claim.get('condition_scope') or ''),
                json.dumps(evidence_runs, ensure_ascii=False),
                json.dumps(metric_keys, ensure_ascii=False),
                status,
                repro_verified,
                repro_run_id,
                repro_branch,
                repro_seed,
                claim.get('superseded_by'),
                now,
            ),
        )
        con.commit()
    finally:
        con.close()
    return {'claim_id': cid, 'status': status, 'repro_verified': bool(repro_verified), 'repro_run_id': repro_run_id}


def record_repro_pass(db_path, claim_id, repro_run_id, *, repro_branch='', repro_seed='', promote=False):
    """登记某结论已通过独立复现（核验另一分支或另一种子），可选顺带升格 confirmed。"""
    init_db(db_path)
    con = connect(db_path)
    try:
        row = con.execute('SELECT * FROM claims WHERE claim_id = ?', (claim_id,)).fetchone()
        if row is None:
            raise ValueError(f'结论不存在：{claim_id}')
        evidence_runs = json.loads(row['evidence_runs'] or '[]')
        ok, reason = _check_independent_repro(con, evidence_runs, repro_run_id, repro_branch, repro_seed)
        if not ok:
            raise ValueError(f'REPRO_VERIFY_REFUSED: {claim_id} {reason}')
        new_status = 'confirmed' if promote else row['status']
        con.execute(
            """
            UPDATE claims
            SET repro_verified = 1, repro_run_id = ?, repro_branch = ?, repro_seed = ?,
                status = ?, updated_at = ?
            WHERE claim_id = ?
            """,
            (repro_run_id, repro_branch or None, repro_seed or None, new_status, utc_now(), claim_id),
        )
        con.commit()
    finally:
        con.close()
    return {'claim_id': claim_id, 'repro_verified': True, 'repro_run_id': repro_run_id, 'status': new_status}


def query_run_metrics(db_path, run_id=None):
    if not Path(db_path).is_file():
        return []
    con = connect(db_path)
    try:
        if run_id:
            rows = con.execute('SELECT * FROM metrics WHERE run_id = ? ORDER BY id', (run_id,)).fetchall()
        else:
            rows = con.execute('SELECT * FROM metrics ORDER BY id').fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def query_data_splits(db_path):
    if not Path(db_path).is_file():
        return []
    con = connect(db_path)
    try:
        rows = con.execute('SELECT * FROM data_splits ORDER BY asset_path').fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def check_maturity(db_path, *, min_confirmed=3, min_retro_rounds=1, require_repro=True):
    """评估是否达到转论文写作门槛（为二期 paper_gate.py 预留标准结构化接口）。"""
    if not Path(db_path).is_file():
        return {
            'ready': False,
            'confirmed_count': 0,
            'repro_confirmed_count': 0,
            'retro_rounds': 0,
            'negatives_count': 0,
            'missing': [f'结果库尚未建立，需至少 {min_confirmed} 条已复现 confirmed 结论'],
        }
    con = connect(db_path)
    try:
        confirmed = con.execute(
            "SELECT claim_id, repro_verified FROM claims WHERE status = 'confirmed' AND (superseded_by IS NULL OR superseded_by = '')"
        ).fetchall()
        repro_confirmed = [r['claim_id'] for r in confirmed if r['repro_verified']]
        retro_rounds = con.execute("SELECT COUNT(*) AS c FROM runs WHERE role = 'retro' AND gate_passed = 1").fetchone()['c']
        neg_count = con.execute('SELECT COUNT(*) AS c FROM negatives').fetchone()['c']
        by_dir = {}
        for r in con.execute("SELECT COALESCE(direction_id, '') AS d, status, repro_verified FROM claims "
                             "WHERE superseded_by IS NULL OR superseded_by = ''").fetchall():
            e = by_dir.setdefault(r['d'] or '(未分方向)', {'confirmed': 0, 'repro_confirmed': 0, 'preliminary': 0, 'refuted': 0})
            if r['status'] in e:
                e[r['status']] += 1
            if r['status'] == 'confirmed' and r['repro_verified']:
                e['repro_confirmed'] += 1
    finally:
        con.close()
    eligible = len(repro_confirmed) if require_repro else len(confirmed)
    missing = []
    if eligible < int(min_confirmed):
        missing.append(f'已复现 confirmed 结论不足（当前 {eligible}，门槛 {min_confirmed}）')
    if retro_rounds < int(min_retro_rounds):
        missing.append(f'已完成复盘轮不足（当前 {retro_rounds}，门槛 {min_retro_rounds}）')
    return {
        'ready': not missing,
        'confirmed_count': len(confirmed),
        'repro_confirmed_count': len(repro_confirmed),
        'confirmed_ids': [r['claim_id'] for r in confirmed],
        'repro_confirmed_ids': repro_confirmed,
        'retro_rounds': int(retro_rounds),
        'negatives_count': int(neg_count),
        'by_direction': by_dir,
        'missing': missing,
    }


def build_digest(db_path, *, pool_path=None, max_chars=8000, keywords=(), last_gate_report=None, out_path=None):
    """生成定长（<= max_chars）结构化上下文摘要，避免长日志挤占模型上下文。"""
    init_db(db_path)
    con = connect(db_path)
    try:
        confirmed = con.execute(
            "SELECT claim_id, status, topic, statement, repro_verified FROM claims WHERE status IN ('confirmed', 'conditional') ORDER BY claim_id"
        ).fetchall()
        prelim = con.execute(
            "SELECT claim_id, topic, statement, updated_at FROM claims WHERE status = 'preliminary' ORDER BY updated_at DESC LIMIT 8"
        ).fetchall()
        negs = con.execute(
            'SELECT neg_id, title, failure_condition, avoid_keywords FROM negatives ORDER BY created_at DESC'
        ).fetchall()
        run_stats = con.execute(
            'SELECT COUNT(*) AS n, SUM(CASE WHEN gate_passed=1 THEN 1 ELSE 0 END) AS ok, MAX(iter_num) AS mx FROM runs'
        ).fetchone()
    finally:
        con.close()

    kw_low = [str(k).strip().lower() for k in (keywords or ()) if str(k).strip()]
    if kw_low:
        scored_negs = sorted(
            negs,
            key=lambda r: (
                -sum(1 for k in kw_low if k in (f'{r["title"]} {r["avoid_keywords"]} {r["failure_condition"]}').lower()),
                r['neg_id'],
            ),
        )[:8]
    else:
        scored_negs = list(negs)[:8]

    lines = [
        '# 自主迭代上下文摘要（自动生成，不手改）',
        '',
        f'- 累计运行：{run_stats["n"] or 0} 次（门禁通过 {run_stats["ok"] or 0} 次，最高轮次 {run_stats["mx"] or 0}）',
        '',
        '## 已确认 / 附条件结论',
    ]
    if not confirmed:
        lines.append('- （暂无）')
    for c in confirmed:
        rv = '已复现' if c['repro_verified'] else '未复现'
        lines.append(f'- [{c["status"]}/{rv}] {c["claim_id"]}（{c["topic"]}）：{c["statement"]}')

    lines += ['', '## 最近初步支持结论（preliminary）']
    if not prelim:
        lines.append('- （暂无）')
    for c in prelim:
        lines.append(f'- [preliminary] {c["claim_id"]}（{c["topic"]}）：{c["statement"]}')

    lines += ['', '## 相关负结果与避坑提示（Top-8）']
    if not scored_negs:
        lines.append('- （暂无）')
    for n in scored_negs:
        lines.append(f'- {n["neg_id"]}｜{n["title"]}（失效条件：{n["failure_condition"]}；关键词：{n["avoid_keywords"]}）')

    if pool_path and Path(pool_path).is_file():
        items = hyp_pool.load_pool(pool_path)
        active = [x for x in items if x['status'] in ('queued', 'blocked', 'running')]
        active.sort(key=hyp_pool.rank_key)
        lines += ['', '## 假设池 Top-6（queued/blocked/running）']
        if not active:
            lines.append('- （当前无待执行假设）')
        for h in active[:6]:
            blk = f'｜阻塞：{h["blocked_reason"]}' if h.get('blocked_reason') else ''
            lines.append(
                f'- [{h["status"]}] {h["hyp_id"]} ({h["origin"]}, score={hyp_pool.effective_score(h)}, '
                f'scope={h["write_scope"]}){blk}：{h["title"]}'
            )

    # v3：方向组合、经验召回、未闭环检索
    try:
        con = connect(db_path)
        dirs = con.execute('SELECT direction_id, name, status, quota_slots, weight, stalled_cycles FROM directions ORDER BY direction_id').fetchall()
        pend = con.execute("SELECT req_id, trigger_type, direction_id FROM search_logs WHERE status NOT IN ('closed', 'ingested') ORDER BY req_id").fetchall()
        con.close()
    except sqlite3.Error:
        dirs, pend = [], []
    if dirs:
        lines += ['', '## 方向组合状态与剩余配额']
        for d in dirs:
            lines.append(f'- {d["direction_id"]} {d["name"]}：{d["status"]}，配额 {d["quota_slots"]} 槽，权重 {d["weight"]}，停滞周期 {d["stalled_cycles"]}')
    try:
        import lesson_mgr  # noqa: E402
        kws = list(kw_low)
        if pool_path and Path(pool_path).is_file():
            for h in [x for x in hyp_pool.load_pool(pool_path) if x['status'] == 'queued'][:6]:
                kws.append(h['title'])
        rec = lesson_mgr.recall(db_path, kws, top_k=5, bump=False) if kws else []
    except Exception:  # noqa: BLE001 — 召回失败不影响摘要
        rec = []
    if rec:
        lines += ['', '## 历史经验召回（有效范式与必检避坑 Top-5）']
        for r in rec:
            lines.append(f'- [{r["polarity"]}] {r["lesson_id"]}：{r["action_rule"]}')
    if pend:
        lines += ['', '## 未闭环检索工单']
        for r in pend:
            lines.append(f'- {r["req_id"]}（{r["trigger_type"]}，方向 {r["direction_id"] or "-"}）')

    if last_gate_report and Path(last_gate_report).is_file():
        try:
            rep = json.loads(Path(last_gate_report).read_text(encoding='utf-8-sig'))
            lines += ['', '## 上轮机械门禁摘要']
            lines.append(f'- passed={rep.get("passed")}；硬失败={len(rep.get("hard_failures") or [])}；告警={len(rep.get("warnings") or [])}')
            for hf in (rep.get('hard_failures') or [])[:5]:
                lines.append(f'  - [HARD] {hf}')
            for w in (rep.get('warnings') or [])[:5]:
                lines.append(f'  - [WARN] {w}')
        except (OSError, ValueError):
            pass

    text = '\n'.join(lines) + '\n'
    limit = max(256, int(max_chars))
    if len(text) > limit:
        suffix = '\n...(已按 max_chars 截断，细查请用 results_db.py 查询)\n'
        text = text[: max(0, limit - len(suffix))] + suffix
    if out_path:
        _write_text_atomic(out_path, text)
    return text


def render_summary(db_path, out_path):
    """由结果库生成可读版 结论汇总.md 视图。"""
    init_db(db_path)
    con = connect(db_path)
    try:
        claims = con.execute('SELECT * FROM claims ORDER BY claim_id').fetchall()
        negs = con.execute('SELECT * FROM negatives ORDER BY neg_id').fetchall()
    finally:
        con.close()

    lines = [
        '# 结论汇总（由 results_db.py 生成）',
        '',
        '## 审核结论总表',
        '',
        '| 编号 | 状态 | 独立复现 | 话题 | 结论表述 | 适用边界 | 证据运行 |',
        '|---|---|---|---|---|---|---|',
    ]
    if not claims:
        lines.append('| — | — | — | — | （暂无审核结论） | — | — |')
    for c in claims:
        ev = ', '.join(json.loads(c['evidence_runs'] or '[]'))
        rv = f'是（{c["repro_run_id"]}）' if c['repro_verified'] else '否'
        sup = f'（已被 {c["superseded_by"]} 推翻）' if c['superseded_by'] else ''
        lines.append(
            f'| {c["claim_id"]} | {c["status"]} | {rv} | {c["topic"]} | {c["statement"]}{sup} | {c["condition_scope"] or "—"} | {ev or "—"} |'
        )
    lines += [
        '',
        '## 负结果档案',
        '',
        '| 编号 | 标题 | 失效条件 | 根因 | 避坑关键词 | 来源运行 |',
        '|---|---|---|---|---|---|',
    ]
    if not negs:
        lines.append('| — | （暂无负结果） | — | — | — | — |')
    for n in negs:
        lines.append(
            f'| {n["neg_id"]} | {n["title"]} | {n["failure_condition"]} | {n["root_cause"]} | {n["avoid_keywords"]} | {n["run_id"]} |'
        )
    text = '\n'.join(lines) + '\n'
    _write_text_atomic(out_path, text)
    return text


def export_release(db_path, out_path, *, statuses=('confirmed', 'conditional'), only_repro_verified=True):
    """导出为 modules/release/tools/release.py make --values 可直接消费的标准 JSON。"""
    init_db(db_path)
    st_list = [s.strip() for s in statuses if s.strip()]
    con = connect(db_path)
    try:
        placeholders = ','.join('?' for _ in st_list)
        claims = con.execute(
            f'SELECT * FROM claims WHERE status IN ({placeholders}) ORDER BY claim_id',
            tuple(st_list),
        ).fetchall()
        exported = {}
        for c in claims:
            if c['status'] == 'confirmed' and only_repro_verified and not c['repro_verified']:
                continue
            keys = json.loads(c['metric_keys'] or '[]')
            ev_runs = json.loads(c['evidence_runs'] or '[]')
            for rk in keys:
                if ev_runs:
                    ph = ','.join('?' for _ in ev_runs)
                    row = con.execute(
                        f'SELECT * FROM metrics WHERE release_key = ? AND run_id IN ({ph}) ORDER BY id DESC LIMIT 1',
                        (rk, *ev_runs),
                    ).fetchone()
                else:
                    row = con.execute(
                        'SELECT * FROM metrics WHERE release_key = ? ORDER BY id DESC LIMIT 1',
                        (rk,),
                    ).fetchone()
                if row is None:
                    continue
                entry = {
                    'value': row['value'],
                    'source': f'{row["run_id"]} / {c["claim_id"]}',
                    'label': f'{row["dataset"]} {row["method"]} {row["metric_name"]}',
                }
                if row['unit']:
                    entry['unit'] = row['unit']
                if row['fmt']:
                    entry['fmt'] = row['fmt']
                exported[rk] = entry
    finally:
        con.close()
    _write_text_atomic(out_path, json.dumps(exported, ensure_ascii=False, indent=2) + '\n')
    return exported


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v2 结构化实验结果库（SQLite）')
    ap.add_argument('--db', default='auto/results.sqlite', help='SQLite 文件路径')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sub.add_parser('init', help='初始化结果库表结构')

    p_ing = sub.add_parser('ingest', help='将单轮 iter_metrics.json 入库')
    p_ing.add_argument('--iter-dir', required=True)
    p_ing.add_argument('--metrics', help='指定 iter_metrics.json 路径（缺省 <iter-dir>/iter_metrics.json）')
    p_ing.add_argument('--gate-passed', choices=['true', 'false'])
    p_ing.add_argument('--project-root')

    p_sh = sub.add_parser('sync-hypotheses', help='同步 hypotheses.jsonl 到 SQLite')
    p_sh.add_argument('--pool', required=True)

    p_ss = sub.add_parser('sync-splits', help='同步 splits.json 到 data_splits 表')
    p_ss.add_argument('--splits', required=True)

    p_cl = sub.add_parser('upsert-claim', help='登记或更新结论（升格 confirmed 受独立复现约束）')
    p_cl.add_argument('--file', required=True, help='结论 JSON 文件')
    p_cl.add_argument('--no-repro-check', action='store_true')

    p_dig = sub.add_parser('digest', help='生成定长上下文摘要')
    p_dig.add_argument('--pool')
    p_dig.add_argument('--max-chars', type=int, default=8000)
    p_dig.add_argument('--keyword', action='append', default=[])
    p_dig.add_argument('--last-gate')
    p_dig.add_argument('--out')

    p_sum = sub.add_parser('render-summary', help='生成 结论汇总.md 视图')
    p_sum.add_argument('--out', required=True)

    p_exp = sub.add_parser('export-release', help='导出 modules/release 兼容的值文件')
    p_exp.add_argument('--status', default='confirmed,conditional')
    p_exp.add_argument('--include-unverified', action='store_true')
    p_exp.add_argument('--out', required=True)

    p_mat = sub.add_parser('check-maturity', help='检查是否达到转写作门槛')
    p_mat.add_argument('--min-confirmed', type=int, default=3)
    p_mat.add_argument('--min-retro-rounds', type=int, default=1)
    p_mat.add_argument('--no-repro-check', action='store_true')

    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    try:
        if args.cmd == 'init':
            init_db(args.db)
            print(json.dumps({'ok': True, 'db': Path(args.db).as_posix()}, ensure_ascii=False))
            return 0
        if args.cmd == 'ingest':
            gp = None if args.gate_passed is None else (args.gate_passed == 'true')
            res = ingest_iter(args.db, args.iter_dir, args.metrics, gate_passed=gp, project_root=args.project_root)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == 'sync-hypotheses':
            n = sync_hypotheses(args.db, args.pool)
            print(json.dumps({'synced': n}, ensure_ascii=False))
            return 0
        if args.cmd == 'sync-splits':
            n = sync_splits(args.db, args.splits)
            print(json.dumps({'synced': n}, ensure_ascii=False))
            return 0
        if args.cmd == 'upsert-claim':
            obj = json.loads(Path(args.file).read_text(encoding='utf-8-sig'))
            res = upsert_claim(args.db, obj, require_repro=not args.no_repro_check)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == 'digest':
            txt = build_digest(
                args.db,
                pool_path=args.pool,
                max_chars=args.max_chars,
                keywords=args.keyword,
                last_gate_report=args.last_gate,
                out_path=args.out,
            )
            if not args.out:
                print(txt)
            else:
                print(json.dumps({'out': Path(args.out).as_posix(), 'chars': len(txt)}, ensure_ascii=False))
            return 0
        if args.cmd == 'render-summary':
            txt = render_summary(args.db, args.out)
            print(json.dumps({'out': Path(args.out).as_posix(), 'chars': len(txt)}, ensure_ascii=False))
            return 0
        if args.cmd == 'export-release':
            sts = [x.strip() for x in args.status.split(',') if x.strip()]
            exp = export_release(args.db, args.out, statuses=sts, only_repro_verified=not args.include_unverified)
            print(json.dumps({'out': Path(args.out).as_posix(), 'keys': len(exp)}, ensure_ascii=False))
            return 0
        if args.cmd == 'check-maturity':
            res = check_maturity(
                args.db,
                min_confirmed=args.min_confirmed,
                min_retro_rounds=args.min_retro_rounds,
                require_repro=not args.no_repro_check,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res['ready'] else 2
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f'RESULTS_DB_ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
