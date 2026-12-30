"""Export reviewed agent materials into an explicitly selected project.

This is a local material copier, not a runtime/host installer. Existing legacy
host installations are refused, never migrated. Nothing defaults to a home path.
"""
import argparse
import json
from pathlib import Path
import sys

KIT = Path(__file__).resolve().parent
SCHEMA = "synapse-agent-kit/1"

def version():
    return (KIT / "VERSION").read_text("utf-8").strip()

def render(text, kit_home, privacy):
    return text.replace("{{KIT_HOME}}", str(kit_home)).replace("{{PRIVACY_CONFIG}}", str(privacy))

def check_project(root):
    root = Path(root).absolute()
    if root.is_symlink() or root.resolve() != root or not root.is_dir():
        raise ValueError("explicit existing local project directory required")
    if root == Path.home():
        raise ValueError("global user directory is not an export target")
    names = {p.name for p in root.iterdir()}
    if names - {".synapse"}:
        raise ValueError("NEW_EMPTY_TARGET_REQUIRED: unknown existing entries are not read or migrated")
    folder = root / ".synapse"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError("neutral material directory is not a regular directory")
    return root

def plan(project_root, target="host", kit_home=None, privacy=None):
    root = check_project(project_root)
    if target not in ("host", "codex", "dsh", "all"):
        raise ValueError("unsupported material target")
    kit_home = KIT if kit_home is None else kit_home
    privacy = KIT.parent / "privacy_guard.json" if privacy is None else privacy
    material = json.loads((KIT / "materials/manifest.json").read_text("utf-8"))
    if material.get("schema") != "synapse-material-catalog/1":
        raise ValueError("unknown material catalogue")
    rows = []
    selected = {"host", "codex", "dsh"} if target == "all" else {target}
    for item in material["materials"]:
        if item["target"] not in selected:
            continue
        rel = item["path"]
        src = KIT / rel
        if not src.resolve().is_relative_to(KIT.resolve()) or not src.is_file() or src.is_symlink():
            raise ValueError("invalid material source")
        dst = root / ".synapse" / "agent-kit" / rel
        if not dst.resolve().is_relative_to(root / ".synapse"):
            raise ValueError("invalid material destination")
        # Reject a link anywhere in the existing destination ancestry.
        for part in (dst, *dst.parents):
            if part == root:
                break
            if part.is_symlink():
                raise ValueError("linked material destination refused")
        new = render(src.read_text("utf-8"), kit_home, privacy)
        old = dst.read_text("utf-8") if dst.is_file() else None
        if dst.exists() and not dst.is_file():
            raise ValueError("material destination is not a regular file")
        rows.append({"path": dst, "text": new, "state": "absent" if old is None else "same" if old == new else "different"})
    for name in ("LICENSE", "docs/LICENSE.zh-CN.md", "docs/THIRD-PARTY.md"):
        src = KIT.parents[1] / name
        if src.is_symlink() or src.resolve() != src or not src.is_file():
            raise ValueError("distribution license material unavailable")
        dst = root / ".synapse" / "agent-kit" / "licenses" / "synapse" / name
        for part in (dst, *dst.parents):
            if part == root:
                break
            if part.is_symlink() or part.resolve() != part:
                raise ValueError("linked license destination refused")
            if part != dst and part.exists() and not part.is_dir():
                raise ValueError("license destination parent is not a directory")
        if dst.exists() and not dst.is_file():
            raise ValueError("license destination is not a regular file")
        new = src.read_bytes()
        if not new.strip():
            raise ValueError("empty distribution license material")
        old = dst.read_bytes() if dst.is_file() else None
        rows.append({"path": dst, "bytes": new, "kind": "license", "state": "absent" if old is None else "same" if old == new else "different"})
    allowed = {r["path"].relative_to(root / ".synapse").as_posix() for r in rows}
    allowed.add("agent-kit/manifest.json")
    directories = {str(parent).replace(chr(92), "/") for rel in allowed for parent in Path(rel).parents if str(parent) != "."}
    if (root / ".synapse").exists():
        for path in (root / ".synapse").rglob("*"):
            rel = path.relative_to(root / ".synapse").as_posix()
            if path.is_symlink() or (path.is_file() and rel not in allowed) or (path.is_dir() and rel not in directories):
                raise ValueError("unknown existing material path refused")
    manifest = root / ".synapse" / "agent-kit" / "manifest.json"
    text = json.dumps({"schema": SCHEMA, "version": version(), "target": target,
                       "materials": [r["path"].relative_to(root).as_posix() for r in rows if r.get("kind") != "license"],
                       "licenses": [r["path"].relative_to(root).as_posix() for r in rows if r.get("kind") == "license"],
                       "automatic_host_binding": False}, ensure_ascii=False, indent=2) + "\n"
    for part in (manifest, *manifest.parents):
        if part == root:
            break
        if part.is_symlink():
            raise ValueError("linked manifest destination refused")
    old = manifest.read_text("utf-8") if manifest.is_file() else None
    if manifest.exists() and not manifest.is_file():
        raise ValueError("manifest destination is not a regular file")
    rows.append({"path": manifest, "text": text, "state": "absent" if old is None else "same" if old == text else "different"})
    return rows

def apply(rows, dry=False):
    # Complete preflight before writing any new material. No overwrite, backup,
    # migration, global settings update or host startup is performed.
    if any(r["state"] == "different" for r in rows):
        return 2
    if not dry:
        for row in rows:
            if row["state"] == "absent":
                row["path"].parent.mkdir(parents=True, exist_ok=True)
                if "bytes" in row:
                    with row["path"].open("xb") as stream:
                        stream.write(row["bytes"])
                else:
                    with row["path"].open("x", encoding="utf-8", newline="\n") as stream:
                        stream.write(row["text"])
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(description="Explicit project-local material export; no global host installation")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--target", choices=("host", "codex", "dsh", "all"), default="host")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--kit-home")
    parser.add_argument("--privacy-config")
    args = parser.parse_args(argv)
    try:
        rows = plan(args.project_root, args.target, args.kit_home, args.privacy_config)
        report = {"schema": SCHEMA, "mode": "check" if args.check else "plan" if args.dry_run else "export",
                  "items": [{"path": str(r["path"]), "state": r["state"]} for r in rows],
                  "automatic_host_binding": False, "global_install": False}
        if args.check:
            states = {r["state"] for r in rows}
            if "different" in states:
                code, report["check"] = 2, "different"
            elif "absent" in states:
                code, report["check"] = 1, "missing"
            else:
                code, report["check"] = 0, "match"
        else:
            code = apply(rows, args.dry_run)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return code
    except (ValueError, OSError, KeyError, TypeError):
        print(json.dumps({"error": "material export refused; check explicit project and existing installation", "global_install": False}))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
