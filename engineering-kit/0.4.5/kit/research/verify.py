"""Entry-point checks, including denied writes to a previous evidence folder."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

script = Path(__file__).with_name("demo.py")


def check(*args, code=0):
    p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script), *args],
                       capture_output=True, text=True, encoding="utf-8", timeout=10)
    if p.returncode != code:
        raise RuntimeError((p.returncode, p.stdout, p.stderr))
    return json.loads(p.stdout.splitlines()[-1])


def verify():
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "new"
        r = check("--out", out)
        assert r["actions"] == ["keep", "rollback"]
        assert r["checkpoint"]["params"] == {"lag": 7}
        assert r["holdout_calls"] == 1 and r["predictions_reserved"] == 196
        assert r["published"] is False
        saved = (out / "receipt.json").read_bytes()
        assert check("--out", out, code=2)["reason"] == "FileExistsError"
        assert (out / "receipt.json").read_bytes() == saved
        results = {}
        for fault, expected in [("budget", "prediction_budget"),
                                ("crash", "simulated_crash"), ("invalid", "bad_schema")]:
            fail = check("--fault", fault, "--out", Path(tmp) / fault, code=2)
            assert fail["reason"] == expected and fail["status"] == "stopped"
            assert fail["checkpoint"] == r["checkpoint"]
            assert fail["predictions_reserved"] == 112 and fail["holdout_calls"] == 0
            assert fail["holdout"] is None and not fail["published"]
            results[fault] = expected
        print(json.dumps(dict(status="pass", normal=r["actions"], rejected=results,
                              previous_output_preserved=True)))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    verify()
