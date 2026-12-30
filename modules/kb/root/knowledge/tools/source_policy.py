"""Recheck access on every open. Only policy metadata is stored, never secret text."""
import sys, json, hashlib, os
from pathlib import Path

BLOCK = 'SOURCE_ACCESS_REQUIRED: 缺少来源授权或访问规则已变，停止输出旧索引。核对来源许可后在获准范围重新构建。'

def api():
    main=sys.modules.get('__main__')
    if hasattr(main,'deny_rules') and hasattr(main,'_DENY_CACHE'):
        return main
    import kb
    return kb

def current(root):
    k=api()
    try:
        root=Path(root).resolve()
        k._CONFIG_CACHE.clear()
        k._DENY_CACHE.clear()
        project=root.parent/'project.json'
        conf=k.cfg(root)
        extra=list(conf.get('source_deny_configs') or [])+list(k.EXTRA_DENY_CONFIGS)
        rules=[project,root/'kb-config.json']+[root.parent/Path(p) for p in extra]
        h=hashlib.sha256(b'local-source-policy/v2')
        h.update(json.dumps([str(root),list(map(str,k.EXTRA_DENY))]).encode())
        for f in rules:
            if f.is_file():
                raw=f.read_bytes()
                if not isinstance(json.loads(raw.decode('utf-8-sig')),dict):raise ValueError()
            elif f in (project,root/'kb-config.json'):raw=b'<absent>'
            else:raise ValueError()
            h.update(str(f).encode()+b'\0'+raw+b'\0')
        mod,_=k.deny_rules(root)
        if mod:h.update(Path(mod.__file__).read_bytes())
        return h.hexdigest()
    except (Exception,SystemExit):
        raise ValueError(BLOCK) from None

def check(root,items):
    k=api()
    for item in items:
        paths=[item.get(i) for i in ('entry_path','record_path') if item.get(i)]
        for key in ('sources','inputs','code_refs'):
            for s in item.get(key) or []:
                if not isinstance(s,dict) or not s.get('path'):raise ValueError(BLOCK)
                paths.append(s['path'])
        for name in paths:
            path=k.src_path(root,name)
            if k.source_denied(root,path) or k.source_denied(root,path.resolve()):raise ValueError(BLOCK)

def authorize(root,con):
    now=current(root)
    expected=con.execute("SELECT value FROM meta WHERE key='source_policy_v2'").fetchone()
    if not expected or expected[0]!=now:raise ValueError(BLOCK)
    k=api()
    if k.source_denied(root,Path(root)/'generated'/'index.sqlite'):raise ValueError(BLOCK)
    # Only the recorded dependency paths are checked, never their source bodies.
    stored=con.execute("SELECT value FROM meta WHERE key='source_dependencies_v2'").fetchone()
    if not stored:raise ValueError(BLOCK)
    for name in json.loads(stored[0]):
        p=k.src_path(root,name)
        if k.source_denied(root,p) or k.source_denied(root,p.resolve()):raise ValueError(BLOCK)

def source_stat(root,name):
    path=api().src_path(root,name)
    path_ok(root,path)
    try:
        info=path.stat()
        return [info.st_size,info.st_mtime_ns,info.st_ino] if path.is_file() else None
    except OSError:
        return None


def flag_changed(root,con,hits):
    # No source bodies during query. Compare metadata only for the returned records.
    if not hits:return []
    pending=[]
    current_stats={}
    for hit in hits:
        row=con.execute("SELECT json FROM payload WHERE id=?",(hit['id'],)).fetchone()
        if not row:raise ValueError(BLOCK)
        record=json.loads(row[0])
        check(root,[record])
        paths={str(s['path']) for key in ('inputs','sources') for s in record.get(key) or []}
        if not paths:continue
        old=con.execute("SELECT value FROM meta WHERE key=?",("source_stat_v1/"+hit['id'],)).fetchone()
        prior=json.loads(old[0]) if old else {}
        changed=bool(record.get('source_drift'))
        for path in paths:
            if path not in current_stats:current_stats[path]=source_stat(root,path)
            if current_stats[path] is None or current_stats[path]!=prior.get(path):changed=True
        if changed:
            pending.append(hit['id'])
            hit['source_review_required']=True
            hit['head']='[来源待复核] '+hit['head']
    return pending


def stamp(root,con,before,items):
    if current(root)!=before:raise ValueError(BLOCK)
    check(root,items)
    paths=set()
    snapshot={}
    for item in items:
        refs={}
        for field in ('sources','inputs'):
            for src in item.get(field) or []:
                name=str(src['path'])
                if name not in snapshot:snapshot[name]=source_stat(root,name)
                refs[name]=snapshot[name]
        if refs:
            con.execute("INSERT INTO meta VALUES(?,?)",("source_stat_v1/"+item['id'],json.dumps(refs)))
        paths.update(str(item[i]) for i in ('entry_path','record_path') if item.get(i))
        for key in ('sources','inputs','code_refs'):
            paths.update(str(i['path']) for i in item.get(key) or [])
    for table in ('docs','code'):
        paths.update(str(row[0]) for row in con.execute('SELECT path FROM '+table))
    con.executemany('INSERT INTO meta VALUES(?,?)',[('source_policy_v2',before),('source_dependencies_v2',json.dumps(sorted(paths)))])
    authorize(root,con)
    con.commit()


def path_ok(root,p):
    k=api()
    if k.source_denied(root,p) or k.source_denied(root,Path(p).resolve()):raise ValueError(BLOCK)

def permitted_files(root,base):
    # The caller may have a migration-only config overlay.
    k=api()
    overlay=k._CONFIG_CACHE.get(str(Path(root).resolve()))
    current(root)
    if getattr(k,'_migration_view',False) and overlay is not None:k._CONFIG_CACHE[str(Path(root).resolve())]=overlay
    path_ok(root,base)
    if not base.is_dir():return
    for directory,children,names in os.walk(base,followlinks=False):
        for name in children:
            path_ok(root,Path(directory)/name)
        for name in names:
            if name.lower().endswith('.md'):
                path=Path(directory)/name
                path_ok(root,path)
                yield path

def recheck(root,before):
    if before!=current(root):raise ValueError(BLOCK)

def stale(root):
    try:
        import search
        search._open(root).close()
        return False
    except Exception:return True
