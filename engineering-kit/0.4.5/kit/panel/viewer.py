"""Generate a portable single-project, read-only viewer. No collector, no network on load."""
from pathlib import Path
import json,re,uuid,time
HERE=Path(__file__).resolve().parent
def demo():
    return json.loads((HERE/"demo.json").read_bytes())
def empty(project=None,name="项目工作台"):
    project=project or "project-"+uuid.uuid4().hex
    if not re.fullmatch("[a-z0-9-]{1,48}",project) or not re.fullmatch(r"[A-Za-z0-9\u3400-\u9fff ·_-]{1,60}",name) or not name.strip() or name!=name.strip():
        raise ValueError("safe project id and name required")
    return dict(schema="team-board/1",project=project,name=name,demo=False,seq=0,
                now=int(time.time()*1000),ttl=120000,rows=[])
def page(snapshot):
    markup=(HERE/"board.html").read_text("utf-8-sig")
    io=(HERE/"io.js").read_text("utf-8-sig")
    if markup.count('/*__PANEL_IO__*/')!=1 or '</script' in io.lower():raise ValueError("board interface")
    data=json.dumps(snapshot,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    pattern=r'(<script id="snapshot" type="application/json">).*?(</script>)'
    markup,count=re.subn(pattern,lambda m:m[1]+data+m[2],markup,flags=re.S)
    if count!=1:raise ValueError("board snapshot")
    policy="""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; object-src 'none'">"""
    if "<head>" not in markup:raise ValueError("board head")
    return markup.replace("<head>","<head>"+policy,1).replace("/*__PANEL_IO__*/",io).encode()
def export(project=None,title=None,sample=False):
    if sample and (project or title):raise ValueError("demo scope must be isolated")
    data=demo() if sample else empty(project,title or '项目工作台')
    refs={name:(HERE.parent/name).read_bytes() for name in ("atlas/index.html","atlas/references.csv")} if sample else {}
    return {**refs,"BOARD.html":page(data),"board/initial.json":json.dumps(data,ensure_ascii=False,indent=2).encode(),
        **{"board/"+n:(HERE/n).read_bytes() for n in ("schema.json","CONTRACT.md")}}
