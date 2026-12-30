from pathlib import Path
import json,sys,html
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from check import validate,unique
doc=json.loads((root/"workflow.json").read_text("utf8"),object_pairs_hook=unique)
validate(doc)
credit=json.loads((root/"credit.json").read_text("utf8"))["by"]
N={x['id']:x for x in doc['nodes']}
E={e['id']:e for e in doc["edges"]}
W,H=doc['canvas']
bg="#FCFBF7"; ink="#162F32"; quiet="#405D61"; faint="#D6E1DB"; a="#176755"; data="#435E87"; status="#7F6689"; fire="#925222"; colored={"control":a,"data":data,"status":status,"soft":"#327774","permission":fire}
tones=dict(action="#EEF6F0",human="#F8EDE0",decision="#FFFCF6",terminal="#F4F1EB",store="#F0F3FA")
strokes=dict(action=a,human=fire,decision="#805928",terminal=quiet,store=data)
def txt(x,y,value,n=26,c=ink,w=540,align="middle",attr=""):
    S.append(f'<text x="{x}" y="{y}" font-size="{n}" font-weight="{w}" fill="{c}" text-anchor="{align}" {attr}>{html.escape(str(value))}</text>')
def box(x,y,w,h,fill,stroke="none",sw=1,r=0):
    S.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
def path(d,c=quiet,w=3,f='none',attr=""):
    S.append(f'<path d="{d}" stroke="{c}" stroke-width="{w}" fill="{f}" {attr}/>')
def junction(x,y,r,c):S.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>')
def node(k):
    row=N[k];kind=row['kind'];x,y=row['x'],row['y'];fill=tones[kind];border=strokes[kind]
    S.append(f'<g data-node="{k}" transform="translate({x} {y})">')
    if kind=="decision": path('M-171 0L0 -140 171 0 0 140Z',border,4,fill)
    elif kind=="human":path('M-124 -85H154L124 85H-154Z',border,4,fill)
    elif kind=="store":
        path('M-140 -85C-140 -113 140 -113 140 -85V84C140 112 -140 112 -140 84Z',border,4,fill)
        path('M-140 -85C-140 -57 140 -57 140 -85',border,2.8)
    else:box(-140,-84,280,168,fill,border,4,82 if kind=="terminal" else 15)
    yy=14 if kind=="store" else 0
    txt(0,-38+yy,k,25,border,700)
    txt(0,10+(14 if kind=="store" else 0),row['title'],32 if len(row['title'])<=7 else 29,ink,720)
    txt(0,47+(17 if kind=="store" else 0),row['detail'],20 if kind=="decision" else 23,quiet,490)
    S.append('</g>')
def point(k,desc):
    row=N[k];x,y=row['x'],row['y'];axis=desc[0];off=int(desc[1:] or 0)
    kind=row['kind'];hor=axis in "lr";sign=1 if axis in 'rb' else -1
    dx,dy=140,84
    if kind=="decision":dx,dy=171*(1-abs(off)/140),140*(1-abs(off)/171)
    if kind=="store":dy=105-21*(off/140)**2
    if kind=="human":dx=139-sign*off*15/85;dy=85
    if kind=="terminal":dx,dy=140,84
    return (round(x+dx*sign,1),y+off) if hor else (x+off,round(y+dy*sign,1))
def drawline(id,coords):
    e=E[id];kind=e["kind"];color=colored[kind]
    S.append(f'<g data-edge="{id}" data-from="{e["src"]}" data-to="{e["dst"]}">')
    assert all(x==xx or y==yy for ((x,y),(xx,yy)) in zip(coords,coords[1:])),(id,coords)
    route="M"+" L".join(f"{x} {y}" for x,y in coords)
    marker='marker-end="url(#'+kind+')" stroke-linejoin="round"'
    if kind=="status":marker+=' stroke-dasharray="5 11"'
    if kind=="soft":marker+=' stroke-dasharray="17 10"'
    path(route,color,4.6,attr=marker)
    junction(*coords[0],6.5,color)
    S.append('</g>')
    seen.add(id)
def label(k,x,y,v='m'):
    e=E[k];color=colored[e['kind']]
    port=e['src'].split('.')[1]+"→"+e['dst'].split('.')[1]
    if v=='m':
        txt(x,y-61,k+"  "+port,23,color,675)
        txt(x,y-23,e['payload'],24,ink,650)
        txt(x,y+39,e['gate'],22,quiet,520)
    else:
        anchor={'l':'end','r':'start','c':'middle'}[v]
        txt(x,y-17,k+"  "+port+" · "+e['payload'],23,color,675,anchor)
        txt(x,y+20,e['gate'],22,quiet,540,anchor)
def wire(k,src,dst,turns=(),cap=None):
    f=E[k]["src"][:3];t=E[k]["dst"][:3]
    u=point(f,src);v=point(t,dst)
    coords=[u,*turns,v]
    drawline(k,coords)
    if cap is None:cap=((u[0]+v[0])/2,u[1])
    labels.append((k,*cap))
def cross(k,which):
    e=E[k]
    side,y,w,label_y,anchor=e["portal"][which]
    origin=e["src"][0]==which
    inside=e["src" if origin else "dst"][:3]
    outside=e["dst" if origin else "src"]
    color=colored[e["kind"]]
    u=point(inside,side)
    x=u[0]
    box(x-w/2,y-39,w,78,"#F9F7F1",color,3,38)
    txt(x,y+9,("至 " if origin else "来自 ")+outside,26,color,680)
    other=(x,y+(39 if u[1]>y else -39))
    drawline(k,[u,other] if origin else [other,u])
    labels.append((k,x+(-22 if anchor=="l" else 22),label_y,anchor))
def legend(which):
    txt(76,92,("01   通用协作与并行验收" if which=='E' else "02   科研探索与验证"),62,ink,760,"start")
    txt(78,148,"Synapse v0.4.5    ·    边号   出端→入端   载荷    /    线下为通过条件",27,quiet,500,"start")
    for j,(kind,name) in enumerate([('control','派工与回报'),('soft','软依赖 · 可先做'),('data','硬依赖 · 到步核验'),('permission','授权与限制'),('status','只读旁路')]):
        x=1742+j*476
        path(f"M{x} 78h110",colored[kind],4.6,attr=f'marker-end="url(#{kind})"'+(' stroke-dasharray="5 11"' if kind=='status' else (' stroke-dasharray="17 10"' if kind=='soft' else '')))
        txt(x+136,87,name,28,colored[kind],650,'start')
    txt(1742,148,"斜框  人工输入       方框  动作       菱形  判断       圆柱  持久记录       胶囊  终点或跨图端口",26,quiet,500,'start')
    txt(4244,89,'E   /   01' if which=='E' else 'R   /   02',39,a,730,"end")
    path("M76 184H4244",faint,2)
def footer(t):
    path("M76 2780H4244",faint,2)
    txt(77,2845,t,29,ink,580,'start')
    txt(4244,2845,'Synapse v0.4.5    ·    '+credit,25,quiet,570,'end')
def note(x,y,h,lines):
    txt(x,y,h,32,ink,685,"start")
    for i,l in enumerate(lines):txt(x,y+53+i*46,l,26,quiet,500,"start")
def engineering():
    note(84,1645,"先对齐意图，恢复时只补缺口",["首次回读目标、交付、约束、验收，把推断单列。","恢复看最新项目记录。新要求优先，记录不授予权限。","复用仍适用的许可，在途先对账。"])
    note(2870,1214,"先行稿不算完成",["记录临时假设、版本、弃用成本和待核字段。","接口到达，逐支核对差异及适用版本。"])
    note(2870,1468,"缺项只拦对应步骤",["优先关键路径、解锁多且返工少的工作。","按资源分批，收齐必需的同版证据再合入。"])
    txt(80,1921,"岗位何时可以开始",37,ink,720,"start")
    txt(552,1921,"机主 → Always On Agent（常驻助手） → 各项目总控 → 项目内分工。汇报沿原路径返回。",26,quiet,510,"start")
    heads=["角色","可先行","对应步骤的核验条件","正式交回","升级给"]
    xs=[80,522,1062,1806,2310]
    for x,t in zip(xs,heads):txt(x,1999,t,27,a,650,"start")
    path("M78 2018H2524",faint,2)
    for i,row in enumerate(doc["roles"]):
        y=2069+i*71
        txt(80,y,row["id"],26,a,700,"start")
        txt(150,y,row["name"],28,ink,660,"start")
        for x,t in zip(xs[1:],row["face"]):txt(x,y,t,27,ink,510,"start")
        path(f"M78 {y+19}H2524",faint,2)
    txt(2703,1921,"发布前复核已有许可",35,ink,680,"start")
    txt(2730,2620,"只核原条件，不另加期限。",26,ink,570,"start")
    txt(2730,2670,"许可已覆盖，不必逐次请示。",25,quiet,510,"start")
    txt(2730,2720,"独审、授权和平台条件都要满足。",25,quiet,510,"start")
    footer("明确要求先对齐时，复述后等待确认。其余工作按现有授权推进。撤回、叫停或平台拒绝优先，同一文件只设一名写入者。")
def research():
    note(414,326,"先查已知，再找缺口",["核原始论据、反例与适用条件。","尚未查到的只记为未知。","按需预演，不延误可并行的查证。"])
    note(3823,323,"检验按题选",["对照、消融、敏感性，","或独立推演、多源互证。","不强套盲集或评分。"])
    note(2250,990,"什么时候需要换思路",["长期不达标、噪声过高、数据不足、成本失衡。","意外变好或变差、结果矛盾、基线已推进。"])
    note(96,952,"守住原始比较条件",["改口径另立版本，不能追认突破。"])
    txt(80,1930,"方法可以组合，也可按领域补充",39,ink,720,"start")
    txt(889,1930,"按问题与证据选用。先辨测量和实现，再查假设、方法与目标边界。检验相互矛盾时保留分歧。",27,quiet,510,"start")
    xs=[80,716,1580,2470,3335]
    for x,t in zip(xs,["方法","问题与可行条件","研究方法与对照","偏差与不确定性","可追溯记录与复核"]):txt(x,2006,t,30,a,655,"start")
    path("M78 2026H4242",faint,2.6)
    for i,row in enumerate(doc["methods"]):
        y=2070+i*66
        txt(80,y,row["id"],27,a,700,"start")
        txt(172,y,row["name"],30,ink,675,"start")
        for x,t in zip(xs[1:],row["face"]):txt(x,y,t,28,ink,510,"start")
        path(f"M78 {y+18}H4242",faint,2)
    footer("每一步都受安全、伦理、法律和授权约束。证伪可停一支，保留原目标。没有可行验证或预算用尽时，写清未知和怎样才能再查。")
def draw(which):
    global S,seen,labels
    title = "Synapse v0.4.5 · " + ("通用协作与并行验收" if which == "E" else "科研探索与验证")
    S=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Noto Sans SC, Microsoft YaHei UI, sans-serif" role="img" aria-labelledby="chart-title"><title id="chart-title">{title}</title>']
    seen=set();labels=[]
    S.append('<defs>')
    for key,col in colored.items():S.append(f'<marker id="{key}" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto"><path fill="{col}" d="M0 0L6 3L0 6Z"/></marker>')
    S.append('</defs>')
    box(0,0,W,H,bg);box(0,780 if which=="E" else 666,W,320 if which=="E" else 270,"#F0F5EF")
    if which=="R":box(0,1412,W,251,"#F0F5EF")
    legend(which)
    S.append('<g data-hero="">')
    for key,edge in E.items():
        if which not in (edge["src"][0],edge["dst"][0]):continue
        if "portal" in edge:cross(key,which)
        else:
            spec=edge["wire"]
            wire(key,*spec["side"],spec["bends"],spec["label"])
    if which=="E":engineering()
    else:research()
    assert seen=={k for k,e in E.items() if e["src"][0]==which or e["dst"][0]==which}
    for k in N:
        if k[0]==which:node(k)
    for args in labels:label(*args)
    S.append('</g></svg>')
    name='01-collaboration' if which=='E' else '02-research'
    svg='\n'.join(S)
    (root/(name+'.svg')).write_text(svg,encoding='utf8')
    (root/(name+'.html')).write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>'+title+'</title><style>body{margin:0}svg{display:block;width:100%;height:auto}</style><body>'+svg+'</body></html>',encoding='utf8')
if __name__=='__main__':
    for name in 'ER':draw(name)
