"""autoloop v3 经验沉淀与召回（lesson_mgr，纯 Python 标准库）。

双层存储：
- 人读真值层：knowledge/entries/<lesson_id>.md（遵守 knowledge/SCHEMA.md；有效范式用 kind=procedure，
  白跑/失效教训用 kind=incident 并写齐 现象/根因/修法/怎么防 四节）；
- 机读索引层：auto/results.sqlite 的 lessons 表（results_db.init_db 建表）。

子命令：
  register     --file <lesson.json> [--kb-entries knowledge/entries] --db auto/results.sqlite
  recall       --db ... --keyword <k> [--keyword ...] [--top-k 5] [--json] [--no-bump]
  score-adjust --pool auto/hypotheses.jsonl --db ...      按命中经验写 lesson_delta / pitfall_warnings
  audit-prereg --iter-dir <dir> --db ... [--cpu-total 6] [--guard-hint cpu_guard|cpulimit|throttle]
  extract      --iter-dir <dir> --db ... --out <draft.json>   从门禁/复现/裁定产物生成经验草稿（交监督确认）

经验 JSON 字段：lesson_id, title, category, polarity, scope_level, trigger_keywords, precondition,
action_rule, gate_check_id, priority_delta, evidence_runs, sources[{path,heading,quote,evidence}],
以及正文字段 phenomenon/root_cause/fix/prevent（pitfall）或 conclusion/applicability（effective）。
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

CATEGORIES = ('hypothesis_pattern', 'experiment_design', 'criterion_design', 'numeric_sim', 'resource_guard', 'perception_cue')
POLARITIES = ('effective', 'pitfall')
SCOPE_LEVELS = ('template_generic', 'project_specific')
DELTA_MIN, DELTA_MAX = -2.0, 1.5
ID_RE = re.compile(r'^lesson-[a-z0-9]+(-[a-z0-9]+)*$')


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _connect(db_path):
    import results_db  # 延迟导入，避免循环
    results_db.init_db(db_path)
    return results_db.connect(db_path)


def validate_lesson(les):
    errs = []
    lid = str(les.get('lesson_id') or '')
    if not ID_RE.match(lid):
        errs.append(f'lesson_id 须形如 lesson-<小写短横线>：{lid!r}')
    if les.get('category') not in CATEGORIES:
        errs.append(f'category 须为 {CATEGORIES}')
    if les.get('polarity') not in POLARITIES:
        errs.append(f'polarity 须为 {POLARITIES}')
    if les.get('scope_level', 'project_specific') not in SCOPE_LEVELS:
        errs.append(f'scope_level 须为 {SCOPE_LEVELS}')
    if not les.get('trigger_keywords'):
        errs.append('trigger_keywords 不能为空')
    if not str(les.get('action_rule') or '').strip():
        errs.append('action_rule 不能为空')
    if not str(les.get('title') or '').strip():
        errs.append('title 不能为空')
    d = float(les.get('priority_delta', 0.0))
    if not (DELTA_MIN <= d <= DELTA_MAX):
        errs.append(f'priority_delta 须在 [{DELTA_MIN}, {DELTA_MAX}]')
    if not les.get('sources'):
        errs.append('sources 至少一条（path/heading/quote/evidence）')
    if les.get('polarity') == 'pitfall':
        for k in ('phenomenon', 'root_cause', 'fix', 'prevent'):
            if not str(les.get(k) or '').strip():
                errs.append(f'pitfall 经验须填 {k}（对应 incident 四节）')
    return errs


def render_entry(les, *, today=None):
    today = today or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    pit = les['polarity'] == 'pitfall'
    meta = {
        'id': les['lesson_id'],
        'title': les['title'],
        'kind': 'incident' if pit else 'procedure',
        'status': 'confirmed',
        'scope': list(les.get('scope') or ['autoloop', '项目专有' if les.get('scope_level') == 'project_specific' else '通用方法学']),
        'aliases': list(dict.fromkeys(list(les.get('aliases') or []) + list(les.get('trigger_keywords') or [])))[:12],
        'tags': ['autoloop-lesson', f'polarity:{les["polarity"]}', f'cat:{les["category"]}', f'scope:{les.get("scope_level", "project_specific")}'],
        'updated': today,
        'sources': les['sources'],
        'relations': list(les.get('relations') or []),
    }
    if les.get('decisions'):
        meta['decisions'] = les['decisions']
    if les.get('code_refs'):
        meta['code_refs'] = les['code_refs']
    lines = ['---', json.dumps(meta, ensure_ascii=False, indent=2), '---']
    if pit:
        lines += ['# 现象', les['phenomenon'].strip(), '', '# 根因', les['root_cause'].strip(), '',
                  '# 修法', les['fix'].strip(), '', '# 怎么防', les['prevent'].strip()]
    else:
        lines += ['# 结论', str(les.get('conclusion') or les['action_rule']).strip()]
        if les.get('applicability'):
            lines += ['', '# 适用与例外', les['applicability'].strip()]
    lines += ['', '# 规划动作', f'- 前提：{les.get("precondition") or "来源未说明"}', f'- 动作：{les["action_rule"]}',
              f'- 门禁：{les.get("gate_check_id") or "无（仅软召回）"}；优先级修正 {float(les.get("priority_delta", 0.0)):+.1f}']
    return '\n'.join(lines) + '\n'


def register(les, *, db_path, kb_entries=None, write_entry=True):
    errs = validate_lesson(les)
    if errs:
        raise ValueError('；'.join(errs))
    kb_path = ''
    if write_entry and kb_entries:
        p = Path(kb_entries) / f'{les["lesson_id"]}.md'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render_entry(les), encoding='utf-8', newline='\n')
        kb_path = p.as_posix()
    con = _connect(db_path)
    try:
        con.execute(
            """INSERT INTO lessons (lesson_id, kb_path, category, polarity, scope_level, trigger_keywords_json, precondition,
                 action_rule, gate_check_id, priority_delta, evidence_runs_json, status, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
               ON CONFLICT(lesson_id) DO UPDATE SET kb_path=excluded.kb_path, category=excluded.category,
                 polarity=excluded.polarity, scope_level=excluded.scope_level, trigger_keywords_json=excluded.trigger_keywords_json,
                 precondition=excluded.precondition, action_rule=excluded.action_rule, gate_check_id=excluded.gate_check_id,
                 priority_delta=excluded.priority_delta, evidence_runs_json=excluded.evidence_runs_json, updated_at=excluded.updated_at""",
            (les['lesson_id'], kb_path, les['category'], les['polarity'], les.get('scope_level', 'project_specific'),
             json.dumps(les['trigger_keywords'], ensure_ascii=False), les.get('precondition', ''), les['action_rule'],
             les.get('gate_check_id', ''), float(les.get('priority_delta', 0.0)),
             json.dumps(les.get('evidence_runs') or [], ensure_ascii=False), utc_now()))
        con.commit()
    finally:
        con.close()
    return {'lesson_id': les['lesson_id'], 'kb_path': kb_path}


def _load_lessons(db_path):
    con = _connect(db_path)
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM lessons WHERE status != 'historical'").fetchall()]
    finally:
        con.close()
    for r in rows:
        r['trigger_keywords'] = json.loads(r.get('trigger_keywords_json') or '[]')
    return rows


def match_count(lesson, text):
    low = str(text or '').lower()
    return sum(1 for k in lesson['trigger_keywords'] if str(k).strip() and str(k).lower() in low)


def recall(db_path, keywords, *, top_k=5, bump=True):
    text = ' '.join(str(k) for k in (keywords or []))
    scored = []
    for les in _load_lessons(db_path):
        n = match_count(les, text)
        if n > 0:
            scored.append((n, les))
    scored.sort(key=lambda t: (-t[0], -int(t[1].get('hit_count') or 0), t[1]['lesson_id']))
    out = [dict(les, matched=n) for n, les in scored[:max(1, int(top_k))]]
    if bump and out:
        con = _connect(db_path)
        try:
            for les in out:
                con.execute('UPDATE lessons SET hit_count = hit_count + 1 WHERE lesson_id = ?', (les['lesson_id'],))
            con.commit()
        finally:
            con.close()
    return out


def hypothesis_delta(hyp, lessons):
    """返回 (delta, pitfall_warnings)。pitfall 命中且假设未在 lesson_refs 声明规避 → 负分；effective 命中 → 正分。"""
    text = f'{hyp.get("title", "")} {hyp.get("falsifiable_claim", "")}'
    refs = set(hyp.get('lesson_refs') or [])
    delta, warns = 0.0, []
    for les in lessons:
        if match_count(les, text) == 0:
            continue
        d = float(les.get('priority_delta') or 0.0)
        if les['polarity'] == 'pitfall':
            if les['lesson_id'] in refs:
                continue
            warns.append(les['lesson_id'])
            delta += min(0.0, d)
        else:
            delta += max(0.0, d)
    return round(min(DELTA_MAX, max(DELTA_MIN, delta)), 3), warns


def score_adjust(pool_path, db_path):
    import hyp_pool
    items = hyp_pool.load_pool(pool_path)
    lessons = _load_lessons(db_path)
    changed = []
    for h in items:
        if h['status'] not in ('proposed', 'queued', 'blocked'):
            continue
        d, w = hypothesis_delta(h, lessons)
        if d != h.get('lesson_delta') or w != h.get('pitfall_warnings'):
            h['lesson_delta'], h['pitfall_warnings'] = d, w
            h['updated_at'] = utc_now()
            changed.append({'hyp_id': h['hyp_id'], 'lesson_delta': d, 'pitfall_warnings': w})
    hyp_pool.save_pool(pool_path, items)
    return changed


POOL_RE = re.compile(r'\b(multiprocessing\.Pool|Pool\(|ProcessPoolExecutor|import[^\n]*\bPool\b)')
PROCS_DEFAULT_RE = re.compile(r'--procs["\']\s*,\s*type=int\s*,\s*default=(\d+)')


def audit_prereg(iter_dir, *, cpu_total=6, guard_hint='cpu_guard|cpulimit|throttle'):
    """预登记与脚本静态自检（对应 G-PREREG / G-RES 的轻量版，供执行前自查）。返回 {hard:[], soft:[]}。"""
    d = Path(iter_dir)
    hard, soft = [], []
    reg = d / '判定标准_事先登记.md'
    if not reg.is_file():
        hard.append('缺少 判定标准_事先登记.md')
    else:
        t = reg.read_text(encoding='utf-8-sig')
        if not re.search(r'repro_tolerance_basis|复现容差依据', t):
            hard.append('事先登记缺复现容差依据（repro_tolerance_basis / 复现容差依据）—— 见 lesson-repro-variance-based-tol')
        if re.search(r'argmax|最优档|网格最优', t) and not re.search(r'质心|centroid|平台', t):
            hard.append('判据用到网格最优点却未声明平台稳健统计 —— 见 lesson-criterion-no-raw-argmax')
        if re.search(r'对照|control', t) and not re.search(r'发散率|diverged', t):
            soft.append('有对照组但未写对照发散率上限 —— 见 lesson-control-divergence-invalid')
    ghint = re.compile(guard_hint)
    for py in sorted(d.rglob('*.py')):
        src = py.read_text(encoding='utf-8-sig', errors='replace')
        if not POOL_RE.search(src):
            continue
        if not ghint.search(src):
            hard.append(f'{py.name} 使用进程池但未导入限流护栏（{guard_hint}）—— 见 lesson-cpu-parallel-cap')
        m = PROCS_DEFAULT_RE.search(src)
        if m and int(m.group(1)) > int(cpu_total):
            hard.append(f'{py.name} --procs 默认 {m.group(1)} 超过上限 {cpu_total}')
    return {'hard': hard, 'soft': soft, 'passed': not hard}


def extract(iter_dir):
    """从一个分支目录的门禁报告、复现报告、结论裁定生成经验草稿（只出草稿，监督确认后再 register）。"""
    d = Path(iter_dir)
    drafts = []

    def _j(p):
        try:
            return json.loads(Path(p).read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            return None
    g = _j(d / 'gate_report.json') or {}
    for w in g.get('warnings') or []:
        drafts.append({'trigger': 'gate_warning', 'text': w, 'suggest_category': 'resource_guard' if '壁钟' in w or 'CPU' in w else 'experiment_design'})
    for h in g.get('hard_failures') or []:
        drafts.append({'trigger': 'gate_hard_failure', 'text': h, 'suggest_category': 'experiment_design'})
    m = _j(d / 'iter_metrics.json') or {}
    for v in m.get('verdicts') or []:
        if str(v.get('verdict') or v.get('status') or '').lower() in ('refuted', 'fail', 'failed'):
            drafts.append({'trigger': 'refuted', 'text': f'{v.get("criterion_id") or v.get("id")}: {v.get("note") or v.get("detail") or ""}',
                           'suggest_category': 'hypothesis_pattern'})
    sr = m.get('script_runs') or []
    for s in sr:
        if float(s.get('diverged_frac') or 0) > 0.2:
            drafts.append({'trigger': 'divergence', 'text': f'{s.get("script")} 发散率 {s.get("diverged_frac")}', 'suggest_category': 'numeric_sim'})
    for rp in sorted(d.glob('repro*/repro_report.json')) + ([d / 'repro_report.json'] if (d / 'repro_report.json').is_file() else []):
        r = _j(rp) or {}
        if r and not r.get('passed', True):
            bad = [c['metric'] for c in r.get('comparisons') or [] if not c.get('passed')]
            drafts.append({'trigger': 'repro_failed', 'text': f'{r.get("claim_id")} 复现未过：{bad}', 'suggest_category': 'criterion_design'})
    return drafts


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v3 经验沉淀与召回')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('register'); p.add_argument('--file', required=True); p.add_argument('--db', default='auto/results.sqlite')
    p.add_argument('--kb-entries', default='knowledge/entries'); p.add_argument('--no-entry', action='store_true')
    p = sub.add_parser('recall'); p.add_argument('--db', default='auto/results.sqlite'); p.add_argument('--keyword', action='append', default=[])
    p.add_argument('--top-k', type=int, default=5); p.add_argument('--json', action='store_true'); p.add_argument('--no-bump', action='store_true')
    p = sub.add_parser('score-adjust'); p.add_argument('--pool', default='auto/hypotheses.jsonl'); p.add_argument('--db', default='auto/results.sqlite')
    p = sub.add_parser('audit-prereg'); p.add_argument('--iter-dir', required=True); p.add_argument('--db', default='auto/results.sqlite')
    p.add_argument('--cpu-total', type=int, default=6); p.add_argument('--guard-hint', default='cpu_guard|cpulimit|throttle')
    p = sub.add_parser('extract'); p.add_argument('--iter-dir', required=True); p.add_argument('--db', default='auto/results.sqlite'); p.add_argument('--out')
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        if a.cmd == 'register':
            data = json.loads(Path(a.file).read_text(encoding='utf-8-sig'))
            items = data if isinstance(data, list) else [data]
            res = [register(x, db_path=a.db, kb_entries=a.kb_entries, write_entry=not a.no_entry) for x in items]
            print(json.dumps(res, ensure_ascii=False, indent=1))
        elif a.cmd == 'recall':
            res = recall(a.db, a.keyword, top_k=a.top_k, bump=not a.no_bump)
            if a.json:
                print(json.dumps([{k: r[k] for k in ('lesson_id', 'polarity', 'category', 'matched', 'action_rule', 'priority_delta')} for r in res], ensure_ascii=False, indent=1))
            else:
                for r in res:
                    print(f'[{r["polarity"]}] {r["lesson_id"]}（命中 {r["matched"]}）：{r["action_rule"]}')
        elif a.cmd == 'score-adjust':
            print(json.dumps(score_adjust(a.pool, a.db), ensure_ascii=False, indent=1))
        elif a.cmd == 'audit-prereg':
            res = audit_prereg(a.iter_dir, cpu_total=a.cpu_total, guard_hint=a.guard_hint)
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0 if res['passed'] else 1
        elif a.cmd == 'extract':
            res = extract(a.iter_dir)
            txt = json.dumps(res, ensure_ascii=False, indent=1)
            if a.out:
                Path(a.out).write_text(txt, encoding='utf-8')
            print(txt)
    except (ValueError, OSError) as exc:
        print(f'LESSON_MGR_ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
