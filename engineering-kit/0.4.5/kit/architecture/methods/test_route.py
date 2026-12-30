"""Offline route checks, including held steps and mixed recommendations."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("route", ROOT / "route.py")
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def ids(result, group="candidates"):
    return {row["id"] for row in result[group]}


class RuleTests(unittest.TestCase):
    def test_registry_and_replay(self):
        result = r.run()
        self.assertEqual(result, r.run())
        covered = set()
        for entry in result["cases"].values():
            x = entry["result"]
            covered.update(ids(x))
            self.assertFalse(x["executed"] or x["causal_claim"])
            self.assertFalse(ids(x) & ids(x, "held"))
        self.assertEqual(covered, {row["id"] for row in r.catalog()})
        self.assertEqual(len(covered), 11)

    def test_gate_is_local_and_strict(self):
        req = r.sample(["cause", "synthesize"], ["trial", "studies"], manipulable=True)
        for gate in r.GATES:
            for bad in (None, False, 1, "true"):
                req["checks"]["trial"][gate] = bad
                x = r.route(req)
                self.assertEqual(ids(x), {"M08"})
                self.assertIn("M04", ids(x, "held"))
                self.assertEqual(x["restricted_sources"], [{"source":"trial", "missing":[gate]}])
            req["checks"]["trial"][gate] = True
        self.assertEqual(ids(r.route(req)), {"M04", "M08"})
        del req["checks"]
        self.assertFalse(ids(r.route(req)))

    def test_cause_and_intervention(self):
        req = r.sample(["cause"], ["observations", "trial"], manipulable=False, risks=["confounding"])
        x = r.route(req)
        self.assertEqual(ids(x), {"M03"})
        self.assertFalse(x["causal_claim"])
        self.assertTrue(x["validity"])
        req["manipulable"] = True
        self.assertEqual(ids(r.route(req)), {"M03","M04"})
        for c in ("no_randomization", "no_intervention"):
            self.assertEqual(ids(r.route(dict(req, constraints=[c]))), {"M03"})

    def test_randomization_cannot_be_restored_by_adaptation(self):
        for rule in ("no_randomization","no_intervention"):
            req=r.sample(["experiment","adapt"],["trial"],manipulable=True,sequential_plan=True,
                         constraints=[rule])
            self.assertEqual(ids(r.route(req),"held"),{"M04","M05"})
            req=r.sample(["experiment","adapt"],["trial","measurements"],manipulable=True,
                         sequential_plan=True,constraints=[rule])
            report=r.route(req)
            self.assertEqual(ids(report),{"M05"})
            self.assertEqual(report["candidates"][0]["sources"],["measurements"])
            self.assertIn("排除试验",report["candidates"][0]["review"][0])

    def test_adaptation_and_budget(self):
        req = r.sample(["adapt"], ["trial"])
        self.assertFalse(ids(r.route(req)))
        req["sequential_plan"] = True
        self.assertFalse(ids(r.route(req)))
        req["manipulable"] = True
        self.assertEqual(ids(r.route(req)), {"M05"})
        self.assertFalse(ids(r.route(dict(req, constraints=["fixed_sample"]))))
        self.assertFalse(ids(r.route(dict(req, budget="none"))))
        del req["budget"]
        self.assertFalse(ids(r.route(req)))

    def test_independent_check(self):
        req = r.sample(["verify"], ["prior_result"])
        self.assertIn("同源复算", r.route(req)["candidates"][0]["review"][0])

    def test_mixed_and_incomplete(self):
        req = r.sample(["integrate", "interpret"], ["texts","measurements"])
        self.assertEqual(ids(r.route(req)), {"M09","M10"})
        del req["checks"]["measurements"]
        self.assertEqual(ids(r.route(req)), {"M09"})
        self.assertEqual(ids(r.route(req), "held"), {"M10"})

    def test_custom_without_override(self):
        m = dict(id="D-local", name="领域核查", questions=["local"], sources=["texts"],
                 face=["领域前提", "互证", "边界", "留证"])
        req = r.sample(["local", "interpret"], ["texts"])
        self.assertEqual(ids(r.route(req, [m])), {"D-local","M09"})
        del req["checks"]
        self.assertFalse(ids(r.route(req, [m])))
        for bad in (dict(m, id="M01"), dict(m, questions=["cause"]), dict(m, face=[])):
            with self.assertRaises(ValueError):
                r.route(req, [bad])

    def test_unknowns_fail(self):
        req = r.sample(["prove"], ["axioms"])
        for k in ("risks", "constraints", "questions", "sources"):
            with self.assertRaises(ValueError):
                r.route(dict(req, **{k:["unknown"]}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
