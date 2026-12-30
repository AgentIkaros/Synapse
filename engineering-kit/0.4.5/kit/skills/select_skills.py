"""Offline guide lookup for generated projects. No tools are invoked, no state is written."""
from pathlib import Path
import json
import re
import sys
ROOT = Path(__file__).resolve().parent
KIT_VERSION = '0.4.5'
ROLES = {'astra': {'executor', 'planner', 'coordinator', 'reviewer'}, 'agy': {'executor'}, 'deepseek': {'executor'}}
ALL = set.union(*ROLES.values())
EXEC = {'executor'}
LEAD = {'coordinator'}
CARDS = {'handover': ALL - {'reviewer'}, 'dispatch': LEAD, 'kb-read': ALL, 'kb-note': EXEC, 'paper-writing-pipeline': LEAD, 'academic-paper-draft': EXEC}
POINTERS = {'coordinator': (LEAD, 'AGENTS.md'), 'relation-atlas': (EXEC, 'atlas/README.md'), 'order-check': (ALL, 'skills/order_check.py')}
ACCESS = {**CARDS, **{k: v[0] for (k, v) in POINTERS.items()}}
READ_ONLY = {'kb-read', 'order-check'}
ALIASES = {'kb': 'kb-read', 'dispatch-gate': 'dispatch'}
PLAN = '(?:安排|统筹|组织|推进|启动|协调|规划|拆分|设计|制定|运行)'
ORDER = '(?:派发单|任务书|派工单|工单|派工说明)'
CHECK = '(?:查验|核对|校验|检查|验证|核查|审查|审一审|看看)'
KB = '(?:知识库|决定库|决策库|知识条目|既有决[定策]|历史决[定策]|项目库(?:里|中|的)*决[定策])'
R = '(?:该|本|现行|已有|这个|之前|以前|过去|目前|当前|旧版)?(?:的)?(?:项目)?'
CREATE = '(?:撰写|起草|写|改写|修订|修[改回]|完善|重写|补写|润色|拟|草拟|制作|整理|做|生成|编写)'
QUANTITY = '(?:一?[段份篇张章节页个]|好|一版|新的|成|出来)?'
PATTERNS = {'coordinator': '(?:你是|担任|作为|接任|充当)(?:本|该|这个)?(?:项目)?总控|协调各线', 'dispatch': '(?:写|起草|拟定|生成|拟|出具|准备|创建|制作|给我|给他|出)(?:一?[份张个]|新的)?' + ORDER + '|' + ORDER + '(?:草稿|草案|初稿)|(?:派|开)一(?:条|个)(?:执行|工作|子)?线', 'order-check': CHECK + '.{0,10}' + ORDER + '|' + ORDER + '.{0,6}(?:齐全|缺项|字段检查|有没有缺|合规吗)', 'handover': '(?:' + CREATE + '|给|准备|补|更新|出|留)' + QUANTITY + '(?:交接|接手提示词|交班记录)|(?:接手|接续|续办|继续|恢复|接着做)(?:上[一次轮]|之前|这个|原|既有|当前|前一轮|别人).{0,6}(?:任务|项目|工作|进[度展]|交接|事项)|换.{0,5}(?:账号|智能体|会话).{0,4}(?:继续|接手|接着)', 'kb-read': '(?:查|检索|搜索|查询|核对|读|翻|找|回看|回顾|追溯|检查|查看|核查)(?:一下|看|阅|找|翻|查|一查|下|一遍)?' + R + KB + '|(?:从|在|去|到|打开)' + R + KB + '.{0,8}(?:查|搜|核对|找|读|检索)|' + CHECK + '.{1,10}和' + R + KB, 'kb-note': '(?:记录|记下|登记|保存|更正|写入|补录|更新|新增)(?:这[条个次项]|该|本|新|现行|今天的)?(?:项目)?(?:决[定策]|知识条目)|(?:写成|存为|归入|录入|整理成|(?:记录|记|补|追加|写|保存|加|补充|更新|登记|收录)(?:到|入|进|至))(?:一条|新)?' + R + KB, 'paper-writing-pipeline': PLAN + '.{0,8}(?:论文写作|论文分工|整篇论文|论文立项|论文流水线)|论文.{0,15}(?:分工|分给|分节安排|分配|统筹)|整理成论文|按论文流水线|开始写论文', 'academic-paper-draft': CREATE + QUANTITY + '(?:这篇|这份|这段|中文|英文|学术|这部分)?(?:学术)?论文(?!模板|格式|题目列表|排版|写作流程|流水线|分工)|(?:逐条|逐项)(?:回应|回答|回复)审稿意见|(?:撰写|起草|写|修订|修改).{1,10}(?:论文章节|论文正文)', 'relation-atlas': '(?:画|绘制|生成|做|输出|制作|渲染|展示|可视化).{0,14}(?:星图|关系图|关系网络|关系谱系)|(?:学者|文献|人物|概念|项目|问题)关系.{0,4}可视化'}
QUOTED = re.compile('“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|「[^」]*$|\\x60[^\\x60]*\\x60')
NEG = re.compile('不用|不必|不要|无需|不需要|不允许|禁止|暂不|不准|不能|并非|不是|请勿|切勿|只问|别(?!人)|不(?:再|想|去)?(?=写|读|做|生成|查|画|记|派|出)')
MENTION = re.compile('解释|能否|能不能|可不可以|是否能|是否需要|会不会|能.*吗[?？]?$|是什么|什么意思|举例|提到|示例|复述|文案|改错字|里的错字|只问|如何|为什么|怎么(?:样|做|写|用)|讲解|描述一下')
HOLD = re.compile('先对齐|先复述|等我确认|等待确认|暂缓执行|暂不执行|停止执行|只对齐|等我批准|先别动')
READ = re.compile('只读|(?:只|仅)(?:做)?(?:看|检查|校验|核对|审计|评审|分析|验证|查询|调研|解释)|不改动|不修改|不写入|禁止写入|不要改|先不改|别落盘')
NON_ATLAS = re.compile('派工|调用链|任务依赖|进度|看板|架构图|前后端依赖|服务依赖')
VETO = {'交接': ['handover'], '知识库': ['kb-read', 'kb-note'], '派工': ['dispatch'], '画图': ['relation-atlas'], '写论文': ['academic-paper-draft', 'paper-writing-pipeline']}

def export(role):
    names = ['select_skills.py', 'order_check.py', 'INDEX.md', 'USAGE.md', 'examples/lookup.json']
    names += ['cards/' + slug + '/SKILL.md' for (slug, allowed) in CARDS.items() if role in allowed]
    files = {'skills/' + n: (ROOT / n).read_bytes() for n in names}
    files['skills/examples/order.json'] = (ROOT / 'ci' / 'order.json').read_bytes()
    return files

def read_json(path):

    def no_duplicates(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError('duplicate key')
        return dict(pairs)
    return json.loads(path.read_text('utf-8-sig'), object_pairs_hook=no_duplicates)

def profile():
    meta = read_json(ROOT.parent / 'profile.json')
    modules = read_json(ROOT.parent / 'modules.json')
    if meta['kit_version'] != KIT_VERSION or meta['transport'] != 'offline' or meta['prompt_role'] not in ROLES[meta['id']] or any((meta[k] is not False for k in ('live_verified', 'tools_parallel_default', 'native_binding'))) or (modules['version'] != KIT_VERSION) or (modules['entry'] != 'offline') or (modules['modules']['skill_guidance'] != 'skills/INDEX.md') or any((modules[k] is not False for k in ('install_hooks', 'auto_publish', 'external_dispatch'))):
        raise ValueError('not a supported offline profile')
    return (meta['id'], meta['prompt_role'])

def normalize(names):
    if not isinstance(names, list) or len(names) > 32 or any((not isinstance(k, str) or not re.fullmatch('[a-z][a-z0-9-]{0,63}', k) for k in names)):
        raise ValueError('invalid names')
    return list(dict.fromkeys((ALIASES.get(k, k) for k in names)))

def proposals(text):
    (found, negative) = ([], set())
    text = re.sub('(不|别|勿|不要|不用|无需|不必)再', '\\1', text)
    for phrase in re.split('[，。！？\\n；;,!?]|但(?:是)?|改为|而是|然后|接着|再(?=写|查|做|画|整理|起草|核对)', text):
        hits = [(m.end(), k) for (k, p) in PATTERNS.items() if (m := re.search(p, phrase))]
        hits.sort()
        if re.search('(?:给我|让我)看看' + ORDER + '草[稿案]', phrase):
            hits = [(pos, k) for (pos, k) in hits if k != 'order-check']
        if NON_ATLAS.search(phrase):
            hits = [(pos, k) for (pos, k) in hits if k != 'relation-atlas']
        if NEG.search(phrase):
            if re.search('(?:别|勿|不要|不必|不)用|(?:禁用|跳过|不要启用)', phrase):
                for (topic, keys) in VETO.items():
                    if topic in phrase:
                        negative.update(keys)
            negative.update((k for (pos, k) in hits))
            continue
        if MENTION.search(phrase):
            continue
        for (pos, k) in hits:
            if k not in found:
                found.append(k)
    return (found, negative)

def lookup(request):
    (host, role) = profile()
    if not isinstance(request, dict) or set(request) - {'text', 'named', 'excluded', 'read_only'} or (not isinstance(request.get('text'), str)) or (not 1 <= len(request['text'].strip()) <= 4096) or (type(request.get('read_only', False)) is not bool):
        raise ValueError('expected a scoped task, not a role or permission override')
    text = QUOTED.sub(' ', request['text'])
    requested = normalize(request.get('named', []))
    excluded = set(normalize(request.get('excluded', [])))
    (guesses, veto) = proposals(text)
    scope = re.sub('(?:不要|不|别)(?:修改|改动|改)(?:代码|源码|生产配置|线上配置)', '', text)
    ro = request.get('read_only', False) or bool(READ.search(scope))
    held = bool(HOLD.search(text))
    (selected, payload, blocked) = ([], [], [])
    for key in requested if 'named' in request else guesses:
        reason = 'hold' if held else 'unknown' if key not in ACCESS else 'excluded' if key in excluded or key in veto else 'role' if role not in ACCESS[key] else 'read-only' if ro and key not in READ_ONLY else None
        if reason:
            blocked.append({'reason': reason, 'name': key if key in ACCESS else None})
            continue
        selected.append(key)
        if 'named' not in request:
            continue
        if key in POINTERS:
            payload.append({'name': key, 'reference': POINTERS[key][1]})
        else:
            source = ROOT / 'cards' / key / 'SKILL.md'
            raw = source.read_text('utf-8-sig')
            if not raw.startswith('---\nname: ' + key + '\ndescription: ') or '\n---\n' not in raw:
                raise ValueError('card mismatch')
            payload.append({'name': key, 'guide': raw.split('\n---\n', 1)[1].strip()})
    return dict(version=KIT_VERSION, host=host, role=role, selected=selected, payload=payload, selection='named' if 'named' in request else 'suggestion', automatic_injection=False, opened=[v['name'] for v in payload if 'guide' in v], blocked=blocked, held=held, read_only=ro, grants_authority=False, dispatch=False, executed=False)
if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError('one local request expected')
        print(json.dumps(lookup(read_json(Path(sys.argv[1]))), ensure_ascii=False, separators=(',', ':')))
    except (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError):
        print('{"error":"invalid request, card or generated project","executed":false,"grants_authority":false}')
        sys.exit(2)
