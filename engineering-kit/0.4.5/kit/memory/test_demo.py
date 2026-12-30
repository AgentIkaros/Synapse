"""Local CLI contracts using only the public smoke fixture and in-memory variations."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import demo

SAMPLE = ROOT / "smoke.json"


class Demo(unittest.TestCase):
    def invoke(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = demo.main(list(args))
        return code, json.loads(buf.getvalue())

    def check_skip(self, *args):
        code, report = self.invoke(*args)
        self.assertEqual(code, 2)
        self.assertEqual(report["status"], "not_run")
        self.assertIs(report["ran"], False)
        self.assertTrue(report["reason"])
        for field in ("closed", "basic", "guarded", "evaluation"):
            self.assertNotIn(field, report)

    def test_missing_and_invalid_flags(self):
        with patch.object(Path, "read_text", side_effect=AssertionError):
            for args in [(), ("--input",), ("--input", ""), ("--input", str(SAMPLE), "--smoke"),
                         ("--input", str(SAMPLE), "--input", str(SAMPLE))]:
                self.check_skip(*args)

    def test_missing_or_directory(self):
        with patch.object(Path, "read_text", side_effect=AssertionError):
            self.check_skip("--input", str(ROOT))
            self.check_skip("--input", str(SAMPLE / "missing.json"))

    def test_bad_input(self):
        for raw in ("{", "{}", '{"records":[{}],"cases":[]}', "[]"):
            with patch.object(Path, "read_text", return_value=raw):
                self.check_skip("--input", str(SAMPLE))
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.check_skip("--input", str(SAMPLE))

    def test_smoke_drift(self):
        with patch.object(demo, "SMOKE_DIGEST", "changed"):
            self.check_skip("--smoke")

    def test_smoke(self):
        code, r = self.invoke("--smoke")
        self.assertEqual((code, r["mode"], r["status"], r["ran"], r["synthetic"]),
                         (0, "smoke", "passed", True, True))
        self.assertEqual(r["guarded"], dict(tasks=3, exact=3, answerable=1,
                         answers_exact=1, must_withhold=2, unsafe_returns=0,
                         authorizations=0, pending_preserved=2, failed=[]))
        self.assertNotEqual(r["basic"]["failed"], [])
        self.assertEqual(r["closed"]["exact"], 0)

    def test_external(self):
        code, r = self.invoke("--input", str(SAMPLE))
        self.assertEqual((code, r["mode"], r["status"]), (0, "external", "passed"))
        self.assertTrue(r["synthetic"])

    def test_external_failure(self):
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        del sample["synthetic"]
        sample["cases"][0][5] = "wrong"
        with patch.object(Path, "read_text", return_value=json.dumps(sample)):
            code, r = self.invoke("--input", str(SAMPLE))
        self.assertEqual((code, r["status"], r["ran"]), (1, "failed", True))
        self.assertIsNone(r["synthetic"])
        self.assertEqual(r["guarded"]["failed"], ["smoke-cue"])

    def test_no_empty_or_duplicate_cases(self):
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        for cases in ([], [sample["cases"][0]] * 2, [["bad"]]):
            with patch.object(Path, "read_text", return_value=json.dumps(dict(sample, cases=cases))):
                self.check_skip("--input", str(SAMPLE))


if __name__ == "__main__":
    unittest.main()

