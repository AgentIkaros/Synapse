"""Regression tests for synthetic study state, with no real registration or release."""
import json
import sys
from copy import deepcopy
from pathlib import Path
import unittest

if __package__:
    from . import demo as d
else:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import demo as d


class Study(unittest.TestCase):
    def setUp(self):
        self.r,self.h = d.fixture()

    def check(self,status,reason=None):
        original = deepcopy((self.r,self.h))
        v=d.evaluate(self.r,self.h)
        self.assertEqual((self.r,self.h),original)
        self.assertEqual(v["status"],status)
        if reason:
            self.assertEqual(v["reason"],reason)
        self.assertFalse(v["registered"] or v["published"] or v["decision"]["breakthrough"])
        return v

    def test_repeatability(self):
        data=d.run()
        self.assertEqual(json.loads(json.dumps(data)),d.run())
        self.assertEqual(len(data["cases"]),sum(data["counts"].values()))
        self.assertTrue(all(set(d.FIELDS)<=c.keys() for c in data["cases"]))

    def test_no_blind_set_required(self):
        for k in ("theory","qualitative"):
            self.r,self.h=d.fixture(k)
            self.assertNotIn("holdout",self.r["plan"])
            self.assertNotIn("R18",self.check("archived")["trace"])

    def test_reporting_nodes(self):
        self.assertEqual(self.check("archived")["trace"][-3:],["R08","R09","R14"])
        self.r["outcomes"].pop()
        self.assertEqual(self.check("needs_evidence")["trace"][-2:],["R14","R12"])
        self.r["sources"][0]["original"]=False
        self.assertEqual(self.check("needs_evidence")["trace"][-1],"R15")

    def test_deferred_plan_is_not_a_run(self):
        self.r,self.h=d.runtime_fixture("plateau")
        result=self.check("planned")
        self.assertEqual(result["decision"]["remaining"],0)
        self.assertFalse(result["next_round"]["executable"])
        self.assertTrue(result["next_round"]["requires_new_budget"])

    def test_method_combination(self):
        self.assertEqual(self.check("archived")["methods"],["M06","M09","M10"])
        self.r["methods"].remove("M09")
        self.check("blocked","method_mismatch")

    def test_unverified_original(self):
        self.r["sources"][0]["quote"]="unverified summary"
        self.check("needs_evidence","unverified_original")

    def test_original_missing(self):
        self.r["sources"].pop()
        self.check("needs_evidence","missing_prior_or_failure")

    def test_source_withdrawn(self):
        self.h["withdrawn"]=["prior"]
        self.check("stopped","withdrawn_source")

    def test_authority_withdrawn(self):
        self.h["active"]=False
        self.check("stopped","withdrawn_permission")

    def test_preconditions(self):
        self.h["inputs"]=["texts"]
        self.check("blocked","unavailable_input")

    def test_premortem(self):
        self.r["risks"][0]["response"]=""
        self.check("blocked","incomplete_premortem")

    def test_confounds(self):
        del self.r["alternatives"]["confounder"]
        self.check("blocked","missing_alternative")

    def test_edit_after_freeze(self):
        self.r["plan"]["outputs"].remove("delta")
        self.check("blocked","plan_changed_or_late")

    def test_late_plan(self):
        self.r["plan"]["recorded"]=3
        self.h["seal"]=d.fingerprint(d.prerequisites(self.r))
        self.check("blocked","plan_changed_or_late")

    def test_pilot_after_execution(self):
        self.h["pilot_at"]=5
        self.check("stopped","pilot_not_passed")

    def test_drift_or_anomaly(self):
        for k in ("drift","anomaly"):
            self.r["monitor"][k]=True
            self.assertNotIn("R13",self.check("stopped","drift_or_anomaly")["trace"])
            self.r["monitor"][k]=False

    def test_monitor_tamper(self):
        self.h["monitor"]["drift"]=True
        self.check("stopped","monitor_mismatch")

    def test_omit_zero(self):
        self.r["outcomes"]=[x for x in self.r["outcomes"] if x["id"]!="delta"]
        v=self.check("needs_evidence","unreported_outcomes")
        self.assertEqual(v["missing_outputs"],["delta"])

    def test_relabel_zero(self):
        next(x for x in self.r["outcomes"] if x["id"]=="delta")["status"]="observed"
        self.check("needs_evidence","unclassified_result")

    def test_duplicate(self):
        self.r["outcomes"].append(deepcopy(self.r["outcomes"][0]))
        self.check("needs_evidence","duplicate_or_unplanned")

    def test_evidence(self):
        self.r["evidence"].clear()
        self.check("needs_evidence","evidence_mismatch")

    def test_undeclared_deviation(self):
        self.h["deviations"].append("sampling")
        self.check("needs_evidence","deviation_mismatch")

    def test_account_for_failure(self):
        self.r,self.h=d.failure_fixture()
        v=self.check("inconclusive","reported_failure")
        self.assertTrue(v["reconciled"])
        self.assertTrue(v["next_round"]["requires_new_plan"])
        self.r["outcomes"].remove(next(x for x in self.r["outcomes"] if x["status"]=="failed"))
        self.check("needs_evidence","unreported_outcomes")

    def test_stale_review(self):
        self.r["checks"]["seal"]="another-version"
        self.check("needs_evidence","inspection_incomplete")

    def test_plateau(self):
        self.r,self.h=d.runtime_fixture("plateau")
        v=self.check("planned")
        self.assertEqual(v["decision"]["action"],"switch")
        self.assertEqual(v["trace"][-9:],["R07","R19","R20","R21","R22","R23","R24","R12","R02"])
        self.assertEqual(v["decision"]["baseline"],self.r["baseline"])
        self.assertEqual(v["decision"]["target"],self.r["target"])

    def test_surprise(self):
        for k in ("unexpected_good","unexpected_bad"):
            self.r,self.h=d.runtime_fixture(k)
            v=self.check("planned","counterexample_requires_repair")
            self.assertEqual(v["trace"][-9],"R08")
            self.assertEqual(len(v["branches"]),2)
            self.assertEqual(v["decision"]["action"],"retain")

    def test_budget_limit(self):
        self.r,self.h=d.runtime_fixture("plateau",exhausted=True)
        v=self.check("inconclusive","budget_limit")
        self.assertFalse(v["branches"])
        self.assertEqual(v["trace"][-3:],["R24","R12","R14"])

    def test_no_reliable_sources(self):
        self.r,self.h=d.runtime_fixture("plateau",reliable=False)
        v=self.check("inconclusive","originals_unavailable")
        self.assertFalse(v["search"]["known"])
        self.assertEqual(v["decision"]["novelty"],"not_established")

    def test_same_measurement_only(self):
        self.r,self.h=d.runtime_fixture("plateau",different=True)
        v=self.check("planned","new_comparison_version")
        self.assertNotEqual(v["next_round"]["version"],v["version"])
        self.assertEqual(v["decision"]["action"],"rebaseline")

    def test_incomplete_branch(self):
        self.r,self.h=d.runtime_fixture("plateau")
        del self.h["receipts"]["contrast"]
        self.check("inconclusive","unverified_branch")

    def test_no_author_inspection(self):
        self.h["authors"].append("examiner")
        self.check("blocked","author_or_wrong_reviewer")
        self.r,self.h=d.runtime_fixture("plateau")
        self.h["authors"].append("examiner")
        self.check("inconclusive","unverified_branch")

    def test_duplicate_proof_precedes_rebaseline(self):
        for changed in (False,True):
            self.r,self.h=d.runtime_fixture("unexpected_good")
            receipts=self.h["receipts"]
            receipts["contrast"]["proof"]=receipts["replay"]["proof"]
            if changed:receipts["contrast"]["metric"]={"id":"revised"}
            out=self.check("inconclusive","unverified_branch")
            self.assertEqual([x["state"] for x in out["branches"]],["unverified","unverified"])
            self.assertEqual(out["decision"]["action"],"unknown")

    def test_pilot_and_drift_preserve_diagnosis(self):
        for k,v in (("pilot","failed"),("drift",True),("anomaly",True)):
            a,b=d.fixture()
            a["monitor"][k]=b["monitor"][k]=v
            out=d.evaluate(a,b)
            self.assertEqual(out["status"],"stopped")
            self.assertEqual(out["trace"][-2:],["R07","R19"])
            self.assertTrue(any(p.startswith("R20:") for p in out["pending"]))
            self.assertNotIn("R13",out["trace"])

    def test_branch_receipt_reuse(self):
        self.r,self.h=d.runtime_fixture("plateau")
        self.h["receipts"]["contrast"]=self.h["receipts"]["replay"]
        self.check("inconclusive","unverified_branch")

    def test_runtime_no_silent_omissions(self):
        for exhausted in (True,False):
            self.r,self.h=d.runtime_fixture("plateau",exhausted=exhausted)
            self.r["outcomes"].pop()
            self.check("needs_evidence")

    def test_signal_removal(self):
        self.r,self.h=d.runtime_fixture("plateau")
        self.r["signals"].clear()
        self.check("blocked","signal_mismatch")


if __name__=="__main__":
    unittest.main()
