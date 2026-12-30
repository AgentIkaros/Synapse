"""Small bounded search on hypothetical mismatches, before any scenario is revealed."""
import sys
from pathlib import Path
from itertools import combinations
import json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import simulate as s

def subsets(ids):
    for n in range(len(ids)+1):
        yield from combinations(ids,n)

def prepare(f):
    # Drop actual mismatches before planning. No test observations are used here.
    return {k:f[k] for k in ("slots","contract","branches","merge","host","version","intake_probes")}

def choose(plan, slots, max_slip=0, max_waste=None):
    """Keep the current dispatcher. Only choose which drafts it may start early."""
    s.need("scenarios" not in plan, "outcomes must not be supplied")
    s.need(type(max_slip) is int and max_slip>=0, "slip")
    s.need(max_waste is None or type(max_waste) is int and max_waste>=0, "waste")
    ids=sorted(b["id"] for b in plan["branches"])
    s.need(0<len(ids)<=5,"small offline fixture only")
    base={b["id"]:b["assumed_version"] for b in plan["branches"]}
    states={str(i):{"slots":slots,"versions":{k:base[k]+("-alt" if k in flips else "") for k in ids}}
            for i,flips in enumerate(subsets(ids))}
    sandbox=dict(plan,scenarios=states)
    waiting=s.simulate(sandbox,"0","wait")
    if waiting["status"]!="merged":
        return {"status":"hold","blocked":waiting["blocked"]}
    rows=[]
    for early in subsets(ids):
        trials=[s.simulate(sandbox,i,"early",early_ids=set(early)) for i in states]
        if any(r["status"]!="merged" for r in trials):
            continue
        worst=max(r["total"] for r in trials)
        waste=max(r["rework"] for r in trials)
        fits=(worst<=waiting["total"]+max_slip and (max_waste is None or waste<=max_waste))
        rows.append(dict(early=list(early),unchanged=trials[0]["total"],worst=worst,
                         worst_waste=waste,admissible=fits))
    choices=[r for r in rows if r["admissible"]]
    if not choices:
        return {"status":"hold","blocked":["bounds"]}
    best=min(choices,key=lambda r:(r["unchanged"],r["worst"],r["worst_waste"],len(r["early"]),r["early"]))
    return dict(status="plan",slots=slots,wait=waiting["total"],max_slip=max_slip,max_waste=max_waste,
                states=len(states),options=rows,selected=best)

def run():
    f=s.load()
    plans={str(n):choose(prepare(f),n) for n in sorted({case["slots"] for case in f["scenarios"].values()})}
    actual={}
    for scenario,spec in f["scenarios"].items():
        allow=plans[str(spec["slots"])]["selected"]["early"]
        r=s.simulate(f,scenario,"early",early_ids=set(allow))
        actual[scenario]={k:r[k] for k in ("ready","contract_ready","merge_start","merge_duration",
            "queue","rework","total","conflict_rejections","permission_rejections","duplicates","peak","status")}
        actual[scenario]["early"]=allow
    return dict(synthetic=True,unit=f["unit"],plans=plans,replay=actual)

if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
