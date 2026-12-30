"""Adapt the standard entries before the module manager records installed bytes."""
from pathlib import Path
from runpy import run_path
import re,json,sys

BASE=Path(__file__).resolve().parent
VERSION='0.4.5'
def source(p):return p.read_text(encoding='utf-8-sig')
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('unsupported entry: '+a[:42])
    return s.replace(a,b,1)
def inbox(s):
    s=once(s,'def cmd_send(box, a):',source(BASE/'parent_send.py')+'\n\ndef cmd_send(box, a):')
    s=once(s,"'send': cmd_send","'send': parent_send")
    s=once(s,"'ask': cmd_ask, 'answer': cmd_answer","'ask': local_pending_only, 'answer': local_pending_only")
    s=once(s,'        if not suppress and target.exists() and target.stat().st_size > ROTATE_BYTES:',
        """        if not suppress and repeated_parent_notice(box,item):
            print('同一缺件已报直属上级。')
            return 0
        if not suppress and target.exists() and target.stat().st_size > ROTATE_BYTES:""")
    s=once(s,'    if not suppress:\n        pending_note(box, item)','    # No child notice may open or close an owner decision.')
    s=once(s,'msgs = [m for m in all_messages(box) if str(m.get(', 'msgs = [m for m in all_messages(box) if not m.get("to") and str(m.get(')
    s=s.replace('NEED_DECISION 时写推荐项，进待决清单','给直属上级的建议，不进机主待决清单')
    s=s.replace('只送给这个 consumer（独立会话之间互发）；缺省送给所有等待者','仅限本项目 coordinator')
    s=s.replace('把要问用户的事记进待决清单（同 key 不重复）','本入口不办理审批')
    return re.sub(r'(?m)^  - NEED_DECISION 自动.*$', '  - 旧状态 NEED_DECISION 只记作给直属上级的 BLOCKED。',s)
def dispatch(s):
    s=once(s,'def check(root, text, line=None):',source(BASE/'fields.py')+'\n\ndef check(root, text, line=None):')
    s=once(s,'    ws = write_set(text)',r'''    ws = write_set(text)
    reads=[]
    if re.search(r'(可读输入|冻结输入|可写产物)\s*[：:]',text):
        try:
            reads,declared=access_sets(text)
            if set(ws)-set(declared):raise ValueError()
            ws=declared
        except ValueError:
            errors.append('[inputs] 只读与写入冲突、冻结件未在输入中列出或路径无效。仅回直属上级核对。')''')
    s=once(s,"        if name == line:\n            continue","""        if any(overlaps(a,b) for a in ws for b in other.get('inputs',[])) or any(
                overlaps(a,b) for a in reads for b in other.get('write_set',[])):
            errors.append('[inputs] 与在途输入或产物冲突。先向直属上级核对任务版本。')
        if name == line:
            continue""")
    s=once(s,"return {'write_set': ws, 'line': name,", "return {'write_set': ws, 'inputs': reads, 'line': name,")
    s=once(s,"reg[line] = {'write_set': res['write_set'],", "reg[line] = {'write_set': res['write_set'], 'inputs': res.get('inputs',[]),")
    s=s.replace("if '写入集' not in text and not CUT_RE.search(text)", "if not any(x in text for x in ('写入集','可写产物','冻结输入','可读输入')) and not CUT_RE.search(text)")
    s=s.replace("if res['line'] and res['write_set'] and not res['errors']:", "if res['line'] and (res['write_set'] or res.get('inputs')) and not res['errors']:")
    return s
def rules(s):
    # Keep the host's approval gates and stop rules. Resolve inherited "ask" language to one parent.
    s=s.replace('转告用户','报直属上级').replace('告诉用户','报直属上级')
    s=s.replace('等用户确认后再动手或派活','沿原派单路径等到用户确认后再动手或派活')
    s=s.replace('任务书没写回报方式就运行','只读时直接回原派单通道。仅获准落盘通知且直属上级为本项目总控时才运行')
    s=s.replace('**结果写文件，消息只给要点和路径**','只读任务在原回执交结果。**获准写入的产物才写指定文件**')
    s=s.replace('索引随时可丢弃并运行','在获准重建索引时运行')
    s=s.replace('按 skill `handover` 写交接和接手提示词','在有写入授权时按 skill `handover` 写交接和接手提示词，只读时直接在原派单通道交接')
    s=s.replace('线做完了运行 `dispatch_check.py close','仅获准维护在途记录时，线做完了运行 `dispatch_check.py close')
    for phrase in ('回报前运行','有时间点的事登记到待办表','完工前：查明的新事实','**查明的事实、根因、做法写成条目**','**用户的新决定当场记**','**智能体自主决策**','用户的新决定当场'):
        s=s.replace('- '+phrase,'- 仅在明确获准相应写入时，'+phrase)
    s=re.sub(r'(?m)^- \*\*查不到就问，不猜\*\*.*$', '- **查不到不猜**。换关键词核对。仍缺资料只报直属上级，继续可独立验证的部分。',s)
    s=re.sub(r'(?m)^- .NEED_DECISION. 要写.*$', '- 缺件只报直属上级，写明单一输入、用途与受影响的检查。',s)
    s=re.sub(r'(?m)^2\. \*\*要问用户的事一律进清单.*$', '2. 先复用现有许可。确需新的审批，按原链路汇总给指定对人总控。',s)
    s=re.sub(r'(?m)^- 用户回答的是待决清单里的一项.*$', '- 有明确授权回执时交直属上级核对，不能自行关闭审批。',s)
    for a,b in (
        ('查不到就问','查不到只报直属上级'),('问用户或总协调','只报直属上级'),('真正的取舍再问用户','真正的取舍只报直属上级'),
        ('问用户或派活的人','只报直属上级'),('需要用户决定时','需上级决定时'),('要用户决定时','需上级决定时'),
        ('仍然要问','仍只报直属上级'),('再问用户','再报直属上级'),('先问用户','先报直属上级'),('并问用户','并报直属上级'),
        ('问用户','交直属上级核对'),('停下来问','仅挂相关步骤并报直属上级'),('DONE|BLOCKED|NEED_DECISION|FAILED','DONE|BLOCKED|FAILED'),
        ('要用户定的加','向上级提建议加'),('线名和写入集写了没有','直属上级、可读输入、冻结输入、写入集是否分列'),
        ('写入集：<文件或目录，用顿号分隔>','写入集：<唯一可写产物，用顿号分隔>')):
        s=s.replace(a,b)
    return s

def role_text(rel,s):
    if rel.endswith('/handover/template-prompt.md'):
        s=s.replace('先读，按顺序：','直属上级：原派单人。先查同任务、同版本、角色和在途回执，不重复派发。核当前有效权限和唯一写入人，旧交接不授予权限。\n可读输入、冻结件、可写产物分别核对。未收到只挂相关步骤，继续可独立核验的部分。\n\n先读获准的项目入口，按顺序：')
        s=s.replace('用几行告诉我','只向直属上级回报')
        s=re.sub(r'(?ms)^常用命令.*\Z','严格只读时只用无写入的方法，在原回执通道交直属上级，不写文件、不提交、不另发通知。漏列单件只向上级申请补列或提供获准最小快照。新权限沿既有审批渠道办理。\n',s)
    if rel.endswith('/handover/SKILL.md'):
        s=s.replace('用户把这段提示词贴给新会话就能开工。','恢复时先查直属上级、任务版本、在途动作和未验结果。复用原线，未核前不重复派发。')
        s=s.replace('工具都是命令行脚本，哪种智能体都能调。把常用的几条写进接手提示词。','只交当前职责所需且已获准的入口，严格只读时禁用会落盘的命令。')
    if rel.endswith('/coordinator/SKILL.md'):
        s=s.replace('和用户讨论','向直属上级对齐要求').replace('默认自己通过获授权的工具直接做','只在本轮协调职责内核对，不接管实施')
        s=s.replace('默认用当前获授权的工具完成','默认用获授权的工具编排和验收')
        s=re.sub(r'(?m)^- 对用户：.*$', '- 总协调不自动获得对人身份。只有明确指定的对人总控才向机主汇总必要决定及已核结果，其他线只向直属上级回报。',s)
        s=re.sub(r'(?m)^- 任务书怎么写见.*$', '- 见 dispatch。分列直属上级、可读输入、冻结输入、写入集。只读时在原回执报结论、依据、未验项。写文件、提交和落盘通知各核相应权限。',s)
        s=re.sub(r'(?ms)^## 结果怎么回到你这里.*?(?=^## 能替用户批什么)', '''## 回报和待决事项

每件事沿原派单路径只报一次。只读时直接回原派单人，不写文件、不提交、不操作收件箱。待验证的依赖注明版本与复查条件，先做独立工作。先核同版证据，不能凭接单算完成。

只有获准落盘通知且直属上级为项目总控时，才用 ops/inbox.py send。只向 coordinator 投递。去重键区分任务、轮次、版本、线与问题，先核在途。其他层级沿原会话直接回上级。收件箱不能代办审批。

对缺项先查既有许可，单件可补列或提供最小获准快照。需要新授权时沿原链路汇总唯一必要动作，由指定对人总控提交。平台限制照常执行。

''',s)
        s=re.sub(r'(?m)^拿不准就问。.*$', '权限不明只挂该步并报直属上级。普通事项不发机主待决单。',s)
        s=s.replace('4. 挂上收件箱（见下）。','4. 有权接收时按需查本项目收件箱。')
    if rel.endswith('/dispatch/SKILL.md'):
        start=re.search(r'(?m)^(开工：先读 [^\r\n]*?/AGENTS\.md)',s)
        if not start:raise ValueError('缺少本项目开工入口')
        s=s.replace('产出：结果写到哪个文件（给完整路径）；消息里只回要点和路径。','产出：只读时回原派单通道。允许写入时给具体产物路径和唯一写入人。')
        s=re.sub(r'(?ms)^## 每份任务书固定带的三句.*?(?=^## 对方开工时手里有什么)', '''## 可直接复制的开工与回报段

直属上级：原派单人
可读输入：无
冻结输入：无
写入集：只读
开工：按项目 AGENTS.md 核本轮目标、现行决定与在途。禁区不读、不列、不搜、不改。严格只读时只用无写入入口。
产出：在原回执交结论、依据和未验项。查过未命中如实说明。只读不落盘、不提交、不另发通知。
缺件：同项目获准且已列的必要件直接读。漏列只报直属上级补一件或给最小获准快照，继续其余验证。

派出前填真实范围。需要写入时更换写入集并指定唯一写入人。文件、提交、通知逐项核权。

''',s)
        s=once(s,'开工：按项目 AGENTS.md',start[1]+'，再')
        s=re.sub(r'(?ms)^## 回报怎么约定.*?(?=^## 回来以后)', '''## 回报怎么约定

只回直属上级。沿原派单通道报本轮版本、结果和依据，接手与交付分开。已收到回执不再补一份通知。脚本只在已获准通知且直属上级为项目总控时使用本地收件箱。

''',s)
        s=re.sub(r'(?ms)^## 样例\n.*\Z','''## 只读例子

线名：check-a
直属上级：project-lead
目标：核验合成输入记录数
可读输入：demo/table.csv
冻结输入：demo/table.csv
写入集：只读
完成标准：给出输入版本、核对口径、行数和未验项
回报：只在原回执回复直属上级。缺件只挂核验，保留已完成的检查。
''',s)
    return s

def module_entry(rel,new):
    rel=Path(rel).as_posix()
    if rel=='ops/inbox.py':s=inbox(new.decode('utf-8-sig').replace('\r\n','\n'))
    elif rel=='ops/dispatch_check.py':s=dispatch(new.decode('utf-8-sig').replace('\r\n','\n'))
    elif rel in {'knowledge/tools/search.py','.synapse/skills/handover/template-prompt.md'} or (rel.startswith('.synapse/skills/') and rel.endswith('/SKILL.md')):
        s=rules(new.decode('utf-8-sig').replace('\r\n','\n'))
        if rel.endswith('SKILL.md'):
            s=s.replace('用户说了新决定，当场记','仅在获准写入时把用户的新决定当场记下').replace('1. 把还没记的用户决定记掉','1. 仅在明确获准写入时，把还没记的用户决定记掉')
            s=re.sub(r'(?ms)^3\. \*\*照 .turn. 的输出写回复\*\*.*?^4\. \*\*用户答了就关\*\*[^\n]*',
                      '3. 只把已核实的实质进展和确需新授权的事项交指定对人总控。审批结果由原系统独立核实。',s)
            s=s.rstrip()+'\n\n执行或审核只回直属上级。只读任务不落盘，改走原回执。新增授权由指定对人总控按原权限核实。\n'
        s=role_text(rel,s)
    else:return new
    if rel.endswith('.py'):compile(s,rel,'exec')
    return s.encode()
