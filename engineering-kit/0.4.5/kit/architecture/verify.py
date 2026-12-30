"""Read-only workflow verification. Requires only the Python 3.10+ standard library."""
from copy import deepcopy
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from check import need, validate, unique, invalid_constant

RUN_DATA={}
def read(name):
    if name in RUN_DATA:return RUN_DATA[name]
    return json.loads((ROOT/name).read_text(encoding="utf-8-sig"),
                      object_pairs_hook=unique,parse_constant=invalid_constant)

def run(name,*args):
    f=ROOT/name
    r=subprocess.run([sys.executable,"-I","-B","-X","utf8",f.name,*args],
                     cwd=f.parent,capture_output=True,encoding="utf8",timeout=45)
    if r.returncode:
        raise ValueError(name+" failed\n"+r.stdout+r.stderr)
    return r.stdout+r.stderr

def mutations(original):
    changes=[
        ("foreign_port","A06",dict(dst="E22.missing")),
        ("bad_direction","A06",dict(src="E06.i")),
        ("wrong_payload","A13",dict(payload="工单")),
        ("implicit_cycle","A13",dict(loop=None)),
        ("missing_loop","A14",dict(loop="L0")),
        ("hardening","A31",dict(kind="data")),
        ("status_to_control","A06",dict(kind="status")),
        ("authority_removed","A21",dict(kind="control")),
        ("unbound_crosslink","X02",dict(dst="E06.i")),
        ("missing_gate","B17",dict(gate=""))]
    passed=[]
    for name,key,fields in changes:
        doc=deepcopy(original)
        next(e for e in doc["edges"] if e["id"]==key).update(fields)
        try:
            validate(doc)
        except ValueError:
            passed.append(name)
        else:
            raise ValueError("accepted change "+name)
    for name,keys,value in [
            ("count_draft",("gates","E06","provisional_is_verified"),True),
            ("force_scores",("routing","universal_score"),True),
            ("auto_release",("gates","E15","actual_publish"),True),
            ("rewrite_method",("methods",0,"name"),"替换"),
            ("wrong_edition",("version",),"7.0")]:
        doc=deepcopy(original)
        ref=doc
        for k in keys[:-1]:
            ref=ref[k]
        ref[keys[-1]]=value
        try:
            validate(doc)
        except ValueError:
            passed.append(name)
        else:
            raise ValueError("accepted change "+name)
    return passed

def figures():
    sheets={}
    for name in ("01-collaboration","02-research","03-conversation-topology"):
        raw=(ROOT/(name+".png")).read_bytes()
        need(raw[:8]==b"\x89PNG\r\n\x1a\n" and raw[12:16]==b"IHDR" and raw[-8:-4]==b"IEND",name+" PNG")
        w,h=struct.unpack(">II",raw[16:24])
        need((w,h)==(5400,3625),"dimensions")
        sheets[name]=dict(width=w,height=h,geometry="separate browser check")
    return sheets

def times(doc):
    f=read("schedule/fixture.json")
    need(doc["branches"]==dict(notes="E23",sketch="E24",stub="E25",fixture="E26",contract="E05"),"branch map")
    ids={b["id"] for b in f["branches"]}
    need(ids|{f["contract"]["id"]}==set(doc["branches"]),"fixture branches")
    s=read("schedule/result.json")
    sel=read("schedule/selected.json")
    rows={}
    for name,variants in s["scenarios"].items():
        summary={}
        for k,r in variants.items():
            events=r["timeline"]
            need(r["status"]=="merged" and r["peak"]<=r["slots"],name)
            need(r["merge_start"]+r["merge_duration"]==r["total"],"merge")
            need(set(r["verified"])==ids and max(r["verified"].values())<=r["merge_start"],"evidence")
            need(all(e["start"]>=r["contract_ready"] for e in events if e["phase"]=="check"),"early verification")
            need(sum(e["start"]-e["ready"] for e in events)==r["queue"],"queue")
            need(all(len({e["writer"] for e in events if e["id"]==b})==1 for b in ids),"owner")
            need((r["conflict_rejections"],r["permission_rejections"],r["duplicates"])==(2,2,1),"rejections")
            summary[k]=r["total"]
        need(variants["early"]["slots"]==variants["wait"]["slots"],"unpaired")
        summary["bounded"]=sel["replay"][name]["total"]
        need(summary["bounded"]<=summary["wait"],"bounded replay")
        rows[name]=summary
    return rows

def main():
    doc=read("workflow.json")
    counts=validate(doc)
    need(json.loads(run("interfaces.py","--verify"))["table_matches"],"interfaces")
    tests={}
    for suite in ("test_roles.py","test_topology.py","methods/test_route.py","schedule/test_schedule.py","schedule/test_select.py",
                  "alignment/test_alignment.py","study/test_study.py","explore/test_explore.py"):
        report=run(suite)
        n=re.search(r"Ran (\d+) tests?",report)
        need(n and report.rstrip().endswith("OK"),suite)
        tests[suite]=int(n.group(1))
    for src,stored in (("alignment/demo.py","alignment/result.json"),("study/demo.py","study/result.json"),
                       ("explore/demo.py","explore/result.json"),("roles.py","evidence/roles.json"),("methods/route.py","methods/result.json"),
                       ("schedule/simulate.py","schedule/result.json"),("schedule/select_work.py","schedule/selected.json")):
        RUN_DATA[stored]=json.loads(run(src))
        need(RUN_DATA[stored]==json.loads(run(src)),stored+" non-repeatable")
    c=doc["contract"]
    need(c==read("contract.json"),"contract drift")
    study=read("study/result.json")
    ids={x["id"] for x in doc["nodes"]}
    cases=study["cases"]
    need(set(study["fields"])==set(c["binding"]+c["study"]+c["explore"]+["pending","evidence"]),"study fields")
    need({s["kind"] for item in cases for s in item["signals"]}==set(c["signals"]),"trigger registry")
    need({x["status"] for x in cases}<=set(c["states"]["study"]),"study states")
    need(all(set(x["trace"])<=ids for x in cases),"unknown node")
    need(all(not x.get("next_round",{}).get("executable") for x in cases),"autonomous launch")
    source=read("sources/sources.json")["sources"]
    need(len({x["id"] for x in source})==len(source),"source ids")
    refs=(ROOT/"sources/README.md").read_text("utf8")
    need(all(set(x["nodes"])<=ids and x["url"] in refs and x["location"] and x["limit"] for x in source),"sources")
    align=read("alignment/result.json")["cases"]
    need(all(x["state"] in c["states"]["alignment"] and set(x["path"])<=ids for x in align.values()),"alignment states")
    need(all(not x["completed"] and not x["external_actions"] for x in align.values()),"simulated only")
    return dict(circuit=counts,tests=tests,test_count=sum(tests.values()),study_cases=len(cases),
                alignment_cases=len(align),primary_references=len(source),
                rejected_changes=mutations(doc),sheets=figures(),synthetic_ticks=times(doc),
                reran_python=True,reran_browser=False,production_actions=0)

if __name__=="__main__":
    print(json.dumps(main(),ensure_ascii=False,indent=2))
