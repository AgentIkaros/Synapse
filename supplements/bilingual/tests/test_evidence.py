"""Fictional independent source review. Never contacts an external service."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit"))
import kit
from assign import evidence


class Review(unittest.TestCase):
    def setUp(self):
        self.base = ROOT / "examples/review"
        self.host = kit.engine.get(ROOT / "examples/host.json")
        self.job, self.scope, self.sources, self.form = [
            kit.engine.get(self.base / (f + ".json")) for f in ("job", "scope", "sources", "confirmed")]
        self.material = (self.base / "result.md").read_bytes().decode("utf8")
        self.packet = self.build()

    def build(self):
        self.scope["binding"] = self.job
        return kit.engine.assemble(self.job, self.scope, self.host["request"], kit.select(self.host))[0]

    def evaluate(self):
        return evidence.check(self.packet, self.material, self.sources, self.form)

    def test_cli(self):
        args = [ROOT / "examples/host.json", self.base / "job.json", self.base / "scope.json"]
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            dest = Path(tmp) / "review-order"
            args.append(dest)
            result = kit.main(["prepare", *map(str, args)])
            self.assertTrue(result["source_review"]["required"])
            self.assertTrue((dest / "SOURCE_REVIEW.md").is_file())
            args += [self.base / "result.md", self.base / "sources.json"]
            self.assertEqual(kit.main(["review-plan", *map(str, args)])["decision"], "pending")
            ok = kit.main(["gate", *map(str, args), str(self.base / "confirmed.json")])
            self.assertFalse(ok["semantic_verification"] or ok["release_authorized"])
            with self.assertRaises(ValueError):
                kit.main(["gate", *map(str, args), str(self.base / "false-quote.json")])

    def test_large_review(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            args = [str(p) for p in (ROOT / "examples/host.json", self.base / "job.json",
                                     self.base / "scope.json", root / "order")]
            kit.main(["prepare", *args])
            material = root / "material.md"
            sources = root / "sources.json"
            review = root / "review.json"
            material.write_bytes(("注\n" * 1300).encode())
            sources.write_bytes(b"[]")
            args += [str(material), str(sources)]
            form = kit.main(["review-plan", *args])
            form.update(independent=True, omissions_checked=True, decision="confirmed")
            for row in form["rows"]:
                row["no_citation_reason"] = "注"
            data = json.dumps(form, ensure_ascii=False, separators=(",", ":")).encode()
            self.assertGreater(len(data), 65536)
            review.write_bytes(data)
            with self.assertRaises(ValueError):
                kit.engine.get(review)
            result = kit.main(["gate", *args, str(review)])
            self.assertEqual((result["lines"], result["claims"]), (1300, 0))
            self.assertFalse(result["semantic_verification"] or result["release_authorized"])
            review.write_bytes(data.replace(b'"independent":true', b'"independent":false'))
            with self.assertRaisesRegex(ValueError, "incomplete independent review"):
                kit.main(["gate", *args, str(review)])
            review.write_bytes(data[:-1] + b',"independent":true}')
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                kit.main(["gate", *args, str(review)])
            review.write_bytes(data.ljust(4 * 1024 * 1024))
            self.assertEqual(kit.main(["gate", *args, str(review)])["lines"], 1300)
            with review.open("ab") as f:
                f.write(b" ")
            with self.assertRaisesRegex(ValueError, "exceeds 4 MiB"):
                kit.main(["gate", *args, str(review)])
            review.write_bytes(data)
            sources.write_bytes(b"[]".ljust(65537))
            with self.assertRaisesRegex(ValueError, "single local JSON"):
                kit.main(["gate", *args, str(review)])
            sources.write_bytes(b"[]")
            material.write_bytes(b"M" * 65537)
            with self.assertRaisesRegex(ValueError, "local UTF-8"):
                kit.main(["review-plan", *args])

    def test_assignment(self):
        spec = self.job["execution"]
        for reviewer in [None, "", "worker", "writer", "WORKER"]:
            spec["reviewer"] = reviewer
            with self.assertRaises(ValueError):
                self.build()
        spec["reviewer"] = "checker"
        for channels in [[], ["unlisted"], ["local", "local"]]:
            spec["channels"] = channels
            with self.assertRaises(ValueError):
                self.build()
        del self.job["execution"]
        with self.assertRaises(ValueError):
            self.build()

    def test_all_roles_require_review(self):
        for role, node, post in [("execute", "E26", "P5"), ("audit", "R13", "P7"),
                                 ("orchestrate", "E02", "P0"), ("architecture", "E05", "P1")]:
            self.job.update(node=node, post=post)
            self.job["execution"]["reviewer"] = None
            self.scope.update(read_only=True, available=["method", "interfaces"])
            self.scope["access"]["writable_outputs"] = []
            for k in ("request", "grant"):
                self.host[k].update(role=role, effort="medium" if role == "execute" else "max")
            self.host["capabilities"][0]["effort"] = self.host["request"]["effort"]
            with self.assertRaisesRegex(ValueError, "independent reviewer"):
                self.build()

    def test_missing_review_and_wrong_reviewer(self):
        for change in (dict(independent=False), dict(reviewer="worker"), dict(decision="pending"),
                       dict(omissions_checked=False), dict(rows=[])):
            with self.assertRaises(ValueError):
                evidence.check(self.packet, self.material, self.sources, dict(self.form, **change))

    def test_support(self):
        for field, value in [("support", "opposite"), ("support", "partial"), ("source", "missing"),
                             ("support", "secondary"), ("line", 2), ("locator", ""), ("quote", "unrelated"),
                             ("conditions", "湿润条件下"), ("verdict", "pending"), ("values", []),
                             ("values", [{"number": "12", "unit": "g"}]), ("rationale", "")]:
            bad = deepcopy(self.form)
            bad["rows"][0]["claims"][0][field] = value
            with self.assertRaises(ValueError):
                evidence.check(self.packet, self.material, self.sources, bad)

        for opposite in ("干燥条件下，样筐质量不是 12 kg。",
                         "干燥条件下，mass is not 12 kg."):
            sources = deepcopy(self.sources)
            sources[0]["lines"] = [opposite]
            bad = deepcopy(self.form)
            bad["sources_digest"] = evidence.digest(sources)
            bad["rows"][0]["claims"][0]["quote"] = opposite
            with self.assertRaisesRegex(ValueError, "negation mismatch"):
                evidence.check(self.packet, self.material, sources, bad)

    def test_source_classification(self):
        for patch in (dict(accessible=False), dict(kind="secondary"), dict(version=""),
                      dict(origin=""), dict(lines=["干燥条件下，样筐质量为 21 kg。"])):
            sources = [dict(self.sources[0], **patch)]
            report = dict(self.form, sources_digest=evidence.digest(sources))
            with self.assertRaises(ValueError):
                evidence.check(self.packet, self.material, sources, report)

    def test_stale(self):
        with self.assertRaises(ValueError):
            evidence.check(self.packet, self.material + "改动", self.sources, self.form)
        self.job["round"] += 1
        with self.assertRaises(ValueError):
            evidence.check(self.build(), self.material, self.sources, self.form)
        self.sources[0]["version"] = "new"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_no_citations(self):
        for line in ["建议复查。", "质量为 12 kg。", "据报道，该设备符合要求。"]:
            form = evidence.draft(self.packet, line, [])
            form.update(independent=True, decision="confirmed", omissions_checked=True)
            with self.assertRaises(ValueError):
                evidence.check(self.packet, line, [], form)
            form["rows"][0]["no_citation_reason"] = "纯建议"
            if line == "建议复查。":
                self.assertEqual(evidence.check(self.packet, line, [], form)["claims"], 0)
            else:
                with self.assertRaises(ValueError):
                    evidence.check(self.packet, line, [], form)


if __name__ == "__main__":
    unittest.main(verbosity=2)
