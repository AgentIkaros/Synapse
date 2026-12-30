import sys
from pathlib import Path
import unittest
import json
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import demo as d

class Explore(unittest.TestCase):
    def test_repeat(self):
        r=d.run()
        self.assertEqual(r,d.run())
        self.assertEqual(r["decision"]["action"],"switch")
        self.assertFalse(r["decision"]["executable"])
        self.assertEqual(r["spent"],96)
        self.assertEqual([t["matches"] for t in r["trials"]],[3,3,3])
        self.assertEqual([b["matches"] for b in r["branches"].values()],[12,12,12])

    def test_no_new_claim_without_material(self):
        r=d.run(available=False)
        self.assertEqual(r["decision"]["action"],"unknown")
        self.assertEqual(r["search"]["unknown"],["method","paper"])
        self.assertFalse(r["branches"] or r["checks"])
        self.assertEqual(r["decision"]["novelty"],"not_established")

    def test_unequal_metric(self):
        r=d.run(compare_metric="shorter-denominator")
        self.assertEqual(r["decision"]["action"],"rebaseline")
        self.assertFalse(r["checks"])

    def test_accounting(self):
        for n in (0,11,12,35,36,71,72,95):
            r=d.run(budget=n)
            self.assertLessEqual(r["spent"],n)
            self.assertEqual(r["pending"],["budget"])
            self.assertFalse(r["checks"])
        for n in (True,-1,97):
            self.assertRaises(ValueError,d.run,budget=n)

    def test_paired(self):
        r=d.run()
        a,b=r["checks"].values()
        self.assertEqual(a["inputs"],b["inputs"])
        self.assertNotEqual(a["inputs"],r["trials"][0]["inputs"])
        self.assertFalse(set(d.rows()).intersection(d.rows(True)))
        self.assertEqual([a["total"],b["total"]],[12,12])
        self.assertEqual([a["matches"],b["matches"]],[3,12])
        self.assertEqual(a["answers"][-3:],b["answers"][-3:])

if __name__=="__main__":unittest.main()
