"""Independent local checks of the public contract; no generated files."""
from copy import deepcopy
from html.parser import HTMLParser
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, mock_open

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("uiux_check", ROOT / "tools/uiux_check.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []
        self.ids = []
        self.progress = []

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        for key in ("href", "src"):
            if key in attrs:
                self.paths.append(attrs[key])
        if attrs.get("role") == "progressbar":
            self.progress.append(attrs)


class UIContract(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "tokens/tokens.json").read_text("utf-8"))

    def test_token_values_and_css_agree(self):
        self.assertEqual(CHECK.validate_tokens(self.data), [])
        self.assertEqual(CHECK.css_token_errors(self.data, (ROOT / "css/tokens.css").read_text("utf-8")), [])
        changed = deepcopy(self.data)
        changed["themes"]["light"]["text"] = "#ffffff"
        self.assertIn("css-token-drift:light", CHECK.css_token_errors(changed, (ROOT / "css/tokens.css").read_text("utf-8")))

    def test_contrast_known_extremes(self):
        self.assertAlmostEqual(CHECK.contrast_ratio("#000000", "#ffffff"), 21)
        self.assertAlmostEqual(CHECK.contrast_ratio("#112233", "#112233"), 1)
        self.assertTrue(all(row["ok"] for row in CHECK.contrast_results(self.data)))

    def test_invalid_tokens_and_low_contrast_fail(self):
        changed = deepcopy(self.data)
        changed["pairs"][0]["minimum"] = True
        self.assertIn("token-pair-fields", CHECK.validate_tokens(changed))
        changed = deepcopy(self.data)
        changed["themes"]["light"]["text"] = changed["themes"]["light"]["surface"]
        self.assertFalse(CHECK.contrast_results(changed)[0]["ok"])

    def test_scan_rejects_risky_styles_and_preserves_line_numbers(self):
        css = "/* first\nsecond */\na { outline: none; color: #fff; background: url(https://example.invalid/a); }"
        findings = CHECK.scan_css(css)
        self.assertEqual({row["code"] for row in findings}, {"focus-removed", "color-outside-tokens", "remote-resource"})
        self.assertTrue(all(row["line"] == 3 for row in findings))
        self.assertEqual(CHECK.scan_css("a { color: var(--synapse-text); }"), [])
        self.assertEqual(CHECK.scan_css("html { scroll-behavior: auto; }"), [])
        self.assertTrue(any(f["code"] == "legacy-expression" for f in CHECK.scan_css("a { behavior: url(local.htc); }")))
        self.assertEqual(CHECK.scan_css((ROOT / "css/ux.css").read_text("utf-8")), [])

    def test_relative_scale_and_motion_guidance(self):
        findings = CHECK.scan_css("a { border-radius: 3rem; font-size: 0.5rem; transition: opacity 2s; }")
        self.assertEqual({f["code"] for f in findings}, {"radius-scale-outside-guidance", "font-scale-outside-guidance", "motion-duration-outside-guidance"})
        self.assertEqual(CHECK.scan_css("a { border-radius: var(--bs-border-radius); font-size: 1rem; transition-duration: 150ms; }"), [])
        self.assertEqual(CHECK.scan_css("a { font-size: 16px; }")[0]["code"], "absolute-style-scale")

    def test_baseline_is_explicit_new_file_only(self):
        opened = mock_open()
        with patch.object(Path, "open", opened):
            CHECK.write_baseline("synthetic.json", [])
        opened.assert_called_once_with("x", encoding="utf-8", newline="\n")
        with patch.object(Path, "open", side_effect=FileExistsError):
            with self.assertRaises(FileExistsError):
                CHECK.write_baseline("existing.json", [])
        with patch.object(CHECK, "read_text", return_value='{"old_rules": []}'):
            with self.assertRaises(ValueError):
                CHECK.read_baseline("old.json")

    def test_scan_max_does_not_hide_failure_and_baseline_cannot_waive_errors(self):
        warning = {"code": "font-scale-outside-guidance", "severity": "warning", "line": 1}
        for known, expected in ((set(), 1), ({("css/ux.css", warning["code"], 1, "warning")}, 0)):
            output = io.StringIO()
            with patch.object(CHECK, "scan_css", return_value=[warning.copy()]), patch.object(CHECK, "read_baseline", return_value=known), redirect_stdout(output):
                result = CHECK.main(["scan", "css/ux.css", "--strict", "--json", "--max", "0", "--baseline", "synthetic.json"])
            self.assertEqual(result, expected)
            self.assertEqual(json.loads(output.getvalue())["total_findings"], 1)
            self.assertEqual(json.loads(output.getvalue())["findings"], [])
        error = {"code": "remote-resource", "severity": "error", "line": 1}
        with patch.object(CHECK, "scan_css", return_value=[error]), patch.object(CHECK, "read_baseline", return_value={("css/ux.css", "remote-resource", 1, "error")}), redirect_stdout(io.StringIO()):
            self.assertEqual(CHECK.main(["scan", "css/ux.css", "--baseline", "synthetic.json"]), 1)

    def test_manifest_files_and_runtime_dependencies(self):
        manifest = json.loads((ROOT / "module.json").read_text("utf-8"))
        self.assertEqual(manifest["name"], "uiux")
        self.assertEqual(manifest["requires"], [])
        self.assertIn("vendor/bootstrap.min.css", manifest["files"])
        self.assertIn("vendor/LICENSE", manifest["files"])
        for relative in manifest["files"]:
            path = ROOT / relative
            self.assertTrue(path.resolve().is_relative_to(ROOT), relative)
            self.assertTrue(path.is_file(), relative)

    def test_demo_local_assets_and_progress(self):
        parser = Links()
        parser.feed((ROOT / "demo/index.html").read_text("utf-8"))
        self.assertEqual(len(set(parser.ids)), len(parser.ids))
        for relative in parser.paths:
            if relative.startswith("#"):
                self.assertIn(relative[1:], parser.ids)
            else:
                self.assertNotIn(":", relative)
                self.assertTrue((ROOT / "demo" / relative).resolve().is_file(), relative)
        self.assertEqual(len(parser.progress), 1)
        self.assertEqual((parser.progress[0]["aria-valuenow"], parser.progress[0]["aria-valuemax"]), ("2", "3"))

    def test_compatibility_cli(self):
        for args in (("tokens",), ("contrast", "--strict"), ("scan", "css/ux.css", "--strict"),
                     ("tokens", "--tokens", "tokens/tokens.json", "--css", "css/tokens.css"),
                     ("contrast", "--tokens", "tokens/tokens.json", "--strict"),
                     ("scan", "css/ux.css", "--json", "--max", "2", "--strict")):
            proc = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/uiux_check.py"), *args],
                                  cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
