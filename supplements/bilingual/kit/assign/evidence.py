"""Validate offline review records. No network, authentication or semantic verdict."""
from pathlib import Path
import hashlib
import json
import re
from skills.select_skills import read_json


def need(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, keys):
    need(type(obj) is dict and set(obj) == set(keys.split()), "record fields")


def text(s):
    return (isinstance(s, str) and s and s == s.strip()
            and s.casefold() not in {"?", "-", "unknown", "pending", "n/a", "待核", "未知"})


def policy(job, authors):
    spec = job["execution"]
    fields(spec, "channels reviewer")
    channels = spec["channels"]
    need(type(channels) is list and 0 < len(channels) == len(set(channels)), "channels")
    registry = read_json(Path(__file__).resolve().parents[1] / "channels.json")
    need(all(c in registry for c in channels), "unregistered channel")
    required = any(registry[c]["independent_sources"] for c in channels)
    reviewer = spec["reviewer"]
    if required or reviewer is not None:
        need(isinstance(reviewer, str) and re.fullmatch("[a-z][a-z0-9-]{0,47}", reviewer)
             and reviewer not in {name.casefold() for name in [job["actor"], *authors]},
             "independent reviewer required")
    return dict(required=required or reviewer is not None, reviewer=reviewer,
                status="pending" if reviewer is not None else "not-required",
                semantic_verification=False, release_authorized=False)


def digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def draft(packet, material, sources):
    need(packet["source_review"]["required"], "assign a reviewer first")
    need(isinstance(material, str) and material.strip(), "empty artifact")
    need(type(sources) is list, "source list")
    return dict(packet_key=packet["key"], artifact_digest=digest(material),
                sources_digest=digest(sources), reviewer=packet["source_review"]["reviewer"],
                independent=False, omissions_checked=False, decision="pending",
                rows=[dict(line=i, claims=[], no_citation_reason="")
                      for i, line in enumerate(material.splitlines(), 1) if line.strip()])


NUMBER = re.compile(r"[-+]?\d+(?:[.,]\d+)*")
MARKER = re.compile(r"(?i)https?://|www\.|\[[^\]]+\]|doi:|引用|来源|据报道|根据|研究表明|数据显示")


# Conservative warning for explicit negation. Matching polarity is not evidence of entailment.
NEGATION = re.compile(
    r"(?i)\b(?:not|no|never|neither|without|cannot|false|incorrect|denied)\b|n['’]t\b"
    r"|不是|不为|并非|不等于|不成立|未达到|未发现|未观察到|不支持|没有|否定|不符合|≠"
)


def check_claim(row, sentence, catalog):
    fields(row, "claim source locator line quote support values conditions rationale verdict")
    need(all(text(row[k]) for k in ("claim", "locator", "quote", "rationale")), "missing evidence")
    claim = row["claim"]
    need(claim in sentence, "claim not in material")
    need(row["support"] == "direct" and row["verdict"] == "supported", "unresolved claim")
    src = catalog.get(row["source"])
    need(src is not None and src["kind"] == "primary" and src["accessible"] is True,
         "original source unavailable")
    index = row["line"]
    need(type(index) is int and 1 <= index <= len(src["lines"])
         and row["quote"] == src["lines"][index-1], "source line mismatch")
    quote = row["quote"]
    need(bool(NEGATION.search(sentence)) == bool(NEGATION.search(claim)) ==
         bool(NEGATION.search(quote)), "negation mismatch: recheck original")
    need(text(row["conditions"]) and (row["conditions"] == "not-applicable" or
         (row["conditions"] in claim and row["conditions"] in quote)), "check conditions")
    values = row["values"]
    need(type(values) is list, "measurements")
    for item in values:
        fields(item, "number unit")
        number, unit = item["number"], item["unit"]
        need(text(number) and NUMBER.fullmatch(number) and text(unit), "number or unit missing")
        pattern = r"(?<![\d.+-])" + re.escape(number)
        if unit != "dimensionless":
            pattern += r"\s*" + re.escape(unit) + r"(?![a-zA-Z])"
        else:
            pattern += r"(?![\d.a-zA-Z%])"
        need(re.search(pattern, claim) and re.search(pattern, quote), "value or unit mismatch")
    need(NUMBER.findall(claim) == [v["number"] for v in values], "unaccounted number")
    return claim


def check(packet, material, sources, report):
    expected = draft(packet, material, sources)
    fields(report, " ".join(expected))
    for k in ("packet_key", "artifact_digest", "sources_digest", "reviewer"):
        need(report[k] == expected[k], "stale or wrong review")
    need(report["independent"] is True and report["omissions_checked"] is True
         and report["decision"] == "confirmed", "incomplete independent review")
    catalog = {}
    for src in sources:
        fields(src, "id title origin version kind accessible lines")
        need(all(text(src[k]) for k in ("id", "title", "origin", "version"))
             and src["id"] not in catalog and type(src["lines"]) is list
             and src["lines"] and all(text(line) for line in src["lines"]), "source identity")
        catalog[src["id"]] = src
    rows = report["rows"]
    need(type(rows) is list and len(rows) == len(expected["rows"]), "incomplete coverage")
    lines = material.splitlines()
    used = set()
    count = 0
    for record, template in zip(rows, expected["rows"]):
        fields(record, "line claims no_citation_reason")
        index = record["line"]
        need(type(index) is int and index == template["line"], "wrong line")
        sentence = lines[index-1]
        claims = record["claims"]
        need(type(claims) is list, "claim list")
        if not claims:
            need(text(record["no_citation_reason"]) and not MARKER.search(sentence)
                 and not NUMBER.search(sentence), "unreviewed citation or number")
            continue
        need(record["no_citation_reason"] == "", "conflicting classification")
        seen = set()
        remaining = sentence
        for claim in claims:
            fragment = check_claim(claim, sentence, catalog)
            identity = (fragment, claim["source"], claim["line"])
            need(identity not in seen, "same claim and source line repeated")
            seen.add(identity)
            remaining = remaining.replace(fragment, "", 1)
            used.add(claim["source"])
            count += 1
        need(not NUMBER.search(remaining) and not MARKER.search(remaining), "unmapped reference")
    need(used == set(catalog), "unused or omitted source")
    return dict(status="review-record-complete", packet_key=packet["key"], reviewer=report["reviewer"],
                artifact_digest=report["artifact_digest"], sources_digest=report["sources_digest"],
                record_digest=digest(report), claims=count, lines=len(rows),
                reviewer_identity_verified=False, semantic_verification=False,
                grants_authority=False, release_authorized=False, dispatch=False, executed=False)
