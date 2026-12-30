"""Synthetic cases only. Run python -I -B -X utf8 test_graph.py."""
import copy
import sys
import unittest
from pathlib import Path

if __package__:
    from .graph import project
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from graph import project


def sample():
    plan = dict(schema="work-map/1", project="example", version="v-one",
                lines=[dict(id="lead", label="统筹", parent=None),
                       dict(id="red", label="设计", parent="lead"),
                       dict(id="blue", label="验证", parent="lead")],
                milestones=[dict(id="d", label="回看", line="blue", round=3),
                            dict(id="c", label="合并", line="red", round=2),
                            dict(id="b", label="验证", line="blue", round=1),
                            dict(id="a", label="设计", line="red", round=1),
                            dict(id="e", label="记录", line="blue", round=1)],
                edges=[dict(source=a, target=b, kind=k) for a, b, k in
                       [("a", "c", "gate"), ("b", "c", "gate"), ("c", "d", "gate"),
                        ("a", "e", "depends")]])
    reviews = [dict(id=m["id"], round=m["round"], author=m["line"], reviewer="audit",
                    decision="passed", proof=m["id"]*64, at=10*m["round"] + (m["id"]=="e"),
                    expires=90) for m in plan["milestones"]]
    return plan, dict(project="example", version="v-one", reviews=reviews)


class Tests(unittest.TestCase):
    def setUp(self):
        self.plan, self.facts = sample()
        self.rows = {r["id"]: r for r in self.facts["reviews"]}

    def read(self):
        self.out = project(self.plan, self.facts, now=50)
        return {n["id"]: n for n in self.out["nodes"]}

    def test_all(self):
        before = copy.deepcopy((self.plan, self.facts))
        nodes = self.read()
        self.assertEqual((self.out["verified"], self.out["total"]), (5, 5))
        self.assertEqual(nodes["c"]["upstream"], ["a", "b"])
        self.assertEqual(nodes["c"]["gate_in"], ["a", "b"])
        self.assertEqual(nodes["a"]["gate_out"], ["c"])
        self.assertEqual(nodes["a"]["downstream"], ["c", "e"])
        self.assertEqual(self.out["lines"][0]["children"], ["red", "blue"])
        self.assertEqual([l["verified"] for l in self.out["lines"]], [5, 2, 3])
        self.out["edges"][0]["target"] = "x"
        self.assertEqual(before, (self.plan, self.facts))

    def test_partial(self):
        self.rows["b"].update(decision="pending", proof="")
        nodes = self.read()
        self.assertEqual(nodes["b"]["state"], "pending")
        self.assertEqual(nodes["c"]["blocked_by"], ["b"])
        self.assertEqual(nodes["c"]["proof"], "")
        self.assertEqual(nodes["d"]["blocked_by"], ["c"])
        self.assertEqual(self.out["verified"], 2)
        self.assertEqual([r["verified"] for r in self.out["rounds"]], [2, 0, 0])

    def test_ready(self):
        self.facts["reviews"] = []
        self.assertEqual(self.read()["a"]["state"], "ready")
        self.assertEqual(self.read()["c"]["blocked_by"], ["a", "b"])

    def test_invalidated(self):
        for change, state in [({"decision": s}, s) for s in ("revoked", "error", "failed")] + [
                ({"expires": 50}, "expired"), ({"at": 51}, "invalid"),
                ({"reviewer": "red"}, "invalid"), ({"proof": ""}, "invalid")]:
            with self.subTest(change=change):
                self.setUp()
                self.rows["a"].update(change)
                nodes = self.read()
                self.assertEqual(nodes["a"]["state"], state)
                self.assertEqual(self.out["verified"], 1)
                self.assertEqual(nodes["e"]["state"], "blocked")
                self.assertEqual(nodes["d"]["state"], "blocked")

    def test_time(self):
        for at in (9, 10):
            self.rows["c"]["at"] = at
            self.assertEqual(self.read()["c"]["state"], "invalid")
            self.assertEqual(self.read()["d"]["state"], "blocked")

    def test_bad_bindings(self):
        for change in (dict(id="missing"), dict(round=2), dict(author="blue"),
                       dict(proof="c"*64), dict(at=False), dict(proof="bad"),
                       dict(expires=10), dict(decision="approved"), dict(style="green")):
            with self.subTest(change=change):
                self.setUp()
                self.rows["a"].update(change)
                self.assertRaises(ValueError, self.read)
        for key in ("version", "project"):
            self.setUp()
            self.facts[key] = "mismatch"
            self.assertRaises(ValueError, self.read)
        self.setUp()
        self.facts["reviews"].append(self.rows["a"])
        self.assertRaises(ValueError, self.read)

    def test_network(self):
        for a, b, k in [("a","a","depends"), ("a","c","gate"), ("c","b","gate"),
                        ("a","b","gate"), ("a","d","depends"), ("e","a","depends"),
                        ("lead","b","depends"), ("a","b","style")]:
            with self.subTest(a=a, b=b, k=k):
                self.setUp()
                self.plan["edges"].append(dict(source=a, target=b, kind=k))
                self.assertRaises(ValueError, self.read)
        self.setUp()
        self.plan["lines"][1]["parent"] = "blue"
        self.plan["lines"][2]["parent"] = "red"
        self.assertRaises(ValueError, self.read)

    def test_bad_plan(self):
        for change in (dict(label="A/B"), dict(label="x"*13), dict(style="red"),
                       dict(id="lead"), dict(id="a"), dict(id="A"), dict(line=[]),
                       dict(round=0), dict(round=True), dict(round=4)):
            with self.subTest(change=change):
                self.setUp()
                self.plan["milestones"][0].update(change)
                self.assertRaises(ValueError, self.read)
        self.setUp()
        self.plan["lines"] += [dict(id="l"+str(i), label="工作", parent="lead")
                               for i in range(7)]
        self.assertRaises(ValueError, self.read)

    def test_long_chain(self):
        self.plan["milestones"] = [dict(id=f"m{i}", label="测试", line="red", round=1)
                                   for i in range(3000)]
        self.plan["edges"] = [dict(source=f"m{i}", target=f"m{i+1}", kind="depends")
                              for i in range(2999)]
        self.facts["reviews"] = []
        self.assertEqual(self.read()["m2999"]["blocked_by"], ["m2998"])
        self.assertEqual(self.out["total"], 3000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
