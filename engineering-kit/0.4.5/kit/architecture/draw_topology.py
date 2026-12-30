"""Offline companion to the accepted circuit. No live chat or host discovery."""
from pathlib import Path
from html import escape
import json

root=Path(__file__).resolve().parent
contract=json.loads((root/"contract.json").read_text("utf8"))
hierarchy=contract["hierarchy"]
entry=hierarchy["label"]
credit=json.loads((root/"credit.json").read_text("utf8"))["by"]
stem="03-conversation-topology"
bg="#FCFBF7";ink="#162F32";quiet="#405D61";faint="#D6E1DB";a="#176755";data="#435E87";soft="#327774";fire="#925222"
colors={"control":a,"data":data,"soft":soft,"permission":fire}
s=[];records={}; links=[]
def push(t):s.append(t)
def text(x,y,t,size=28,c=ink,w=500,align="start"):
    push(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{c}" text-anchor="{align}">{escape(t)}</text>')
def rect(x,y,w,h,fill,stroke="none",sw=0,rx=0):
    push(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
def path(d,color=quiet,width=4,fill="none",attr=""):
    push(f'<path d="{d}" stroke="{color}" stroke-width="{width}" fill="{fill}" stroke-linejoin="round" {attr}/>')
def junction(x,y,c=a,r=6.4):
    push(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>')
def group(band,extra=""):
    push(f'<g data-band="{band}" {extra}>')
def end():push("</g>")
def node(i,band,x,y,w,h,ref,title,detail,line=None,posts=(),steps=(),kind="action"):
    assert i not in records
    records[i]=dict(id=i,band=band,box=[x,y,w,h],kind=kind,ref=ref,title=title,detail=detail,
                    conversation=line,posts=list(posts),steps=list(steps))
def shape(n):
    x,y,w,h=n["box"]; i=n["id"]; kind=n["kind"];L=x-w//2;R=x+w//2;U=y-h//2;D=y+h//2
    group(n["band"],f'data-node="{i}" data-conversation="{n["conversation"] or ""}"')
    fill,border={"human":("#F8EDE0",fire),"action":("#EEF6F0",a),"lead":("#E2F1E9",a),
        "entry":("#F4F1EB",quiet),"review":("#F0F3FA",data),"store":("#F0F3FA",data),"light":("#FCFBF7",a)}[kind]
    if kind=="human":path(f'M{L+22} {U}H{R+22}L{R-22} {D}H{L-22}Z',border,4,fill)
    elif kind=="store":
        path(f'M{L} {U}C{L} {U-27} {R} {U-27} {R} {U}V{D}C{R} {D+27} {L} {D+27} {L} {D}Z',border,4,fill)
        path(f'M{L} {U}C{L} {U+26} {R} {U+26} {R} {U}',border,2.8)
    else:rect(L,U,w,h,fill,border,5 if kind=="lead" else 4,h//2 if kind in ("entry","light") else 16)
    if kind=="light":
        text(x,y-7,n["title"],34,ink,700,"middle")
        text(x,y+36,n["detail"],25,quiet,540,"middle")
    else:
        shift=20 if kind=="store" else 0
        space=44 if h>=166 else 40
        text(x,y-space+shift,n["ref"],26,border,690,"middle")
        text(x,y+9+shift,n["title"],31 if kind=="entry" else (35 if h>=166 else 33),ink,720,"middle")
        text(x,y+space+10+shift,n["detail"],25,quiet,490,"middle")
    end()
def wire(i,band,src,dst,coords,category,title,pos,cap="",arrow=True):
    assert all(x==u or y==v for (x,y),(u,v) in zip(coords,coords[1:])),i
    links.append(dict(id=i,band=band,src=src,dst=dst,kind=category,points=coords,action=title,when=cap))
    group(band,f'data-edge="{i}" data-from="{src}" data-to="{dst}"')
    c=colors[category]
    attr=(f'marker-end="url(#{category})"' if arrow else "")+(' stroke-dasharray="17 10"' if category=="soft" else "")
    path("M"+" L".join(f"{x} {y}" for x,y in coords),c,4.6,attr=attr)
    junction(*coords[0],c)
    if title:
        x,y,*m=pos
        if not m:
            text(x,y-24,title,27,c,650,"middle")
            if cap:text(x,y+42,cap,24,quiet,500,"middle")
        else:
            anchor=m[0]
            text(x,y-11,title,27,c,670,anchor)
            if cap:text(x,y+31,cap,25,quiet,510,anchor)
    end()

push('<svg xmlns="http://www.w3.org/2000/svg" width="4320" height="2900" viewBox="0 0 4320 2900" font-family="Noto Sans SC, Microsoft YaHei UI, sans-serif" role="img" aria-labelledby="t03 d03">')
push('<title id="t03">Synapse v0.4.5 · 03 对话与分工拓扑</title><desc id="d03">机主通过常驻助手联络各项目总控。工程和科研分支按需并行，独审与作者分离。底部说明轻量、普通并行和需独审任务的组合方式。</desc><defs>')
for k,c in colors.items():
    push(f'<marker id="{k}" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto"><path fill="{c}" d="M0 0L6 3L0 6Z"/></marker>')
push('</defs>')
rect(0,0,4320,2900,bg);rect(0,832,4320,230,"#F0F5EF")
text(76,92,"03   对话与分工拓扑",62,ink,760)
text(78,148,"Synapse v0.4.5    ·    C 是对话线，P 是岗位，E 与 R 是前两图的工作步骤。",28,quiet,510)
for j,(k,label) in enumerate([("control","派工与回报"),("soft","可先做的草稿"),("data","同版交接与独审"),("permission","授权与边界")]):
    x=1790+j*550
    path(f"M{x} 78h110",colors[k],4.6,attr=f'marker-end="url(#{k})"'+(' stroke-dasharray="17 10"' if k=="soft" else ''))
    text(x+136,87,label,28,colors[k],650)
text(1790,148,"下方展开一个项目。两处 C0 是同一条总控对话，接单与汇报共用一个入口。",27,quiet,510)
text(4244,89,"C   /   03",39,a,730,"end")
path("M76 184H4244",faint,2)
push('<g data-hero="">')
# The two appearances of the lead have one stable identity. The ledger is never a new conversation.
node("human","main",223,947,244,176,"授权来源","机主","目标与边界",kind="human")
node("entry_in","main",650,947,330,176,"常驻助手",entry,"按项目派工与跟踪",kind="entry")
node("lead_in","main",1178,947,372,184,"C0   ·   P0","项目总控","对齐、拆分与定取舍","C0",["P0"],["E02","E03","E04","E27"],"lead")
node("light","light",2320,947,630,136,"","轻量任务   ·   复用一条执行线","同一写手连续做完，交回实证",kind="light")
node("c1","eng",1978,365,468,148,"C1   ·   P1   /   可选","工程子规划","拆接口、约束与验收点","C1",["P1"],["E05"])
node("c2","eng",1978,566,468,148,"C2   ·   P2 + P3","视觉与前端","画交互、搭页面、核接口","C2",["P2","P3"],["E24","E25","E06"])
node("c3","eng",1978,767,468,148,"C3   ·   P4","后端与数据","模拟服务先行，再接真接口","C3",["P4"],["E25","E06"])
node("c4","eng",2770,566,424,166,"C4   ·   P5 + P6","集成与测试","只合必需项，复测同一版","C4",["P5","P6"],["E26","E06","E22"])
node("c5","study",1978,1128,468,148,"C5   ·   P1   /   可选","科研子规划","列竞争解释，设计判别试验","C5",["P1"],["R05","R06","R17"])
node("c6","study",1978,1329,468,148,"C6   ·   执行   /   R15 · R21","研究情报","查原文、负结果与邻域方法","C6",[],["R15","R21"])
node("c7","study",1978,1530,468,148,"C7   ·   执行   /   R07 · R22","实施与分析","预备数据，按方案试验分析","C7",[],["R07","R19","R20","R22","R23","R24"])
node("research_log","study",2770,1329,424,172,"R24 / R14   ·   记录","研究记录","复核后归档，含失败与零结果",steps=["R24","R14"],kind="store")
node("lead_out","main",3510,947,386,184,"C0   ·   仍是原总控","合流与决策","收证据、退修、汇总验收","C0",["P0"],["E07","E08","E15"],"lead")
node("audit","audit",3510,390,500,188,"C8   ·   P7   /   E07 · R13","独立审核与复现","未参与设计、实现或结果选择","C8",["P7"],["E07","R13"],"review")
node("entry_out","main",4060,947,338,176,"同一常驻助手",entry,"向机主汇报",kind="entry")
wire("w01","main","human","entry_in",[(345,947),(485,947)],"permission","需求",(415,947),"授权")
wire("w02","main","entry_in","lead_in",[(815,947),(992,947)],"control","原工单",(903,947),"已获准")
wire("w03","light","lead_in","light",[(1364,947),(2005,947)],"control","原线继续",(1700,947),"无需拆开时")
wire("w04","light","light","lead_out",[(2635,947),(3317,947)],"data","产物与证据",(2935,947),"自检单列")
for code,band,oy,ty,rows in [
    ("e","eng",891,365,[(365,"c1","接口复杂时","control"),(566,"c2","先画草图","soft"),(767,"c3","先做替身","soft")]),
    ("r","study",1003,1530,[(1128,"c5","需定方法时","control"),(1329,"c6","先查原文","control"),(1530,"c7","先备数据","soft")])]:
    rail=code+"_dispatch"
    wire(code+"0",band,"lead_in",rail,[(1364,oy),(1484,oy),(1484,ty)],"control","",None,arrow=False)
    for j,(y,i,t,k) in enumerate(rows):
        wire(code+str(j+1),band,rail,i,[(1484,y),(1744,y)],k,t,(1614,y))
wire("e4","eng","c1","c4",[(2212,365),(2770,365),(2770,483)],"data","接口契约",(2414,365),"可复用已有版本")
wire("e5","eng","c2","c4",[(2212,566),(2558,566)],"data","前端构件",(2384,566),"核对接口")
wire("e6","eng","c3","c4",[(2212,767),(2770,767),(2770,649)],"data","后端构件",(2414,767),"核对版本")
wire("e7","eng","c4","lead_out",[(2982,566),(3140,566),(3140,902),(3317,902)],"data","集成版本",(3114,718,"end"),"同版测试证据")
wire("r4","study","c5","research_log",[(2212,1128),(2770,1128),(2770,1223)],"data","方案与判据",(2414,1128),"执行前锁定")
wire("r5","study","c6","research_log",[(2212,1329),(2558,1329)],"data","来源与局限",(2384,1329),"分清已知与未知")
wire("r6","study","c7","research_log",[(2212,1530),(2770,1530),(2770,1435)],"data","观察与反例",(2414,1530),"受控换路")
wire("r7","study","research_log","lead_out",[(2982,1329),(3140,1329),(3140,992),(3317,992)],"data","先交证据",(3114,1173,"end"),"核齐后回 X02")
wire("v1","audit","lead_out","audit",[(3424,855),(3424,484)],"data","送审",(3396,610,"end"),"同版证据")
wire("v2","audit","audit","lead_out",[(3596,484),(3596,855)],"data","结论与反例",(3624,610,"start"),"通过或退修")
wire("w05","main","lead_out","entry_out",[(3703,947),(3891,947)],"control","结论",(3797,947),"证据与余项")
wire("w06","audit","lead_out","lead_in",[(3510,1039),(3510,1690),(1178,1690),(1178,1039)],"control","退修回原单   ·   原写手修受影响的部分，再送同版复验",(2320,1690))
for n in records.values():
    if n["kind"]=="entry":n["role"]=hierarchy["entry"]
    shape(n)

# An explicit key for layer vs. role vs. active conversation.
group("main")
text(80,280,"同一个入口，各项目独立负责",39,ink,720)
overview=[];overview_edges=[]
def overview_node(key,role,project,x,y,w,title,detail,fill="#EEF6F0",stroke=a,rx=16):
    overview.append(dict(id=key,role=role,project=project,title=title,detail=detail))
    push(f'<g data-overview="{key}">')
    rect(x,y-66,w,132,fill,stroke,3.5,rx)
    text(x+w/2,y-5,title,29,ink,710,"middle")
    text(x+w/2,y+37,detail,24,quiet,520,"middle")
    end()
def overview_link(key,src,dst,coords):
    overview_edges.append(dict(id=key,src=src,dst=dst))
    push(f'<g data-overview-edge="{key}">')
    path("M"+" L".join(f"{x} {y}" for x,y in coords),a,4,attr='marker-end="url(#control)"')
    end()
overview_node("owner","owner",None,80,496,158,"机主","定边界","#F8EDE0",fire)
overview_node("entry",hierarchy["entry"],None,304,496,320,entry,"按项目转派","#F4F1EB",quiet,64)
overview_link("s0","owner","entry",[(238,496),(304,496)])
for tag,y in (("A",389),("B",603)):
    overview_node(tag+"0","P0",tag,752,y,246,"项目 "+tag+" 总控","对齐与验收","#E2F1E9")
    overview_node(tag+"1","team",tag,1070,y,272,"项目 "+tag+" 分工","按交付拆线")
    overview_link("in"+tag,"entry",tag+"0",[(624,496),(688,496),(688,y),(752,y)])
    overview_link("out"+tag,tag+"0",tag+"1",[(998,y),(1070,y)])
junction(688,496,a)
text(80,741,"各项目沿原路回报，授权、记忆和写入范围分别核对。",28,ink,550)
text(80,794,"一个框代表一步或一项职责，一条对话可以连续做多步。",28,quiet,520)
text(1482,243,"工程与科研可分别选用，也能按同一目标组合",31,ink,650)
text(3262,243,"需独审时，另由非作者承担",30,ink,660)
text(80,1196,"怎样区分岗位和对话",37,ink,700)
for j,t in enumerate(["宿主是运行环境，对话才是工作线。","同一条 C2 可兼做交互 P2 和前端 P3。","换模型不等于另开对话。","按宿主与会话标识核对，跨宿主另记交接。"]):
    text(80,1270+j*61,t,29,quiet,510)
text(80,1561,"C0 负责决策与合流，制作交给执行线。",29,a,600)
text(3586,1188,"谁能向外汇报",36,ink,710)
for j,t in enumerate(["子线只回直属上级。","项目总控汇总给常驻助手。","常驻助手向机主汇报。"]):
    text(3586,1253+52*j,t,29,quiet,510)
text(3586,1485,"发布另核原许可",32,ink,675)
text(3586,1542,"P8 核对授权，P9 按许可交付。",27,quiet,510)
text(3586,1592,"独审结论不能代替授权。",27,quiet,510)
end()
end()
# Opening decisions are distinct from the possible channels shown above.
path("M76 1758H4244",faint,2)
text(80,1849,"怎样决定开几条线",41,ink,720)
text(627,1849,"先看交付能否独立，再看写入会不会冲突。编号只帮助读图，不要求把所有对话都开起来。",29,quiet)
cols=[80,794,1945,3115]
for x,t in zip(cols,["任务情况","怎样组合","拆分与等待条件","怎样收尾"]):
    text(x,1931,t,30,a,660)
path("M78 1958H4242",faint,2.5)
decision_rows=[
    ("light","轻量单线","同一交付，步骤紧密","沿用一条获准执行线，连续做完相容工序。","不为每一步新开对话。","工作集中在同一文件时，保留原写手。","缺少外部输入，只等相应核验。","自检结果交还原总控。","进入 E07 时仍须由非作者独审。"),
    ("eng study","普通并行","有独立产物或可验证假设","按独立写入范围分线，可先做草图、替身和夹具。","有现成接口或方案时，可省去子规划线。","接口或判据会影响多支时，单独交给子规划线。","各支可先做获准部分，正式合入前核同版。","指定一名集成写手，汇齐同版证据。","失配只退相关分支，先行稿不计完成。"),
    ("audit","需独审的大任务","有重要交付或研究结论","项目总控保留原对话，按需增加规划与执行线。","提前留出独审人，不让作者替自己签核。","独立复现与反证可由同一独审线承担。","同一作者即使换个对话，也不能独审。","独审结论回 C0，未过就原线修复再验。","通过后按既有权限交付，不自动发布。")]
for i,row in enumerate(decision_rows):
    y=2017+135*i
    group(row[0])
    for j,x in enumerate(cols):
        text(x,y,row[1+2*j],32 if j==0 else 29,ink,680 if j==0 else 540)
        text(x,y+50,row[2+2*j],27,quiet,485)
    end()
    path(f"M78 {y+87}H4242",faint,2)
text(80,2479,"复用、交接与恢复",39,ink,720)
text(620,2479,"每份交付只设一名写入负责人。交接先核在途，原写手停写、新写手确认接手后再继续。",29,quiet,500)
steps=[
    (80,"先找原线","同一事项续原线。新任务优先复用机主","已指定、空闲且获准的备用线。"),
    (1138,"确需分开再新建","独立写入、并行收益或隔离需求明确时再开。","资源紧就分批，避免重复派工。"),
    (2245,"交接带原任务","绑定项目、目标、任务、轮次与版本。","写清负责人、产物、证据和下一次核对条件。"),
    (3348,"恢复先读回","找回角色、写手、在途、证据和遗留。","按当前授权续做，结果不明先对账。")]
for j,(x,title,t,u) in enumerate(steps):
    text(x,2580,title,32,a,690)
    text(x,2641,t,28,ink,510)
    text(x,2694,u,28,ink,510)
    if j!=3:path(f'M{x+730} 2569h160',a,4,attr='marker-end="url(#control)"')
path("M76 2780H4244",faint,2)
text(78,2845,"机主明确指定项目用 Swarm 时，才在同一主会话内编排子线。并发按实际能力和资源安排，多个顶层对话不能代替 Swarm。",28,ink,570)
text(4244,2845,"Synapse v0.4.5    ·    "+credit,25,quiet,570,"end")
push("</svg>")
svg="\n".join(s)
(root/(stem+".svg")).write_text(svg,encoding="utf8",newline="\n")
doc={"edition":contract["edition"],"supplement":"03","kit":contract["kit"],
     "hierarchy":hierarchy,"overview":{"nodes":overview,"edges":overview_edges},"canvas":[4320,2900],"type":"illustration",
     "dispatch":False,"installed":False,"live_threads":[],"nodes":list(records.values()),"edges":links,
     "hubs":{"e_dispatch":"C0","r_dispatch":"C0"},"policies":decision_rows,"recovery":[list(x[1:]) for x in steps],
     "binding":contract["binding"],"checkpoint":contract["checkpoint"]}
(root/(stem+".json")).write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
base='<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Synapse v0.4.5 · 03 对话与分工拓扑</title>'
print(len(records),len(links))

page=base+"""<style>
* {box-sizing:border-box}
body{margin:0;background:#fcfbf7;color:#162f32;font:16px "Noto Sans SC","Microsoft YaHei UI",sans-serif}
svg{display:block;width:100%;height:auto}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:.66rem;padding:10px 1.9%;border-bottom:1px solid #d6e1db}
label{padding:6px 12px;border:1px solid #bfcfc8;border-radius:20px;cursor:pointer;color:#176755}
body>input{position:absolute;left:-200vw}
nav b{font-size:14px;margin-right:6px}
nav span{margin-left:auto;font-size:14px;color:#405d61}
[data-band]{transition:opacity .14s}
@media(prefers-reduced-motion:reduce){[data-band]{transition:none}}
@media(min-width:1280px){nav{height:64px}}
@media(max-width:880px){nav{gap:5px}nav span{width:100%}label{font-size:13px}main{overflow:auto}svg{min-width:1120px}}
@media print{nav{display:none}svg{min-width:0}[data-band]{opacity:1!important}body{margin:0}@page{size:landscape;margin:4mm}}
"""
modes=[("all","全部"),("light","轻量单线"),("eng","工程分工"),("study","科研分工"),("audit","独立审核")]
for i,t in modes:
    page+=f'#{i}:checked~nav [for="{i}"]{{background:#176755;border-color:#176755;color:white}}#{i}:focus-visible~nav [for="{i}"]{{outline:2px solid #435E87;outline-offset:3px}}'
    if i!="all":
        page+=f'#{i}:checked~main [data-band]:not([data-band~="main"]):not([data-band~="{i}"]){{opacity:.16}}'
page+='</style><body>'
for i,t in modes:page+=f'<input type="radio" id="{i}" name="emphasis" aria-label="{t}"'+(' checked' if i=="all" else '')+'>'
page+='<nav aria-label="选择要突出的路径"><b>查看路径</b>'+''.join(f'<label for="{i}">{t}</label>' for i,t in modes)+'<span>选择后突出对应支线，职责和权限保持不变。</span></nav>'
page+='<main>'+svg+'</main></body></html>'
(root/(stem+".html")).write_text(page,encoding="utf8",newline="\n")
