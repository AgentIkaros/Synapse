"""Deterministic, offline event simulation. No actual scheduling or file writes."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import hashlib
import json
import re

SOURCE = Path(__file__).with_name("fixture.json")
POLICIES = ("serial", "wait", "early")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def load():
    return json.loads(SOURCE.read_text(encoding="utf-8-sig"))


def canonical(path):
    """Restricted synthetic relative Windows paths. No filesystem resolution."""
    need(type(path) is str and not path.startswith(("/", "\\")), "not_relative")
    parts = []
    for piece in path.replace("\\", "/").lower().split("/"):
        if piece in ("", "."):
            continue
        if piece == "..":
            need(parts, "escape")
            parts.pop()
        else:
            need(re.fullmatch("[a-z0-9_][a-z0-9_.-]*", piece) and not piece.endswith(".")
                 and not re.fullmatch(r"(aux|con|prn|nul|com[1-9]|lpt[1-9])", piece.split(".")[0]),
                 "unrecognized_path")
            parts.append(piece)
    need(parts, "empty")
    return "/".join(parts)


def allowed(f, row, now):
    host = f["host"]
    key = row["id"]
    return (host.get("topic") is True and f["version"] == host.get("version")
            and key not in host.get("revoked", []) and host.get("grants", {}).get(key) == row["owner"]
            and host.get("paths", {}).get(key) == canonical(row["path"])
            and now < host.get("revoke_at", {}).get(key, float("inf")))


def intake(f):
    """Reserve each logical output once. Never promote a conflicting writer."""
    reserved, seen, denied = {}, {}, []
    rows = [f["contract"], *f["branches"], f["merge"]]
    for row in rows + f["intake_probes"] + [deepcopy(rows[1])]:
        key = row["id"]
        path = canonical(row["path"])
        if not allowed(f, row, 0):
            reason = "permission"
        elif key in seen:
            reason = "duplicate" if row == seen[key] else "conflict"
        elif path in reserved:
            reason = "conflict"
        else:
            seen[key], reserved[path] = row, key
            continue
        denied.append(dict(id=key, reason=reason, at=0))
    return denied, {r["id"] for r in rows if seen.get(r["id"]) != r}


def duration(n):
    need(type(n) is int and n > 0, "positive integer required")
    return n


def overlap(events):
    # Only final useful work counts. Cleanup and discarded drafts are excluded.
    delta = Counter()
    for e in events:
        if e["useful"]:
            delta[e["start"]] += 1
            delta[e["finish"]] -= 1
    active = last = total = 0
    for instant, change in sorted(delta.items()):
        if active >= 2:
            total += instant - last
        active += change
        last = instant
    return total


def simulate(f, scenario, policy, *, early_ids=None):
    need(policy in POLICIES, "policy")
    if early_ids is not None:
        need(policy == "early" and isinstance(early_ids, (set, frozenset)) and
             early_ids <= {b["id"] for b in f["branches"]}, "early selection")
    spec = f["scenarios"][scenario]
    cap = min(duration(f["slots"]), duration(spec["slots"]))
    slots = 1 if policy == "serial" else cap
    branches = {b["id"]: b for b in f["branches"]}
    contract, merge = f["contract"], f["merge"]
    rows = {**branches, "contract":contract, "merge":merge}
    need(len(rows) == len(f["branches"]) + 2 and branches
         and contract["id"] == "contract" and merge["id"] == "merge", "duplicate or reserved id")
    need(set(spec["versions"]) <= branches.keys(), "unknown interface component")
    for b in branches.values():
        duration(b["duration"]); duration(b["check"]); duration(b["discard_cost"])
        need(b["assumption"] and b["assumed_version"], "missing assumption")
    final = {k:spec["versions"].get(k, "v1") for k in branches}
    need(all(type(v) is str and v for v in final.values()), "invalid interface")
    denied, blocked = intake(f)
    t = 0
    events, milestones, running, pending = [], [], {}, {}
    drafts, verified, discard = {}, {}, {}
    official = merged = None
    peak = 0
    revoked = f["host"].get("revoke_at", {})
    for key, instant in revoked.items():
        need(key in rows and type(instant) is int and instant >= 0, "revoke_at")

    def enqueue(key, phase, cost):
        if key not in blocked:
            need(key not in running and key not in pending, "double scheduling")
            pending[key] = dict(id=key, phase=phase, ready=t, duration=duration(cost))

    def priority(job):
        key, phase = job["id"], job["phase"]
        left, unlock, waste = job["duration"], 1, 0
        if phase == "contract":
            left += max(b["duration"] + b["check"] for b in branches.values())
            unlock = len(branches)
        elif phase in ("prepare", "redo", "cleanup"):
            left += rows[key]["check"]
            if phase == "cleanup":
                left += rows[key]["duration"]
            if official is None:
                waste = rows[key]["discard_cost"]
        return -left, -unlock, waste, key

    def stop(key):
        if key in blocked:
            return
        blocked.add(key)
        denied.append(dict(id=key, reason="permission", at=t))
        pending.pop(key, None)
        if key in running:
            event = running.pop(key)
            event.update(finish=t, useful=False, status="revoked")

    def reconcile(key):
        b = branches[key]
        if key in blocked or "contract" in blocked:
            return
        if key in drafts:
            event = drafts[key]
            if event["interface"] != final[key]:
                if key in running:
                    running.pop(key)
                    event["finish"] = t
                event.update(useful=False, status="discarded")
                discard[key] = event["finish"] - event["start"]
                milestones.append(dict(id=key, at=t, event="mismatch",
                                       assumed=event["interface"], expected=final[key]))
                enqueue(key, "cleanup", b["discard_cost"])
            elif key not in running:
                event.update(status="prepared", useful=True)
                enqueue(key, "check", b["check"])
        elif key not in pending and key not in running:
            enqueue(key, "prepare", b["duration"])

    def complete(job):
        nonlocal official, merged
        key, phase = job["id"], job["phase"]
        job["status"] = "done"
        if phase == "contract":
            official = t
            milestones.append(dict(id=key, event="contract", at=t, versions=final))
            for k in branches:
                reconcile(k)
        elif phase in ("prepare", "redo"):
            drafts[key] = job
            if official is None:
                job.update(status="provisional", useful=False)
                milestones.append(dict(id=key, event="draft", at=t, verified=False))
            else:
                reconcile(key)
        elif phase == "cleanup":
            enqueue(key, "redo", rows[key]["duration"])
        elif phase == "check":
            need(official is not None and job["start"] >= official
                 and drafts[key]["interface"] == final[key], "invalid check")
            verified[key] = t
            milestones.append(dict(id=key, event="checked", at=t, interface=final[key],
                                   version=f["version"], proof=key + ":" + final[key] + ":" + str(t)))
        elif phase == "merge":
            merged = t
            milestones.append(dict(id=key, event="merged", at=t, version=f["version"],
                                   checked=sorted(verified)))

    enqueue("contract", "contract", contract["duration"])
    if policy == "early":
        for k,b in branches.items():
            if early_ids is None or k in early_ids:
                enqueue(k, "prepare", b["duration"])

    while True:
        # Simultaneous revocation always precedes accepting a completion.
        for k,row in rows.items():
            if not allowed(f, row, t):
                stop(k)
        if blocked:
            # A revoked dependency wins even if the merge would finish at this tick.
            for k,job in list(running.items()) + list(pending.items()):
                if k == "merge" or ("contract" in blocked and job["phase"] == "check"):
                    if k in running:
                        running.pop(k)
                        job.update(finish=t, useful=False, status="dependency_revoked")
                    pending.pop(k, None)
        for k in sorted(list(running), key=lambda x: (x == "contract", x)):
            if running[k]["finish"] == t:
                complete(running.pop(k))
        if merged is not None:
            break
        if not blocked and len(verified) == len(branches) and "merge" not in pending and "merge" not in running:
            enqueue("merge", "merge", merge["duration"])
        while pending and len(running) < slots:
            job = min(pending.values(), key=priority)
            k = job["id"]
            pending.pop(k)
            need(allowed(f, rows[k], t), "permission at admission")
            provisional = k in branches and official is None
            job.update(start=t, finish=t+job["duration"], queue=t-job["ready"],
                       writer=rows[k]["owner"], provisional=provisional,
                       useful=job["phase"] != "cleanup" and not provisional, status="running")
            if k in branches:
                job["interface"] = rows[k]["assumed_version"] if provisional else final[k]
                if job["phase"] == "prepare":
                    drafts[k] = job
            running[k] = job
            events.append(job)
            peak = max(peak, len(running))
        if not running:
            break
        t = min([j["finish"] for j in running.values()] + [x for x in revoked.values() if x > t])

    counts = Counter(d["reason"] for d in denied)
    merge_event = next((e for e in events if e["phase"] == "merge"), None)
    cleanup = sum(e["finish"]-e["start"] for e in events if e["phase"] == "cleanup")
    return dict(policy=policy, slots=slots, peak=peak, status="merged" if merged is not None else "blocked",
                total=merged, elapsed=t, contract_ready=official,
                merge_start=merge_event["start"] if merge_event else None,
                merge_duration=merge_event["finish"]-merge_event["start"] if merge_event else None,
                ready=min((e["ready"] for e in events if e["phase"]=="prepare"), default=None),
                queue=sum(e["queue"] for e in events), productive_overlap=overlap(events),
                discarded=discard, cleanup=cleanup, rework=sum(discard.values())+cleanup,
                conflict_rejections=counts["conflict"], permission_rejections=counts["permission"],
                duplicates=counts["duplicate"], rejections=denied, blocked=sorted(blocked),
                timeline=events, milestones=milestones, verified=verified)


def run():
    f = load()
    scenarios = {}
    for key in f["scenarios"]:
        trials = {p:simulate(f, key, p) for p in POLICIES}
        need(all(r["status"] == "merged" and r["peak"] <= r["slots"] for r in trials.values()), "trial")
        scenarios[key] = trials
    return dict(ok=True, synthetic=True, unit=f["unit"], slots=f["slots"],
                fixture_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                branches=f["branches"], scenarios=scenarios)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, separators=(",", ":")))
