"""Bounded, local-only experiment runner. Commit and review the spec before use."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time

FIELDS = ("trial", "seed", "commit", "metric", "seconds", "status", "artifact")


def git(root, *args):
    return subprocess.check_output(("git", "-C", str(root), *args))


def fingerprint(root, names):
    output = {}
    for name in names:
        p = (root / name).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            raise ValueError(f"Expected a local file inside the worktree: {name}")
        output[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return output


def run(root, spec, trial, seed, out):
    head = git(root, "rev-parse", "HEAD").decode().strip()
    base = git(root, "rev-parse", spec["base"] + "^{commit}").decode().strip()
    if (trial == "baseline") != (head == base):
        raise ValueError("Run baseline at its frozen commit, candidate at a distinct commit")
    if out == root or out.is_relative_to(root):
        raise ValueError("Put receipts outside the experiment worktree")
    frozen = fingerprint(root, spec["frozen"])
    if frozen != spec["frozen"]:
        raise ValueError("Frozen inputs or evaluator changed")
    allowed = set(spec["editable"])
    if not allowed or allowed.intersection(frozen):
        raise ValueError("Explicit editable paths disjoint from frozen inputs required")
    delta = git(root, "diff", "--no-renames", "--name-only", "-z", base, head)
    changed = set(delta.decode("utf-8").strip("\0").split("\0")) - {""}
    if changed - allowed:
        raise ValueError(f"Candidate modified out-of-scope files: {sorted(changed - allowed)}")
    # Verify the working copies consumed by the experiment, not only Git history.
    dirty = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if git(root, "status", "--porcelain=v1", "--", *sorted(allowed)):
        raise ValueError("Commit edits to candidate files before running")
    cap = float(spec["seconds"])
    if not math.isfinite(cap) or not 0 < cap <= 900 or seed not in spec["seeds"]:
        raise ValueError("Invalid time cap or unregistered seed")
    out.mkdir(parents=True, exist_ok=True)
    receipt = out / f"{trial}-{seed}.json"
    with receipt.open("x", encoding="utf-8") as f:
        start = time.monotonic()
        status, metric, log, err = "crash", None, "", ""
        try:
            env = {**os.environ, "AUTOLOOP_SEED": str(seed)}
            scratch = out / "scratch"
            scratch.mkdir(exist_ok=True)
            env.update(TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch))
            p = subprocess.run(spec["command"], cwd=root, env=env, capture_output=True, timeout=cap)
            log, err = p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
            if p.returncode == 0:
                payload = json.loads(log.splitlines()[-1])
                metric, checks = payload["metric"], payload["checks"]
                if isinstance(metric, bool) or not isinstance(metric, (int, float)) or not math.isfinite(metric):
                    raise ValueError("Expected one finite numeric metric")
                status = "measured" if checks and all(checks.values()) and all(
                    type(v) is bool for v in checks.values()) else "guard_failed"
        except subprocess.TimeoutExpired:
            status = "timeout"
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            err += "\n" + str(exc)
            metric = None
        elapsed = time.monotonic() - start
        if (fingerprint(root, spec["frozen"]) != frozen or
                git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all") != dirty):
            status = "workspace_changed"
        row = dict(zip(FIELDS, (trial, seed, head, metric, round(elapsed, 3), status, receipt.name)))
        json.dump({**row, "stdout": log, "stderr": err}, f, ensure_ascii=False, indent=2)
    log_file = out / "results.tsv"
    new = not log_file.exists()
    with log_file.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        if new:
            writer.writeheader()
        writer.writerow(row)
    print(json.dumps(row, ensure_ascii=False))
    return 0 if status == "measured" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--trial", required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}", args.trial):
        parser.error("Invalid trial label")
    try:
        result = run(args.worktree.resolve(), json.loads(args.spec.read_text(encoding="utf-8-sig")),
                     args.trial, args.seed, args.out.resolve())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    raise SystemExit(result)


if __name__ == "__main__":
    main()
