"""Offline method-selection demonstration. No model calls, data collection or approval."""
import json
from hashlib import sha256
from pathlib import Path

SOURCE = Path(__file__).with_name("methods.json")
GATES = ("safety", "ethics", "authority")
CONSTRAINTS = {"no_intervention", "no_randomization", "fixed_sample", "no_independent_source"}
RISKS = {
    "confounding": "核对混杂与识别假设，未识别时只报关联",
    "multiplicity": "预先区分探索与确认，记录全部比较及误差控制",
    "drift": "对齐时间、仪器与适用范围，检查漂移",
    "selection": "核对纳入、排除和缺失机制，检查选择偏差",
    "dependence": "核对共同来源和依赖结构，避免重复计证",
    "interpretation": "并列反例与替代解释，复核解释过程",
}


def validate(rows):
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
            raise ValueError("method id required")
        if row["id"] in ids or not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("duplicate id or missing name")
        ids.add(row["id"])
        for key in ("face", "questions", "sources"):
            if not isinstance(row.get(key), list) or not row[key] or not all(
                    isinstance(v, str) and v.strip() for v in row[key]):
                raise ValueError("invalid " + key)
        if len(row["face"]) != 4 or max(map(len, row["face"])) > 18:
            raise ValueError("face must contain four short cells")


def catalog(extra=()):
    rows = json.loads(SOURCE.read_text(encoding="utf-8-sig"))["methods"]
    if [m["id"] for m in rows] != [f"M{i:02}" for i in range(1, 12)]:
        raise ValueError("unexpected core registry")
    core_questions = {q for m in rows for q in m["questions"]}
    for row in extra:
        validate([row])
        if not row["id"].startswith("D-") or core_questions.intersection(row["questions"]):
            raise ValueError("domain methods need D- ids and distinct question codes")
        rows.append(row)
    validate(rows)
    return rows


def route(request, extra=()):
    """Return candidate and paused steps. Conditions are declarations, not credentials."""
    methods = catalog(extra)
    questions = set(request["questions"])
    if not questions or questions - {q for m in methods for q in m["questions"]}:
        raise ValueError("unknown or empty question")
    constraints = set(request.get("constraints", []))
    risks = set(request.get("risks", []))
    if constraints - CONSTRAINTS or risks - RISKS.keys():
        raise ValueError("unsupported risk or constraint")
    budget = request.get("budget")
    if budget not in ("limited", "adequate", "none", None):
        raise ValueError("unexpected budget")
    declared = set(request["sources"])
    if declared - {s for m in methods for s in m["sources"]}:
        raise ValueError("unknown source")
    gates = request.get("checks", {})
    permitted, paused = [], []
    for src in sorted(declared):
        missing = [g for g in GATES if gates.get(src, {}).get(g) is not True]
        if missing:
            paused.append(dict(source=src, missing=missing))
        else:
            permitted.append(src)
    can_vary = request.get("manipulable") is True and "no_intervention" not in constraints
    selected, waiting = [], []
    for m in methods:
        key = m["id"]
        match = sorted(questions.intersection(m["questions"]))
        if not match:
            continue
        usable = sorted(set(permitted).intersection(m["sources"]))
        reasons, checks = [], []
        if not usable:
            reasons.append("缺少可用且已核准的来源")
        if budget in ("none", None):
            reasons.append("预算未核定或不足")
        if key == "M04":
            if not can_vary:
                reasons.append("不可操纵或未确认干预条件")
            if "no_randomization" in constraints:
                reasons.append("无法随机化，另审准实验识别条件")
            if budget == "limited":
                checks.append("先核精度和重复预算，分数因子设计须列混杂并安排确认")
        if key == "M03":
            checks.append("先描述关联，因果推断另核识别条件与替代解释")
        if key == "M05":
            if "trial" in usable and (not can_vary or "no_randomization" in constraints):
                usable.remove("trial")
                note = ("无法随机化，另审准实验识别条件" if "no_randomization" in constraints else
                        "未确认干预条件，不能调整实验分配")
                if not usable:
                    reasons.append(note)
                else:
                    checks.append("排除试验分支。" + note)
            if "fixed_sample" in constraints:
                reasons.append("固定设计禁止中途调整")
            if request.get("sequential_plan") is not True:
                reasons.append("须先锁定停止、调整与误差控制规则")
        if key == "M10":
            qualitative = set(usable) & {"texts", "observations"}
            quantitative = set(usable) & {"observations", "measurements", "trial", "simulation", "studies"}
            if not any(a != b for a in qualitative for b in quantitative):
                reasons.append("缺少可区分的定性与定量证据来源")
            checks.append("确认两路证据实际类型和整合问题，保留冲突")
        if key == "M11":
            if "no_independent_source" in constraints or not set(permitted)-{"prior_result"}:
                checks.append("仅能计划同源复算，不能声称独立验证")
            else:
                checks.append("先核人员与来源独立性，再选独立验证")
        if key.startswith("D-"):
            checks.append("领域增补须另核适用条件，不能替代内置限制")
        if budget == "limited":
            checks.append("缩小范围，保留必要核验，资源不足时暂停")
        row = dict(id=key, name=m["name"], questions=match, sources=usable,
                   comparison=m["face"][1], uncertainty=m["face"][2],
                   evidence=m["face"][3], review=checks)
        if reasons:
            waiting.append(dict(row, reasons=reasons))
        else:
            selected.append(row)
    return dict(candidates=selected, held=waiting, restricted_sources=paused,
                validity=[RISKS[r] for r in sorted(risks)], causal_claim=False,
                recommendation_only=True, executed=False)


def sample(questions, sources, **kwargs):
    """All synthetic. Only the explicit mock declarations below stand in for checks."""
    return dict(questions=questions, sources=sources,
                checks={s: {g: True for g in GATES} for s in sources},
                budget="adequate", **kwargs)


def run():
    mixed = sample(["associate", "interpret", "integrate", "verify"],
                   ["observations", "texts", "prior_result"], risks=["interpretation", "dependence"])
    partial = sample(["cause", "synthesize"], ["trial", "observations", "studies"],
                     manipulable=True, risks=["confounding", "selection"])
    del partial["checks"]["trial"]["authority"]
    staged = sample(["experiment", "adapt"], ["trial"], manipulable=True,
                    sequential_plan=True, risks=["multiplicity"])
    staged["budget"] = "limited"
    cases = {
        "discovery": sample(["explore"], ["observations"], risks=["selection"]),
        "proof": sample(["prove"], ["axioms"]),
        "observational": sample(["cause"], ["observations"], manipulable=False,
                                risks=["confounding"]),
        "experimental": staged,
        "numerical": sample(["simulate", "measure"], ["simulation", "measurements"],
                            risks=["drift"]),
        "synthesis_with_restriction": partial,
        "qualitative": sample(["interpret"], ["texts"], risks=["interpretation"]),
        "integration_and_check": mixed,
        "constraints": sample(["adapt", "verify"], ["prior_result", "observations"],
                              constraints=["fixed_sample", "no_independent_source"])
    }
    return dict(synthetic=True, network=False, deployed=False,
                registry_sha256=sha256(SOURCE.read_bytes()).hexdigest(),
                cases={name: dict(request=req, result=route(req)) for name, req in cases.items()})


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True))
