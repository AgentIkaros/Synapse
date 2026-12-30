"""Plan a local Synapse workspace; apply only a freshly reconfirmed plan.

The operator must explain the plan and obtain informed approval. A plan ID
detects drift; it is public, reproducible and cannot authenticate a person.
"""
import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess

KIT = Path(__file__).absolute().parents[1]
SCHEMA = "synapse-config/1"
INVENTORY = "tools/configure_inventory.json"
NOISE = {"desktop.ini", "thumbs.db", ".ds_store"}
PRIVATE = {"private", "persona", "_bridge", "secrets", "credentials", "sessions",
           ".git", ".ssh", ".aws", ".env", "appdata"}
MODULE = re.compile(r"[a-z][a-z0-9_-]{0,50}")


def require(ok, code):
    if not ok:
        raise ValueError(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def path_of(text):
    raw = str(text)
    require(raw.strip() and not raw.startswith(("\\\\", "//")) and
            not re.search(r'[\x00-\x1f<>"|?*]', raw), "LOCAL_PATH_REQUIRED")
    arg = Path(raw)
    require(".." not in arg.parts and (not arg.drive or arg.is_absolute()), "DIRECT_PATH_REQUIRED")
    path = arg.absolute()
    require(not str(path).startswith(("\\\\", "//")) and
            not any(":" in part or part.endswith((" ", ".")) or
                    Path(part).is_reserved() for part in path.parts[1:]), "INVALID_PATH")
    if os.name == "nt":
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6), "LOCAL_DRIVE_REQUIRED")
    return path


def info(path, absent=False):
    try:
        item = path.lstat()
    except FileNotFoundError:
        if absent:
            return None
        raise
    require(not stat.S_ISLNK(item.st_mode) and not getattr(item, "st_file_attributes", 0) & 1024,
            "LINK_REFUSED")
    return item


def regular(path, limit=64 * 1024 * 1024):
    item = info(path)
    require(stat.S_ISREG(item.st_mode) and item.st_size <= limit, "INVALID_FILE")
    with path.open("rb") as stream:
        data = stream.read(item.st_size + 1)
    require(len(data) == item.st_size, "FILE_CHANGED")
    return data


def parents(path):
    for part in reversed(path.parents):
        require(stat.S_ISDIR(info(part).st_mode), "PARENT_DIRECTORY_REQUIRED")


def policy(path):
    parents(path)
    data = regular(path, 1024 * 1024)
    raw = json.loads(data.decode("utf-8-sig"))
    require(isinstance(raw, dict), "INVALID_POLICY")
    doc = raw.get("guard", raw)
    require(isinstance(doc, dict) and ("deny_paths" in doc or "deny_globs" in doc),
            "INVALID_POLICY")
    fields = [doc.get(k, []) for k in ("deny_paths", "deny_globs")]
    for rows in fields:
        require(isinstance(rows, list) and all(isinstance(x, str) and x.strip() for x in rows),
                "INVALID_POLICY")
    return fields[0], fields[1], digest(data)


def within_scope(path, root, deny, globs):
    def norm(x):
        return str(x).replace("\\", "/").rstrip("/").casefold()
    name = norm(path)
    parts = [x.casefold() for x in path.parts[1:]]
    require(parts and not any(x in PRIVATE or x.startswith(".") for x in parts),
            "PRIVATE_PATH_REFUSED")
    for row in deny:
        blocked = norm(row if Path(row).is_absolute() else root / row)
        require(name != blocked and not name.startswith(blocked + "/"), "PATH_DENIED")
    for row in globs:
        pattern = norm(row if Path(row).is_absolute() else root / row)
        for candidate in (path, *path.parents):
            require(not fnmatch.fnmatchcase(norm(candidate), pattern) and
                    not fnmatch.fnmatchcase(norm(candidate), pattern.replace("/**/", "/")),
                    "PATH_DENIED")


def boundaries(project, target, deny, globs, *, existing=False):
    require(project.parent == target.parent and project != target, "NEW_SIBLING_REQUIRED")
    for folder in (project, target):
        require(not folder.is_relative_to(KIT) and not KIT.is_relative_to(folder),
                "KIT_OVERLAP")
        within_scope(folder, project, deny, globs)
    parents(project)
    require(project.resolve() == project, "DIRECT_PATH_REQUIRED")
    state = info(project)
    require(stat.S_ISDIR(state.st_mode) and not getattr(state, "st_file_attributes", 0) & 2,
            "PROJECT_DIRECTORY_REQUIRED")
    if not existing:
        require(info(target, True) is None, "TARGET_EXISTS")
    for ancestor in target.parents:
        require(info(ancestor / ".git", True) is None, "PARENT_GIT_REFUSED")
        require(not ancestor.name.casefold().startswith(
            ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "syncthing")),
            "SHARED_PARENT_REFUSED")
    return [state.st_dev, state.st_ino]


def kit_fingerprint():
    """Read only distribution inputs; do not traverse arbitrary user folders."""
    parents(path_of(KIT))
    info(KIT)
    info(KIT / "tools")
    manifest = regular(KIT / INVENTORY, 1024 * 1024)
    paths = json.loads(manifest.decode("utf-8-sig"))
    require(isinstance(paths, list) and paths == sorted(set(paths)), "INVALID_KIT_LIST")
    expected = set(paths)
    for item in paths:
        parts = item.split("/")
        require(all(x and x not in {".", ".."} and x.casefold() not in PRIVATE and
                    ":" not in x and "\\" not in x for x in parts), "INVALID_KIT_PATH")
    require({"tools/configure.py", "tools/scaffold.py", "LICENSE", "template/project.json",
             "tools/installation_version.py", "tools/release_check.py",
             "docs/LICENSE.zh-CN.md", "docs/THIRD-PARTY.md"} <= expected, "INCOMPLETE_KIT")
    dirs = {parent.as_posix() for item in paths for parent in Path(item).parents}
    # Only these subtrees can contribute extra files through recursive copying.
    def verify(folder):
        for child in folder.iterdir():
            meta = info(child)
            relative = child.relative_to(KIT).as_posix()
            if stat.S_ISDIR(meta.st_mode):
                require(relative in dirs, "UNLISTED_KIT_DIRECTORY")
                verify(child)
            elif child.name.casefold() not in NOISE:
                require(relative in expected, "UNLISTED_KIT_FILE")
    for name in ("template", "modules", "engineering-kit"):
        info(KIT / name)
        verify(KIT / name)
    records = {}
    checked = set()
    for name in paths:
        path = KIT / name
        for part in path.parents:
            if part == KIT or part in checked:
                break
            info(part)
            checked.add(part)
        records[name] = digest(regular(path))
    return digest(encode([records, digest(manifest), str(KIT), sys.executable, sys.version]))


def cli():
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            raise ValueError("INVALID_ARGUMENTS")
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument("action", choices=("plan", "apply"))
    p.add_argument("--project", required=True)
    p.add_argument("--target")
    p.add_argument("--guard", help="Additional authorized privacy policy JSON")
    p.add_argument("--group", default="auto")
    p.add_argument("--modules", action="append", default=[])
    p.add_argument("--remove", action="append", default=[])
    p.add_argument("--source", action="append", default=[], help="Approved project-relative source")
    p.add_argument("--exclude", action="append", default=[])
    p.add_argument("--purpose", default="")
    p.add_argument("--no-overview", action="store_true", help="Skip local overview and watcher")
    p.add_argument("--no-watch", action="store_true", help="Do not start a local update process")
    p.add_argument("--no-decisions", action="store_true", help="Disable structured decision recording")
    p.add_argument("--version", help="Exact local version, or latest with --allow-network")
    p.add_argument("--allow-network", action="store_true", help="Check only the latest official release metadata")
    p.add_argument("--confirm")
    args = p.parse_args()
    flags = [x.split("=", 1)[0] for x in sys.argv[1:]]
    for option in ("--project", "--target", "--guard", "--group", "--purpose", "--confirm", "--version", "--allow-network"):
        require(flags.count(option) <= 1, "DUPLICATE_ARGUMENT")
    if args.action == "apply":
        require(re.fullmatch(r"[0-9a-f]{64}", args.confirm or ""), "CONFIRMATION_REQUIRED")
    else:
        require(args.confirm is None, "PLAN_HAS_NO_CONFIRMATION")
    return args

def names(rows):
    args = [name.strip() for row in rows for name in row.split(",")]
    require(all(MODULE.fullmatch(name) for name in args), "INVALID_MODULE")
    return args



def policies(project, target, selected_guard):
    rules = [KIT / "user-level/privacy_guard.json"]
    if selected_guard:
        policy_file = path_of(selected_guard)
        require(policy_file.suffix.lower() == ".json" and
                not policy_file.is_relative_to(project) and not policy_file.is_relative_to(target),
                "EXTERNAL_POLICY_REQUIRED")
        rules.append(policy_file)
    deny, globs, identities = [], [], []
    for path in rules:
        if path != rules[0]:
            within_scope(path, project, deny, globs)
        d, g, checksum = policy(path)
        deny.extend(d)
        globs.extend(g)
        for names, destination in ((d, deny), (g, globs)):
            for entry in names:
                if not Path(entry).is_absolute():
                    destination.append(os.path.abspath(path.parent / entry))
        identities.append([str(path), checksum])
    return deny, globs, digest(encode(identities))


def recheck(target, plan, *, kit=False):
    """Revalidate a live workspace. Never persist the contents of a guard file."""
    source = path_of(plan["project"])
    dest = path_of(target)
    require(dest == path_of(plan["target"]), "TARGET_MOVED")
    if kit:
        require(kit_fingerprint() == plan["kit_fingerprint"], "KIT_CHANGED")
    deny, globs, stamp = policies(source, dest, plan["guard"])
    require(stamp == plan["privacy_fingerprint"], "POLICY_CHANGED")
    identity = boundaries(source, dest, deny, globs, existing=True)
    item = info(dest)
    require(stat.S_ISDIR(item.st_mode) and [item.st_dev, item.st_ino] == plan["target_identity"]
            and identity == plan["project_identity"], "WORKSPACE_CHANGED")
    if str(KIT / "tools") not in sys.path:
        sys.path.insert(0, str(KIT / "tools"))
    import configure_plan as detector
    current = detector.policy_fingerprint(source, excludes=plan["options"]["excludes"],
                                         deny_paths=deny, deny_globs=globs)
    require(current == plan["policy_fingerprint"], "PROJECT_POLICY_CHANGED")
    plan.update(deny_paths=deny, deny_globs=globs)


def plan(args):
    project = path_of(args.project)
    target = path_of(args.target) if args.target else path_of(project.with_name(project.name + "-Synapse"))
    require(not target.name.startswith("-") and "{{" not in str(target), "INVALID_TARGET_NAME")
    stamp = kit_fingerprint()
    import installation_version
    installed = installation_version.choose(args.version, args.allow_network)
    deny, globs, privacy = policies(project, target, args.guard)
    identity = boundaries(project, target, deny, globs)
    require(bool(MODULE.fullmatch(args.group)), "INVALID_GROUP")
    options = dict(group=args.group, modules=names(args.modules), remove=names(args.remove),
                   sources=args.source, excludes=args.exclude, purpose=args.purpose)
    require(not set(options["modules"]).intersection(options["remove"]), "MODULE_CONFLICT")
    import configure_plan as detector
    options["watch"] = not (args.no_watch or args.no_overview)
    view = detector.discover(project, **options, deny_paths=deny, deny_globs=globs)
    options["decisions"] = not args.no_decisions
    options["overview"] = not args.no_overview
    sources = view["sources"]
    selected = view["modules"]
    questions = list(view.get("questions", []))
    if not sources and not questions:
        questions.append("请指定获准建库的项目说明或源文件。")
    if "kb" not in selected and not questions:
        questions.append("需要知识库模块，请确认是否加入 kb。")
    if not sources and "kb" in selected and questions:
        questions[0] += " 说明文件需含可核实的项目正文。"
    ready = bool(view.get("ready", True) and not questions and sources and "kb" in selected)
    if ready:
        require(len(selected) == len(set(selected)) and all(MODULE.fullmatch(k) for k in selected),
                "INVALID_SELECTION")
        require(len({row["path"].casefold() for row in sources}) == len(sources), "DUPLICATE_SOURCE")
        # Defer code evidence to the native parser. Documents can be checked now,
        # using the same bytes and extraction rule as the first import.
        needs_text = all(row["kind"] == "doc" for row in sources)
        for row in sources:
            require(row["kind"] in {"doc", "code"}, "UNKNOWN_SOURCE_TYPE")
            require(row["kind"] != "code" or "codeindex" in selected, "CODEINDEX_REQUIRED")
            data = detector.safe_read(project, row["path"], excludes=args.exclude,
                                      deny_paths=deny, deny_globs=globs, expected=row)
            require(len(data) == row["size"] and digest(data) == row["sha256"], "SOURCE_CHANGED")
            if needs_text:
                import configure_knowledge
                lines = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
                needs_text = next(configure_knowledge._documents(lines), None) is None
        if needs_text:
            ready = False
            questions.append("现有说明未提取到项目事实。请提供含用途、约束或明确决定的获准正文，再重新规划。")
    result = dict(view)
    result.update(installation_version=installed, schema=SCHEMA, status="planned" if ready else "needs_input", written=False,
                  project=str(project), target=str(target), kit_fingerprint=stamp,
                  ready=ready, questions=questions, options=options, plan_id=None,
                  overview={"enabled": options["overview"],
                            "scope": "仅使用获准的知识与代码索引，离线生成 docs/overview.html。" if options["overview"]
                            else "不生成 HTML 总览。",
                            "cost": "额外的本地处理时间和一个 HTML 文件，可用 --no-overview 关闭。"
                            if options["overview"] else "无额外开销。"},
                  next_step="先向用户解释范围、资料、依赖和写入位置，检查可用空间。明确同意后才应用。"
                  if ready else "先补齐所需信息，再重新规划。")
    result.update(guard=str(path_of(args.guard)) if args.guard else None,
                  privacy_fingerprint=privacy, project_identity=identity,
                  watch=dict(enabled=options["watch"], interval=3 if options["watch"] else None,
                             scope=view["source_scope"] if options["watch"] else {},
                             workspace=("仅核对新工程中手写条目 knowledge/entries/*.md 及对应的 "
                                        "knowledge/evidence/*.txt。"
                                        + ("同步总控显式记录的结构化决定和历史。" if options["decisions"] else "不记录新决定。"))
                                       if options["watch"] else "",
                             notice=("本机后台每 3 秒轮询，连续两次稳定后更新同一份总览。只读列出的文件与"
                                     "授权目录范围及类型内新增的直接子文件。会占用本机资源。关聊天后可能继续运行，"
                                     "进程退出或重启后需手动恢复补扫。可用 --no-watch 关闭。")
                                     if options["watch"] else "不启动自动更新进程。"),
                  decisions=dict(enabled=options["decisions"],
                                 notice=("确认后由总控仅记录本项目已明确拍板的非私密决定和明确给出的原因，"
                                         "不记对话原文，不监听全程。可说这条不记，或用 --no-decisions 关闭。")
                                         if options["decisions"] else "不启用决定记录。"))
    if ready:
        result["plan_id"] = digest(encode([result, vars_for_binding(args)]))
    result.update(deny_paths=deny, deny_globs=globs)
    return result


def vars_for_binding(args):
    return {key:value for key,value in vars(args).items() if key not in ("action", "confirm")}


def public(plan):
    result = {k:v for k,v in plan.items() if k not in {"deny_paths", "deny_globs", "guard"}}
    result["options"] = {k:v for k,v in plan["options"].items() if k not in {"purpose", "sources", "excludes"}}
    return result


def prepare_runtime(target):
    # Do not pass through module-library overrides, Git identity, credentials
    # or inherited tool paths. Children run with the same interpreter.
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT")
           if key in os.environ}
    path = str(Path(sys.executable).parent)
    if "SystemRoot" in env:
        path += os.pathsep + str(Path(env["SystemRoot"]) / "System32")
    env.update(PATH=path, HOME=str(target), USERPROFILE=str(target),
               TMP=str(target), TEMP=str(target), TMPDIR=str(target),
               APPDATA=str(target), LOCALAPPDATA=str(target), XDG_CONFIG_HOME=str(target),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CEILING_DIRECTORIES=str(target.parent), GIT_ALLOW_PROTOCOL="",
               GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1")
    os.environ.clear()
    os.environ.update(env)
    os.chdir(target)


def scaffold(target, data):
    # Use explicit resolved modules, so a removed default cannot be re-added by a preset.
    # Transfer only the closed version record. Never repeat a network query in the child.
    launcher = ("import json,runpy,sys; sys.argv=sys.argv[1:]; "
                "sys.exit(runpy.run_path(sys.argv[0])['main'](selection=json.load(sys.stdin)))")
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", "-c", launcher, str(KIT / "tools/scaffold.py"),
           "--name", target.name, "--path", str(target), "--slug", "project-"+data["plan_id"][:12],
           "--group", "none", "--modules", ",".join(data["modules"]), "--no-git"]
    p = subprocess.run(cmd, cwd=target, input=encode(data["installation_version"]),
                       capture_output=True, timeout=600,
                       creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
    require(p.returncode == 0, "SCAFFOLD_FAILED")
    receipt = json.loads(p.stdout.decode("utf-8-sig"))
    require(json.loads(regular(target / "ops/synapse-version.json")) == data["installation_version"] and
            regular(target / "ops/release_check.py") == regular(KIT / "tools/release_check.py"),
            "VERSION_READBACK_FAILED")
    require(not receipt.get("unfilled_placeholders") and not receipt.get("kept_existing"),
            "SCAFFOLD_INCOMPLETE")
    config = json.loads(regular(target / "project.json").decode("utf-8-sig"))
    require(Path(config["root"]) == target and (target / config["template_root"]).resolve() == KIT,
            "INVALID_PROJECT_BINDING")
    require(set(config.get("modules", {})) == set(data["modules"]), "MODULE_SET_MISMATCH")
    require(info(target / ".git", True) is None and (target / "AGENTS.md").is_file(),
            "INVALID_WORKSPACE")


def error_code(exc):
    text = str(exc)
    return text if isinstance(exc, ValueError) and re.fullmatch("[A-Z][A-Z0-9_]{1,63}", text) else "CHECK_FAILED"


def apply(data):
    target = Path(data["target"])
    require(info(target, True) is None, "TARGET_EXISTS")
    target.mkdir(exist_ok=False)
    stage = "scaffold"
    try:
        item = info(target)
        data["target_identity"] = [item.st_dev, item.st_ino]
        prepare_runtime(target)
        scaffold(target, data)
        stage = "knowledge"
        import configure_knowledge
        kb = configure_knowledge.build(target, data)
        require(kb.get("ok") is True and kb.get("entries", 0) > 0, "KNOWLEDGE_INCOMPLETE")
        require(set(kb.get("verified", [])) >= {"validate", "build", "query", "show"},
                "KNOWLEDGE_UNVERIFIED")
        stage = "decisions"
        import configure_decisions
        decisions = configure_decisions.install(target, data)
        require(decisions.get("ok") is True and decisions.get("enabled") is data["options"]["decisions"],
                "DECISIONS_SETUP_FAILED")
        stage = "overview"
        overview = {"enabled": False}
        if data["options"]["overview"]:
            import configure_overview
            row = configure_overview.write(target, data, kb)
            html = target / "docs/overview.html"
            require(row.get("ok") is True and html.resolve() == html and html.is_file()
                    and html.stat().st_size > 0, "OVERVIEW_FAILED")
            overview = dict(enabled=True, ok=True, path=str(html),
                            link="[打开项目总览](<"+html.as_uri()+">)")
        kb.pop("_overview", None)
        stage = "guide"
        import configure_guide
        guide = configure_guide.write(target, data, kb)
        book = target / "docs/START-HERE.md"
        require(guide.get("ok") is True and book.resolve() == book and book.is_file()
                and book.stat().st_size > 0, "GUIDE_FAILED")
        stage = "verify"
        require((target / "docs/overview.html").is_file() == overview["enabled"],
                "OVERVIEW_SCOPE_MISMATCH")
        require(info(target / ".git", True) is None, "UNEXPECTED_GIT")
        require("START-HERE.md" in regular(target / "AGENTS.md").decode("utf-8-sig"),
                "GUIDE_LINK_MISSING")
        evidence = {k: kb[k] for k in ("entries", "sources", "decisions", "id", "path",
                                       "line", "verified", "gaps") if k in kb}
        evidence["code"] = {k:v for k,v in kb.get("code", {}).items()
                            if k in ("status", "files", "symbols", "index")}
        recheck(target, data, kit=True)
        stage = "watch"
        watch = {"enabled": False}
        if data["options"]["watch"]:
            import configure_watch
            worker = configure_watch.install(target, data, kb)
            require(worker.get("ok") is True and worker.get("enabled") is True, "WATCH_START_FAILED")
            watch = {k:worker[k] for k in ("ok", "enabled", "status", "interval") if k in worker}
        return 0, dict(schema=SCHEMA, status="configured", watch=watch,
                       installation_version=data["installation_version"],
                       decisions={"enabled": data["options"]["decisions"]}, written=True, plan_id=data["plan_id"],
                       project=data["project"], target=str(target), modules=data["modules"],
                       knowledge=evidence, guide=dict(ok=True, path=str(book),
                           link="[打开使用说明](<"+book.as_uri()+">)"), overview=overview,
                       next_step="打开新项目读 docs/START-HERE.md。可以说“请做这个项目的总控，告诉我可以先做什么”。原项目保持只读。")
    except (Exception, SystemExit) as exc:
        return 1, dict(schema=SCHEMA, status="incomplete", written=True, target=str(target),
                       stage=stage, error=error_code(exc),
                       next_step="保留现场，检查未完成阶段。不要覆盖已有目录，另选新目录重新规划。")


def run():
    args = cli()
    data = plan(args)
    if args.action == "plan":
        return (0 if data["ready"] else 2), public(data)
    require(data["ready"] and data["plan_id"] == args.confirm, "PLAN_CHANGED_OR_NOT_CONFIRMED")
    return apply(data)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(KIT / "tools"))
    try:
        require(sys.flags.isolated, "USE_ISOLATED_PYTHON")
        if any(x in ("-h", "--help") for x in sys.argv[1:]):
            cli()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc, result = run()
    except Exception as exc:
        rc, result = 2, dict(schema=SCHEMA, status="refused", written=False,
                             error=error_code(exc), next_step="检查许可、路径、授权和方案是否仍然有效，重新规划。")
        if result["error"] in {"RELEASE_NETWORK_PERMISSION_REQUIRED", "LATEST_RELEASE_UNVERIFIED",
                              "LATEST_VERSION_MISMATCH", "REQUESTED_VERSION_MISMATCH", "NETWORK_ONLY_FOR_LATEST"}:
            result["next_step"] = "核对版本。仅在获准时使用 --version latest --allow-network 查询正式发布信息。离线请明确选择本地套件并重新规划。"
        if result["error"] == "SOURCE_UNAVAILABLE":
            result["next_step"] = "请核对可读范围，指定获准且含可核实正文的说明文件或可读源码，再重新规划。"
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    raise SystemExit(rc)
