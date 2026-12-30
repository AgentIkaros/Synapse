"""Materialize the workflow port table, and verify both inline SVG and exported SVG."""
from pathlib import Path
from xml.etree import ElementTree as ET
import json
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from check import validate, unique, need
import roles

def read(name):
    return (ROOT/name).read_text(encoding="utf8")

def ports(data):
    rows=[]
    for e in data["edges"]:
        rows.append([e["id"],e["src"]+" → "+e["dst"],e["payload"],e["gate"],e["kind"],e["loop"] or "—",e.get("via","—")])
    return rows

def table(cols,rows):
    return ["| "+" | ".join(cols)+" |", "|"+"---|"*len(cols)]+["| "+" | ".join(r)+" |" for r in rows]

def interface_text(d):
    rows=ports(d)
    def edges(prefix):
        return table(["边","出端 → 入端","载荷","条件","关系","回路","转交角色"],[r for r in rows if r[0].startswith(prefix)])
    out=["# Synapse v0.4.5 协作与科研接口","","端口在所属节点内唯一。按工单选用步骤，方向从左栏的出端指向右端的入端。图中的分叉不要求开启全部支线。",""]
    out.extend("- "+k+" · "+v+"。" for k,v in d["relations"].items())
    out+=["","## 跨图交接","",*edges("X"),"",
        "X01 由总控交给研究子线。工单给出任务、目标版本、轮次、分支、调用号、问题、可用来源、权限引用与预算。研究工单独立于正式产品接口。","",
        "X02 按同一工单返回采用的方法、证据、差异、未决事项、结论边界与消耗。保留未决、失败回执供对账。仅在本步确需研究结果时，才据其核验相关项。","",
        "## 协作","","[查看完整协作图](01-collaboration.png)","",*edges("A"),"",
        "E04 可将同一工作拆成可撤回的先行部分与依赖正式输入的核验部分。临时件要标明假设、基于的版本、弃用成本和待核字段。E06 逐支核对，仅把差异退给原写入者。E22 等齐当前合入目标的必要同版凭据后再合入和复测。","",
        "E02、E08、E09、E19 和 E20 归项目总控 P0。A09、A26、A28 只由本项目 P0 汇总，经 Always On Agent（常驻助手，always_on_agent）转达机主。A01、A10、A29 按项目回原单。A11 叫停立即生效，不能等待转交。见[对话图](03-conversation-topology.png)。E03 和 E15 复核原授权与限制，E18 保存授权依据。P8 不签发授权，P9 仍需取得目标端回执。","",
        "## 岗位交接","","软参考仅帮助准备。必需输入仅约束对应交接。","",
        *table(["岗位","可先做","软参考","必需输入","本步权限","核验条件","正式交回","签核对象","升级给"],
               [[r["id"]+" "+r["name"],r["draft"],"、".join(r["soft"]),"、".join(k+" "+v for k,v in r["hard"].items()) or "机主目标与边界",
                 r["permission"],r["gate"],r["output"],r["signoff"],r["escalate"]] for r in d["roles"]]),"",
        "## 科研","","[查看完整科研图](02-research.png)","",*edges("B"),"",
        "R05 可合用多种方法，或补充领域方法。R07 取证与 R13 的独立核查方案可分别准备，结论按已选方法要求复核。无法补证时归档未决项。R10 只暂停受限步骤。","",
        *table(["方法","条件","取证或比较","偏差与不确定性","追溯和复核"],[[r["id"]+" "+r["name"],*r["face"]] for r in d["methods"]]),"",
        "## 显式回路",""]
    out.extend("- "+l["id"]+" · "+l["reason"]+"。"+l["stop"]+"。" for l in d["loops"])
    c=d["contract"]
    out+=["","## 工单字段与状态","", "项目由工程模板生成，所用模板版本以该项目的实际记录为准。绑定的轮次为正整数。字段和交接说明见 [工作协议](PROTOCOL.md)。",""]
    for k in ("binding","intent","checkpoint","provisional","study","explore","signals","classes"):
        out.append("- "+k+"　"+" / ".join(c[k]))
    out+=[""]+["- "+k+"　"+" / ".join(v) for k,v in c["states"].items()]
    out+=["","## 运行中探索","","B25 接收执行中的异常，B15 接收复核时的疑点。两者均进入 R19。R20 按证据分类，R21 核原文与负结果，R22 只在可行时并行验证竞争解释。R23 保持原基线和口径。R24 写回所有结果，R12 选择续查或停止。B32 留存未知，B33 只补漏报项，均不能计作已证实。"]
    return "\n".join(out)+"\n"

def graphics(d,tag,name):
    svg=read(name+".svg")
    need(svg in read(name+".html"),name+" different inline SVG")
    root=ET.fromstring(svg)
    eidx={e["id"]:e for e in d["edges"] if tag in (e["src"][0],e["dst"][0])}
    nidx={n["id"]:n for n in d["nodes"] if n["sheet"]==tag}
    groups=root.findall(".//*[@data-edge]")
    nodes=root.findall(".//*[@data-node]")
    need(len(groups)==len(eidx) and {g.get("data-edge") for g in groups}==set(eidx),name+" edges")
    need(len(nodes)==len(nidx) and {n.get("data-node") for n in nodes}==set(nidx),name+" nodes")
    labels=[t.text for t in root.iter() if t.tag.endswith("}text")]
    for row in d["roles" if tag=="E" else "methods"]:
        need(all(s in labels for s in [row["id"],row["name"],*row["face"]]),row["id"]+" key")
    for i,n in nidx.items():
        need(all(n[s] in labels for s in ("title","detail")),i+" node")
    for g in groups:
        i=g.get("data-edge")
        e=eidx[i]
        need([g.get("data-from"),g.get("data-to")]==[e["src"],e["dst"]],i+" binding")
        prefix=i+"  "+e["src"].split(".")[1]+"→"+e["dst"].split(".")[1]
        need(((prefix in labels and e["payload"] in labels) or prefix+" · "+e["payload"] in labels)
             and e["gate"] in labels,i+" caption")
        need(g[0].get("marker-end")=="url(#"+e["kind"]+")",i+" arrow")
        if e["kind"]=="soft":
            need(bool(g[0].get("stroke-dasharray")),i+" soft dash")

def main():
    d=json.loads(read("workflow.json"),object_pairs_hook=unique)
    summary=validate(d)
    need(roles.load()=={"roles":d["roles"]},"role registry")
    roles.validate(roles.load())
    need(json.loads(read("methods/methods.json"),object_pairs_hook=unique)=={"methods":d["methods"]},"method registry")
    graphics(d,"E","01-collaboration")
    graphics(d,"R","02-research")
    doc=interface_text(d)
    if "--verify" in sys.argv:
        need(doc==read("interfaces.md"),"different interface table")
    else:
        (ROOT/"interfaces.md").write_text(doc,encoding="utf8",newline="\n")
    print(json.dumps(dict(**summary,svg_sheets=2,table_matches=True)))

if __name__=="__main__":
    main()
