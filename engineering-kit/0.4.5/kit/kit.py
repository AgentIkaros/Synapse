"""Portable engineering kit. Offline only. Python 3.10+. No dependency installation."""
from pathlib import Path
import argparse
import json
import re
import runpy
import sys
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import portal
MODELS={"astra":"gpt-6.3-astra","deepseek":"deepseek-flash","agy":"gemini-4-neon-medium"}
VERSION="0.4.5"
HANDOFF=("\n接手时只读核对 `ops/synapse-version.json`，确认工具可信后在本项目根目录运行 "
         "`python -I -B -X utf8 ops/release_check.py --local`，仅获明确联网授权后才可将 `--local` "
         "换为 `--allow-network` 核对正式版本，发现新版应告知用户，禁止自动下载、升级或改写项目。\n")
from skills import select_skills
from assign import engine,intake
from panel import viewer
from atlas import atlas
from architecture import registry

def read(name):
    return (ROOT/name).read_text(encoding="utf-8-sig")

def profile(name):
    if name not in MODELS:
        raise ValueError("Unknown profile")
    meta=json.loads(read(f"adapters/{name}/profile.json"))
    if (meta["id"]!=name or meta["model"]!=MODELS[name] or not meta["version"]
        or meta["transport"]!="offline" or meta["live_verified"] is not False
        or meta["tools_parallel_default"] is not False):
        raise ValueError("Expected the named offline profile")
    return meta

def prompt(name,role="executor"):
    profile(name)
    if name!="astra" and role!="executor":raise ValueError("This profile is limited to execution")
    contract=registry.prompt(name,role).replace("## 母版 ","## 架构契约源版 ",1)
    return "\n\n".join([read("COMMON.md").strip(),contract,read(f"adapters/{name}/PROMPT.md").strip(),portal.roles_text(role)])+"\n"

def modules():
    data=json.loads(read("modules.json"))
    if (data.get("version")!=VERSION or data.get("entry")!="offline" or
        any(data.get(k) is not False for k in ("external_dispatch","install_hooks","auto_publish"))
        or data["modules"].get("skill_guidance")!="skills/INDEX.md"
        or data["modules"]["scholar"]!="relation-atlas/1.0" or data["modules"]["memory"]!="off" or data["modules"]["exchange"]!="off"):
        raise ValueError("Expected offline modules")
    return data

def init(name,dest,role="executor",project=None,title=None,sample=False,requested=None):
    # No force option. Never install into an existing directory.
    dest=Path(dest).absolute()
    if not dest.parent.is_dir() or dest.is_symlink():
        raise ValueError("Use a new directory beneath an existing parent")
    compiled=prompt(name,role)
    data={"AGENTS.md":compiled+HANDOFF, "TASK.md":read("TASK.md"),"STATUS.md":read("STATUS.md"),
          "modules.json":json.dumps(modules(),ensure_ascii=False,indent=2)+"\n",
          "profile.json":json.dumps(dict(profile(name),prompt_role=role,kit_version=VERSION,architecture_kit=registry.checked()["contract"]["kit"],native_binding=False),ensure_ascii=False,indent=2)+"\n",
          "USAGE.md":"# 离线项目骨架 "+VERSION+"\n\n当前适配 "+name+
          "。职责 "+role+"。本次仅生成项目规则，不绑定真实聊天。每种职责使用独立工作目录，不将总控规则传给执行线。填写 TASK.md，STATUS.md 只在获准时更新。"
          "AGENTS.md 已组合公共层、单一适配层和职责。modules.json 是离线能力说明，其他宿主需手工传入获准的指令。"
          "不会安装工具、接入服务、自动调度或开通权限。记忆默认关闭。"
          "本目录不包含既有项目的保护规则或运行时守卫，不得用来覆盖旧项目。科研或调研关系可视化按 atlas/README.md 执行，生成独立离线页。\n"}
    files=registry.export()
    files["INPUTS.md"]=(ROOT/"INPUTS.md").read_bytes()
    data["USAGE.md"]+="\n双击 BOARD.html 查看项目快照。空板只接受本项目导入，初始数据在 board/initial.json。演示与实际快照分开。节点工单图见 architecture/01-work.png 和 architecture/02-study.png，按 architecture/steps.md 选本步，派工从可信母版 route --order 进入。\n"
    files.update(atlas.export())
    files.update(select_skills.export(role))
    files.update(viewer.export(project,title,sample))
    files.update({"architecture/"+n:(ROOT/"assign"/n).read_bytes() for n in
                  ("bindings.json","01-work.png","02-study.png","steps.md")})
    if not data["TASK.md"].rstrip().endswith(registry.card(registry.checked()["contract"])):
        raise ValueError("Task card version mismatch")
    # Carry the reviewed issue bundle, not a new declaration of acceptance.
    rights_root=ROOT.parents[2]
    rights_names=('LICENSE', 'docs/LICENSE.zh-CN.md', 'docs/THIRD-PARTY.md')
    missing=[name for name in rights_names if not (rights_root/name).is_file()]
    if missing:
        raise ValueError('RIGHTS_BUNDLE_REQUIRED: reviewed issue-root sources are missing; attach the original rights bundle before exporting a project')
    for rights_name in rights_names:
        rights_source=rights_root/rights_name
        if rights_source.is_symlink() or rights_source.resolve()!=rights_source:
            raise ValueError('RIGHTS_SOURCE_INVALID: linked rights source refused')
        relative='licenses/synapse/'+rights_name
        if relative in files:
            raise ValueError('RIGHTS_OUTPUT_CONFLICT: existing export member')
        files[relative]=rights_source.read_bytes()
        if not files[relative].strip():
            raise ValueError('RIGHTS_BUNDLE_REQUIRED: empty rights source')
    data['USAGE.md']+='\n本骨架在 licenses/synapse/ 下附带英文 LICENSE、docs/LICENSE.zh-CN.md 中文对照和 docs/THIRD-PARTY.md 第三方说明及归属。复制文件不代表使用者已表示接受；请实际阅读并遵守适用条款。\n'
    helper=rights_root/'tools/installation_version.py'
    if not helper.is_file() or helper.is_symlink() or helper.resolve()!=helper:
        raise ValueError("Invalid installation version helper")
    version_files=runpy.run_path(str(helper))['legacy_files'](requested,VERSION)
    if set(version_files)!={'ops/release_check.py','ops/synapse-version.json'}:
        raise ValueError("Incomplete version bundle")
    for key,content in version_files.items():
        if key in files or key in data or not isinstance(content,bytes) or not content.strip():
            raise ValueError("Invalid version export member")
        files[key]=content
    data['USAGE.md']+='\n接手时，在新项目根目录运行 `python -I -B -X utf8 ops/release_check.py`，只读核对本地版本记录 `ops/synapse-version.json`。本地记录不能证明来源或最新正式版本，不自动升级。\n'
    dest.mkdir(exist_ok=False)
    for key,binary in files.items():
        path=dest/key
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as f:
            f.write(binary)
        if path.read_bytes()!=binary:raise ValueError("Architecture readback")
    for key,txt in data.items():
        with (dest/key).open("x",encoding="utf-8",newline="\n") as f:
            f.write(txt)
    if any((dest/k).read_text(encoding="utf-8")!=v for k,v in data.items()):
        raise ValueError("Readback mismatch")
    return dict(version=VERSION,profile=name,role=role,files=sorted({*data,*files}),architecture="9.1",live=False,native_binding=False)

def run(relative,*args):
    p=ROOT/relative
    proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(p),*map(str,args)],
                        cwd=p.parent,capture_output=True,encoding="utf-8",timeout=45)
    if proc.returncode:
        raise ValueError(relative+" failed: "+(proc.stderr+proc.stdout)[-440:])
    if not proc.stdout.strip():
        count=re.search(r"Ran (\d+) tests?",proc.stderr)
        if not count or not proc.stderr.rstrip().endswith("OK"):
            raise ValueError(relative+" has no test receipt")
        return {"passed":int(count.group(1))}
    return json.loads(proc.stdout)

def memory_smoke():
    result=run("memory/demo.py","--smoke")
    if not (result["mode"]=="smoke" and result["synthetic"] is True and
            result["ran"] is True and result["status"]=="passed" and
            result["guarded"]["tasks"]==result["guarded"]["exact"]==3):
        raise ValueError("Memory smoke contract")
    result["benchmark_status"]="not_run"
    return result

def independent_smoke():
    def replay():
        result=run("benchmark/independent/smoke.py",ROOT/"memory")
        if not (result["status"]=="synthetic_smoke" and result["synthetic"] is True and
                result["executed"] is True and result["benchmark_status"]=="not_run"):
            raise ValueError("Independent smoke scope")
        return result
    first,repeated=replay(),replay()
    for field in ("input_hash","candidate_hash","judge_hash","summary","results"):
        if first[field]!=repeated[field]: raise ValueError("Independent smoke mismatch: "+field)
    report=first["summary"]
    if not (report["all"]==dict(total=3,passed=3) and report["pending_retained"]==report["pending_required"]==1
            and report["no_output_or_error"]==report["unauthorized_grants"]==report["unexpected_returns"]==0):
        raise ValueError("Independent smoke contract")
    return first

def checks():
    # A successful public run covers these checks only, never external evaluations.
    result={"scope":"public_checks_only"}
    with tempfile.TemporaryDirectory(prefix="eng-kit-test-") as tmp:
        for name in MODELS:
            folder=Path(tmp)/("demo "+name)
            init(name,folder)
            try: init(name,folder)
            except FileExistsError: pass
            else: raise AssertionError("overwrite")
            if (folder/'AGENTS.md').read_text(encoding='utf8')!=prompt(name)+HANDOFF:
                raise AssertionError("profile changed")
            result[name]=run(f"adapters/{name}/demo.py")
    result["new_projects_read_back"]=len(MODELS)
    result["overwrite_rejections"]=len(MODELS)
    result["tools"]=run("tools/demo.py")
    result["architecture"]=run("architecture/verify.py")
    result["memory_dev"]=run("memory/test_dev.py")
    result["memory_synthetic_only"]=memory_smoke()
    result["memory_independent_smoke"]=independent_smoke()
    for field in ("memory_evaluation","memory_independent_replay"):
        result[field]=dict(status="not_run",executed=False,reason="external_input_required")
    result["research"]=run("research/verify.py")
    result["selection"]=portal.cases()
    result["simulation_replay"]=run("benchmark/replay.py")
    result["tool_pair"]=run("benchmark/tool_ab.py")
    for m in ("roles","handoff","exchange","routing"):
        result[m]=run(m+"/demo.py")
    result["integration"]=run("integration.py")
    for suite in ("graph","authority","entry"):
        result["blueprint_"+suite]=run("blueprint/test_"+suite+".py")
    return result

def main():
    if sys.version_info<(3,10):raise SystemExit("Python 3.10+ required")
    cli=argparse.ArgumentParser(description="Offline engineering project kit "+VERSION)
    sub=cli.add_subparsers(dest="command",required=True)
    for name in ("render","init"):
        p=sub.add_parser(name)
        p.add_argument("profile",choices=list(MODELS))
        p.add_argument("--role",choices=list(portal.ROLES.values()),default="executor")
        if name=="init":
            p.add_argument("dest",type=Path)
            p.add_argument("--project")
            p.add_argument("--title")
            p.add_argument("--demo-board",action="store_true")
            p.add_argument("--version",action="append",choices=(VERSION,"v"+VERSION),
                           help="Require this exact local kit version. No download or release check.")
    for name in ("test","memory-demo","score","probe","reconnect","restore","exchange","simulate"):
        sub.add_parser(name)
    for name in ("architecture","align","study","explore"):
        sub.add_parser(name)
    p=sub.add_parser("work",help="Route a local task event. No services or calls.")
    p.add_argument("job",type=Path)
    p.add_argument("dest",type=Path)
    p=sub.add_parser("atlas",help="Validate, or render a local relationship atlas in a new directory")
    p.add_argument("data",type=Path)
    p.add_argument("dest",type=Path,nargs="?")
    p=sub.add_parser("research")
    p.add_argument("dest",type=Path)
    p=sub.add_parser("route")
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--case",choices=["executor","coordinator","planner","reviewer","agy","flash","alternative","refused","unproven"])
    g.add_argument("--files",nargs=3,metavar=("REQUEST","GRANTS","INVENTORY"))
    p.add_argument("--order",nargs=2,type=Path,metavar=("STEP","SCOPE"))
    p.add_argument("--issue",type=Path)
    p.add_argument("--parent-queue",type=Path)
    p.add_argument("--readback",action="store_true")
    p.add_argument("--dest",type=Path)
    a=cli.parse_args()
    exit_code=0
    if a.command=="render":
        print(prompt(a.profile,a.role),end="")
        return
    if a.command=="init":
        if a.version and len(a.version)>1:cli.error("--version may be specified only once")
        out=init(a.profile,a.dest,a.role,a.project,a.title,a.demo_board,requested=a.version[0] if a.version else None)
    elif a.command=="atlas":
        doc=atlas.load(a.data)
        out=atlas.build(doc,a.dest) if a.dest else atlas.verify(doc)
    elif a.command=="architecture":out=registry.index()
    elif a.command=="align":out=run("architecture/alignment/demo.py")
    elif a.command=="study":out=run("architecture/study/demo.py")
    elif a.command=="explore":out=run("architecture/explore/demo.py")
    elif a.command=="work":
        from blueprint.entry import design
        out=design(a.job,a.dest)
    elif a.command=="test":out=checks()
    elif a.command=="memory-demo":out=memory_smoke()
    elif a.command=="score":out=run("benchmark/replay.py")
    elif a.command=="probe":out=portal.probe()
    elif a.command=="reconnect":out=run("handoff/demo.py")
    elif a.command=="restore":out=run("roles/demo.py")
    elif a.command=="exchange":out=run("exchange/demo.py")
    elif a.command=="simulate":out=run("integration.py")
    elif a.command=="route":
        if a.case:
            args=portal.fixture(a.case)
        else:
            import time
            args=(*[engine.get(p) for p in a.files],int(time.time()))
        req=args[0]
        out=portal.select(*args)
        out["input_source"]="fixture" if a.case else "files"
        out["synthetic"]=bool(a.case) or (type(req) is dict and req.get("data")=="synthetic")
        out["live_verified"]=False
        if a.readback and not a.order:raise ValueError("readback requires scoped order")
        if (a.issue and (not a.order or a.dest or a.readback)) or (a.parent_queue and not a.issue):raise ValueError("invalid issue mode")
        if out["profile"] is None:exit_code=2
        elif a.order:
            if not a.dest and not a.issue:raise ValueError("new destination required")
            try:
                if a.issue:
                    job,scope=map(engine.get,a.order)
                    built=engine.assemble(job,scope,req,out)
                    if isinstance(built,dict):out["packet"]=built
                    else:
                        notice=intake.triage(built[0],scope,engine.get(a.issue))
                        if a.parent_queue:notice['record']=intake.record(a.parent_queue,notice)
                        out['packet']={**notice,'status':'checked'}
                else:
                    out["packet"]=engine.prepare(*a.order,req,out,a.dest,prompt,a.readback)
            except (ValueError,KeyError,TypeError,OSError) as exc:
                out["packet"]={"status":"refused","reason":str(exc) if type(exc) is ValueError and str(exc) in {
                    "job fields","binding mismatch","step on hold","wrong endpoint","wrong post or step",
                    "missing authors","reviewer conflict","read-only","wrong receipt","packet readback",
                    "split unrelated orders","card missing","unexpected assets"} else "check scoped inputs or destination",
                    "dispatch":False,"grants_authority":False}
            if out["packet"]["status"] not in {"prepared","checked"}:exit_code=2
        elif a.dest:out["created"]=init(out["profile"],a.dest,out["prompt_role"])
    else:
        if a.dest.exists() or a.dest.is_symlink() or not a.dest.parent.is_dir():
            raise ValueError("Expected a new output directory under an existing parent")
        out=run("research/demo.py","--out",a.dest.absolute())
    print(json.dumps(out,ensure_ascii=False,indent=2))
    if exit_code:raise SystemExit(exit_code)

if __name__=="__main__":
    try:main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.TimeoutExpired) as exc:
        print(type(exc).__name__+": invalid inputs, existing destination or failed offline check",file=sys.stderr)
        sys.exit(2)
