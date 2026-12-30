"""Portable, offline renderer for the generic offline relation viewer."""
import argparse, collections, csv, datetime, hashlib, io, json, re, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PORTABLE=('atlas.py','atlas.schema.json','view.html','README.md','examples/03-概念.json','render.cjs')
def require(ok,msg):
    if not ok: raise ValueError(msg)
def style():
    content=b"\x00".join((HERE/f).read_text('utf8').encode() for f in ('view.html','atlas.schema.json','render.cjs'))
    require(hashlib.sha256(content).hexdigest()=="76e9ad1e941af1ad40ddd32dd173801cceb9d98f190592821353e90ce36a8373",'Atlas style drift, restore the bundled neutral renderer')
def unique(pairs):
    d={}
    for k,v in pairs:
        require(k not in d,'Duplicate property')
        d[k]=v
    return d
def bad_number(_):raise ValueError("Non-finite number")
def load(p):
    p=Path(p).absolute()
    require(p.resolve(strict=True)==p and p.is_file() and p.stat().st_size<=8_000_000,'Expected a regular local JSON file up to 8 MB')
    return json.loads(p.read_text('utf-8-sig'),object_pairs_hook=unique,parse_constant=bad_number)
def rule(v,r,defs,path):
    """Evaluate only the vocabulary of the bundled schema. CI also runs Draft 2020-12."""
    if '$ref' in r:return rule(v,defs[r['$ref'].split('/')[-1]],defs,path)
    if 'const' in r:require(v==r['const'],path+' const')
    if 'enum' in r:require(v in r['enum'],path+' enum')
    if 'anyOf' in r:
        for variant in r['anyOf']:
            try:rule(v,variant,defs,path)
            except ValueError:continue
            return
        raise ValueError(path+' variant')
    typ=r.get('type')
    if typ=='object':
        require(isinstance(v,dict) and r.get('minProperties',0)<=len(v)<=r.get('maxProperties',10000),path+' object')
        require(all(k in v for k in r.get('required',[])),path+' missing field')
        for k,value in v.items():
            if 'propertyNames' in r:rule(k,r['propertyNames'],defs,path+' key')
            sub=r.get('properties',{}).get(k,r.get('additionalProperties'))
            require(type(sub)==dict,path+' unexpected key')
            rule(value,sub,defs,path+'.'+k)
        if 'if' in r and v['type']=='verified':rule(v['source'],r['then']['properties']['source'],defs,path+'.source')
    elif typ=='array':
        require(isinstance(v,list) and r['minItems']<=len(v)<=r['maxItems'],path+' capacity')
        for i,x in enumerate(v):rule(x,r['items'],defs,path+'['+str(i)+']')
        if r.get('uniqueItems'):require(len(set(v))==len(v),path+' duplicate')
    elif typ=='string':
        require(isinstance(v,str) and r.get('minLength',0)<=len(v)<=r.get('maxLength',2048) and
                re.search(r['pattern'],v) and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]',v),path+' text')
        if r['pattern'].startswith('^'):require(re.fullmatch(r['pattern'][1:-1],v),path+' format')
        if r.get('format')=='date':datetime.date.fromisoformat(v)
    elif typ=='integer':
        require(type(v) is int and r['minimum']<=v<=r['maximum'],path+' number')
def verify(d):
    schema=load(HERE/'atlas.schema.json')
    rule(d,schema,schema['$defs'],'atlas')
    ns={n['id']:n for n in d['nodes']}
    allrows=d['nodes']+d['supplement']
    require(len({n['id'] for n in allrows})==len(allrows),'Repeated ID in catalogue')
    require(len({(n['group'],n['slot']) for n in ns.values()})==len(ns) and
            all(n['group']<len(d['groups']) for n in ns.values()),'Missing group or repeated position')
    direct=collections.Counter(n.get('scope',n.get('status')) for n in allrows)
    c=d['coverage']
    require([len(ns),direct['direct'],direct['related'],direct['pending']]==[c[k] for k in ('displayed','checked','related','pending')],'Inconsistent coverage')
    roots=set();pairs=set()
    for e in d['edges']:
        a,b=e['a'],e['b']
        require((a=='root' or a in ns) and b in ns and a!=b,'Unresolved endpoint')
        pair=tuple(sorted((a,b)))
        require(pair not in pairs,'Repeated link')
        pairs.add(pair)
        if a=='root':
            require((ns[b]['scope']=='direct')==(e['type']=='verified'),'Scope contradicts link')
            roots.add(b)
    require(set(ns)==roots,'Missing central link')
    return dict(topic=d['topic'],shown=len(ns),checked=direct['direct'],related=direct['related'],pending=direct['pending'],references=len(allrows))
def html(docs):
    style()
    for d in docs:verify(d)
    pack=lambda d:json.dumps(d,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    return (HERE/'view.html').read_text('utf8').replace('__SCHEMA__',pack(load(HERE/'atlas.schema.json')),1).replace('__DATA__',pack(docs),1)
def spreadsheet(docs):
    out=io.StringIO(newline='')
    w=csv.writer(out)
    w.writerow(['主题','截止','编号','图上','归属','核对方式','类型','年','角色','题名','未上图原因','来源'])
    def safe(s):
        s=str(s)
        return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
    for d in docs:
        for n in d['nodes']+d['supplement']:
            w.writerow(map(safe,[d['topic'],d['coverage']['asOf'],n['id'],'是' if 'scope' in n else '否',
                               n.get('scope',n.get('status')),n['basis'],n['kind'],n['year'],n['role'],n['title'],n.get('reason',''),
                               ' | '.join(k+' '+v for k,v in n['source'].items())]))
    return out.getvalue().encode('utf-8-sig')
def export():
    style()
    return {'atlas/'+n:(HERE/n).read_bytes() for n in PORTABLE}
def output_path(dest):
    out=Path(dest).absolute()
    require('..' not in out.parts and out.parent.is_dir() and out.resolve(strict=False)==out
            and not out.exists() and not out.is_symlink(),
            'Choose an unused directory under an existing parent, without links or .. components')
    return out
def build(d,dest):
    info=verify(d)
    out=output_path(dest)
    payload={'index.html':html([d]).encode(),'atlas.json':(json.dumps(d,ensure_ascii=False,indent=2)+'\n').encode(),'references.csv':spreadsheet([d])}
    out.mkdir()
    for name,raw in payload.items():
        with (out/name).open('xb') as f:f.write(raw)
        require((out/name).read_bytes()==raw,'Readback failed')
    return dict(info,style='relation-atlas/1.0',files=sorted(payload),rendered=True,dispatch=False,published=False,html_sha256=hashlib.sha256(payload['index.html']).hexdigest())
def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('data',type=Path)
    cli.add_argument('new_directory',nargs='?',type=Path)
    a=cli.parse_args()
    d=load(a.data)
    print(json.dumps(build(d,a.new_directory) if a.new_directory else verify(d),ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,TypeError,KeyError) as exc:
        print('Atlas rejected:',str(exc) if type(exc) is ValueError else type(exc).__name__,file=sys.stderr)
        sys.exit(2)
