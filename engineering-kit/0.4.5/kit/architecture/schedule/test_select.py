"""Plan selection tests. These only exercise the synthetic dispatcher."""
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import simulate as s
import select_work as p

class Selection(unittest.TestCase):
    def test_same_decision_before_replay(self):
        f=s.load()
        expected=p.choose(p.prepare(f),3)
        with self.assertRaises(ValueError):
            p.choose(f,3)
        f["scenarios"]={"other":{"slots":3,"versions":{"fixture":"v900"}}}
        self.assertEqual(expected,p.choose(p.prepare(f),3))
        self.assertEqual(expected["selected"]["early"],["stub"])
        self.assertEqual(p.run(),p.run())

    def test_full_and_empty_reproduce_controls(self):
        f=s.load()
        ids={b["id"] for b in f["branches"]}
        for name in f["scenarios"]:
            self.assertEqual(s.simulate(f,name,"early"),s.simulate(f,name,"early",early_ids=ids))
            a=s.simulate(f,name,"early",early_ids=set())
            a["policy"]="wait"
            self.assertEqual(s.simulate(f,name,"wait"),a)
        with self.assertRaises(ValueError):
            s.simulate(f,"baseline","early",early_ids={"other"})

    def test_options(self):
        report=p.run()
        for plan in report["plans"].values():
            self.assertEqual((len(plan["options"]),plan["states"]),(16,16))
            for option in plan["options"]:
                self.assertEqual(option["admissible"],option["worst"]<=plan["wait"])
                if option["admissible"]:
                    self.assertLessEqual(plan["selected"]["unchanged"],option["unchanged"])
        for r in report["replay"].values():
            self.assertEqual((r["permission_rejections"],r["conflict_rejections"],r["duplicates"]),(2,2,1))
            self.assertLessEqual(r["total"],report["plans"][str(r["peak"])]["wait"])
            self.assertGreaterEqual(r["merge_start"],r["contract_ready"])

    def test_no_waste_and_no_permission(self):
        f=s.load()
        self.assertEqual(p.choose(p.prepare(f),3,max_waste=0)["selected"]["early"],[])
        f["host"]["revoked"].append("stub")
        blocked=p.choose(p.prepare(f),3)
        self.assertEqual(blocked["status"],"hold")
        self.assertIn("stub",blocked["blocked"])
        self.assertNotIn("selected",blocked)

if __name__=="__main__":
    unittest.main()
