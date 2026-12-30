"""Explicit neutral project event handler. A successful action may have no new ledger rows."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".synapse"))
from host_protocol import read_event, emit

def run(script, *args, timeout=20, required=False):
    path = ROOT / script
    if not path.is_file():
        if required:
            raise ValueError("requested action unavailable")
        return
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(path), *args],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True, timeout=timeout, cwd=ROOT)

def main():
    event = read_event("session.compact", ROOT)
    session = str(event.get("session_id") or "")
    transcript = str(event.get("transcript_path") or "")
    if event.get("capture_authorized") is True:
        path = (ROOT / transcript).resolve()
        if not session or not transcript or not path.is_relative_to(ROOT):
            raise ValueError("project-local capture required")
        run("ops/ledger.py", "capture", "--transcript", str(path), "--session", session,
            "--trigger", str(event.get("trigger") or "auto"), required=True)
    run("knowledge/tools/kb.py", "inject", "--reset", session or "*", timeout=5)
    # Scanning is separately authorized; a lifecycle event never starts it implicitly.
    if event.get("scan_authorized") is True:
        run("knowledge/tools/auto_scan.py", "--spawn", timeout=10)
    emit("session.compact")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        emit("session.compact", "", "invalid-event-or-action")
        raise SystemExit(2)
