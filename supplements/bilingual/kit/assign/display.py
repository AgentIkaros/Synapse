"""User-facing labels only. Machine identifiers stay in the original contracts."""


def render(packet, original):
    role = packet['role']
    post = packet['binding']['post']
    person, order = ROLES[role]
    _, body = original.split('\n', 1)
    body = body.replace('\n## 本轮工单 ', '\n## 本轮工单 / Work Order · ', 1)
    body = body.replace('\n独立来源复核人 ', '\n独立来源审查人 / Independent Source Reviewer · ', 1)
    lines = [
        f'# Synapse 0.4.5 · {order}',
        '',
        f'- 岗位 / Post · {post} {POSTS[post]}',
        f'- 工单角色 / Packet role · {person} ({role})',
        '- 动作 / Actions · ' + ' · '.join(ACTIONS[k] for k in packet['requires']),
    ]
    if packet['tools']:
        lines.append('- 工具 / Tools · ' + ' · '.join(TOOLS[k] for k in packet['tools']))
    return '\n'.join(lines) + '\n' + body


def previous(assets, original):
    """Reconstruct the previous 0.4.5 presentation from trusted kit inputs only."""
    files = dict(assets)
    for name in assets:
        for current, prior in PRIOR_LABELS.get(name, ()):
            files[name] = files[name].replace(current.encode(), prior.encode())
            if name.startswith('skills/cards/'):
                heading = '\n### ' + name.split('/')[2] + '\n'
                original = original.replace(heading + current + '\n', heading + prior + '\n')
    return files, original


POSTS = {'P0': '项目总控 / Project Lead',
 'P1': '系统架构师 / Systems Architect',
 'P2': '视觉与交互设计师 / Visual and Interaction Designer',
 'P3': '前端工程师 / Frontend Engineer',
 'P4': '后端工程师 / Backend Engineer',
 'P5': '集成工程师 / Integration Engineer',
 'P6': '测试工程师 / Test Engineer',
 'P7': '独立审查人 / Independent Reviewer',
 'P8': '授权核对员 / Authorization Reviewer',
 'P9': '发布协调员 / Release Coordinator'}

ROLES = {'coordinator': ('协调人 / Coordinator', '协调工单 / Coordination'),
 'planner': ('规划人 / Planner', '规划工单 / Planning'),
 'executor': ('执行人 / Task Assignee', '执行工单 / Execution'),
 'reviewer': ('独立审查人 / Independent Reviewer', '独立审查工单 / Independent Review')}

ACTIONS = {'read': '查阅决策 / Decision Lookup',
 'note': '记录决策 / Decision Logging',
 'transfer': '任务交接与恢复 / Task Handoff and Recovery',
 'split': '分工与拟单 / Task Breakdown and Assignment Planning',
 'fields': '工单字段检查 / Work Order Field Check',
 'plan-paper': '论文分工 / Manuscript Planning',
 'paper': '论文起草 / Manuscript Drafting',
 'design': '接口设计 / Interface Design',
 'monitor': '实验监测 / Experiment Monitoring',
 'verify': '独立复核 / Independent Verification',
 'protocol': '研究方案核对 / Research Protocol Check',
 'plain': '常规任务 / General Task'}

TOOLS = {'method': '工作协议 / Workflow Protocol',
 'interfaces': '接口表 / Interface Reference',
 'order-check': '工单检查器 / Work Order Validator'}

COMMANDS = {'nodes': ('列出节点 / List workflow nodes', '查看可选岗位、必选动作和选项。 Show posts, required actions and options.'),
 'lint': ('批量检查工单 / Validate a batch of work orders', '检查字段和写入冲突。 Check fields and conflicting writes.'),
 'prepare': ('准备工单 / Prepare a work order',
             '写入新的本地目录，不派发。 Create a new local folder without dispatching work.'),
 'readback': ('读回核验 / Verify a saved work order',
              '核对工单及随单材料，不代表已接手。 Check the order and its files without acknowledging acceptance.'),
 'issue': ('问题分流 / Triage an issue',
           '判断处理路径，可选本地记录，不发送。 Classify an issue and optionally record it locally. Nothing is sent.'),
 'review-plan': ('生成来源审查表 / Create a source review form',
                 '输出待填写的逐项审查表。 Generate a blank form for the reviewer.'),
 'gate': ('校验审查记录 / Validate a review record',
          '检查记录及可计算条件，不批准发布。 Check the record against automated rules without authorizing release.')}

PRIOR_LABELS = {'architecture/interfaces.md': [('| P0 项目总控 / Project Lead |', '| P0 项目总控 |'),
                                ('| P1 系统架构师 / Systems Architect |', '| P1 架构与领域 |'),
                                ('| P2 视觉与交互设计师 / Visual and Interaction Designer |', '| P2 美术与交互 |'),
                                ('| P3 前端工程师 / Frontend Engineer |', '| P3 前端 |'),
                                ('| P4 后端工程师 / Backend Engineer |', '| P4 后端 |'),
                                ('| P5 集成工程师 / Integration Engineer |', '| P5 集成 |'),
                                ('| P6 测试工程师 / Test Engineer |', '| P6 测试 |'),
                                ('| P7 独立审查人 / Independent Reviewer |', '| P7 独立审核 |'),
                                ('| P8 授权核对员 / Authorization Reviewer |', '| P8 授权核对 |'),
                                ('| P9 发布协调员 / Release Coordinator |', '| P9 发布 |')],
 'skills/cards/kb-read/SKILL.md': [('查阅决策 / Decision Lookup', '查证已有结论')],
 'skills/cards/kb-note/SKILL.md': [('记录决策 / Decision Logging', '整理一条记录')],
 'skills/cards/handover/SKILL.md': [('任务交接与恢复 / Task Handoff and Recovery', '恢复已有任务')],
 'skills/cards/dispatch/SKILL.md': [('分工与拟单 / Task Breakdown and Assignment Planning', '分解可并行的工作')],
 'skills/cards/paper-writing-pipeline/SKILL.md': [('论文分工 / Manuscript Planning', '规划论文分工')],
 'skills/cards/academic-paper-draft/SKILL.md': [('论文起草 / Manuscript Drafting', '起草论文段落')],
 'SOURCE_REVIEW.md': [('# 独立来源审查清单 / Independent Source Review Checklist', '# 独立来源审查清单'),
                      ('非作者担任独立来源审查人（Independent Source Reviewer）', '独立的非作者审查人'),
                      ('独立来源审查人身份', '审查者身份'),
                      ('指定独立来源审查人并', '指定审查者并')]}
