"""协作日志、协作区扫描、索引页、结构化查找。只用标准库。

协作日志和扫描只在装了 collab 模块时才有，个人项目什么都不记：
- 日志：经工具写的文件追加一行到 <协作区>/log/<名字>.jsonl（只增不删，各写各的）：
    at、by（名字）、actor（agent / human / unknown）、label、tool、file（在协作区里的写相对协作区，否则相对项目根）、
    sha_before / sha_after、what、decisions（决定编号）、source（tool / backfill / unknown）。
  名字：--as > 环境变量 AGENT_NAME > collab 模块配置的 member > project.json 的 agent_name > main。人自己运行命令时加 --human（或 AGENT_ACTOR=human）。
- 扫描（kb.py scan）：只扫协作区，和上次快照比，找出不经工具写入的改动，记为“来源未知”，用 kb.py log-add 补登。
  快照在本机 knowledge/generated/scan-snapshot.json。只比大小和修改时间，变了才算 sha。
索引页（kb.py build 时生成，个人项目也有）：knowledge/views/index/ 下按决定（含版本链）、话题、日期、收件箱、待办；
  开了协作再加按文件、按人两页（数据来自协作日志）。
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import cloudsafe  # noqa: E402
except ImportError:          # 没装 collab 模块：一律按没开协作处理
    import cloudsafe_off as cloudsafe  # noqa: E402

ACTORS = {'agent': '（agent）', 'human': '（本人）', 'unknown': '（来源未知）'}
NAME_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,40}')
DECISION_ID_RE = re.compile(r'd-\d{8}-\d{6}-[a-z0-9]+(?:-[a-z0-9]+)*')
SKIP_DIRS = {'.git', '__pycache__', '.idea', '.vscode', 'node_modules', '.venv', 'venv', 'dist', 'build'}
SKIP_PREFIX = ('log/',)
SKIP_FILES = set()
STATUS_ZH = {'current': '现行', 'superseded': '被覆盖', 'withdrawn': '撤回', 'unknown': '未判定'}


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _pconf(root):
    try:
        d = json.loads((Path(root) / 'project.json').read_text(encoding='utf-8-sig'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def log_dir(root):
    return cloudsafe.collab_dir(root) / 'log'


def agent_name(root, given=None):
    n = given or os.environ.get('AGENT_NAME') or cloudsafe.conf(root)['member'] or _pconf(root).get('agent_name') or 'main'
    if not NAME_RE.fullmatch(str(n)):
        raise ValueError(f'名字只能用字母、数字、点、下划线、短横线：{n}')
    return str(n)


def actor_of(human=False):
    return 'human' if human or os.environ.get('AGENT_ACTOR', '').lower() == 'human' else 'agent'


def label(name, actor):
    return f'{name}{ACTORS.get(actor, "")}'


def sha_file(path):
    p = Path(path)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def rel_of(root, path):
    """在协作区里的写相对协作区，否则相对项目根。"""
    p = Path(path).resolve()
    for base in ((cloudsafe.collab_dir(root),) if cloudsafe.enabled(root) else ()) + (Path(root).resolve(),):
        try:
            return p.relative_to(base).as_posix()
        except ValueError:
            continue
    return p.name


def decision_ids(*texts):
    out = []
    for t in texts:
        out += DECISION_ID_RE.findall(str(t or ''))
    return sorted(set(out))


def log(root, file, before, after, what, decisions=(), tool=None, actor=None, name=None, source='tool', extra=None):
    """追加一行。没开协作什么都不做；写日志失败不挡主操作（返回 None）。"""
    if not cloudsafe.enabled(root):
        return None
    try:
        name = agent_name(root, name)
        actor = actor or actor_of()
        row = {'at': now(), 'by': name, 'actor': actor, 'label': label(name, actor), 'tool': tool,
               'file': rel_of(root, file) if file else None, 'sha_before': before, 'sha_after': after,
               'what': (what or '').strip() or None, 'decisions': sorted(set(d for d in decisions if d)), 'source': source}
        if extra:
            row.update(extra)
        d = log_dir(root)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f'{name}.jsonl', 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
        return row
    except (OSError, ValueError):
        return None


def all_rows(root):
    d = log_dir(root)
    rows = []
    for p in sorted(d.glob('*.jsonl')) if d.is_dir() else []:
        for ln in p.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict):
                rows.append(r)
    return sorted(rows, key=lambda r: (r.get('at') or '', r.get('by') or '', r.get('file') or ''))


def backfill(root, file, what, decisions=(), on_behalf=None, human=False, name=None):
    if not cloudsafe.enabled(root):
        raise ValueError('这个项目没装 collab 模块，没有协作日志')
    p = Path(file)
    p = p if p.is_absolute() else cloudsafe.collab_dir(root) / p
    if not p.exists():
        raise ValueError(f'文件不存在：{file}')
    extra = {'on_behalf': on_behalf} if on_behalf else None
    return log(root, p, None, sha_file(p), what, list(decisions) + decision_ids(what), tool='kb.py log-add',
               actor=actor_of(human), name=name, source='backfill', extra=extra)


# ---------- 扫描 ----------

def _snap_path(root):
    return Path(root) / 'knowledge' / 'generated' / 'scan-snapshot.json'


def _skip(rel, extra_prefix):
    low = rel.lower()
    if low in SKIP_FILES or low.startswith(SKIP_PREFIX + extra_prefix):
        return True
    name = low.rsplit('/', 1)[-1]
    return name.startswith('.') or name.endswith(('.tmp', '.pyc'))


def walk(root, extra_prefix=()):
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.'))
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            rel = p.relative_to(root).as_posix()
            if not _skip(rel, extra_prefix):
                yield rel, p


def scan(root, record=True, update=True, name=None):
    """只扫协作区。返回 {baseline, checked, changed, known, unknown: [...]}。"""
    proj = Path(root)
    if not cloudsafe.enabled(proj):
        raise ValueError('这个项目没装 collab 模块，不用扫描')
    root = cloudsafe.collab_dir(proj)
    if not root.is_dir():
        raise ValueError(f'协作区目录不存在：{root.as_posix()}')
    extra = ()
    sp = _snap_path(proj)
    try:
        old = json.loads(sp.read_text(encoding='utf-8')) if sp.is_file() else None
    except ValueError:
        old = None
    old_files = (old or {}).get('files', {})
    new_files = {}
    for rel, p in walk(root, extra):
        try:
            st = p.stat()
        except OSError:
            continue
        key = [st.st_size, st.st_mtime_ns]
        prev = old_files.get(rel)
        if prev and prev[:2] == key:
            new_files[rel] = prev
        elif old is None:
            new_files[rel] = key + [None]          # 第一次只记大小和时间，不读内容
        else:
            try:
                new_files[rel] = key + [sha_file(p)]
            except OSError:
                new_files[rel] = key + [None]

    def save():
        if update:
            sp.parent.mkdir(parents=True, exist_ok=True)
            tmp = sp.with_name(sp.name + '.tmp')
            tmp.write_text(json.dumps({'at': now(), 'files': new_files}, ensure_ascii=False) + '\n', encoding='utf-8')
            tmp.replace(sp)
    if old is None:
        save()
        return {'baseline': True, 'checked': len(new_files), 'changed': 0, 'known': 0, 'unknown': [],
                'note': '第一次扫描：已建立快照。之后每次 scan 报的是这次以来的改动'}
    logged = {}
    for r in all_rows(proj):
        if r.get('file'):
            logged.setdefault(r['file'], set()).add(r.get('sha_after'))
    changed, unknown = [], []
    for rel in sorted(set(old_files) | set(new_files)):
        a, b = old_files.get(rel), new_files.get(rel)
        if a == b or (a and b and a[:2] == b[:2]) or (a and b and a[2] and a[2] == b[2]):
            continue
        kind = 'new' if a is None else 'deleted' if b is None else 'modified'
        sha = b[2] if b else None
        changed.append(rel)
        if rel in logged and (sha in logged[rel] or kind == 'deleted'):
            continue
        unknown.append({'file': rel, 'change': kind, 'sha_before': a[2] if a else None, 'sha_after': sha})
    if record and unknown:
        zh = {'new': '新增', 'deleted': '删除', 'modified': '修改'}
        for u in unknown:
            log(proj, root / u['file'], u['sha_before'], u['sha_after'], f'扫描发现不经工具的改动（{zh[u["change"]]}），来源未知，待补登',
                tool='kb.py scan', actor='unknown', name=name, source='unknown')
    save()
    return {'baseline': False, 'since': old.get('at'), 'checked': len(new_files), 'changed': len(changed),
            'known': len(changed) - len(unknown), 'unknown': unknown}


def scan_text(res):
    if res.get('baseline'):
        return f'{res["note"]}（{res["checked"]} 个文件）'
    L = [f'自 {res["since"]} 以来改动 {res["changed"]} 个文件：经工具写入 {res["known"]} 个，来源未知 {len(res["unknown"])} 个。']
    for u in res['unknown'][:50]:
        L.append(f'- [{u["change"]}] {u["file"]}')
    if len(res['unknown']) > 50:
        L.append(f'- ……还有 {len(res["unknown"]) - 50} 个（--json 看全部）')
    if res['unknown']:
        L.append('来源未知的已记进日志（actor=unknown）。查清是谁改的再补登：kb.py log-add <文件> --what "<改了什么>" [--decision <id>] [--on-behalf <谁>]')
    return '\n'.join(L)


# ---------- 索引页 ----------

def _jsonl(path):
    out = []
    try:
        for ln in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
    except OSError:
        pass
    return out


def chain(r, by_id):
    """一条决定的版本链：最早 → 最新（沿 supersedes 往前、superseded_by 往后）。"""
    seen, back, cur = set(), [], r
    while cur and cur['id'] not in seen:
        seen.add(cur['id'])
        back.append(cur['id'])
        prev = [by_id[s] for s in cur.get('supersedes') or [] if s in by_id]
        cur = prev[0] if prev else None
    back.reverse()
    cur, fwd = r, []
    while True:
        nxt = [by_id[s] for s in cur.get('superseded_by') or [] if s in by_id and s not in seen]
        if not nxt:
            break
        cur = nxt[0]
        seen.add(cur['id'])
        fwd.append(cur['id'])
    return back + fwd


def index_pages(proj_root, recs, topics=None):
    """返回 {相对 knowledge/ 的路径: 内容}。只依赖数据文件，谁重建都一样（不写生成时间）。"""
    root = Path(proj_root)
    collab = cloudsafe.enabled(root)
    rows = all_rows(root) if collab else []
    by_id = {r['id']: r for r in recs if r.get('status') != 'unknown'}
    topics = topics or {}
    head = '（kb.py build 生成，不要手改。数据源：决定记录、收件箱、待办，开了协作再加协作日志。）'

    def line(r):
        decs = '、'.join(r.get('decisions') or []) or '—'
        return f'- {(r.get("at") or "")[:16]}Z {r.get("label") or r.get("by")}｜{r.get("file") or "—"}｜{r.get("what") or ""}｜决定 {decs}'

    def title(r):
        return r.get('statement') or r.get('title')
    pages = {}
    # 按决定（含版本链）
    L = ['# 索引 · 按决定', '', head, '']
    files_of = {}
    for r in rows:
        for d in r.get('decisions') or []:
            files_of.setdefault(d, []).append(r)
    for rid in sorted(by_id, key=lambda i: (by_id[i].get('recorded_at') or '', i)):
        r = by_id[rid]
        L.append(f'## {rid}')
        L.append(f'- {r.get("title")}（{STATUS_ZH.get(r.get("status"), r.get("status"))}）')
        if r.get('statement'):
            L.append(f'- 正式表述：{r["statement"]}')
        L.append(f'- 决定人：{r.get("by") or r.get("authority") or "（未写）"}；依据：{r.get("basis") or "（未写）"}')
        if r.get('values'):
            L.append(f'- 涉及的数和范围：{r["values"]}')
        ch = chain(r, by_id)
        if len(ch) > 1:
            L.append('- 版本链：' + ' → '.join(f'{c}{"（现行）" if by_id[c]["status"] == "current" else ""}' for c in ch))
        for x in files_of.get(rid, []):
            L.append('  ' + line(x))
        L.append('')
    pages['views/index/by-decision.md'] = '\n'.join(L) + '\n'
    # 按话题：现行版本 + 链
    L = ['# 索引 · 按话题', '', head, '']
    by_topic = {}
    for r in by_id.values():
        by_topic.setdefault(r.get('topic') or '—', []).append(r)
    for t in sorted(by_topic):
        L.append(f'## {topics.get(t, {}).get("title", t)}（{t}）')
        for r in sorted(by_topic[t], key=lambda x: x.get('recorded_at') or ''):
            L.append(f'- {(r.get("recorded_at") or "")[:10]} {STATUS_ZH.get(r["status"], r["status"])}｜{title(r)}（{r["id"]}）')
        L.append('')
    pages['views/index/by-topic.md'] = '\n'.join(L) + '\n'
    # 按文件
    L = ['# 索引 · 按文件', '', head, '']
    by_file = {}
    for r in rows:
        by_file.setdefault(r.get('file') or '—', []).append(r)
    for f in sorted(by_file):
        L += [f'## {f}', ''] + [line(x) for x in by_file[f]] + ['']
    if collab:
        pages['views/index/by-file.md'] = '\n'.join(L) + '\n'
    # 按人
    L = ['# 索引 · 按人', '', head, '']
    by_who = {}
    for r in rows:
        by_who.setdefault(r.get('label') or r.get('by'), []).append(r)
    for w in sorted(by_who):
        L += [f'## {w}', ''] + [line(x) for x in by_who[w]] + ['']
    deciders = {}
    for r in by_id.values():
        deciders.setdefault(r.get('by') or r.get('authority') or '（未写）', []).append(r)
    L += ['## 决定人', '']
    for w in sorted(deciders):
        L.append(f'### {w}')
        L += [f'- {(x.get("recorded_at") or "")[:10]} {x.get("title")}（{x["id"]}）' for x in sorted(deciders[w], key=lambda x: x.get('recorded_at') or '')]
        L.append('')
    if collab:
        pages['views/index/by-person.md'] = '\n'.join(L) + '\n'
    # 按日期
    L = ['# 索引 · 按日期', '', head, '']
    by_day, dec_day = {}, {}
    for r in rows:
        by_day.setdefault((r.get('at') or '')[:10], []).append(r)
    for r in by_id.values():
        dec_day.setdefault((r.get('recorded_at') or '')[:10], []).append(r)
        by_day.setdefault((r.get('recorded_at') or '')[:10], [])
    for day in sorted(by_day, reverse=True):
        L += [f'## {day or "（无日期）"}', '']
        for x in sorted(dec_day.get(day, []), key=lambda x: x.get('recorded_at') or ''):
            L.append(f'- 决定 {x["id"]}：{x.get("title")}')
        L += [line(x) for x in by_day[day]] + ['']
    pages['views/index/by-date.md'] = '\n'.join(L) + '\n'
    # 收件箱：每个去重键只留最新一条
    ib = _pconf(root).get('inbox') or {}
    idir = Path(str(ib.get('dir') or 'ops/inbox'))
    idir = idir if idir.is_absolute() else root / idir
    ext = str(ib.get('file') or '').strip()
    ipath = (Path(ext) if Path(ext).is_absolute() else root / ext) if ext else idir / 'inbox.jsonl'
    msgs = _jsonl(ipath)
    latest = {}
    for m in msgs:
        latest[m.get('key') or m.get('task') or m.get('id')] = m
    L = ['# 索引 · 收件箱（每个去重键只留最新一条）', '', head, '']
    for st in ('NEED_DECISION', 'BLOCKED', 'FAILED', 'PROGRESS', 'DONE'):
        group = sorted((m for m in latest.values() if m.get('status') == st), key=lambda m: m.get('ts') or '', reverse=True)
        if group:
            L += [f'## {st}（{len(group)}）', '']
            L += [f'- {(m.get("ts") or "")[:16]}Z {m.get("task")}：{m.get("summary", "")[:120]}'
                  + (f'（{m["file"]}）' if m.get('file') else '') + (f' ← {m["from"]}' if m.get('from') else '') for m in group]
            L.append('')
    pend = {}
    try:
        pend = json.loads((idir / 'pending.json').read_text(encoding='utf-8')).get('items', {})
    except (OSError, ValueError):
        pass
    openp = [p for p in pend.values() if p.get('status') == 'open']
    L += [f'## 给用户的待决清单（未决 {len(openp)}）', '']
    L += [f'- {p.get("key")}：{p.get("question")}' + (f'（推荐：{p["recommend"]}）' if p.get('recommend') else '') for p in openp] or ['（无）']
    pages['views/index/inbox.md'] = '\n'.join(L) + '\n'
    # 待办
    tasks = _jsonl(root / 'ops' / 'tasks.jsonl')
    L = ['# 索引 · 待办', '', head, '']
    for st, zh in (('todo', '待做'), ('done', '做完'), ('skipped', '跳过')):
        group = sorted((t for t in tasks if t.get('status') == st), key=lambda t: t.get('due') or '')
        if group:
            L += [f'## {zh}（{len(group)}）', '']
            L += [f'- {t.get("id")} 应完成 {t.get("due")}｜{t.get("owner") or "—"}｜{t.get("what")}' for t in group]
            L.append('')
    pages['views/index/tasks.md'] = '\n'.join(L) + '\n'
    pages['views/index/README.md'] = ('# 索引页\n\n' + head + '\n\n- [按决定（含版本链）](by-decision.md)\n- [按话题](by-topic.md)\n'
                                      + ('- [按文件](by-file.md)\n- [按人](by-person.md)\n' if collab else '') + '- [按日期](by-date.md)\n'
                                      '- [收件箱](inbox.md)\n- [待办](tasks.md)\n'
                                      '- agi 决策：[按轮次](../agi-decisions/by-round.md)、[按智能体](../agi-decisions/by-agent.md)\n\n'
                                      '查“某个数是谁、依据什么改的”：在按文件或按决定页找到条目，再 `kb.py show <决定编号>`。\n')
    return pages


# ---------- 结构化查找（kb.py find）：线性扫数据文件，不建库 ----------

def find(proj_root, recs, file=None, by=None, since=None, until=None, status=None, topic=None, kinds=None):
    """按文件、人、日期、状态、话题筛决定、日志、收件箱、待办。返回 [{kind, at, id, text}]，按时间倒序。"""
    root = Path(proj_root)
    kinds = set(kinds or ('decision', 'log', 'inbox', 'task'))
    f = (file or '').replace('\\', '/').lower().strip('/')
    who = (by or '').lower()
    st = (status or '').lower()

    def in_time(t):
        t = (t or '')[:10]
        return (not since or t >= since[:10]) and (not until or t <= until[:10])
    out = []
    logs = all_rows(root) if cloudsafe.enabled(root) else []
    if 'decision' in kinds:
        touched = {}
        for r in logs:
            for d in r.get('decisions') or []:
                touched.setdefault(d, set()).add((r.get('file') or '').lower())
        for r in recs:
            if not in_time(r.get('recorded_at')):
                continue
            if st and st not in (r.get('status') or '').lower():
                continue
            if topic and not str(r.get('topic') or '').startswith(topic):
                continue
            if who and who not in ' '.join(str(r.get(k) or '') for k in ('by', 'authority', 'relayed_by')).lower():
                continue
            if f and not any(f in x for x in touched.get(r['id'], ())):
                continue
            out.append({'kind': 'decision', 'at': r.get('recorded_at'), 'id': r['id'],
                        'text': f'{STATUS_ZH.get(r.get("status"), r.get("status"))}｜{r.get("statement") or r.get("title")}'})
    if 'log' in kinds and not topic:
        for r in logs:
            if not in_time(r.get('at')) or (f and f not in (r.get('file') or '').lower()):
                continue
            if who and who not in (r.get('label') or r.get('by') or '').lower():
                continue
            if st and st not in (r.get('source') or '').lower() and st not in (r.get('actor') or '').lower():
                continue
            out.append({'kind': 'log', 'at': r.get('at'), 'id': r.get('file'), 'text': f'{r.get("label")}｜{r.get("what") or ""}'})
    if 'inbox' in kinds and not topic:
        ib = _pconf(root).get('inbox') or {}
        idir = Path(str(ib.get('dir') or 'ops/inbox'))
        idir = idir if idir.is_absolute() else root / idir
        ext = str(ib.get('file') or '').strip()
        ipath = (Path(ext) if Path(ext).is_absolute() else root / ext) if ext else idir / 'inbox.jsonl'
        for m in _jsonl(ipath):
            if not in_time(m.get('ts')) or (f and f not in str(m.get('file') or '').replace('\\', '/').lower()):
                continue
            if who and who not in str(m.get('from') or '').lower():
                continue
            if st and st != str(m.get('status') or '').lower():
                continue
            out.append({'kind': 'inbox', 'at': m.get('ts'), 'id': m.get('key') or m.get('task'), 'text': f'[{m.get("status")}] {m.get("summary", "")[:120]}'})
    if 'task' in kinds and not topic and not f:
        for t in _jsonl(root / 'ops' / 'tasks.jsonl'):
            if not in_time(t.get('due')) or (who and who not in str(t.get('owner') or '').lower()):
                continue
            if st and st != str(t.get('status') or '').lower():
                continue
            out.append({'kind': 'task', 'at': t.get('due'), 'id': t.get('id'), 'text': f'{t.get("status")}｜{t.get("what")}'})
    return sorted(out, key=lambda x: x.get('at') or '', reverse=True)
