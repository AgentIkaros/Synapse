"""Explicit neutral project event handler. No automatic host registration."""
import json
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".synapse"))
from host_protocol import read_event, emit

def run(script, *args):
    path = ROOT / script
    if not path.is_file():
        return ""
    try:
        done = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(path), *args],
                              capture_output=True, timeout=10, cwd=ROOT)
        return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""

def main():
    event = read_event("session.start", ROOT)
    if event.get("source") in ("compact", "clear"):
        run("knowledge/tools/kb.py", "inject", "--reset", str(event.get("session_id") or "*"))
    lines = [text for text in (run("ops/tasks.py", "due", "--brief"), run("ops/inbox.py", "unread", "--brief"),
                               run("ops/ledger.py", "pending", "--brief"), run("ops/selfcheck.py", "--brief")) if text]
    emit("session.start", "项目状态：\n" + "\n".join(lines) if lines else "")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError):
        emit("session.start", "", "invalid-event")
        raise SystemExit(2)
