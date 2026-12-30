"""Offline, purely synthetic role-contract tests."""
import json
from pathlib import Path
import sys
import unittest

if __package__:
    from . import roles
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import roles


class TestContract(unittest.TestCase):
    def setUp(self):
        self.doc = roles.load()

    def state(self, case, phase="join"):
        return roles.inspect_role(self.doc, case, phase=phase)["state"]

    def test_legend(self):
        self.assertEqual(roles.validate(self.doc), dict(ok=True, roles=10, soft=17, hard=12))
        for key, patch in [(1, dict(id="P0")), (2, dict(soft=["P2"])),
                           (3, dict(hard={"P1": "接口契约"})), (4, dict(soft=["P9", "P9"])),
                           (5, dict(face=["试"]*4)), (6, dict(escalate="机主")),
                           (7, dict(output="批准发布")), (8, dict(permission="自授权")),
                           (9, dict(hard={"P7": "独审结论"}))]:
            with self.subTest(key=key):
                doc = roles.load()
                doc["roles"][key].update(patch)
                self.assertRaises(ValueError, roles.validate, doc)

    def test_draft_is_not_a_join(self):
        for role in roles.IDS:
            case = roles.example(role)
            for field in ("inputs", "review", "permit", "allowed_action"):
                del case[field]
            result = roles.inspect_role(self.doc, case, phase="draft")
            self.assertEqual(result["state"], "provisional")
            self.assertFalse(result["counted"])
            for field in ("discard_cost", "version", "assumptions"):
                self.assertEqual(result[field], case[field])

    def test_bounds(self):
        for patch, expected in [(dict(topic=""), "missing_scope"), (dict(boundary=""), "missing_scope"),
                                (dict(draft_allowed=False), "not_authorized"),
                                (dict(writers={"local-P3": ["P3", "P4"]}), "writer_conflict")]:
            case = roles.example()
            case.update(patch)
            self.assertEqual(self.state(case, "draft"), expected)
        for patch in (dict(assumptions=[]), dict(discard_cost=-1), dict(discard_cost=True)):
            case = roles.example()
            case.update(patch)
            self.assertRaises(ValueError, self.state, case, "draft")

    def test_bad_inputs(self):
        for patch in (dict(output="other"), dict(version="v1"), dict(proof=" "),
                      dict(checked=False), dict(delta="unknown")):
            case = roles.example()
            case["inputs"]["P2"].update(patch)
            self.assertEqual(self.state(case), "wait_inputs")
        case["allowed_action"] = "交付"
        self.assertEqual(self.state(case), "not_authorized")
        case["writers"]["local-P3"] = ["P4"]
        self.assertEqual(self.state(case), "writer_conflict")

    def test_local_repair(self):
        summary = roles.run()
        json.dumps(summary)
        cases = summary["cases"]
        self.assertEqual(cases["waiting"]["missing"], ["P1", "P2"])
        self.assertEqual(cases["affected"]["differences"], ["P2"])
        self.assertEqual(cases["affected"]["actor"], "actor-P3")
        self.assertEqual(cases["unaffected"]["state"], "ready_to_verify")
        self.assertEqual([k for k, v in cases.items() if v["counted"]], ["readback"])
        self.assertTrue(all(v["external_actions"] == 0 for v in cases.values()))

    def test_review_conflicts(self):
        for role in ("P7", "P9"):
            for actor in ("earlier-author", "actor-P3", "actor-P6"):
                case = roles.example(role)
                case["actors"]["P7"] = case["review"]["reviewer"] = actor
                self.assertEqual(self.state(case), "review_conflict")
            case = roles.example(role)
            case["review"].update(decision="return", origin="P4")
            result = roles.inspect_role(self.doc, case, phase="join")
            self.assertEqual((result["to"], result["actor"]), ("P4", "actor-P4"))
            case["review"]["version"] = "old"
            self.assertEqual(self.state(case), "wait_review")

    def test_permissions(self):
        for role in ("P8", "P9"):
            case = roles.example(role)
            case["now"] = 9000000
            self.assertEqual(self.state(case), "ready_to_verify")
            case["permit"] = None
            result = roles.inspect_role(self.doc, case, phase="join")
            self.assertEqual(result["may_request_by"], "P0")
            for patch in (dict(versions=["v1"]), dict(start=101), dict(end=100),
                          dict(decision="deny"), dict(revoked=True), dict(source="policy"),
                          dict(project="other"), dict(target="other"), dict(action="other")):
                case = roles.example(role)
                case["permit"].update(patch)
                self.assertEqual(self.state(case), "stop")

    def test_explicit_scope_intersection(self):
        for role in ("P8","P9"):
            for patch in (dict(round=2),dict(round=True),dict(task="other"),dict(version="v1"),
                          dict(versions=["v1"],version="v2"),dict(versions=["v2"],version="other")):
                case=roles.example(role)
                case["permit"].update(patch)
                case["receipt"]=dict({k:case[k] for k in roles.BINDING},output="目标端回执",proof="real-test",checked=True)
                self.assertEqual(self.state(case),"stop")
            case=roles.example(role)
            case["permit"].update(round=1,task=case["task"],version="v2",versions=["v1","v2"])
            self.assertEqual(self.state(case),"ready_to_verify")

    def test_no_implied_limits(self):
        case = roles.example("P9")
        case["version"] = case["review"]["version"] = "v3"
        for value in case["inputs"].values():
            value["version"] = "v3"
        self.assertEqual(self.state(case), "ready_to_verify")
        case["permit"].update(start=100)
        self.assertEqual(self.state(case), "ready_to_verify")
        case["permit"].update(end=101, versions=["v3"])
        self.assertEqual(self.state(case), "ready_to_verify")

    def test_project_target_task_round(self):
        original = roles.example("P9")
        for which in ("P7","P8","review","receipt"):
            for field in (*roles.BINDING,"proof"):
                case = roles.example("P9")
                case["receipt"] = dict({k:original[k] for k in roles.BINDING},
                                       output="目标端回执", checked=True, proof="readback")
                self.assertEqual(self.state(case),"verified")
                record = case[which] if which in case else case["inputs"][which]
                record[field] = "" if field == "proof" else "other"
                self.assertNotEqual(self.state(case),"verified")
        case = roles.example("P9")
        case["review"]["proof"] = "another-review"
        self.assertEqual(self.state(case),"wait_review")

    def test_stop_precedes_any_work(self):
        for key in roles.IDS:
            for phase in ("join","draft"):
                for patch in (dict(cancelled=True),dict(platform="deny"),dict(platform=None),dict(cancelled=None)):
                    case = roles.example(key)
                    case.update(patch)
                    self.assertEqual(self.state(case,phase),"stop")

    def test_receipt_binding(self):
        for patch in (dict(version="v1"), dict(project="x"), dict(target="elsewhere"),
                      dict(proof=""), dict(checked=False), dict(output="许可核对结果")):
            case = roles.example("P9")
            case["receipt"] = dict(project="demo", version="v2", target="sandbox",
                                   output="目标端回执", task="demo-A", round=1, checked=True, proof="synthetic")
            case["receipt"].update(patch)
            self.assertEqual(self.state(case), "ready_to_verify")


if __name__ == "__main__":
    unittest.main(verbosity=2)
