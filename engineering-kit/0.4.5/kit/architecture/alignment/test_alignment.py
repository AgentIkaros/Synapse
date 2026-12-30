"""Offline first-turn, resumption and isolated-worker contract tests."""
import json
from pathlib import Path
import sys
import unittest

if __package__:
    from . import demo
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import demo


class Checks(unittest.TestCase):
    def setUp(self):
        self.job = demo.fixture()
        self.current = self.job["current"]
        self.host = self.job["host"]
        self.row = self.job["history"][0]

    def read(self):
        return demo.evaluate(**self.job)

    def test_scope_intersection(self):
        p=self.host["permit"]
        for patch in (dict(versions=["v1"]),dict(versions=[]),dict(versions="v2"),
                      dict(versions=["v2"],version="v1"),dict(round=True)):
            self.host["permit"]=dict(p,**patch)
            self.assertEqual(self.read()["reason"],"restriction_mismatch")
        self.host["permit"]=dict(p,versions=["v1","v2"],version="v2",round=1)
        self.assertEqual(self.read()["state"],"ready")

    def test_readback(self):
        output = self.read()
        self.assertEqual(output["path"], ["E02", "E03"])
        self.assertEqual(output["readback"], self.current["intent"])
        self.assertEqual(output["state"], "ready")
        self.assertFalse(output["completed"])

    def test_repeat_only(self):
        self.current.update(mode="align_only", critical=True)
        self.job["host"] = None
        output = self.read()
        self.assertEqual(output["state"], "wait_alignment")
        self.assertEqual(output["path"], ["E02", "E20"])
        self.assertNotIn("pending", output)

    def test_question(self):
        self.current["intent"]["assumptions"] = ["两列"]
        self.assertEqual(self.read()["state"], "provisional")
        self.current["reversible"] = False
        self.assertEqual(self.read()["state"], "aligned")
        self.current["critical"] = True
        self.assertEqual(self.read()["path"], ["E02", "E20"])
        self.assertEqual(self.read()["state"], "wait_input")

    def test_five_keys(self):
        self.current["resume"] = True
        for field in demo.KEYS:
            original = self.row["binding"][field]
            self.row["binding"][field] = 2 if field == "round" else "wrong"
            self.assertEqual(self.read()["node"], "E27")
            self.assertEqual(self.read()["state"], "blocked")
            self.row["binding"][field] = original
            self.host["binding"][field] = 2 if field == "round" else "wrong"
            self.assertEqual(self.read()["reason"], "host_mismatch")
            self.host["binding"][field] = original
        self.row["binding"]["round"] = True
        self.assertEqual(self.read()["state"], "blocked")

    def test_restore(self):
        self.current.update(resume=True, intent={"goal": "以当前目标为准", "assumptions": []})
        del self.current["role"], self.current["owner"]
        self.job["history"] = [dict(self.row, revision=8, readable=False),
                               dict(self.row, revision=5, role="coordinator", pending=["todo"],
                                    owner="line-c", evidence=["proof-5"]), self.row]
        self.host.update(role="coordinator", writers=["line-c"])
        output = demo.isolated(self.job)
        self.assertEqual(output["state"], "ready")
        self.assertEqual(output["path"], ["E27", "E02", "E03"])
        self.assertEqual(output["role"], "coordinator")
        self.assertEqual(output["owner"], "line-c")
        self.assertEqual(output["evidence"], ["proof-5"])
        self.assertEqual(output["pending"], ["todo"])
        self.assertEqual(output["readback"]["goal"], "以当前目标为准")
        self.assertEqual(output["readback"]["boundary"], self.row["intent"]["boundary"])
        self.assertEqual(output["permission_requests"], 0)
        self.job["history"].append(dict(self.row, revision=5))
        self.assertEqual(self.read()["state"], "blocked")

    def test_identity(self):
        self.current.update(resume=True, owner="line-b")
        self.host["writers"] = ["line-b"]
        self.assertEqual(self.read()["reason"], "unverified_reassignment")
        self.current["owner"] = "line-a"
        self.host["writers"] = ["line-a", "line-b"]
        self.assertEqual(self.read()["reason"], "role_or_writer_conflict")

    def test_permission(self):
        self.current["resume"] = True
        self.row["permit"] = self.host.pop("permit")
        self.assertEqual(demo.isolated(self.job)["state"], "blocked")
        for update in (dict(source="history"), dict(decision="deny"), dict(revoked=True),
                       dict(start=101), dict(end=100), dict(round=2), dict(version="v1"),
                       dict(target="elsewhere"), dict(action="publish"), dict(task="other")):
            self.host["permit"] = dict(self.row["permit"], **update)
            self.assertEqual(self.read()["state"], "blocked")
        self.host["permit"] = self.row["permit"]
        self.assertEqual(self.read()["state"], "ready")
        self.host["current"] = False
        self.assertEqual(self.read()["state"], "blocked")

    def test_reconcile(self):
        self.current["resume"] = True
        self.row["in_flight"] = ["call-a"]
        result = demo.isolated(self.job)
        self.assertEqual(result["state"], "reconcile")
        self.assertFalse(result["automatic_resend"])
        self.assertEqual(result["in_flight"], ["call-a"])
        self.row["in_flight"] = []
        self.current["disconnected"] = True
        self.assertEqual(self.read()["state"], "reconcile")
        self.current["stop"] = True
        self.assertEqual(self.read()["state"], "stopped")

    def test_output_repeatable(self):
        result = demo.run()
        self.assertEqual(result, demo.run())
        self.assertTrue(all(not case["completed"] and not case["external_actions"] and
                            not case["automatic_resend"] for case in result["cases"].values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
