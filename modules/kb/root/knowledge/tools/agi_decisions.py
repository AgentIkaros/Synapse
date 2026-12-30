"""智能体自主决策记录（knowledge/agi-decisions/）：一条决策一个文件，JSON 头 + 正文。

- 编号格式：agi-d-YYYYMMDD-HHMMSS-<slug>，时间由工具取系统 UTC，命令行不接受记录时间。
- 存放路径：knowledge/agi-decisions/<年>/<月>/<id>.md。
- 状态只允许：提议 / 已执行 / 已核验 / 撤回 / 被推翻，且流转受 TRANSITIONS 约束。
- 原有字段（IMMUTABLE_FIELDS）在 update 时不可修改，只追加 outcome、status_history、superseded_by 或增补 links。
"""
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
from pathlib import Path
import re

import decisions as dec
import filelock

ID_RE = re.compile(r'agi-d-\d{8}-\d{6}-[a-z0-9]+(?:-[a-z0-9]+)*')
LEGACY_ID_RE = re.compile(r'agi-d-\d{8}-\d{6}-[a-z0-9-]+')
LINE_SUFFIX_RE = re.compile(r':\d+(?:-\d+)?$')
DECISION_ID_RE = re.compile(r'(d-\d{8}-\d{6}-[a-z0-9-]+|dl-\d{8}-\d{4})')
STATUSES = ('提议', '已执行', '已核验', '撤回', '被推翻')
INIT_STATUSES = ('提议', '已执行')
TERMINAL_STATUSES = {'撤回', '被推翻'}
TRANSITIONS = {
    '提议': {'已执行', '撤回', '被推翻'},
    '已执行': {'已核验', '撤回', '被推翻'},
    '已核验': {'被推翻'},
    '撤回': set(),
    '被推翻': set(),
}
IMMUTABLE_FIELDS = {
    'id', 'recorded_at', 'title', 'topic', 'agent', 'project_scope',
    'trigger', 'inputs', 'options', 'chosen', 'rationale', 'criteria',
    'authority', 'reversible',
}
REQUIRED_FIELDS = {
    'id', 'recorded_at', 'title', 'topic', 'agent', 'project_scope',
    'trigger', 'inputs', 'options', 'chosen', 'rationale', 'criteria',
    'authority', 'reversible', 'status', 'outcome', 'status_history',
    'links', 'superseded_by',
}
SKIP_FILES = {'README.md', 'INDEX.md'}
LOCK_STALE_S = 120


def adir(root):
    return Path(root) / 'agi-decisions'


def lock(root, wait_s=20):
    base = adir(root)
    base.mkdir(parents=True, exist_ok=True)
    return filelock.hold(base / '.write.lock', wait_s=wait_s, stale_s=LOCK_STALE_S,
                         label='AGI_DECISION_LOCKED', log_path=base / '.lock.log')


def parse_file(path):
    return dec.parse_file(path)


def dump(rec):
    return dec.dump(rec)


def write_atomic(path, text):
    dec.write_atomic(path, text)


def load(root):
    recs, errors = [], []
    base = adir(root)
    import source_policy as policy
    for path in sorted(policy.permitted_files(root,base)):
        policy.path_ok(root,path)
        if path.name in SKIP_FILES:
            continue
        try:
            recs.append(parse_file(path))
        except (ValueError, OSError, TypeError) as exc:
            errors.append(f'agi-decisions/{path.name}: {exc}')
    return recs, errors


def _slug(topic, slug=None):
    raw = (slug or topic or '').strip()
    s = re.sub(r'[^a-z0-9]+', '-', raw.lower()).strip('-')[:40].rstrip('-')
    if s:
        return s
    h = hashlib.sha1((topic or 'agi').encode('utf-8')).hexdigest()[:6]
    return f't{h}'


def _norm_ws(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def _norm_rel(raw_path, project_root=None):
    s = str(raw_path or '').strip().replace('\\', '/')
    if s.startswith('./'):
        s = s[2:]
    if project_root is not None:
        try:
            p = Path(s)
            if p.is_absolute():
                s = p.resolve().relative_to(Path(project_root).resolve()).as_posix()
        except (OSError, ValueError):
            pass
    return s


def _is_living_doc(raw_path, living_docs, project_root=None):
    if not living_docs:
        return False
    rel = _norm_rel(raw_path, project_root).casefold()
    for pat in living_docs:
        if not isinstance(pat, str) or not pat.strip():
            continue
        np = _norm_rel(pat, project_root).casefold()
        if rel == np or fnmatch.fnmatch(rel, np):
            return True
    return False


def _default_check_source(root, label, raw_path, quote):
    p = Path(str(raw_path or ''))
    if not p.is_absolute():
        p = Path(root).resolve().parent / p
    if not p.is_file():
        return f'{label}: 来源不可读 {p}: 文件不存在', None
    try:
        content = p.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as exc:
        return f'{label}: 来源不可读 {p}: {exc}', None
    if _norm_ws(quote) not in _norm_ws(content):
        return f'{label}: 来源摘录未在原文找到: {p.name}: {str(quote)[:65]}', None
    return None, None


def _precheck_inputs(root, inputs, check_source_fn=None):
    errs = []
    checker = check_source_fn or (lambda lbl, rp, qt: _default_check_source(root, lbl, rp, qt))
    for idx, item in enumerate(inputs or []):
        raw_path = str(item.get('path') or '').strip()
        quote = str(item.get('quote') or '')
        if LINE_SUFFIX_RE.search(raw_path):
            errs.append(f'inputs[{idx}].path 不能包含行号后缀（请写纯文件路径）：{raw_path}')
            continue
        err, _warn = checker(f'inputs[{idx}]', raw_path, quote)
        if err:
            errs.append(err)
    return errs


def load_external_decision_ids(root, extra_roots=None, denied_fn=None):
    """只读加载外部知识库根目录下 decisions/ 中的有效决定编号（绝不写入外部目录，避开禁区）。"""
    root = Path(root)
    proj = root.resolve().parent
    roots = list(extra_roots) if extra_roots is not None else list(dec.project_cfg(root).get('external_decision_roots') or [])
    ids = set()
    for raw in roots:
        if not isinstance(raw, str) or not raw.strip():
            continue
        p = Path(raw.strip())
        if not p.is_absolute():
            p = proj / p
        try:
            resolved = p.resolve()
        except OSError:
            continue
        if denied_fn and (denied_fn(resolved) or denied_fn(resolved / 'decisions')):
            continue
        dd = resolved / 'decisions'
        if not dd.is_dir():
            continue
        for md in sorted(dd.rglob('*.md')):
            if md.name in dec.SKIP_FILES:
                continue
            if denied_fn and denied_fn(md):
                continue
            try:
                rec = dec.parse_file(md)
            except (ValueError, OSError, TypeError):
                continue
            did = rec.get('id')
            if isinstance(did, str) and DECISION_ID_RE.fullmatch(did):
                ids.add(did)
    return ids


def _nonempty_str(val):
    return isinstance(val, str) and bool(val.strip())


def _normalize_scope(val):
    if isinstance(val, str):
        return [val.strip()] if val.strip() else []
    if isinstance(val, list):
        return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]
    return []


def _check_payload_fields(data):
    errs = []
    for k in ('title', 'topic', 'trigger', 'chosen', 'rationale', 'criteria'):
        if not _nonempty_str(data.get(k)):
            errs.append(f'{k} 必须为非空字符串')
    ag = data.get('agent')
    if not isinstance(ag, dict):
        errs.append('agent 必须是对象 {role, model, run_id, round}')
    else:
        for k in ('role', 'model', 'run_id'):
            if not _nonempty_str(ag.get(k)):
                errs.append(f'agent.{k} 必须为非空字符串')
        rd = ag.get('round')
        if isinstance(rd, bool) or rd is None or (isinstance(rd, str) and not rd.strip()) or not isinstance(rd, (int, str)):
            errs.append('agent.round 必须为非空整数或字符串')
    if not _normalize_scope(data.get('project_scope')):
        errs.append('project_scope 必须为非空字符串或非空字符串列表')
    inputs = data.get('inputs')
    if not isinstance(inputs, list):
        errs.append('inputs 必须是数组')
    else:
        for idx, item in enumerate(inputs):
            if not isinstance(item, dict) or not _nonempty_str(item.get('path')) or not _nonempty_str(item.get('quote')):
                errs.append(f'inputs[{idx}] 须为 {{path, quote}} 且两项均非空')
    options = data.get('options')
    if not isinstance(options, list) or not options:
        errs.append('options 必须是非空数组')
    else:
        for idx, opt in enumerate(options):
            if not isinstance(opt, dict) or not _nonempty_str(opt.get('plan')):
                errs.append(f'options[{idx}].plan 必须为非空字符串')
            elif not isinstance(opt.get('pros', ''), str) or not isinstance(opt.get('cons', ''), str):
                errs.append(f'options[{idx}] 的 pros / cons 必须是字符串')
    auth = data.get('authority')
    if not isinstance(auth, dict) or not _nonempty_str(auth.get('basis')):
        errs.append('authority.basis 必须为非空字符串')
    else:
        ud = auth.get('user_decisions')
        if not isinstance(ud, list) or any(not isinstance(x, str) or not DECISION_ID_RE.fullmatch(x) for x in ud):
            errs.append('authority.user_decisions 必须是 d-.../dl-... 字符串数组')
    if not isinstance(data.get('reversible'), bool):
        errs.append('reversible 必须是布尔值')
    links = data.get('links')
    if not isinstance(links, dict):
        errs.append('links 必须是对象 {entries, experiments, supersedes}')
    else:
        for k in ('entries', 'experiments', 'supersedes'):
            v = links.get(k)
            if not isinstance(v, list) or any(not isinstance(x, str) or not x.strip() for x in v):
                errs.append(f'links.{k} 必须是非空字符串构成的数组')
    return errs


def _build_body(rec, extra_body=None):
    ag = rec['agent']
    lines = [
        '# 决策',
        rec['title'],
        '',
        '# 智能体与作用域',
        f'- 角色：{ag["role"]}；模型：{ag["model"]}；run_id：{ag["run_id"]}；轮次：{ag["round"]}',
        f'- 话题：{rec["topic"]}；范围：{"、".join(_normalize_scope(rec["project_scope"]))}',
        f'- 可逆性：{"可逆" if rec["reversible"] else "不可逆"}',
        '',
        '# 触发与背景',
        rec['trigger'],
        '',
        '# 候选方案',
    ]
    for idx, opt in enumerate(rec['options'], 1):
        lines.append(f'{idx}. {opt["plan"]}')
        if opt.get('pros'):
            lines.append(f'   - 优点：{opt["pros"]}')
        if opt.get('cons'):
            lines.append(f'   - 缺点：{opt["cons"]}')
    lines += [
        '',
        '# 选择与理由',
        f'选择：{rec["chosen"]}',
        '',
        f'理由：{rec["rationale"]}',
        '',
        '# 成功判据',
        rec['criteria'],
        '',
        '# 授权依据',
        f'- 依据：{rec["authority"]["basis"]}',
    ]
    if rec['authority']['user_decisions']:
        lines.append(f'- 关联用户决定：{"、".join(rec["authority"]["user_decisions"])}')
    if extra_body and extra_body.strip():
        lines += ['', '# 补充说明', extra_body.strip()]
    sup = rec['links'].get('supersedes') or []
    lines += [
        '',
        '# 执行结果与状态变更',
        f'- {rec["recorded_at"]} 记入（kb agi-decide；状态：{rec["status"]}）'
        + (f'；推翻 {"、".join(sup)}' if sup else ''),
    ]
    return '\n'.join(lines)


def decide(root, payload, *, slug=None, dry_run=False, check_source_fn=None,
           external_decision_roots=None, denied_fn=None):
    """新建一条 agi 决策记录。时间由工具取系统 UTC 盖戳；落盘前预检 inputs 摘录与路径。"""
    root = Path(root)
    if not isinstance(payload, dict):
        raise ValueError('AGI_DECIDE_REFUSED: 输入必须是 JSON 对象')
    data = {
        'title': str(payload.get('title') or '').strip(),
        'topic': str(payload.get('topic') or '').strip(),
        'agent': payload.get('agent'),
        'project_scope': payload.get('project_scope'),
        'trigger': str(payload.get('trigger') or '').strip(),
        'inputs': list(payload.get('inputs') if isinstance(payload.get('inputs'), list) else []),
        'options': [
            {'plan': str(o.get('plan') or '').strip(), 'pros': str(o.get('pros') or ''), 'cons': str(o.get('cons') or '')}
            if isinstance(o, dict) else o
            for o in (payload.get('options') or [])
        ] if isinstance(payload.get('options'), list) else payload.get('options'),
        'chosen': str(payload.get('chosen') or '').strip(),
        'rationale': str(payload.get('rationale') or '').strip(),
        'criteria': str(payload.get('criteria') or '').strip(),
        'authority': payload.get('authority'),
        'reversible': payload.get('reversible'),
        'status': payload.get('status') or '提议',
        'links': payload.get('links') if payload.get('links') is not None else {'entries': [], 'experiments': [], 'supersedes': []},
    }
    if isinstance(data['links'], dict):
        data['links'] = {
            'entries': list(dict.fromkeys(data['links'].get('entries') or [])),
            'experiments': list(dict.fromkeys(data['links'].get('experiments') or [])),
            'supersedes': list(dict.fromkeys(data['links'].get('supersedes') or [])),
        }
    if isinstance(data['authority'], dict):
        data['authority'] = {
            'basis': str(data['authority'].get('basis') or '').strip(),
            'user_decisions': list(dict.fromkeys(data['authority'].get('user_decisions') or [])),
        }
    errs = _check_payload_fields(data)
    if data['status'] not in INIT_STATUSES:
        errs.append(f'新建时 status 只能是 {list(INIT_STATUSES)}，收到 {data["status"]!r}')
    if errs:
        raise ValueError('AGI_DECIDE_REFUSED: ' + '；'.join(errs))
    pre_errs = _precheck_inputs(root, data['inputs'], check_source_fn=check_source_fn)
    if pre_errs:
        raise ValueError('AGI_DECIDE_REFUSED: inputs 预检未通过：' + '；'.join(pre_errs))

    with lock(root):
        recs, load_errs = load(root)
        if load_errs:
            raise ValueError('agi 决策有坏文件，先修：' + '；'.join(load_errs[:3]))
        by_id = {r['id']: r for r in recs if r.get('id')}
        sup = data['links']['supersedes']
        for sid in sup:
            if sid not in by_id:
                raise ValueError(f'AGI_DECIDE_REFUSED: 要推翻的 {sid} 不存在')
            if by_id[sid].get('status') in TERMINAL_STATUSES:
                raise ValueError(f'AGI_DECIDE_REFUSED: {sid} 已是{by_id[sid].get("status")}，不能再推翻')
        dec_recs, dec_errs = dec.load(root)
        if dec_errs:
            raise ValueError('决定记录有坏文件，先修：' + '；'.join(dec_errs[:3]))
        dec_ids = {r.get('id') for r in dec_recs} | load_external_decision_ids(
            root, external_decision_roots, denied_fn=denied_fn
        )
        for did in data['authority']['user_decisions']:
            if did not in dec_ids:
                raise ValueError(f'AGI_DECIDE_REFUSED: authority.user_decisions 指向不存在的用户决定 {did}')
        entry_ids = {p.stem for p in (root / 'entries').rglob('*.md')} if (root / 'entries').is_dir() else set()
        for eid in data['links']['entries'] + data['links']['experiments']:
            if eid not in entry_ids:
                raise ValueError(f'AGI_DECIDE_REFUSED: links 指向不存在的条目 {eid}')

        now_dt = dec.utc_now()
        s = _slug(data['topic'], slug)
        rid = f'agi-d-{now_dt:%Y%m%d-%H%M%S}-{s}'
        while rid in by_id:
            now_dt = datetime.fromtimestamp(now_dt.timestamp() + 1, timezone.utc)
            rid = f'agi-d-{now_dt:%Y%m%d-%H%M%S}-{s}'
        stamp = dec.iso(now_dt)
        rec = {
            'id': rid,
            'recorded_at': stamp,
            'title': data['title'],
            'topic': data['topic'],
            'agent': {
                'role': str(data['agent']['role']).strip(),
                'model': str(data['agent']['model']).strip(),
                'run_id': str(data['agent']['run_id']).strip(),
                'round': data['agent']['round'],
            },
            'project_scope': data['project_scope'],
            'trigger': data['trigger'],
            'inputs': data['inputs'],
            'options': data['options'],
            'chosen': data['chosen'],
            'rationale': data['rationale'],
            'criteria': data['criteria'],
            'authority': data['authority'],
            'reversible': data['reversible'],
            'status': data['status'],
            'outcome': [],
            'status_history': [{'at': stamp, 'from': None, 'to': data['status'], 'reason': '初始创建', 'by': data['agent']['role']}],
            'links': data['links'],
            'superseded_by': [],
        }
        rec['body'] = _build_body(rec, payload.get('body'))
        path = adir(root) / now_dt.strftime('%Y') / now_dt.strftime('%m') / f'{rid}.md'
        if dry_run:
            return {'dry_run': True, 'record': {k: v for k, v in rec.items() if k != 'body'}, 'path': path.as_posix()}
        write_atomic(path, dump(rec))
        for sid in sup:
            old = by_id[sid]
            old_st = old.get('status')
            old['status'] = '被推翻'
            old['superseded_by'] = sorted(set(old.get('superseded_by') or []) | {rid})
            old.setdefault('status_history', []).append({
                'at': stamp, 'from': old_st, 'to': '被推翻',
                'reason': f'被 {rid} 推翻', 'by': rec['agent']['role'],
            })
            old.setdefault('outcome', []).append({
                'at': stamp, 'summary': f'被 {rid} 推翻（{rec["title"]}）',
                'evidence': [rid], 'by': rec['agent']['role'],
                'status_from': old_st, 'status_to': '被推翻',
            })
            old['body'] = old.get('body', '').rstrip() + f'\n- {stamp} 被 {rid} 推翻（状态：{old_st} → 被推翻）'
            write_atomic(old['record_path'], dump(old))
        return {
            'id': rid,
            'path': path.as_posix(),
            'recorded_at': stamp,
            'status': rec['status'],
            'superseded': sup,
        }


def update(root, rid, *, outcome=None, evidence=(), new_status=None, reason=None, by=None,
           superseded_by=None, add_entries=(), add_experiments=()):
    """追加执行结果（outcome）或合法推进状态，绝不改原有不可变字段，每次追加都盖系统 UTC 时间。"""
    root = Path(root)
    outcome_text = (outcome or '').strip()
    reason_text = (reason or '').strip()
    ev_list = [str(x).strip() for x in (evidence or ()) if str(x).strip()]
    ent_add = [str(x).strip() for x in (add_entries or ()) if str(x).strip()]
    exp_add = [str(x).strip() for x in (add_experiments or ()) if str(x).strip()]
    if not any([outcome_text, new_status, ent_add, exp_add, superseded_by]):
        raise ValueError('AGI_UPDATE_REFUSED: 至少提供 --outcome、--status、--link-entry、--link-experiment 或 --superseded-by 之一')

    with lock(root):
        recs, load_errs = load(root)
        if load_errs:
            raise ValueError('agi 决策有坏文件，先修：' + '；'.join(load_errs[:3]))
        by_id = {r['id']: r for r in recs if r.get('id')}
        if rid not in by_id:
            raise ValueError(f'AGI_UPDATE_REFUSED: {rid} 不存在')
        rec = by_id[rid]
        old_status = rec.get('status')
        if new_status:
            if new_status not in STATUSES:
                raise ValueError(f'AGI_UPDATE_REFUSED: 无效状态 {new_status!r}，可选 {list(STATUSES)}')
            allowed = TRANSITIONS.get(old_status, set())
            if new_status not in allowed:
                raise ValueError(f'AGI_UPDATE_REFUSED: 不允许状态流转 {old_status} → {new_status}（允许：{sorted(allowed) or "无，已终态"}）')
        if superseded_by:
            if superseded_by == rid:
                raise ValueError('AGI_UPDATE_REFUSED: superseded_by 不能指向自己')
            if superseded_by not in by_id:
                raise ValueError(f'AGI_UPDATE_REFUSED: superseded_by 指向的 {superseded_by} 不存在')
        if ent_add or exp_add:
            entry_ids = {p.stem for p in (root / 'entries').rglob('*.md')} if (root / 'entries').is_dir() else set()
            for eid in ent_add + exp_add:
                if eid not in entry_ids:
                    raise ValueError(f'AGI_UPDATE_REFUSED: 条目 {eid} 不存在')

        stamp = dec.iso(dec.utc_now())
        actor = (by or '').strip() or None
        if new_status:
            rec['status'] = new_status
            rec.setdefault('status_history', []).append({
                'at': stamp, 'from': old_status, 'to': new_status,
                'reason': reason_text or outcome_text or f'状态变更为 {new_status}', 'by': actor,
            })
        if superseded_by:
            rec['superseded_by'] = sorted(set(rec.get('superseded_by') or []) | {superseded_by})
        if ent_add:
            cur_e = rec.setdefault('links', {}).setdefault('entries', [])
            rec['links']['entries'] = cur_e + [x for x in ent_add if x not in cur_e]
        if exp_add:
            cur_x = rec.setdefault('links', {}).setdefault('experiments', [])
            rec['links']['experiments'] = cur_x + [x for x in exp_add if x not in cur_x]

        if outcome_text or new_status:
            summary = outcome_text or reason_text or f'状态变更为 {new_status}'
            rec.setdefault('outcome', []).append({
                'at': stamp,
                'summary': summary,
                'evidence': ev_list,
                'by': actor,
                'status_from': old_status if new_status else None,
                'status_to': new_status if new_status else None,
            })
            parts = [f'- {stamp}']
            if actor:
                parts.append(f'[{actor}]')
            if new_status:
                parts.append(f'状态：{old_status} → {new_status}')
            parts.append(summary)
            if ev_list:
                parts.append(f'（证据：{"、".join(ev_list)}）')
            rec['body'] = rec.get('body', '').rstrip() + '\n' + ' '.join(parts)
        if ent_add or exp_add:
            rec['body'] = rec.get('body', '').rstrip() + f'\n- {stamp} 补充关联：' + '、'.join(ent_add + exp_add)

        write_atomic(rec['record_path'], dump(rec))
        return {
            'id': rid,
            'recorded_update_at': stamp,
            'status': rec['status'],
            'outcome_count': len(rec.get('outcome') or []),
            'path': Path(rec['record_path']).as_posix(),
        }


def query(root, *, role=None, model=None, run_id=None, round_val=None, status=None,
          topic=None, since=None, until=None, keyword=None, limit=40):
    """按智能体角色、模型、轮次、状态、话题、时间范围、关键词筛选 agi 决策。"""
    import source_policy as policy
    policy.current(root)
    recs, errors = load(root)
    policy.check(root,recs)
    if errors:
        raise ValueError('agi 决策有坏文件，先修：' + '；'.join(errors[:3]))
    kw = (keyword or '').strip().lower()
    r_f = (role or '').strip().lower()
    m_f = (model or '').strip().lower()
    run_f = (run_id or '').strip().lower()
    rnd_f = str(round_val).strip() if round_val is not None else ''
    st_f = (status or '').strip()
    tp_f = (topic or '').strip().lower()

    def in_time(ts):
        day = str(ts or '')[:10]
        return (not since or day >= since[:10]) and (not until or day <= until[:10])

    hits = []
    for r in recs:
        ag = r.get('agent') or {}
        if r_f and r_f not in str(ag.get('role') or '').lower():
            continue
        if m_f and m_f not in str(ag.get('model') or '').lower():
            continue
        if run_f and run_f not in str(ag.get('run_id') or '').lower():
            continue
        if rnd_f and str(ag.get('round') if ag.get('round') is not None else '') != rnd_f:
            continue
        if st_f and r.get('status') != st_f:
            continue
        if tp_f and not str(r.get('topic') or '').lower().startswith(tp_f):
            continue
        if not in_time(r.get('recorded_at')):
            continue
        if kw:
            hay = json.dumps({k: v for k, v in r.items() if k != 'record_path'}, ensure_ascii=False).lower()
            if kw not in hay:
                continue
        hits.append(r)
    hits.sort(key=lambda r: (r.get('recorded_at') or '', r.get('id') or ''), reverse=True)
    return hits[:max(1, limit)]


def format_query(hits):
    if not hits:
        return '未命中：没有符合条件的 agi 决策。'
    lines = []
    for r in hits:
        ag = r.get('agent') or {}
        lines.append(
            f'[{r.get("status")} | agi 决策 | {(r.get("recorded_at") or "")[:16]}Z] '
            f'{r["id"]}｜{r.get("title")}'
        )
        lines.append(
            f'    {ag.get("role")}/{ag.get("model")} run={ag.get("run_id")} R{ag.get("round")} '
            f'topic={r.get("topic")}｜选择：{r.get("chosen")}'
        )
    lines.append(f'共 {len(hits)} 条；全文：kb.py agi-show <id>')
    return '\n'.join(lines)


def show_record(root, rid, as_json=False, locate_fn=None):
    import source_policy as policy
    policy.current(root)
    recs, errors = load(root)
    policy.check(root,recs)
    if errors:
        raise ValueError('agi 决策有坏文件，先修：' + '；'.join(errors[:3]))
    rec = next((r for r in recs if r.get('id') == rid), None)
    if rec is None:
        raise ValueError(f'{rid} 不存在')
    locs = locate_fn(rec) if locate_fn else list(rec.get('inputs') or [])
    if as_json:
        out = dict(rec)
        out['input_locations'] = locs
        return out
    return format_show(rec, locs)


def format_show(rec, locs=None):
    ag = rec.get('agent') or {}
    auth = rec.get('authority') or {}
    links = rec.get('links') or {}
    lines = [
        f'[{rec.get("status")} | agi 决策 | {(rec.get("recorded_at") or "")[:16]}Z] {rec["id"]}',
        f'# {rec.get("title")}',
        '',
        f'智能体：{ag.get("role")} / {ag.get("model")}；run_id={ag.get("run_id")}；round={ag.get("round")}',
        f'话题：{rec.get("topic")}；范围：{"、".join(_normalize_scope(rec.get("project_scope")))}；可逆：{"是" if rec.get("reversible") else "否"}',
        f'触发：{rec.get("trigger")}',
        f'选择：{rec.get("chosen")}',
        f'理由：{rec.get("rationale")}',
        f'判据：{rec.get("criteria")}',
        f'授权：{auth.get("basis")}' + (f'（用户决定：{"、".join(auth.get("user_decisions") or [])}）' if auth.get('user_decisions') else ''),
    ]
    if links.get('entries'):
        lines.append('关联条目：' + '、'.join(links['entries']))
    if links.get('experiments'):
        lines.append('关联实验：' + '、'.join(links['experiments']))
    if links.get('supersedes'):
        lines.append('推翻：' + '、'.join(links['supersedes']))
    if rec.get('superseded_by'):
        lines.append('被推翻：' + '、'.join(rec['superseded_by']))
    lines += ['', '候选方案：']
    for i, opt in enumerate(rec.get('options') or [], 1):
        lines.append(f'- {i}. {opt.get("plan")}（优：{opt.get("pros", "")}；缺：{opt.get("cons", "")}）')
    if locs is None:
        locs = rec.get('inputs') or []
    if locs:
        lines += ['', '输入依据：']
        for s in locs:
            loc = f':{s["located_line"]}' if s.get('located_line') else ''
            err = f'（{s["error"]}）' if s.get('error') else ''
            lines.append(f'- {s.get("path")}{loc} “{s.get("quote")}”{err}')
    if rec.get('outcome'):
        lines += ['', '执行结果（outcome）：']
        for o in rec['outcome']:
            ev = f'（证据：{"、".join(o.get("evidence") or [])}）' if o.get('evidence') else ''
            st = f' [{o["status_from"]}→{o["status_to"]}]' if o.get('status_to') else ''
            lines.append(f'- {o.get("at")}{st} {o.get("summary")}{ev}')
    if rec.get('body'):
        lines += ['', rec['body']]
    return '\n'.join(lines)


def validate(recs, *, entry_ids, decision_ids, check_source_fn, only=None,
             living_docs=(), project_root=None):
    """校验 agi 决策记录：字段齐全、引用的 d-/agi-d-/条目存在、quote 原文核对、状态流转合法。
    终态记录（撤回/被推翻）的摘录漂移与历史截断尾连字符降级为警告；已核验记录引用的 living_docs 演进降级为警告。"""
    errors, warnings = [], []
    ids = [r.get('id') for r in recs]
    by_id = {r.get('id'): r for r in recs if r.get('id')}
    if len(set(ids)) != len(ids):
        errors.append('agi 决策 id 重复：' + '、'.join(sorted({i for i in ids if ids.count(i) > 1})[:5]))

    for r in recs:
        label = r.get('id', '?')
        if only is not None and label not in only:
            continue
        missing_keys = REQUIRED_FIELDS - r.keys()
        if missing_keys:
            errors.append(f'{label}: agi 决策缺字段 {sorted(missing_keys)}')
            continue
        is_terminal = r.get('status') in TERMINAL_STATUSES
        is_verified = r.get('status') == '已核验'
        if not ID_RE.fullmatch(str(label)):
            if is_terminal and LEGACY_ID_RE.fullmatch(str(label)):
                warnings.append(f'[终态历史] {label}: agi 决策 id 含历史截断尾连字符（终态记录降级为警告）')
            else:
                errors.append(f'{label}: agi 决策 id 格式无效（应为 agi-d-YYYYMMDD-HHMMSS-<slug>）')
        try:
            datetime.fromisoformat(str(r['recorded_at']).replace('Z', '+00:00'))
        except (TypeError, ValueError):
            errors.append(f'{label}: recorded_at 无效')
        for msg in _check_payload_fields(r):
            errors.append(f'{label}: {msg}')
        if r.get('status') not in STATUSES:
            errors.append(f'{label}: status 无效 {r.get("status")!r}')
        if not isinstance(r.get('outcome'), list):
            errors.append(f'{label}: outcome 必须是数组')
        else:
            for idx, o in enumerate(r['outcome']):
                if not isinstance(o, dict) or not _nonempty_str(o.get('at')) or not _nonempty_str(o.get('summary')):
                    errors.append(f'{label}: outcome[{idx}] 须含非空 at 和 summary')
        hist = r.get('status_history')
        if not isinstance(hist, list) or not hist:
            errors.append(f'{label}: status_history 必须是非空数组')
        else:
            prev = None
            for idx, h in enumerate(hist):
                if not isinstance(h, dict) or h.get('to') not in STATUSES or not _nonempty_str(h.get('at')):
                    errors.append(f'{label}: status_history[{idx}] 无效')
                    break
                if idx == 0:
                    if h.get('from') is not None or h.get('to') not in INIT_STATUSES:
                        errors.append(f'{label}: 初始状态流转非法 {h.get("from")} → {h.get("to")}')
                        break
                else:
                    if h.get('from') != prev or h.get('to') not in TRANSITIONS.get(prev, set()):
                        errors.append(f'{label}: 状态流转非法 {h.get("from")} → {h.get("to")}')
                        break
                prev = h.get('to')
            else:
                if prev != r.get('status'):
                    errors.append(f'{label}: status={r.get("status")} 与 status_history 末态 {prev} 不一致')

        auth = r.get('authority') or {}
        if isinstance(auth, dict):
            for did in auth.get('user_decisions') or []:
                if did not in decision_ids:
                    errors.append(f'{label}: authority.user_decisions 指向不存在的决定 {did}')
        links = r.get('links') or {}
        if isinstance(links, dict):
            for eid in (links.get('entries') or []) + (links.get('experiments') or []):
                if eid not in entry_ids:
                    errors.append(f'{label}: links 指向不存在的条目 {eid}')
            for sid in links.get('supersedes') or []:
                if sid == label:
                    errors.append(f'{label}: links.supersedes 不能指向自己')
                elif sid not in by_id:
                    errors.append(f'{label}: links.supersedes 指向不存在的 agi 决策 {sid}')
                elif by_id[sid].get('status') not in TERMINAL_STATUSES:
                    errors.append(f'{label}: 推翻了 {sid}，但 {sid} 状态仍是 {by_id[sid].get("status")}')
        sup_by = r.get('superseded_by')
        if not isinstance(sup_by, list) or any(not isinstance(s, str) or s not in by_id or s == label for s in sup_by):
            errors.append(f'{label}: superseded_by 须为已有其他 agi 决策 id 的数组')
        elif r.get('status') not in TERMINAL_STATUSES and sup_by:
            errors.append(f'{label}: 状态为 {r.get("status")}，但 superseded_by 非空 {sup_by}')

        for inp in r.get('inputs') or []:
            if isinstance(inp, dict) and _nonempty_str(inp.get('path')) and _nonempty_str(inp.get('quote')):
                err, warn = check_source_fn(label, inp['path'], inp['quote'])
                if err:
                    if is_terminal:
                        warnings.append(f'[终态历史] {err}')
                    elif is_verified and '未在原文找到' in err and (
                        _is_living_doc(inp['path'], living_docs, project_root)
                        or _nonempty_str(inp.get('snapshot_sha256'))
                    ):
                        warnings.append(f'[活文档已演进] {err}')
                    else:
                        errors.append(err)
                if warn:
                    warnings.append(warn)

    # 推翻关系成环检查
    adj = {
        r['id']: [s for s in (r.get('links') or {}).get('supersedes', []) if s in by_id]
        for r in recs if r.get('id') and isinstance(r.get('links'), dict)
    }
    seen, active = set(), set()

    def visit(node):
        if node in active:
            errors.append(f'agi 决策推翻关系成环: {node}')
            return
        if node in seen:
            return
        active.add(node)
        for t in adj.get(node, []):
            visit(t)
        active.discard(node)
        seen.add(node)

    for n in adj:
        visit(n)
    return errors, warnings


def _round_sort_key(rec):
    ag = rec.get('agent') or {}
    rnd = ag.get('round')
    try:
        rnd_key = (0, int(rnd), '')
    except (TypeError, ValueError):
        rnd_key = (1, 0, str(rnd or ''))
    return (str(ag.get('run_id') or ''), rnd_key, rec.get('recorded_at') or '', rec.get('id') or '')


def write_views(root, recs):
    """生成 knowledge/views/agi-decisions/by-round.md、by-agent.md、README.md。"""
    root = Path(root)
    out = root / 'views' / 'agi-decisions'
    head = '（kb.py build 生成，不要手改。数据源：knowledge/agi-decisions/。）'

    def line(r):
        ag = r.get('agent') or {}
        last = (r.get('outcome') or [])[-1:]
        tail = f'｜结果：{last[0]["summary"]}' if last else ''
        return (
            f'- {(r.get("recorded_at") or "")[:16]}Z [{r.get("status")}] '
            f'{r["title"]}｜选择：{r.get("chosen")}{tail}（`{r["id"]}`）'
        )

    # 按轮次
    L = ['# agi 决策 · 按轮次', '', head, '']
    by_round = {}
    for r in sorted(recs, key=_round_sort_key):
        ag = r.get('agent') or {}
        by_round.setdefault((str(ag.get('run_id') or '—'), str(ag.get('round') if ag.get('round') is not None else '—')), []).append(r)
    if not by_round:
        L.append('（暂无 agi 决策）')
    for (run_id, rnd), group in by_round.items():
        L.append(f'## run={run_id} · round={rnd}（{len(group)}）')
        L.append('')
        for r in group:
            ag = r.get('agent') or {}
            L.append(f'- {(r.get("recorded_at") or "")[:16]}Z [{r.get("status")}] {ag.get("role")}/{ag.get("model")}｜{r["title"]}｜选择：{r.get("chosen")}（`{r["id"]}`）')
        L.append('')
    dec.write_if_changed(out / 'by-round.md', '\n'.join(L) + '\n')

    # 按智能体
    L = ['# agi 决策 · 按智能体', '', head, '']
    by_agent = {}
    for r in sorted(recs, key=lambda x: ((x.get('agent') or {}).get('role', ''), (x.get('agent') or {}).get('model', ''), x.get('recorded_at') or '', x.get('id') or '')):
        ag = r.get('agent') or {}
        by_agent.setdefault((str(ag.get('role') or '—'), str(ag.get('model') or '—')), []).append(r)
    if not by_agent:
        L.append('（暂无 agi 决策）')
    for (role, model), group in by_agent.items():
        L.append(f'## {role}（{model}，{len(group)}）')
        L.append('')
        for r in group:
            ag = r.get('agent') or {}
            L.append(f'- R{ag.get("round")} · ' + line(r)[2:])
        L.append('')
    dec.write_if_changed(out / 'by-agent.md', '\n'.join(L) + '\n')

    # README
    counts = {st: sum(1 for r in recs if r.get('status') == st) for st in STATUSES}
    stat_line = '、'.join(f'{st} {counts[st]}' for st in STATUSES if counts[st]) or '暂无'
    readme = [
        '# agi 决策视图',
        '',
        head,
        '',
        f'共 {len(recs)} 条（{stat_line}）。',
        '',
        '- [按轮次分组](by-round.md)',
        '- [按智能体分组](by-agent.md)',
        '',
        '查单条详情：`kb.py agi-show <id>`；按条件筛选：`kb.py agi-query`。',
    ]
    dec.write_if_changed(out / 'README.md', '\n'.join(readme) + '\n')
