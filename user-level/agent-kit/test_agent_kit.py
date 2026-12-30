"""Contract tests for explicit project-local materials; no runtime invocation."""
from pathlib import Path
import contextlib
import io
import json
import tempfile
import unittest
import sys
KIT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(KIT))
import install

class MaterialKitTest(unittest.TestCase):
    def test_catalogue_is_plain_material(self):
        cat = json.loads((KIT / "materials/manifest.json").read_text("utf-8"))
        self.assertEqual(cat["schema"], "synapse-material-catalog/1")
        self.assertFalse(cat["automatic_host_binding"])
        for item in cat["materials"]:
            path = KIT / item["path"]
            self.assertTrue(path.is_file())
            self.assertTrue(path.resolve().is_relative_to(KIT))
            self.assertFalse(path.read_text("utf-8").startswith("---\n"))
        self.assertTrue(all(item["target"] in ("host", "codex", "dsh") for item in cat["materials"]))

    def test_review_and_privacy_meaning_remains(self):
        review = (KIT / "materials/roles/reviewer.md").read_text("utf-8")
        for marker in ("只读不代改", "拒绝自审", "同版核对", "诚实标未测", "依据："):
            self.assertIn(marker, review)
        for relative in ("materials/roles/worker.md", "materials/guides/dispatch-gate.md", "codex/AGENTS-snippet.md"):
            self.assertIn("{{PRIVACY_CONFIG}}", (KIT / relative).read_text("utf-8"))

    def test_plan_export_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"; root.mkdir()
            rows = install.plan(root, "all", "DEMO-KIT", "DEMO-PRIVACY")
            self.assertEqual(install.apply(rows, True), 0)
            self.assertFalse((root / ".synapse").exists())
            self.assertEqual(install.apply(rows), 0)
            self.assertEqual({p.relative_to(root / ".synapse/agent-kit/licenses/synapse").as_posix()
                              for p in (root / ".synapse/agent-kit/licenses/synapse").rglob("*") if p.is_file()},
                             set(("LICENSE", "docs/LICENSE.zh-CN.md", "docs/THIRD-PARTY.md")))
            for name in ("LICENSE", "docs/LICENSE.zh-CN.md", "docs/THIRD-PARTY.md"):
                self.assertEqual((root / ".synapse/agent-kit/licenses/synapse" / name).read_bytes(), (KIT.parents[1] / name).read_bytes())
            self.assertTrue(all(r["state"] == "same" for r in install.plan(root, "all", "DEMO-KIT", "DEMO-PRIVACY")))
            target = next(r["path"] for r in rows if r["path"].name == "worker.md")
            target.write_text("user edited\n", "utf-8")
            self.assertEqual(install.apply(install.plan(root, "all", "DEMO-KIT", "DEMO-PRIVACY")), 2)
            self.assertEqual(target.read_text("utf-8"), "user edited\n")

    def test_check_requires_complete_unchanged_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            def query(*flags):
                stream = io.StringIO()
                with contextlib.redirect_stdout(stream):
                    code = install.main(["--project-root", str(root), "--target", "host", *flags])
                return code, json.loads(stream.getvalue())

            self.assertEqual(query("--dry-run")[0], 0)
            code, result = query("--check")
            self.assertEqual((code, result["check"]), (1, "missing"))
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(query()[0], 0)
            code, result = query("--check")
            self.assertEqual((code, result["check"]), (0, "match"))
            folder = root / ".synapse/agent-kit/licenses/synapse"
            missing = folder / "docs/THIRD-PARTY.md"
            missing.unlink()
            code, result = query("--check")
            self.assertEqual((code, result["check"]), (1, "missing"))
            self.assertFalse(missing.exists())
            (folder / "LICENSE").write_bytes(b"local edit")
            code, result = query("--check")
            self.assertEqual((code, result["check"]), (2, "different"))
            self.assertEqual((folder / "LICENSE").read_bytes(), b"local edit")
            self.assertFalse(missing.exists())

    def test_unknown_target_is_not_read_or_migrated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root / "unrecognized-entry").mkdir()
            with self.assertRaises(ValueError): install.plan(root)
            self.assertFalse((root / ".synapse").exists())

    def test_project_required_and_legacy_target_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): install.main(["--check"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): install.main(["--project-root", "DEMO", "--target", "unsupported-host"])

if __name__ == "__main__": unittest.main()
