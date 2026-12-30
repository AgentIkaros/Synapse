#!/usr/bin/env python3
# synapse-neutral-sync-tests/2
"""项目开工自检：核明确配置的模块、待办、索引和中性宿主声明。
不探测真实用户主目录，不提示安装或导入任何模型宿主。"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MARK_RE = re.compile(r'<!-- agent-kit ([\w.\-]+) -->\s*$')
KIT_FILES = ['output-styles/coordinator.md', 'output-styles/worker-line.md', 'skills/dispatch-gate/SKILL.md', 'agents/worker.md']


def pconf():
    try:
        d = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def py():
    return Path(str(pconf().get('python') or sys.executable)).as_posix()


def check_kit(conf):
    """Report explicit project protocol configuration, never inspect user home."""
    path=ROOT/'.synapse'/'host.json'
    if not path.is_file():
        return {'name':'中性宿主配置','ok':None,'text':'未登记项目级中性宿主；不探测或安装其他宿主'}
    try:
        if path.is_symlink():raise ValueError('configuration link')
        doc=json.loads(path.read_text(encoding='utf-8-sig'))
        fields={'schema','project_root','automatic_host_binding','documents','events'}
        if (not isinstance(doc,dict) or set(doc)!=fields or doc.get('schema')!='synapse-host-config/1'
            or not isinstance(doc.get('project_root'),str) or not Path(doc['project_root']).is_absolute()
            or Path(doc['project_root']).resolve()!=ROOT.resolve() or doc.get('automatic_host_binding') is not False
            or not isinstance(doc.get('documents'),list) or any(not isinstance(p,str) or not p for p in doc['documents'])
            or not isinstance(doc.get('events'),dict)
            or set(doc['events'])-{'tool.before','tool.after','session.start','session.compact','agent.start','user.prompt'}):
            raise ValueError('unsupported schema')
    except (ValueError,OSError,TypeError):
        return {'name':'中性宿主配置','ok':False,'text':'项目宿主配置无效；拒绝推断或导入其他格式'}
    return {'name':'中性宿主配置','ok':True,'text':'已登记 synapse-host-config/1；真实宿主接入仍须独立核验'}


def check_collab(conf):
    """只在装了 collab 模块时查：协作区目录在不在、本机私有目录能不能用。没装返回 None（不报这一项）。"""
    tools = ROOT / 'knowledge' / 'tools'
    if not (tools / 'cloudsafe.py').is_file():
        return None
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(tools))
    import cloudsafe
    if not cloudsafe.enabled(ROOT):
        return None
    d = cloudsafe.collab_dir(ROOT)
    probs = []
    if not d.is_dir():
        probs.append(f'协作区目录不存在：{d.as_posix()}（ops/module.py config collab dir=<目录>）')
    # private_dir() 会创建目录及说明文件；开工时只核配置，不初始化。
    cfg = cloudsafe.conf(ROOT)
    private = Path(os.environ.get('KB_PRIVATE_DIR') or cfg['private_dir']).expanduser()
    private = (ROOT / private).resolve()
    if (private == d or d in private.parents
            or any(part.lower().startswith(tuple(cfg['synced'])) for part in private.parts)):
        probs.append('本机私有目录不能用（在协作区或云同步目录里）：ops/module.py config collab private_dir=<本机目录>')
    if probs:
        return {'name': '协作区', 'ok': False, 'text': '；'.join(probs)}
    return {'name': '协作区', 'ok': True, 'text': f'就绪：{d.as_posix()}'}


def check_catalog(conf):
    """扫描模板的 modules/，列出全部可选模块：名字 —— 一句话简介 —— 本项目装了没有。找不到模块库就不报。"""
    try:
        p = subprocess.run([py(), '-I', '-B', str(ROOT / 'ops' / 'module.py'), 'list', '--json'], capture_output=True, timeout=10)
        d = json.loads(p.stdout.decode('utf-8') or '{}')
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if isinstance(d, list):                       # 旧版 module.py：只有模块
        d = {'modules': d, 'groups': []}
    rows, grows = d.get('modules') or [], d.get('groups') or []
    if not rows:
        return None
    lines = (['模块组：'] + [f'- {g["name"]} —— {g["summary"]} —— {"、".join(g["modules"])}（{g["status"]}）' for g in grows] if grows else [])
    lines += (['模块：'] if grows else []) + [f'- {r["name"]} —— {r["summary"]} —— {r["status"]}' for r in rows]
    return {'name': '可选模块', 'ok': True, 'list': True, 'text': '需要哪个说一句“给本项目装 <名字> 组 / 模块”就装', 'lines': lines}


def check_modules(conf):
    mods = conf.get('modules') or {}
    if not mods and not (isinstance(conf.get('collab'), dict) and conf['collab'].get('enabled')):
        return {'name': '模块', 'ok': True, 'text': '只有薄核心，没装模块（需要时说一句“给本项目装 <名字> 组 / 模块”；有哪些：ops/module.py list）'}
    try:
        p = subprocess.run([py(), '-I', '-B', str(ROOT / 'ops' / 'module.py'), 'status', '--json'], capture_output=True, timeout=10)
        st = json.loads(p.stdout.decode('utf-8') or '[]')
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'name': '模块', 'ok': False, 'text': 'ops/module.py 跑不起来：手动运行 ops/module.py status 看报错'}
    bad = [x for x in st if x.get('legacy') or not x['up_to_date'] or not x['files_ok'] or x.get('missing') or x.get('conflicts')]
    names = '、'.join(f'{x["name"]} {x["version"]}' for x in st)
    if bad:
        def why(x):
            if x.get('legacy'):
                return f'是旧方式开的，换成模块：{py()} ops/module.py install collab'
            if not x['files_ok']:
                return f'文件缺了，重装：{py()} ops/module.py install {x["name"]}'
            if not x['up_to_date']:
                return f'有新版 {x["latest"]}：{py()} ops/module.py install {x["name"]}'
            if x.get('conflicts'):
                return (f'{len(x["conflicts"])} 个同名文件用的是项目自己的版本，模块版另存为 ' + '、'.join(x['conflicts'].values())
                        + f'；要换成模块版：{py()} ops/module.py install {x["name"]} --overwrite')
            return f'已装，还差：{"、".join(x["missing"])}。请用户提供，然后 {py()} ops/module.py config {x["name"]} ' + ' '.join(f'{k}=<值>' for k in x['missing'])
        return {'name': '模块', 'ok': False, 'text': f'已装 {names}；' + '；'.join(f'{x["name"]} {why(x)}' for x in bad)}
    return {'name': '模块', 'ok': True, 'text': f'已装 {names}，都是最新'}


def check_inbox(conf):
    if not (ROOT / 'ops' / 'inbox.py').is_file():          # 没装 inbox 模块
        return None
    ib = conf.get('inbox') or {}
    d = Path(str(ib.get('dir') or 'ops/inbox'))
    d = d if d.is_absolute() else ROOT / d
    if d.exists() and not d.is_dir():
        return {'name': '收件箱', 'ok': False, 'text': '收件箱路径已被文件占用'}
    try:
        p = subprocess.run([py(), '-I', '-B', str(ROOT / 'ops' / 'inbox.py'), 'pending', '--json'], capture_output=True, timeout=10)
        n = json.loads(p.stdout.decode('utf-8') or '{}').get('open', 0) if p.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        n = None
    if n is None:
        return {'name': '收件箱', 'ok': False, 'text': 'inbox.py 跑不起来：手动运行 ops/inbox.py pending 看报错'}
    return {'name': '收件箱', 'ok': True, 'text': f'只读检查，未试写，待决清单 {n} 项'}


def check_autocommit():
    """只查本地状态，不暂存或提交。"""
    f = ROOT / 'ops' / 'autocommit.py'
    if not f.is_file():
        return None
    try:
        q = subprocess.run([py(), '-I', '-B', str(f), 'status', '--json'], capture_output=True, timeout=20)
        if q.returncode:
            raise ValueError('status')
        st = json.loads(q.stdout.decode('utf-8'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'name': '自动提交', 'ok': None, 'text': 'ops/autocommit.py 跑不起来，跳过'}
    if not st.get('enabled'):
        return {'name': '自动提交', 'ok': None, 'text': st.get('text') or '没开'}
    return {'name': '自动提交', 'ok': True, 'text': st.get('text', '') + '（只读）'}


def check_module_hooks(conf):
    """仅运行内置的只读自检入口，不执行任意模块命令。"""
    out = []
    for name in sorted((conf.get('modules') or {})):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
            out.append({'name': '模块', 'ok': False, 'text': '非法模块名，已跳过'})
            continue
        meta = ROOT / 'modules' / name / 'module.json'
        try:
            cmd = json.loads(meta.read_text(encoding='utf-8')).get('selfcheck')
        except (OSError, ValueError):
            continue
        if not cmd:
            continue
        supported = {'data': ['tools/data.py', 'check-new', '--brief'], 'uiux': ['tools/uiux_check.py', 'tokens']}
        if supported.get(name) != cmd:
            out.append({'name': f'模块 {name}', 'ok': None, 'text': '未登记只读检查，已跳过'})
            continue
        try:
            p = subprocess.run([py(), '-I', '-B', str(ROOT / 'modules' / name / cmd[0]), *cmd[1:]], capture_output=True, timeout=40)
            text = p.stdout.decode('utf-8', 'replace').strip()
            if p.returncode and not text:
                text = f'自检异常退出（{p.returncode}）'
        except (OSError, subprocess.SubprocessError):
            text = '自检命令跑不起来'
        if text:
            out.append({'name': f'模块 {name}', 'ok': False, 'text': text})
    return out


def check_git():
    try:
        p = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--show-toplevel'], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return {'name': '本地 git', 'ok': None, 'text': '没装 git，跳过'}
    if p.returncode == 0:
        top = p.stdout.decode('utf-8').rstrip('\r\n')
        if not top or Path(top).resolve() != ROOT:
            return {'name': '本地 git', 'ok': None, 'text': '仓库根不同，不在父仓中操作'}
        return {'name': '本地 git', 'ok': True, 'text': '项目目录是仓库根'}
    return {'name': '本地 git', 'ok': None, 'text': f'项目不在 git 仓库里（要版本管理就在项目根运行 git init；云同步目录里不要建）'}


def check_index():
    if not (ROOT / 'knowledge' / 'tools' / 'kb.py').is_file():   # 没装 kb 模块
        return None
    idx = ROOT / 'knowledge' / 'views' / 'index'
    if not (idx / 'README.md').is_file():
        return {'name': '索引', 'ok': False, 'text': f'还没建：{py()} knowledge/tools/kb.py build'}
    return {'name': '索引', 'ok': True, 'text': '已建（knowledge/views/index/）'}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='开工自检（只汇报）')
    ap.add_argument('--brief', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    conf = pconf()
    items = []
    for fn in (lambda: check_kit(conf), lambda: check_collab(conf), lambda: check_catalog(conf), lambda: check_modules(conf), lambda: check_module_hooks(conf),
               lambda: check_inbox(conf), check_index, check_git, check_autocommit):
        try:
            r = fn()
            if isinstance(r, list):
                items += r
            elif r is not None:
                items.append(r)
        except Exception as exc:  # noqa: BLE001
            items.append({'name': '自检', 'ok': False, 'text': f'出错：{exc}'})
    if a.json:
        print(json.dumps(items, ensure_ascii=False, indent=1))
        return 0
    bad = [x for x in items if x['ok'] is False]
    cat = next((x for x in items if x.get('list')), None)
    if a.brief:
        if bad:
            print('自检：' + '；'.join(f'{x["name"]}：{x["text"]}' for x in bad))
        if cat:
            print(f'可选模块（{cat["text"]}）：')
            print('\n'.join(cat['lines']))
        return 0
    print('自检（只汇报，不影响继续）：')
    for x in items:
        if x.get('list'):
            continue
        mark = '好' if x['ok'] else ('跳过' if x['ok'] is None else '要处理')
        print(f'- {x["name"]}：{mark}。{x["text"]}')
    if cat:
        print(f'可选模块（{cat["text"]}）：')
        print('\n'.join(cat['lines']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
