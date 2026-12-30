"""Three invented contract checks, never an external benchmark score."""
import argparse
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent


def samples():
    note = dict(id="leaf", key="marker", source="art-card", scope="demo",
                parts=[[0, "Mint "], [1, "kite"]], count=2, start=1, pending=True)
    ask = dict(key="marker", at=4, budget=30, scope="demo", default_off=False)
    blank = dict(text="", citations=[], pending=False)
    return [
        dict(id="kite", title="Return the fictional marker", rows=[note],
             query=ask, expected=dict(decision="answer", text="Mint kite",
                                      citations=["art-card"], pending=True)),
        dict(id="absent", title="An absent key is not a match", rows=[note],
             query=dict(ask, key="lantern"), expected=dict(blank, decision="refuse")),
        dict(id="off", title="Default access remains off", rows=[note],
             query=dict(default_off=True, key="marker"),
             expected=dict(blank, decision="disabled")),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("memory_dir", nargs="?", default=HERE.parents[1] / "memory")
    args = parser.parse_args()
    judge = runpy.run_path(str(HERE / "judge.py"))
    data = b"".join(json.dumps(row, sort_keys=True).encode("ascii") + b"\n"
                    for row in samples())
    return judge["evaluate"](args.memory_dir, data, synthetic=True)


if __name__ == "__main__":
    raise SystemExit(main())
