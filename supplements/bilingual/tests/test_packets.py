"""Offline regression suite. All inputs are fictional."""
import json
from dataclasses import replace
import time
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit"))
import kit
from assign import engine, intake
from handoff.recovery import Grant, Ledger, Order, Refused, diagnose, digest
from skills import order_check, select_skills


class Packets(unittest.TestCase):
    def setUp(self):
        self.files = [ROOT / "examples" / (n + ".json") for n in ("host", "job", "scope")]
        self.host, self.job, self.scope = map(engine.get, self.files)
        self.choice = kit.select(self.host)
        self.event = engine.get(ROOT / "examples/issue.json")

    def build(self):
        return engine.assemble(self.job, self.scope, self.host["request"], self.choice)

    def test_graph(self):
        doc, nodes, roles = engine.contract()
        graph = select_skills.read_json(ROOT / "kit/architecture/workflow.json")
        self.assertEqual(len(nodes), 50)
        self.assertEqual(len({r["id"] for r in graph["edges"]}), 73)
        self.assertFalse(graph["contract"]["auto_publish"])
        self.assertFalse(graph["contract"]["external_dispatch"])
        for e in graph["edges"]:
            for field, direction in (("src", "out"), ("dst", "in")):
                node, port = e[field].split(".")
                self.assertEqual(nodes[node]["ports"][port]["dir"], direction)
        self.assertEqual(set(roles), {f"P{i}" for i in range(8)})
        self.assertFalse(doc["nodes"]["E16"]["posts"])

    def test_every_node_post_and_single_option(self):
        doc, nodes, roles = engine.contract()
        self.scope["available"] = [*select_skills.CARDS, *doc["tools"]]
        self.scope["access"]["writable_outputs"] = []
        self.scope["binding"] = self.job
        opened, closed, actions = set(), set(), set()
        for key, rule in doc["nodes"].items():
            self.job.update(node=key, post="P5", options=[])
            if not rule["posts"]:
                with self.assertRaises(ValueError):
                    self.build()
                closed.add(key)
            for post in rule["posts"]:
                self.job["post"] = post
                self.choice["prompt_role"] = roles[post]
                self.scope["read_only"] = roles[post] == "reviewer"
                for option in [None, *rule["options"]]:
                    with self.subTest(node=key, post=post, option=option):
                        self.job["options"] = [option] if option else []
                        pkt, assets, _ = self.build()
                        self.assertEqual(pkt["status"], "prepared")
                        self.assertFalse(pkt["dispatch"] or pkt["accepted"] or pkt["grants_authority"])
                        actions.update(pkt["requires"])
                        opened.add(key)
        self.assertEqual((len(opened), len(closed)), (38, 12))
        self.assertEqual(actions, set(doc["actions"]))

    def test_readback(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as work:
            dest = Path(work) / "round"
            args = [str(p) for p in [*self.files, dest]]
            result = kit.main(["prepare", *args])
            self.assertFalse(result["receipt"]["agent_accepted"])
            self.assertEqual(kit.main(["readback", *args]), result)
            for f in dest.iterdir():
                self.assertNotIn(b"labels.csv", f.read_bytes())
            with self.assertRaises(FileExistsError):
                kit.main(["prepare", *args])
            (dest / "AGENTS.md").write_text("changed", encoding="utf8")
            with self.assertRaises(ValueError):
                kit.main(["readback", *args])

    def test_verified_order_requires_intact_record_after_reopen(self):
        order = Order(1, "demo", "proof", 1, "mock-put", "slot", digest("demo"),
                      "sender", "recipient", "call-1", "local-only")
        grant = Grant(order.binding, True, int(time.time()) + 300)
        changes = [
            ("body", "{}"), ("id", "different"), ("call", "call-2"),
            ("binding", digest("different")), ("evidence", digest("wrong")),
        ]
        for field, value in changes:
            with self.subTest(field=field), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                file = Path(tmp) / "synthetic.db"
                with Ledger(file) as ledger:
                    receipt = ledger.register(order, grant, sender=order.source)
                    ledger.acknowledge(order, receipt, observed_issuer=order.target)
                with Ledger(file) as ledger:
                    self.assertEqual(ledger.status(order)["state"], "ACK_VERIFIED")
                    with ledger.db:
                        ledger.db.execute(f"UPDATE orders SET {field}=?", (value,))
                with Ledger(file) as ledger:
                    with self.assertRaises(Refused):
                        diagnose(ledger, order, "resume")

    def test_acknowledgement_requires_body_and_original_local_proof(self):
        order = Order(1, "demo", "proof", 1, "mock-put", "slot", digest("demo"),
                      "sender", "recipient", "call-1", "local-only")
        grant = Grant(order.binding, True, int(time.time()) + 300)
        with Ledger(":memory:") as ledger:
            receipt = ledger.register(order, grant, sender=order.source)
            changed = digest("different")
            with ledger.db:
                ledger.db.execute("UPDATE mock_objects SET proof=?", (changed,))
            with self.assertRaises(Refused):
                ledger.acknowledge(order, replace(receipt, evidence_sha256=changed),
                                   observed_issuer=order.target)
            with ledger.db:
                ledger.db.execute("UPDATE mock_objects SET proof=?", (receipt.evidence_sha256,))
                ledger.db.execute("UPDATE orders SET body='{}'")
            with self.assertRaisesRegex(Refused, "inconsistent order body"):
                ledger.acknowledge(order, receipt, observed_issuer=order.target)
            self.assertEqual(ledger.db.execute("SELECT evidence FROM orders").fetchone(), (None,))

    def test_conflict(self):
        for path in ["INPUTS/list.csv", "inputs", "../other", "inputs/list.csv/child", "/root"]:
            self.scope["access"]["writable_outputs"] = [path]
            with self.assertRaises(ValueError):
                self.build()

    def test_changed_round(self):
        self.job["round"] += 1
        with self.assertRaises(ValueError):
            self.build()

    def test_review(self):
        self.job.update(post="P7", node="E07")
        self.scope.update(binding=self.job, read_only=True, available=["method"])
        self.scope["access"]["writable_outputs"] = []
        self.choice["prompt_role"] = "reviewer"
        self.assertEqual(self.build()[0]["role"], "reviewer")
        self.scope["authors"].append(self.job["actor"])
        with self.assertRaises(ValueError):
            self.build()

    def test_waiting(self):
        self.job.update(options=["read"])
        self.scope["binding"] = self.job
        self.assertEqual(self.build()["status"], "waiting")

    def test_route(self):
        for role, expected in kit.ROLES.items():
            effort = "medium" if role == "execute" else "max"
            self.host["capabilities"][0]["effort"] = effort
            for k in ["request", "grant"]:
                self.host[k].update(role=role, effort=effort)
            self.assertEqual(kit.select(self.host)["prompt_role"], expected)
        self.host["now"] = self.host["grant"]["expires_at"]
        with self.assertRaises(ValueError):
            kit.select(self.host)

    def test_events(self):
        pkt = self.build()[0]
        def issue(kind, path=None):
            return intake.triage(pkt, self.scope, dict(self.event, kind=kind, path=path))
        self.assertEqual(issue("write", "inputs/list.csv")["result"], "reject_input_write")
        self.assertEqual(issue("unknown_result")["result"], "reconcile_without_retry")
        self.assertFalse(issue("stop")["continue_independent"])
        self.assertIsNone(issue("read", "unlisted.csv")["resource"])
        notice = issue("read", "inputs/labels.csv")
        self.assertEqual(notice["result"], "parent_add_one_or_snapshot")
        with tempfile.TemporaryDirectory(dir=ROOT) as queue:
            self.assertEqual(intake.record(queue, notice), "recorded")
            self.assertEqual(intake.record(queue, notice), "same-notice")
            self.assertEqual(len(list(Path(queue).iterdir())), 1)

    def test_batch(self):
        batch = engine.get(ROOT / "examples/batch.json")
        self.assertTrue(order_check.lint(batch)["schema_valid"])
        clone = dict(batch[0], 线名="other")
        self.assertIn([1, "overlap"], order_check.lint(batch+[clone])["errors"])

    def test_read_only(self):
        self.scope["read_only"] = True
        with self.assertRaises(ValueError):
            self.build()

    def test_bad_grant(self):
        self.host["grant"]["task"] = "other"
        with self.assertRaises(ValueError):
            kit.select(self.host)

    def test_missing_access(self):
        del self.scope["access"]
        self.assertEqual(self.build()[0]["access"]["writable_outputs"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
