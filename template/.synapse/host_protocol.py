"""Explicit project-local event contract; this file is not a host runner."""
import json
import os
from pathlib import Path
import sys

EVENTS = {"tool.before", "tool.after", "user.prompt", "session.start", "session.compact", "agent.start"}

def reject_legacy_host(root):
    root = Path(root)
    if root.is_symlink():
        raise ValueError("UNMANAGED_HOST: linked project refused")
    path = root / ".synapse" / "host.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("UNMANAGED_HOST: reviewed neutral project required; no automatic migration")
    config = json.loads(path.read_text("utf-8-sig"))
    if config.get("schema") != "synapse-host-config/1" or not isinstance(config.get("events"), dict):
        raise ValueError("UNMANAGED_HOST: unsupported integration format")
    hidden = {".git", ".gitignore", ".synapse", ".venv", ".vscode", ".idea", ".pytest_cache", ".cache", ".env", ".editorconfig"}
    documents = set(config.get("documents") or []) | {"AGENTS.md", "HOST.md", "README.md", "ENGINEERING-KIT.md", "PROJECT_STATUS.md", "TASK.md", "STATUS.md", "INPUTS.md", "CAPABILITIES.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "DESIGN.md", "ARCHITECTURE.md", "TESTING.md", "SPEC.md", "REQUIREMENTS.md", "PLAN.md", "REPORT.md", "SOURCE-REVIEW.md"}
    for item in root.iterdir():
        if item.name.startswith(".") and item.name not in hidden:
            raise ValueError("UNMANAGED_HOST: unreviewed integration entry")
        if item.name.endswith(".md") and item.name[:-3].isupper() and item.name not in documents:
            raise ValueError("UNMANAGED_HOST: unreviewed root instruction document")
    if any(event not in EVENTS for event in config["events"]):
        raise ValueError("UNMANAGED_HOST: unsupported event")
    return config

def decode_event(event, expected, root):
    required = {"schema", "event", "project_root", "source"}
    if (not isinstance(event, dict) or not required <= set(event)
            or set(event) - required - {"tool", "payload"}
            or event.get("schema") != "synapse-host-event/1"
            or event.get("event") != expected or expected not in EVENTS
            or event.get("source") != "trusted-host"):
        raise ValueError("unsupported event contract")
    project = Path(event["project_root"])
    if not project.is_absolute() or project.resolve() != Path(root).resolve():
        raise ValueError("project binding mismatch")
    payload = event.get("payload", {})
    if not isinstance(payload, dict):
        raise ValueError("invalid payload")
    tool = event.get("tool", {"name": "", "input": {}})
    if (not isinstance(tool, dict) or set(tool) != {"name", "input"}
            or not isinstance(tool["name"], str) or not isinstance(tool["input"], dict)
            or (expected.startswith("tool.") and not tool["name"].strip())):
        raise ValueError("invalid tool record")
    cwd = payload.get("cwd", str(project))
    if not isinstance(cwd, str) or not Path(cwd).is_absolute():
        raise ValueError("absolute tool working directory required")
    # The explicit host supplies identity/binding. This marker is not authentication.
    # Keep tool cwd separate from the immutable project binding.
    return {**payload, "tool_name": tool["name"], "tool_input": tool["input"],
            "cwd": cwd, "project_root": str(project), "source": payload.get("reason", "startup")}

def read_event(expected, root):
    raw = sys.stdin.buffer.read(131073)
    if len(raw) > 131072:
        raise ValueError("event too large")
    result = decode_event(json.loads(raw.decode("utf-8-sig")), expected, root)
    os.environ["SYNAPSE_PROJECT_ROOT"] = result["project_root"]
    return result

def emit(event, context="", status="ok"):
    print(json.dumps({"schema": "synapse-host-result/1", "event": event,
                      "status": status, "context": context}, ensure_ascii=False))
