"""Offline profile selection. No transport or discovery."""
_BINDINGS = {
    "astra": ("codex", "gpt-6.3-astra", "gpt-6.3-astra", "medium"),
    "agy": ("agy", "gemini-4-neon-medium", "gemini-4-neon-medium", "medium"),
    "deepseek": ("dsh", "deepseek-flash", "DeepSeek-V4.1-Flash-1214", "high"),
}
_REQUIRED = {"task", "role", "actor", "author", "data", "tools", "mode", "risk", "difficulty"}


def _names(xs):
    return (type(xs) is list and all(type(x) is str and x and x == x.strip() for x in xs)
            and len(xs) == len(set(xs)))


def _quota(rows, now, harness):
    if type(rows) is not list or not rows:
        return False
    seen = set()
    for w in rows:
        if type(w) is not dict:
            return False
        key, rem, end = w.get("bucket"), w.get("remaining_pct"), w.get("reset_at")
        if (type(key) is not str or not key.startswith(harness+"-")
                or not key[len(harness)+1:].strip() or key.strip() != key or key in seen or
                type(rem) not in (int, float) or not 0 < rem <= 100 or
                type(end) is not int or end <= now):
            return False
        seen.add(key)
    return harness != "agy" or {"agy-weekly", "agy-short"} <= seen


def choose(request, capabilities, grant, now):
    """Select a candidate from trusted complete observations without sending anything."""
    r = request if type(request) is dict else {}
    role = r.get("role")
    valid = role in ("execute", "orchestrate", "architecture", "audit")
    result = dict(profile=None, role=role if valid else None, model=None, effort=None,
                  dispatch=False)

    def deny(reason):
        return dict(result, reason=reason)

    if type(now) is not int or now < 0:
        return deny("clock")
    if (not valid or not _REQUIRED <= r.keys() <= _REQUIRED | {"profile", "model", "effort"}
            or not _names(r["tools"]) or any(type(v) is not str or not v or v.strip() != v
                                               for k, v in r.items() if k != "tools")
            or r["risk"] not in ("low", "medium", "high")
            or r["difficulty"] not in ("simple", "normal", "complex")
            or r["data"] not in ("synthetic", "public", "redacted")
            or r["mode"] != "offline"):
        return deny("request")
    if (type(grant) is not dict or grant.get("approved") is not True
            or type(grant.get("expires_at")) is not int or grant["expires_at"] <= now
            or grant != dict(r, approved=True, expires_at=grant["expires_at"])):
        return deny("grant")
    if role == "audit" and r["actor"].casefold() == r["author"].casefold():
        return deny("self_review")
    p = r.get("profile", "astra")
    if p not in _BINDINGS:
        return deny("profile")
    if p != "astra" and (role != "execute" or r["risk"] != "low"
                         or (p == "agy" and r["data"] == "redacted")):
        return deny("scope")
    harness, model, version, effort = _BINDINGS[p]
    if role != "execute":
        effort = "max"
    if r.get("model", model) != model or r.get("effort", effort) != effort:
        return deny("pin")
    if type(capabilities) is not list or any(type(x) is not dict for x in capabilities):
        return deny("capabilities")
    matches = [c for c in capabilities if c.get("harness") == harness
               and c.get("model") == model and c.get("effort") == effort]
    if len(matches) != 1:
        return deny("missing_or_ambiguous")
    c = matches[0]
    if c.get("available") is not True or c.get("version") != version:
        return deny("unverified")
    if (type(c.get("observed_at")) is not int or type(c.get("expires_at")) is not int
            or not 0 <= c["observed_at"] <= now < c["expires_at"]):
        return deny("stale")
    if c.get("no_paid") is not True or not _quota(c.get("quota"), now, harness):
        return deny("budget")
    if (not _names(c.get("tools")) or not set(r["tools"]) <= set(c["tools"])
            or not _names(c.get("modes")) or r["mode"] not in c["modes"]):
        return deny("unsupported")
    return dict(result, profile=p, harness=harness, model=model, version=version,
                effort=effort, reason="eligible")


def example():
    """Return independent synthetic inputs, including a separate grant fixture."""
    import json
    from pathlib import Path
    x = json.loads(Path(__file__).with_name("example.json").read_text(encoding="utf-8"))
    return x["request"], x["capabilities"], x["grant"], x["now"]
