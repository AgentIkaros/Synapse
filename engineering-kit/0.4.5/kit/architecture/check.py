"""Static checks only. Never executes actions, gates or supplied text."""
from collections import deque
from pathlib import Path
import json, hashlib
import re
import sys


def need(condition, message):
    if not condition:
        raise ValueError(message)


def fields(item, required, where):
    need(type(item) is dict and set(required.split()) <= item.keys(), where + ": missing fields")


def text(value, where, pattern=None):
    need(type(value) is str and value.strip() and
         (pattern is None or re.fullmatch(pattern, value)), where + ": invalid text")
    return value


def reachable(graph, start, finish):
    seen = {start}
    work = [start]
    while work:
        here = work.pop()
        for other in graph[here]:
            if other == finish:
                return True
            if other not in seen:
                work.append(other)
                seen.add(other)
    return False


# All typed connections, gates, ports, roles and selection rules are versioned.
EDITION="82eb097bea155956f42a87a44c5dd1cd18c5a7ab5ae4645aee16929e14d912b5"
def registered_paths(doc):
    raw=json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    need(len(doc["roles"])==10 and len(doc["methods"])==11,"wrong registry")
    need(not doc["gates"]["E15"]["actual_publish"] and not doc["gates"]["E06"]["provisional_is_verified"],"unsafe status")
    need(not doc["routing"]["uniform_holdout"] and not doc["routing"]["universal_score"],"incorrect method selection")
    need(hashlib.sha256(raw).hexdigest()==EDITION,"unversioned change of topology, rules, or layout")

def validate(doc):
    fields(doc, "schema version nodes edges loops interfaces", "workflow")
    need(doc["schema"] == "swarm-circuit/3" and doc["version"] == "9.1", "schema or version")
    need(doc["interfaces"] == ["X01", "X02"], "interfaces must be X01 and X02")
    for group in ("nodes", "edges", "loops"):
        need(type(doc[group]) is list, group + ": expected array")

    nodes, ports, loops = {}, {}, set()
    for node in doc["nodes"]:
        fields(node, "id sheet kind title detail ports", "node")
        key = text(node["id"], "node id", r"[ER][0-9]{2}")
        need(key not in nodes and key[0] == node["sheet"], key + ": duplicate or wrong sheet")
        need(node["kind"] in ("action", "store", "decision", "human", "terminal", "portal"),
             key + ": node kind")
        text(node["title"], key + " title")
        text(node["detail"], key + " detail")
        need(type(node["ports"]) is dict and node["ports"], key + ": missing ports")
        for name, port in node["ports"].items():
            text(name, key + " port", r"[a-z][a-z0-9]*")
            endpoint = key + "." + name
            fields(port, "dir type", endpoint)
            need(port["dir"] in ("in", "out"), endpoint + ": direction")
            text(port["type"], endpoint + " type")
            ports[endpoint] = port
        nodes[key] = node["kind"]

    for loop in doc["loops"]:
        fields(loop, "id reason stop", "loop")
        key = text(loop["id"], "loop id", r"L[0-9]+")
        need(key not in loops, key + ": duplicate loop")
        text(loop["reason"], key + " reason")
        text(loop["stop"], key + " stop")
        loops.add(key)

    forward = {n: set() for n in nodes}
    graph = {n: set() for n in nodes}
    ids, live, used, cross = set(), set(), set(), set()
    feedback, sinks = [], []
    for edge in doc["edges"]:
        fields(edge, "id src dst kind payload gate loop", "edge")
        key = text(edge["id"], "edge id", r"[ABX][0-9]{2}")
        need(key not in ids, key + ": duplicate edge")
        ids.add(key)
        src, dst = text(edge["src"], key + " source"), text(edge["dst"], key + " target")
        need(src in ports and dst in ports, key + ": missing endpoint")
        a, b = src.split(".")[0], dst.split(".")[0]
        need(a != b, key + ": self loop")
        need(ports[src]["dir"] == "out" and ports[dst]["dir"] == "in", key + ": direction")
        need(ports[src]["type"] == edge["payload"] == ports[dst]["type"], key + ": payload")
        need(edge["kind"] in ("control","data","status","soft","permission"), key + ": edge kind")
        need(re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", text(edge["gate"], key + " gate")),
             key + ": expected Chinese gate")
        if a[0] != b[0]:
            need(key in doc["interfaces"], key + ": undeclared interface")
            binding = {"X01": ("E04.r", "R01.j"), "X02": ("R14.r", "E06.r")}
            need((src, dst) == binding[key], key + ": wrong interface binding")
            cross.add(key)
        else:
            need(key[0] == {"E": "A", "R": "B"}[a[0]], key + ": wrong sheet or false interface")
        live.update((src, dst))
        graph[a].add(b)
        if edge["kind"] == "status":
            sinks.append((key, b))
        if edge["loop"] is None:
            forward[a].add(b)
        else:
            tag = text(edge["loop"], key + " loop")
            need(tag in loops, key + ": undeclared loop")
            feedback.append((key, a, b))
            used.add(tag)

    need(cross == set(doc["interfaces"]), "missing cross-sheet interface")
    need(used == loops, "unused loop declaration")
    for key, b in sinks:
        need(nodes[b] in ("store", "terminal") and not graph[b], key + ": status writeback")
    for endpoint in ports:
        need(endpoint in live, endpoint + ": unused port")

    indegree = dict.fromkeys(nodes, 0)
    for targets in forward.values():
        for n in targets:
            indegree[n] += 1
    queue = deque(n for n in nodes if not indegree[n])
    count = 0
    while queue:
        here = queue.popleft()
        count += 1
        for n in forward[here]:
            indegree[n] -= 1
            if indegree[n] == 0:
                queue.append(n)
    need(count == len(nodes), "cycle after removing declared feedback")
    for key, a, b in feedback:
        # Search stops on reaching a, so the edge a -> b cannot witness its own return.
        need(reachable(graph, b, a), key + ": no return path for feedback")
    registered_paths(doc)
    return dict(ok=True, version=doc["version"], nodes=len(nodes), ports=len(ports), edges=len(ids),
                feedback=len(feedback), loops=len(loops), interfaces=sorted(cross), status=len(sinks))


def unique(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("non-finite JSON constant")


def main(args):
    try:
        need(len(args) == 1, "usage: check.py workflow.json")
        doc = json.loads(Path(args[0]).read_text(encoding="utf-8-sig"),
                         object_pairs_hook=unique, parse_constant=invalid_constant)
        result = validate(doc)
    except (OSError, ValueError, RecursionError) as error:
        print(json.dumps(dict(ok=False, error=str(error)), ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
