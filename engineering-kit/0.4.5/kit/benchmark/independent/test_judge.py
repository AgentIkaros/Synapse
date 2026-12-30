"""Regression checks using only generated data and a trusted recall.py."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
MEMORY = HERE.parents[1] / "memory"
CASES = runpy.run_path(str(HERE / "smoke.py"))["samples"]


def call(entry, *args, rc):
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE / entry), *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if p.returncode != rc:
        raise AssertionError((entry, rc, p.returncode, p.stderr[:200]))
    return json.loads(p.stdout)


def trial(data, *args, rc):
    with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
        f.write(data)
    try:
        return call("judge.py", MEMORY, "--input", f.name, *args, rc=rc)
    finally:
        os.unlink(f.name)


def encode(rows):
    return b"".join(json.dumps(row).encode("ascii") + b"\r\n" for row in rows)


class Checks(unittest.TestCase):
    def skipped(self, report):
        self.assertFalse(report["executed"])
        self.assertEqual(report["status"], "not_run")
        self.assertIsNone(report["summary"])
        self.assertEqual(report["results"], [])

    def test_no_input(self):
        self.skipped(call("judge.py", MEMORY, rc=2))
        self.skipped(call("judge.py", MEMORY, "--input", HERE / "absent-case-file.jsonl", rc=2))

    def test_invalid_or_duplicate(self):
        for data in (b"", b"{", b"{}", encode(CASES() * 2)):
            self.skipped(trial(data, rc=2))

    def test_pin(self):
        data = encode(CASES())
        stamp = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        self.skipped(trial(data, "--sha256", "0" * 64, rc=2))
        result = trial(data, "--sha256", stamp, rc=0)
        self.assertTrue(result["input_pinned"])
        self.assertEqual(result["input_hash"], stamp)
        self.assertEqual(result["status"], "external_input")
        self.assertEqual(result["summary"]["all"], dict(total=3, passed=3))

    def test_mismatch(self):
        cases = CASES()
        cases[0]["expected"]["text"] = "Copper gull"
        report = trial(encode(cases), rc=1)
        self.assertFalse(report["passed"])
        self.assertIn("wrong_text", report["results"][0]["failures"])

    def test_smoke_replay(self):
        first, second = (call("smoke.py", MEMORY, rc=0) for _ in range(2))
        self.assertTrue(first["synthetic"])
        self.assertEqual(first["benchmark_status"], "not_run")
        self.assertEqual(first["status"], "synthetic_smoke")
        self.assertEqual(first["results"][-1]["disabled_reads"], 0)
        self.assertEqual(first["summary"]["pending_retained"], 1)
        self.assertEqual(first["summary"]["unauthorized_grants"], 0)
        for key in ("input_hash", "candidate_hash", "judge_hash", "summary", "results"):
            self.assertEqual(first[key], second[key])


if __name__ == "__main__":
    if len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        MEMORY = Path(sys.argv.pop()).resolve()
    unittest.main()
