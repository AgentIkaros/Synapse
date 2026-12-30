"""Workflow single-role contract checks. Synthetic read-only examples, no work dispatcher."""
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from constraints import within_binding

IDS = tuple(f"P{i}" for i in range(10))
NAMES = "项目总控 架构与领域 美术与交互 前端 后端 集成 测试 独立审核 授权决策 发布".split()
INPUTS = ((), (0,), (1,), (1, 2), (1,), (3, 4), (5,), (6,), (0,), (7, 8))
OUTPUTS = "范围工单 接口契约 交互原型 前端构件 后端构件 集成版本 同版测试证据 独审结论 许可核对结果 目标端回执".split()
ACTIONS = "协调 定义接口 设计交互 制作前端 制作后端 集成构件 运行测试 独立审查 核对许可 交付".split()


def require(value, why):
    if not value:
        raise ValueError(why)


def load():
    return json.loads(Path(__file__).with_name("roles.json").read_text(encoding="utf-8-sig"))


def validate(doc):
    require(type(doc) is dict and set(doc) == {"roles"}, "expected roles")
    rows = doc["roles"]
    require(type(rows) is list and len(rows) == len(IDS), "expected ten roles")
    for i, row in enumerate(rows):
        key = IDS[i]
        require(type(row) is dict and set(row) == set(
            "id name draft soft hard gate permission output signoff escalate face".split()), key + ": fields")
        require(row["id"] == key and row["name"] == NAMES[i], key + ": order or name")
        require(row["output"] == OUTPUTS[i] and row["permission"] == ACTIONS[i], key + ": scope")
        require(row["escalate"] == ("P0" if i else "常驻助手"), key + ": escalation")
        soft = row["soft"]
        require(type(soft) is list and soft and all(x in IDS and x != key for x in soft)
                and len(set(soft)) == len(soft), key + ": soft references")
        require(row["hard"] == {IDS[j]: OUTPUTS[j] for j in INPUTS[i]}, key + ": handoff")
        for field in ("draft", "gate", "output", "signoff"):
            require(type(row[field]) is str and re.fullmatch(r"[\u4e00-\u9fff]{1,11}", row[field]),
                    key + ": invalid label")
        require(row["face"] == [row[x] for x in ("draft", "gate", "output", "escalate")],
                key + ": legend mismatch")
    return dict(ok=True, roles=10, soft=sum(len(r["soft"]) for r in rows),
                hard=sum(len(r["hard"]) for r in rows))


def owner_scope(permit, case):
    """Host supplies a previously verified owner's scope. No grant creation."""
    if permit is None:
        return "missing"
    if (type(permit) is not dict or permit.get("source") != "owner" or
            permit.get("decision") != "allow" or permit.get("revoked", False) is not False or
            permit.get("project") != case["project"] or permit.get("target") != case["target"] or
            permit.get("action") != "release"):
        return "stop"
    if not within_binding(permit,case):
        return "stop"
    for limit in ("start", "end"):
        if limit in permit and type(permit[limit]) is not int:
            return "stop"
    if ("start" in permit and case["now"] < permit["start"]) or (
            "end" in permit and case["now"] >= permit["end"]):
        return "stop"
    return "covered"


BINDING = ("project", "target", "task", "round", "version")


def bound(fact, case):
    return (type(fact) is dict and all(type(fact.get(k)) is type(case[k]) and fact.get(k)==case[k] for k in BINDING)
            and type(fact.get("proof")) is str and bool(fact["proof"].strip()))


def example(role="P3"):
    """One local fact fixture. Identity and evidence here are placeholders."""
    require(role in IDS, "unknown role")
    i = IDS.index(role)
    return dict(role=role, topic="合成样例", boundary="离线试作", project="demo", target="sandbox",
                now=100, version="v2", task="demo-A", round=1, cancelled=False,
                platform="allow", draft_allowed=True, allowed_action=ACTIONS[i],
                assumptions=["交接字段待核"], discard_cost=2,
                actors={k: "actor-" + k for k in IDS}, contributors=["earlier-author"],
                resource="local-" + role, writers={"local-" + role: [role]},
                inputs={IDS[j]: dict(output=OUTPUTS[j], version="v2", proof="sample-" + IDS[j],
                                     checked=True, delta="match", project="demo", target="sandbox",
                                     task="demo-A", round=1) for j in INPUTS[i]},
                review=dict(version="v2", reviewer="actor-P7", decision="pass", origin="P3",
                            project="demo", target="sandbox", task="demo-A", round=1, proof="sample-P7"),
                permit=dict(source="owner", decision="allow", project="demo",
                            target="sandbox", action="release"), receipt=None)


def inspect_role(doc, case, *, phase):
    """Evaluate only the requested role and step against an independent host snapshot."""
    validate(doc)
    require(phase in ("draft", "join") and case.get("role") in IDS, "unknown phase or role")
    key = case["role"]
    row = doc["roles"][IDS.index(key)]
    people = case["actors"]
    require(type(people) is dict and set(people) == set(IDS) and
            all(type(v) is str and v.strip() for v in people.values()), "missing actor")
    require(type(case["now"]) is int and case["now"] >= 0, "invalid time")

    def result(state, **extra):
        return dict(role=key, phase=phase, state=state, counted=state == "verified",
                    simulated=True, external_actions=0, **extra)

    if case.get("cancelled") is not False or case.get("platform") != "allow":
        return result("stop")
    if type(case.get("round")) is not int or case["round"]<1:
        return result("missing_scope",field="round")
    for field in ("topic", "boundary", "resource", *(k for k in BINDING if k!="round")):
        if type(case.get(field)) is not str or not case[field].strip():
            return result("missing_scope", field=field)
    if case["writers"].get(case["resource"]) != [key]:
        return result("writer_conflict")
    if phase == "draft" and case.get("draft_allowed") is not True:
        return result("not_authorized")
    if phase == "join" and case.get("allowed_action") != row["permission"]:
        return result("not_authorized")
    assumptions, cost = case.get("assumptions"), case.get("discard_cost")
    require(type(assumptions) is list and assumptions and
            all(type(a) is str and a.strip() for a in assumptions) and
            type(cost) is int and cost >= 0, "record assumptions and cost")
    if phase == "draft":
        return result("provisional", assumptions=assumptions.copy(), version=case["version"],
                      discard_cost=cost, pending=list(row["hard"]), activity=row["draft"])

    missing, changed = [], []
    for source, output in row["hard"].items():
        fact = case["inputs"].get(source)
        if not bound(fact, case) or fact.get("output") != output or fact.get("checked") is not True:
            missing.append(source)
        elif fact.get("delta") == "different":
            changed.append(source)
        elif fact.get("delta") != "match":
            missing.append(source)
    if changed:
        return result("repair", to=key, actor=people[key], differences=changed, missing=missing)
    if missing:
        return result("wait_inputs", missing=missing)
    if key in ("P7", "P9"):
        reviewer = people["P7"]
        authors = case["contributors"]
        require(type(authors) is list and all(type(a) is str and a.strip() for a in authors),
                "author snapshot")
        if reviewer in authors or list(people.values()).count(reviewer) != 1:
            return result("review_conflict")
        review = case["review"]
        if (not bound(review, case) or review.get("reviewer") != reviewer or
                (key == "P9" and case["inputs"]["P7"]["proof"] != review["proof"])):
            return result("wait_review")
        if review.get("decision") == "return":
            origin = review.get("origin")
            require(origin in IDS[1:7], "unknown repair origin")
            return result("repair", to=origin, actor=people[origin])
        if review.get("decision") != "pass":
            return result("wait_review")
    if key in ("P8", "P9"):
        scope = owner_scope(case.get("permit"), case)
        if scope == "missing":
            return result("missing_permission", may_request_by="P0")
        if scope != "covered":
            return result("stop")
    receipt = case.get("receipt")
    if not bound(receipt, case) or receipt.get("output") != row["output"] or receipt.get("checked") is not True:
        return result("ready_to_verify", output=row["output"])
    return result("verified", output=row["output"], proof=receipt["proof"])


def run():
    doc = load()
    frontend, backend, release = example(), example("P4"), example("P9")
    frontend["inputs"] = {}
    early = inspect_role(doc, frontend, phase="draft")
    waiting = inspect_role(doc, frontend, phase="join")
    frontend = example()
    frontend["inputs"]["P2"]["delta"] = "different"
    changed = inspect_role(doc, frontend, phase="join")
    unaffected = inspect_role(doc, backend, phase="join")
    ready = inspect_role(doc, release, phase="join")
    release["receipt"] = dict(project="demo", version="v2", target="sandbox", output="目标端回执",
                              task="demo-A", round=1, checked=True, proof="synthetic-readback")
    verified = inspect_role(doc, release, phase="join")
    return dict(**validate(doc), simulated=True, cases=dict(draft=early, waiting=waiting,
                affected=changed, unaffected=unaffected, release=ready, readback=verified))


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
