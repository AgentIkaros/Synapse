"""Versioned neutral entry activation. All operations are local and explicit.

Default enable/rollback calls only plan. Pass --apply PLAN_KEY to apply that
same current plan. No legacy restore format or automatic host import exists.
The snapshot covers entry bindings, not a duplicate of the kit's data files.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat

VERSION = "0.4.5"
HERE = Path(__file__).resolve().parent
STATE = ".synapse/native-kit/state.json"
WRAPPER_PATH = "ops/native_kit.py"
RUNNER_PATH = ".synapse/native-kit/0.4.5/run.py"
SNAPSHOTS = ".synapse/native-kit/0.4.5/snapshots"
LEGAL_SOURCES = ("LICENSE", "docs/LICENSE.zh-CN.md", "docs/THIRD-PARTY.md")
LEGAL = tuple("licenses/synapse/" + name for name in LEGAL_SOURCES)
MANAGED = {STATE, WRAPPER_PATH, RUNNER_PATH, *LEGAL}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def local(path):
    path = Path(path).absolute()
    need(not str(path).startswith(("//", "\\\\")), "LOCAL_ROOT_REQUIRED")
    for part in (path, *path.parents):
        need(not part.is_symlink(), "LINKED_PATH_REFUSED")
        if part.exists():
            need(not (getattr(part.stat(follow_symlinks=False), "st_file_attributes", 0) &
                      getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)), "LINKED_PATH_REFUSED")
    return path


def target(root, relative):
    path = local(root / relative)
    need(path.is_relative_to(root), "TARGET_OUTSIDE_ROOT")
    return path


def existing(path):
    path = local(path)
    if not path.exists():
        return None
    need(path.is_file(), "FILE_TARGET_REQUIRED")
    return path.read_bytes()


def validate_host(data, root, kind, allow_template_placeholder):
    keys = {'schema', 'project_root', 'automatic_host_binding', 'documents', 'events'}
    need(isinstance(data, dict) and set(data) == keys and data['schema'] == 'synapse-host-config/1'
         and data['automatic_host_binding'] is False, 'NEUTRAL_HOST_SCHEMA_REQUIRED')
    declared = data['project_root']
    need(isinstance(declared, str) and declared.strip() == declared and declared, 'HOST_PROJECT_ROOT_REQUIRED')
    unresolved = declared == '{{PROJECT_ROOT_FWD}}'
    if unresolved:
        need(kind == 'template' and allow_template_placeholder, 'TEMPLATE_PLAN_ONLY')
    else:
        need(Path(declared).is_absolute() and Path(declared).absolute() == root, 'HOST_PROJECT_ROOT_MISMATCH')
    documents = data['documents']
    need(isinstance(documents, list) and all(isinstance(x, str) and x.strip() == x and x
         and x.lower().endswith('.md') and not any(c in x for c in ('/', '\\', ':', '\0', '\n', '\r'))
         and x not in ('.', '..') for x in documents) and len(documents) == len(set(documents)), 'INVALID_HOST_DOCUMENTS')
    events = data['events']
    allowed = {'tool.before', 'tool.after', 'user.prompt', 'session.start', 'session.compact', 'agent.start'}
    need(isinstance(events, dict) and set(events) <= allowed, 'INVALID_HOST_EVENTS')
    for event, rows in events.items():
        need(isinstance(rows, list), 'INVALID_HOST_EVENT_ROWS')
        ids = set()
        for row in rows:
            required = {'id', 'handler', 'args', 'timeout_s'}
            need(isinstance(row, dict) and required <= set(row) <= required | {'matcher'}, 'INVALID_HOST_HANDLER')
            identity, handler = row['id'], row['handler']
            need(isinstance(identity, str) and identity.strip() == identity and identity and identity not in ids, 'INVALID_HOST_HANDLER_ID')
            ids.add(identity)
            need(isinstance(handler, str) and handler.strip() == handler and handler
                 and not any(c in handler for c in (':', '\0', '\n', '\r')) and not handler.startswith(('/', '\\'))
                 and '..' not in handler.replace('\\', '/').split('/') and handler not in ('.', '..'), 'INVALID_HOST_HANDLER_PATH')
            need(isinstance(row['args'], list) and all(isinstance(x, str) for x in row['args']), 'INVALID_HOST_HANDLER_ARGS')
            if 'matcher' in row:
                need(isinstance(row['matcher'], list) and all(isinstance(x, str) for x in row['matcher']), 'INVALID_HOST_MATCHER')
            timeout = row['timeout_s']
            need(type(timeout) in (int, float) and 0 < timeout < float('inf'), 'INVALID_HOST_TIMEOUT')
    return unresolved


def host(root, allow_template_placeholder=True):
    root = local(root)
    need(root.is_dir() and local(root / 'project.json').is_file(), 'PROJECT_ROOT_REQUIRED')
    for relative, kind in (('.synapse/host.json', 'project'), ('template/.synapse/host.json', 'template')):
        raw = existing(target(root, relative))
        if raw is None:
            continue
        data = json.loads(raw.decode('utf-8-sig'), parse_constant=lambda _: (_ for _ in ()).throw(ValueError('INVALID_HOST_NUMBER')))
        unresolved = validate_host(data, root, kind, allow_template_placeholder)
        return root, relative, kind, digest(raw), unresolved
    raise ValueError('NEUTRAL_HOST_MANIFEST_REQUIRED: automatic migration is unavailable')


WRAPPER = r"""# Project-owned neutral kit entry. It is active only with a matching state.
import hashlib,json,runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
state=json.loads((ROOT/'.synapse/native-kit/state.json').read_text('utf-8'))
if state.get('schema')!='synapse-native-state/1' or not state.get('enabled') or state.get('version')!='0.4.5':
    raise SystemExit('NATIVE_KIT_INACTIVE')
runner=ROOT/'.synapse/native-kit/0.4.5/run.py'
if runner.is_symlink() or hashlib.sha256(runner.read_bytes()).hexdigest()!=state.get('runner_sha256'):
    raise SystemExit('NATIVE_KIT_ENTRY_CHANGED')
runpy.run_path(str(runner),run_name='__main__')
"""


def runner(binding):
    return ("BINDING=" + repr(binding) + "\n" + r"""import hashlib,json,runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
host=ROOT/BINDING['host_manifest']
if host.is_symlink() or json.loads(host.read_text('utf-8-sig')).get('schema')!='synapse-host-config/1':
    raise SystemExit('NEUTRAL_HOST_SCHEMA_REQUIRED')
entry=(ROOT/BINDING['entry']).absolute()
if any(p.is_symlink() for p in (entry,*entry.parents)) or not entry.is_file():
    raise SystemExit('NATIVE_SOURCE_UNAVAILABLE')
if hashlib.sha256(entry.read_bytes()).hexdigest()!=BINDING['entry_sha256']:
    raise SystemExit('NATIVE_SOURCE_CHANGED_REPLAN_REQUIRED')
runpy.run_path(str(entry),run_name='__main__')
""").encode()


def load_state(root):
    raw = existing(target(root, STATE))
    if raw is None:
        return None
    state = json.loads(raw.decode("utf-8"))
    need(isinstance(state, dict) and state.get("schema") == "synapse-native-state/1"
         and state.get("enabled") is True and state.get("version") == VERSION
         and re.fullmatch(r"[0-9]{6}", str(state.get("snapshot", ""))), "UNRECOGNIZED_NATIVE_STATE")
    snapshot = target(root, SNAPSHOTS + "/" + state["snapshot"] + "/manifest.json")
    snapshot_raw = existing(snapshot)
    need(snapshot_raw is not None, "SNAPSHOT_REQUIRED")
    record = json.loads(snapshot_raw.decode("utf-8"))
    need(isinstance(record, dict) and record.get("schema") == "synapse-native-snapshot/1" and record.get("version") == VERSION, "SNAPSHOT_REQUIRED")
    expected = record.get("installed")
    if isinstance(expected, dict) and "LICENSE" in expected:
        raise ValueError("LEGACY_RIGHTS_LAYOUT: unchanged; use the matching original release to manage this activation")
    need(isinstance(expected, dict) and {STATE, WRAPPER_PATH, RUNNER_PATH} <= set(expected) <= MANAGED, "INVALID_SNAPSHOT_SCOPE")
    for relative, sha in expected.items():
        raw = existing(target(root, relative))
        need(raw is not None and digest(raw) == sha, "INSTALLED_FILE_CONFLICT:" + relative)
    return state, record


def finalize(plan):
    plan["plan_key"] = digest(encode(plan))
    plan["written"] = False
    return plan


def prepare(root, action):
    root, manifest, kind, host_sha, unresolved = host(root, allow_template_placeholder=action != "status")
    active = load_state(root)
    if action == "status":
        return {"version": VERSION, "state": "enabled" if active else "inactive", "kind": kind,
                "written": False, "automatic_migration": False}, None
    canonical = "rollback" if action in ("rollback", "neutral-rollback") else "enable"
    plan = {"schema": "synapse-native-plan/1", "action": canonical, "version": VERSION,
            "root": str(root), "kind": kind, "host_manifest": manifest, "host_sha256": host_sha,
            "snapshot_scope": "versioned-entry-bindings", "automatic_migration": False, "apply_ready": not unresolved}
    if canonical == "rollback":
        if not active:
            plan.update(noop=True, reason="already-inactive", changes=[])
            return finalize(plan), None
        state, record = active
        created = record.get("created")
        need(isinstance(created, list) and set(created) <= MANAGED
             and STATE in created and WRAPPER_PATH in created, "INVALID_SNAPSHOT_SCOPE")
        plan.update(noop=False, snapshot=state["snapshot"],
                    changes=[{"path": rel, "before": record["installed"][rel], "after": None}
                             for rel in [STATE, WRAPPER_PATH, RUNNER_PATH, *LEGAL] if rel in created])
        return finalize(plan), {"root": root, "remove": list(created), "record": record}
    if active:
        plan.update(noop=True, reason="already-enabled", changes=[])
        return finalize(plan), None
    need(existing(target(root, WRAPPER_PATH)) is None, "ENTRY_TARGET_CONFLICT")
    entry = local(HERE / "kit/kit.py")
    entry_raw = existing(entry)
    need(entry_raw is not None, "NATIVE_SOURCE_UNAVAILABLE")
    try:
        entry_name = Path(os.path.relpath(entry, root)).as_posix()
    except ValueError:
        entry_name = entry.as_posix()
    binding = {"schema": "synapse-kit-binding/1", "version": VERSION,
               "entry": entry_name,
               "entry_sha256": digest(entry_raw), "host_manifest": manifest}
    run = runner(binding)
    prior_runner = existing(target(root, RUNNER_PATH))
    need(prior_runner is None or prior_runner == run, "VERSION_TARGET_CONFLICT")
    base = target(root, SNAPSHOTS)
    index = 1
    while target(root, SNAPSHOTS + "/" + f"{index:06d}").exists():
        index += 1
    snapshot_id = f"{index:06d}"
    state = {"schema": "synapse-native-state/1", "version": VERSION, "enabled": True,
             "snapshot": snapshot_id, "runner_sha256": digest(run), "host_manifest": manifest,
             "source_entry_sha256": binding["entry_sha256"]}
    payload = {WRAPPER_PATH: WRAPPER.encode(), RUNNER_PATH: run}
    existing_legal = set()
    for source, relative in zip(LEGAL_SOURCES, LEGAL):
        legal_raw = existing(local(HERE.parents[1] / source))
        need(legal_raw and legal_raw.strip(), "SOURCE_LICENSE_REQUIRED:" + source)
        for parent in target(root, relative).parents:
            if parent == root:
                break
            need(not parent.exists() or parent.is_dir(), "LICENSE_TARGET_CONFLICT:" + relative)
        prior = existing(target(root, relative))
        need(prior is None or prior == legal_raw, "LICENSE_TARGET_CONFLICT:" + relative)
        payload[relative] = legal_raw
        if prior is not None:
            existing_legal.add(relative)
    payload[STATE] = encode(state)
    created = [rel for rel in payload if rel not in existing_legal and (rel != RUNNER_PATH or prior_runner is None)]
    record = {"schema": "synapse-native-snapshot/1", "version": VERSION,
              "prior_state": "inactive", "created": created,
              "installed": {rel: digest(raw) for rel, raw in payload.items()},
              "binding": binding}
    plan.update(noop=False, snapshot=snapshot_id,
                changes=[{"path": rel, "before": None, "after": digest(payload[rel])} for rel in created])
    return finalize(plan), {"root": root, "payload": payload, "created": created, "record": record}


def create(path, raw):
    path = local(path)
    for part in reversed(path.parent.parents):
        local(part)
    path.parent.mkdir(parents=True, exist_ok=True)
    local(path.parent)
    with path.open("xb") as stream:
        stream.write(raw)
    need(existing(path) == raw, "WRITE_READBACK_FAILED")


def install(root, action, apply=None):
    need(action in ("plan", "status", "enable", "rollback", "neutral-enable", "neutral-rollback"), "UNKNOWN_ACTION")
    plan, work = prepare(root, action)
    if action == "status":
        need(apply is None, "STATUS_IS_READONLY")
        return plan
    if apply is None or plan.get("noop"):
        return plan
    need(action != "plan" and apply == plan["plan_key"], "PLAN_KEY_REQUIRED")
    need(plan["apply_ready"], "TEMPLATE_PLAN_ONLY: actual absolute project_root required")
    # Reconcile immediately before touching the target. Mismatch never writes.
    fresh, work = prepare(root, action)
    need(fresh["plan_key"] == apply, "PLAN_CHANGED_REVIEW_AGAIN")
    root = work["root"]
    if plan["action"] == "enable":
        snapshot = target(root, SNAPSHOTS + "/" + plan["snapshot"] + "/manifest.json")
        need(not snapshot.parent.exists(), "SNAPSHOT_TARGET_CONFLICT")
        create(snapshot, encode(work["record"]))
        created = []
        try:
            for rel in work["created"]:
                file = target(root, rel)
                need(existing(file) is None, "TARGET_CONCURRENT_CHANGE")
                create(file, work["payload"][rel])
                created.append(rel)
        except Exception:
            # Only our own just-created, still-identical files may be removed.
            for rel in reversed(created):
                file = target(root, rel)
                if existing(file) == work["payload"][rel]:
                    file.unlink()
            raise
    else:
        # State first: a conflict later cannot leave the project entry active.
        for rel in (STATE, WRAPPER_PATH, RUNNER_PATH, *LEGAL):
            if rel in work["remove"]:
                file = target(root, rel)
                raw = existing(file)
                need(raw is not None and digest(raw) == work["record"]["installed"][rel], "ROLLBACK_FILE_CONFLICT")
                file.unlink()
    return {"version": VERSION, "action": plan["action"], "state": "enabled" if plan["action"] == "enable" else "inactive",
            "snapshot": plan["snapshot"], "written": True, "plan_key": apply,
            "automatic_migration": False, "snapshot_retained": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Plan or explicitly apply versioned neutral kit activation")
    parser.add_argument("action", choices=("plan", "status", "enable", "rollback", "neutral-enable", "neutral-rollback"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--apply", metavar="PLAN_KEY", help="Apply a previously reviewed, unchanged plan")
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.root, args.action, args.apply), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(2, str(exc) + "\n")
