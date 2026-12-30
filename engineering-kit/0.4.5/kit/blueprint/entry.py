"""One approved local tool shape for synthetic architecture events. No live service."""
from datetime import datetime,timezone
from pathlib import Path
import json,re,os
from .policy import read,edition,key,require,sha,PIN

HOST=set("project version lead confirmed expires_at identity lines milestones requests decisions example clock tool allow_local_render inputs".split())
def pretty(data):
    return json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)+"\n"

def brief_at(folder):
    require(folder.resolve(strict=True)==folder and folder.is_dir(),"expected local job")
    brief=read(folder,"brief")
    require(set(brief)==set("schema kind title project version".split()) and brief["schema"]=="task-event/1","invalid event")
    require(type(brief["title"]) is str and re.fullmatch(r"[A-Za-z\u3400-\u4dbf\u4e00-\u9fff]{1,12}",brief["title"]),"bad title")
    return brief

def draft(groups):
    rows=["# 合成待决事项 · 仅供指定总控核对","","同类请求合并阅读，决定仍须逐项绑定。这里没有批准或发送操作。",""]
    if not groups:rows.append("无待决项。")
    for g in groups:
        rows.extend(["## "+g["scope"]+" / "+g["action"]+" · "+g["line"]+" → "+g["to"],"",
                     "| 编号 | 项目 | 版本 | 轮次 | 节点 | 对象 | 理由 | 证据 | 可回退 |",
                     "|---|---|---|---|---|---|---|---|---|"])
        for i in g["items"]:
            fields=[str(i[k]) for k in ("id","project","version","round","milestone","object","reason","evidence")]
            rows.append("| "+" | ".join(fields+["是" if i["reversible"] else "否"])+" |")
        rows.append("")
    return "\n".join(rows)+"\n"

def design(job,dest):
    source,target=Path(job),Path(dest)
    job,dest=Path(os.path.abspath(source)),Path(os.path.abspath(target))
    require(source.resolve(strict=True)==job and target.resolve(strict=False)==dest,"redirected path")
    event=brief_at(job)
    if event["kind"]=="read-only":
        return dict(ok=True,status="read-only",rendered=False,dispatch=False,published=False)
    if event["kind"] in ("scholar","research-relations"):
        from atlas import atlas
        require(job not in dest.parents and dest.parent.is_dir() and not dest.exists() and not target.is_symlink(),"new separate output required")
        config=edition()[1]["scholar"]
        host=read(job,"host")
        require(config["tool"]=="relation-atlas/1.0" and config["selection"]=="selected" and host.get("tool")==config["tool"],"atlas tool selection")
        require(set(host)=={"tool","project","version","allow_local_render","inputs"} and host["allow_local_render"] is True,"local rendering not allowed")
        doc=atlas.load(job/"atlas.json")
        require(all(type(event[k]) is str and event[k] and host[k]==event[k] for k in ("project","version")) and doc.get("topic")==event["title"],"task binding")
        require(host["inputs"]=={"brief":key(event),"atlas":key(doc)},"data binding")
        return atlas.build(doc,dest)
    require(event["kind"]=="architecture","unsupported event")
    require(dest.parent.resolve(strict=True)==dest.parent and dest.parent.is_dir() and
            not dest.exists() and not dest.is_symlink() and job not in dest.parents,"new separate output required")
    spec,profiles,ref=edition()
    config=profiles["architecture"]
    require(config["selection"]=="experiment" and config["approved_design"] is None,"unexpected approval")
    host=read(job,"host")
    require(set(host)==HOST and host["example"] is True and host["tool"]==config["tool"]
            and host["allow_local_render"] is True,"missing synthetic local grant")
    require(set(host["identity"])==set("line project version confirmed expires_at".split()),"identity fields")
    now=host["clock"]
    require(type(now) is int and 0<now<4102444800,"bad simulation clock")
    require(host["confirmed"] is True and type(host["expires_at"]) is int and now<host["expires_at"],"expired input")
    plan,reviews=read(job,"plan"),read(job,"reviews")
    require(host["inputs"]=={"brief":key(event),"plan":key(plan),"reviews":key(reviews)},"input binding")
    require(all(event[k]==plan[k] for k in ("project","version")),"event binding")
    require(len(plan["milestones"])<=60 and len(plan["edges"])<=160,"use subplans for larger charts")
    from . import authority,graph,render
    view=graph.project(plan,reviews,now=now)
    auth=authority.evaluate(plan,host,now=now)
    require(auth["ok"] and not auth["sent"] and not auth["executed"],auth["reason"])
    lead=host["lead"]
    owner=[g for g in auth["groups"] if g["line"]==lead and g["to"]=="owner"]
    meta=dict(groups=len(owner),items=sum(len(g["items"]) for g in owner),covered=len(auth["covered"]),
              blocked=len(auth["blocked"]),duplicates=auth["duplicates"],internal_groups=len(auth["groups"])-len(owner))
    view.update(title=event["title"],as_of=datetime.fromtimestamp(now,timezone.utc).strftime("%Y-%m-%d %H:%M"),
                attention=meta,synthetic=True,style=config["language"],lead=lead)
    # Parent-child links are never treated as prerequisite edges.
    view["focus"]={n["id"]:dict(line=n["line"],dependencies=n["upstream"]+n["downstream"],
                         gates=n["gate_in"]+n["gate_out"],waiting=n["blocked_by"]) for n in view["nodes"]}
    sheets={s+"-"+t+".svg":render.sheet(view,spec,s,t) for s in render.SIZES for t in render.NAMES}
    files=dict(sheets)
    files.update({"index.html":render.page(sheets),"projection.json":pretty(view),"decisions.md":draft(owner)})
    artwork={n:sha(text.encode()) for n,text in sheets.items()}
    sample=ref.get("samples",{}).get(key(host))
    if sample is not None:require(artwork==sample,"reference artwork drift")
    result=dict(ok=True,status="experiment",version=config["edition"],language=config["language"],
        project=view["project"],revision=view["version"],verified=view["verified"],total=view["total"],
        attention=meta,reference_match=sample is not None,baseline=PIN,theme_count=2,layout_count=2,
        approved=False,synthetic=True,rendered=True,dispatch=False,published=False,sent=False,executed=False)
    files["receipt.json"]=pretty(result)
    dest.mkdir()
    for name,content in files.items():
        with (dest/name).open("xb") as f:f.write(content.encode())
    require(all((dest/name).read_bytes()==content.encode() for name,content in files.items()),"readback")
    return result
