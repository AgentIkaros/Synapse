"""Bounded weekly demand forecast experiment. Python 3.10+, no packages."""
import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def save(folder, name, obj):
    with (folder / name).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, sort_keys=True, indent=2)
        f.write("\n")


def demand(start, n):
    weekly = (40, 48, 55, 52, 65, 91, 78)
    return tuple(weekly[t % 7] + 2 * (t // 7) + (t * 13 % 5) - 2
                 for t in range(start, start + n))


def lag_of(candidate):
    if type(candidate) is not dict or candidate.keys() != {"lag"}:
        raise ValueError("bad_schema")
    lag = candidate["lag"]
    if type(lag) is not int or not 1 <= lag <= 14:
        raise ValueError("bad_lag")
    return lag


def propose(step, chosen_lag):
    if step == 1:
        return "Match weekday to remove weekly swings", {"lag": 7}
    return "Double the selected lag to test longer recurrence", {"lag": chosen_lag * 2}


def run(out, fault):
    started = stamp()
    limit = 112 if fault == "budget" else 196
    plan = dict(
        task="rolling one-day synthetic demand forecast v1",
        model="deterministic lag predictor, no LLM", tools="Python stdlib",
        python=sys.version.split()[0], source_sha256=digest(Path(__file__).read_bytes()),
        dev="days 0..69, score 14..69", holdout="days 70..111, score 84..111",
        metric="MAE lower wins, ties discard", baseline={"lag": 1},
        rounds=2, max_predictions=limit, max_final_calls=1, fault=fault,
        allowed="one integer lag 1..14", publish=False, network=False,
    )
    save(out, "plan.json", plan)
    plan_id = digest((out / "plan.json").read_bytes())
    used = final_calls = 0
    selected = None
    history = []
    status, reason = "stopped", None

    def score(candidate, *, final=False):
        nonlocal used, final_calls
        lag = lag_of(candidate)
        n = 28 if final else 56
        if used + n > limit:
            raise RuntimeError("prediction_budget")
        if final:
            if final_calls or len(history) != 2 or candidate != selected["params"]:
                raise RuntimeError("final_gate")
            final_calls += 1
        elif final_calls:
            raise RuntimeError("development_closed")
        used += n
        data = demand(70 if final else 0, n + 14)
        error = sum(abs(data[i] - data[i - lag]) for i in range(14, len(data)))
        return dict(params=candidate, absolute_error=error, n=n, mae=error / n)

    final = None
    try:
        selected = score(plan["baseline"])
        save(out, "baseline.json", selected)
        for step in (1, 2):
            hypothesis, params = propose(step, selected["params"]["lag"])
            if step == 2 and fault == "invalid":
                params["publish"] = True
            save(out, f"proposal-{step}.json", dict(hypothesis=hypothesis, params=params))
            if step == 2 and fault == "crash":
                raise ArithmeticError("simulated_crash")
            result = score(params)
            keep = result["absolute_error"] < selected["absolute_error"]
            winner = result if keep else selected
            row = dict(step=step, hypothesis=hypothesis, before=selected, trial=result,
                       action="keep" if keep else "rollback", after=winner)
            save(out, f"round-{step}.json", row)
            history.append(row)
            selected = winner
        save(out, "selection.json", selected)
        if digest((out / "plan.json").read_bytes()) != plan_id:
            raise RuntimeError("plan_changed")
        final = score(selected["params"], final=True)
        status = "complete"
    except (ArithmeticError, RuntimeError, ValueError) as e:
        reason = str(e)
    receipt = dict(status=status, reason=reason, plan_sha256=plan_id,
                   start_utc=started, end_utc=stamp(), predictions_reserved=used,
                   actions=[row["action"] for row in history], checkpoint=selected,
                   holdout_calls=final_calls, holdout=final, published=False)
    save(out, "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fault", choices=["budget", "crash", "invalid"])
    args = parser.parse_args()
    try:
        out = args.out
        if out is None:
            out = Path(tempfile.mkdtemp(prefix="forecast-"))
        else:
            out.mkdir(parents=True, exist_ok=False)
        receipt = run(out, args.fault)
        print(json.dumps(dict(receipt, output=str(out.resolve())), sort_keys=True))
        return 0 if receipt["status"] == "complete" else 2
    except OSError as e:
        print(json.dumps(dict(status="stopped", reason=type(e).__name__)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
