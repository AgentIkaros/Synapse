"""Single version shared by project creation, prompt assembly and diagrams."""
import json
from pathlib import Path
from .check import validate,unique,need

HERE=Path(__file__).resolve().parent
COPY=("README.md","workflow.json","contract.json","PROTOCOL.md","DECISIONS.md","interfaces.md",
      "01-collaboration.png","02-research.png","03-conversation-topology.png","03-conversation-topology.html",
      "03-conversation-topology.json","CREDITS.md","credit.json","sources/README.md","sources/sources.json")
NAMES={"binding":"绑定","intent":"首轮意图","checkpoint":"恢复","provisional":"先行稿",
       "study":"研究记录","explore":"运行中探索"}

def read(name):
    return (HERE/name).read_text("utf8")

def load(name):
    return json.loads(read(name),object_pairs_hook=unique)

def checked():
    doc=load("workflow.json")
    validate(doc)
    c=doc["contract"]
    need(c==load("contract.json") and c["kit"]==doc["kit"]=="0.4.1" and c["edition"]==doc["version"],"version drift")
    need(c["auto_publish"] is False and c["external_dispatch"] is False,"offline")
    need(all(doc[k]==load(f)[k] for k,f in (("roles","roles.json"),("methods","methods/methods.json"))),"registry drift")
    nodes={n["id"] for n in doc["nodes"]}
    need(all(set(a)<=nodes for a in c["anchors"].values()),"anchors")
    need(set(c["host_only"])|{p for ps in c["roles"].values() for p in ps}=={r["id"] for r in doc["roles"]},"posts")
    need(set(c["host_only"])=={"P8","P9"} and c["roles"]["reviewer"]==["P7"],"duties")
    need(c["interfaces"]=={e["id"]:e["src"]+"→"+e["dst"] for e in doc["edges"] if e["id"].startswith("X")},"ports")
    need(all((HERE/x).is_file() for x in COPY),"missing architecture asset")
    topo=load(c["artifacts"]["conversations"])
    need(topo["hierarchy"]==c["hierarchy"] and topo["kit"]==c["kit"] and topo["edition"]==c["edition"],"topology drift")
    need(not topo["dispatch"] and not topo["installed"] and not topo["live_threads"],"live topology")
    return doc

def card(c):
    lines=["## 母版 "+c["kit"]+" · V"+c["edition"]+" 交接字段","",
           "按涉及的阶段填写。证据给脱敏引用，原文与推断分开。未用的研究项可省略。",""]
    lines.extend("- "+label+"　"+" / ".join(c[k]) for k,label in NAMES.items())
    lines+=["","工作状态分开记录，不能用接单、计划或归档推定完成。",""]
    for key,group in c["states"].items():
        lines.append("- "+key+"　"+" / ".join(group))
    lines+=["","出现停滞或矛盾时，填清触发证据、竞争解释、原始出处和最小判别试验。保留原基线与口径，写明换路依据或暂时未知的部分。","",
        "参见[架构索引](architecture/README.md)及[接口与岗位](architecture/interfaces.md)。"]
    return "\n".join(lines)

def prompt(name,role):
    doc=checked()
    c=doc["contract"]
    need(role in c["platforms"].get(name,[]),"unapproved role")
    positions=[r["id"]+" "+r["name"] for r in doc["roles"] if r["id"] in c["roles"][role]]
    return "\n".join([
        "## 母版 "+c["kit"]+" · 架构 V"+c["edition"]+" · "+role,
        "本职责可对应"+"、".join(positions)+"。按工单只接获派岗位。P8 核权与 P9 发布由宿主另行指定。",
        "沿 E02 回读目标、交付、边界和验收，推断另列。明确先对齐则到 E20 复述等待。恢复从 E27 取最新同任务记录，现行指令优先，历史不授予权限。在途先核原单。",
        "E04 允许并行准备。E06 只卡关联核验，草稿未验不计完成。E22 汇合同版必需项后复测，E07 非作者独审，E15 复核已有许可和真实限制。",
        "研究先核原文和失败记录。R07 或 R08 出现停滞、异常或矛盾，沿 R19–R24 分诊、补查邻域、并行判别、同口径复核与写回。R12 决定续做或归档，R14 对齐含零结果的全部记录。缺证保留未知。",
        "交接按 "+" / ".join(c["binding"])+" 绑定。需要变更或恢复时读 TASK.md 和 architecture/PROTOCOL.md，端口见 architecture/interfaces.md。"])

def export():
    checked()
    return {("architecture/"+k):(HERE/k).read_bytes() for k in COPY}

def index():
    doc=checked()
    c=doc["contract"]
    return dict(kit=c["kit"],edition=c["edition"],nodes=len(doc["nodes"]),edges=len(doc["edges"]),
                artifacts={"kit/architecture/"+k:len(v) for k,v in
                           [(key,(HERE/key).read_bytes()) for key in COPY]},
                external_dispatch=False,auto_publish=False,live=False)
