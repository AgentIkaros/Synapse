"""Regression checks with synthetic, independent grants. No model calls."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from routing import choose, example


def run():
    checks = {}

    def check(name, expected=None, *, patch=None, omit=(), edit=None, mismatch=False):
        request, caps, grant, now = example()
        for key in omit:
            request.pop(key)
            if not mismatch:
                grant.pop(key)
        request.update(patch or {})
        if not mismatch:
            grant.update(patch or {})
        if edit:
            edit(caps, grant, now)
        actual = choose(request, caps, grant, now)
        if actual["profile"] != expected or actual["dispatch"] is not False:
            raise AssertionError((name, actual))
        checks[name] = actual["reason"]

    check("baseline", "astra")
    pins = ("model", "effort")
    check("default", "astra", omit=pins + ("profile",))
    for role in ["audit", "orchestrate", "architecture"]:
        check(role, "astra", omit=pins, patch=dict(role=role, actor="line-2"))
    check("same_author", omit=pins, patch=dict(role="audit", actor="LINE-1"))
    check("wrong_model", patch=dict(model="other"))
    check("wrong_effort", patch=dict(effort="low"))
    check("complex_execution", "astra", patch=dict(difficulty="complex"))
    check("missing_role", omit=["role"])
    check("missing_grant", edit=lambda c, g, t: g.clear())
    check("changed_task", mismatch=True, patch=dict(task="demo-8-v1"))
    check("grant_expired", edit=lambda c, g, t: g.update(expires_at=t))
    check("unavailable", edit=lambda c, g, t: c[0].update(available=False))
    check("future", edit=lambda c, g, t: c[0].update(observed_at=t+1))
    check("stale", edit=lambda c, g, t: c[0].update(expires_at=t))
    check("paid_unknown", edit=lambda c, g, t: c[0].update(no_paid=1))
    check("duplicate", edit=lambda c, g, t: c.append(c[0]))
    check("tool", patch=dict(tools=["write"]))
    check("wrong_mode", edit=lambda c, g, t: c[0].update(modes=["live"]))
    check("expired_bucket", edit=lambda c, g, t: c[0]["quota"][1].update(reset_at=t))
    check("empty_bucket", edit=lambda c, g, t: c[0]["quota"][0].update(remaining_pct=0))
    check("fake_pct", edit=lambda c, g, t: c[0]["quota"][1].update(remaining_pct=True))
    check("agy", "agy", omit=pins, patch=dict(profile="agy", data="public"))
    for i, key in enumerate(("weekly", "short")):
        check("agy_missing_"+key, omit=pins, patch=dict(profile="agy"),
              edit=lambda c, g, t: c[2]["quota"].pop(i))
    check("agy_cross_host", omit=pins, patch=dict(profile="agy"),
          edit=lambda c, g, t: c[2]["quota"].append(c[0]["quota"][0]))
    check("dsh_cross_host", omit=pins, patch=dict(profile="deepseek"),
          edit=lambda c, g, t: c[-1].update(quota=c[0]["quota"]))
    check("wrong_scope", edit=lambda c, g, t: c[0].update(quota=c[2]["quota"]))
    check("agy_redacted", omit=pins, patch=dict(profile="agy", data="redacted"))
    check("agy_high_risk", omit=pins, patch=dict(profile="agy", risk="high"))
    check("agy_audit", omit=pins, patch=dict(profile="agy", role="audit", actor="line-2"))
    check("dsh", "deepseek", omit=pins, patch=dict(profile="deepseek", data="redacted"))
    check("dsh_alias", omit=pins, patch=dict(profile="deepseek"),
          edit=lambda c, g, t: c[-1].update(version="deepseek-flash"))
    check("dsh_medium", omit=["model"], patch=dict(profile="deepseek"))
    return dict(ok=True, passed=len(checks), checks=checks, selection=choose(*example()))


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))

