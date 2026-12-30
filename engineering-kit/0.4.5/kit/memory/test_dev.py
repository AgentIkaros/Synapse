import unittest
from dataclasses import replace
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from recall import Record, Result, recall

R = Record("r0", "work", "dev#0", ((1,"B"),(0,"甲")), 2, 10, "dev", pending=True)


def ask(rows=(R,), **kwargs):
    return recall(rows, "work", **dict(dict(enabled=True, scope="dev", at=11), **kwargs))


class Development(unittest.TestCase):
    def test_off(self):
        self.assertEqual(recall(None, "work"), Result("disabled"))
        self.assertEqual(ask(enabled=1), Result("disabled"))

    def test_permission(self):
        self.assertEqual(ask(scope=None), Result("denied"))
        self.assertEqual(ask(scope="test"), Result("unavailable"))
        self.assertFalse(ask().grants_permission)

    def test_boundary(self):
        self.assertEqual(ask(at=9), Result("unavailable"))
        self.assertEqual(ask(at=10), Result("ok", "甲B", ("dev#0",), True))
        self.assertEqual(ask([replace(R,end=11)]), Result("inactive"))

    def test_rebuild(self):
        self.assertEqual(ask(budget=3), Result("budget", pending=True))
        self.assertEqual(ask(budget=4).text, "甲B")
        for bad in ((), ((0,"x"),), ((0,"x"),(0,"z")), ((0,"x"),(2,"z"))):
            self.assertEqual(ask([replace(R,parts=bad)]), Result("incomplete"))
        self.assertEqual(ask([replace(R,source="")]), Result("unsourced"))

    def test_conflict(self):
        self.assertEqual(ask([R, replace(R,id="x")]), Result("conflict"))
        self.assertEqual(ask([R,R]), Result("invalid"))
        for state in ("revoked","invalid","unknown"):
            self.assertEqual(ask([R, replace(R,id="x",start=11,state=state)]), Result("inactive"))

    def test_descendant(self):
        a = replace(R, id="a", key="parent", source="dev#1")
        b = replace(R, parents=("a",))
        self.assertEqual(ask([a,b]).citations, ("dev#0","dev#1"))
        for rows in ([b],[b,replace(a,parents=("r0",))],[b,replace(a,scope="other")],
                     [b,replace(a,state="revoked")],[a,b,replace(a,id="a2",start=11)]):
            self.assertEqual(ask(rows), Result("lineage"))


if __name__ == "__main__":
    unittest.main()
