"""Static architecture sheets. Rendering has no user-selectable style parameters."""
from html import escape
from math import ceil
from datetime import datetime, timezone

STATE={"verified":"已验","pending":"待独审","failed":"退回修改","ready":"待回报",
       "revoked":"已撤回","expired":"证据过期","error":"核对失败","invalid":"待核实","blocked":"等前置"}
NAMES=["light","dark"]
SIZES=["desktop","mobile"]


def sheet(view, spec, size, theme):
    small = size == "mobile"
    px = spec[size]
    W, X, F = px["width"], px["gutter"], px["base"]
    pal = spec[theme]
    right = W-X
    mid=(X+right)/2
    ink,soft,c,bg,passbg,warnbg,warning,line,surface,track,gate = (
        pal[k] for k in ("ink","second","accent","canvas","pass","halt","warn","border","surface","track","gate"))
    arr=[]
    add=arr.append
    token=theme+"-"+size
    def txt(x,y,text,n=F,b=465,col=ink,align="start"):
        add(f'<text x="{x}" y="{y}" font-size="{n}" font-weight="{b}" fill="{col}" text-anchor="{align}">{escape(str(text))}</text>')
    def box(x,y,w,h,r,fill,stroke='none'):
        add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>')
    def path(d,color,edge=None):
        arrows="" if not edge else f' marker-end="url(#{token}-{edge})"'
        dash=' stroke-dasharray="6 5"' if edge=="gate" else ''
        add(f'<path d="{d}" fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2"{arrows}{dash}/>')
    def rule(y):path(f"M{X} {y}H{right}",line)
    def badge(x,y,label,good):
        col,fill=(c,passbg) if good else (warning,warnbg)
        w=(len(label)+1)*(F-1)
        box(x-w,y-20,w,28,7,fill)
        txt(x-w/2,y,label,F-1,590,col,"middle")
    add("<defs>")
    for name,color in (("depends",c),("gate",gate)):
        add(f'<marker id="{token}-{name}" orient="auto" markerWidth="7" markerHeight="7" refX="6" refY="3.5"><path d="M0 0L6 3.5L0 7Z" fill="{color}"/></marker>')
    add("</defs>")
    verified,total=view["verified"],view["total"]
    nodes={n["id"]:n for n in view["nodes"]}
    lines={n["id"]:n for n in view["lines"]}
    rounds=view["rounds"]
    font=spec["family"]
    labels=[n for n in nodes.values() if n["state"] not in ("verified","blocked")]
    first=next((n for n in labels if n["state"]!="ready"),labels[0] if labels else None)
    title=view['title']
    idst=view["version"]
    txt(X,30 if small else 45,"架构实验稿   /   合成快照",F,620,c)
    txt(right,30 if small else 45,idst,F,500,soft,"end")
    y=74 if small else 104
    txt(X,y,title,px["head"],740)
    if small:y+=36
    txt(X if small else right,y,f"已验 {verified} / {total} 个里程碑",18 if small else 27,640,c,"start" if small else "end")
    y+=34 if small else 43
    label="所有里程碑均已验，发布仍须另行批准。" if not first else (
        "先看「"+first["label"]+"」 · "+STATE[first["state"]])
    txt(X,y,label,F,580)
    if small:y+=25
    txt(X if small else right,y,view["as_of"]+" UTC  ·  采样时刻",F-1,430,soft,"start" if small else "end")
    y+=23
    rule(y)
    y+=34 if small else 42
    txt(X,y,"汇报关系",F+2,665,c)
    txt(right,y,"子线只向直属上级汇报",F-1,480,soft,"end")
    pairs=[(n["label"],lines[n['parent']]["label"]) for n in lines.values() if n["parent"]]
    if not pairs:pairs=[(view["lines"][0]["label"],"机主")]
    # Keep long labels on stacked lines. Input order follows the frozen work plan.
    ncols=1 if small else 3
    for row in range(0,len(pairs),ncols):
        part=pairs[row:row+ncols]
        long=any(len(u)+len(v)>20 for u,v in part)
        y+=32
        for j,(u,v) in enumerate(part):
            start=X+(W-2*X)*j/ncols
            if long:
                txt(start,y,u,F,600);txt(start,y+23,"→  "+v,F,470,soft)
            else:txt(start,y,u+"  →  "+v)
        if long:y+=23
    y+=26;rule(y)
    y+=38 if small else 48
    txt(X,y,"前置条件",F+3,660,c)
    if small:y+=31
    key=X if small else right-354
    path(f"M{key} {y-6}h36",c,"depends")
    txt(key+44,y,"同轮依赖",F-1,530,soft)
    path(f"M{key+143} {y-6}h36",gate,"gate")
    txt(key+187,y,"跨轮需先验过",F-1,530,soft)
    y+=24
    def rank(n):
        return (n["round"],order[n["id"]])
    order={key:i for i,key in enumerate(nodes)}
    # Topological order with stable labels. No edge is inferred from visual adjacency.
    import heapq
    waiting={k:len(n["upstream"]) for k,n in nodes.items()}
    q=[(rank(n),k) for k,n in nodes.items() if not waiting[k]]
    heapq.heapify(q)
    seq=[]
    while q:
        _,i=heapq.heappop(q)
        seq.append(i)
        for dst in nodes[i]["downstream"]:
            waiting[dst]-=1
            if waiting[dst]==0:heapq.heappush(q,(rank(nodes[dst]),dst))
    if len(seq)!=total:raise ValueError("cycle")
    num={i:str(j+1).zfill(2) for j,i in enumerate(seq)}
    slots={};cards=[];headings=[]
    cols=1 if small else 3
    gap=px["gap"]*2
    cardwidth=(W-2*X-gap*(cols-1))/cols
    for start in range(0,len(rounds),cols):
        batch=rounds[start:start+cols]; height=0
        for j,rnd in enumerate(batch):
            x=X+j*(cardwidth+gap)
            ids=[i for i in seq if nodes[i]["round"]==rnd["round"]]
            headings.append((x,y,rnd))
            yy=y+57
            for pos,i in enumerate(ids):
                n=nodes[i]
                pre=[]
                for gate_flag,keylabel in ((False,"同轮"),(True,"跨轮")):
                    items=["#"+num[k] for k in n["upstream"] if (k in n["gate_in"])==gate_flag]
                    if not items:continue
                    for index in range(0,len(items),4):
                        pre.append((keylabel+"  "+"  ".join(items[index:index+4]),gate if gate_flag else soft))
                if not pre:pre=[("没有前置条件",soft)]
                tall=34 if len(n["label"])>10 else 0
                ch=(123 if small else 134)+(len(pre)-1)*23+tall
                slots[i]=(x,yy,cardwidth,ch,start)
                cards.append((i,pre,tall));yy+=ch+21
            height=max(height,yy-y)
        y+=height+9
    # Short connectors only, exact typed prerequisites always appear on the card.
    for e in view["edges"]:
        sx,sy,sw,sh,a=slots[e["source"]];tx,ty,tw,th,b=slots[e["target"]]
        if a!=b:continue
        if e["kind"]=="depends":
            if abs(ty-sy-sh-21)<1:
                path(f"M{sx+sw/2} {sy+sh}V{ty-1}",c,"depends")
            else:path(f"M{sx} {sy+sh/2}h-9V{ty+th/2}H{tx-1}",c,"depends")
        elif not small and 0<tx-sx<=sw+gap+1:
            yy=sy+sh/2
            end=ty+th/2
            bend=sx+sw+gap*(0.35 if yy>end else 0.65)
            path(f"M{sx+sw} {yy}H{bend}V{end}H{tx-1}",gate,"gate")
    for x,top,rnd in headings:
        box(x,top,cardwidth,43,8,track)
        txt(x+14,top+28,"第 "+str(rnd["round"])+" 轮",F,650)
        txt(x+cardwidth-14,top+28,f'已验 {rnd["verified"]} / {rnd["total"]}',F,560,soft,"end")
    for i,pre,tall in cards:
        n=nodes[i]; x,top,cw,ch,_=slots[i];v=n["state"]=="verified"
        box(x,top,cw,ch,11,surface,line)
        txt(x+14,top+29,"#"+num[i],F-1,600,soft)
        badge(x+cw-12,top+28,STATE[n["state"]],v)
        txt(x+14 if tall else x+61,top+30+tall,n["label"],F+2,700)
        txt(x+15,top+57+tall,lines[n["line"]]["label"],F-1,520,soft)
        for j,(detail,color) in enumerate(pre):
            txt(x+15,top+82+tall+23*j,detail,F-1,480,color)
        status="证据  "+n["proof"][:12] if v else ("尚缺 "+str(len(n["blocked_by"]))+" 项前置验收" if n["blocked_by"] else
             {"pending":"等待独立审核","failed":"交原线修改并复测","ready":"依赖已满足，执行状态待核"}.get(n["state"],"核对同版证据"))
        txt(x+15,top+ch-14,status,F-1,560,c if v else warning)
    rule(y)
    y+=38
    txt(X,y,"需要您决定",F+3,650,c)
    meta=view["attention"]
    txt(right,y,f'{meta["groups"]} 组 · {meta["items"]} 项草案',F,560,ink,"end")
    y+=32
    for info in (f'已获授权 {meta["covered"]} 项，不重复请示。',f'受限 {meta["blocked"]} 项，留原线核对。'):
        txt(X,y,info,F,470,soft);y+=F+9
    txt(X,y,"同类事项并排看，每项单独决定。没有发送或授权操作。" if not small else "仅供核对，未发送、未授权。",F-1,490,soft)
    y+=38
    return (f'<svg xmlns="http://www.w3.org/2000/svg" data-theme="{theme}" data-layout="{size}" width="{W}" height="{y}" '
            f'viewBox="0 0 {W} {y}" font-family="{font}" role="img" aria-label="项目里程碑与依赖">'
            f'<rect width="{W}" height="{y}" fill="{bg}"/>'+"".join(arr)+"</svg>\n")


def page(sheets):
    styles="""*{box-sizing:border-box}
body{margin:0;background:#FAF8F3}
svg{width:100%;max-width:1320px;height:auto;display:none;margin:auto}
svg[data-layout="mobile"]{max-width:390px;--layout:block}
svg[data-layout="desktop"]{--layout:none}
@media (min-width:900px){
  svg[data-layout="mobile"]{--layout:none}
  svg[data-layout="desktop"]{--layout:block}
}
svg[data-theme="light"]{display:var(--layout)}
@media (prefers-color-scheme:dark){
  body{background:#112421}
  svg[data-theme="light"]{display:none}
  svg[data-theme="dark"]{display:var(--layout)}
}"""
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;">'
            '<title>项目架构 · 合成实验稿</title><style>'+styles+'</style></head><body>'+
            ''.join(sheets.values())+'</body></html>\n')
