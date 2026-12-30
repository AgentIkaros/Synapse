"""Run with python -I -B -X utf8 demo.py; only the sibling module is needed."""
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recovery import Grant, Ledger, Order, Refused, diagnose, digest


def run(path):
    passed = []

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        passed.append(name)

    def rejected(name, operation):
        try:
            operation()
        except Refused:
            passed.append(name)
        else:
            raise AssertionError(name)

    w = Order(1, "demo", "build", 1, "mock-put", "slot", digest("synthetic"),
              "planner", "worker", "call-1", "local-only")
    expiry = int(time.time()) + 300

    def grant(job):
        return Grant(job.binding, True, expiry)

    observe = replace(w, action="external-observation", scope="read-only", call="call-2")
    later = replace(w, call="call-3", round=2)
    with Ledger(path) as db:
        check("disconnect_before_accept", diagnose(db, w, "disconnect")["state"] == "NO_RECORD")
        rejected("permission_denied", lambda: db.register(
            w, replace(grant(w), allowed=False), sender=w.source))
        rejected("sender_mismatch", lambda: db.register(w, grant(w), sender="other"))
        rejected("cross_round_grant", lambda: db.register(later, grant(w), sender=w.source))
        rejected("wrong_version", lambda: replace(w, version=2))
        rejected("no_release", lambda: replace(w, action="release"))
        check("no_denied_writes", db.status(w)["state"] == "NO_RECORD")
        receipt = db.register(w, grant(w), sender=w.source)
        check("observation_only", db.register(observe, grant(observe), sender=w.source) is None)
        # Discard the return value as a delivery signal. Reopen before reconciling.
    with Ledger(path) as db:
        recovered = diagnose(db, w, "Reconnecting 5/5")
        check("lost_ack_effect_read_back", recovered["state"] == "LOCAL_EFFECT_FOUND" and
              recovered["evidence_sha256"] == receipt.evidence_sha256)
        rejected("expired_on_resume", lambda: db.register(
            later, replace(grant(later), expires_utc=int(time.time()) - 1), sender=w.source))
        rejected("revoked_on_resume", lambda: db.register(
            later, replace(grant(later), allowed=False), sender=w.source))
        rejected("replay_after_reopen", lambda: db.register(w, grant(w), sender=w.source))
        for field, value in (("call", "new-call"), ("resource", "other-slot"),
                             ("project", "other"), ("task", "other"), ("target", "other"),
                             ("input_sha256", digest("different")), ("source", "other")):
            changed = replace(w, **{field: value})
            rejected("changed_" + field, lambda: db.register(
                changed, grant(changed), sender=changed.source))
        rejected("unverified_sender", lambda: db.acknowledge(w, receipt, observed_issuer="other"))
        for field, value in (("binding", later.binding), ("issuer", "other"),
                             ("evidence_sha256", digest("wrong")), ("version", 2)):
            rejected("receipt_" + field, lambda: db.acknowledge(
                w, replace(receipt, **{field: value}), observed_issuer=w.target))
        rejected("external_claim", lambda: db.acknowledge(
            observe, replace(receipt, binding=observe.binding), observed_issuer=observe.target))
        db.acknowledge(w, receipt, observed_issuer=w.target)
    with Ledger(path) as db:
        rejected("receipt_replay", lambda: db.acknowledge(w, receipt, observed_issuer=w.target))
        done = diagnose(db, w, "resume")
        unknown = diagnose(db, observe, "Reconnecting 5/5")
        missing = diagnose(db, later, "Reconnecting 5/5")
        check("persisted_receipt", done["state"] == "ACK_VERIFIED")
        check("external_unknown", unknown["state"] == "RECONCILE_ONLY")
        check("no_inferred_failure", missing["state"] == "NO_RECORD")
        check("no_automatic_action", all(
            x["automatic_retry"] is False and x["release_authorized"] is False
            for x in [done, unknown, missing, recovered]))
        count = db.db.execute("SELECT COUNT(*) FROM mock_objects").fetchone()[0]
        check("one_local_effect", count == 1)
    return {"ok": True, "utc": datetime.now(timezone.utc).isoformat(), "checks": len(passed),
            "passed": passed, "reopens": 2, "local_effects": count, "synthetic": True,
            "external_sends": 0, "lost_ack": recovered, "after_ack": done, "unknown": unknown}


if __name__ == "__main__":
    with NamedTemporaryFile(dir=Path(__file__).resolve().parent, suffix=".sqlite",
                            delete=False) as temp:
        path = Path(temp.name)
    try:
        result = run(path)
    finally:
        path.unlink()
    print(json.dumps(result, sort_keys=True))
