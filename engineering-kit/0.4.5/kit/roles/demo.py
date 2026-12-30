"""Synthetic, offline. No actual agent sessions or model calls."""
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from roles import Context, Head, Stop, bind, step

C = Context("sample", "lead", "task", "v2", "coordinator", "planner", "build", ("maker",))
W = replace(C, session="build", actor="maker", role="executor")
R = replace(C, session="review", actor="checker", role="reviewer")


def check(value):
    if not value:
        raise AssertionError("unexpected result")


class Host:
    def __init__(self, root):
        self.root = root
        self.db = sqlite3.connect(root / "host.db")
        self.db.execute("CREATE TABLE IF NOT EXISTS heads (p,s,n,d,PRIMARY KEY(p,s))")

    def swap(self, ctx, before, after):
        key = (ctx.project, ctx.session)
        with self.db:
            if before is None:
                return self.db.execute("INSERT OR IGNORE INTO heads VALUES (?,?,?,?)",
                                       (*key, after.seq, after.digest)).rowcount == 1
            return self.db.execute("UPDATE heads SET n=?,d=? WHERE p=? AND s=? AND n=? AND d=?",
                                   (after.seq, after.digest, *key, before.seq, before.digest)).rowcount == 1

    def head(self, c):
        return Head(*self.db.execute("SELECT n,d FROM heads WHERE p=? AND s=?",
                                     (c.project, c.session)).fetchone())

    def start(self, c, folder=None):
        return bind(folder or self.root / c.session, c, note="check target",
                    pending=("device",), expires=int(time.time()) + 3600,
                    host_ok=True, compare_swap=self.swap)

    def run(self, c, action, **kw):
        return step(kw.pop("folder", self.root / c.session), c,
                    kw.pop("head", None) if "head" in kw else self.head(c), action,
                    host_ok=kw.pop("host_ok", True), compare_swap=self.swap, **kw)[1]


def denied(fn):
    try:
        fn()
    except Stop:
        return True
    raise AssertionError("expected refusal")


def child(root):
    h = Host(root)
    try:
        data = h.run(C, "restore")
        check(data["pending"] == ["device", "audit"] and data["note"] == "v2 ready")
        blocked = sum(denied(lambda: h.run(C, a)) for a in ("implement", "audit"))
        print(blocked)
        h.run(C, "status")
    finally:
        h.db.close()


def demo(root):
    h = Host(root)
    tests = []
    def reject(name, fn):
        denied(fn)
        tests.append(name)
    try:
        reject("duplicate_bind", lambda: bind(root / C.session, C, note="new",
               pending=("check", "check"), expires=int(time.time())+60, host_ok=True, compare_swap=h.swap))
        check(not (root / C.session).exists())
        initial = h.start(C)
        reject("existing", lambda: h.start(C))
        reject("rebind", lambda: h.start(replace(C, role="reviewer"), root / "other"))
        reject("missing_head", lambda: h.run(C, "plan", head=None))
        reject("missing_record", lambda: h.run(C, "plan", folder=root / "absent"))
        reject("revoked", lambda: h.run(C, "plan", host_ok=False))
        for field, val in (("role", "reviewer"), ("session", "lead2"), ("version", "v1"),
                           ("project", "another"), ("task", "t2"), ("actor", "other")):
            reject(field, lambda: h.run(replace(C, **{field: val}), "restore",
                                         head=initial, folder=root / C.session))
        with patch("time.time", return_value=time.time() + 7200):
            reject("expired", lambda: h.run(C, "plan"))
        h.run(C, "dispatch", target="build", note="v2 ready", add_pending=("audit",))
        reject("replay", lambda: h.run(C, "dispatch", head=initial, target="build"))
        reject("wrong_return", lambda: h.run(C, "return_fix", target="lead"))
        reject("erase", lambda: h.run(C, "restore", verified=("audit",)))
        counts = []
        for _ in range(4):
            receipt = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE),
                            "--child", str(root)], check=True, timeout=20, capture_output=True)
            counts.append(int(receipt.stdout))
        h.run(C, "return_fix", target="build")
        h.start(W)
        h.run(W, "implement")
        h.run(W, "test")
        reject("self_review", lambda: h.run(W, "audit"))
        reject("author_alias", lambda: h.start(replace(R, actor="maker")))
        h.start(R)
        h.run(R, "audit")
        reject("review_write", lambda: h.run(R, "implement"))
        reject("publish", lambda: h.run(C, "publish"))
        check(h.run(C, "accept", verified=("audit",), note="review ref r2")["pending"] == ["device"])
        h.run(C, "status", add_pending=("target-x",))
        before = h.head(C)
        reject("duplicate_existing", lambda: h.run(C, "status", add_pending=("target-x",)))
        reject("duplicate_normalized", lambda: h.run(C, "status", add_pending=(" ＴARGET-X ",)))
        reject("duplicate_incoming", lambda: h.run(C, "status", add_pending=("one", "one")))
        reject("duplicate_verified", lambda: h.run(C, "accept", verified=("target-x", "target-x"), note="evidence"))
        reject("reuse_on_close", lambda: h.run(C, "accept", verified=("target-x",),
                                           add_pending=("TARGET-X",), note="evidence"))
        check(h.head(C) == before)
        h.run(C, "accept", verified=("target-x",), note="previous evidence",
              add_pending=("01 target-x", "02 target-x"))
        left = h.run(C, "accept", verified=("01 target-x",), note="receipt 01")["pending"]
        check(left == ["device", "02 target-x"])
        check(h.run(C, "restore")["pending"] == left)
        remaining = h.run(C, "accept", verified=("02 target-x",), note="receipt 02")["pending"]
        check(remaining == ["device"])
        path = root / C.session / f"role-{h.head(C).seq:08d}.json"
        path.write_bytes(path.read_bytes() + b" ")
        reject("altered", lambda: h.run(C, "accept"))
        # Even without a local next slot, the independent host rejects a stale cursor.
        stale = h.head(W)
        h.run(W, "report")
        (root / W.session / f"role-{h.head(W).seq:08d}.json").unlink()
        reject("host_replay", lambda: h.run(W, "report", head=stale))
    finally:
        h.db.close()
    # Intentionally permissive stub only. Same two requests, no role check.
    baseline = sum(a in ("implement", "audit") for a in ["implement", "audit"] * 4)
    return dict(ok=True, utc=datetime.now(timezone.utc).isoformat(), synthetic=True,
                fresh_processes=len(counts), unguarded_stub_allowed=baseline, guarded_allowed=baseline-sum(counts),
                guarded_denied=sum(counts), negative_cases=len(tests), refusals=tests,
                after_first_receipt=left, remaining=remaining, native_compaction=False)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(dir=HERE.parent) as temp:
            result = demo(Path(temp))
        print(json.dumps(result))

