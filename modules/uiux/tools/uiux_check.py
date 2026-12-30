"""Explicit offline UI checks; Python 3.10+, standard library only.

No crawler, installer, compiler, network, baseline rewrite or implicit scan.
CSS scanning is lexical lint, not proof of visual/accessibility conformance.
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"surface", "text", "muted", "accent", "on-accent", "border", "focus"}
HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")


def validate_tokens(data):
    errors = []
    if not isinstance(data, dict) or data.get("schema") != "synapse-ui/1":
        return ["token-schema"]
    themes = data.get("themes")
    if not isinstance(themes, dict) or set(themes) != {"light", "dark"}:
        return ["token-themes"]
    for name, values in themes.items():
        if not isinstance(values, dict) or set(values) != ROLES:
            errors.append("token-roles:" + name)
        elif any(not isinstance(v, str) or not HEX.fullmatch(v) for v in values.values()):
            errors.append("token-color:" + name)
    pairs = data.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        errors.append("token-pairs")
    else:
        for pair in pairs:
            if (not isinstance(pair, dict) or set(pair) != {"foreground", "background", "minimum"}
                    or pair.get("foreground") not in ROLES or pair.get("background") not in ROLES
                    or type(pair.get("minimum")) not in (int, float)
                    or not 1 <= pair["minimum"] <= 21):
                errors.append("token-pair-fields")
    return errors


def css_token_errors(data, css):
    errors = []
    for theme, values in data["themes"].items():
        block = re.search(r'\[data-bs-theme="' + theme + r'"\]\s*\{([^}]*)\}', css, re.S)
        if not block:
            errors.append("css-theme:" + theme)
            continue
        actual = dict(re.findall(r"--synapse-([a-z-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", block[1]))
        if {k: v.lower() for k, v in actual.items()} != {k: v.lower() for k, v in values.items()}:
            errors.append("css-token-drift:" + theme)
    return errors


def luminance(color):
    if not isinstance(color, str) or not HEX.fullmatch(color):
        raise ValueError("expected six-digit color")
    rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4 for n in rgb]
    return sum(n * w for n, w in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast_ratio(first, second):
    hi, lo = sorted((luminance(first), luminance(second)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def contrast_results(data):
    rows = []
    for theme, colors in data["themes"].items():
        for pair in data["pairs"]:
            ratio = contrast_ratio(colors[pair["foreground"]], colors[pair["background"]])
            rows.append({"theme": theme, "foreground": pair["foreground"], "background": pair["background"],
                         "minimum": pair["minimum"], "ratio": round(ratio, 3), "ok": ratio >= pair["minimum"]})
    return rows


def scan_css(text, allow_literals=False):
    # Preserve newlines for diagnostics, never echo source lines or CSS values.
    cleaned = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    checks = [
        ("remote-resource", r"(?:https?:|(?<!:)//)[^\s'\")]+", "error"),
        ("legacy-expression", r"\bexpression\s*\(|(?<![\w-])(?:-moz-binding|behavior)\s*:", "error"),
        ("focus-removed", r"\boutline\s*:\s*(?:none|0(?:px|rem|em)?)(?=\s*[;}])", "warning"),
        ("important-override", r"!\s*important\b", "warning"),
    ]
    if not allow_literals:
        checks.append(("color-outside-tokens", r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(", "warning"))
    findings = []
    for code, pattern, severity in checks:
        for match in re.finditer(pattern, cleaned, re.I):
            findings.append({"code": code, "severity": severity, "line": cleaned.count("\n", 0, match.start()) + 1})
    declarations = re.finditer(r"(?<![\w-])(border-radius|font-size|animation-duration|transition-duration|animation|transition)\s*:\s*([^;}]+)", cleaned, re.I)
    for match in declarations:
        prop, value = match[1].lower(), match[2].strip()
        line = cleaned.count("\n", 0, match.start()) + 1
        code = None
        if prop in ("border-radius", "font-size") and not re.search(r"\b(?:var|calc|clamp|min|max)\(", value):
            numbers = re.findall(r"(-?(?:\d*\.)?\d+)(rem|em|px|%)?", value)
            for number, unit in numbers:
                n = float(number)
                if n == 0 and prop == "border-radius":
                    continue
                if unit == "px" or not unit:
                    code = "absolute-style-scale"
                elif prop == "font-size" and (unit not in ("rem", "em") or not 0.75 <= n <= 6):
                    code = "font-scale-outside-guidance"
                elif prop == "border-radius" and (n < 0 or (unit in ("rem", "em") and n > 2) or (unit == "%" and n > 50)):
                    code = "radius-scale-outside-guidance"
        elif prop in ("animation-duration", "transition-duration", "animation", "transition"):
            for number, unit in re.findall(r"(?<![\w.])(-?(?:\d*\.)?\d+)(ms|s)\b", value):
                milliseconds = float(number) * (1000 if unit == "s" else 1)
                if not 0 <= milliseconds <= 500:
                    code = "motion-duration-outside-guidance"
        if code:
            findings.append({"code": code, "severity": "warning", "line": line})
    return sorted(findings, key=lambda x: (x["line"], x["code"]))


def write_baseline(path, findings):
    """Explicit creation only. Never replace an existing baseline, including links."""
    data = {"schema": "synapse-ui-baseline/1", "findings": findings}
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def read_baseline(path):
    data = json.loads(read_text(path))
    if not isinstance(data, dict) or data.get("schema") != "synapse-ui-baseline/1" or not isinstance(data.get("findings"), list):
        raise ValueError("unsupported baseline schema")
    keys = set()
    for finding in data["findings"]:
        if (not isinstance(finding, dict) or not isinstance(finding.get("path"), str)
                or not isinstance(finding.get("code"), str) or type(finding.get("line")) is not int
                or finding["line"] < 1 or finding.get("severity") not in ("error", "warning")):
            raise ValueError("invalid baseline finding")
        keys.add((finding["path"], finding["code"], finding["line"], finding["severity"]))
    return keys


def read_text(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("expected an explicit local file of at most 2 MiB")
    return path.read_text(encoding="utf-8-sig")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline token, contrast and explicit CSS checks")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("tokens", "contrast", "scan"):
        item = sub.add_parser(command)
        item.add_argument("--strict", action="store_true", help="Treat warnings as failures")
        if command == "scan":
            item.add_argument("paths", nargs="*", default=["css/ux.css"])
            item.add_argument("--baseline")
            item.add_argument("--save-baseline")
            item.add_argument("--json", action="store_true", help="JSON is also the default output")
            item.add_argument("--max", type=int, default=40, help="Maximum displayed findings; does not change failure status")
        else:
            item.add_argument("--tokens", default=str(ROOT / "tokens/tokens.json"))
            if command == "tokens":
                item.add_argument("--css", default=str(ROOT / "css/tokens.css"))
    args = parser.parse_args(argv)
    report = {"command": args.command, "ok": False, "findings": []}
    try:
        if args.command in ("tokens", "contrast"):
            data = json.loads(read_text(args.tokens),
                              parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid number")))
            report["findings"] = [{"code": e, "severity": "error"} for e in validate_tokens(data)]
            if not report["findings"]:
                if args.command == "tokens":
                    report["findings"] = [{"code": e, "severity": "error"} for e in css_token_errors(data, read_text(args.css))]
                else:
                    report["pairs"] = contrast_results(data)
                    report["findings"] = [{"code": "contrast-below-minimum", "severity": "error", "theme": r["theme"],
                                           "foreground": r["foreground"], "background": r["background"]}
                                          for r in report["pairs"] if not r["ok"]]
        else:
            if args.max < 0:
                raise ValueError("max must be nonnegative")
            report["checked"] = []
            for raw in args.paths or ["css/ux.css"]:
                path = Path(raw)
                if not path.is_absolute() and not path.exists():
                    path = ROOT / path
                if path.suffix.lower() != ".css":
                    raise ValueError("scan accepts explicit CSS files only")
                text = read_text(path)
                findings = scan_css(text, allow_literals=path.resolve() == (ROOT / "css/tokens.css").resolve())
                resolved = path.resolve()
                label = resolved.relative_to(ROOT).as_posix() if resolved.is_relative_to(ROOT) else resolved.as_posix()
                report["checked"].append(label)
                report["findings"].extend(dict(f, path=label) for f in findings)
            all_findings = report["findings"]
            known = read_baseline(args.baseline) if args.baseline else set()
            for finding in all_findings:
                finding["baseline_known"] = (finding["path"], finding["code"], finding["line"], finding["severity"]) in known
            if args.save_baseline:
                write_baseline(args.save_baseline, [{k: v for k, v in f.items() if k != "baseline_known"} for f in all_findings])
            report["total_findings"] = len(all_findings)
            report["baseline_known"] = sum(f["baseline_known"] for f in all_findings)
            report["truncated"] = max(0, len(all_findings) - args.max)
            report["ok"] = not any(f["severity"] == "error" or (args.strict and not f["baseline_known"]) for f in all_findings)
            report["findings"] = all_findings[:args.max]
        if args.command != "scan":
            report["ok"] = not any(f["severity"] == "error" or args.strict for f in report["findings"])
    except (ValueError, OSError, UnicodeError, TypeError, KeyError):
        report["findings"] = [{"code": "input-unavailable-or-invalid", "severity": "error"}]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
