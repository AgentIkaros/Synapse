"""Offline role-aware profile assembly. No agent, shell or service is launched."""
from pathlib import Path
import json
import shutil
import time
from routing import choose, example
from assign import intake

BASE=Path(__file__).resolve().parent
ROLES={"execute":"executor","orchestrate":"coordinator","architecture":"planner","audit":"reviewer"}
PLATFORMS={"codex":"astra","dsh":"deepseek","agy":"agy"}

def probe():
    """Report presence only; credentials, executable paths and command output stay private."""
    return {"observed_at":int(time.time()),"mode":"presence-only","dispatch":False,"authority":False,
            "entries":[{"harness":h,"on_path":bool(shutil.which(h)),"template":p,
                        "model":None,"effort":None,"quota":None,"no_paid":None} for h,p in PLATFORMS.items()]}

def response(reason):
    return dict(reason=reason,profile=None,role=None,model=None,effort=None,dispatch=False)

def select(request,grants,caps,now):
    """An ordered approved list is supplied by a trusted coordinator. No implicit fallback."""
    if not isinstance(request,dict) or not isinstance(grants,list) or not grants:
        return response("missing_grant")
    if intake.blocked_tools(request):return response("parent_only")
    if type(caps) is not list or any(type(entry) is not dict for entry in caps):
        return response("capabilities")
    if len(grants)>3 or any(type(g) is not dict for g in grants):return response("invalid_grant")
    if "profile" in request and request["profile"] not in PLATFORMS.values():return response("profile")
    requested=request.get("profile")
    explicit=any(k in request for k in ("profile","model","effort"))
    if explicit and len(grants)!=1:return response("pinned_only")
    # Validate each approved expansion against the exact same request, including actor and version.
    profiles=set()
    candidates=[]
    for g in grants:
        p=g.get("profile")
        if type(p) is not str or p not in PLATFORMS.values() or p in profiles:
            return response("invalid_grant")
        if requested is not None and requested!=p:return response("pin")
        profiles.add(p)
        r=dict(request,profile=p)
        if g.get("approved") is not True or set(g)!=(set(r)|{"approved","expires_at"}) or any(g[k]!=v for k,v in r.items()):
            return response("grant_mismatch")
        candidates.append((r,g))
    if len(candidates)>1 and request.get("role")!="execute":return response("fixed_role")
    skipped=[]
    for r,g in candidates:
        pick=choose(r,caps,g,now)
        if pick.get("profile"):
            return {**pick,"prompt_role":ROLES[r["role"]],"skipped":skipped,
                    "dispatch":False,"native_binding":False}
        if explicit or pick["reason"] not in ("stale","unverified","unsupported","budget","missing_or_ambiguous"):
            return {**pick,"skipped":skipped}
        skipped.append({"profile":r["profile"],"reason":pick["reason"]})
    return {**response("no_eligible_profile"),"skipped":skipped}

def fixture(name):
    """Self-contained examples only. Never use as an authorization service."""
    request,caps,_,now=example()
    common={k:v for k,v in request.items() if k not in ("profile","model","effort")}
    profiles=["astra"]
    if name in ("coordinator","planner","reviewer"):
        common.update(role={"coordinator":"orchestrate","planner":"architecture","reviewer":"audit"}[name],
                      author="line-1",actor={"coordinator":"lead","planner":"designer","reviewer":"independent"}[name])
    elif name=="flash":
        common.update(data="redacted");profiles=["deepseek"]
    elif name=="agy":
        profiles=["agy"];common.update(profile="agy")
    elif name=="alternative":
        profiles=["astra","deepseek"];caps=[q for q in caps if q["harness"]=="dsh"]
    elif name=="refused":
        common.update(profile="astra");caps=[]
    elif name=="unproven":
        caps[0]["no_paid"]=None
    elif name!="executor":raise ValueError("unknown example")
    grants=[dict(common,profile=p,approved=True,expires_at=now+60) for p in profiles]
    return common,grants,caps,now

def saved(request_file,approval_file,inventory_file):
    # Each path is a single trusted local input. There is no discovery or directory walk.
    def get(p):
        path=Path(p)
        if not path.is_file() or path.is_symlink() or path.stat().st_size>65536:
            raise ValueError("expected one small, regular host-provided JSON file")
        return json.loads(path.read_text("utf-8-sig"))
    return select(get(request_file),get(approval_file),get(inventory_file),int(time.time()))

def roles_text(role):
    if role not in ROLES.values():raise ValueError("unknown role")
    return (BASE/"prompts"/(role+".md")).read_text("utf8").strip()

def cases():
    expects={"executor":"astra","coordinator":"astra","reviewer":"astra","planner":"astra","flash":"deepseek",
             "agy":"agy","alternative":"deepseek","refused":None,"unproven":None}
    got={}
    for case,want in expects.items():
        result=select(*fixture(case))
        if result["profile"]!=want or result["dispatch"]:raise ValueError("case failed: "+case)
        got[case]=result
    req,approved,caps,now=fixture("alternative")
    if select(req,[approved[0]],caps,now)["profile"] is not None:raise ValueError("unapproved fallback")
    if select(dict(req,task="new"),approved,caps,now)["profile"] is not None:raise ValueError("grant mismatch")
    if select(dict(req,model="deepseek-flash"),approved,caps,now)["profile"] is not None:raise ValueError("pin changed")
    if select(req,[],caps,now)["profile"] is not None:raise ValueError("missing approval")
    return dict(outcomes=got,additional_refusals=4,synthetic=True)
