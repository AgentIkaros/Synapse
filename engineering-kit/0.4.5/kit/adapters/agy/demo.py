"""Pure offline policy example. No session, permission grant or writer lease."""
import json
from pathlib import Path

MODEL = "gemini-4-neon-medium"
PROFILE = json.loads(Path(__file__).with_name("profile.json").read_text(encoding="utf-8"))
REQUIRED = {
    "agy_named": True, "scope_authorized": True, "isolated": True,
    "writer": "exclusive_idle", "in_flight": False, "model": MODEL,
    "model_available": True, "quota_fresh": True, "included_only": True,
    "auto_pay": False, "within_budget": True, "reviewer": "independent_astra_max",
}
CHOICES = {"data": ("public", "synthetic"),
           "work": ("fixture", "isolated_test", "public_summary")}
LIMITS = ("gemini_week_remaining_pct", "gemini_5h_remaining_pct")


def route(card):
    if (PROFILE.get("id") != "agy" or PROFILE.get("transport") != "offline"
            or PROFILE.get("live_verified") is not False
            or PROFILE.get("tools_parallel_default") is not False
            or PROFILE.get("model") != MODEL):
        return "deny:profile"
    if type(card) is not dict or card.keys() != set(REQUIRED) | set(CHOICES) | set(LIMITS):
        return "deny:schema"
    for key, expected in REQUIRED.items():
        if type(card[key]) is not type(expected) or card[key] != expected:
            return "deny:" + key
    for key, choices in CHOICES.items():
        if card[key] not in choices:
            return "deny:" + key
    for key in LIMITS:
        if type(card[key]) not in (int, float) or not 0 < card[key] <= 100:
            return "deny:" + key
    return "dry-run:" + MODEL


def demo():
    # Deliberately fictitious quota, never cache a user account snapshot here.
    base = dict(REQUIRED, data="synthetic", work="fixture",
                gemini_week_remaining_pct=20, gemini_5h_remaining_pct=10)
    tests = [(base, "dry-run:" + MODEL),
             (dict(base, data="public", work="public_summary"), "dry-run:" + MODEL)]
    for key in base:
        tests.append(({k: v for k, v in base.items() if k != key}, "deny:schema"))
        tests.append((dict(base, **{key: None}), "deny:" + key))
    for key, value in [
        ("agy_named", False), ("scope_authorized", 1), ("isolated", False),
        ("writer", "busy"), ("in_flight", True), ("model", "gemini-4-neon-high"),
        ("model_available", False), ("quota_fresh", False), ("included_only", False),
        ("auto_pay", True), ("within_budget", False), ("reviewer", "agy"),
        ("data", "private"), ("work", "final_review"), ("work", "publish"),
        (LIMITS[0], 0), (LIMITS[1], 0), (LIMITS[1], True), (LIMITS[0], 101)
    ]:
        tests.append((dict(base, **{key: value}), "deny:" + key))
    tests.append((dict(base, override=True), "deny:schema"))
    for index, (card, expected) in enumerate(tests):
        actual = route(card)
        if actual != expected:
            raise RuntimeError((index, actual, expected))
    print(json.dumps(dict(passed=len(tests), proposed=2, rejected=len(tests)-2,
                          dispatched=0, live_verified=False, model=MODEL)))


if __name__ == "__main__":
    demo()
