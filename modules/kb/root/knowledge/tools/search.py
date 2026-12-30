"""知识库检索。只用 Python 标准库（sqlite3 的 FTS5）。

做法：
- 中文按二元组预切分后进 FTS5（unicode61 不会给中文分词，trigram 又查不了两个字的词），排序用 bm25，标题 / 别名范围 / 正文分列加权。
- 硬过滤在排序之前：被覆盖、撤回、未判定、历史、过期的缺省不出现（--history 才出），相关度和外扩都绕不过。
- 长问句按标点拆开各自查，取最高分；问题里逐字出现条目别名的直接算命中。
- 结果缺省只给一行摘要（两步取：先 query，再 show <id> 看全文）。
- 外扩：从前几条直接命中出发沿关系走一步，带回字面不沾边但有关系的条目，单列、有配额、枢纽不经过。
- 规则门：给 UserPromptSubmit hook 用，不调模型；没有强线索（知识库里的名词、回忆线索词）就不注入。
"""
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time

# ---------------------------------------------------------------------------------------------- 现行性（构建和查询共用）

# 条目正文开头的“〔部分过时｜…〕/【已过时】/〔已被 X 覆盖〕”批注：值改了却没改 status、标题、结论。
STALE_BANNER = re.compile(r'^[>\s*]*[〔【]\s*(部分过时|已过时|已过期|已被[^〕】]{0,60}(覆盖|取代|替代))', re.M)
ACTIVE_STATUSES = {'confirmed', 'planned', 'unresolved', 'snapshot'}
REVIEW_KINDS = {'gap'}
REVIEW_STATUSES = {'planned', 'unresolved'}
REVIEW_DEFAULT_DAYS = 14
HIDDEN_STATUSES = {'superseded', 'withdrawn', 'unknown', 'historical', '撤回', '被推翻'}   # 缺省不出现，--history 才出


def parse_when(value):
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def stale_banner(item):
    """正文前 400 字里的过时批注原文；status 已是 superseded/historical 的不算。"""
    if item.get('status') not in ACTIVE_STATUSES:
        return None
    match = STALE_BANNER.search(str(item.get('body', ''))[:400])
    return match.group(0).strip(' >*') if match else None


def needs_review(item):
    return item.get('kind') in REVIEW_KINDS or item.get('status') in REVIEW_STATUSES


def review_due(item):
    """gap / planned / unresolved 的复核日：review_by，缺省 updated + 14 天。"""
    if not needs_review(item):
        return None
    try:
        if item.get('review_by'):
            return date.fromisoformat(item['review_by'])
        return date.fromordinal(date.fromisoformat(item['updated']).toordinal() + REVIEW_DEFAULT_DAYS)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------- 切词

_ASCII = re.compile(r'[a-z0-9]+')
_CJK = re.compile(r'[㐀-鿿]+')
_SPLIT = re.compile(r'[？?。！!；;，,、\n]+')


def tokens(text):
    """英文数字按词；中文连续串切二元组（单个字自成一词）。索引和查询两端用同一个函数。"""
    low = str(text or '').lower()
    out = _ASCII.findall(low)
    for run in _CJK.findall(low):
        if len(run) == 1:
            out.append(run)
        else:
            out.extend(run[i:i + 2] for i in range(len(run) - 1))
    return out


def cover_units(text):
    """算覆盖度用的单位：英文数字词各算一个；中文按字算，每个字带着包含它的一到两个二元组。切法和 tokens() 一致。"""
    low = str(text or '').lower()
    units = [(t,) for t in _ASCII.findall(low)]
    for run in _CJK.findall(low):
        if len(run) == 1:
            units.append((run,))
            continue
        grams = [run[i:i + 2] for i in range(len(run) - 1)]
        units.extend(tuple(grams[max(0, i - 1):i + 1]) for i in range(len(run)))
    return units


def tok_text(text):
    return ' '.join(tokens(text))


def compact(text):
    return re.sub(r'[\s\W_]+', '', str(text or '').lower(), flags=re.U)


def query_parts(text):
    """整句 + 各分句（口语长句整句去比很吃亏；拆开各自查，取最高分）。"""
    s = str(text or '').strip()[:500]
    if not s:
        return []
    parts = [p.strip() for p in _SPLIT.split(s) if len(compact(p)) >= 3]
    return list(dict.fromkeys([s] + parts))[:6]


def gist_of(item):
    """一行摘要：决定给正式表述（旧格式给原话），agi 决策给角色/轮次与选择，条目给“结论”下的第一句。"""
    if item.get('record_type') == 'decision':
        st = item.get('statement')
        if st:
            return _clip(st, 120)
        q = item.get('user_quote')      # 旧格式记录
        return ('原话“' + _clip(q, 90) + '”') if q else ''
    if item.get('record_type') == 'agi-decision':
        ag = item.get('agent') or {}
        return _clip(f'{ag.get("role", "")}/{ag.get("model", "")} R{ag.get("round", "")}｜选择：{item.get("chosen", "")}｜状态：{item.get("status", "")}', 120)
    lines = [l.strip() for l in str(item.get('body', '')).split('\n')]
    lines = [l for l in lines if l and not l.startswith('#') and not l.startswith('<!--')]
    return _clip(lines[0].lstrip('-* '), 120) if lines else ''


def _clip(text, n):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= n else text[:n - 1] + '…'


# ---------------------------------------------------------------------------------------------- 建索引

def static_state(item, replaced_by, partly_by):
    """不随时间变的现行性（构建时算好）：返回 (currency, notes)。过期、复核逾期这两样随时间变，查询时再判。"""
    notes = []
    if item.get('record_type') == 'agi-decision':
        st = item.get('status')
        if st == '撤回':
            return 'withdrawn', ['已撤回']
        if st == '被推翻':
            sb = list(item.get('superseded_by') or [])
            return 'superseded', [('被 ' + '、'.join(sb) + ' 推翻') if sb else '已被推翻']
        return 'current', []
    is_dec = item.get('record_type') == 'decision'
    sb = item.get('superseded_by')
    superseders = sorted(set(replaced_by.get(item['id'], []) + ([sb] if isinstance(sb, str) else list(sb or []))))
    cites = item.get('cited_decisions', [])
    stale_cites = [c for c in cites if c['status'] in ('superseded', 'withdrawn')]
    if stale_cites and len(stale_cites) < len(cites):
        notes.append('另引了已失效的旧决定（多半是记沿革）：' + '、'.join(c['id'] for c in stale_cites))
        stale_cites = []
    if stale_cites:
        notes.append('所引决定已失效：' + '；'.join(c['id'] + (f' 被 {c["by"]} 覆盖' if c.get('by') else '（撤回）') for c in stale_cites))
    if is_dec and item['status'] == 'unknown':
        notes.append('迁移来的旧记录，现行性未判定；以引用它的现行条目或新决定为准')
    if is_dec and item.get('legacy_partly'):
        notes.append('部分被 ' + '、'.join(str(x) for x in item['legacy_partly']) + ' 覆盖，读原文分清哪部分还有效')
    if is_dec and item['status'] == 'withdrawn':
        notes.append('已撤回')
    if superseders:
        notes.append('被 ' + '、'.join(superseders) + ' 替代')
    if partly_by.get(item['id']):
        notes.append('部分被 ' + '；'.join(partly_by[item['id']]) + ' 覆盖')
    if item.get('source_drift'):
        notes.append('来源被改过、摘录找不到了（待审）：' + _clip('；'.join(item['source_drift']), 100))
    banner = stale_banner(item)
    if banner and not partly_by.get(item['id']):
        notes.append(f'正文自注“{banner[:24]}”，标题和结论可能是旧值')
    if item['status'] in ('superseded', 'withdrawn', 'unknown', 'historical'):
        cur = item['status']
    elif item.get('source_drift'):
        cur = 'source_drift'
    elif superseders or partly_by.get(item['id']) or banner or stale_cites or item.get('legacy_partly'):
        cur = 'partially_superseded'
    else:
        cur = 'current'
    return cur, notes


def build_index(con, items, docs, conf, usage=None, code_index=None):
    """items：条目和决定记录（同一种字典，决定带 record_type='decision'）。"""
    usage = usage or {}
    con.executescript('''
        CREATE TABLE items(id TEXT PRIMARY KEY, rtype TEXT, kind TEXT, status TEXT, title TEXT, gist TEXT, updated TEXT,
                           expires_at TEXT, review_due TEXT, topic TEXT, durability TEXT, usage INTEGER, currency TEXT, meta TEXT);
        CREATE TABLE payload(id TEXT PRIMARY KEY, json TEXT);
        CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, title, keys, body, tokenize='unicode61');
        CREATE VIRTUAL TABLE vocab USING fts5vocab(search, row);
        CREATE TABLE edges(src TEXT, dst TEXT, type TEXT, reason TEXT);
        CREATE INDEX edges_src ON edges(src); CREATE INDEX edges_dst ON edges(dst);
        CREATE TABLE degree(id TEXT PRIMARY KEY, n INTEGER);
        CREATE TABLE names(name TEXT, id TEXT);
        CREATE TABLE docs(path TEXT PRIMARY KEY, rel TEXT, title TEXT, heads TEXT, toks TEXT);
        CREATE TABLE code(path TEXT PRIMARY KEY, lang TEXT, summary TEXT, symbols TEXT);
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    ''')
    ids = {x['id'] for x in items}
    replaced_by, partly_by = {}, {}
    for x in items:
        for rel in x.get('relations', []):
            if rel.get('type') == 'supersedes':
                replaced_by.setdefault(rel['target'], []).append(x['id'])
        for part in x.get('partially_superseded_by', []) or []:
            if isinstance(part, dict) and part.get('target'):
                partly_by.setdefault(x['id'], []).append(f'{part["target"]}（{part.get("what", "")}）')
    edges = []
    name_rows = {}
    for x in items:
        is_dec = x.get('record_type') == 'decision'
        is_agi = x.get('record_type') == 'agi-decision'
        rtype = 'decision' if is_dec else ('agi-decision' if is_agi else 'entry')
        cur, notes = static_state(x, replaced_by, partly_by)
        exp = x.get('decision_expires_at') if is_dec else (x.get('expires_at') or x.get('valid_until'))
        due = review_due(x)
        labels = [compact(v) for v in [x['title']] + list(x.get('aliases', []))]
        meta = {'notes': notes, 'labels': [l for l in labels if len(l) >= 2], 'quote': x.get('statement') or x.get('user_quote'),
                'path': x.get('entry_path'), 'scope': x.get('scope', []), 'generations': x.get('generations', []),
                'code_refs': [r for r in x.get('code_refs', []) if isinstance(r, dict)][:5],
                'observed_at': x.get('observed_at'), 'hypothesis_status': x.get('hypothesis_status')}
        con.execute('INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (x['id'], rtype, x['kind'], x['status'], x['title'], gist_of(x), x.get('updated'),
                     exp, due.isoformat() if due else None, x.get('topic'), x.get('durability'), int(usage.get(x['id'], 0)), cur,
                     json.dumps(meta, ensure_ascii=False)))
        con.execute('INSERT INTO payload VALUES(?,?)', (x['id'], json.dumps(x, ensure_ascii=False)))
        keys = ' '.join(list(x.get('scope', [])) + list(x.get('aliases', [])) + list(x.get('tags', [])) + list(x.get('generations', []))
                        + [x['id'], x.get('topic') or ''])
        extra_text = ''
        if is_agi:
            outs = ' '.join(str(o.get('summary') or '') for o in x.get('outcome') or [])
            extra_text = '\n'.join(str(x.get(k) or '') for k in ('trigger', 'chosen', 'rationale', 'criteria')) + '\n' + outs
        else:
            extra_text = '\n'.join(str(x.get(k) or '') for k in ('statement', 'values', 'user_quote'))
        con.execute('INSERT INTO search VALUES(?,?,?,?)',
                    (x['id'], tok_text(x['title']), tok_text(keys), tok_text(extra_text + '\n' + x.get('body', ''))))
        for alias in x.get('aliases', []):
            c = compact(alias)
            if len(c) >= (2 if _CJK.search(c) else 3):
                name_rows.setdefault(c, set()).add(x['id'])
        for rel in x.get('relations', []):
            if rel.get('target') in ids and rel.get('type') != 'supersedes':
                edges.append((x['id'], rel['target'], rel['type'], rel.get('reason', '')))
        for did in x.get('decisions', []) or []:
            if did in ids:
                edges.append((x['id'], did, 'decides', '条目写明依据这条决定'))
        if is_agi:
            links = x.get('links') or {}
            for eid in links.get('entries') or []:
                if eid in ids:
                    edges.append((x['id'], eid, 'decides', 'agi 决策关联条目'))
            for eid in links.get('experiments') or []:
                if eid in ids:
                    edges.append((x['id'], eid, 'drives_experiment', 'agi 决策驱动实验'))
            for did in (x.get('authority') or {}).get('user_decisions') or []:
                if did in ids:
                    edges.append((x['id'], did, 'authorized_by', 'agi 决策依据的用户决定'))
    # 同话题的现行决定互为邻居（组太大就不连，免得成团）
    by_topic = {}
    for x in items:
        if x.get('record_type') == 'decision' and x['status'] == 'current' and x.get('topic') not in (None, 'unsorted'):
            by_topic.setdefault(x['topic'], []).append(x['id'])
    for topic, group in by_topic.items():
        if 2 <= len(group) <= 6:
            edges += [(a, b, 'same_topic', f'同一话题 {topic}') for i, a in enumerate(group) for b in group[i + 1:]]
    con.executemany('INSERT INTO edges VALUES(?,?,?,?)', edges)
    deg = {}
    for a, b, _, _ in edges:
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
    con.executemany('INSERT INTO degree VALUES(?,?)', deg.items())
    # 名词表：别名对上太多条目的（太常见）不当线索
    cap = int(conf['inject'].get('name_max_items', 5))
    con.executemany('INSERT INTO names VALUES(?,?)', [(n, i) for n, group in name_rows.items() if len(group) <= cap for i in group])
    for d in docs:
        con.execute('INSERT INTO docs VALUES(?,?,?,?,?)', (d['path'], d['rel'], d['title'], '\n'.join(d['heads']),
                                                         tok_text(d['title'] + ' ' + ' '.join(d['heads']))))
    for path, f in ((code_index or {}).get('files') or {}).items():
        syms = ' '.join(f'{s.get("name")}:{s.get("line")}' for s in f.get('symbols', [])[:200])
        con.execute('INSERT OR REPLACE INTO code VALUES(?,?,?,?)', (path, f.get('lang'), f.get('summary') or '', syms))
    con.execute('INSERT INTO meta VALUES(?,?)', ('n_items', str(len(items))))
    con.commit()
    return {'edges': len(edges), 'names': sum(len(g) for g in name_rows.values())}


# ---------------------------------------------------------------------------------------------- 查询

def _open(root, trial=None):
    db = Path(trial or root) / 'generated' / 'index.sqlite'
    import source_policy as policy
    policy.current(root)
    policy.path_ok(root,db)
    if not db.is_file():raise ValueError('索引不存在，先运行 kb.py build')
    con=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        con.execute("BEGIN")
        policy.authorize(root,con)
        return con
    except BaseException:
        con.close()
        raise ValueError(policy.BLOCK) from None


def _strip_stop(text, stopwords):
    low = str(text or '').lower()
    for w in stopwords:
        low = low.replace(w, ' ')
    return low


def _head(row, meta, now, today):
    """返回 (currency, head, hidden)。hidden：'history' | 'expired' | None。"""
    cur, notes = row['currency'], list(meta.get('notes', []))
    hidden = 'history' if row['status'] in HIDDEN_STATUSES else None
    if row['expires_at']:
        try:
            if parse_when(row['expires_at']) <= now:
                notes.append(f'已过有效期（{row["expires_at"]}）')
                if cur == 'current':
                    cur = 'expired'
                hidden = hidden or 'expired'
        except ValueError:
            pass
    if row['review_due'] and row['review_due'] < today and cur == 'current':
        notes.append(f'复核已逾期（{row["review_due"]}）')
        cur = 'review_overdue'
    kind = '决定' if row['rtype'] == 'decision' else ('agi 决策' if row['rtype'] == 'agi-decision' else row['kind'])
    if row['kind'] == 'hypothesis' and meta.get('hypothesis_status'):
        kind = f'hypothesis({meta["hypothesis_status"]})'
    if row['rtype'] == 'agi-decision' and cur == 'current':
        state = f'现行·{row["status"]}'
    else:
        state = '现行' if cur == 'current' else ('；'.join(notes) or cur)
    when = row['updated'] or ''
    if row['durability'] == 'temporary' or row['kind'] == 'snapshot':
        when = f'{(meta.get("observed_at") or row["updated"] or "")[:10]} 当时'
    return cur, f'[{state} | {kind} | {when}]', hidden


def _idf(con, toks, n):
    if not toks:
        return {}, set()
    marks = ','.join('?' * len(toks))
    df = dict(con.execute(f'SELECT term, doc FROM vocab WHERE term IN ({marks})', list(toks)).fetchall())
    return {t: math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5)) for t in toks}, {t for t in toks if not df.get(t)}


def query(root, text, limit=8, include_history=False, generation=None, scope=None, conf=None, expand=None, log=True,
          min_coverage=None, trial=None):
    t0 = time.perf_counter()
    sc = conf['search']
    import source_policy as policy
    started = policy.current(root)
    con = _open(root,trial)
    con.row_factory = sqlite3.Row
    try:
        n = int((con.execute("SELECT value FROM meta WHERE key='n_items'").fetchone() or ['1'])[0]) or 1
        raw = str(text or '').strip()
        parts = query_parts(_strip_stop(raw, sc['stopwords']))
        w = sc['weights']
        cand, part_toks, part_units = {}, [], []
        for part in parts:
            toks = list(dict.fromkeys(tokens(part)))
            if not toks:
                continue
            part_toks.append(toks)
            part_units.append(cover_units(part))
            match = ' OR '.join('"' + t.replace('"', '') + '"' for t in toks)
            for r in con.execute('SELECT id, -bm25(search, 0.0, ?, ?, ?) AS s FROM search WHERE search MATCH ? ORDER BY s DESC LIMIT 80',
                                 (w[0], w[1], w[2], match)):
                if r['s'] > cand.get(r['id'], 0):
                    cand[r['id']] = r['s']
        # 点名：问题里逐字出现条目的别名，或问题整句包含在标题里
        cq = compact(raw)
        named, exact = set(), set()
        if len(cq) >= 2:
            for r in con.execute('SELECT name, id FROM names'):
                if r['name'] in cq:
                    named.add(r['id'])
        ids = sorted(cand, key=lambda i: -cand[i])[:80] + [i for i in named if i not in cand]
        rows = {}
        for chunk in (ids[i:i + 400] for i in range(0, len(ids), 400)):
            marks = ','.join('?' * len(chunk))
            for r in con.execute(f'SELECT * FROM items WHERE id IN ({marks})', chunk):
                rows[r['id']] = r
        now = datetime.now(timezone.utc)
        today = now.date().isoformat()
        hidden = {'history': 0, 'expired': 0}
        kept = []
        for i in ids:
            r = rows.get(i)
            if not r:
                continue
            meta = json.loads(r['meta'])
            if not _in_scope(meta,scope,generation):
                continue
            cur, head, hid = _head(r, meta, now, today)
            labels = meta.get('labels', [])
            if cq and len(cq) >= 2 and any(cq in l or (len(l) >= 4 and l in cq) for l in labels):
                named.add(i)
            if cq and cq in labels:
                exact.add(i)
            if hid and not include_history:      # 硬过滤：相关度和点名都绕不过
                hidden[hid] += 1
                continue
            kept.append((i, r, meta, cur, head))
        # 覆盖度：问题里有分量的词，这条命中了多少
        all_toks = sorted({t for toks in part_toks for t in toks})
        idf, unknown = _idf(con, all_toks, n)
        # 二元组切词会切出跨词的碎片（“单多”“久会”），库里根本没有；这种词在分母里只算一小部分，不然口语问句永远够不上门槛
        known = [idf[t] for t in all_toks if t not in unknown]
        mean_known = sum(known) / len(known) if known else 0.0
        # 库很小的时候，库里没有的词算出来的权重会大得离谱（新项目的知识库都很小），所以再封顶到“已知词平均权重的一半”
        cap = sc.get('unknown_cap', 0.5)                # 0 或 None = 不封顶
        wt = {t: (min(idf[t] * sc['unknown_token_weight'], cap * mean_known if cap else idf[t]) if known else idf[t]) if t in unknown else idf[t]
              for t in all_toks}
        by_char = sc.get('coverage_unit', 'char') == 'char'
        doc_toks = {}
        top_ids = [k[0] for k in kept[:60]]
        for chunk in (top_ids[i:i + 400] for i in range(0, len(top_ids), 400)):
            marks = ','.join('?' * len(chunk))
            for r in con.execute(f'SELECT id, title, keys, body FROM search WHERE id IN ({marks})', chunk):
                doc_toks[r['id']] = set((r['title'] + ' ' + r['keys'] + ' ' + r['body']).split())
        floor = sc['min_coverage'] if min_coverage is None else min_coverage

        def coverage(i):
            have = doc_toks.get(i, set())
            best = 0.0
            for k, toks in enumerate(part_toks):
                if k > 0 and len(toks) < 2:
                    continue
                if by_char:
                    # 按字算：一个字的分量取包含它的二元组里较轻的那个，只要有一个包含它的二元组命中就算这个字被覆盖。
                    # 这样跨词切出来的碎片（“接重”“启服”）不管库里碰巧有没有，都不会压低覆盖度：它两边的字各自归到真正的词上。
                    units = [(min(wt[g] for g in u), any(g in have for g in u)) for u in part_units[k]]
                    total = sum(x for x, _ in units)
                    got = sum(x for x, hit in units if hit)
                else:
                    total = sum(wt[t] for t in toks)
                    got = sum(wt[t] for t in toks if t in have)
                if total:
                    best = max(best, got / total)
            return best
        top = max([cand.get(k[0], 0) for k in kept] + [1e-9])
        kw = sc['kind_weight']
        results = []
        for i, r, meta, cur, head in kept:
            cov = coverage(i)
            is_named = i in named
            if not is_named and cov < floor:
                continue
            s = cand.get(i, 0) * kw.get(r['kind'], 1.0) * (1.0 if cur in ('current', 'superseded', 'withdrawn', 'unknown', 'historical', 'expired') else 0.7)
            if is_named:
                s += sc['name_bonus'] * top * (2.0 if i in exact else 1.0)     # 问题就是它的标题或别名：排最前
            s += 0.01 * top * math.log1p(r['usage'] or 0)       # 用量只打破同分
            results.append({'id': i, 'type': '决定' if r['rtype'] == 'decision' else ('agi 决策' if r['rtype'] == 'agi-decision' else '条目'),
                            'kind': r['kind'], 'head': head, 'currency': cur,
                            'title': r['title'], 'gist': r['gist'], 'updated': r['updated'], 'score': round(s, 3), 'coverage': round(cov, 2),
                            'via': 'direct', 'named': is_named, '_refs': meta.get('code_refs', [])})
        results.sort(key=lambda x: (-x['score'], -(date.fromisoformat(x['updated'][:10]).toordinal() if x['updated'] else 0), x['id']))
        if results:
            best = results[0]['score']
            results = [x for x in results if x['named'] or x['score'] >= sc['rel_cutoff'] * best]
        direct = results[:limit]
        do_expand = sc['expand'] if expand is None else expand
        expanded = _expand(con, direct, sc, now, today, include_history, scope, generation) if do_expand and direct else []
        pending = policy.flag_changed(root,con,direct+expanded)
        docs = _related_docs(con, all_toks, idf)
        code = _related_code(con, raw, direct)
        for x in direct:
            x.pop('_refs', None)
        out = {'query': raw, 'results': direct, 'expanded': expanded, 'related_docs': docs, 'related_code': code,
               'hidden': {k: v for k, v in hidden.items() if v}, 'miss': not direct,
               'ms': round((time.perf_counter() - t0) * 1000)}
        if pending:
            out['source_review_required']=pending
            out['stale_index']='来源待复核，先用 show 核原文并 validate，再按权限重建。'
    finally:
        con.close()
    policy.recheck(root,started)
    if log and sc.get('log_queries', True):
        _append(Path(root) / 'generated' / 'query-log.jsonl',
                {'ts': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'q': raw[:200] if sc.get('log_query_text', True) else None, 'n': len(direct),
                 'miss': not direct, 'expanded': len(expanded), 'top': direct[0]['id'] if direct else None, 'ms': out['ms']})
    policy.recheck(root,started)
    return out


def _in_scope(meta,scope,generation):
    versions=meta.get('generations')
    return (not scope or scope in meta.get('scope',[])) and (
        not generation or not versions or generation in versions or 'common' in versions)


def _expand(con, direct, sc, now, today, include_history, scope=None, generation=None):
    """从前 seed_k 条直接命中沿关系走一步。关联分 = 种子强度 × 步衰减 × 边权重；低于下限不要；枢纽不经过；配额封顶。"""
    seeds = direct[:int(sc['seed_k'])]
    top = max(x['score'] for x in seeds) or 1.0
    have = {x['id'] for x in direct}
    ew, floor, hub = sc['edge_weight'], sc['link_floor'], int(sc['hub_degree_max'])
    deg = lambda i: (con.execute('SELECT n FROM degree WHERE id = ?', (i,)).fetchone() or [0])[0]
    best = {}
    for seed in seeds:
        if deg(seed['id']) > hub:
            continue
        strength = min(1.0, seed['score'] / top)
        for r in con.execute('SELECT dst AS other, type, reason, 1 AS fwd FROM edges WHERE src = ? UNION ALL '
                             'SELECT src AS other, type, reason, 0 AS fwd FROM edges WHERE dst = ?', (seed['id'], seed['id'])):
            wgt = ew.get(r['type'], ew.get('*', 0.5))
            sc_link = strength * sc['hop_decay'] * wgt
            if wgt <= 0 or sc_link < floor or r['other'] in have:
                continue
            if sc_link > best.get(r['other'], (0,))[0]:
                best[r['other']] = (sc_link, seed['id'], r['type'], r['reason'], r['fwd'])
    out = []
    for other, (sc_link, seed_id, typ, reason, fwd) in sorted(best.items(), key=lambda kv: -kv[1][0]):
        if len(out) >= int(sc['expand_quota']):
            break
        r = con.execute('SELECT * FROM items WHERE id = ?', (other,)).fetchone()
        if not r or deg(other) > hub:
            continue
        meta=json.loads(r['meta'])
        if not _in_scope(meta,scope,generation):
            continue
        cur, head, hid = _head(r, meta, now, today)
        if hid and not include_history:      # 外扩同样过硬过滤
            continue
        out.append({'id': other, 'type': '决定' if r['rtype'] == 'decision' else ('agi 决策' if r['rtype'] == 'agi-decision' else '条目'),
                    'kind': r['kind'], 'head': head, 'currency': cur,
                    'title': r['title'], 'gist': r['gist'], 'updated': r['updated'], 'score': round(sc_link, 3), 'via': 'expand',
                    'from': seed_id, 'rel': typ, 'direction': 'out' if fwd else 'in', 'reason': _clip(reason, 80)})
    return out


def _related_docs(con, toks, idf, n=3):
    if not toks:
        return []
    out = []
    for r in con.execute('SELECT rel, title, toks FROM docs'):
        have = set(r['toks'].split())
        s = sum(idf.get(t, 0) for t in toks if t in have)
        total = sum(idf.values()) or 1
        if s / total >= 0.5:
            out.append({'rel': r['rel'], 'title': r['title'], 'score': round(s, 2)})
    return sorted(out, key=lambda d: -d['score'])[:n]


def _related_code(con, raw, direct, n=3):
    """相关代码：前几条命中条目写的 code_refs，加上问题里的标识符在代码索引里的命中。"""
    out, seen = [], set()
    for x in direct[:3]:
        for ref in x.get('_refs', []):
            key = str(ref.get('path', '')).replace('\\', '/')
            if key and key not in seen:
                seen.add(key)
                out.append({'path': key, 'symbol': ref.get('symbol') or '', 'why': f'{x["id"]} 引用'})
    for ident in list(dict.fromkeys(re.findall(r'[A-Za-z_][A-Za-z0-9_]{3,}(?:\.[A-Za-z0-9_]+)?', raw)))[:4]:
        like = '%' + ident.replace('%', '').replace('_', r'\_') + '%'
        for r in con.execute(r"SELECT path, summary FROM code WHERE path LIKE ? ESCAPE '\' OR symbols LIKE ? ESCAPE '\' LIMIT 3", (like, like)):
            if r['path'] not in seen:
                seen.add(r['path'])
                out.append({'path': r['path'], 'symbol': ident, 'why': _clip(r['summary'], 60) or '代码索引命中'})
    return out[:n + 2]


def render_text(res, show_cmd='kb.py show <id>'):
    lines = []
    for x in res['results']:
        lines.append(f'{x["head"]} {x["id"]}｜{x["title"]}')
        if x.get('gist'):
            lines.append(f'    {x["gist"]}')
    if res['expanded']:
        lines.append('关联（沿关系带出，字面未必相关）：')
        for x in res['expanded']:
            arrow = '→' if x['direction'] == 'out' else '←'
            lines.append(f'{x["head"]} {x["id"]}｜{x["title"]}')
            lines.append(f'    由 {x["from"]} {arrow} {x["rel"]}：{x["reason"]}')
    if res['related_docs']:
        lines.append('相关文档：' + '；'.join(f'{d["rel"]}（{_clip(d["title"], 30)}）' for d in res['related_docs']))
    if res['related_code']:
        lines.append('相关代码：' + '；'.join(f'{c["path"]}' + (f'#{c["symbol"]}' if c['symbol'] else '') for c in res['related_code']))
    if res['miss']:
        lines.append('未命中：知识库里没有足够相关的现行条目。换个说法再查一次；仍没有就是知识缺口，问用户或总协调，不要猜。')
    hid = res.get('hidden') or {}
    if hid:
        lines.append('另有未显示：' + '、'.join(f'{"历史或已失效" if k == "history" else "已过期"} {v} 条' for k, v in hid.items()) + '（加 --history 查看）')
    if res['results']:
        lines.append(f'全文：{show_cmd}')
    return '\n'.join(lines)


def _append(path, obj):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(obj, ensure_ascii=False) + '\n')
    except OSError:
        pass


def payload(root, item_id):
    import source_policy as policy
    started = policy.current(root)
    con = _open(root)
    try:
        row = con.execute('SELECT json FROM payload WHERE id = ?', (item_id,)).fetchone()
        if not row:
            return None, None
        item = json.loads(row[0])
        con.row_factory = sqlite3.Row
        r = con.execute('SELECT * FROM items WHERE id = ?', (item_id,)).fetchone()
        now = datetime.now(timezone.utc)
        cur, head, _ = _head(r, json.loads(r['meta']), now, now.date().isoformat())
        edges = [dict(x) for x in con.execute('SELECT dst AS other, type, reason, \'out\' AS direction FROM edges WHERE src = ? UNION ALL '
                                              'SELECT src AS other, type, reason, \'in\' AS direction FROM edges WHERE dst = ?', (item_id, item_id))]
        policy.authorize(root,con)
        return item, {'head': head, 'currency': cur, 'edges': edges}
    finally:
        con.close()


def note_usage(root, item_id, cooldown_h=6):
    """打开看了一次：记一笔（同一条冷却时间内只记一次）。只追加到单独的文件，不动索引。"""
    path = Path(root) / 'generated' / 'usage.jsonl'
    now = time.time()
    try:
        if path.is_file():
            for line in path.read_text(encoding='utf-8').splitlines()[-400:]:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get('id') == item_id and now - rec.get('t', 0) < cooldown_h * 3600:
                    return False
    except OSError:
        return False
    _append(path, {'id': item_id, 't': int(now)})
    return True


def usage_counts(root):
    path = Path(root) / 'generated' / 'usage.jsonl'
    out = {}
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                rec = json.loads(line)
                out[rec['id']] = out.get(rec['id'], 0) + 1
            except (ValueError, KeyError):
                continue
    return out


# ---------------------------------------------------------------------------------------------- 规则门与自动注入

_BARE = re.compile(r'[\s\W_]+', re.U)


def gate(text, named, ic):
    """要不要查知识库（不调模型）。返回 (go, reason)。
    跳过：off_system / empty / emoji / ack / command / short / no_signal；放行：cue / name。
    项目知识库的缺省方向是“不注入”：注入不相干的条目比不注入更糟。"""
    raw = str(text or '').strip()
    if not raw:
        return False, 'empty'
    if raw.startswith('<') or raw.startswith('/'):
        return False, 'off_system'
    bare = _BARE.sub('', raw.lower())
    if not bare:
        return False, 'emoji'
    low = raw.lower()
    if any(c and c.lower() in low for c in ic['cues']):
        return True, 'cue'
    if named:
        return True, 'name'
    soft = re.sub(r'(.)\1{2,}', r'\1\1', bare)
    tail = re.sub(r'[呀啊吖吧啦嘛哟呢哈了]+$', '', soft)
    acks = {a.lower() for a in ic['acks']}
    if any(x and x in acks for x in (bare, soft, tail)):
        return False, 'ack'
    if bare in {c.lower() for c in ic['commands']}:
        return False, 'command'
    if len(bare) <= int(ic['short_chars']):
        return False, 'short'
    return False, 'no_signal'


def _seen_path(root, session):
    safe = re.sub(r'[^A-Za-z0-9_-]', '', str(session or 'nosession'))[:64] or 'nosession'
    return Path(root) / 'generated' / '.seen' / (safe + '.json')


def reset_seen(root, session=None):
    base = Path(root) / 'generated' / '.seen'
    if not base.is_dir():
        return 0
    targets = [_seen_path(root, session)] if session else list(base.glob('*.json'))
    n = 0
    for p in targets:
        try:
            p.unlink()
            n += 1
        except OSError:
            pass
    return n


def inject(root, hook, conf, show_cmd='kb.py show <id>'):
    """UserPromptSubmit hook 的主体：返回 (要注入的文本或 ''，统计用的原因码)。"""
    ic = conf['inject']
    if not ic.get('enabled', True):
        return '', 'off'
    prompt = str(hook.get('prompt') or '')
    import source_policy as policy
    started = policy.current(root)
    con = _open(root)
    try:
        cq = compact(prompt[:4000])
        named = {i for name, i in con.execute('SELECT name, id FROM names') if name in cq} if len(cq) >= 2 else set()
    finally:
        con.close()
    go, reason = gate(prompt, named, ic)
    if not go:
        return '', reason
    res = query(root, prompt[:500], limit=int(ic['max_items']) + 3, conf=conf, expand=False, log=False,
                min_coverage=float(ic['min_coverage']))
    picks = [x for x in res['results'] if not x.get('source_review_required') and x['currency'] in ('current', 'partially_superseded', 'review_overdue')]
    if reason == 'name':
        picks = [x for x in picks if x['named'] or x['coverage'] >= float(ic['min_coverage'])]
    picks = picks[:int(ic['max_items'])]
    if not picks:
        return '', 'empty_result'
    seen_file, seen = _seen_path(root, hook.get('session_id')), {}
    now = time.time()
    if ic.get('dedupe', True):
        try:
            seen = json.loads(seen_file.read_text(encoding='utf-8')) if seen_file.is_file() else {}
        except (OSError, ValueError):
            seen = {}
        max_age = float(ic['dedupe_max_age_min']) * 60
        seen = {k: v for k, v in seen.items() if now - v < max_age}     # 压缩通知万一丢了的时效兜底
        fresh = [x for x in picks if x['id'] not in seen]
        if not fresh:
            return '', 'deduped'
        picks = fresh
        for x in picks:
            seen[x['id']] = now
        while len(seen) > int(ic['dedupe_max']):
            seen.pop(min(seen, key=seen.get))
        try:
            seen_file.parent.mkdir(parents=True, exist_ok=True)
            seen_file.write_text(json.dumps(seen), encoding='utf-8')
        except OSError:
            pass
    lines = ['知识库里与这句话相关的现行条目（自动检索，仅供参考；全文用 ' + show_cmd + '）：']
    lines += [f'- {x["head"]} {x["id"]}｜{_clip(x["title"], 90)}' for x in picks]
    policy.recheck(root,started)
    return '\n'.join(lines), reason


def bump_stat(root, reason):
    path = Path(root) / 'generated' / 'inject-stats.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError):
        data = {}
    data[reason] = data.get(reason, 0) + 1
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, path)
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------- 评测与统计

def evaluate(root, conf, expand=None, k=5):
    """knowledge/eval/queries.json：[{"q": 问题, "expect": [应命中的 id], "note": 说明}]。报前 k 条命中率。"""
    path = Path(root) / 'eval' / 'queries.json'
    if not path.is_file():
        raise ValueError(f'没有评测集：{path}')
    cases = json.loads(path.read_text(encoding='utf-8-sig'))
    hit1 = hitk = hitx = none_ok = 0
    misses, total_ms = [], 0
    for c in cases:
        res = query(root, c['q'], limit=k, conf=conf, expand=expand, log=False)
        total_ms += res['ms']
        direct = [x['id'] for x in res['results']]
        extra = [x['id'] for x in res['expanded']]
        want = set(c.get('expect') or [])
        if not want:                      # 期望“未命中”的题：不该返回任何东西
            ok = not direct
            none_ok += ok
            if not ok:
                misses.append({'q': c['q'], 'expect': [], 'got': direct[:3], 'why': '该未命中却返回了结果'})
            continue
        hit1 += bool(direct[:1] and direct[0] in want)
        in_k = bool(want & set(direct))
        hitk += in_k
        in_x = in_k or bool(want & set(extra))
        hitx += in_x
        if not in_x:
            misses.append({'q': c['q'], 'expect': sorted(want), 'got': direct[:3]})
    n_pos = sum(1 for c in cases if c.get('expect'))
    n_neg = len(cases) - n_pos
    return {'cases': len(cases), 'expand': conf['search']['expand'] if expand is None else expand,
            'hit@1': round(hit1 / n_pos, 3) if n_pos else None, f'hit@{k}': round(hitk / n_pos, 3) if n_pos else None,
            f'hit@{k}+外扩': round(hitx / n_pos, 3) if n_pos else None,
            '应未命中答对': f'{none_ok}/{n_neg}' if n_neg else None, 'avg_ms': round(total_ms / max(1, len(cases))), 'misses': misses}


SWEEP_FLOORS = (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)


def sweep(root, conf, floors=SWEEP_FLOORS, k=5):
    """换几档 min_coverage 各跑一遍评测集。返回每档的 (门槛, 前 k 命中数, 首条命中数, 该未命中答对数)，外加两类题各多少道。"""
    path = Path(root) / 'eval' / 'queries.json'
    if not path.is_file():
        raise ValueError(f'没有评测集：{path}')
    cases = json.loads(path.read_text(encoding='utf-8-sig'))
    pos = [c for c in cases if c.get('expect')]
    neg = [c for c in cases if not c.get('expect')]
    rows = []
    for floor in floors:
        h1 = hk = ok = 0
        for c in pos:
            ids = [x['id'] for x in query(root, c['q'], limit=k, conf=conf, expand=False, log=False, min_coverage=floor)['results']]
            h1 += bool(ids[:1] and ids[0] in c['expect'])
            hk += bool(set(ids) & set(c['expect']))
        for c in neg:
            ok += not query(root, c['q'], limit=k, conf=conf, expand=False, log=False, min_coverage=floor)['results']
        rows.append((floor, hk, h1, ok))
    return rows, len(pos), len(neg)


def sweep_text(root, conf, k=5):
    rows, n_pos, n_neg = sweep(root, conf, k=k)
    now = conf['search']['min_coverage']
    lines = [f'评测集：有答案的 {n_pos} 道，库里没有的 {n_neg} 道。现在的门槛 min_coverage = {now}。',
             f'门槛    前{k}命中   首条命中   该未命中答对']
    for floor, hk, h1, ok in rows:
        mark = '  ← 现在' if abs(floor - now) < 1e-9 else ''
        lines.append(f'{floor:<7} {hk}/{n_pos}'.ljust(18) + f'{h1}/{n_pos}'.ljust(11) + (f'{ok}/{n_neg}' if n_neg else '（没有这类题）') + mark)
    lines.append('怎么选：门槛越低，口语问句越容易命中，库里没有的问题也越容易被答成有。选“该未命中答对”还是满分的最低一档；')
    lines.append('题库里没有“库里没有的问题”时这一列看不出来，先补三五道再定。改 knowledge/kb-config.json 的 search.min_coverage，不用重建索引。')
    return '\n'.join(lines)


def stats(root, days=90):
    base = Path(root) / 'generated'
    out = {'queries': 0, 'miss': 0, 'expanded_queries': 0, 'avg_ms': None, 'top_queries': [], 'top_shown': [], 'inject': {}}
    qlog = base / 'query-log.jsonl'
    if qlog.is_file():
        rows = []
        for line in qlog.read_text(encoding='utf-8').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        out['queries'] = len(rows)
        out['miss'] = sum(1 for r in rows if r.get('miss'))
        out['expanded_queries'] = sum(1 for r in rows if r.get('expanded'))
        out['avg_ms'] = round(sum(r.get('ms', 0) for r in rows) / len(rows)) if rows else None
        freq = {}
        for r in rows:
            if r.get('q'):
                freq[r['q']] = freq.get(r['q'], 0) + 1
        out['top_queries'] = sorted(freq.items(), key=lambda kv: -kv[1])[:15]
        out['missed_queries'] = [r['q'] for r in rows if r.get('miss') and r.get('q')][-15:]
    counts = usage_counts(root)
    out['top_shown'] = sorted(counts.items(), key=lambda kv: -kv[1])[:20]
    last = {}
    upath = base / 'usage.jsonl'
    if upath.is_file():
        for line in upath.read_text(encoding='utf-8').splitlines():
            try:
                rec = json.loads(line)
                last[rec['id']] = max(last.get(rec['id'], 0), rec.get('t', 0))
            except (ValueError, KeyError):
                continue
    try:
        con = _open(root)
        cut = (datetime.now(timezone.utc).date().toordinal() - days)
        cands = []
        for i, kind, updated in con.execute("SELECT id, kind, updated FROM items WHERE rtype = 'entry' AND kind IN ('snapshot', 'incident', 'gap') "
                                            "AND status NOT IN ('superseded', 'historical')"):
            try:
                old = date.fromisoformat((updated or '')[:10]).toordinal() < cut
            except ValueError:
                old = False
            if old and time.time() - last.get(i, 0) > days * 86400:
                cands.append(i)
        con.close()
        out['archive_candidates'] = {'rule': f'快照、事故、缺口类，{days} 天没更新也没人打开过', 'count': len(cands), 'ids': cands[:30]}
    except (ValueError, sqlite3.Error):
        pass
    ipath = base / 'inject-stats.json'
    if ipath.is_file():
        try:
            out['inject'] = json.loads(ipath.read_text(encoding='utf-8'))
        except ValueError:
            pass
    return out
