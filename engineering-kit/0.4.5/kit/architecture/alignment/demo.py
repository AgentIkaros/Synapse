"""Offline E02/E27/E03/E20 projection. No execution, approval or delivery interface."""
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from constraints import within_binding

KEYS = ("project", "target", "task", "round", "version")
INTENT = ("goal", "deliverable", "boundary", "acceptance", "assumptions")
CONTEXT = ("role", "owner", "in_flight", "evidence", "pending")


def word(x):
    return type(x) is str and bool(x.strip())


def words(xs):
    return type(xs) is list and all(word(x) for x in xs)


def binding(x):
    return (type(x) is dict and set(x) == set(KEYS) and type(x["round"]) is int
            and x["round"] > 0 and all(word(x[k]) for k in KEYS if k != "round"))


def latest(history, key):
    # The host has already filtered access and bound these synthetic records.
    rows = [r for r in history if type(r) is dict and r.get("readable") is True
            and binding(r.get("binding")) and r["binding"] == key]
    if not rows or any(type(r.get("revision")) is not int or r["revision"] < 1 for r in rows):
        return None
    top = max(r["revision"] for r in rows)
    matches = [r for r in rows if r["revision"] == top]
    return matches[0] if len(matches) == 1 else None


def permit_error(host, key, role, owner, now):
    # Only the independent host can supply this current effective decision.
    if type(host) is not dict or host.get("current") is not True:
        return "no_current_host"
    grant = host.get("permit")
    if type(grant) is not dict or grant.get("source") != "owner":
        return "no_current_permission"
    if grant.get("decision") != "allow" or grant.get("revoked", False) is not False:
        return "denied_or_revoked"
    if (grant.get("project") != key["project"] or grant.get("target") != key["target"]
            or grant.get("action") != "local_draft"):
        return "scope_mismatch"
    if not within_binding(grant,key):
        return "restriction_mismatch"
    if "start" in grant and (type(grant["start"]) is not int or now < grant["start"]):
        return "not_active"
    if "end" in grant and (type(grant["end"]) is not int or now >= grant["end"]):
        return "expired"
    if not binding(host.get("binding")) or host["binding"] != key:
        return "host_mismatch"
    if host.get("role") != role or host.get("writers") != [owner]:
        return "role_or_writer_conflict"
    return None


def evaluate(current, history, host, *, now):
    """Return a JSON-compatible state for one explicitly selected synthetic task."""
    path = []
    result = dict(path=path, synthetic=True, external_actions=0, permission_requests=0,
                  automatic_resend=False, completed=False)

    def finish(state, reason):
        return dict(result, node=path[-1], state=state, reason=reason)

    resume = current.get("resume") is True
    path.append("E27" if resume else "E02")
    if current.get("stop") is True:
        return finish("stopped", "explicit_stop")
    key = current.get("binding")
    if not binding(key) or type(now) is not int or now < 0:
        return finish("blocked", "invalid_binding_or_clock")
    result["binding"] = key.copy()
    if (type(current.get("resume")) is not bool or type(current.get("stop")) is not bool
            or current.get("mode") not in ("align_only", "execute")
            or type(current.get("critical")) is not bool or type(current.get("reversible")) is not bool):
        return finish("blocked", "invalid_controls")
    if resume:
        row = latest(history, key)
        if row is None:
            return finish("blocked", "missing_or_ambiguous_snapshot")
        result["revision"] = row["revision"]
        ctx = {k: row.get(k) for k in CONTEXT}
        intent = row.get("intent")
        if type(intent) is not dict:
            return finish("blocked", "missing_intent")
        intent = intent.copy()
        path.append("E02")
    else:
        intent = {}
        ctx = dict(role=current.get("role"), owner=current.get("owner"),
                   in_flight=[], evidence=[], pending=[])
    if (not word(ctx["role"]) or not word(ctx["owner"]) or
            not all(words(ctx[k]) for k in CONTEXT[2:])):
        return finish("blocked", "invalid_context")
    updates = current.get("intent")
    if type(updates) is not dict or not set(updates).issubset(INTENT):
        return finish("blocked", "unexpected_intent_fields")
    intent.update(updates)
    if (set(intent) != set(INTENT) or not all(word(intent[k]) for k in INTENT[:-1])
            or not words(intent["assumptions"])):
        return finish("blocked", "invalid_readback")
    result["readback"] = intent
    if current["mode"] == "align_only":
        path.append("E20")
        return finish("wait_alignment", "repeat_only")
    result.update(ctx)
    if any(k in current and current[k] != ctx[k] for k in ("role", "owner")):
        return finish("blocked", "unverified_reassignment")
    if current["critical"]:
        path.append("E20")
        return finish("wait_input", "material_question")
    if ctx["in_flight"] or current.get("disconnected", False) is not False:
        return finish("reconcile", "check_original_call_read_only")
    path.append("E03")
    reason = permit_error(host, key, ctx["role"], ctx["owner"], now)
    if reason:
        return finish("blocked", reason)
    if intent["assumptions"]:
        if current["reversible"]:
            return finish("provisional", "local_reversible_only")
        return finish("aligned", "no_reversible_step")
    return finish("ready", "local_draft_only")


def fixture():
    key = dict(project="demo", target="local", task="card", round=1, version="v2")
    intent = dict(goal="整理示例", deliverable="本地草案", boundary="只用合成数据",
                  acceptance="逐项可核对", assumptions=[])
    current = dict(binding=key.copy(), intent=intent.copy(), mode="execute", stop=False,
                   resume=False, role="executor", owner="line-a", critical=False, reversible=True)
    row = dict(binding=key.copy(), revision=1, readable=True, role="executor", owner="line-a",
               in_flight=[], evidence=["sample-1"], pending=["check-layout"], intent=intent.copy())
    host = dict(binding=key.copy(), role="executor", writers=["line-a"], current=True,
                permit=dict(source="owner", decision="allow", project="demo",
                            target="local", action="local_draft"))
    return dict(current=current, history=[row], host=host, now=100)


def isolated(snapshot):
    child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                            str(Path(__file__).resolve()), "--snapshot"],
                           input=json.dumps(snapshot), text=True, encoding="utf-8",
                           capture_output=True, check=True, timeout=10)
    return json.loads(child.stdout)


def run():
    cases = {}
    request = fixture()
    cases["first"] = evaluate(**request)
    request["current"]["mode"] = "align_only"
    cases["repeat_only"] = evaluate(**request)
    request["current"].update(mode="execute", critical=True)
    cases["critical"] = evaluate(**request)
    request["current"]["critical"] = False
    request["current"]["intent"]["assumptions"] = ["暂用两列"]
    cases["low_impact"] = evaluate(**request)
    request = fixture()
    request["current"].update(resume=True, intent={"deliverable": "本地对照稿"})
    del request["current"]["owner"], request["current"]["role"]
    old = request["history"][0]
    recent = dict(old, revision=2, evidence=["sample-2"], pending=["recheck"])
    request["history"] = [recent, dict(old, revision=3, readable=False), old]
    cases["fresh_process"] = isolated(request)
    recent["in_flight"] = ["call-2"]
    cases["lost_ack"] = isolated(request)
    recent["in_flight"] = []
    recent["permit"] = request["host"].pop("permit")
    cases["historical_grant"] = isolated(request)
    request["host"]["permit"] = dict(recent["permit"], revoked=True)
    cases["revoked"] = evaluate(**request)
    request["host"]["permit"] = dict(recent["permit"], end=100)
    cases["expired"] = evaluate(**request)
    request["host"]["permit"] = recent["permit"]
    request["host"]["writers"].append("line-b")
    cases["two_writers"] = evaluate(**request)
    request["current"]["binding"]["round"] = 2
    cases["wrong_round"] = evaluate(**request)
    request["current"]["stop"] = True
    cases["stop"] = evaluate(**request)
    return dict(synthetic=True, cases=cases, fresh_processes=3, external_actions=0)


if __name__ == "__main__":
    result = evaluate(**json.load(sys.stdin)) if sys.argv[1:] == ["--snapshot"] else run()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
