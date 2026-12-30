"""Postprocess only this invocation's newly generated project. Never install in an existing project."""
from pathlib import Path
from runpy import run_path
import re,json,sys

BASE=Path(__file__).resolve().parent
KIT=BASE/'kit'
VERSION='0.4.5'
functions=run_path(str(BASE/'compat/rules.py'))
rules,once,source=(functions[k] for k in ['rules','once','source'])
def prepare(root):
    # Capture the module interface before the first install so reinstallations use the same rules.
    script=root/'ops/module.py'
    s=source(script)
    s=once(s,'ROOT = Path(__file__).resolve().parents[1]',"""ROOT = Path(__file__).resolve().parents[1]
import runpy as _runpy
_order_kit=_runpy.run_path(str(ROOT/'ops/compat/rules.py'))""")
    s=once(s,'        how, side = place_root(rel, ROOT / rel, new, m,',
          "        new = _order_kit['module_entry'](rel,new)\n        how, side = place_root(rel, ROOT / rel, new, m,")
    key="fill_vals((m['dir'] / m['agents']).read_text(encoding='utf-8'), md_vals)"
    s=once(s,key,"_order_kit['rules']("+key+")")
    compile(s,str(script),'exec')
    folder=root/'ops/compat'
    folder.mkdir(exist_ok=False)
    for n in ['rules.py','fields.py','parent_send.py']:
        with (folder/n).open('xb') as out:out.write((BASE/'compat'/n).read_bytes())
    script.write_text(s,'utf8',newline='\n')

def upgrade(root):
    root=Path(root)
    if (root/'ENGINEERING-KIT.md').exists():raise ValueError('not a fresh project')
    k=run_path(str(KIT/'kit.py'))
    if k['VERSION']!=VERSION:raise ValueError('kit version')
    assets=k['registry'].export()
    ref='architecture/sources/README.md'
    assets[ref]=assets[ref].decode().replace('访谈或焦点小组','个别访谈或焦点团体访谈').encode()
    assets.update(k['atlas'].export())
    assets.update(k['viewer'].export())
    for n in ['bindings.json','01-work.png','02-study.png','steps.md']:
        assets['architecture/'+n]=(KIT/'assign'/n).read_bytes()
    for n in ['INPUTS.md','TASK.md']:
        assets[n]=(KIT/n).read_bytes()
    assets['ENGINEERING-KIT.md']=source(BASE/'compat/START.md').encode()
    assets['ops/order_scope.py']=(KIT/'assign/intake.py').read_bytes()
    import os
    try:
        location=Path(os.path.relpath(KIT/'kit.py',root)).as_posix()
        entry_expr="str((Path(__file__).resolve().parents[1]/"+repr(location)+").resolve())"
    except ValueError: # Windows paths on different drives
        entry_expr=repr(str(KIT/'kit.py'))
    assets['ops/work_order.py']=once(source(BASE/'compat/work_order.py'),'ENTRY=None','ENTRY='+entry_expr).encode()
    focused={}
    for rel in ['AGENTS.md','HOST.md','.synapse/hooks/subagent_start.py']:
        file=root/rel
        if not file.exists():continue
        if file.is_symlink() or not file.resolve().is_relative_to(root.resolve()):raise ValueError('nonlocal entry')
        old=source(file)
        s=rules(old)
        if rel=='AGENTS.md':
            note=('模板 '+VERSION+' · 先看本轮工单与直属上级。可读输入与可写产物分列，冻结输入禁止写入。'
                  '已列且已授权的同项目必要件直接核对。漏列只报直属上级补单或提供获准最小快照，其余检查继续。'
                  '执行、规划、下级总控和独审不直接问机主，不发待决单。上级未标明只回原派单来源。'
                  '新增权限只由指定对人总控汇总，服从平台审批。只读任务不用会写日志、提交或发通知的命令，直接在原回执通道汇报。'
                  '按 ENGINEERING-KIT.md 取本轮角色工单，见 TASK.md 与 INPUTS.md。')
            s=once(s,'## 开工清单\n','## 开工清单\n\n'+note+'\n')
        if rel.endswith('subagent_start.py'):
            s=s.replace('只读类的子智能体也照常跑','严格只读任务改用无写入的入口')
        if rel.endswith('.py'):compile(s,rel,'exec')
        if s!=old:focused[rel]=(old,s)
    for rel in assets:
        dest=root/rel
        if dest.exists() or dest.is_symlink() or not dest.resolve().is_relative_to(root.resolve()):
            raise ValueError('asset conflict: '+rel)
    for rel,content in assets.items():
        dst=root/rel
        dst.parent.mkdir(parents=True,exist_ok=True)
        with dst.open('xb') as f:f.write(content)
        if dst.read_bytes()!=content:raise ValueError('readback')
    for rel,(old,new) in focused.items():
        f=root/rel
        if source(f)!=old:raise ValueError('concurrent write')
        f.write_text(new,encoding='utf8',newline='\n')
        if source(f)!=new:raise ValueError('entry mismatch')
    config=root/'project.json'
    if config.is_file() and not config.is_symlink():
        pj=json.loads(source(config))
        try:
            pj["template_root"]=Path(os.path.relpath(BASE.parents[1],root)).as_posix()
        except ValueError:
            pass
        config.write_text(json.dumps(pj,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    # HOST_REBUILD_REQUIRED: the module manager alone owns the neutral host config.
    import subprocess
    subprocess.run([sys.executable, '-I', '-B', str(root/'ops/module.py'), 'rebuild'],
                   cwd=root, check=True, capture_output=True, stdin=subprocess.DEVNULL,
                   creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
    return list(assets)
