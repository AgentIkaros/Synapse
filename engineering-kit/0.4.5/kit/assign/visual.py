"""Render extra job labels on the bundled workflow SVG. All connections and coordinates are immutable."""
from pathlib import Path
import json,html,re,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from assign.engine import contract
def build():
    spec,nodes,roles=contract()
    mapping=spec['nodes']
    outputs={}
    for family,base,name in [('E','01-collaboration','01-work'),('R','02-research','02-study')]:
        svg=(HERE.parent/'architecture'/(base+'.svg')).read_text("utf8")
        for k,b in mapping.items():
            if k[0]!=family:continue
            anchor=r'(<g data-node="'+k+r'"[^>]*>.*?<text [^>]*>)'+k+r'</text>'
            def replace(m):
                head=m[1].replace('font-size="25"','font-size="22"')
                return head+k+' · '+html.escape(b['tag'])+'</text>'
            svg,count=re.subn(anchor,replace,svg,count=1,flags=re.S)
            if count!=1:raise ValueError(k)
        title = "Synapse v0.4.5 · " + ("协作工单图" if family == "E" else "科研工单图")
        svg, count = re.subn(r'(<title id="chart-title">)[^<]+</title>', r'\g<1>' + title + '</title>', svg, count=1)
        if count != 1: raise ValueError("missing workflow title")
        markup='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>'+title+'</title><style>body{margin:0}svg{display:block;width:100%;height:auto}</style></head><body>'+svg+'</body></html>'
        outputs[name+'.html']=markup
    credit_path=HERE.parent/'architecture'/'credit.json'
    by=json.loads(credit_path.read_text("utf-8-sig"))["by"] if credit_path.is_file() else "AgentIkaros"
    lines=['# 节点工单索引','','Synapse v0.4.5 · '+by+'。节点旁的短标签说明用途。开放步骤仅为准备本轮材料，主机授权和独审另行核实。下表与两张图均由 bindings.json 生成。','',
           '| 节点与工作 | 可用岗位 | 必需操作 | 可选操作 |','|---|---|---|---|']
    for k,b in mapping.items():
        lines.append('| '+' | '.join([k+' '+nodes[k]['title'],'、'.join(b['posts']) or '不派单',b['required'] or b['tag'],'、'.join(b['options']) or '无'])+' |')
    lines+=['','## 对应指引','','| 操作 | 技能 | 工具或参考 | 何时使用 |','|---|---|---|---|']
    for k,b in spec['actions'].items():
        lines.append('| '+' | '.join([k,'、'.join(b['skills']) or '无','、'.join(b['tools']) or '无',b['when']])+' |')
    lines+=['','缺少本步能力时只回缺项，由原总控核实可用宿主或拆出不依赖该项的工单。不得降级成整套技能。无技能的任务仍遵守原项目规则。']
    outputs['steps.md']='\n'.join(lines)+'\n'
    return outputs
if __name__=='__main__':
    for name,data in build().items():
        with (HERE/name).open('x',encoding='utf8',newline='\n') as f:f.write(data)
