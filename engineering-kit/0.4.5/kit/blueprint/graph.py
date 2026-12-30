"""Pure projection of a public work map and a separate trusted review snapshot."""
from collections import deque
import re


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _fields(obj, names):
    _require(type(obj) is dict and obj.keys() == set(names.split()), "unexpected fields")


def _name(value):
    _require(type(value) is str and re.fullmatch("[a-z][a-z0-9-]{0,19}", value),
             "invalid identifier")
    return value


def _integer(value, minimum=0):
    _require(type(value) is int and value >= minimum, "invalid integer")
    return value


def _items(value):
    _require(type(value) is list, "list required")
    return value


def _nodes(items, fields):
    result = {}
    for item in _items(items):
        _fields(item, fields)
        key = _name(item["id"])
        _require(key not in result, "duplicate id")
        _require(type(item["label"]) is str and
                 re.fullmatch(r"[A-Za-z\u3400-\u4dbf\u4e00-\u9fff]{1,12}", item["label"]),
                 "invalid label")
        result[key] = item.copy()
    return result


def _hierarchy(raw):
    lines = _nodes(raw, "id label parent")
    _require(1 <= len(lines) <= 9, "expected root plus at most eight lines")
    roots = []
    for line in lines.values():
        line.update(children=[], milestones=[], verified=0, total=0)
    for key, line in lines.items():
        parent = line["parent"]
        if parent is None:
            roots.append(key)
        else:
            _require(_name(parent) in lines, "missing parent")
            lines[parent]["children"].append(key)
    _require(len(roots) == 1, "expected one root")
    order = []
    queue = deque(roots)
    while queue:
        key = queue.popleft()
        order.append(key)
        queue.extend(lines[key]["children"])
    _require(len(order) == len(lines), "line cycle")
    return lines, order


def _network(plan, lines):
    nodes = _nodes(plan["milestones"], "id label line round")
    _require(nodes and lines.keys().isdisjoint(nodes), "empty map or ambiguous id")
    rounds = {}
    for key, node in nodes.items():
        line = _name(node["line"])
        _require(line in lines, "missing line")
        lines[line]["milestones"].append(key)
        index = _integer(node["round"], 1)
        rounds.setdefault(index, dict(round=index, verified=0, total=0))["total"] += 1
        node.update(upstream=[], downstream=[], gate_in=[], gate_out=[])
    _require(max(rounds) == len(rounds), "rounds must start at one and be contiguous")
    pairs = set()
    for edge in _items(plan["edges"]):
        _fields(edge, "source target kind")
        a, b = _name(edge["source"]), _name(edge["target"])
        kind = edge["kind"]
        _require(a in nodes and b in nodes and a != b and (a, b) not in pairs,
                 "invalid or duplicate connection")
        pairs.add((a, b))
        start, end = nodes[a]["round"], nodes[b]["round"]
        _require(type(kind) is str and ((kind == "depends" and start == end) or
                                        (kind == "gate" and start < end)), "wrong direction or kind")
        nodes[a]["downstream"].append(b)
        nodes[b]["upstream"].append(a)
        if kind == "gate":
            nodes[a]["gate_out"].append(b)
            nodes[b]["gate_in"].append(a)
    return nodes, rounds


def _reviews(raw, nodes):
    reviews, seen = {}, set()
    for item in _items(raw):
        _fields(item, "id round author reviewer decision proof at expires")
        key = _name(item["id"])
        _require(key in nodes and key not in reviews, "unknown or repeated review")
        _require(_integer(item["round"], 1) == nodes[key]["round"] and
                 _name(item["author"]) == nodes[key]["line"], "mismatched review")
        _name(item["reviewer"])
        _require(type(item["decision"]) is str and
                 item["decision"] in ("pending", "passed", "failed", "revoked", "error"),
                 "invalid decision")
        proof = item["proof"]
        _require(type(proof) is str and (not proof or re.fullmatch("[0-9a-f]{64}", proof)),
                 "invalid proof")
        if proof:
            _require(proof not in seen, "proof reuse")
            seen.add(proof)
        _require(_integer(item["expires"]) > _integer(item["at"]), "invalid review interval")
        reviews[key] = item
    return reviews


def _state(node, reviews, now):
    if node["blocked_by"]:
        return "blocked"
    record = reviews.get(node["id"])
    if not record:
        return "ready"
    if record["at"] > now:
        return "invalid"
    if record["decision"] in ("revoked", "error", "failed"):
        return record["decision"]
    if record["expires"] <= now:
        return "expired"
    if record["decision"] == "pending":
        return "pending"
    if not record["proof"] or record["author"] == record["reviewer"]:
        return "invalid"
    if any(reviews[parent]["at"] >= record["at"] for parent in node["upstream"]):
        return "invalid"
    return "verified"


def project(plan, facts, *, now):
    """Return a fresh map. Caller authenticates and supplies one complete current snapshot."""
    _integer(now)
    _fields(plan, "schema project version lines milestones edges")
    _fields(facts, "project version reviews")
    _require(plan["schema"] == "work-map/1", "unsupported schema")
    for field in ("project", "version"):
        _require(_name(plan[field]) == _name(facts[field]), "snapshot mismatch")
    lines, parents_first = _hierarchy(plan["lines"])
    nodes, rounds = _network(plan, lines)
    reviews = _reviews(facts["reviews"], nodes)

    remaining = {k: len(n["upstream"]) for k, n in nodes.items()}
    queue = deque(k for k, count in remaining.items() if not count)
    visited = 0
    while queue:
        key = queue.popleft()
        visited += 1
        node = nodes[key]
        node["blocked_by"] = [k for k in node["upstream"] if nodes[k]["state"] != "verified"]
        node["state"] = _state(node, reviews, now)
        node["proof"] = ""
        line = lines[node["line"]]
        line["total"] += 1
        if node["state"] == "verified":
            node["proof"] = reviews[key]["proof"]
            line["verified"] += 1
            rounds[node["round"]]["verified"] += 1
        for target in node["downstream"]:
            remaining[target] -= 1
            if remaining[target] == 0:
                queue.append(target)
    _require(visited == len(nodes), "dependency cycle")
    for key in reversed(parents_first[1:]):
        line = lines[key]
        parent = lines[line["parent"]]
        parent["total"] += line["total"]
        parent["verified"] += line["verified"]
    return dict(project=plan["project"], version=plan["version"],
                verified=lines[parents_first[0]]["verified"], total=len(nodes),
                nodes=list(nodes.values()), lines=list(lines.values()),
                rounds=[rounds[i] for i in range(1, len(rounds) + 1)],
                edges=[edge.copy() for edge in plan["edges"]])
