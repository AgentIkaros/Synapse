"""Pure synthetic policy example. No CLI dispatch, file writes or network."""
import json
import re
from pathlib import Path


def simulate(contract, actor, request, receipts, *, readonly=True):
    # Actor, policy, readonly and ledger belong to the host, never the request.
    fields = {"task", "revision", "tool", "resource", "request_id"}
    if (type(request) is not dict or set(request) != fields or
            any(type(v) is not str for v in request.values()) or
            not re.fullmatch(r"[a-z0-9-]{1,40}", request["request_id"])):
        return "INVALID"
    if contract["mode"] != "synthetic-only" or contract["version"] != 1:
        return "UNSUPPORTED"
    if any(request[k] != contract[k] for k in ("task", "revision")):
        return "SCOPE"
    name = request["tool"]
    if readonly is not False and name in contract["strict_readonly"]["deny"]:
        return "READONLY"
    spec = contract["tools"].get(name)
    if not spec or name not in contract["grants"].get(actor, ()):
        return "DENIED"
    if spec["resource"] != request["resource"]:
        return "SCOPE"
    if spec["effect"] not in ("read", "write"):
        return "DENIED"
    if spec["effect"] == "write" and readonly is not False:
        return "READONLY"
    key = (request["task"], request["revision"], request["request_id"])
    receipt = (actor, name, request["resource"], spec["effect"], "SIMULATED")
    if key in receipts:
        return "REPLAY" if receipts[key] == receipt else "CONFLICT"
    receipts[key] = receipt
    return "SIMULATED"


def main():
    policy = json.loads(Path(__file__).with_name("contracts.json").read_text("utf-8"))
    ledger = {}
    q = dict(task="demo-1", revision="v1", tool="kb.lookup",
             resource="fixture:article", request_id="r1")
    w = dict(q, tool="research.stage", resource="fixture:proposal", request_id="r2")
    checks = [
        ("reader", q, True, "SIMULATED"),
        ("reader", q, True, "REPLAY"),
        ("worker", q, True, "CONFLICT"),
        ("reader", dict(q, tool="dispatch.check", resource="fixture:card"), True, "CONFLICT"),
        ("reader", dict(q, tool="dispatch.check", resource="fixture:card", request_id="r3"), True, "SIMULATED"),
        ("reader", dict(q, tool="dispatch.send"), False, "DENIED"),
        ("reader", dict(q, tool="kb.show"), True, "READONLY"),
        ("unknown", q, True, "DENIED"),
        ("reader", w, False, "DENIED"),
        ("worker", w, True, "READONLY"),
        ("worker", dict(w, resource="fixture:other"), False, "SCOPE"),
        ("worker", dict(w, revision="old"), False, "SCOPE"),
        ("worker", dict(w, task="other"), False, "SCOPE"),
        ("worker", dict(w, readonly=False), False, "INVALID"),
        ("worker", dict(w, request_id=[]), False, "INVALID"),
        ("worker", w, False, "SIMULATED"),
        ("worker", w, False, "REPLAY"),
        ("worker", w, True, "READONLY"),
    ]
    for i, (actor, request, mode, expected) in enumerate(checks, 1):
        before = ledger.copy()
        actual = simulate(policy, actor, request, ledger, readonly=mode)
        if actual != expected or (actual != "SIMULATED" and ledger != before):
            raise AssertionError((i, actual, expected))
    print(json.dumps(dict(passed=len(checks), receipts=len(ledger), mode=policy["mode"])))


if __name__ == "__main__":
    main()
