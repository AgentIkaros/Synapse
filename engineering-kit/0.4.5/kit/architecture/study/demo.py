"""Offline examples only. No service calls, real registration or external data."""
from copy import deepcopy
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

FIELDS = ("project", "target", "task", "round", "version", "sources", "risks", "alternatives",
          "methods", "plan", "monitor", "checks", "outcomes", "deviations", "pending", "evidence",
          "signals", "diagnosis", "search", "branches", "baseline", "metric", "decision")
LOCK = ("project", "target", "task", "round", "version", "sources", "risks", "alternatives",
        "methods", "plan", "baseline", "metric")
RECIPES = {"theory": ["M02"], "qualitative": ["M09"], "mixed": ["M06", "M09", "M10"]}
CATALOG = Path(__file__).resolve().parent.parent / "methods" / "methods.json"


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def catalog():
    return {row["id"]:row for row in json.loads(CATALOG.read_text(encoding="utf-8-sig"))["methods"]}


def prerequisites(r):
    return {k:r[k] for k in LOCK}


def observations(kind):
    if kind == "theory":
        return {"lemma": "equal neighbours add no transition; deleting one preserves both outer labels",
                "boundary": "a single run has zero changes; its duration is not preserved"}
    notes = ["I count state changes", "I use each repeated mark to estimate duration"]
    codes = ["duration" if "duration" in note else "changes" for note in notes]
    qualitative = {"codes":codes, "contrary":notes[1]}
    if kind == "qualitative":
        return qualitative
    raw = "AABBA"
    compact = "".join(label for label, _ in groupby(raw))
    def changes(seq):
        return sum(x != y for x,y in zip(seq,seq[1:]))
    delta = changes(compact) - changes(raw)
    loss = len(raw) - len(compact)
    return dict(**qualitative, delta=delta, lost_marks=loss,
                joint="changes preserved; duration cues lost" if delta == 0 and loss else "unresolved")


def fixture(kind="mixed"):
    """Build synthetic state with a separate reference snapshot retained before replay."""
    methods = list(RECIPES[kind])
    originals = {"prior":{"origin":"guide","text":"Runs of the same state share a label."},
                 "failure":{"origin":"incident","text":"A prior summary erased the time spent waiting."}}
    sources = [dict(id=k, origin=v["origin"], quote=v["text"], original=True,
                    query="run compression " + k, locator="line-1") for k,v in originals.items()]
    outputs = {"theory":["lemma","boundary"], "qualitative":["codes","contrary"],
               "mixed":["codes","contrary","delta","lost_marks","joint"]}[kind]
    rule = {"mixed":"retain both change counts and contrary duration cues",
            "theory":"check local deletion argument and boundary separately",
            "qualitative":"record both codes and a disconfirming excerpt"}[kind]
    r = dict(project="synthetic", target="preserve transition counts without hiding lost context",
             task=kind, round=1, version="v1", sources=sources,
             risks=[dict(failure="lost dwell time", signal="fewer marks", response="retain duration notes")],
             alternatives=dict(rival="display rather than data loss", confounder="sampling interval",
                               drift="label meanings change"),
             methods=methods, plan=dict(outputs=outputs, rule=rule, stop="pause on drift or anomaly",
                                        pilot=kind=="mixed", inputs={"theory":["axioms"],
                                        "qualitative":["texts"], "mixed":["simulation","texts"]}[kind],
                                        budget=6, required=4, recorded=1),
             deviations=[], pending=[], signals=[], diagnosis={}, search={}, branches=[],
             baseline={"id":"collapse-runs","version":"b1"},
             metric={"id":"transition-and-context","version":"m1","inputs":"same-trace"},
             decision={"action":"none", "breakthrough":False, "novelty":"not_assessed"})
    seal = fingerprint(prerequisites(r))
    host = dict(active=True, originals=originals, withdrawn=[], seal=seal, authors=["maker"],
                reviewer="examiner", inputs=list(r["plan"]["inputs"]), budget=6,
                started=3, pilot_at=2 if kind=="mixed" else None)
    r["monitor"] = dict(started=3, spent=4, drift=False, anomaly=False,
                        pilot="passed" if kind=="mixed" else "not_applicable")
    values = observations(kind)
    r["outcomes"] = [dict(id=k, status="zero" if v == 0 else "observed", value=v,
                           evidence="ref-"+k) for k,v in values.items()]
    r["evidence"] = {row["evidence"]:fingerprint([seal,row]) for row in r["outcomes"]}
    host["evidence"] = deepcopy(r["evidence"])
    r["checks"] = dict(actor="examiner", independent=True, counterexample="duration differs",
                       review="checked", seal=seal, evidence=fingerprint(r["evidence"]))
    host["inspection"] = deepcopy(r["checks"])
    host["signals"] = []
    host["deviations"] = []
    host["monitor"] = deepcopy(r["monitor"])
    return r, host


def evaluate(record, host):
    """Reconcile an offline record with its independent synthetic reference."""
    r = {k:deepcopy(record[k]) for k in FIELDS if k in record}
    trace = []
    r["trace"] = trace
    r.update(synthetic=True, registered=False, published=False, reconciled=False,
             diagnosis={}, search={}, branches=[], decision={"action":"none","breakthrough":False,
                                                            "novelty":"not_assessed"})
    def done(status, reason, pending=None):
        if pending and pending not in r["pending"]:
            r["pending"].append(pending)
        r.update(status=status, reason=reason)
        return r

    def gap(reason):
        if trace[-1] == "R14":
            trace.append("R12")
        return done("needs_evidence", reason, reason)

    def replan(reason):
        r["next_round"] = {"round":r["round"]+1, "requires_new_plan":True,
                           "reuse_as_confirmatory":False}
        r["next_round"]["executable"] = False
        return done("inconclusive", reason, "new_plan")

    if type(r.get("pending")) is not list:
        r["pending"] = []
        return done("blocked","invalid_pending")
    if host.get("active") is not True:
        return done("stopped","withdrawn_permission","recheck_permission")
    if not set(FIELDS) <= r.keys():
        return done("blocked","missing_record_fields")
    trace.append("R15")
    seen, origins = set(), set()
    for s in r["sources"]:
        key = s.get("id")
        if key in host["withdrawn"]:
            return done("stopped","withdrawn_source","replace_and_recheck")
        original = host["originals"].get(key)
        if (not original or not s.get("query") or s.get("original") is not True
                or s.get("origin") != original["origin"] or s.get("locator") != "line-1"
                or s.get("quote") != original["text"] or key in seen):
            return gap("unverified_original")
        seen.add(key)
        origins.add(original["origin"])
    if len(origins) < 2 or not {"prior","failure"} <= seen:
        return gap("missing_prior_or_failure")

    trace.append("R16")
    if not r["risks"] or any(not all(row.get(k) for k in ("failure","signal","response"))
                             for row in r["risks"]):
        return done("blocked","incomplete_premortem")
    trace.append("R17")
    plan, monitor = r["plan"], r["monitor"]
    if not all(r["alternatives"].get(k) for k in ("rival","confounder","drift")):
        return done("blocked","missing_alternative")
    if not plan["inputs"] or not set(plan["inputs"]) <= set(host["inputs"]):
        return done("blocked","unavailable_input","obtain_input")
    if not all(type(x) is int and x > 0 for x in (plan["required"],plan["budget"],host["budget"])) or not (
            plan["required"] <= plan["budget"] <= host["budget"]):
        return done("blocked","budget_unavailable")

    trace.append("R05")
    lookup = catalog()
    if r["methods"] != RECIPES.get(r["task"]) or any(
            m not in lookup or not set(lookup[m]["sources"]).intersection(plan["inputs"])
            for m in r["methods"]):
        return done("blocked","method_mismatch")
    trace.append("R06")
    outputs = plan.get("outputs")
    if (not outputs or len(outputs) != len(set(outputs)) or not plan.get("rule") or not plan.get("stop")
            or type(plan["recorded"]) is not int or type(host["started"]) is not int
            or not plan["recorded"] < host["started"]
            or monitor["started"] != host["started"] or fingerprint(prerequisites(r)) != host["seal"]):
        return done("blocked","plan_changed_or_late","freeze_new_round")
    if plan["pilot"]:
        trace.append("R18")
        if (type(host["pilot_at"]) is not int or not plan["recorded"] < host["pilot_at"] < host["started"]
                or monitor.get("pilot") != "passed"):
            if monitor.get("pilot")=="failed" and monitor==host.get("monitor"):
                trace.extend(["R07","R19"])
                r["pending"].append("R20:diagnose_pilot_before_retry")
            return done("stopped","pilot_not_passed","replan_pilot")
    elif monitor.get("pilot") != "not_applicable":
        return done("blocked","unexpected_pilot")

    trace.append("R07")
    if type(monitor.get("spent")) is not int or not 0 <= monitor["spent"] <= plan["budget"]:
        return done("stopped","budget_overrun","reconcile_cost")
    if monitor.get("drift") is not False or monitor.get("anomaly") is not False:
        if monitor==host.get("monitor"):
            trace.append("R19")
            r["pending"].append("R20:diagnose_drift_before_retry")
        return done("stopped","drift_or_anomaly","preserve_checkpoint")
    if monitor != host.get("monitor"):
        return done("stopped","monitor_mismatch","preserve_checkpoint")
    if r["signals"] != host.get("signals"):
        return done("blocked", "signal_mismatch")
    if r["signals"] and r["signals"][0].get("at") == "R07":
        return investigate(r,host,done)
    trace.append("R13")
    checks = r["checks"]
    if (checks.get("actor") in host["authors"] or checks.get("actor") != host["reviewer"]
            or checks.get("independent") is not True):
        return done("blocked","author_or_wrong_reviewer")
    if (not checks.get("counterexample") or checks.get("review") != "checked"
            or checks.get("seal") != host["seal"] or checks != host["inspection"]):
        return gap("inspection_incomplete")
    trace.append("R08")
    observed = {row["id"]:row for row in r["outcomes"]}
    matches_rule = {k:v.get("value") for k,v in observed.items()} == observations(r["task"])
    r["judgment"] = "provisional" if matches_rule else "unresolved"
    if r["signals"]:
        return investigate(r,host,done)
    trace.extend(["R09","R14"])
    r["missing_outputs"] = sorted(set(outputs)-observed.keys())
    if r["missing_outputs"]:
        return gap("unreported_outcomes")
    if len(observed) != len(r["outcomes"]) or set(outputs) != set(observed):
        return gap("duplicate_or_unplanned")
    if any(item.get("status") not in ("observed","zero","failed") or "value" not in item
           or (item["status"] == "zero") != (type(item["value"]) in (float,int) and item["value"] == 0)
           or (item["status"] == "failed" and not item.get("reason"))
           or (item["status"] != "failed" and item["value"] is None) for item in observed.values()):
        return gap("unclassified_result")
    required = {row.get("evidence"):fingerprint([host["seal"],row]) for row in observed.values()}
    if (None in required or len(required) != len(outputs) or required != r["evidence"]
            or required != host["evidence"] or fingerprint(required) != checks.get("evidence")):
        return gap("evidence_mismatch")
    if r["deviations"] != host.get("deviations"):
        return gap("deviation_mismatch")
    if r["pending"]:
        trace.append("R12")
        return done("needs_evidence", "open_items")
    r["reconciled"] = True
    if r["deviations"]:
        return replan("reported_deviation")
    if any(row["status"] == "failed" for row in observed.values()):
        return replan("reported_failure")
    if not matches_rule:
        return replan("rule_not_met")
    r["judgment"] = {"mixed":"change count unchanged, duration information lost",
                     "theory":"local run deletion preserves transitions only",
                     "qualitative":"two contrasting uses; no prevalence estimate"}[r["task"]]
    return done("archived","all_planned_results_accounted_for")


def failure_fixture():
    """Synthetic failure with a matching failure receipt, not a silent exclusion."""
    r,h = fixture()
    row = next(x for x in r["outcomes"] if x["id"] == "lost_marks")
    row.update(status="failed", value=None, reason="counter_unavailable")
    r["evidence"][row["evidence"]] = fingerprint([h["seal"],row])
    h["evidence"] = deepcopy(r["evidence"])
    r["checks"]["evidence"] = fingerprint(r["evidence"])
    h["inspection"] = deepcopy(r["checks"])
    return r,h



TRIGGERS = {
    "plateau": ("R07", "method", "three consecutive rounds below target"),
    "contradiction": ("R08", "assumption", "text and count disagree"),
    "unexpected_good": ("R08", "measurement", "unexpected perfect score"),
    "unexpected_bad": ("R08", "implementation", "unexpected reversal"),
    "noise": ("R07", "measurement", "repeat measurements unstable"),
    "insufficient_data": ("R07", "assumption", "missing sample strata"),
    "cost_imbalance": ("R07", "goal_boundary", "cost exceeds expected benefit"),
    "baseline_advanced": ("R07", "goal_boundary", "new comparator requires alignment"),
}
NOTES = {
    "paper": "Original toy study compared transitions only.",
    "failure": "Collapsing repeated marks hid elapsed time.",
    "adjacent": "A neighbouring method retains the run length.",
}


def runtime_fixture(trigger, *, reliable=True, exhausted=False, different=False):
    r,h = fixture()
    at,_,detail = TRIGGERS[trigger]
    r["signals"] = [dict(kind=trigger, at=at, detail=detail, ref="event-"+trigger)]
    h["signals"] = deepcopy(r["signals"])
    if exhausted:
        r["monitor"]["spent"] = r["plan"]["budget"]
        h["monitor"] = deepcopy(r["monitor"])
    h["library"] = {k:dict(text=v, verified=reliable, original=True, withdrawn=False)
                    for k,v in NOTES.items()}
    receipt = dict(baseline=deepcopy(r["baseline"]),metric=deepcopy(r["metric"]),
                   target=r["target"], seal=h["seal"],reviewer=h["reviewer"])
    if different:
        receipt["metric"]["version"] = "m2"
    # These are supplied observations in a state-transition fixture, not an experiment.
    responses = {
        "plateau": ("loss_reproduced","loss_recovered"),
        "unexpected_good": ("claim_refuted","omitted_context"),
        "unexpected_bad": ("replay_mismatch","implementation_fault"),
        "contradiction": ("loss_reproduced","loss_recovered"),
    }.get(trigger,("uncertain","uncertain"))
    h["receipts"] = {k:dict(receipt,branch=k,signal=trigger,observation=v,proof="review-"+k)
                     for k,v in zip(("replay","contrast"),responses)}
    return r,h


def investigate(r,h,done):
    trace = r["trace"]
    trace.append("R19")
    signal = r["signals"][0]
    key = signal.get("kind")
    if (len(r["signals"]) != 1 or key not in TRIGGERS or not signal.get("ref")
            or TRIGGERS[key][0] != trace[-2] or signal.get("at") != trace[-2]):
        return done("blocked","unbound_signal")
    trace.append("R20")
    r["diagnosis"] = dict(primary=TRIGGERS[key][1], checkpoint=h["seal"], paused=True,
        alternatives={"measurement":"is the scoring rule omitting detail?",
                      "implementation":"can the original run be replayed?",
                      "assumption":"does every use require only changes?",
                      "method":"does a run-length record recover detail?",
                      "goal_boundary":"has the comparator or cost boundary moved?"})
    trace.append("R21")
    search = dict(queries=list(NOTES),known=[],limits=["synthetic scope only"],unknown=[])
    for kind,text in NOTES.items():
        source = h.get("library",{}).get(kind,{})
        if (source.get("verified") is True and source.get("original") is True
                and source.get("withdrawn") is False and source.get("text") == text):
            search["known"].append(dict(kind=kind,quote=text,ref="origin-"+kind))
        else:
            search["unknown"].append(kind)
    r["search"] = search
    remaining = r["plan"]["budget"]-r["monitor"]["spent"]
    decision = dict(action="unknown", reason="insufficient_contrast", breakthrough=False,
                    novelty="not_established", baseline=deepcopy(r["baseline"]),
                    target=r["target"], metric=deepcopy(r["metric"]), remaining=remaining)
    if remaining < 2:
        decision["reason"] = "budget_limit"
    elif search["unknown"]:
        decision["reason"] = "originals_unavailable"
    else:
        trace.append("R22")
        r["branches"] = [
            dict(id="replay",test="independent replay on original trace",discriminates="measurement vs implementation"),
            dict(id="contrast",test="retain run lengths on same trace",discriminates="assumption vs loss of context")]
        trace.append("R23")
        observations = []
        changed, incomplete = False, False
        proofs=[h.get("receipts",{}).get(x["id"],{}).get("proof") for x in r["branches"]]
        unique=all(type(v) is str and v.strip() for v in proofs) and len(set(proofs))==len(proofs)
        for branch in r["branches"]:
            data = h.get("receipts",{}).get(branch["id"],{})
            if (not unique or not data.get("proof") or not data.get("observation") or data.get("seal") != h["seal"]
                    or data.get("branch") != branch["id"] or data.get("signal") != key
                    or not data.get("baseline") or not data.get("metric")
                    or data.get("target") != r["target"] or data.get("reviewer") != h["reviewer"]
                    or data.get("reviewer") in h["authors"]):
                incomplete = True
                branch["state"] = "unverified"
                continue
            if data.get("metric") != r["metric"] or data.get("baseline") != r["baseline"]:
                changed = True
                branch["state"] = "not_comparable"
                continue
            branch.update(state="checked",proof=data["proof"], observation=data["observation"])
            observations.append(data["observation"])
        decision["remaining"] -= 2
        if incomplete or (not changed and len({b.get("proof") for b in r["branches"]}) != 2):
            decision["reason"] = "unverified_branch"
        elif changed or key == "baseline_advanced":
            decision.update(action="rebaseline",reason="new_comparison_version")
        elif observations == ["loss_reproduced","loss_recovered"]:
            decision.update(action="switch",reason="test_run_lengths")
        elif observations in (["claim_refuted","omitted_context"], ["replay_mismatch","implementation_fault"]):
            decision.update(action="retain",reason="counterexample_requires_repair")
    trace.extend(["R24","R12"])
    decision["executable"] = False
    r["decision"] = decision
    decision["record"] = fingerprint([h["seal"],r["signals"],r["diagnosis"],search,r["branches"]])
    if decision["action"] != "unknown":
        if (len(r["outcomes"]) != len(r["plan"]["outputs"])
                or set(v["id"] for v in r["outcomes"]) != set(r["plan"]["outputs"])
                or any(h["evidence"].get(row.get("evidence")) != fingerprint([h["seal"],row])
                       for row in r["outcomes"]) or r["evidence"] != h["evidence"]
                or r["deviations"] != h["deviations"]):
            decision.update(action="unknown",reason="incomplete_ledger")
            return done("needs_evidence","incomplete_ledger","resolve_ledger")
        trace.append("R02")
        r["next_round"] = dict(round=r["round"]+1, requires_new_plan=True, version="v2",
                               reuse_as_confirmatory=False, original_target=r["target"],
                               executable=False,requires_new_budget=decision["remaining"] == 0)
        return done("planned",decision["reason"],"independent_next_round")
    trace.append("R14")
    expected = set(r["plan"]["outputs"])
    actual = [v["id"] for v in r["outcomes"]]
    if (len(actual) != len(expected) or set(actual) != expected or r["evidence"] != h["evidence"]
            or any(r["evidence"].get(row.get("evidence")) != fingerprint([h["seal"],row])
                   for row in r["outcomes"]) or r["deviations"] != h["deviations"]):
        trace.append("R12")
        return done("needs_evidence","incomplete_unknown_ledger","resolve_ledger")
    r["reconciled"] = True
    return done("inconclusive",decision["reason"],"unresolved_signal")


def run():
    cases = []
    def add(name, record, host, expected):
        result = evaluate(record,host)
        if result["status"] != expected:
            raise AssertionError(name)
        cases.append(dict(name=name, **result))
        return cases[-1]

    for kind in RECIPES:
        add(kind,*fixture(kind),"archived")
    r,h = fixture()
    zero = next(x for x in r["outcomes"] if x["id"] == "delta")
    r["outcomes"].remove(zero)
    gap = add("missing_zero",r,h,"needs_evidence")
    r["outcomes"].append(zero)
    recovered = add("restored_zero",r,h,"archived")
    recovered["supplements"] = {"from":gap["name"], "restored":zero["evidence"],
                                "unchanged_plan":h["seal"]}
    r,h = fixture()
    r["sources"][0]["original"] = False
    add("secondary_only",r,h,"needs_evidence")
    r,h = fixture()
    h["withdrawn"] = ["failure"]
    add("withdrawn_source",r,h,"stopped")
    r,h = fixture()
    h["active"] = False
    add("revoked",r,h,"stopped")
    r,h = fixture()
    r["monitor"]["drift"] = True
    add("drift",r,h,"stopped")
    r,h = fixture()
    h["budget"] = 1
    add("short_budget",r,h,"blocked")
    r,h = fixture()
    r["checks"]["actor"] = h["authors"][0]
    add("self_review",r,h,"blocked")
    r,h = fixture()
    r["deviations"] = ["changed_sampling_interval"]
    h["deviations"] = list(r["deviations"])
    add("declared_deviation",r,h,"inconclusive")
    add("declared_failure",*failure_fixture(),"inconclusive")
    for signal in TRIGGERS:
        add(signal,*runtime_fixture(signal),"planned" if signal in ("plateau","unexpected_good",
            "unexpected_bad","contradiction","baseline_advanced") else "inconclusive")
    add("unreliable_material",*runtime_fixture("plateau",reliable=False),"inconclusive")
    add("no_budget",*runtime_fixture("plateau",exhausted=True),"inconclusive")
    add("metric_changed",*runtime_fixture("plateau",different=True),"planned")
    return dict(ok=True, synthetic=True, published=False, registered=False,
                fields=list(FIELDS), cases=cases, counts={s:sum(c["status"]==s for c in cases)
                for s in ("archived","needs_evidence","blocked","stopped","inconclusive","planned")})


if __name__ == "__main__":
    print(json.dumps(run(),ensure_ascii=False,separators=(",",":")))
