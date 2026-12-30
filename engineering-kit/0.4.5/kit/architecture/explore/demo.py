"""Bounded local search and numerical evaluation. Does not fetch or execute source text."""
from pathlib import Path
from fractions import Fraction
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math

ROOT=Path(__file__).resolve().parent

def spec():
    return json.loads((ROOT/"plan.json").read_text("utf8"))

def stamp(data):
    return sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def rows(check=False):
    # Different powers and reversed signs for confirmation, same mix of controls.
    first=60 if check else 56
    sign=-1 if check else 1
    cases=[(sign*2**p,i,-sign*2**p)*4 for p in range(first,first+3) for i in (1,2,3)]
    cases.extend([(i,2,-i)*4 for i in ((10,12,15) if check else (4,6,8))])
    return cases

def left(xs):
    acc=0.
    for v in xs:acc+=float(v)
    return acc

def aggr(xs,width):
    return left(left(xs[j:j+width]) for j in range(0,len(xs),width))

def score(method,seq):
    answers=[method(row) for row in seq]
    hit=[i for i,(x,row) in enumerate(zip(answers,seq)) if x==sum(row)]
    return dict(matches=len(hit),total=len(seq),correct_rows=hit,answers=answers,inputs=stamp(seq))

def run(available=True, budget=None, compare_metric=None):
    s=spec()
    limit=s["budget"] if budget is None else budget
    if type(limit) is not int or not 0<=limit<=s["budget"]:raise ValueError("invalid local budget")
    dev=rows()
    receipt={k:s[k] for k in ("project","target","task","round","version","metric","baseline")}
    receipt.update(synthetic=True,live=False,network=False,dispatch=False,published=False,plan=stamp(s),
                   budget=limit,spent=0,signals=[],trials=[],branches={},checks={},pending=[],
                   decision={"action":"unknown","novelty":"not_established","executable":False})
    def stop(reason):
        receipt["pending"].append(reason)
        return receipt
    def fits(n):
        return receipt["spent"]+n<=limit
    for w in s["widths"]:
        if not fits(len(dev)):return stop("budget")
        receipt["trials"].append(dict(width=w,**score(lambda row:aggr(row,w),dev)))
        receipt["spent"]+=len(dev)
    results=[x["matches"] for x in receipt["trials"]]
    if len(results)!=3 or len(set(results))!=1 or results[0]>=len(dev):
        return stop("no_plateau_trigger")
    receipt["signals"].append(dict(kind="plateau",at="R07",detail=results))
    receipt["diagnosis"]={"measurement":"is input precision already lost?",
                          "implementation":"does changing the reduction order restore the small terms?"}
    terms={"float","order","failure","partial"}
    cards=[c for c in s["cards"] if (available or c["kind"]=="negative") and
           c["withdrawn"] is False and c["original"] is True and set(c["match"])<=terms]
    missing=sorted({"paper","method","negative"}-{c["kind"] for c in cards})
    receipt["search"]=dict(queries=sorted(terms),known=[c["id"] for c in cards],
                           limits=[c["limit"] for c in cards],unknown=missing)
    if missing:return stop("insufficient_sources")
    if not fits(3*len(dev)):return stop("budget")
    # Each branch returns values only. Single parent writes the combined receipt.
    tests={
        "input":"Loss before arithmetic predicts that exact summation of the converted inputs still fails.",
        "order":"Order loss predicts recovery if the opposite large terms are combined first.",
        "partials":"Tracking partial sums should recover all small terms on these rows."}
    ops={"input":lambda row:int(sum(Fraction.from_float(float(x)) for x in row)),
         "order":lambda row:left(sorted(row,key=abs,reverse=True)),
         "partials":lambda row:math.fsum(map(float,row))}
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs={k:pool.submit(score,func,dev) for k,func in ops.items()}
        for k,job in jobs.items():
            receipt["branches"][k]=dict(prediction=tests[k],**job.result())
    receipt["spent"]+=3*len(dev)
    if not all(x["matches"]==len(dev) for x in receipt["branches"].values()):
        return stop("not_distinguished")
    if compare_metric is not None and compare_metric!=s["metric"]:
        receipt["decision"]["action"]="rebaseline"
        return stop("changed_metric")
    confirm=rows(True)
    if not fits(2*len(confirm)):return stop("budget")
    checks=receipt["checks"]
    checks["baseline"]=score(left,confirm)
    checks["candidate"]=score(ops["partials"],confirm)
    receipt["spent"]+=2*len(confirm)
    if (checks["candidate"]["matches"]==len(confirm)>checks["baseline"]["matches"] and
            checks["baseline"]["inputs"]==checks["candidate"]["inputs"]):
        receipt["decision"].update(action="switch",scope="these synthetic rows only",candidate="math.fsum")
    else:return stop("failed_confirmation")
    receipt["pending"].append("external_validity_unverified")
    return receipt

if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
