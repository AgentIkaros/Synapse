"""Pure offline routing and decision projection. No privileged operations."""
from copy import deepcopy
import re

_ALIAS = re.compile(r"[a-z][a-z0-9-]{0,19}")
_BINDING = ("id", "project", "version", "line", "to", "milestone", "round",
            "action", "scope", "object", "reason", "evidence", "reversible")
_SUBJECT = ("project", "version", "line", "milestone", "round", "action", "scope", "object")
_STATES = ("approved", "denied", "revoked", "expired")


class _Invalid(Exception):
    pass


def _need(ok, reason="invalid_snapshot"):
    if not ok:
        raise _Invalid(reason)


def _alias(value):
    _need(type(value) is str and _ALIAS.fullmatch(value), "invalid_alias")
    return value


def _positive(value):
    _need(type(value) is int and value > 0, "invalid_number")
    return value


def _records(value):
    _need(type(value) is list and all(type(row) is dict for row in value), "invalid_list")
    return value


def _tree(source):
    routes = {}
    for line in _records(source["lines"]):
        key, parent = _alias(line["id"]), line["parent"]
        _need(key != "owner" and key not in routes, "invalid_line")
        routes[key] = "owner" if parent is None else _alias(parent)
        _need(parent != "owner", "owner_reserved")
    roots = [key for key, target in routes.items() if target == "owner"]
    _need(len(roots) == 1, "missing_or_multiple_leads")
    done = {"owner"}
    for key in routes:
        seen = set()
        while key not in done:
            _need(key in routes, "missing_parent")
            _need(key not in seen, "cycle")
            seen.add(key)
            key = routes[key]
        done.update(seen)
    milestones = {}
    for m in _records(source["milestones"]):
        key, line = _alias(m["id"]), _alias(m["line"])
        _need(key not in milestones and line in routes, "invalid_milestone")
        milestones[key] = (line, _positive(m["round"]))
    _need(milestones, "missing_milestones")
    return roots[0], routes, milestones


def _validate(row, plan, routes, milestones, extra):
    _need(set(row) == set(_BINDING).union(extra), "invalid_fields")
    for field in _BINDING:
        if field == "round":
            _positive(row[field])
        elif field == "reversible":
            _need(type(row[field]) is bool, "invalid_reversibility")
        else:
            _alias(row[field])
    _need(all(row[k] == plan[k] for k in ("project", "version")), "wrong_version_or_project")
    _need(routes.get(row["line"]) == row["to"], "invalid_route")
    _need(milestones.get(row["milestone"]) == (row["line"], row["round"]), "wrong_milestone")


def _empty():
    return dict(ok=False, reason="invalid_snapshot", routes=[], groups=[], covered=[],
                blocked=[], duplicates=0, sent=False, executed=False)


def _classify(request, decisions, now):
    reasons = []
    if not request["platform_ok"]:
        reasons.append("platform_missing")
    matches = []
    for record in decisions:
        same_subject = all(request[k] == record[k] for k in _SUBJECT)
        same_id = request["id"] == record["id"]
        if not same_id and not same_subject:
            continue
        if not all(request[k] == record[k] for k in _BINDING):
            reasons.append("binding_mismatch")
        if not record["confirmed"]:
            reasons.append("unconfirmed")
        if record["status"] != "approved":
            reasons.append(record["status"])
        if record["expires_at"] <= now:
            reasons.append("expired")
        if record["starts_at"] > now:
            reasons.append("not_yet_valid")
        matches.append(record)
    if len(matches) > 1:
        reasons.append("conflict")
    if reasons:
        return "blocked", list(dict.fromkeys(reasons))
    return ("covered" if matches else "pending"), []


def evaluate(plan, host, *, now):
    """Check one host snapshot. ok means well-formed, never permission to act."""
    result = _empty()
    try:
        _need(type(plan) is dict and type(host) is dict)
        _positive(now)
        _need(host["confirmed"] is True, "unconfirmed_host")
        _need(_positive(host["expires_at"]) > now, "expired_host")
        identity = host["identity"]
        _need(type(identity) is dict and identity["confirmed"] is True
              and _positive(identity["expires_at"]) > now, "unconfirmed_identity")
        for key in ("project", "version"):
            _need(_alias(plan[key]) == _alias(host[key]) == _alias(identity[key]),
                  "wrong_version_or_project")
        lead, routes, milestones = _tree(plan)
        _need("lead" not in plan or _alias(plan["lead"]) == lead, "wrong_lead")
        _need(lead == _alias(host["lead"]) == _alias(identity["line"]), "wrong_lead")
        _need((lead, routes, milestones) == _tree(host), "host_plan_mismatch")
        decisions = _records(host["decisions"])
        for row in decisions:
            _validate(row, plan, routes, milestones, ("starts_at", "expires_at", "status", "confirmed"))
            _need(type(row["confirmed"]) is bool and row["status"] in _STATES, "invalid_decision")
            _need(_positive(row["starts_at"]) < _positive(row["expires_at"]), "invalid_window")
        seen, groups = {}, {}
        for row in _records(host["requests"]):
            _validate(row, plan, routes, milestones, ("platform_ok",))
            _need(type(row["platform_ok"]) is bool, "invalid_platform_flag")
            key = row["id"]
            if key in seen:
                _need(row == seen[key], "conflicting_request")
                result["duplicates"] += 1
                continue
            seen[key] = row
        subjects = {}
        for row in seen.values():
            subject = tuple(row[k] for k in _SUBJECT)
            subjects[subject] = subjects.get(subject, 0) + 1
        for row in seen.values():
            if subjects[tuple(row[k] for k in _SUBJECT)] > 1:
                result["blocked"].append(dict(row, reasons=["conflicting_subject"]))
                continue
            state, reasons = _classify(row, decisions, now)
            if state == "pending":
                bucket = {k: row[k] for k in ("line", "to", "scope", "action")}
                group = groups.setdefault(tuple(bucket.values()), dict(**bucket, draft=True, items=[]))
                group["items"].append(dict(row))
            else:
                result[state].append(dict(row, reasons=reasons))
        result.update(ok=True, reason="checked", groups=list(groups.values()),
                      routes=[dict(line=k, to=v) for k, v in routes.items()])
        return result
    except _Invalid as exc:
        return dict(_empty(), reason=str(exc))
    except (KeyError, TypeError):
        return dict(_empty(), reason="missing_or_invalid_field")


def _decision(request, now, status="approved"):
    return dict({k: request[k] for k in _BINDING}, confirmed=True, status=status,
                starts_at=now-1, expires_at=now+300)


def fixture(plan=None, *, now=2000000000):
    """Synthetic host for demonstrations only. Never bootstrap trust from a real plan."""
    if plan is None:
        plan = dict(project="example", version="vone", lines=[
            dict(id="lead", parent=None, label="Lead"),
            dict(id="build", parent="lead", label="Build"),
            dict(id="check", parent="build", label="Check")],
            milestones=[dict(id=k, line=v, round=1, label=k)
                        for k, v in (("scope", "lead"), ("make", "build"), ("test", "check"))])
    plan = deepcopy(plan)
    lead, routes, milestones = _tree(plan)
    context = dict(project=plan["project"], version=plan["version"])
    host = dict(**context, lead=lead, confirmed=True, expires_at=now+600,
                identity=dict(**context, line=lead, confirmed=True, expires_at=now+600),
                lines=[dict(id=k, parent=None if k == lead else v) for k, v in routes.items()],
                milestones=[dict(id=k, line=v, round=r) for k, (v, r) in milestones.items()],
                requests=[], decisions=[])
    def add(key, obj, m, platform=True):
        line, rnd = milestones[m]
        item = dict(**context, id=key, object=obj, line=line, to=routes[line],
                    milestone=m, round=rnd, scope="sandbox", action="compare",
                    reason="check-"+key, evidence="ref-"+key, reversible=True,
                    platform_ok=platform)
        host["requests"].append(item)
        return item
    root = next((m for m, (line, _) in milestones.items() if line == lead), next(iter(milestones)))
    child = next((m for m, (line, _) in reversed(list(milestones.items())) if line != lead), root)
    add("one", "alpha", root)
    add("two", "beta", root)
    add("three", "gamma", child)
    host["decisions"].append(_decision(add("four", "delta", child), now))
    host["decisions"].append(_decision(add("five", "echo", child), now, "revoked"))
    add("six", "foxtrot", child, False)
    host["requests"].append(dict(host["requests"][0]))
    return plan, host

