"""autoloop v3 中途补充检索工单（search_broker，纯 Python 标准库）。

执行分支始终离线；检索以“工单 + 隔离代理”进行：
- request：写 auto/search/requests/SR-YYYYMMDD-NNN.json 与委托简报 SR-...._brief.md（模式 B delegated_brief，缺省）。
  查询词只允许学术主题词：拒收路径、盘符、邮箱、网址、代码片段与超长串；单次 ≤3 条；同一轮同一触发类型最多 1 次。
- fetch-readonly / web-search / web-scrape：模式 A，经本机 Firecrawl 命令行入口只读检索公开资料。缺省关闭，须在 project.json
  modules.autoloop.config.search_broker 配 mode = "readonly_api"、approved_by（批准该项目联网的决定 id）和 cli（命令行入口路径）才会联网；未启用时直接拒绝。
  正文只落 data/search/raw/（不进 git），auto/search_log.jsonl 只记查询词/网址、时间、命中数、采用网址。
- ingest：读回填结果 auto/search/results/SR-*.json，写 search_log.jsonl 与 results.sqlite 的 search_logs 表。
- verify-refs：核 7 个必填字段与占位值；verified=true 的条目幂等追加到 literature/bib_verified.csv；
  其余只能以 UNVERIFIED:<slug> 留作内部线索，不得作为事实引用。
- status [--pending]

触发类型：T1_pre_round / T2_anomaly / T3_post_refutation / T4_portfolio_review。
"""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

TRIGGERS = ('T1_pre_round', 'T2_anomaly', 'T3_post_refutation', 'T4_portfolio_review')
REF_FIELDS = ('bib_key', 'authors', 'title', 'year', 'doi_or_id', 'source_url', 'verified_date')
BAD_PLACEHOLDERS = {'tbd', 'todo', 'unknown', 'unverified', 'n/a', '待核', '待填'}
FORBIDDEN = [
    (re.compile(r'[A-Za-z]:[\\/]'), '含盘符路径'),
    (re.compile(r'(^|\s)[./~]*[\w.-]+/[\w./-]+'), '含路径'),
    (re.compile(r'\\'), '含反斜杠'),
    (re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+'), '含邮箱'),
    (re.compile(r'https?://|www\.'), '含网址'),
    (re.compile(r'[{}();=<>`$]|import |def |\.py\b|\.json\b'), '含代码或文件名'),
    (re.compile(r'\b(admin|password|token|secret|私密|人设)\b', re.I), '含敏感词'),
]


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def check_query(q):
    q = str(q or '').strip()
    if not q:
        return '空查询'
    if len(q) > 160:
        return '查询过长（>160 字符）'
    for rx, why in FORBIDDEN:
        if rx.search(q):
            return why
    return ''


def _search_dir(root):
    d = Path(root) / 'auto' / 'search'
    (d / 'requests').mkdir(parents=True, exist_ok=True)
    (d / 'results').mkdir(parents=True, exist_ok=True)
    return d


def _next_id(req_dir):
    day = datetime.now(timezone.utc).strftime('%Y%m%d')
    n = 0
    for p in req_dir.glob(f'SR-{day}-*.json'):
        m = re.match(rf'SR-{day}-(\d+)\.json$', p.name)
        if m:
            n = max(n, int(m.group(1)))
    return f'SR-{day}-{n + 1:03d}'


def request(root, *, trigger, queries, round_num, direction='', hyp='', rationale=''):
    if trigger not in TRIGGERS:
        raise ValueError(f'trigger 须为 {TRIGGERS}')
    queries = [str(q).strip() for q in queries if str(q).strip()]
    if not 1 <= len(queries) <= 3:
        raise ValueError('单次检索 1–3 条查询')
    bad = [(q, check_query(q)) for q in queries if check_query(q)]
    if bad:
        raise ValueError('查询词不合规：' + '；'.join(f'{q!r}（{w}）' for q, w in bad))
    d = _search_dir(root)
    for p in d.glob('requests/SR-*.json'):
        try:
            o = json.loads(p.read_text(encoding='utf-8'))
        except ValueError:
            continue
        if o.get('round') == int(round_num) and o.get('trigger') == trigger:
            raise ValueError(f'第 {round_num} 轮已有 {trigger} 工单 {o.get("req_id")}（单轮同类最多 1 次）')
    rid = _next_id(d / 'requests')
    req = {'req_id': rid, 'trigger': trigger, 'round': int(round_num), 'direction_id': direction, 'source_hyp_id': hyp,
           'queries': queries, 'rationale': rationale, 'provider': 'delegated_brief', 'status': 'requested', 'created_at': utc_now()}
    (d / 'requests' / f'{rid}.json').write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding='utf-8')
    brief = [f'# 检索委托 {rid}', '', f'- 触发：{trigger}（第 {round_num} 轮，方向 {direction or "-"}，假设 {hyp or "-"}）',
             f'- 目的：{rationale or "来源未说明"}', '- 查询（只读学术元数据，不登录、不下载付费全文、不发送本地数据）：']
    brief += [f'  {i}. {q}' for i, q in enumerate(queries, 1)]
    brief += ['', f'回填：写 auto/search/results/{rid}.json，字段 req_id, provider, fetched_at, refs[{{{", ".join(REF_FIELDS)}, verified, takeaway}}]。',
              '只有能打开 DOI/arXiv 直达链接并核对标题与第一作者的条目才标 verified=true。']
    (d / 'requests' / f'{rid}_brief.md').write_text('\n'.join(brief) + '\n', encoding='utf-8')
    _log(d, {**req, 'event': 'request'})
    return req


def _log(d, obj):
    with open(d / 'search_log.jsonl', 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(obj, ensure_ascii=False) + '\n')


def verify_ref(ref):
    errs = []
    for k in REF_FIELDS:
        v = str(ref.get(k) or '').strip()
        if not v or v.lower() in BAD_PLACEHOLDERS:
            errs.append(f'{k} 为空或占位')
    if ref.get('year') and not re.fullmatch(r'(19|20)\d{2}', str(ref['year'])):
        errs.append('year 非四位年份')
    url = str(ref.get('source_url') or '')
    if url and not re.match(r'https://(doi\.org|arxiv\.org)/', url):
        errs.append('source_url 须为 doi.org 或 arxiv.org 直达链接')
    if not ref.get('verified'):
        errs.append('verified 不为 true')
    return errs


def verify_refs(res, *, ledger, write=True):
    ok, bad = [], []
    for r in res.get('refs') or []:
        e = verify_ref(r)
        (bad if e else ok).append({'bib_key': r.get('bib_key'), 'errors': e})
        if e:
            r['bib_key'] = r.get('bib_key') if str(r.get('bib_key', '')).startswith('UNVERIFIED:') else f'UNVERIFIED:{r.get("bib_key") or "noid"}'
    if write and ok:
        lp = Path(ledger)
        existing = set()
        if lp.is_file():
            with open(lp, encoding='utf-8-sig', newline='') as f:
                existing = {row['bib_key'] for row in csv.DictReader(f)}
        new = [r for r in res['refs'] if r.get('bib_key') in {x['bib_key'] for x in ok} and r['bib_key'] not in existing]
        if new:
            head = not lp.is_file()
            with open(lp, 'a', encoding='utf-8', newline='') as f:
                w = csv.DictWriter(f, fieldnames=list(REF_FIELDS))
                if head:
                    w.writeheader()
                for r in new:
                    w.writerow({k: r[k] for k in REF_FIELDS})
    return {'verified': [x['bib_key'] for x in ok], 'unverified': bad}


def ingest(root, res_path, *, db_path=None):
    d = _search_dir(root)
    res = json.loads(Path(res_path).read_text(encoding='utf-8-sig'))
    rid = res.get('req_id')
    reqp = d / 'requests' / f'{rid}.json'
    if not reqp.is_file():
        raise ValueError(f'找不到工单 {rid}')
    req = json.loads(reqp.read_text(encoding='utf-8'))
    n_ver = sum(1 for r in res.get('refs') or [] if not verify_ref(r))
    req.update({'status': 'ingested', 'provider': res.get('provider', req['provider']), 'fetched_at': res.get('fetched_at'),
                'verified_refs_count': n_ver, 'spawned_hyp_ids': res.get('spawned_hyp_ids') or []})
    reqp.write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding='utf-8')
    _log(d, {**req, 'event': 'ingest', 'refs': res.get('refs') or []})
    if db_path:
        _to_db(db_path, req)
    return req


def _to_db(db_path, req):
    import results_db
    results_db.init_db(db_path)
    con = results_db.connect(db_path)
    try:
        con.execute("""INSERT INTO search_logs (req_id, trigger_type, round_num, direction_id, source_hyp_id, queries_json, provider,
                       verified_refs_count, spawned_hyps_json, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(req_id) DO UPDATE SET provider=excluded.provider, verified_refs_count=excluded.verified_refs_count,
                       spawned_hyps_json=excluded.spawned_hyps_json, status=excluded.status""",
                    (req['req_id'], req['trigger'], req.get('round'), req.get('direction_id', ''), req.get('source_hyp_id', ''),
                     json.dumps(req['queries'], ensure_ascii=False), req.get('provider', ''), int(req.get('verified_refs_count', 0)),
                     json.dumps(req.get('spawned_hyp_ids') or [], ensure_ascii=False), req['status'], req['created_at']))
        con.commit()
    finally:
        con.close()


# ---- 模式 A：经本机 Firecrawl 命令行入口只读检索（入口路径由 project.json search_broker.cli 配置）----
# 只调命令行入口（子进程、列表传参、不经 shell、BelowNormal、带超时），不直连任何本机端口。
# 抓回正文只落 data/search/raw/（.gitignore 已排除 data/）；auto/search_log.jsonl 只记查询词/网址、时间、命中数、采用网址。
DEFAULT_CLI = ''  # 模板不写本机路径；启用模式 A 时在 project.json search_broker.cli 填入
FC_ACTIONS = ('scrape', 'crawl', 'map', 'search')
MIN_INTERVAL_S = 1.0
_URL_RX = re.compile(r'https?://[^\s)\]>"\'`]+')
_BLOCKED_HOST = re.compile(r'^(localhost|.*\.localhost|.*\.local|.*\.internal|127\.\d+\.\d+\.\d+|0\.0\.0\.0|10\.\d+\.\d+\.\d+|'
                           r'192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|169\.254\.\d+\.\d+|::1|f[cd][0-9a-f:]*|[^.:]+)$', re.I)


def _sb_cfg(root):
    pj = Path(root) / 'project.json'
    if not pj.is_file():
        return {}
    return ((json.loads(pj.read_text(encoding='utf-8-sig')).get('modules') or {}).get('autoloop') or {}).get('config', {}).get('search_broker', {}) or {}


def _require_mode_a(root):
    cfg = _sb_cfg(root)
    if cfg.get('mode') != 'readonly_api' or not cfg.get('approved_by'):
        raise ValueError('模式 A 未启用：须在 project.json 配 search_broker.mode=readonly_api 且写明 approved_by（总协调批准记录）；当前只支持委托简报模式')
    if not str(cfg.get('cli') or DEFAULT_CLI).strip():
        raise ValueError('模式 A 未配置命令行入口：须在 project.json 配 search_broker.cli（Firecrawl 命令行入口路径）')
    return cfg


def check_url(url):
    """只放行公网 http/https；本机、内网、单标签主机、带账号密码的一律拒绝（CLI 内还有一层守卫）。"""
    from urllib.parse import urlsplit
    u = str(url or '').strip()
    if not u or len(u) > 2048:
        return '网址为空或过长'
    try:
        p = urlsplit(u)
        host = (p.hostname or '').strip('.')
    except ValueError:
        return '网址非法'
    if p.scheme not in ('http', 'https'):
        return '只允许 http/https'
    if '@' in (p.netloc or ''):
        return '网址含账号密码'
    if not host or _BLOCKED_HOST.match(host):
        return '禁止本机/内网/单标签主机'
    return ''


def call_firecrawl(action, params, *, cli=DEFAULT_CLI, timeout_s=150, runner=None):
    """调 node firecrawl-cli.mjs <action> --json <params>（列表传参、不经 shell、BelowNormal、带超时）。
    返回 {ok, result, ms} 或 {ok: False, code, message}；退出码非 0 即失败。"""
    if action not in FC_ACTIONS:
        raise ValueError(f'action 须为 {FC_ACTIONS}')
    cmd = ['node', str(cli), action, '--json', json.dumps(params, ensure_ascii=False)]
    kw = dict(capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout_s, shell=False,
              env={**os.environ, 'PYTHONUTF8': '1'})
    if os.name == 'nt':
        kw['creationflags'] = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        proc = (runner or subprocess.run)(cmd, **kw)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'code': 'timeout', 'message': f'命令行入口超时（>{timeout_s}s）'}
    except OSError as exc:
        return {'ok': False, 'code': 'spawn_failed', 'message': str(exc)}
    lines = [ln for ln in (proc.stdout or '').strip().splitlines() if ln.strip()]
    data = {}
    if lines:
        try:
            data = json.loads(lines[-1])
        except ValueError:
            data = {}
    exit_note = ''
    if proc.returncode != 0 and _is_exit_crash_after_output(proc, data, action):
        # node 已写出完整结果，崩在 process.exit 收尾（V3 侧问题，见 _is_exit_crash_after_output），结果按成功收、标注
        exit_note = 'node_exit_crash_after_output'
    elif proc.returncode != 0 or not data.get('ok'):
        return {'ok': False, 'code': data.get('code') or f'exit_{proc.returncode}',
                'message': data.get('message') or (proc.stderr or '').strip()[:300] or '调用失败'}
    result = str(data.get('result', ''))
    m = re.search(r'状态码[：:]\s*(\d{3})', result[:600])
    if m and int(m.group(1)) >= 400:  # 目标站拒绝（限流/反爬），CLI 仍报 ok，这里按失败计
        return {'ok': False, 'code': f'http_{m.group(1)}', 'message': '目标站返回错误状态码（限流或反爬），未绕过'}
    out = {'ok': True, 'result': result, 'ms': data.get('ms')}
    if exit_note:
        out['exit_note'] = exit_note
    return out


# Windows 上 node 24 的 search 在 process.exit 时触发 libuv 断言（UV_HANDLE_CLOSING，src\win\async.c），
# 进程以 0xC0000409 快速失败退出，但此前已把完整结果写到标准输出。只在三条同时满足时才认结果：
# 退出码是 0xC0000409、标准错误含该断言、标准输出最后一行是 ok=true 且 action 一致的完整 JSON。
_EXIT_CRASH_CODES = (0xC0000409, 0xC0000409 - (1 << 32))


def _is_exit_crash_after_output(proc, data, action):
    return (proc.returncode in _EXIT_CRASH_CODES
            and 'UV_HANDLE_CLOSING' in (proc.stderr or '')
            and data.get('ok') is True and data.get('action') == action and 'result' in data)


def _pace(root, min_interval=MIN_INTERVAL_S, sleep=time.sleep):
    stamp = Path(root) / 'data' / 'search' / '.last_call'
    stamp.parent.mkdir(parents=True, exist_ok=True)
    try:
        last = float(stamp.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        last = 0.0
    wait = last + min_interval - time.time()
    if wait > 0:
        sleep(wait)
    stamp.write_text(f'{time.time():.3f}', encoding='utf-8')


def _fetch_log(root, obj):
    p = Path(root) / 'auto' / 'search_log.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(obj, ensure_ascii=False) + '\n')


def _extract_urls(text, limit=50):
    seen = []
    for m in _URL_RX.finditer(text or ''):
        u = m.group(0).rstrip('.,;:')
        if u not in seen and not check_url(u):
            seen.append(u)
        if len(seen) >= limit:
            break
    return seen


def web_call(root, action, params, *, req_id='', runner=None, sleep=time.sleep, timeout_s=150, query='', hits_fn=None):
    """模式 A 单次调用：校验→限速（≥1 s）→子进程→正文落 data/→日志只记元数据。
    返回 {ok, action, target, hits, urls, raw_path[, code, message]}。"""
    cfg = _require_mode_a(root)
    params = dict(params)
    if action == 'search':
        q = str(params.get('query', '')).strip()
        why = check_query(q)
        if why:
            raise ValueError(f'查询词不合规：{q!r}（{why}）')
        params = {'query': q, 'limit': max(1, min(int(params.get('limit', 10)), 10))}
        target = q
    elif action in FC_ACTIONS:
        why = check_url(params.get('url'))
        if why:
            raise ValueError(f'网址不合规：{params.get("url")!r}（{why}）')
        target = str(params['url']).strip()
        params.pop('saveToFile', None)
        if action == 'scrape':
            params.setdefault('onlyMainContent', True)
            params['maxChars'] = max(1000, min(int(params.get('maxChars', 40000)), 40000))
        elif action == 'crawl':
            params['limit'] = max(1, min(int(params.get('limit', 20)), 20))
            params['maxDepth'] = max(0, min(int(params.get('maxDepth', 2)), 2))
    else:
        raise ValueError(f'action 须为 {FC_ACTIONS}')
    _pace(root, sleep=sleep)
    ts = utc_now()
    r = call_firecrawl(action, params, cli=cfg.get('cli') or DEFAULT_CLI, timeout_s=timeout_s, runner=runner)
    entry = {'event': 'fetch', 'mode': 'readonly_api', 'action': action, 'ts': ts, 'ok': r['ok']}
    entry['query' if action == 'search' else 'url'] = target
    if req_id:
        entry['req_id'] = req_id
    if query and action != 'search':
        entry['query'] = query
    out = {'ok': r['ok'], 'action': action, 'target': target, 'hits': 0, 'urls': [], 'raw_path': ''}
    if r['ok']:
        text = r['result']
        urls = _extract_urls(text)
        hits = hits_fn(text) if hits_fn else (len(urls) if action in ('search', 'map') else 1)
        raw_dir = Path(root) / 'data' / 'search' / 'raw' / ts[:10]
        raw_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r'\W+', '_', target)[:60].strip('_') or 'x'
        raw = raw_dir / f'{ts[11:19].replace(":", "")}-{action}-{slug}.md'
        raw.write_text(text, encoding='utf-8')
        out.update(hits=hits, urls=urls, raw_path=str(raw))
        entry.update(hits=hits, urls=urls if action != 'scrape' else [target])
        if r.get('exit_note'):
            out['exit_note'] = entry['exit_note'] = r['exit_note']
    else:
        out.update(code=r['code'], message=r['message'])
        entry.update(hits=0, code=r['code'])
    _fetch_log(root, entry)
    return out


def mark_adopted(root, urls, note=''):
    """在 auto/search_log.jsonl 追加一条“采用了哪些网址”的记录（只记网址，不记正文）。"""
    bad = [u for u in urls if check_url(u)]
    if bad:
        raise ValueError(f'网址不合规：{bad}')
    obj = {'event': 'adopted', 'ts': utc_now(), 'urls': list(urls), 'count': len(urls)}
    if note:
        obj['note'] = note
    _fetch_log(root, obj)
    return obj


SCHOLAR_URLS = {
    # 公开学术元数据接口（只读、免登录）；公共搜索接口限流时用 scrape 读取，查询词同样先过 check_query。
    'openalex': 'https://api.openalex.org/works?search={q}&per-page={n}&select=id,doi,title,publication_year,authorships,primary_location',
    'crossref': 'https://search.crossref.org/search/works?q={q}&from_ui=yes',
    'europepmc': 'https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={q}&format=xml&pageSize={n}&resultType=lite',
    'europepmc_abs': 'https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={q}&format=xml&pageSize={n}&resultType=core',
    'arxiv': 'https://export.arxiv.org/api/query?search_query=all:{q}&max_results={n}',
}


def scholar_search(root, source, query, *, n=10, runner=None, sleep=time.sleep):
    """经 scrape 读取公开学术元数据接口的检索结果；日志记查询词与接口网址。"""
    from urllib.parse import quote_plus
    if source not in SCHOLAR_URLS:
        raise ValueError(f'source 须为 {tuple(SCHOLAR_URLS)}')
    q = str(query or '').strip()
    why = check_query(q)
    if why:
        raise ValueError(f'查询词不合规：{q!r}（{why}）')
    qq = '+AND+all:'.join(quote_plus(w) for w in q.split()) if source == 'arxiv' else quote_plus(q)
    url = SCHOLAR_URLS[source].format(q=qq, n=max(1, min(int(n), 10)))
    count = {'arxiv': lambda t: t.count('<entry>'), 'crossref': lambda t: len(set(re.findall(r'doi\.org/(10\.[^\s)\]"<]+)', t))),
             'europepmc': lambda t: t.count('<result>'), 'europepmc_abs': lambda t: t.count('<result>'),
             'openalex': lambda t: t.count('"publication_year"')}[source]
    return web_call(root, 'scrape', {'url': url, 'onlyMainContent': False, 'maxChars': 40000}, runner=runner, sleep=sleep,
                    query=q, hits_fn=count)


def fetch_readonly(root, req_path, *, runner=None, sleep=time.sleep, limit=10):
    """模式 A：对一张工单（auto/search/requests/SR-*.json 或其 req_id）逐条 search，工单状态置 fetched。"""
    _require_mode_a(root)
    d = _search_dir(root)
    rp = Path(req_path)
    if not rp.is_file():
        rp = d / 'requests' / f'{req_path}.json'
    if not rp.is_file():
        raise ValueError(f'找不到工单 {req_path}')
    req = json.loads(rp.read_text(encoding='utf-8'))
    bad = [(q, check_query(q)) for q in req.get('queries') or [] if check_query(q)]
    if bad:
        raise ValueError('查询词不合规：' + '；'.join(f'{q!r}（{w}）' for q, w in bad))
    outs = [web_call(root, 'search', {'query': q, 'limit': limit}, req_id=req.get('req_id', ''), runner=runner, sleep=sleep)
            for q in req.get('queries') or []]
    req.update({'status': 'fetched', 'provider': 'firecrawl_cli', 'fetched_at': utc_now(),
                'fetch_summary': [{'query': o['target'], 'ok': o['ok'], 'hits': o['hits'], 'code': o.get('code', '')} for o in outs]})
    rp.write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'req_id': req.get('req_id'), 'results': [{k: o.get(k) for k in ('target', 'ok', 'hits', 'code', 'raw_path')} for o in outs]}


def status(root, pending_only=False):
    d = _search_dir(root)
    out = []
    for p in sorted(d.glob('requests/SR-*.json')):
        if p.name.endswith('_brief.md'):
            continue
        o = json.loads(p.read_text(encoding='utf-8'))
        if pending_only and o.get('status') == 'ingested':
            continue
        out.append({k: o.get(k) for k in ('req_id', 'trigger', 'round', 'direction_id', 'status')})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop v3 中途检索工单')
    ap.add_argument('--project-root', default='.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('request'); p.add_argument('--trigger', required=True, choices=TRIGGERS); p.add_argument('--round', type=int, required=True)
    p.add_argument('--direction', default=''); p.add_argument('--hyp', default=''); p.add_argument('--query', action='append', default=[])
    p.add_argument('--rationale', default='')
    p = sub.add_parser('fetch-readonly'); p.add_argument('--req', required=True); p.add_argument('--limit', type=int, default=10)
    p = sub.add_parser('web-search'); p.add_argument('--query', required=True); p.add_argument('--limit', type=int, default=10)
    p = sub.add_parser('web-scrape'); p.add_argument('--url', required=True); p.add_argument('--max-chars', type=int, default=40000)
    p = sub.add_parser('scholar'); p.add_argument('--source', required=True, choices=tuple(SCHOLAR_URLS)); p.add_argument('--query', required=True); p.add_argument('--n', type=int, default=10)
    p = sub.add_parser('adopt'); p.add_argument('--url', action='append', default=[]); p.add_argument('--note', default='')
    p = sub.add_parser('ingest'); p.add_argument('--res', required=True); p.add_argument('--db', default='auto/results.sqlite')
    p = sub.add_parser('verify-refs'); p.add_argument('--res', required=True); p.add_argument('--ledger', default='literature/bib_verified.csv'); p.add_argument('--dry-run', action='store_true')
    p = sub.add_parser('status'); p.add_argument('--pending', action='store_true')
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        if a.cmd == 'request':
            r = request(a.project_root, trigger=a.trigger, queries=a.query, round_num=a.round, direction=a.direction, hyp=a.hyp, rationale=a.rationale)
        elif a.cmd == 'fetch-readonly':
            r = fetch_readonly(a.project_root, a.req, limit=a.limit)
        elif a.cmd == 'web-search':
            r = web_call(a.project_root, 'search', {'query': a.query, 'limit': a.limit})
        elif a.cmd == 'web-scrape':
            r = web_call(a.project_root, 'scrape', {'url': a.url, 'onlyMainContent': True, 'maxChars': a.max_chars})
        elif a.cmd == 'scholar':
            r = scholar_search(a.project_root, a.source, a.query, n=a.n)
        elif a.cmd == 'adopt':
            r = mark_adopted(a.project_root, a.url, a.note)
        elif a.cmd == 'ingest':
            r = ingest(a.project_root, a.res, db_path=a.db)
        elif a.cmd == 'verify-refs':
            r = verify_refs(json.loads(Path(a.res).read_text(encoding='utf-8-sig')), ledger=a.ledger, write=not a.dry_run)
        else:
            r = status(a.project_root, a.pending)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except (ValueError, OSError) as exc:
        print(f'SEARCH_BROKER_ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
