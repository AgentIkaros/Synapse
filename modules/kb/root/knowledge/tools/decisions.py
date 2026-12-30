"""决定记录（knowledge/decisions/）：一条决定一个文件，JSON 头 + 正文。

- 时间由工具取系统 UTC，命令行不接受记录时间。
- 用户的决定必须带原话（user_quote）；别人的决定必须写依据（basis）。可选 statement（正式表述）、values（涉及的数和适用范围）。
- 装了 collab 模块（见 cloudsafe.py）时另有规则：statement、values 必填；原话、语境、提示词只写
  本机私有目录 <决定编号>.md，记录里只留 local_ref；写入前过上云检查；写入记协作日志。原话还在记录里的旧记录，
  validate 报错，kb.py migrate-private 一次迁走。
- 同话题已有现行决定时，必须声明覆盖（supersedes）、部分覆盖（partly）或并存（coexists），否则拒绝。
- 现行一览分两层：decisions/CURRENT.md 一行一条；views/decisions/<话题>.md 带正式表述、依据和沿革。
- 旧项目迁来的记录（id 以 dl- 开头、status=unknown、带 legacy 字段）只读保留，缺省不进检索；用 classify 归话题后才算现行。
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time

import filelock
try:
    import cloudsafe  # noqa: E402
except ImportError:          # 没装 collab 模块：一律按没开协作处理
    import cloudsafe_off as cloudsafe  # noqa: E402
import worklog

STATUSES = {'current', 'superseded', 'withdrawn', 'unknown'}
AUTHORITIES = {'user', 'coordinator', 'line'}
UNSORTED = 'unsorted'          # 话题“未归类”：旧项目迁来、还没归话题的记录
TOPIC_RE = re.compile(r'[a-z0-9]+(?:[-/][a-z0-9]+)*')
ID_RE = re.compile(r'(d-\d{8}-\d{6}-[a-z0-9-]+|dl-\d{8}-\d{4})')
STATUS_ZH = {'current': '现行', 'superseded': '被覆盖', 'withdrawn': '撤回', 'unknown': '未判定'}   # unknown 只出现在迁移来的旧记录上
SKIP_FILES = {'CURRENT.md', 'README.md', 'INDEX.md', 'MIGRATION.md'}


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def ddir(root):
    return Path(root) / 'decisions'


def project_cfg(root):
    """knowledge/kb-config.json（项目差异）。"""
    path = Path(root) / 'kb-config.json'
    try:
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


# ---------- 读写 ----------

def parse_file(path):
    raw = Path(path).read_text(encoding='utf-8-sig')
    if not raw.startswith('---\n'):
        raise ValueError('必须以 --- 开始 JSON 元数据')
    header, body = raw[4:].split('\n---\n', 1)
    rec = json.loads(header)
    rec['body'] = body.strip()
    rec['record_path'] = str(Path(path).resolve())
    return rec


def dump(rec):
    head = {k: v for k, v in rec.items() if k not in ('body', 'record_path')}
    return '---\n' + json.dumps(head, ensure_ascii=False, indent=2) + '\n---\n' + rec.get('body', '').rstrip() + '\n'


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8', newline='\n')
    tmp.replace(path)


def load(root):
    recs, errors = [], []
    base = ddir(root)
    import source_policy as policy
    for path in sorted(policy.permitted_files(root,base)):
        policy.path_ok(root,path)
        if path.name in SKIP_FILES:
            continue
        try:
            recs.append(parse_file(path))
        except (ValueError, OSError, TypeError) as exc:
            errors.append(f'decisions/{path.name}: {exc}')
    return recs, errors


def load_topics(root):
    path = ddir(root) / 'topics.json'
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8')).get('topics', {})


def save_topics(root, topics):
    write_atomic(ddir(root) / 'topics.json',
                 json.dumps({'note': '话题表：kb.py decide --new-topic 新增；改名或合并由知识库线做', 'topics': topics},
                            ensure_ascii=False, indent=2) + '\n')


DECISION_LOCK_STALE_S = 120   # 写决定只要零点几秒；锁的进程不在或超过 2 分钟就是陈旧锁


def lock(root, wait_s=20):
    base = ddir(root)
    base.mkdir(parents=True, exist_ok=True)
    return filelock.hold(base / '.write.lock', wait_s=wait_s, stale_s=DECISION_LOCK_STALE_S, label='DECISION_LOCKED',
                         log_path=base / '.lock.log')


# ---------- 校验 ----------

def validate(recs, topics, collab=False):
    errors, warnings = [], []
    ids = [r.get('id') for r in recs]
    by_id = {r.get('id'): r for r in recs}
    if len(set(ids)) != len(ids):
        errors.append('决定记录 id 重复')
    for r in recs:
        label = r.get('id', '?')
        need = {'id', 'recorded_at', 'authority', 'topic', 'title', 'status', 'supersedes', 'superseded_by'}
        if need - r.keys():
            errors.append(f'{label}: 决定记录缺字段 {sorted(need - r.keys())}'); continue
        if not ID_RE.fullmatch(str(label)):
            errors.append(f'{label}: 决定 id 格式无效')
        if r['status'] not in STATUSES:
            errors.append(f'{label}: status 无效 {r["status"]}')
        if r['authority'] not in AUTHORITIES and not r.get('legacy'):
            errors.append(f'{label}: authority 无效')
        if r['topic'] != UNSORTED and r['topic'] not in topics:
            errors.append(f'{label}: 话题 {r["topic"]} 不在 topics.json')
        if not r.get('legacy'):
            if r['authority'] == 'user' and not str(r.get('user_quote') or r.get('local_ref') or '').strip():
                errors.append(f'{label}: 用户决定缺原话 user_quote')
            if r['authority'] != 'user' and not str(r.get('basis', '')).strip():
                errors.append(f'{label}: 非用户决定缺依据 basis')
            if collab and r.get('user_quote'):
                errors.append(f'{label}: 项目装了 collab 模块，记录里不能带原话 user_quote（运行 kb.py migrate-private 移到本机私有目录）')
            elif collab and not str(r.get('statement') or '').strip():
                warnings.append(f'{label}: 项目装了 collab 模块，这条没有正式表述 statement（运行 kb.py migrate-private 补上）')
        for field in ('supersedes', 'superseded_by'):
            if not isinstance(r[field], list) or any(t not in by_id for t in r[field]):
                errors.append(f'{label}: {field} 须为已有决定 id 的数组')
        if r['status'] == 'current' and r['superseded_by']:
            errors.append(f'{label}: 状态现行但已被 {r["superseded_by"]} 覆盖')
        for t in r['supersedes']:
            old = by_id.get(t)
            if old and old['status'] not in ('superseded', 'withdrawn'):
                errors.append(f'{label}: 覆盖了 {t}，但 {t} 状态仍是 {old["status"]}')
    # 覆盖成环
    adj = {r['id']: [t for t in r.get('supersedes', []) if t in by_id] for r in recs if r.get('id')}
    seen, active = set(), set()

    def visit(n):
        if n in active:
            errors.append(f'决定覆盖关系成环: {n}'); return
        if n in seen:
            return
        active.add(n)
        for t in adj.get(n, []):
            visit(t)
        active.discard(n); seen.add(n)
    for n in adj:
        visit(n)
    for topic, group in conflicts(recs).items():
        errors.append(f'话题 {topic} 有 {len(group)} 条现行决定且没有声明并存: {", ".join(group)}')
    return errors, warnings


def conflicts(recs):
    """同话题多条现行、彼此没声明并存。未归类话题不判。"""
    out = {}
    cur = {}
    for r in recs:
        if r.get('status') == 'current' and r.get('topic') != UNSORTED:
            cur.setdefault(r['topic'], []).append(r)
    for topic, group in cur.items():
        if len(group) < 2:
            continue
        ids = {r['id'] for r in group}
        linked = set()
        for r in group:
            for c in r.get('coexists_with', []):
                cid = c.get('id') if isinstance(c, dict) else c
                if cid in ids:
                    linked.update({r['id'], cid})
        bad = sorted(ids - linked)
        # 两两都要有并存声明才算可以；简化为：每条至少和组内另一条声明过并存
        if bad:
            out[topic] = sorted(ids)
    return out


# ---------- 写决定 ----------

def _slug(topic):
    return re.sub(r'[^a-z0-9]+', '-', topic.lower()).strip('-')[:40] or 'x'


def similar_topics(topics, key, title):
    key_l, title_l = key.lower(), title.lower()
    hits = []
    for k, v in topics.items():
        names = [k.lower(), str(v.get('title', '')).lower()] + [str(a).lower() for a in v.get('aliases', [])]
        if any(n and (n in title_l or title_l in n or n.split('/')[-1] == key_l.split('/')[-1]) for n in names):
            hits.append(k)
    return hits


def snapshot(root):
    """decisions/ 下所有文件的内容哈希，给 autocommit 比对这一次 kb 命令改了哪些。"""
    base, out = ddir(root), {}
    if base.is_dir():
        for p in base.rglob('*'):
            if p.is_file() and not p.name.endswith('.tmp'):
                out[str(p.resolve())] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def autocommit(root, before, message):
    """kb 写完决定后自己提交（kb-config.json 的 decisions_autocommit=true 时）。
    只提交这一次命令改到的 decisions/ 下文件（git commit --only），不碰工作区里别的改动；
    正在合并、变基、拣选时跳过，只写文件，由合并线下一轮提交。"""
    if not project_cfg(root).get('decisions_autocommit'):
        return None
    after = snapshot(root)
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    if not changed:
        return {'committed': False, 'reason': 'no_change'}
    import subprocess
    cwd = Path(root).resolve()
    git = lambda *a: subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    r = git('rev-parse', '--absolute-git-dir')
    if r.returncode:
        return {'committed': False, 'reason': 'not_git'}
    gd = Path(r.stdout.strip())
    if any((gd / m).exists() for m in ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD', 'REVERT_HEAD')):
        return {'committed': False, 'reason': 'merge_or_rebase_in_progress', 'files': changed}
    top = Path(git('rev-parse', '--show-toplevel').stdout.strip())
    cwd = top   # 下面的路径都相对仓库根；root 是 knowledge/ 子目录时在 root 里跑 git add 会找不到
    rel = [Path(p).relative_to(top).as_posix() for p in changed]
    present = [p for p in rel if (top / p).exists()]
    if present:
        a = git('add', '--', *present)
        if a.returncode:
            return {'committed': False, 'reason': 'git_add_failed', 'detail': a.stderr.strip()[-300:], 'files': rel}
    c = git('commit', '--only', '-m', message, '--', *rel)
    if c.returncode:
        return {'committed': False, 'reason': 'git_commit_failed', 'detail': (c.stderr or c.stdout).strip()[-300:], 'files': rel}
    return {'committed': True, 'commit': git('rev-parse', '--short', 'HEAD').stdout.strip(), 'files': rel}


BY_DEFAULT = {'user': '用户', 'coordinator': '总协调', 'line': '执行线'}
MIGRATED_VALUES = '见正文（迁移记录，未单列）'


def decide(root, *, topic, title, authority, quote=None, summary=None, basis=None, relayed_by=None,
           supersedes=(), coexists=(), scope=(), expires=None, new_topic=None, topic_aliases=(), said_at=None,
           background=None, impact=None, dry_run=False, partly=(), entries=(),
           statement=None, values=None, by=None, context=None, prompt_text=None, actor=None, name=None):
    """个人项目：原话进记录。开了协作：记录里只放正式表述，quote / context / prompt_text 只写本机私有目录。"""
    proj = Path(root).resolve().parent
    collab = cloudsafe.enabled(proj)
    if authority not in AUTHORITIES:
        raise ValueError(f'authority 只能是 {sorted(AUTHORITIES)}')
    if collab and not (statement or '').strip():
        raise ValueError('DECIDE_REFUSED: 项目装了 collab 模块，必须写 --statement（正式表述：书面语一两句，保留全部数值、条件、范围；不写原话；'
                         '语音输入写校正错字后的理解，保留合理推断）。原话用 --quote / --quote-file 给，只存本机私有目录')
    if collab and not (values or '').strip():
        raise ValueError('DECIDE_REFUSED: 项目装了 collab 模块，必须写 --values（涉及的数和适用范围，例如 "包邮门槛 99 元；适用全部订单"；没有数写 无）')
    if authority == 'user' and not (quote or '').strip():
        raise ValueError('DECIDE_REFUSED: 用户决定必须带原话 --quote（逐字，不转述）')
    if authority != 'user' and not (basis or '').strip():
        raise ValueError('DECIDE_REFUSED: 总协调或执行线的决定必须写依据 --basis（依据哪条用户决定或一句理由）')
    basis = (basis or '').strip() or ('用户决定' if collab else None)
    by = (by or '').strip() or (BY_DEFAULT[authority] if collab else None)
    private_parts = [('原话', quote), ('当时语境', context), ('提示词', prompt_text)] if collab else []
    has_private = any((t or '').strip() for _, t in private_parts)
    if has_private and not dry_run:
        cloudsafe.private_dir(proj)     # 私有目录不能用就先拒绝，不丢原话
    if not TOPIC_RE.fullmatch(topic or ''):
        raise ValueError('话题须为小写字母数字加 - 或 /，例如 capital/cheapest')
    with lock(root):
        recs, errors = load(root)
        if errors:
            raise ValueError('决定记录有坏文件，先修：' + '；'.join(errors[:3]))
        by_id = {r['id']: r for r in recs}
        topics = load_topics(root)
        notes = []
        if topic not in topics:
            if not new_topic:
                near = similar_topics(topics, topic, title)
                raise ValueError(f'DECIDE_REFUSED: 话题 {topic} 不存在。相近的已有话题：{near or "无"}；'
                                 '确实是新话题就加 --new-topic "话题标题"')
            dup = [k for k, v in topics.items() if str(v.get('title', '')).strip() == new_topic.strip()]
            if dup:
                raise ValueError(f'DECIDE_REFUSED: 已有同名话题 {dup}，请用它')
            near = similar_topics(topics, topic, new_topic)
            if near:
                notes.append(f'新话题 {topic}；名字相近的已有话题：{near}，如果是同一件事请改用它们')
            topics[topic] = {'title': new_topic, 'aliases': list(topic_aliases), 'created_at': iso(utc_now())}
        sup = list(dict.fromkeys(supersedes))
        for s in sup:
            if s not in by_id:
                raise ValueError(f'DECIDE_REFUSED: 要覆盖的 {s} 不存在')
            if by_id[s]['status'] in ('superseded', 'withdrawn'):
                raise ValueError(f'DECIDE_REFUSED: {s} 已是{STATUS_ZH[by_id[s]["status"]]}，不能再覆盖')
        co = []
        for c in coexists:
            cid, _, why = c.partition(':')
            if cid not in by_id:
                raise ValueError(f'DECIDE_REFUSED: 并存的 {cid} 不存在')
            if not why.strip():
                raise ValueError(f'DECIDE_REFUSED: --coexists {cid} 要写理由，格式 id:理由')
            co.append({'id': cid, 'why': why.strip()})
        part = []
        for p in partly:
            pid, _, what = p.partition(':')
            if pid not in by_id or not what.strip():
                raise ValueError(f'DECIDE_REFUSED: --partly 格式 id:被覆盖的部分，且 id 要存在：{p}')
            if by_id[pid]['status'] in ('superseded', 'withdrawn'):
                raise ValueError(f'DECIDE_REFUSED: {pid} 已失效，不能再部分覆盖')
            part.append((pid, what.strip()))
            if by_id[pid]['topic'] == topic and pid not in {c['id'] for c in co}:
                co.append({'id': pid, 'why': f'只覆盖其中一部分：{what.strip()}'})
        entry_files = {}
        for eid in dict.fromkeys(entries):
            hits = list((Path(root) / 'entries').rglob(f'{eid}.md'))
            if not hits:
                raise ValueError(f'DECIDE_REFUSED: --entries 里的条目 {eid} 不存在')
            entry_files[eid] = hits[0]
        same = [r for r in recs if r['topic'] == topic and r['status'] == 'current']
        declared = set(sup) | {c['id'] for c in co}
        missing = [r for r in same if r['id'] not in declared]
        if missing:
            lines = [f'{r["id"]}｜{r["title"]}｜{r.get("statement") or r.get("summary") or "（旧格式，无正式表述）"}' for r in missing]
            raise ValueError('DECIDE_REFUSED: 话题 ' + topic + ' 已有现行决定，必须用 --supersedes 覆盖或 --coexists id:理由 声明并存：\n  '
                             + '\n  '.join(lines))
        now = utc_now()
        rid = f'd-{now:%Y%m%d-%H%M%S}-{_slug(topic)}'
        while rid in by_id:
            now = datetime.fromtimestamp(now.timestamp() + 1, timezone.utc)
            rid = f'd-{now:%Y%m%d-%H%M%S}-{_slug(topic)}'
        rec = {'id': rid, 'recorded_at': iso(now), 'said_at': f'{said_at}（自述）' if said_at else None,
               'authority': authority, 'relayed_by': relayed_by, 'topic': topic, 'scope': list(scope),
               'title': title.strip(), 'status': 'current', 'supersedes': sup, 'superseded_by': [],
               'coexists_with': co, 'supersedes_partly': [p for p, _ in part],
               'user_quote': None if collab else (quote or '').strip() or None,
               'statement': (statement or '').strip() or None, 'values': (values or '').strip() or None, 'by': by,
               'summary': (summary or '').strip() or None, 'basis': basis, 'expires_at': expires, 'legacy': None}
        if collab:
            rec['local_ref'] = rid if has_private else None
        body = ['# 决定', rec['title']]
        if rec['user_quote']:
            body += ['', '# 用户原话', f'“{rec["user_quote"]}”']
        if rec['statement']:
            body += ['', '# 正式表述', rec['statement']]
        if rec['values']:
            body += ['', '# 涉及的数和适用范围', rec['values']]
        if rec['summary']:
            body += ['', '# 转述（记录者的理解，以原话为准）' if not collab else '# 补充说明', rec['summary']]
        if rec['basis']:
            body += ['', '# 依据', rec['basis']]
        if rec['by']:
            body += ['', '# 决定人', rec['by'] + (f'（经 {relayed_by} 转达）' if relayed_by else '')]
        body += ['', '# 背景和理由', background or '（未写）', '', '# 影响和落实', impact or '（未写）', '', '# 记录',
                 f'- {rec["recorded_at"]} 记入（kb decide）' + (f'；覆盖 {"、".join(sup)}' if sup else '')
                 + ('；原话和语境在记录人本机私有目录（local_ref）' if has_private else '')]
        rec['body'] = '\n'.join(body)
        path = ddir(root) / now.strftime('%Y') / now.strftime('%m') / f'{rid}.md'
        if collab:
            cloudsafe.refuse_if_dirty(dump(rec), worklog.rel_of(proj, path), root=proj)
        if dry_run:
            return {'dry_run': True, 'record': rec, 'notes': notes}
        ppath = cloudsafe.write_private(proj, rid, private_parts, 'kb decide 记入') if has_private else None
        write_atomic(path, dump(rec))
        worklog.log(proj, path, None, worklog.sha_file(path), f'记决定：{rec["title"]}', [rid] + sup, tool='kb.py decide', actor=actor, name=name)
        for s in sup:
            old = by_id[s]
            old['status'] = 'superseded'
            old['superseded_by'] = sorted(set(old.get('superseded_by', [])) | {rid})
            old['body'] = old.get('body', '') + f'\n- {rec["recorded_at"]} 被 {rid} 覆盖（kb decide）'
            write_atomic(old['record_path'], dump(old))
        for pid, what in part:
            old = by_id[pid]
            old.setdefault('partially_superseded_by', []).append({'id': rid, 'how': 'kb decide', 'what': what})
            old['body'] = old.get('body', '') + f'\n- {rec["recorded_at"]} 部分被 {rid} 覆盖：{what}（kb decide）'
            write_atomic(old['record_path'], dump(old))
        linked = []
        for eid, epath in entry_files.items():
            raw = epath.read_text(encoding='utf-8-sig')
            head, ebody = raw[4:].split('\n---\n', 1)
            meta = json.loads(head)
            if rid not in (meta.get('decisions') or []):
                meta['decisions'] = list(meta.get('decisions') or []) + [rid]
                write_atomic(epath, '---\n' + json.dumps(meta, ensure_ascii=False, indent=2) + '\n---\n' + ebody)
            linked.append(eid)
        save_topics(root, topics)
        write_current(root)
        return {'id': rid, 'path': str(path), 'recorded_at': rec['recorded_at'], 'superseded': sup, 'partly': [p for p, _ in part],
                'entries_linked': linked, 'notes': notes,
                'private_attachment': ppath.as_posix() if ppath else '（没给原话或语境，未写本机附件）'}


def _mark(root, rid, new_status, by=None, reason=None, authority=None, quote=None, actor=None, name=None):
    proj = Path(root).resolve().parent
    collab = cloudsafe.enabled(proj)
    if collab and (quote or '').strip():
        cloudsafe.private_dir(proj)
    with lock(root):
        recs, errors = load(root)
        by_id = {r['id']: r for r in recs}
        if rid not in by_id:
            raise ValueError(f'{rid} 不存在')
        rec = by_id[rid]
        if rec['status'] in ('superseded', 'withdrawn'):
            raise ValueError(f'{rid} 已是{STATUS_ZH[rec["status"]]}')
        stamp = iso(utc_now())
        if by:
            if by not in by_id:
                raise ValueError(f'{by} 不存在')
            if by == rid:
                raise ValueError('不能自己覆盖自己')
            new = by_id[by]
            new['supersedes'] = sorted(set(new.get('supersedes', [])) | {rid})
            new['body'] = new.get('body', '') + f'\n- {stamp} 补记覆盖 {rid}（kb supersede）'
            write_atomic(new['record_path'], dump(new))
            rec['superseded_by'] = sorted(set(rec.get('superseded_by', [])) | {by})
            rec['body'] = rec.get('body', '') + f'\n- {stamp} 标记为被 {by} 覆盖（kb supersede）'
        else:
            if authority == 'user' and not (quote or '').strip():
                raise ValueError('用户撤回必须带原话 --quote')
            if not (reason or '').strip():
                raise ValueError('撤回要写 --reason')
            if collab:
                rec['withdrawn'] = {'at': stamp, 'authority': authority, 'reason': reason, 'local_ref': rid if (quote or '').strip() else None}
                rec['body'] = rec.get('body', '') + f'\n- {stamp} 撤回（{authority}）：{reason}' + ('；原话在本机私有目录（local_ref）' if quote else '')
            else:
                rec['withdrawn'] = {'at': stamp, 'authority': authority, 'reason': reason, 'user_quote': quote}
                rec['body'] = rec.get('body', '') + f'\n- {stamp} 撤回（{authority}）：{reason}' + (f'；原话“{quote}”' if quote else '')
        rec['status'] = new_status
        if collab:
            cloudsafe.refuse_if_dirty(dump(rec), worklog.rel_of(proj, rec['record_path']), root=proj)
        if collab and (quote or '').strip():
            cloudsafe.write_private(proj, rid, [('撤回时的原话', quote)], 'kb withdraw')
        before = worklog.sha_file(rec['record_path'])
        write_atomic(rec['record_path'], dump(rec))
        worklog.log(proj, rec['record_path'], before, worklog.sha_file(rec['record_path']),
                    f'撤回决定：{reason}' if not by else f'补记 {rid} 被 {by} 覆盖', [rid] + ([by] if by else []),
                    tool='kb.py ' + ('supersede' if by else 'withdraw'), actor=actor, name=name)
        write_current(root)
        return {'id': rid, 'status': new_status, 'at': stamp}


def supersede(root, old, by, actor=None, name=None):
    return _mark(root, old, 'superseded', by=by, actor=actor, name=name)


def withdraw(root, rid, reason, authority, quote=None, actor=None, name=None):
    if authority not in AUTHORITIES:
        raise ValueError(f'authority 只能是 {sorted(AUTHORITIES)}')
    return _mark(root, rid, 'withdrawn', reason=reason, authority=authority, quote=quote, actor=actor, name=name)


def migrate_private(root, dry_run=False, actor=None, name=None):
    """一次性迁移旧格式记录：user_quote（和撤回里的原话）移到本机私有目录；补 statement / values / basis / by；
    正文的“用户原话”小节改成“正式表述”。只改有旧字段的文件，不改决定的实质内容。"""
    proj = Path(root).resolve().parent
    if not cloudsafe.enabled(proj):
        raise ValueError('这个项目没装 collab 模块：个人项目原话留在记录里就行，不用迁')
    if not dry_run:
        cloudsafe.private_dir(proj)
    changed = []
    with lock(root):
        recs, errors = load(root)
        if errors:
            raise ValueError('决定记录有坏文件，先修：' + '；'.join(errors[:3]))
        for r in recs:
            wd = r.get('withdrawn') if isinstance(r.get('withdrawn'), dict) else None
            if r.get('legacy') or (r.get('statement') and not r.get('user_quote') and not (wd or {}).get('user_quote')):
                continue
            q = (r.pop('user_quote', None) or '').strip()
            wq = ((wd or {}).pop('user_quote', None) or '').strip()
            r['statement'] = r.get('statement') or r.get('summary') or r['title']
            r['values'] = r.get('values') or MIGRATED_VALUES
            r['basis'] = r.get('basis') or ('用户决定' if r['authority'] == 'user' else '（迁移记录，未写）')
            r['by'] = r.get('by') or BY_DEFAULT.get(r['authority'], r['authority'])
            if q or wq:
                r['local_ref'] = r['id']
            if wd is not None and wq:
                wd['local_ref'] = r['id']
            body = re.sub(r'# 用户原话\n[^\n]*(?:\n|$)', lambda m: '# 正式表述\n' + r['statement'] + '\n', r.get('body', ''), count=1)
            body = re.sub('；原话\u201c.*?\u201d', '；原话在本机私有目录（local_ref）', body)
            r['body'] = body
            changed.append(r['id'])
            if dry_run:
                continue
            if q or wq:
                cloudsafe.write_private(proj, r['id'], [('原话', q), ('撤回时的原话', wq)], 'kb migrate-private 迁入')
            before = worklog.sha_file(r['record_path'])
            write_atomic(r['record_path'], dump(r))
            worklog.log(proj, r['record_path'], before, worklog.sha_file(r['record_path']), '迁移旧格式：原话移本机私有目录', [r['id']],
                        tool='kb.py migrate-private', actor=actor, name=name)
        if not dry_run and changed:
            write_current(root)
    return {'dry_run': dry_run, 'migrated': len(changed), 'ids': changed[:50]}


def when_text(r):
    """迁移来的旧记录只有日期（原文没有时刻），不显示 00:00Z。"""
    t = r.get('recorded_at') or ''
    if r.get('legacy') and t.endswith('T00:00:00Z'):
        return t[:10]
    return t[:16] + 'Z'


def partial_text(r):
    parts = r.get('partially_superseded_by') or []
    if not parts:
        return ''
    return '；部分被 ' + '、'.join((x.get('id') or '?') + (f'（{x["what"]}）' if x.get('what') else '') for x in parts) + ' 覆盖'


def write_if_changed(path, text, skip_prefix='生成时间：'):
    """内容（不算生成时间那一行）没变就不写，免得每次构建都让 git 里多一处改动。"""
    path = Path(path)
    if path.is_file():
        strip = lambda t: '\n'.join(l for l in t.split('\n') if not l.startswith(skip_prefix))
        if strip(path.read_text(encoding='utf-8')) == strip(text):
            return False
    write_atomic(path, text)
    return True


def classify(root, rid, *, topic, scope=(), supersedes=(), partly=(), coexists=(), new_topic=None, topic_aliases=(), by=None):
    """给“未归类”的决定（旧项目迁来的）归话题、标覆盖/部分覆盖/并存；状态是“未判定”的同时改成现行。
    规则同 decide：同话题已有的现行决定必须逐条声明 --supersedes 或 --coexists；部分覆盖用 --partly id:被覆盖的部分。"""
    if not (by or '').strip():
        raise ValueError('CLASSIFY_REFUSED: 要写 --by（谁归的类）')
    if not TOPIC_RE.fullmatch(topic or '') or topic == UNSORTED:
        raise ValueError('话题须为小写字母数字加 - 或 /，且不能是 unsorted')
    with lock(root):
        recs, errors = load(root)
        if errors:
            raise ValueError('决定记录有坏文件，先修：' + '；'.join(errors[:3]))
        by_id = {r['id']: r for r in recs}
        if rid not in by_id:
            raise ValueError(f'{rid} 不存在')
        rec = by_id[rid]
        if rec['topic'] != UNSORTED:
            raise ValueError(f'CLASSIFY_REFUSED: {rid} 已归在 {rec["topic"]}；改话题请手工改并说明')
        topics = load_topics(root)
        if topic not in topics:
            if not new_topic:
                raise ValueError(f'CLASSIFY_REFUSED: 话题 {topic} 不存在。相近的：{similar_topics(topics, topic, rec["title"]) or "无"}；新话题加 --new-topic')
            topics[topic] = {'title': new_topic, 'aliases': list(topic_aliases), 'created_at': iso(utc_now())}
        sup = list(dict.fromkeys(supersedes))
        part = []
        for p in partly:
            pid, _, what = p.partition(':')
            if pid not in by_id or not what.strip():
                raise ValueError(f'CLASSIFY_REFUSED: --partly 格式 id:被覆盖的部分，且 id 要存在：{p}')
            part.append((pid, what.strip()))
        co = []
        for c in coexists:
            cid, _, why = c.partition(':')
            if cid not in by_id or not why.strip():
                raise ValueError(f'CLASSIFY_REFUSED: --coexists 格式 id:理由，且 id 要存在：{c}')
            co.append({'id': cid, 'why': why.strip()})
        for s in sup:
            if s not in by_id or by_id[s]['status'] in ('superseded', 'withdrawn'):
                raise ValueError(f'CLASSIFY_REFUSED: 要覆盖的 {s} 不存在或已失效')
        same = [r for r in recs if r['topic'] == topic and r['status'] == 'current' and r['id'] != rid]
        missing = [r for r in same if r['id'] not in set(sup) | {c['id'] for c in co}]
        if missing:
            raise ValueError('CLASSIFY_REFUSED: 话题 ' + topic + ' 已有现行决定，必须逐条 --supersedes 或 --coexists id:理由：\n  '
                             + '\n  '.join(f'{r["id"]}｜{r["title"]}' for r in missing))
        stamp = iso(utc_now())
        rec.update(topic=topic, scope=sorted(set(rec.get('scope') or []) | set(scope)))
        if rec['status'] == 'unknown':
            rec['status'] = 'current'
        rec['supersedes'] = sorted(set(rec.get('supersedes', [])) | set(sup))
        rec['coexists_with'] = (rec.get('coexists_with') or []) + co
        rec['supersedes_partly'] = sorted(set(rec.get('supersedes_partly', [])) | {p for p, _ in part})
        note = [f'归话题 {topic}'] + [f'覆盖 {s}' for s in sup] + [f'部分覆盖 {p}：{w}' for p, w in part] + [f'与 {c["id"]} 并存：{c["why"]}' for c in co]
        rec['body'] = rec.get('body', '') + f'\n- {stamp} {by} 归类（kb classify）：' + '；'.join(note)
        for s in sup:
            old = by_id[s]
            old['status'] = 'superseded'
            old['superseded_by'] = sorted(set(old.get('superseded_by', [])) | {rid})
            old['body'] = old.get('body', '') + f'\n- {stamp} 被 {rid} 覆盖（kb classify）'
            write_atomic(old['record_path'], dump(old))
        for pid, what in part:
            old = by_id[pid]
            old.setdefault('partially_superseded_by', []).append({'id': rid, 'how': f'kb classify（{by}）', 'what': what})
            old['body'] = old.get('body', '') + f'\n- {stamp} 部分被 {rid} 覆盖：{what}（kb classify）'
            write_atomic(old['record_path'], dump(old))
        write_atomic(rec['record_path'], dump(rec))
        save_topics(root, topics)
    triage_done(root, [rid])
    write_current(root)
    return {'id': rid, 'topic': topic, 'superseded': sup, 'partly': [p for p, _ in part], 'coexists': [c['id'] for c in co]}


def _clip(text, n):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= n else text[:n - 1] + '…'


def topic_page(topic):
    return 'views/decisions/' + _slug(topic) + '.md'


def write_current(root):
    """两层：CURRENT.md 一行一条（标题截 80 字，不带原话，常读）；views/decisions/<话题>.md 带原话（开了协作时没有）、正式表述和沿革（按需读）。"""
    recs, _ = load(root)
    topics = load_topics(root)
    now = iso(utc_now())
    cur = sorted((r for r in recs if r['status'] == 'current'), key=lambda r: (r['topic'], r['recorded_at'] or '', r['id']))
    n_unknown = sum(r['status'] == 'unknown' for r in recs)
    lines = ['# 现行决定一览（脚本生成，不要手改）', '',
             f'生成时间：{now}。一行一条，不带原话。原话、正式表述和沿革：`kb.py show <id>`，或各话题页 `views/decisions/<话题>.md`。', '',
             f'现行 {len(cur)} 条，被覆盖 {sum(r["status"] == "superseded" for r in recs)} 条，撤回 {sum(r["status"] == "withdrawn" for r in recs)} 条'
             + (f'，迁移来的旧记录（现行性未判定）{n_unknown} 条' if n_unknown else '') + '。', '']

    def name_of(t):
        return '未归类（待归话题）' if t == UNSORTED else topics.get(t, {}).get('title', t)
    topic = None
    for r in cur:
        if r['topic'] != topic:
            topic = r['topic']
            lines += ['', f'## {name_of(topic)}（{topic}）']
        exp = f'；到期 {r["expires_at"]}' if r.get('expires_at') else ''
        lines.append(f'- {when_text(r)[:10]} {_clip(r["title"], 80)}{exp}{partial_text(r)}（{r["id"]}）')
    write_if_changed(ddir(root) / 'CURRENT.md', '\n'.join(lines) + '\n')
    out = Path(root) / 'views' / 'decisions'
    by_topic = {}
    for r in recs:
        if r['status'] != 'unknown':
            by_topic.setdefault(r['topic'], []).append(r)
    for t, group in by_topic.items():
        group.sort(key=lambda r: (r.get('recorded_at') or '', r['id']))
        page = [f'# {name_of(t)}（{t}）· 决定与沿革（脚本生成，不要手改）', '', f'生成时间：{now}。', '', '## 现行', '']
        live = [r for r in group if r['status'] == 'current']
        for r in live:
            q = f'\n  - 原话：“{r["user_quote"]}”' if r.get('user_quote') else ''
            q += f'\n  - 正式表述：{r["statement"]}' if r.get('statement') else ''
            q += f'\n  - 涉及的数和适用范围：{r["values"]}' if r.get('values') else ''
            bs = f'\n  - 依据：{r["basis"]}' if r.get('basis') else ''
            exp = f'；到期 {r["expires_at"]}' if r.get('expires_at') else ''
            page.append(f'- {when_text(r)} {r["title"]}{exp}{partial_text(r)}（`{r["id"]}`）{q}{bs}')
        if not live:
            page.append('（无）')
        dead = [r for r in group if r['status'] != 'current']
        if dead:
            page += ['', '## 沿革（被覆盖 / 撤回）', '']
            for r in dead:
                by = '、'.join(r.get('superseded_by') or []) or '撤回'
                page.append(f'- {when_text(r)} {_clip(r["title"], 100)}：{STATUS_ZH[r["status"]]}（{by}）（`{r["id"]}`）')
        write_if_changed(out / (_slug(t) + '.md'), '\n'.join(page) + '\n')


# ---------- 状态文件（待办、来源审阅） ----------

def state_path(root):
    return ddir(root) / '.state.json'


def read_state(root):
    p = state_path(root)
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}


def write_state(root, state):
    write_atomic(state_path(root), json.dumps(state, ensure_ascii=False, indent=2) + '\n')


# ---------- 待办 ----------

def triage(root, entries=None):
    recs, _ = load(root)
    state = read_state(root)
    done = set(state.get('triage_done', []))
    items = []
    for r in recs:
        if r['status'] == 'current' and r['topic'] == UNSORTED and r['id'] not in done:
            items.append({'id': r['id'], 'kind': 'unsorted_decision', 'what': '决定待归话题、核覆盖关系', 'title': r['title']})
    for key, v in sorted(state.get('appended_sources', {}).items()):
        if key not in done:
            items.append({'id': key, 'kind': 'appended_source', 'what': f'来源追加了 {v["to"] - v["from"]} 字节待读',
                          'path': v['path'], 'from_bytes': v['from'], 'to_bytes': v['to']})
    for key, v in sorted(state.get('changed_sources', {}).items()):
        if key not in done:
            items.append({'id': key, 'kind': 'changed_source', 'what': '来源中间有改动待读（引用它的条目摘录还在就照常现行）',
                          'path': v['path'], 'entries': v.get('entries', []), 'first_seen': v.get('first_seen'),
                          'last_seen': v.get('last_seen')})
    for key, v in sorted(state.get('drift', {}).items()):
        if key not in done:
            items.append({'id': key, 'kind': 'source_drift', 'what': '来源被改，条目摘录找不到了：改条目的 quote/结论，或确认来源该恢复',
                          **v})
    for key, v in sorted(state.get('triage', {}).items()):
        if key not in done:
            items.append({'id': key, 'kind': 'note', 'what': key, **v})
    if entries:
        for e in entries:
            cites = e.get('cited_decisions', [])
            if e.get('status') in ('superseded', 'historical'):
                continue   # 条目本身已作废或是历史，引旧决定是应该的
            if not cites or any(c['status'] not in ('superseded', 'withdrawn') for c in cites):
                continue   # 只报所引决定全部失效的条目；还引着有效决定的多半是在记沿革
            for c in cites:
                k = f'stale-cite:{e["id"]}:{c["id"]}'
                if c['status'] in ('superseded', 'withdrawn') and k not in done:
                    items.append({'id': k, 'kind': 'entry_cites_stale_decision', 'entry': e['id'], 'decision': c['id'],
                                  'what': f'条目引用的决定已{STATUS_ZH[c["status"]]}' + (f'，被 {c.get("by")} 覆盖' if c.get('by') else '')})
    return items


def triage_done(root, keys):
    state = read_state(root)
    state['triage_done'] = sorted(set(state.get('triage_done', [])) | set(keys))
    for k in keys:
        for bucket in ('appended_sources', 'changed_sources', 'triage'):
            state.get(bucket, {}).pop(k, None)
        if k.startswith('drift:'):
            # drift 销账只表示“看过了”；条目仍找不到摘录的，下次构建会以新的 first_seen 再记一次
            state.get('drift', {}).pop(k, None)
            state['triage_done'] = [x for x in state['triage_done'] if x != k]
    write_state(root, state)
    return {'done': list(keys)}


def log_review(root, keys, by):
    """来源审阅留痕（谁、何时、销了哪些），只追加。"""
    path = ddir(root) / 'review-log.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps({'at': iso(utc_now()), 'by': by, 'keys': list(keys)}, ensure_ascii=False) + '\n')


def note_changed_source(root, path, entries):
    """来源中间改过（不是只追加）：进待审清单，构建照常。同一个文件只留一条，记最早和最近看到的时间。"""
    state = read_state(root)
    srcs = state.setdefault('changed_sources', {})
    key = 'changed:' + '/'.join(Path(path).parts[-3:])
    stamp = iso(utc_now())
    if key in srcs:
        srcs[key].update(last_seen=stamp, entries=entries)
    else:
        srcs[key] = {'path': str(path), 'entries': entries, 'first_seen': stamp, 'last_seen': stamp}
    state['triage_done'] = [k for k in state.get('triage_done', []) if k != key]
    write_state(root, state)


def note_drift(root, drift):
    """条目摘录因来源被改而找不到：每次构建按当前结果重写（修好了的自动消失）。"""
    state = read_state(root)
    old = state.get('drift', {})
    new = {}
    for d in drift:
        key = f'drift:{d["entry"]}:{Path(d["source"]).name}'
        new[key] = {'entry': d['entry'], 'path': d['source'], 'problem': d['problem'],
                    'first_seen': old.get(key, {}).get('first_seen') or iso(utc_now())}
    if new != old:
        state['drift'] = new
        write_state(root, state)


def note_appended_source(root, path, frm, to):
    state = read_state(root)
    srcs = state.setdefault('appended_sources', {})
    key = 'append:' + Path(path).name
    if key in srcs:
        srcs[key]['to'] = to
    else:
        srcs[key] = {'path': str(path), 'from': frm, 'to': to, 'first_seen': iso(utc_now())}
    state['triage_done'] = [k for k in state.get('triage_done', []) if k != key]
    write_state(root, state)


# ---------- 条目和决定的关联 ----------

def _n(s):
    return re.sub(r'\s+', ' ', s).strip()


def link_entries(root, entries, recs):
    """条目 decisions 字段写的决定 id → 每个条目的 cited_decisions：[{id, status, by}]。"""
    by_id = {r['id']: r for r in recs}
    for e in entries:
        cited = {did: by_id[did] for did in (e.get('decisions') or []) if did in by_id}
        e['cited_decisions'] = [{'id': k, 'status': v['status'], 'by': ','.join(v.get('superseded_by', [])) or None}
                                for k, v in cited.items()]
    return entries
