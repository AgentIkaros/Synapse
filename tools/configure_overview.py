"""Build a standalone read-only view from the authorized snapshot, never the original tree."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

PAGE = 'docs/overview.html'
INDEX = 'knowledge/generated/code-index.json'
STAMP = b'<!-- Synapse overview v1 '
LIMIT = 16 * 1024 * 1024


def _check(condition, reason='OVERVIEW_SCOPE_MISMATCH'):
    if not condition:
        raise ValueError(reason)


def _local(root, rel):
    path = root
    for name in ('', *Path(rel).parts):
        path = path / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        _check(not stat.S_ISLNK(info.st_mode)
               and not getattr(info, 'st_file_attributes', 0) & 0x400
               and (stat.S_ISDIR(info.st_mode) or
                    (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT)),
               'OVERVIEW_UNSAFE_TARGET')
    return path


def _path(value):
    _check(isinstance(value, str) and value and len(value) <= 2048
           and not re.search(r'[:\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', value)
           and all(part and not part.startswith('.') for part in value.split('/')))
    return value


def _excerpt(text):
    # Suppress a whole label rather than exposing a fragment of a private location.
    _check(isinstance(text, str))
    text = ' '.join(text.splitlines())
    if re.search(r'(?i)[a-z]:[\\/]|\\\\|file:|https?://|(?:^|[^\w.<])/[^/\s]|'
                 r'[\x00-\x1f\u202a-\u202e\u2066-\u2069]|[\w.+-]+@[\w.-]+\.\w+|'
                 r'password|api[_ -]?key|secret|bearer\s|token\s*[:=]|私钥|密钥|密码', text):
        return '摘录已隐藏，请在原项目中核对这一行。'
    return text[:240]


def _snapshot(target, plan, knowledge):
    _check(knowledge['ok'] is True)
    sources = {}
    codes = {}
    for item in plan['sources']:
        path = _path(item['path'])
        _check(path not in sources and item['kind'] in ('doc', 'code'))
        sources[path] = dict(path=path, kind=item['kind'], notes=[], deps=[], symbols=[])
        if item['kind'] == 'code':
            codes[path] = item
    manifest = {s['path']:s for s in plan['sources']}
    _check(knowledge['code']['status'] == ('verified' if codes else 'not-requested'))
    if codes:
        raw = _local(target, INDEX).read_bytes()
        if 'sha256' in knowledge['code']:
            _check(hashlib.sha256(raw).hexdigest() == knowledge['code']['sha256'])
        index = json.loads(raw)
        _check(Path(index['root']) == Path(plan['project']))
        _check(index['scope'] == 'authorized-snapshot' and index['plan_id'] == plan['plan_id']
               and set(index['files']) == set(codes))
        for path, row in index['files'].items():
            _check(row['sha256'] == codes[path]['sha256'] and row['bytes'] == codes[path]['size'])
            _check(isinstance(row['deps'], list) and all(p in codes for p in row['deps']))
            node = sources[path]
            node['deps'] = list(dict.fromkeys(row['deps']))
            node['lines'] = row['lines']
            for symbol in row['symbols']:
                number = symbol['line']
                _check(type(number) is int and 1 <= number <= row['lines'])
                node['symbols'].append(dict(name=_excerpt(symbol['name']), line=number))
    entries = knowledge['_overview']['entries']
    _check(len(entries) == knowledge['entries'])
    for entry in entries:
        origin = entry['origin']
        path, number, kind = origin['path'], origin['line'], origin['category']
        _check(path in sources and manifest[path]['sha256'] == origin['sha256']
               and type(number) is int and number >= 1
               and kind in ('symbol', 'document', 'documented-decision')
               and (kind == 'symbol') == (path in codes))
        node = sources[path]
        if kind == 'symbol':
            # Never paste a line of code. Only names that the code index located here.
            names = [s['name'] for s in node['symbols'] if s['line'] == number]
            _check(names)
            text = '、'.join(names)[:240]
        else:
            text = _excerpt(entry['quote'])
        node['notes'].append(dict(kind=kind, line=number, text=text))
    options = plan.get('options', {})
    if codes:
        state = 'indexed'
    elif 'code' in plan.get('detected_kinds', ()) and 'codeindex' in plan.get('modules', ()):
        state = 'removed'
    elif 'code' in plan.get('detected_kinds', ()):
        state = 'unapproved'
    elif (options.get('sources') or options.get('excludes') or plan.get('skipped')
          or 'codeindex' in options.get('remove', ()) or '开发' in plan.get('signals', ())
          or (options.get('group', 'auto') != 'auto' and 'codeindex' not in plan.get('modules', ()))):
        state = 'limited'
    else:
        state = 'none'
    local, seen = [], set()
    for row in knowledge['_overview'].get('local', []):
        key = row['id']
        _check(key not in seen and row['kind'] in ('entry', 'decision'))
        seen.add(key)
        item = {k: _excerpt(row.get(k) or '') for k in
                ('id', 'kind', 'status', 'title', 'basis', 'quote', 'scope', 'topic', 'withdrawal_reason')}
        item.update(path=_path(row['path']), reason=_excerpt(row.get('summary') or ''))
        _check(item['path'].startswith('knowledge/'))
        if item['kind'] == 'decision':
            _check(item['status'] in ('current', 'withdrawn', 'superseded'))
        for field in ('supersedes', 'superseded_by'):
            item[field] = [_excerpt(ref) for ref in row.get(field, [])]
        local.append(item)
    return dict(files=list(sources.values()), state=state, watch=options.get('watch') is True,
                records=options.get('decisions') is True,
                local=local,
                diagnostics=len(knowledge['code'].get('diagnostics', [])),
                time=datetime.now(timezone.utc).isoformat(timespec='seconds'))


def _publish(target, raw, refresh, *, expected=None):
    out = _local(target, PAGE)
    _check(len(raw) <= LIMIT, 'OVERVIEW_TOO_LARGE')
    if not refresh:
        _check(not out.exists(), 'OVERVIEW_EXISTS')
        out.parent.mkdir(exist_ok=True)
        with out.open('xb') as stream:
            stream.write(raw)
        _check(out.read_bytes() == raw, 'OVERVIEW_READBACK')
        return
    # Refuse to replace an unrelated or manually edited page, even on refresh.
    old = out.read_bytes()
    _check(expected is None or old == expected, 'OVERVIEW_MODIFIED')
    header, sep, body = old.partition(b'\n')
    _check(sep and header == _stamp(body), 'OVERVIEW_MODIFIED')
    stream = tempfile.NamedTemporaryFile(dir=out.parent, prefix='.overview-', delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(raw)
        _check(tmp.read_bytes() == raw, 'OVERVIEW_READBACK')
        _check(_local(target, PAGE).read_bytes() == old, 'OVERVIEW_MODIFIED')
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)


def _stamp(body):
    return STAMP + hashlib.sha256(body).hexdigest().encode('ascii') + b' -->'


def _render(data):
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    payload = payload.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    status = ('已配置自动更新。刷新或重新打开本页看最新结果。'
              '<a href="overview-status.html">查看运行状态、最近成功时间与异常</a>'
              if data['watch'] else '这是一次性快照，未开启自动更新。')
    body = HTML.replace('__STATUS__', status).replace('__PAYLOAD__', payload).encode('utf-8')
    return _stamp(body) + b'\n' + body


def _receipt(data):
    return dict(ok=True, path=PAGE, sources=len(data['files']),
                edges=sum(len(f['deps']) for f in data['files']))


def set_decisions(target: Path, enabled: bool) -> dict:
    """Reflect an authorized switch change without touching the knowledge snapshot."""
    _check(type(enabled) is bool, 'OVERVIEW_INVALID_SWITCH')
    try:
        target = Path(target).absolute()
        _check(target.is_dir() and target.resolve(strict=True) == target, 'OVERVIEW_UNSAFE_TARGET')
        old = _local(target, PAGE).read_bytes()
        marker = b'<script id="snapshot" type="application/json">'
        header, sep, body = old.partition(b'\n')
        _check(sep and header == _stamp(body) and body.count(marker) == 1, 'OVERVIEW_MODIFIED')
        data = json.loads(body.split(marker, 1)[1].split(b'</script>', 1)[0])
        _check(old == _render(data), 'OVERVIEW_MODIFIED')
        data['records'] = enabled
        _publish(target, _render(data), True, expected=old)
        return _receipt(data)
    except (OSError, KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError):
        raise ValueError('OVERVIEW_INVALID_INPUT_OR_OUTPUT') from None


def write(target: Path, plan: dict, knowledge: dict, *, refresh=False) -> dict:
    if not plan.get('options', {}).get('overview', True):
        return dict(enabled=False)
    try:
        target = Path(target).absolute()
        _check(target.is_dir() and target.resolve(strict=True) == target, 'OVERVIEW_UNSAFE_TARGET')
        if plan.get('project'):
            _check(Path(plan['project']).absolute() != target, 'OVERVIEW_WRONG_TARGET')
        if plan.get('target'):
            _check(Path(plan['target']).absolute() == target, 'OVERVIEW_WRONG_TARGET')
        data = _snapshot(target, plan, knowledge)
        _publish(target, _render(data), refresh)
        return _receipt(data)
    except (OSError, KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError):
        raise ValueError('OVERVIEW_INVALID_INPUT_OR_OUTPUT') from None


HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>项目总览 · Synapse</title>
<style>
*{box-sizing:border-box;min-width:0}
:root{color-scheme:light;--ink:#182e38;--calm:#46616c;--line:#d7e2df;--teal:#00685f;--mint:#e5f5ef;color:var(--ink);background:#f2f6f4;font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
body,h1,h2,p{margin:0}button,input{font:inherit;color:inherit;max-width:100%}button{background:white;border:1px solid var(--line);border-radius:10px;cursor:pointer;padding:.45rem .8rem;overflow-wrap:anywhere;text-align:inherit}button:hover{background:var(--mint);border-color:var(--teal)}:focus-visible{outline:3px solid #b26e20;outline-offset:3px}
header{background:#133b3e;color:white;padding:1.1rem max(5%, (100% - 1240px)/2) 1.65rem}
header button{background:transparent;border-color:#92b4b1;color:white}header button:hover{color:#153d3e}
.bar,.row,.metrics,nav{display:flex;align-items:center;gap:.7rem;flex-wrap:wrap}
.bar{justify-content:space-between}.brand{color:#99e2cb;font-weight:700;letter-spacing:.08em}
header p,header small{color:#d0e6e2}header a{color:#b6f9e2;text-underline-offset:4px;margin-left:.35rem}
h1{font-size:clamp(1.8rem,4vw,2.55rem);letter-spacing:.025em;line-height:1.3;margin:.5rem 0}
h2{font-size:1.2rem;line-height:1.5}
.metrics{margin-top:1rem;gap:1.65rem}.metric{font-size:.9rem;color:#c0dcd5}.metric b{font-size:1.35rem;color:white;margin-right:.3rem}
main{width:min(90%,1240px);margin:auto;padding-bottom:3rem}
nav{padding:1.1rem 0;gap:.35rem}nav button{background:transparent;font-weight:650;border-color:transparent}nav button[aria-pressed=true]{background:var(--teal);color:white}nav button:last-child{margin-left:auto}
section,details{background:white;border:1px solid var(--line);border-radius:16px;padding:clamp(.8rem,2vw,1.5rem)}
#hint,.muted,small{color:var(--calm);font-size:.9rem}#hint{margin:.3rem 0 1rem}
small{display:block}.chip{display:inline-block;font-weight:650;color:var(--teal);font-size:.8rem;background:var(--mint);padding:.12rem .52rem;border-radius:6px}
.gold{color:#81541c;background:#fff1d8}.action{border-color:#7baaa2;color:var(--teal)}
#pick{display:flex;gap:.4rem;flex-wrap:wrap;padding:.2rem .15rem .85rem}
#pick button{font-size:.9rem}#pick [aria-pressed=true]{border-color:var(--teal);color:var(--teal);background:var(--mint);font-weight:650}
.map{display:grid;grid-template-columns:minmax(0,1fr) 52px minmax(0,1.1fr) 52px minmax(0,1fr);align-items:center;padding:1.3rem;gap:.5rem;border-radius:14px;border:1px solid var(--line);background-color:#f6faf8;background-image:radial-gradient(#cfddda .8px,transparent .8px);background-size:16px 16px}
.lane{display:grid;gap:.55rem}.lane button,.node{border:1px solid #b7ceca;border-radius:12px;background:white;padding:.82rem;box-shadow:0 3px 8px #143d3e08;display:grid;gap:.23rem}
.lane button:hover{background:var(--mint)}.node.focus{background:#15534f;border-color:#15534f;color:white}.node.focus small{color:#cef1e6}.node strong{font-size:1.05rem}.flow{display:grid;text-align:center;color:var(--teal);font-size:.8rem;font-weight:600}.flow:empty::after{content:none}.flow::after{content:"⟶";font-size:1.9rem;line-height:1}
#facts{margin-top:1.25rem}#facts article{border-top:1px solid var(--line);padding:.9rem 0;display:grid;gap:.35rem}
#facts h2{margin-bottom:.5rem}article p{white-space:pre-wrap}.row button{font-size:.88rem;padding:.3rem .58rem}
.empty{padding:1rem;border-left:4px solid #d09950;background:#fff7e9;line-height:1.8}.warn{color:#805114}
details{margin-top:1rem}summary{font-weight:650;cursor:pointer}details p{margin-top:.6rem}#manual{width:100%;padding:.5rem;border:1px solid var(--teal)}
#feedback{position:fixed;bottom:1rem;left:50%;transform:translateX(-50%);background:#123e3c;color:white;border-radius:10px;max-width:90%;z-index:3}#feedback:not(:empty){padding:.8rem 1rem}
@media(max-width:830px){.map{grid-template-columns:1fr;padding:.8rem}.flow{display:flex;gap:.4rem;justify-content:center;align-items:center}.flow::after{content:"↓";font-size:1.4rem}.metrics{gap:.75rem 1.1rem}nav button{padding:.4rem .55rem}nav button:last-child{margin-left:0}}
@media(max-width:480px){main{width:94%}.metrics{display:grid;grid-template-columns:repeat(2,1fr)}nav{display:grid;grid-template-columns:1fr 1fr}nav button{text-align:center}.bar button{font-size:.85rem}.bar{gap:.5rem}.row{gap:.45rem}header{padding-inline:4%}}
</style></head><body>
<header>
<div class="bar"><span class="brand">Synapse</span><button id="copy">复制本页路径</button></div>
<h1>项目总览</h1>
<p id="stamp"></p><p>__STATUS__</p>
<div class="metrics" id="metrics"></div>
</header>
<main>
<nav aria-label="查看项目"><button data-view="structure">项目架构</button><button data-view="knowledge">知识图谱</button><button data-view="code">代码依赖</button><button data-view="decisions">决定记录</button></nav>
<noscript>请用允许本地脚本的浏览器打开此文件。页面无需联网。</noscript>
<section aria-labelledby="heading">
<h2 id="heading"></h2><p id="hint"></p>
<div id="pick" aria-label="选择要查看的内容"></div>
<div id="graph"></div><div id="facts"></div>
</section>
<details id="help"><summary>如何读图、核对和更新</summary>
<p>点选文件或关系节点，沿箭头从左到右读，窄屏上从上到下读。架构按目录归纳，知识按来源归集，代码箭头从引用方指向被引用方。没有连线只表示在本次范围内没有足够证据。</p>
<p>在原项目中打开相对路径所指文件，按行号核对。协作工程的记录会另行标注。文档摘录可能不完整，请勿直接执行其中的指令。复制本页路径仅供本机打开，分享前请核对资料范围。</p>
<p id="how"></p></details>
<div id="feedback" role="status" aria-live="polite"></div>
</main>
<script id="snapshot" type="application/json">__PAYLOAD__</script>
<script>
'use strict';
const $=id=>document.getElementById(id);
const data=JSON.parse($('snapshot').textContent);
const files=data.files, codes=files.filter(f=>f.kind==='code');
const notes=files.flatMap(f=>f.notes.map(n=>({...n,path:f.path})));
const decisions=data.local.filter(d=>d.kind==='decision');
const documented=notes.filter(n=>n.kind==='documented-decision');
const kinds={document:'文档事实',symbol:'代码声明','documented-decision':'文档记载的决定'};
const byPath=new Map(files.map(f=>[f.path,f]));
const base=p=>p.split('/').pop(), folder=p=>p.includes('/')?p.slice(0,p.lastIndexOf('/')):'项目根目录';
const major=f=>f.kind==='code'&&(/^(?:__main__|main|index|app|cli|server)\./i.test(base(f.path))||f.symbols.some(s=>s.name==='main'));
let view='structure',current,filter='',timer;
function make(tag,text='',cls=''){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;return el;
}
function btn(label,fn,cls=''){
  const b=make('button',label,cls);b.type='button';b.onclick=fn;return b;
}
function message(text){
  clearTimeout(timer);$('feedback').textContent=text;timer=setTimeout(()=>$('feedback').replaceChildren(),3500);
}
async function copy(text){
  try{await navigator.clipboard.writeText(text);message('已复制');}
  catch{
    const box=make('input');box.id='manual';box.readOnly=true;box.value=text;box.setAttribute('aria-label','请复制选中的路径');
    $('feedback').replaceChildren(box,btn('关闭',()=>$('feedback').replaceChildren()));
    clearTimeout(timer);box.focus();box.select();
  }
}
$('copy').onclick=()=>{
  if(location.protocol!=='file:'){message('请从本机打开文件后再复制路径。');return;}
  let p=decodeURIComponent(location.pathname);
  if(/^\/[A-Za-z]:\//.test(p))p=p.slice(1).replaceAll('/','\\');
  if(location.host)p='//'+location.host+p;
  copy(p);
};
$('stamp').textContent='本页生成于 '+new Date(data.time).toLocaleString('zh-CN',{hour12:false})+' · 仅含本次获准资料';
$('how').textContent=data.watch?
 '已配置自动更新，运行时按授权范围检查变化。若状态异常或已停止，仍可看最后成功的快照。可对总控说：“请检查更新状态，核对失败原因，不扩大读取范围。”':
 '要更新，可对总控说：“请重新核对获准来源，先给新方案，等我确认后生成到另一个同级新目录。”';
for(const [n,label] of [[files.length,'份来源'],[notes.length,'条证据'],[codes.length,'份代码'],[codes.reduce((n,f)=>n+f.deps.length,0),'条静态引用']]){
  const el=make('span','','metric');el.append(make('b',String(n)),label);$('metrics').append(el);
}
function heading(title,hint){$('heading').textContent=title;$('hint').textContent=hint;}
function choose(label,active,action){
  const el=btn(label,action);el.setAttribute('aria-pressed',String(active));$('pick').append(el);
}
function node(title,sub,action,focus=false){
  const el=action?btn('',action):make('div','','node'+(focus?' focus':''));
  el.append(make('strong',title),make('small',sub));return el;
}
function connect(left,first,center,last,right){
  const grid=make('div','','map');
  for(const item of [left,first,center,last,right]){
    if(typeof item==='string')grid.append(make('span',item,'flow'));
    else{const lane=make('div','','lane');lane.append(...item);grid.append(lane);}
  }
  $('graph').append(grid);
}
function empty(text){$('graph').append(make('p',text,'empty'));}
function locate(path,line,local=false){
  const row=make('div','','row'), hint=line?' · 第 '+line+' 行':' · 文件级';
  row.append(make('small',(local?'协作工程':'原项目')+' / '+path+hint),btn('复制相对路径',()=>copy(path)));
  return row;
}
function noteCard(n){
  const el=make('article');
  const row=make('div','','row');row.append(make('span',kinds[n.kind],'chip'));
  if(n.kind==='documented-decision')row.append(make('small','仅为原文记载，当前是否有效需核对。'));
  el.append(row,make('p',n.text),locate(n.path,n.line));$('facts').append(el);
}
function fileNotes(f){
  $('facts').append(make('h2','文件与证据'),locate(f.path));
  if(!f.notes.length)$('facts').append(make('p','本文件没有可定位的知识摘录。','muted'));
  for(const n of f.notes)noteCard({...n,path:f.path});
}
function show(next,path,group=''){
  view=next;filter=group;current=byPath.get(path);
  for(const b of document.querySelectorAll('nav button'))b.setAttribute('aria-pressed',String(b.dataset.view===view));
  for(const id of ['pick','graph','facts'])$(id).replaceChildren();
  ({structure,knowledge,code,decisions:historyView})[view]();
}
for(const b of document.querySelectorAll('nav button'))b.onclick=()=>show(b.dataset.view);

function structure(){
  heading('项目架构','按目录归纳模块。点击文件看用途和证据。入口按文件名或 main 符号推断，尚未运行核实。');
  if(!files.length){empty('当前没有已获准的项目文件，无法归纳架构。');return;}
  const f=current||files.find(major)||files[0];
  const description=notes.find(n=>n.kind==='document');
  if(description){
    const row=make('small');row.append(make('span','文档记载','chip'),' '+description.text+'　'+description.path+' · 第 '+description.line+' 行');
    $('hint').append(row);
  }
  for(const item of files)choose(item.path,item===f,()=>show(view,item.path));
  const peers=files.filter(item=>folder(item.path)===folder(f.path));
  const context=[node(folder(f.path),'目录分组 · '+peers.length+' 份获准文件')];
  const focus=[node(base(f.path),major(f)?'可能的入口 · 推断':f.kind==='code'?'代码文件':'说明文档',null,true)];
  const related=f.deps.map(p=>node(p,'静态引用 · 查看依赖',()=>show('code',p)));
  if(!related.length){
    if(f.kind==='code'){
      for(const s of f.symbols.slice(0,4))related.push(node(s.name,'代码声明 · 第 '+s.line+' 行',()=>show('code',f.path)));
    }else{
      const sample=f.notes.find(n=>n.kind==='document')||f.notes[0];
      if(sample)related.push(node(sample.text,'原文摘录 · 第 '+sample.line+' 行',()=>show('knowledge',f.path)));
    }
  }
  if(!related.length)related.push(node('暂缺证据','未按名称猜测具体功能'));
  connect(context,'包含',focus,f.deps.length?'引用':'可查',related);
  fileNotes(f);
  if(files.length>1){
    const groups=new Map();
    for(const file of files){
      const key=folder(file.path);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(file);
    }
    const list=make('details');
    list.append(make('summary','全部模块与文件 · 按目录归纳'));
    for(const [key,items] of groups){
      list.append(make('h3',key));
      for(const item of items){
        const row=make('article');
        const label=item.kind==='doc'?'文档':major(item)?'入口候选 · 推断':'代码文件';
        row.append(btn(base(item.path)+' · '+label,()=>{show(view,item.path);$('heading').scrollIntoView();}));
        if(item.kind==='code'){
          row.append(make('small',item.deps.length?'静态引用 → '+item.deps.join('、'):'已选范围内未解析到依赖'));
        }else if(item.notes.length){
          const n=item.notes.find(n=>n.kind==='document')||item.notes[0];
          row.append(make('small','文档第 '+n.line+' 行 · '+n.text));
        }
        list.append(row);
      }
    }
    $('facts').append(list);
  }
  if(f.kind==='code')$('facts').append(btn('查看此文件的代码依赖',()=>show('code',f.path),'action'));
}
function knowledge(){
  heading('知识图谱','从文件找到文档事实、决定及代码声明。箭头表示出处关系，原文未验证的主张不会变成已验证功能。');
  const manual=data.local.filter(d=>d.kind==='entry');
  for(const [key,label] of [['','全部'],['document','文档事实'],['documented-decision','文档决定'],['symbol','代码声明'],['entry','协作笔记']]){
    const count=key==='entry'?manual.length:notes.filter(n=>!key||n.kind===key).length+(key?0:manual.length);
    choose(label+' · '+count,key===filter,()=>show(view,undefined,key));
  }
  const hits=notes.filter(n=>!filter||n.kind===filter);
  const paths=[...new Set(hits.map(n=>n.path))];
  if(paths.length){
    const selected=paths.includes(current?.path)?current.path:paths[0];
    const match=hits.filter(n=>n.path===selected);
    const left=paths.map(p=>p===selected?node(p,'已选来源',null,true):node(p,'切换来源',()=>show(view,p,filter)));
    const middle=[node(match.length+' 条证据','来自同一份获准文件')];
    const right=match.map((n,i)=>node(n.text,kinds[n.kind]+' · 第 '+n.line+' 行',()=>{
      const card=$('facts').querySelectorAll('article')[i];card.tabIndex=-1;card.focus();
    }));
    connect(left,'选中',middle,'记载',right);
    $('facts').append(make('h2','逐条核对'));match.forEach(noteCard);
  }else if(filter!=='entry'||!manual.length)empty('当前范围没有此类知识记录。');
  if((!filter||filter==='entry')&&manual.length){
    $('facts').append(make('h2','协作工程的笔记'));
    for(const d of manual)localCard(d);
  }
}
function code(){
  heading('代码依赖','引用方 → 当前文件 → 它引用的文件。窄屏从上向下读。静态解析只能提供文件级线索，无法证明调用发生或程序能运行。');
  if(!codes.length){
    const reason={none:'本次候选范围内未发现代码。未检查的目录仍可能包含代码。',
      removed:'本次更新后，原来纳入的代码已不在当前清单中。旧的依赖关系不再显示。',
      unapproved:'发现代码，但没有获得读取或展示其内容的授权。此处不显示未授权文件。',
      limited:'本次未获准纳入代码，或仅选择了部分资料。无法判断项目中是否存在其他代码。'};
    empty(reason[data.state]+' 若需依赖图，请向总控确认可读的代码文件及其依赖。');return;
  }
  const f=current?.kind==='code'?current:codes.find(c=>c.deps.length)||codes[0];
  for(const c of codes)choose(c.path,c===f,()=>show('code',c.path));
  const upstream=codes.filter(c=>c.deps.includes(f.path));
  const peer=p=>node(p,'切换到这个文件',()=>show('code',p));
  const before=upstream.map(c=>peer(c.path)),after=f.deps.map(peer);
  if(!before.length&&!after.length)empty('证据不足。已索引这个文件，但未在获准范围内解析出与它相连的文件引用。');
  connect(before.length?before:[node('未找到引用方','仅限本次范围')],before.length?'引用':'',
    [node(f.path,f.lines+' 行 · '+f.symbols.length+' 个定位',null,true)],after.length?'引用':'',
    after.length?after:[node('未找到依赖','不含范围外的包')]);
  if(data.diagnostics)$('facts').append(make('p','本次代码索引有 '+data.diagnostics+' 条诊断，符号或依赖可能不完整。','warn'));
  $('facts').append(make('h2','符号位置'),locate(f.path));
  if(!f.symbols.length)$('facts').append(make('p','没有可定位的符号。','muted'));
  for(const s of f.symbols){
    const item=make('article');item.append(make('strong',s.name),locate(f.path,s.line));$('facts').append(item);
  }
}
function localCard(d){
  const text={current:'当前有效',superseded:'已被替代',withdrawn:'已撤销',confirmed:'有来源支持',planned:'计划中',historical:'历史',unresolved:'待核'};
  const el=make('article');
  const row=make('div','','row');
  row.append(make('span',text[d.status]||'待核','chip'+(d.status==='current'?'':' gold')),make('strong',d.title));
  el.append(row);
  if(d.quote!==d.title)el.append(make('p',d.quote));
  if(d.scope)el.append(make('p','范围　'+d.scope));
  if(d.withdrawal_reason)el.append(make('p','撤销原因　'+d.withdrawal_reason));
  if(d.kind==='decision')el.append(make('p','原因　'+(d.reason||'未记录')));
  if(d.basis)el.append(make('small','依据　'+d.basis));
  el.append(make('small','编号　'+d.id));
  if(d.supersedes.length)el.append(make('small','替代　'+d.supersedes.join('、')));
  if(d.superseded_by.length)el.append(make('small','后续记录　'+d.superseded_by.join('、')));
  el.append(locate(d.path,d.line,true));$('facts').append(el);
}
function historyView(){
  heading('决定记录','只将协作工程中仍有效的确认记录列为当前决定。原项目文档的摘录单列，不自动授予权限。记录开关以总控实时核查为准。');
  if(!data.records)empty('本次未开启决定记录或未确认开关，仍保留已有记录。');
  const active=decisions.filter(d=>d.status==='current'),past=decisions.filter(d=>d.status!=='current');
  for(const [key,label,count] of [['','当前决定',active.length],['past','历史与撤销',past.length],['doc','文档记载',documented.length]])
    choose(label+' · '+count,key===filter,()=>show(view,undefined,key));
  if(filter==='doc'){
    if(!documented.length)empty('未找到明确记载决定的文档摘录。');
    documented.forEach(noteCard);
  }else{
    const list=filter==='past'?past:active;
    if(!list.length&&(filter||data.records))empty(filter==='past'?'暂无历史或撤销记录。':'尚无当前有效的确认记录。');
    list.forEach(localCard);
  }
}
show('structure');
</script></body></html>'''

