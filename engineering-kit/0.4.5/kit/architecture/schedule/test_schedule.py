"""Offline regression checks. No live scheduler, identity or project access."""
import json
from pathlib import Path
import sys
import unittest

if __package__:
    from . import simulate as s
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import simulate as s


class TestSchedule(unittest.TestCase):
    def setUp(self):
        self.f = s.load()

    def trial(self, scenario="baseline", policy="early"):
        return s.simulate(self.f,scenario,policy)

    def test_repeatable(self):
        data = s.run()
        self.assertEqual(data,s.run())
        self.assertEqual(json.loads(json.dumps(data)), data)

    def test_frozen_outcomes(self):
        expected = {"baseline":[50,28,19], "pressure":[50,33,27],
                    "mismatch":[50,28,27], "adverse":[50,28,30]}
        for key, results in expected.items():
            self.assertEqual([self.trial(key,p)["total"] for p in s.POLICIES],results)

    def test_slots_and_work(self):
        for name,trials in s.run()["scenarios"].items():
            slots = self.f["scenarios"][name]["slots"]
            for p,r in trials.items():
                self.assertEqual(1 if p=="serial" else slots,r["slots"])
                self.assertEqual(r["peak"],r["slots"])
                work = 0
                overlap = 0
                for t in range(r["total"]):
                    active = [e for e in r["timeline"] if e["start"] <= t < e["finish"]]
                    self.assertLessEqual(len(active),r["slots"])
                    self.assertEqual(len(active),len({e["id"] for e in active}))
                    useful = sum(e["useful"] for e in active)
                    work += useful
                    overlap += int(useful >= 2)
                self.assertEqual(work,50)
                self.assertEqual(overlap,r["productive_overlap"])
                self.assertEqual(sum(e["finish"]-e["start"] for e in r["timeline"]),work+r["rework"])

    def test_real_dependency(self):
        for group in s.run()["scenarios"].values():
            for r in group.values():
                self.assertEqual(r["contract_ready"],12)
                self.assertEqual(len(r["verified"]),4)
                self.assertEqual(max(r["verified"].values()),r["merge_start"])
                for e in r["timeline"]:
                    self.assertEqual(e["start"]-e["ready"],e["queue"])
                    if e["phase"] in ("check","merge"):
                        self.assertGreaterEqual(e["start"],r["contract_ready"])
                self.assertTrue(all(m["verified"] is False for m in r["milestones"] if m["event"]=="draft"))

    def test_one_branch_rework(self):
        r = self.trial("mismatch")
        self.assertEqual(r["discarded"],{"sketch":8})
        self.assertEqual(r["rework"],10)
        self.assertEqual([e["id"] for e in r["timeline"] if e["phase"]=="redo"],["sketch"])
        self.assertEqual([m["interface"] for m in r["milestones"] if m["id"]=="sketch"
                          and m["event"]=="checked"],["v2"])

    def test_bad_guesses_slower(self):
        r = self.trial("adverse")
        self.assertGreater(r["total"],self.trial("adverse","wait")["total"])
        self.assertEqual(r["discarded"]["notes"],4)
        self.assertEqual(r["cleanup"],6)

    def test_dedup_alias_and_denial(self):
        r = self.trial()
        self.assertEqual((r["conflict_rejections"],r["permission_rejections"],r["duplicates"]),(2,2,1))
        self.assertEqual({e["id"] for e in r["rejections"] if e["reason"]=="conflict"},{"collision","alias"})
        self.assertEqual({e["id"] for e in r["rejections"] if e["reason"]=="permission"},{"missing","revoked"})
        self.assertEqual(s.canonical("Work/../work/./NOTES.md"),"work/notes.md")
        for path in ("../work/x","/absolute/x","a/../../b","x:name","dir/CON.txt","dir/name.","x~1"):
            with self.assertRaises(ValueError):
                s.canonical(path)

    def test_no_authority(self):
        self.f["host"]["topic"] = False
        for p in s.POLICIES:
            r = self.trial(policy=p)
            self.assertFalse(r["timeline"])
            self.assertIsNone(r["total"])

    def test_blocked_branch_only(self):
        self.f["host"]["revoked"].append("sketch")
        r = self.trial()
        self.assertNotIn("sketch",r["verified"])
        self.assertEqual(len(r["verified"]),3)
        self.assertIsNone(r["merge_start"])

    def test_host_path_does_not_follow_changed_input(self):
        self.f["branches"][1]["path"] = "work/new.svg"
        self.assertIn("sketch",self.trial()["blocked"])

    def test_contract_denied(self):
        self.f["host"]["revoked"].append("contract")
        r = self.trial()
        self.assertFalse(r["verified"])
        self.assertIsNone(r["merge_start"])
        self.assertTrue(all(e["provisional"] and not e["useful"] for e in r["timeline"]))

    def test_revocation_wins_at_finish(self):
        for stamp in (1,8,12,16,17,19):
            self.f["host"]["revoke_at"] = {"sketch":stamp}
            r = self.trial()
            self.assertIsNone(r["total"])
            self.assertFalse(any(m["event"]=="merged" for m in r["milestones"]))
            self.assertIn("sketch",r["blocked"])

    def test_revoke_during_check(self):
        self.f["host"]["revoke_at"] = {"contract":13}
        r = self.trial()
        self.assertFalse(r["verified"])
        self.assertIsNone(r["total"])

    def test_version_skew(self):
        self.f["host"]["version"]="old"
        self.assertEqual(self.trial()["elapsed"],0)

    def test_one_slot(self):
        self.f["slots"] = 1
        r = self.trial()
        self.assertEqual(r["total"],50)
        self.assertEqual(r["productive_overlap"],0)


if __name__ == "__main__":
    unittest.main()
