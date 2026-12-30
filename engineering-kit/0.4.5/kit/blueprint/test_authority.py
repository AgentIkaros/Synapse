"""Run python -I -B -X utf8 test_authority.py. No external calls."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

if __package__:
    from . import authority as a
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import authority as a

NOW = 2000000000


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.host = a.fixture()
        self.requests = self.host["requests"]
        self.decisions = self.host["decisions"]

    def run_check(self):
        result = a.evaluate(self.plan, self.host, now=NOW)
        self.assertFalse(result["executed"] or result["sent"])
        return result

    def refused(self):
        result = self.run_check()
        self.assertFalse(result["ok"])
        for key in ("routes", "groups", "covered", "blocked"):
            self.assertEqual(result[key], [])

    def test_fixture(self):
        before = deepcopy((self.plan, self.host))
        result = self.run_check()
        self.assertTrue(result["ok"])
        self.assertEqual([g["to"] for g in result["groups"]], ["owner", "build"])
        self.assertEqual([len(g["items"]) for g in result["groups"]], [2, 1])
        self.assertTrue(all(g["draft"] for g in result["groups"]))
        self.assertEqual(result["groups"][0]["items"], self.requests[:2])
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual([r["id"] for r in result["covered"]], ["four"])
        self.assertEqual([r["reasons"] for r in result["blocked"]], [["revoked"], ["platform_missing"]])
        self.assertEqual(result, self.run_check())
        self.assertEqual((self.plan, self.host), before)

    def test_skip_level(self):
        for target in ("lead", "owner"):
            self.requests[2]["to"] = target
            self.refused()

    def test_missing_lead(self):
        del self.host["lead"]
        self.refused()

    def test_missing_identity(self):
        del self.host["identity"]
        self.refused()

    def test_self_declared_lead(self):
        self.plan["lines"][0]["parent"] = "build"
        self.plan["lines"][1]["parent"] = None
        self.host["lead"] = "build"
        self.host["lines"] = deepcopy(self.plan["lines"])
        self.refused()

    def test_declared_override(self):
        self.plan["lead"] = "check"
        self.refused()

    def test_cycle(self):
        self.plan["lines"][1]["parent"] = "check"
        self.host["lines"] = deepcopy(self.plan["lines"])
        self.refused()

    def test_orphan(self):
        self.plan["lines"][2]["parent"] = "unknown"
        self.refused()

    def test_plan_tamper(self):
        self.plan["lines"][2]["parent"] = "lead"
        self.refused()

    def test_milestone_tamper(self):
        self.host["milestones"][-1]["round"] = 2
        self.refused()

    def test_wrong_version(self):
        for item in (self.host, self.host["identity"], self.requests[-1], self.decisions[0]):
            item["version"] = "old"
            self.refused()
            item["version"] = "vone"

    def test_missing_evidence(self):
        del self.requests[3]["evidence"]
        self.refused()

    def test_host_not_confirmed_or_expired(self):
        for item in (self.host, self.host["identity"]):
            item["confirmed"] = 1
            self.refused()
            item["confirmed"] = True
            item["expires_at"] = NOW
            self.refused()
            item["expires_at"] = NOW+600

    def test_request_cannot_grant(self):
        self.requests[3]["approved"] = True
        self.refused()

    def test_distinct_scope_or_action(self):
        for key in ("scope", "action"):
            self.requests[1][key] = "other"
            self.assertEqual(len(self.run_check()["groups"]), 3)

    def test_duplicate_conflict(self):
        self.requests[-1]["reason"] = "different"
        self.refused()

    def test_conflicting_subject_preserves_other_items(self):
        self.requests.append(dict(self.requests[0], id="new-identity", reversible=False))
        r=self.run_check()
        self.assertEqual([item["id"] for item in r["groups"][0]["items"]],["two"])
        self.assertEqual([i["id"] for i in r["blocked"] if "conflicting_subject" in i["reasons"]],["one","new-identity"])
        self.assertEqual([i["id"] for i in r["covered"]],["four"])

    def test_decision_cannot_expand(self):
        for field in ("object", "scope", "action", "reason", "evidence", "id", "reversible"):
            with self.subTest(field=field):
                record = self.decisions[0]
                old = record[field]
                record[field] = "different" if field != "reversible" else False
                result = self.run_check()
                self.assertEqual(result["covered"], [])
                self.assertIn("binding_mismatch", result["blocked"][0]["reasons"])
                record[field] = old

    def test_wrong_milestone_and_round(self):
        self.decisions[0]["round"] = 2
        self.refused()
        self.decisions[0]["round"] = 1
        self.decisions[0]["milestone"] = "scope"
        self.refused()

    def test_denied_expired_unconfirmed_future(self):
        for patch, reason in ((dict(status="denied"), "denied"),
                              (dict(expires_at=NOW), "expired"),
                              (dict(confirmed=False), "unconfirmed"),
                              (dict(starts_at=NOW+1), "not_yet_valid")):
            before = dict(self.decisions[0])
            self.decisions[0].update(patch)
            result = self.run_check()
            self.assertEqual(result["covered"], [])
            self.assertIn(reason, result["blocked"][0]["reasons"])
            self.decisions[0] = before

    def test_platform_absent(self):
        self.requests[3]["platform_ok"] = False
        result = self.run_check()
        self.assertEqual(result["covered"], [])
        self.assertIn("platform_missing", result["blocked"][0]["reasons"])

    def test_revocation_conflict(self):
        self.decisions.append(dict(self.decisions[0], status="revoked", id="another"))
        result = self.run_check()
        self.assertEqual(result["covered"], [])
        self.assertIn("revoked", result["blocked"][0]["reasons"])
        self.assertIn("conflict", result["blocked"][0]["reasons"])

    def test_no_host_no_trust(self):
        self.plan["approved"] = True
        self.host = None
        self.refused()

    def test_parent_sample(self):
        p = dict(project="test", version="vthree",
                 lines=[dict(id=k, parent=None if k=="lead" else "lead", label=k)
                        for k in ("lead", "model", "verify", "ship")],
                 milestones=[dict(id=k, line=v, round=r, label=k)
                             for k, v, r in [("scope","lead",1), ("adapter","model",1),
                                             ("sample","verify",1), ("merge","model",2),
                                             ("replay","verify",2), ("pack","ship",3)]])
        self.plan, self.host = a.fixture(p)
        result = self.run_check()
        self.assertEqual([g["to"] for g in result["groups"]], ["owner", "lead"])
        self.assertEqual(self.plan, p)


if __name__ == "__main__":
    unittest.main()

