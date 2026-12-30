# synapse-neutral-sync-tests/2
"""冒烟自测：在临时目录里按模板生成一个项目，把整套流程走一遍，不碰任何真实项目。

  python smoke.py [--python <python.exe>] [--target <刚生成的真实项目根>] [--keep]

临时项目里跑的（会写文件，跑完整个临时目录删掉）：
  知识库：空库构建 → 新建一条条目 → 校验 → 构建 → 查到 → 取全文 → 记一条决定 → 查到 → 现行一览里有
  收件箱：发一条要处理的通知 → 未读提示 → 等待命令取到
  待办：登记一条已到期的 → 到期提示
  守卫：手改生成物被拒、递归删除被拒、正常读文件放行
  hook：会话开始注入状态、改条目后校验、用户说话自动注入加去重、压缩前留会话账
  扫描：代码扫描、空间盘点、仓库地图，重建后索引里有代码文件
--target 只核对本版刚生成的工程结构、许可、事件及处理器，不运行目标脚本或重建目标索引。
临时项目不建版本库，不执行真实提交；Git 状态只读，提交流程使用内存替身。
每一步打印 通过 / 失败；有失败退出码 1。
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import re
import runpy
from unittest.mock import patch

sys.dont_write_bytecode = True                          # 不往模板目录里写 __pycache__
os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')   # 下面起的子进程也一样
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scaffold  # noqa: E402
import sync_instance  # noqa: E402

RESULTS = []


def temporary_parent():
    """Use a separate temporary workspace, outside the template and existing repositories."""
    base = Path(tempfile.gettempdir()).resolve(strict=True)
    if base.is_relative_to(HERE.parent):
        raise ValueError('choose a temporary directory outside the template')
    for ancestor in (base, *base.parents):
        try:
            (ancestor / '.git').lstat()
        except FileNotFoundError:
            continue
        raise ValueError('choose a temporary directory outside Git working trees')
    return base


def isolated_env(tmp):
    # Avoid inherited private_dir overrides, host identities and Git redirection.
    env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR', 'COMSPEC', 'PATHEXT', 'PATH',
                                      'LANG', 'LC_ALL') if k in os.environ}
    env.update({k: str(tmp) for k in ('TEMP', 'TMP', 'TMPDIR', 'HOME', 'USERPROFILE', 'XDG_CONFIG_HOME')})
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE='1')
    return env


def cache_litter(base):
    """base 下面的 __pycache__ 目录和 .pyc 文件（相对路径）。模板正本和刚生成的项目里都不该有。"""
    base = Path(base)
    return sorted(p.relative_to(base).as_posix() for p in base.rglob('*') if p.name == '__pycache__' or p.suffix == '.pyc')


def step(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    line = ('通过  ' if ok else '失败  ') + name + (f'  ｜{detail}' if detail and not ok else '')
    sys.stdout.write(line + '\n')


def run(py, root, script, *args, stdin=None, timeout=120):
    p = subprocess.run([py, '-I', '-B', '-X', 'utf8', str(Path(root) / script), *args], input=stdin.encode('utf-8') if stdin is not None else None,
                       capture_output=True, timeout=timeout, cwd=str(root))
    return p.returncode, p.stdout.decode('utf-8', 'replace'), p.stderr.decode('utf-8', 'replace')


def hook(py, root, script, payload, *args):
    filename=Path(script).name
    event={'guard.py':'tool.before','entry_check.py':'tool.after',
           'session_start.py':'session.start','precompact.py':'session.compact',
           'subagent_start.py':'agent.start','kb.py':'user.prompt'}.get(filename)
    if filename=='precompact.py':
        payload=dict(payload,capture_authorized=True,scan_authorized=False)
    return run(py,root,script,*args,stdin=json.dumps(host_event(root,payload,event),ensure_ascii=False))



def host_event(root, payload, event=None):
    """Serialize only the neutral event protocol; test data is not a host format."""
    payload=dict(payload)
    name=payload.pop('name',None)
    tool_input=payload.pop('input',{})
    chosen=event or payload.pop('event',None) or ('tool.before' if name else 'session.start')
    payload.pop('event',None)
    output={'schema':'synapse-host-event/1','event':chosen,'project_root':str(root),
            'source':'trusted-host','payload':payload}
    if name is not None:output['tool']={'name':name,'input':tool_input}
    return output


def denied(rc, out):
    if rc != 2:
        return False
    response = json.loads(out)
    return (response.get('decision') == 'deny' and response.get('reason')
            and response['reason'] != 'invalid event or unavailable guard configuration')


def smoke_temp(py, keep=False):
    tmp = Path(tempfile.mkdtemp(dir=temporary_parent(), prefix='tpl-smoke-'))
    root = tmp / 'demo'
    try:
        info = scaffold.scaffold('冒烟测试项目', root, slug='smoke', python=py, git=False, group='coordinator', modules=['codeindex', 'checks', 'kbviz'])
        step('按模板生成项目（薄核心 + coordinator 组 + 代码索引、统一测试、图谱页），占位全部替换',
             info['created'] >= 10 and not info['unfilled_placeholders'] and (root / 'knowledge' / 'tools' / 'kb.py').is_file()
             and (root / 'ops' / 'dispatch_check.py').is_file() and (root / 'knowledge' / 'tools' / 'code_scan.py').is_file(),
             str(info['unfilled_placeholders']) + str(info.get('modules')))
        step('测试文件留在模板里，不进项目', not list(root.rglob('test_*.py')), str(list(root.rglob('test_*.py'))[:3]))
        step('临时工程不建仓，保留 .gitignore', not (root / '.git').exists()
             and (root / '.gitignore').is_file(), info.get('git', ''))
        conf = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('project.json 填了项目名、路径、python', conf['name'] == '冒烟测试项目' and Path(conf['root']) == root.resolve() and conf['python'])
        litter = cache_litter(root)
        step('生成的项目里没有带过来的缓存文件（__pycache__、.pyc）', not litter, str(litter[:5]))
        kb = 'knowledge/tools/kb.py'

        rc, out, err = run(py, root, '.synapse/hooks/subagent_start.py', '--print')
        agents_md = (root / 'AGENTS.md').read_text(encoding='utf-8')
        step('规则里有开工清单（查待办、查历史、读在途、不猜、写依据）',
             rc == 0 and '## 开工清单' in agents_md and all(w in out for w in ('tasks.py due', 'kb.py query', 'kb.py show', 'kb.py paths', '未命中', '依据')), out + err)
        rc, out, err = hook(py, root, '.synapse/hooks/subagent_start.py', {'event': 'agent.start', 'agent_type': 'Explore', 'agent_id': 'a-smoke', 'cwd': str(root)})
        try:
            extra = json.loads(out)
        except (ValueError, KeyError):
            extra = {}
        registered = 'subagent_start.py' in json.dumps(json.loads((root / '.synapse' / 'host.json').read_text(encoding='utf-8'))['events'].get('agent.start', []))
        step('hook：子智能体启动时带上开工清单', rc == 0 and registered and extra.get('schema') == 'synapse-host-result/1' and extra.get('event') == 'agent.start' and 'kb.py query' in extra.get('context', ''), out + err)
        rc, out, err = run(py, root, '.synapse/hooks/subagent_start.py', stdin='{}')
        step('hook：拒绝无绑定的启动事件', rc == 2 and json.loads(out) ==
             {'schema': 'synapse-host-result/1', 'event': 'agent.start', 'status': 'invalid-event', 'context': ''}, out + err)
        brief = (root / '.synapse' / 'skills' / 'dispatch' / 'SKILL.md').read_text(encoding='utf-8')
        step('任务书固定句里有“开工”一句，指到本项目的 AGENTS.md', '开工：先读 ' + root.resolve().as_posix() + '/AGENTS.md' in brief and '依据' in brief, '')
        back = [p.relative_to(root).as_posix() for p in root.rglob('*.md') if any('\\' in path and path in p.read_text(encoding='utf-8')
                for path in (str(root.resolve()), str(Path(py))))]
        step('生成的文档里，项目路径和 python 路径都是正斜杠写法', not back and root.resolve().as_posix() in agents_md, str(back[:5]))

        rc, out, err = run(py, root, kb, 'build')
        step('空知识库能构建', rc == 0, err)

        (root / 'docs').mkdir(exist_ok=True)
        (root / 'docs' / 'NOTE.md').write_text('# 说明\n\n## 部署\n演示服务监听 8080 端口。\n', encoding='utf-8', newline='\n')
        entry = {'id': 'fact-demo-port', 'title': '演示服务监听 8080 端口', 'kind': 'fact', 'status': 'confirmed', 'scope': ['演示'],
                 'aliases': ['演示端口', '监听端口'], 'tags': [], 'updated': '2025-01-01',
                 'sources': [{'path': 'docs/NOTE.md', 'heading': '部署', 'quote': '演示服务监听 8080 端口。', 'evidence': 'documentation'}], 'relations': []}
        draft = tmp / 'entry.md'
        draft.write_text('---\n' + json.dumps(entry, ensure_ascii=False, indent=2) + '\n---\n# 结论\n演示服务在 8080 端口提供服务。\n', encoding='utf-8', newline='\n')
        rc, out, err = run(py, root, kb, 'entry-put', 'fact-demo-port', '--from', str(draft), '--new')
        step('新建条目（防覆盖写入）', rc == 0, err)
        rc, out, err = run(py, root, kb, 'validate', '--only', 'fact-demo-port')
        step('单条校验通过', rc == 0 and json.loads(out)['errors'] == [], out + err)
        rc, out, err = run(py, root, kb, 'build')
        step('构建索引', rc == 0, err)
        rc, out, err = run(py, root, kb, 'doctor')
        step('临时知识库体检无错误', rc == 0, out[-400:] + err)
        rc, out, err = run(py, root, kb, 'query', '演示端口是多少')
        step('检索查到刚写的条目，输出是一行摘要', rc == 0 and 'fact-demo-port' in out and len(out) < 1500, out + err)
        rc, out, err = run(py, root, kb, 'show', 'fact-demo-port')
        step('取全文带出处', rc == 0 and 'docs/NOTE.md' in out.replace('\\', '/') and '8080' in out, out + err)
        rc, out, err = run(py, root, kb, 'query', '火星基地建设预算')
        step('查不到时明说未命中', rc == 0 and '未命中' in out, out + err)

        quote_file = tmp / 'quote.txt'
        quote_file.write_text('端口就用“八零八零”，别改了\n', encoding='utf-8')
        rc, out, err = run(py, root, kb, 'decide', '--topic', 'demo/port', '--new-topic', '演示端口', '--title', '演示服务固定用 8080 端口',
                           '--authority', 'user', '--quote-file', str(quote_file), '--entries', 'fact-demo-port')
        did = json.loads(out)['id'] if rc == 0 else ''
        step('记决定（带原话，挂到条目；个人项目不用写正式表述）', rc == 0 and did.startswith('d-'), err)
        rec = Path(json.loads(out)['path']).read_text(encoding='utf-8') if rc == 0 else ''
        step('原话从文件读，里面的中文引号原样保留', '端口就用“八零八零”，别改了' in rec, err)
        rc, out, err = run(py, root, kb, 'decide', '--topic', 'demo/port', '--title', '改用 9090', '--authority', 'user', '--quote', '改成九零九零')
        step('同话题不声明覆盖会被拒绝', rc != 0 and 'DECIDE_REFUSED' in err, out + err)
        run(py, root, kb, 'build')
        rc, out, err = run(py, root, kb, 'query', '演示端口 决定')
        cur = (root / 'knowledge' / 'decisions' / 'CURRENT.md').read_text(encoding='utf-8')
        step('决定能查到，现行一览有它且不带原话', did in out and did in cur and '八零八零' not in cur, out + err)
        (root / 'knowledge' / 'eval').mkdir(parents=True, exist_ok=True)       # 评测题库不随模板发，项目自己建
        (root / 'knowledge' / 'eval' / 'queries.json').write_text(
            json.dumps([{'q': '演示端口', 'expect': ['fact-demo-port']}], ensure_ascii=False), encoding='utf-8')
        rc, out, err = run(py, root, kb, 'eval')
        step('评测命令能跑（仅临时合成示例）', rc == 0 and json.loads(out)['misses'] == [], out + err)

        rc, out, err = run(py, root, 'ops/inbox.py', 'send', '--task', '冒烟', '--status', 'NEED_DECISION', '--summary', '请定一件事')
        step('收件箱：发通知', rc == 0, err)
        rc, out, err = run(py, root, 'ops/inbox.py', 'unread', '--brief')
        step('收件箱：未读提示', rc == 0 and '未读' in out, out + err)
        summary_file = tmp / 'summary.txt'
        summary_file.write_text('脚本会打印“你好”，结果在文件里\n', encoding='utf-8')
        rc, out, err = run(py, root, 'ops/inbox.py', 'send', '--task', '冒烟二', '--status', 'DONE', '--summary-file', str(summary_file))
        rc2, out2, err2 = run(py, root, 'ops/inbox.py', 'digest', '--show')
        step('收件箱：摘要从文件读；还没人取走的通知在汇总里看得到', rc == 0 and rc2 == 0 and '还没被等待命令取走' in out2 and '打印“你好”' in out2, out2 + err + err2)
        rc, out, err = run(py, root, 'ops/inbox.py', 'wait', '--once')
        step('收件箱：等待命令取到要处理的通知', rc == 0 and '请定一件事' in out, out + err)
        run(py, root, 'ops/inbox.py', 'turn', '--kind', 'user')
        run(py, root, 'ops/inbox.py', 'send', '--task', '冒烟三', '--status', 'NEED_DECISION', '--summary', '要不要加日志', '--recommend', '加')
        rc, out, err = run(py, root, 'ops/inbox.py', 'turn', '--kind', 'event')
        rc2, out2, err2 = run(py, root, 'ops/inbox.py', 'turn', '--kind', 'user')
        # engineering-kit 0.4.5
        if (root/'ENGINEERING-KIT.md').is_file():
            r3,o3,e3=run(py,root,'ops/inbox.py','pending','--json')
            r4,o4,e4=run(py,root,'ops/inbox.py','unread','--json')
            step('下级旧状态只报总控，回到用户侧无越级问题',
                 rc==rc2==r3==r4==0 and json.loads(o3)['open']==0 and '要不要加日志' not in out+out2
                 and any(x.get('task')=='冒烟三' and x.get('to')=='coordinator' and x.get('status')=='BLOCKED'
                         for x in json.loads(o4)['items']),o3+e3+o4+e4+out+out2)
        else:
            step('不在场：通知触发的一轮只给一行“新增 N 项待决”，用户回来第一轮给汇总（带推荐）',
                 '已记入清单' in out and '要不要加日志' not in out and '您不在时的汇总' in out2 and '推荐：加' in out2, out + err + out2 + err2)
        payload = {'name': 'Agent', 'input': {'prompt': '把第 2 章压缩一下'}}
        rc, out, err = run(py, root, 'ops/dispatch_check.py', 'hook',
                           stdin=json.dumps(host_event(root, payload, 'tool.before'), ensure_ascii=False))
        result = json.loads(out or '{}')
        step('派活前检查：删减类不写上限被 hook 拒绝',
             rc == 0 and result.get('decision') == 'deny' and '[limit]' in result.get('reason', ''), out + err)
        run(py, root, kb, 'build')
        idx = root / 'knowledge' / 'views' / 'index'
        step('索引页：按决定、话题、日期、收件箱、待办都生成了；个人项目没有协作日志那两页',
             all((idx / n).is_file() for n in ('by-decision.md', 'by-topic.md', 'by-date.md', 'inbox.md', 'tasks.md')) and not (idx / 'by-file.md').exists(),
             str(list(idx.glob('*'))) if idx.is_dir() else '没有 views/index')
        step('个人项目：没有协作区、没有协作规则，AGENTS 和 project.json 里不提协作',
             not (root / 'COLLAB.md').exists() and not (root / 'collab').exists() and 'collab' not in conf
             and 'COLLAB' not in agents_md and '协作区' not in agents_md and not (root / 'log').exists(), '')
        rc, out, err = run(py, root, 'ops/autocommit.py', 'status', '--json')
        state = json.loads(out or '{}')
        step('自动提交：无版本库时只读状态显示未启用',
             rc == 0 and state.get('enabled') is False and state.get('text'), out + err)
        # Use only the bundled fake-Git suite, never the previous live-repository tests.
        suite = HERE.parent / 'modules/autocommit/root/ops/test_autocommit.py'
        if 'class FakeGit:' not in suite.read_text('utf-8'):
            raise ValueError('required offline Git test double unavailable')
        fake = tmp / 'fake-git-tests'
        fake.mkdir()
        shutil.copyfile(root / 'ops/autocommit.py', fake / 'autocommit.py')
        shutil.copyfile(suite, fake / suite.name)
        rc, out, err = run(py, fake, suite.name)
        step('自动提交：内存替身校验提交与拒绝路径，不提交实物',
             rc == 0 and re.search(r'Ran [1-9][0-9]* tests?', err) and err.strip().endswith('OK'), out + err)
        rc, out, err = run(py, root, 'ops/selfcheck.py')
        step('开工自检：只汇报，退出码 0，套件、模块、收件箱、索引都报了；没装 collab 不报协作区', rc == 0 and all(w in out for w in ('中性宿主配置：好', '模块：好', '收件箱', '索引：好')) and '协作区' not in out.split('可选模块（')[0] and '- basic —— ' in out
             and '自动提交：跳过' in out and '跑不起来' not in out, out + err)
        hits = generic_hits(root)
        step('生成的项目里没有具体项目的名词和旧规则（课程、小组、云盘名、AI 标注……）', not hits, str(hits[:8]))
        before_agents = (root / 'AGENTS.md').read_text(encoding='utf-8')
        step('模块：装的组和模块都登记了，AGENTS 有它们写进来的规则，没有 RULES 指针区',
             sorted(conf.get('modules') or {}) == ['autocommit', 'checks', 'codeindex', 'count', 'dispatch', 'inbox', 'kb', 'kbviz', 'tasks']
             and '<!-- modules:开工清单 -->' in before_agents and 'kb.py query' in before_agents and 'modules:begin' not in before_agents,
             str(sorted(conf.get('modules') or {})))
        rc, out, err = run(py, root, 'ops/module.py', 'list')
        step('模块：list 列出模块组和模块，collab、overleaf、release、data 未装，装了的标版本',
             rc == 0 and '- coordinator —— ' in out and all(f'- {m} —— ' in out for m in ('collab', 'overleaf', 'release', 'data'))
             and '- kb —— 知识库' in out and '已装 1.' in out, out + err)
        before_settings = (root / '.synapse' / 'host.json').read_text(encoding='utf-8')
        rc, out, err = run(py, root, 'ops/module.py', 'install', 'data')
        settings_now = (root / '.synapse' / 'host.json').read_text(encoding='utf-8')
        rc2, out2, err2 = run(py, root, 'modules/data/tools/data.py', 'new', 'scratch/run-1', '--purpose', '冒烟临时结果', '--tier', 'scratch',
                              '--access', 'open', '--regenerable', 'yes', '--not-unique')
        rc3, out3, err3 = run(py, root, 'modules/data/tools/data.py', 'report', '--budget-s', '20')
        step('data 模块：装上后登记提醒 hook；data.py new 写清单；report 出摘要',
             rc == 0 and 'modules/data/tools/data.py' in settings_now and (root / 'scratch' / 'run-1' / '_DATA.json').is_file()
             and rc2 == rc3 == 0 and (root / 'ops' / 'data' / 'SUMMARY.md').is_file(), out + err + out2 + err2 + out3 + err3)
        rc, out, err = run(py, root, 'ops/module.py', 'uninstall', 'data')
        step('data 模块：卸掉后 hook 撤掉，host.json 回到原样', rc == 0 and json.loads((root / '.synapse' / 'host.json').read_text(encoding='utf-8'))
             == json.loads(before_settings), out + err)
        rc, out, err = run(py, root, 'ops/module.py', 'install', 'overleaf')
        agents_now = (root / 'AGENTS.md').read_text(encoding='utf-8')
        rules = root / 'modules' / 'overleaf' / 'RULES.md'
        pj_now = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('可选模块：缺接入信息也先装上，AGENTS 加一行指针，project.json 留占位，并说清还差什么',
             rc == 0 and 'modules/overleaf/RULES.md' in agents_now and rules.is_file() and '{{' not in rules.read_text(encoding='utf-8')
             and pj_now.get('modules', {}).get('overleaf', {}).get('config', {}).get('remote_url') == '' and '还差接入信息' in out, out + err)
        rc, out, err = run(py, root, 'ops/selfcheck.py')
        step('开工自检：报“overleaf 已装，还差：远端地址……”，不卡', rc == 0 and '还差：remote_url、repo' in out, out + err)
        rc, out, err = run(py, root, 'ops/module.py', 'config', 'overleaf', 'remote_url=https://example.invalid/doc', 'repo=../doc-clone',
                           'compile_cmd=latexmk -pdf main.tex')
        checker = runpy.run_path(str(root / 'modules/overleaf/tools/shared_doc.py'))
        with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as probe:
            _, todo = checker['check']()
        step('可选模块：Git 版本探测用替身，未配置本地副本会如实报告',
             rc == 0 and '接入信息齐了' in out and any('本地 clone 不存在' in note for note in todo)
             and probe.call_count == 1 and probe.call_args.args[0] == ['git', '--version'], out + err + str(todo))
        rc, out, err = run(py, root, 'ops/selfcheck.py')
        step('开工自检：报已装的模块和版本', rc == 0 and '模块：好。已装 ' in out and 'overleaf 1.' in out, out + err)
        hits = generic_hits(root)
        step('装了模块以后也没有具体项目的名词', not hits, str(hits[:8]))
        rc, out, err = run(py, root, 'ops/module.py', 'uninstall', 'overleaf')
        pj_now = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('可选模块：卸掉以后 AGENTS 和 project.json 回到原样，文件挪进 modules/_removed/ 不删',
             rc == 0 and (root / 'AGENTS.md').read_text(encoding='utf-8') == before_agents and 'overleaf' not in (pj_now.get('modules') or {})
             and not rules.exists() and list((root / 'modules' / '_removed').glob('overleaf-*')), out + err)

        rc, out, err = run(py, root, 'ops/tasks.py', 'add', '--due', '2000-01-01T00:00Z', '--what', '冒烟待办', '--owner', '测试')
        step('待办：登记', rc == 0, err)
        rc, out, err = run(py, root, 'ops/tasks.py', 'due', '--brief')
        step('待办：到期提示', rc == 0 and '到期待办' in out, out + err)

        guard = ['--config', str(root / 'project.json')]
        base = {'session_id': 's-smoke', 'cwd': str(root), 'event': 'tool.before'}
        rc, out, err = hook(py, root, '.synapse/hooks/guard.py', {**base, 'name': 'Write', 'input': {'file_path': str(root / 'knowledge' / 'generated' / 'x.json'), 'content': '{}'}}, *guard)
        step('守卫：手改生成物被拒', denied(rc, out), out + err)
        rc, out, err = hook(py, root, '.synapse/hooks/guard.py', {**base, 'name': 'Bash', 'input': {'command': 'rm -rf build'}}, *guard)
        step('守卫：递归删除被拒', denied(rc, out), out + err)
        rc, out, err = hook(py, root, '.synapse/hooks/guard.py', {**base, 'name': 'Read', 'input': {'file_path': str(root / 'AGENTS.md')}}, *guard)
        step('守卫：正常读文件放行', rc == 0 and json.loads(out).get('decision') == 'allow', out + err)
        rc, out, err = hook(py, root, '.synapse/hooks/guard.py', {**base, 'name': 'Bash', 'input': {'command': f'"{py}" knowledge/tools/kb.py build'}}, *guard)
        step('守卫：经 kb.py 写生成物放行', rc == 0 and json.loads(out).get('decision') == 'allow', out + err)

        rc, out, err = hook(py, root, '.synapse/hooks/session_start.py', {'session_id': 's-smoke', 'source': 'startup', 'cwd': str(root)})
        step('hook：会话开始注入到期待办', rc == 0 and '到期待办' in out, out + err)
        rc, out, err = hook(py, root, '.synapse/hooks/entry_check.py', {'name': 'Edit', 'cwd': str(root),
                                                                       'input': {'file_path': str(root / 'knowledge' / 'entries' / 'fact-demo-port.md')}})
        step('hook：改完条目自动校验（这条没问题，不打扰）', rc == 0 and json.loads(out).get('status') == 'ok', out + err)
        bad = dict(entry, id='fact-bad', sources=[dict(entry['sources'][0], quote='原文里没有的话')])
        (root / 'knowledge' / 'entries' / 'fact-bad.md').write_text('---\n' + json.dumps(bad, ensure_ascii=False) + '\n---\n# 结论\n错的。\n', encoding='utf-8', newline='\n')
        rc, out, err = hook(py, root, '.synapse/hooks/entry_check.py', {'name': 'Write', 'cwd': str(root),
                                                                       'input': {'file_path': str(root / 'knowledge' / 'entries' / 'fact-bad.md')}})
        step('hook：摘录对不上原文的条目被当场指出', rc == 2 and json.loads(out).get('status') == 'invalid' and '未在原文找到' in json.loads(out)['context'], out + err)
        (root / 'knowledge' / 'entries' / 'fact-bad.md').unlink()

        say = {'session_id': 's-smoke', 'cwd': str(root), 'event': 'user.prompt', 'prompt': '演示端口现在是多少来着'}
        rc, out, err = hook(py, root, kb, say, 'inject')
        step('hook：临时模块配置已变，旧索引禁止返回内容',
             rc == 0 and not out.strip() and 'SOURCE_ACCESS_REQUIRED' in err, out + err)
        # All sources in this test are synthetic; rebuild after the module changes.
        rc, out, err = run(py, root, kb, 'build')
        step('模块变动后重建已获准的临时索引', rc == 0, out + err)
        rc, out, err = hook(py, root, kb, say, 'inject')
        step('hook：话里有知识库名词时自动带出条目', rc == 0 and 'fact-demo-port' in out and not err.strip(), out + err)
        rc, out, err = hook(py, root, kb, say, 'inject')
        step('hook：同一会话带过的不重复带', rc == 0 and out.strip() == '' and not err.strip(), out + err)
        rc, out, err = hook(py, root, kb, dict(say, prompt='好的'), 'inject')
        step('hook：简单应答不触发', rc == 0 and out.strip() == '' and not err.strip(), out + err)

        transcript = root / 'synthetic-session.jsonl'
        rows = [{'type': 'user', 'timestamp': '2025-01-01T00:00:00Z', 'isMeta': False, 'message': {'role': 'user', 'content': '端口就用八零八零，别改了'}},
                {'type': 'assistant', 'timestamp': '2025-01-01T00:00:05Z', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '好。'}]}}]
        transcript.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
        rc, out, err = hook(py, root, '.synapse/hooks/precompact.py', {'session_id': 's-smoke', 'transcript_path': str(transcript), 'trigger': 'auto', 'cwd': str(root)})
        ledgers = [p for p in (root / 'knowledge' / 'handover' / '_sessions').glob('*.md')] if (root / 'knowledge' / 'handover' / '_sessions').is_dir() else []
        step('hook：压缩前留下会话账，里面有用户原话', rc == 0 and json.loads(out).get('status') == 'ok' and ledgers and '端口就用八零八零' in ledgers[0].read_text(encoding='utf-8'), out + err)
        rc, out, err = hook(py, root, kb, say, 'inject')
        step('hook：压缩后去重表清零，可以再带', rc == 0 and 'fact-demo-port' in out and not err.strip(), out + err)
        rc, out, err = run(py, root, 'ops/ledger.py', 'pending', '--brief')
        step('会话账：未整理提示', rc == 0 and '会话账' in out, out + err)

        rc, out, err = run(py, root, 'ops/module.py', 'install', 'data')            # 空间盘点在 data 模块里
        conf = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('data 模块：再装上，空间盘点工具回到项目里', rc == 0 and (root / 'knowledge' / 'tools' / 'storage_scan.py').is_file(), out + err)
        rc, out, err = run(py, root, 'knowledge/tools/auto_scan.py', '--force', '--no-build', timeout=300)
        step('自动扫描：代码索引和空间盘点（同步跑一次）', rc == 0 and (root / 'knowledge' / 'generated' / 'code-index.json').is_file(), out + err)
        rc, out, err = run(py, root, 'knowledge/tools/code_scan.py', '--query', 'scaffold_never_exists_but_validate')
        rc2, out2, err2 = run(py, root, 'knowledge/tools/code_scan.py', '--map', '--budget-chars', '1500')
        step('代码扫描：仓库地图不超预算', rc2 == 0 and 0 < len(out2) <= 1700, out2 + err2)
        rc, out, err = run(py, root, 'knowledge/tools/storage_scan.py', '--summary')
        step('空间盘点：摘要不超过 20 行', rc == 0 and 0 < len(out.strip().splitlines()) <= 20, out + err)
        rc, out, err = run(py, root, kb, 'build')
        step('重建后索引里有代码文件', rc == 0 and json.loads(out)['stats']['code_files'] > 0, out + err)
        rc, out, err = run(py, root, kb, 'stats')
        step('统计命令能跑', rc == 0 and json.loads(out)['queries'] >= 3, out + err)
        rc, out, err = run(py, root, kb, 'eval', '--sweep')
        step('评测：门槛扫描命令能跑', rc == 0 and 'min_coverage' in out, out + err)

        # 项目按自己的情况改配置以后：禁区、放在别处的交接和方案、外部共享的收件箱文件
        outside = tmp / 'collab'
        (outside / '交接' / '20250110').mkdir(parents=True)
        (outside / '交接' / '20250110' / 'coordinator.md').write_text('# 交接\n\n## 在途\n- 演示。\n', encoding='utf-8', newline='\n')
        (outside / '方案' / '演示专题').mkdir(parents=True)
        (outside / 'inbox').mkdir()
        conf['guard']['deny_paths'] = ['docs/secret']
        conf['paths'] = {'handover': (outside / '交接').as_posix(), 'plans': (outside / '方案').as_posix()}
        conf['inbox']['file'] = (outside / 'inbox' / 'shared.jsonl').as_posix()
        (root / 'project.json').write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding='utf-8')
        (root / 'docs' / 'secret').mkdir()
        (root / 'docs' / 'secret' / 'note.md').write_text('# 内部\n\n## 口令\n真正的内容。\n', encoding='utf-8', newline='\n')
        secret = dict(entry, id='fact-secret-note', title='内部说明里的约定', aliases=[],
                      sources=[{'path': 'docs/secret/note.md', 'heading': '口令', 'quote': '原文里没有这句话', 'evidence': 'documentation'}])
        (root / 'knowledge' / 'entries' / 'fact-secret-note.md').write_text('---\n' + json.dumps(secret, ensure_ascii=False) + '\n---\n# 结论\n有一条约定。\n',
                                                                            encoding='utf-8', newline='\n')
        rc, out, err = run(py, root, kb, 'validate', '--only', 'fact-secret-note')
        res = json.loads(out) if out.strip().startswith('{') else {}
        step('禁区：来源在项目禁区里的条目，校验时不去读原文', res.get('errors') == [] and any('[denied_source]' in w for w in res.get('warnings', [])), out + err)
        (root / 'knowledge' / 'entries' / 'fact-secret-note.md').unlink()
        rc, out, err = run(py, root, kb, 'paths')
        step('交接和方案目录配到别处：kb.py paths 找得到最近一份交接和专题',
             rc == 0 and (outside / '交接' / '20250110').as_posix() in out and '演示专题' in out and '\\' not in out, out + err)
        rc, out, err = run(py, root, 'ops/inbox.py', 'send', '--task', '冒烟三', '--status', 'DONE', '--summary', '写到外部共享文件')
        shared = outside / 'inbox' / 'shared.jsonl'
        row = json.loads(shared.read_text(encoding='utf-8').splitlines()[-1]) if shared.is_file() else {}
        step('收件箱：配了外部共享文件就写到那里，带上本项目的通道名', rc == 0 and row.get('task') == '冒烟三' and row.get('project') == 'smoke', out + err)
        tg = root / '.synapse' / 'hooks' / 'test_guard.py'                 # 测试不随项目发；拿模板那份放进来跑一次再拿走
        shutil.copyfile(scaffold.TEMPLATE / '.synapse' / 'hooks' / 'test_guard.py', tg)
        p = subprocess.run([py, '-B', '-X', 'utf8', '-m', 'unittest', 'test_guard'], cwd=str(root / '.synapse' / 'hooks'), capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=300)
        tg.unlink()
        tail = p.stderr.decode('utf-8', 'replace')
        step('项目填了自己的禁区以后，守卫的测试照样全过（模板缺省值那条自动跳过）', p.returncode == 0 and 'skipped=1' in tail, tail[-400:])

        litter = cache_litter(scaffold.TEMPLATE)
        step('模板正本里没有缓存文件（__pycache__、.pyc）', not litter, '逐个删掉：' + str(litter[:5]))
    finally:
        if keep:
            sys.stdout.write(f'临时项目留在 {root}\n')
        else:
            shutil.rmtree(tmp, ignore_errors=True)


FORBIDDEN_WORDS = ['课程', '小组', '组员', '老师', 'Teams', 'OneDrive', 'SharePoint', 'Overleaf', '如实标注', '已复核（', 'AI 使用',
                   '共享区只写正式表述']


def generic_hits(root):
    """生成的项目里的文档（不看代码里的检测词表）有没有具体项目的名词、旧规则。"""
    out = []
    for f in Path(root).rglob('*.md'):
        if 'generated' in f.parts or 'views' in f.parts:
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        out += [f'{f.relative_to(root).as_posix()}: {w}' for w in FORBIDDEN_WORDS if w in text]
    return out


def smoke_collab(py, keep=False):
    """装了 collab 模块的项目（用兼容的 --collab 参数建）：多出协作规则和独立的协作区；协作规则只管协作区。"""
    tmp = Path(tempfile.mkdtemp(dir=temporary_parent(), prefix='tpl-smoke-collab-'))
    root, cdir = tmp / 'team', tmp / 'shared-folder'
    try:
        info = scaffold.scaffold('协作冒烟项目', root, slug='team', python=py, git=False, collab=True, collab_dir=str(cdir))
        conf = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        agents = (root / 'AGENTS.md').read_text(encoding='utf-8')
        step('协作项目：-Collab 内部装 collab 模块，协作区建在指定目录，规则在 modules/collab/，AGENTS 加一行指针',
             (root / 'modules' / 'collab' / 'RULES.md').is_file() and (cdir / 'README.md').is_file()
             and conf.get('modules', {}).get('collab', {}).get('config', {}).get('dir') == cdir.as_posix()
             and 'modules/collab/RULES.md' in agents and not (root / 'collab').exists() and not info['unfilled_placeholders'],
             str(info.get('modules')))
        rc, out, err = run(py, root, 'ops/selfcheck.py')
        step('协作项目：自检提醒还差成员名', rc == 0 and '还差：member' in out, out + err)
        run(py, root, 'ops/module.py', 'config', 'collab', 'member=demo-1')
        kb = 'knowledge/tools/kb.py'
        rc, out, err = run(py, root, kb, 'decide', '--topic', 'demo/port', '--new-topic', '演示端口', '--title', '8080', '--authority', 'user', '--quote', '就八零八零')
        step('协作项目：不写 --statement、--values 的决定被拒绝', rc != 0 and '--statement' in err, out + err)
        rc, out, err = run(py, root, kb, 'decide', '--topic', 'demo/port', '--new-topic', '演示端口', '--title', '8080', '--authority', 'user',
                           '--quote', '就八零八零吧', '--statement', '演示端口固定为 8080。', '--values', '端口 8080')
        res = json.loads(out) if rc == 0 else {}
        rec = Path(res['path']).read_text(encoding='utf-8') if rc == 0 else ''
        priv = Path(res['private_attachment']).read_text(encoding='utf-8') if rc == 0 and Path(str(res.get('private_attachment'))).is_file() else ''
        step('协作项目：记录里只有正式表述，原话进个人区的本机私有目录，协作区记了日志',
             '8080' in rec and '八零八零' not in rec and '就八零八零吧' in priv and list((cdir / 'log').glob('*.jsonl')), out + err)
        (cdir / 'SHARE.md').write_text('# 共享稿\n用户原话：就这样吧\n', encoding='utf-8')
        rc, out, err = run(py, root, kb, 'cloudcheck', str(cdir / 'SHARE.md'))
        step('协作项目：放进协作区前检查查出口语和原话', rc == 1 and 'SHARE.md' in out, out + err)
        run(py, root, kb, 'scan')
        (cdir / 'plan.md').write_text('# 计划\n', encoding='utf-8')
        (root / 'docs').mkdir(exist_ok=True)
        (root / 'docs' / 'mine.md').write_text('个人区手改', encoding='utf-8')
        rc, out, err = run(py, root, kb, 'scan')
        step('协作项目：扫描只看协作区，个人区的改动不报', rc == 0 and 'plan.md' in out and 'mine.md' not in out, out + err)
        run(py, root, kb, 'build')
        step('协作项目：索引多了按文件、按人两页', (root / 'knowledge' / 'views' / 'index' / 'by-file.md').is_file(), '')
        rc, out, err = run(py, root, 'ops/selfcheck.py')
        step('协作项目：补了成员名后自检报模块好、协作区就绪；日志用的是成员名',
             rc == 0 and '模块：好。已装 ' in out and 'collab 1.' in out and '协作区：好' in out and (cdir / 'log' / 'demo-1.jsonl').is_file(), out + err)
        rc, out, err = run(py, root, 'ops/module.py', 'uninstall', 'collab')
        pj_now = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        rc2, out2, err2 = run(py, root, kb, 'decide', '--topic', 'demo/x', '--new-topic', 'x', '--title', 'x', '--authority', 'user', '--quote', '随口一说')
        step('协作项目：卸掉 collab 以后回到个人项目的做法，协作区目录留着不删',
             rc == 0 and 'collab' not in (pj_now.get('modules') or {}) and 'modules/collab' not in (root / 'AGENTS.md').read_text(encoding='utf-8')
             and not (root / 'knowledge' / 'tools' / 'cloudsafe.py').exists() and (cdir / 'README.md').is_file() and rc2 == 0, out + err + out2 + err2)
        legacy = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        legacy['collab'] = {'enabled': True, 'dir': cdir.as_posix()}
        (root / 'project.json').write_text(json.dumps(legacy, ensure_ascii=False), encoding='utf-8')
        rc, out, err = run(py, root, 'ops/module.py', 'status')
        rc2, out2, err2 = run(py, root, 'ops/module.py', 'install', 'collab')
        conv = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('旧方式开的协作：状态里算作已装；install collab 把旧配置搬进模块',
             '旧方式' in out and rc2 == 0 and 'collab' not in conv and conv['modules']['collab']['config']['dir'] == cdir.as_posix(), out + out2 + err2)
        hits = generic_hits(root) + generic_hits(cdir)
        step('协作项目：也没有具体项目的名词和旧规则', not hits, str(hits[:8]))
    finally:
        if keep:
            sys.stdout.write(f'协作临时项目留在 {root}\n')
        else:
            shutil.rmtree(tmp, ignore_errors=True)



def smoke_target(target):
    # No script from a caller-supplied directory may run here.
    sync_instance.check_project(target)
    step('目标工程只读核对：本版模板、许可、模块事件与处理器齐全', True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--python', default=sys.executable)
    ap.add_argument('--target')
    ap.add_argument('--keep', action='store_true')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    RESULTS.clear()
    py = str(Path(a.python).resolve())
    try:
        if a.target:
            smoke_target(a.target)
        base = temporary_parent()
        with patch.dict(os.environ, isolated_env(base), clear=True):
            smoke_temp(py, a.keep)
            smoke_collab(py, a.keep)
    except (OSError, TypeError, KeyError, AttributeError, ValueError, RuntimeError, subprocess.SubprocessError):
        sys.stderr.write('SMOKE_REFUSED: check fresh target, temporary workspace and same-version toolkit. See docs/START.md.\n')
        return 2
    failed = [n for n, ok in RESULTS if not ok]
    sys.stdout.write(f'\n冒烟自测：{len(RESULTS) - len(failed)}/{len(RESULTS)} 通过' + ('' if not failed else '；失败：' + '、'.join(failed)) + '\n')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
