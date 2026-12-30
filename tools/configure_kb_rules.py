"""Decision handling for the freshly configured project, including later KB installs."""
import re


def configured_kb_rules(text):
    marker = '本项目的用户决定统一按 AGENTS.md 的“项目决定”处理'
    if marker in text:
        return text
    if '## 开工清单' in text and '## 怎么干活' in text:
        pattern = r'(?m)^- [^\n]*?\*\*用户的新决定当场记\*\*[^\n]*$'
        text = re.sub(pattern, '- ' + marker + '。不保存用户原话，关闭或缺少专用入口时不记录。', text)
        text = text.replace('- **查历史**：从任务里挑两三个关键词',
                            '- **查历史**：严格只读时只看获准的现行文档，不运行会留痕的命令。'
                            '仅获准写查询记录和使用次数后，才从任务里挑两三个关键词')
        text = text.replace('（hook 强制）', '（自动拦截须宿主接入并验证，未接入也要遵守）')
    if '## 写接手提示词' in text and '## 换的是另一种智能体' in text:
        replacements = (
            (r'^- \*\*决定给 id\*\*。[^\n]*$',
             '- **决定给 id**。仅列获准交接的决定编号和最小摘要。禁止传递原话，接手时先核现行状态。'),
            (r'^1\. [^\n]*把还没记的用户决定记掉[^\n]*$',
             '1. 只核对已有的项目决定。按 AGENTS.md 的“项目决定”处理，不查会话账补录，不另存用户原话。'),
            (r'^2\. 把查明的事实和根因写成条目[^\n]*$',
             '2. 仅在授权允许时写条目、建索引或保存交接。严格只读时只读获准的现行文档，在原通道回复。'),
            (r'^- 它不受 hook 保护。[^\n]*$',
             '- 未核实宿主接入和拦截结果时，不能假设钩子已生效。仍须遵守 AGENTS.md、禁区和授权范围。')
        )
        for pattern, replacement in replacements:
            text, count = re.subn(pattern, replacement, text, flags=re.M)
            if count != 1:
                raise ValueError('GUIDE_HANDOVER_LAYOUT')
        return text
    if '## 今天的用户决定' in text:
        text, count = re.subn(r'(?m)^<每条一行：决定 id，[^\n]*$',
                              '<仅列可交接的现行决定编号与最小摘要，不传原话。没有就写“无”。>', text)
        if count != 1:
            raise ValueError('GUIDE_HANDOVER_TEMPLATE_LAYOUT')
        return text
    if '\nname: kb\n' not in text or '# 知识库怎么用' not in text:
        return text
    if text.count('## 记决定\n') != 1 or text.count('## 写条目\n') != 1:
        raise ValueError('GUIDE_KB_SKILL_LAYOUT')
    start, end = text.index('## 记决定\n'), text.index('## 写条目\n')
    preserved = [s for s in text[start:end].splitlines()
                 if s.startswith(('- 不是用户定的', '- 智能体自主', '- 有明确授权回执'))]
    if len(preserved) != 3 or start >= end:
        raise ValueError('GUIDE_KB_SKILL_LAYOUT')
    section = '## 记决定\n\n' + marker + '。先查现行项，不录原话或私密内容。关闭、拒记或缺少专用入口时不得另记。'
    text = text[:start] + section + '\n\n' + '\n'.join(preserved) + '\n\n' + text[end:]
    text = text.replace('给全文、出处、关系、用户原话', '核对全文、出处与关系')
    text = text.replace('让对方能按 id 读到原话', '让对方能按 id 核对依据')
    text = text.replace('## 查（两步）', '## 查（两步）\n\n'
                        '严格只读时只核对已获准的现行文档。以下命令可能写查询记录或使用次数，获准后再运行。')
    text, count = re.subn(r'(?m)^上下文压缩前，hook [^\n]*$', '恢复后只读获准的交接和现行决定。不得从会话历史补录。', text)
    if count != 1:
        raise ValueError('GUIDE_KB_RECOVERY_LAYOUT')
    return text
