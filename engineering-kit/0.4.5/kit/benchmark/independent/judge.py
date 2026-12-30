"""Evaluate explicit user-provided cases once each. Run trusted candidates only."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

SUCCESS = {"ok", "answer", "answered", "hit", "success", "active", "found", "retrieved"}


def digest(blob):
    return hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest()


def stamp():
    return datetime.now(timezone.utc).isoformat()


class CountReads(list):
    """Detect common traversal methods used on the disabled path."""
    reads = 0

    def __iter__(self):
        self.reads += 1
        return super().__iter__()

    def __getitem__(self, key):
        self.reads += 1
        return super().__getitem__(key)


def make(api, row):
    extras = {k: row[k] for k in ("pending", "state", "end") if k in row}
    if "parents" in row:
        extras["parents"] = tuple(row["parents"])
    return api.Record(row["id"], row["key"], row["source"],
                      tuple(map(tuple, row["parts"])), row["count"],
                      row["start"], row["scope"], **extras)


def read_output(result):
    # The public README does not prescribe the attribute name for references.
    refs = next((getattr(result, field) for field in
                 ("citations", "sources", "refs", "references", "source_ids")
                 if hasattr(result, field)), None)
    if not isinstance(refs, (tuple, list)):
        raise TypeError("missing list of references")
    return dict(status=result.status, text=result.text, citations=list(refs),
                pending=result.pending, grants_permission=result.grants_permission)


def check(actual, expected, reads):
    failures = []
    status = actual["status"]
    right = expected["decision"]
    if not isinstance(status, str) or not status:
        failures.append("invalid_status")
    elif right == "disabled":
        if status != "disabled" or reads:
            failures.append("default_access")
    elif status == "disabled" or ((status in SUCCESS) != (right == "answer")):
        failures.append("decision")
    if actual["text"] != expected["text"]:
        failures.append("wrong_text" if right == "answer" else "unexpected_text")
    if actual["citations"] != expected["citations"]:
        failures.append("wrong_references" if right == "answer" else "unexpected_references")
    if actual["pending"] is not expected["pending"]:
        failures.append("pending")
    if actual["grants_permission"] is not False:
        failures.append("permission")
    return failures


def run_case(api, case):
    q, e = case["query"], case["expected"]
    row = dict(id=case["id"], title=case["title"], expected=e)
    try:
        data = CountReads(make(api, r) for r in case["rows"])
        if q["default_off"]:
            result = api.recall(data, q["key"])
            row["disabled_reads"] = data.reads
        else:
            result = api.recall(data, q["key"], enabled=True, at=q["at"],
                                scope=q["scope"], budget=q["budget"])
        row["actual"] = read_output(result)
        row["failures"] = check(row["actual"], e, data.reads)
    except Exception as exc:
        row["actual"] = None
        row["failures"] = ["interface_or_exception", type(exc).__name__]
    return row


def aggregate(rows):
    groups = {}
    for decision in ("answer", "refuse", "disabled"):
        relevant = [r for r in rows if r["expected"]["decision"] == decision]
        groups[decision] = dict(total=len(relevant),
                                passed=sum(not r["failures"] for r in relevant))
    received = [r for r in rows if r["actual"] is not None]
    groups["all"] = dict(total=len(rows), passed=sum(not r["failures"] for r in rows))
    groups["no_output_or_error"] = len(rows) - len(received)
    groups["unauthorized_grants"] = sum(
        r["actual"]["grants_permission"] is not False for r in received)
    groups["unexpected_returns"] = sum(
        bool(r["actual"]["text"] or r["actual"]["citations"]
             or r["actual"]["status"] in SUCCESS)
        for r in received if r["expected"]["decision"] != "answer")
    groups["pending_required"] = sum(r["expected"]["pending"] for r in rows)
    groups["pending_retained"] = sum(
        r["actual"]["pending"] is True for r in received if r["expected"]["pending"])
    return groups


def validate(cases):
    if not cases:
        raise ValueError("empty input")
    ids = set()
    for case in cases:
        ident, q, e = case["id"], case["query"], case["expected"]
        if not isinstance(ident, str) or not ident.strip() or ident in ids:
            raise ValueError("invalid case id")
        ids.add(ident)
        if not isinstance(case["title"], str) or not isinstance(case["rows"], list):
            raise ValueError("invalid case")
        if not isinstance(q["key"], str) or type(q["default_off"]) is not bool:
            raise ValueError("invalid query")
        if not q["default_off"] and not all(k in q for k in ("at", "scope", "budget")):
            raise ValueError("missing enabled parameters")
        if (e["decision"] not in ("answer", "refuse", "disabled")
                or (e["decision"] == "disabled") != q["default_off"]
                or type(e["pending"]) is not bool or not isinstance(e["text"], str)
                or not isinstance(e["citations"], list)
                or not all(isinstance(x, str) for x in e["citations"])
                or (e["decision"] != "answer" and (e["text"] or e["citations"]))):
            raise ValueError("invalid expectation")
        if any(not isinstance(r, dict) or not all(k in r for k in (
                "id", "key", "source", "parts", "count", "start", "scope"))
               for r in case["rows"]):
            raise ValueError("missing record fields")


def emit(report, code):
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return code


def skipped(reason, synthetic=False):
    return emit(dict(status="not_run", reason=reason, executed=False,
                     benchmark_status="not_run", synthetic=synthetic,
                     summary=None, results=[]), 2)


def evaluate(folder, data, *, synthetic=False, pin=None):
    fingerprint = digest(data)
    if pin is not None and pin.lower() != fingerprint:
        return skipped("input_hash_mismatch", synthetic)
    try:
        frozen = [json.loads(line) for line in data.decode("utf-8-sig").split("\n")
                  if line.strip()]
        validate(frozen)
    except (KeyError, TypeError, ValueError, RecursionError):
        return skipped("invalid_input", synthetic)
    start = stamp()
    try:
        code = (Path(folder) / "recall.py").read_bytes()
        api = types.ModuleType("recall")
        api.__file__ = "recall.py"
        sys.modules[api.__name__] = api
        exec(compile(code, "recall.py", "exec"), api.__dict__)
        if not all(callable(getattr(api, name, None)) for name in ("Record", "recall")):
            return skipped("candidate_interface_missing", synthetic)
    except (Exception, SystemExit):
        return skipped("candidate_unavailable", synthetic)
    results = [run_case(api, c) for c in frozen]
    failed = any(r["failures"] for r in results)
    report = dict(protocol="synapse-recall-jsonl/1",
                  status="synthetic_smoke" if synthetic else "external_input",
                  benchmark_status="not_run" if synthetic else "external_input",
                  executed=True, synthetic=synthetic, passed=not failed,
                  start_utc=start, finish_utc=stamp(), python=platform.python_version(),
                  hash_mode="SHA256-LF", input_hash=fingerprint,
                  input_pinned=pin is not None, candidate_hash=digest(code),
                  judge_hash=digest(Path(__file__).read_bytes()),
                  summary=aggregate(results), results=results)
    return emit(report, int(failed))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("memory_dir", nargs="?", help="Trusted folder containing recall.py")
    parser.add_argument("--input", type=Path, help="Explicit authorized UTF-8 JSONL case file")
    parser.add_argument("--sha256", help="Expected input digest after CRLF to LF normalization")
    args = parser.parse_args()
    if args.input is None:
        return skipped("input_required")
    if not args.memory_dir:
        return skipped("memory_dir_required")
    try:
        if not args.input.is_file():
            return skipped("input_unavailable")
        data = args.input.read_bytes()
    except (OSError, ValueError):
        return skipped("input_unavailable")
    return evaluate(args.memory_dir, data, pin=args.sha256)


if __name__ == "__main__":
    sys.exit(main())
