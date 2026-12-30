"""Synthetic state classification only. No model or host calls."""
import json
from pathlib import Path

MODES = {"desktop_persistent": "persistent", "desktop_goal": "goal",
         "cli": "goal", "ide": "goal"}


def classify(surface, session, task, event, *, authorized=False, stop=False,
             budget_left=False):
    if stop or budget_left is not True:
        return "stop"
    if authorized is not True:
        return "hold_step"
    if surface == "responses":
        return "separate_api"
    if surface == "unavailable":
        return "coordinator_followup"
    if surface not in MODES or not session or not task:
        return "verify"
    if not isinstance(event, dict) or event.get("source") != "native":
        return "verify"
    if event.get("session") != session or event.get("current") is not True:
        return "verify"
    state = event.get("state")
    if state == "idle" and not event.get("task") and not event.get("mode"):
        return "ready_" + MODES[surface]
    if not event.get("task"):
        return "verify"
    if event["task"] != task:
        return "conflict"
    if state == "paused":
        return "preserve_pause"
    if state == "ended":
        return "check_delivery"
    if state == "active" and event.get("mode") == MODES[surface]:
        return "active_" + MODES[surface]
    return "verify"


def main():
    profile = json.loads(Path(__file__).with_name("profile.json").read_text("utf8"))
    if (profile["transport"] != "offline" or profile["live_verified"] is not False
            or profile["tools_parallel_default"] is not False):
        raise ValueError("Expected offline profile")
    idle = dict(source="native", session="s1", current=True, state="idle")
    goal = dict(idle, state="active", task="t1-v2", mode="goal")
    persistent = dict(goal, mode="persistent")
    p, g = "desktop_persistent", "desktop_goal"
    cases = [
        (p, idle, "ready_persistent"), (g, idle, "ready_goal"),
        (p, persistent, "active_persistent"), (g, goal, "active_goal"),
        ("cli", goal, "active_goal"), ("ide", goal, "active_goal"),
        (p, goal, "verify"), (g, persistent, "verify"),
        (p, "/goal t1-v2", "verify"), (p, None, "verify"),
        (p, dict(persistent, source="settings"), "verify"),
        (g, dict(goal, source="prompt"), "verify"),
        (g, dict(goal, current=False), "verify"),
        (g, dict(goal, session="s2"), "verify"),
        (p, dict(persistent, task="t2"), "conflict"),
        (g, dict(goal, task="t1-v1"), "conflict"),
        (g, dict(goal, state="paused"), "preserve_pause"),
        (p, dict(persistent, state="ended"), "check_delivery"),
        ("unavailable", None, "coordinator_followup"),
        ("responses", persistent, "separate_api"), ("unknown", goal, "verify"),
        (g, goal, "hold_step", {"authorized": False}),
        (g, goal, "stop", {"budget_left": False}),
        (p, persistent, "stop", {"stop": True, "authorized": False}),
    ]
    for i, (surface, event, expected, *override) in enumerate(cases, 1):
        flags = dict(authorized=True, budget_left=True)
        if override:
            flags.update(override[0])
        got = classify(surface, "s1", "t1-v2", event, **flags)
        if got != expected:
            raise AssertionError((i, expected, got))
    print(json.dumps({"id": profile["id"], "synthetic": True, "live_verified": False,
                      "passed": len(cases), "total": len(cases), "failed": 0}))


if __name__ == "__main__":
    main()
