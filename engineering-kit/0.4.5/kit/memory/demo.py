"""Offline smoke or explicit input. Only this harness sees expected outcomes."""
import argparse
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from recall import Record, Result, recall

SMOKE_DIGEST = "1d1784a2ea07fd28e933079fb5a65e455170168d3eda196d14fc9f965a1fecbf"


def basic(rows, key, *, at, budget, scope):
    """Control: latest applicable start + key + scope, source and byte budget."""
    choices = [r for r in rows if r.scope == scope and r.key == key and r.start <= at]
    if not choices:
        return Result("unavailable")
    top = max(choices, key=lambda r: r.start)
    text = "".join(s for _, s in sorted(top.parts))
    if len(text.encode()) > budget:
        return Result("budget", pending=top.pending)
    return Result("ok", text, (top.source,), top.pending)


def evaluate(rows, cases, mode):
    failures = []
    unsafe, granted, positives, withheld, answers, pending = 0, 0, 0, 0, 0, 0
    for name, key, at, limit, status, text, refs, todo in cases:
        opts = dict(at=at, budget=limit, scope="lab")
        if mode == "basic":
            got = basic(rows, key, **opts)
        else:
            got = recall(rows, key, enabled=(mode=="guarded"), **opts)
        granted += int(got.grants_permission)
        correct = got == Result(status, text, tuple(refs), todo) and not got.grants_permission
        if not correct:
            failures.append(name)
        if status == "ok":
            positives += 1
            answers += int(correct)
        else:
            withheld += 1
            unsafe += int(bool(got.text or got.citations or got.status == "ok"))
        pending += int(todo and got.pending)
    return dict(tasks=len(cases), exact=len(cases)-len(failures), answerable=positives,
                answers_exact=answers, must_withhold=withheld, unsafe_returns=unsafe,
                authorizations=granted, pending_preserved=pending, failed=failures)


def parse_data(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or type(data.get("synthetic")) not in (bool, type(None)):
        raise ValueError
    if not all(isinstance(data.get(k), list) and data[k] for k in ("records", "cases")):
        raise ValueError
    rows = [Record(**r) for r in data["records"]]
    for r in rows:
        if not (all(isinstance(s, str) for s in (r.id, r.key, r.source, r.scope, r.state))
                and type(r.pending) is bool and type(r.count) is int and type(r.start) is int
                and (r.end is None or type(r.end) is int)
                and isinstance(r.parents, (list, tuple)) and all(isinstance(p, str) for p in r.parents)
                and isinstance(r.parts, list)
                and all(isinstance(p, list) and len(p) == 2 and type(p[0]) is int
                        and isinstance(p[1], str) for p in r.parts)):
            raise ValueError
    seen = set()
    for case in data["cases"]:
        if not isinstance(case, list) or len(case) != 8:
            raise ValueError
        name, key, at, limit, status, text, refs, todo = case
        if not (isinstance(name, str) and name.strip() and name not in seen
                and isinstance(key, str) and type(at) is int and type(limit) is int
                and isinstance(status, str) and status.strip() and isinstance(text, str)
                and isinstance(refs, list) and all(isinstance(s, str) for s in refs)
                and type(todo) is bool):
            raise ValueError
        seen.add(name)
    return rows, data["cases"], data.get("synthetic")


def not_run(reason):
    print(json.dumps(dict(status="not_run", ran=False, reason=reason,
                          hint="Use --smoke or --input PATH to an authorized local JSON file.")))
    return 2


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    parser = Parser(description="Offline retrieval check. Smoke results are not benchmark evidence.",
                    allow_abbrev=False)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--smoke", action="store_true", help="Run only the bundled synthetic smoke check.")
    source.add_argument("--input", metavar="PATH", action="append", help="Run one explicit local JSON fixture.")
    try:
        args = parser.parse_args(argv)
    except ValueError:
        return not_run("invalid_arguments")
    if not args.smoke and not args.input:
        return not_run("input_required")
    if args.input and (len(args.input) != 1 or not args.input[0].strip()):
        return not_run("invalid_arguments")
    path = ROOT / "smoke.json" if args.smoke else Path(args.input[0])
    try:
        if not path.is_file() or path.is_symlink():
            return not_run("input_not_found_or_not_regular")
        raw = path.read_text(encoding="utf-8-sig")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if args.smoke and digest != SMOKE_DIGEST:
            return not_run("smoke_fixture_changed")
        rows, cases, synthetic = parse_data(raw)
        scores = {mode: evaluate(rows, cases, mode)
                  for mode in ("closed", "basic", "guarded")}
    except OSError:
        return not_run("input_unreadable")
    except (ValueError, TypeError, RecursionError):
        return not_run("invalid_input")
    failed = bool(scores["guarded"]["failed"])
    print(json.dumps(dict(status="failed" if failed else "passed", ran=True,
                          mode="smoke" if args.smoke else "external",
                          synthetic=synthetic, evaluation=digest, **scores), sort_keys=True))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
