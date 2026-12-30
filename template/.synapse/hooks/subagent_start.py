"""SubagentStart hook：子智能体启动时，把 AGENTS.md 里的“开工清单”一节加进它的上下文。

为什么要有：子智能体不一定带着项目规则。实测只读搜索类的子智能体（Explore、Plan）什么规则文件都不带；
临时派一个子智能体时，派的人也常常不会把规则写进提示词。没有这一步，它就会不查历史、凭猜测去做。
清单的正文只有 AGENTS.md 那一份，这里现读现取，不另存副本。

  python subagent_start.py           作为 hook 运行，从 stdin 读 hook 的 JSON
  python subagent_start.py --print   只打印清单原文（往不是 宿主 的执行端的任务书里贴时用）

事件不符合宿主协议时，返回 invalid-event 和退出码 2，不提供上下文。
合法事件找不到清单时，正常返回空上下文。
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
HEADING = '开工清单'
MAX_CHARS = 2000


def checklist(root=ROOT):
    """取 AGENTS.md 里“## 开工清单”到下一个二级标题之间的文字；没有这一节返回 ''。"""
    try:
        text = (Path(root) / 'AGENTS.md').read_text(encoding='utf-8-sig')
    except OSError:
        return ''
    m = re.search(r'^##\s*' + HEADING + r'\s*\n(.*?)(?=^##\s|\Z)', text, re.S | re.M)
    if not m:
        return ''
    body = re.sub(r'<!--.*?-->\n?', '', m.group(1), flags=re.S)       # 模块段的标记行不带给子智能体
    return body.strip()[:MAX_CHARS]


def context(root=ROOT):
    body = checklist(root)
    if not body:
        return ''
    return (f'本项目的开工清单（脚本自动带上；项目规则全文在 {Path(root) / "AGENTS.md"}）。你是被派出来的子智能体：动手之前照做，第 1 步跳过。'
            + ('只是找个文件、读一段代码这类和项目历史无关的小事，查一次知识库就够。'
               '`kb.py query` 和 `kb.py show` 不改项目内容（只往生成目录记一行查询日志），只读类的子智能体也照常跑。'
               if (Path(root) / 'knowledge' / 'tools' / 'kb.py').is_file() else '') + '\n\n' + body)


def main():
    for stream in (sys.stdout,sys.stderr):
        try: stream.reconfigure(encoding='utf-8',errors='replace')
        except (AttributeError,ValueError): pass
    if sys.argv[1:] == ['--print']:
        print(checklist())
        return 0
    if sys.argv[1:]:
        return 2
    sys.path.insert(0,str(ROOT/'.synapse'))
    from host_protocol import read_event,emit
    try:
        read_event('agent.start', ROOT)
    except (ValueError, OSError, KeyError, TypeError, RecursionError):
        emit('agent.start', '', 'invalid-event')
        return 2
    emit('agent.start',context())
    return 0


if __name__ == '__main__':
    sys.exit(main())
