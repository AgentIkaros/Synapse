"""Synapse 0.4.5 · 离线工单工具 / Offline Work Order Toolkit"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assign import engine, intake, evidence, display
from routing import choose
from skills import order_check

ROLES = {"execute": "executor", "architecture": "planner",
         "orchestrate": "coordinator", "audit": "reviewer"}
GUIDE = {
    "coordinator": "逐项核实依赖、完成条件和负责写入的人，汇总可核对的结果。",
    "planner": "列出待验证假设、接口、停止条件和备选方案。",
    "executor": "按本轮范围完成任务，记录实际验证结果和未完成事项。",
    "reviewer": "独立查找反例，标明证据版本和未覆盖范围。只读复核。",
}


def prompt(profile, role):
    return f"# Swarm · {role}\n\n{GUIDE[role]}\n\n本地演练材料。不可据此修改授权或派发任务。"


def select(host):
    engine.require(set(host) == {"request", "grant", "capabilities", "now"}, "host fields")
    choice = choose(**host)
    engine.require(choice["reason"] == "eligible", "route: " + choice["reason"])
    choice["prompt_role"] = ROLES[choice["role"]]
    return choice


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="cmd", required=True)
    parser.epilog = "中英名称对照 / Bilingual Glossary · NAMES.md"

    def subcommand(name, **options):
        label, detail = display.COMMANDS[name]
        return commands.add_parser(name, help=label, description=label, epilog=detail, **options)

    for name in ("prepare", "readback", "issue", "review-plan", "gate"):
        p = subcommand(name, allow_abbrev=False)
        p.add_argument("host")
        p.add_argument("job")
        p.add_argument("scope")
        if name == "issue":
            p.add_argument("event")
            p.add_argument("--queue", type=Path)
        else:
            p.add_argument("directory")
            if name in ("review-plan", "gate"):
                p.epilog += (" 交付稿和来源目录各限 64 KiB，完整回填表限 4 MiB。"
                             "超限请拆单并逐件独审。 Material and sources: 64 KiB each. "
                             "Completed review: 4 MiB. Split oversized jobs and review each in full.")
                p.add_argument("material", type=Path)
                p.add_argument("sources")
                if name == "gate":
                    p.add_argument("review")
    subcommand("lint").add_argument("batch")
    subcommand("nodes")
    args = parser.parse_args(argv)
    if args.cmd == "lint":
        return order_check.lint(engine.get(args.batch))
    if args.cmd == "nodes":
        config, nodes, _ = engine.contract()
        return {k: {"title": nodes[k]["title"], **spec} for k, spec in config["nodes"].items()}
    host = engine.get(args.host)
    request, choice = host["request"], select(host)
    if args.cmd != "issue":
        packet = engine.prepare(args.job, args.scope, request, choice, args.directory,
                                prompt, readback_only=args.cmd != "prepare")
        if args.cmd in ("prepare", "readback") or packet["status"] == "waiting":
            return packet
        engine.require(args.material.is_file() and not args.material.is_symlink()
                       and args.material.stat().st_size <= 65536, "local UTF-8 text required")
        material = args.material.read_bytes().decode("utf8")
        sources = engine.get(args.sources)
        if args.cmd == "review-plan":
            return evidence.draft(packet, material, sources)
        return evidence.check(packet, material, sources, engine.get_review(args.review))
    scope = engine.get(args.scope)
    built = engine.assemble(engine.get(args.job), scope, request, choice)
    if isinstance(built, dict):
        return built
    notice = intake.triage(built[0], scope, engine.get(args.event))
    if args.queue:
        result = intake.record(args.queue, notice)
        return dict(notice, queue=result)
    return notice


if __name__ == "__main__":
    try:
        response = main(sys.argv[1:])
        print(json.dumps(response, ensure_ascii=False, indent=2, sort_keys=True))
        if (response.get("status") == "waiting" or response.get("schema_valid") is False
                or response.get("queue") == "reconcile-prior"):
            sys.exit(1)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps({"status": "refused", "reason": reason, "dispatch": False}))
        sys.exit(2)
