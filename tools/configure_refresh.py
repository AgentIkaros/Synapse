"""Refresh an approved, local overview. Called only under configure_watch's writer lock.

The original plan binds permissions. Snapshots contain metadata and digests, not
text. Source code is read as data only. Native index and overview writers are
responsible for validating their output before replacing each generated file.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata

TOOLS = str(Path(__file__).resolve().parent)
if sys.path[0:1] != [TOOLS]:
    sys.path.insert(0, TOOLS)
import configure_plan as scope

CODE = 'knowledge/generated/code-index.json'
LIMIT = 16 * 1024 * 1024
MANAGED = re.compile(r'knowledge/(?:entries/source-[a-f0-9]{16}-[0-9]{3,6}\.md|evidence/source-[a-f0-9]{16}-[0-9]{3,6}\.txt)')


def _require(value, reason='REFRESH_UNSAFE_WORKSPACE'):
    if not value:
        raise ValueError(reason)


def _plain(path, directory=False):
    info = path.lstat()
    _require(not getattr(info, 'st_file_attributes', 0) & (0x400 | 0x1000 | 0x40000 | 0x400000))
    if directory:
        _require(stat.S_ISDIR(info.st_mode))
    else:
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT)
    return info


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _file(path, prior=None, *, body=False):
    info = _plain(path)
    stamp = list(scope._stamp(info))
    if not body and prior and stamp == prior['stamp']:
        return prior
    with path.open('rb') as stream:
        _require(list(scope._stamp(os.fstat(stream.fileno()))) == stamp)
        blob = stream.read(info.st_size + 1)
    _require(len(blob) == info.st_size and list(scope._stamp(_plain(path))) == stamp,
             'REFRESH_FILE_CHANGED')
    row = dict(stamp=stamp, sha256=_sha(blob))
    return (row, blob) if body else row


def _controls(target, previous, *, verify=False):
    """Pin the generated workspace configuration and all imported tools."""
    for folder in ('knowledge', 'knowledge/tools', 'knowledge/generated', 'knowledge/evidence',
                   '.synapse', '.synapse/hooks', 'docs'):
        _plain(target / folder, True)
    files = ['project.json', 'knowledge/kb-config.json', '.synapse/hooks/guard.py']
    for path in (target / 'knowledge/tools').iterdir():
        if path.name in ('__pycache__', 'vendor'):
            _plain(path, True)
            continue
        _require(path.suffix == '.py' and not scope.BLOCKED.search(path.name)
                 or path.name in ('cloudsafe_off.py', 'filelock.py', '.gitkeep', 'viewer.html'),
                 'REFRESH_UNKNOWN_TOOL')
        files.append(path.relative_to(target).as_posix())
    old = previous.get('controls', {})
    if old:
        _require(set(old) == set(files), 'REFRESH_TOOL_CHANGED')
    rows = {name: _file(target / name, None if verify else old.get(name)) for name in files}
    if old:
        _require(_hashes(rows) == _hashes(old), 'REFRESH_CONFIGURATION_CHANGED')
    return rows


def _hashes(rows):
    return {key: row['sha256'] for key, row in rows.items()}


def _walk(base, depth=0):
    """Only workspace KB directories. Reject unsafe children before descent."""
    _require(depth <= 4, 'REFRESH_LOCAL_LIMIT')
    _plain(base, True)
    with os.scandir(base) as files:
        for i, part in enumerate(files):
            _require(i < 1024, 'REFRESH_LOCAL_LIMIT')
            path = base / part.name
            if part.is_dir(follow_symlinks=False):
                _require(not part.name.startswith(('.', '_')) and not scope.BLOCKED.search(part.name))
                yield from _walk(path, depth + 1)
            else:
                _plain(path)
                yield path


def _eligible(target, name, *, evidence=False):
    parts = scope._parts(name)
    label = re.fullmatch(r'knowledge/decisions/\d{4}/\d{2}/d-\d{8}-\d{6}-([a-z0-9-]+)\.md', name)
    _require(name == '/'.join(parts), 'REFRESH_LOCAL_SOURCE_DENIED')
    if label:
        # Use the same topic restrictions as the decision writer. A topic
        # such as data-format or cache-strategy does not refer to a data file.
        _require(not re.search('private|secret|credential|session|persona|passwd|password|token|transcript',
                               label[1]), 'REFRESH_LOCAL_SOURCE_DENIED')
        parts.pop()
    _require(not any(scope.BLOCKED.search(p) or p.startswith('_') for p in parts),
             'REFRESH_LOCAL_SOURCE_DENIED')
    if evidence:
        _require(len(parts) == 3 and parts[:2] == ['knowledge', 'evidence'] and
                 name.endswith('.txt'), 'REFRESH_EXTERNAL_REFERENCE')
    info = _plain(target / name)
    scope._plain(info, False)


def _local(target, previous, managed, *, extract=False, strict=False, decisions=True):
    """Only user KB records and their explicitly local plain text evidence."""
    files, views, refs = {}, [], set()
    old = previous.get('local', {})
    for folder in ('entries', 'decisions', 'agi-decisions'):
        for path in _walk(target / 'knowledge' / folder):
            name = path.relative_to(target).as_posix()
            if not strict and (name in managed or MANAGED.fullmatch(name)):
                # Reconcile will only accept existing files that exactly match
                # previously attested or freshly generated bytes.
                continue
            if folder == 'decisions':
                _require(path.name != 'modules.json', 'REFRESH_UNSUPPORTED_VIEW')
                if path.name in ('CURRENT.md', 'README.md', 'INDEX.md', 'MIGRATION.md'):
                    continue
            topic_file = name == 'knowledge/decisions/topics.json'
            if not topic_file and path.suffix.lower() != '.md':
                continue
            _require(folder != 'agi-decisions' and (folder != 'decisions' or decisions),
                     'REFRESH_UNRECOGNIZED_ENTRY')
            _eligible(target, name)
            _require(len(files) < (640 if strict else 256), 'REFRESH_LOCAL_LIMIT')
            prior = old.get(name)
            if not extract and prior and list(scope._stamp(path.lstat())) == prior['stamp']:
                files[name] = prior
                refs.update(prior['refs'])
                continue
            row, blob = _file(path, body=True)
            text = blob.decode('utf-8-sig').replace('\r\n', '\n')
            _require(not scope.RISK.search(unicodedata.normalize('NFKC', text)),
                     'REFRESH_LOCAL_REVIEW_REQUIRED')
            row['refs'] = []
            files[name] = row
            if topic_file:
                _require(isinstance(json.loads(text), dict))
                continue
            _require(text.startswith('---\n') and '\n---\n' in text[4:], 'REFRESH_INVALID_ENTRY')
            head, body = text[4:].split('\n---\n', 1)
            data = json.loads(head, object_pairs_hook=scope._unique)
            _require(isinstance(data, dict) and not any(data.get(k) for k in
                     ('inputs', 'code_refs', 'user_quote', 'local_ref', 'record_path', 'entry_path')),
                     'REFRESH_LOCAL_REVIEW_REQUIRED')
            decision = folder == 'decisions'
            if decision:
                _require(data.get('authority') == 'coordinator' and
                         data.get('relayed_by') == 'synapse-project' and not data.get('sources'),
                         'REFRESH_DECISION_REVIEW_REQUIRED')
            for ref in data.get('sources', []):
                rel = ref['path']
                _eligible(target, rel, evidence=True)
                refs.add(rel)
                row['refs'].append(rel)
            if extract:
                views.append(dict(id=data['id'], title=data['title'], path=name, status=data['status'],
                                  kind='decision' if decision else 'entry',
                                  quote=data.get('statement') if decision else body.strip()[:240],
                                  summary=data.get('summary', ''),
                                  scope=(data.get('scope') or [''])[0] if decision else '',
                                  topic=data.get('topic', '') if decision else '',
                                  withdrawal_reason=(data.get('withdrawn') or {}).get('reason', '') if decision else '',
                                  basis=data.get('basis') if decision else '、'.join(row['refs']),
                                  supersedes=data.get('supersedes') or [],
                                  superseded_by=data.get('superseded_by') or []))
    for name in sorted(refs - managed.keys()):
        _eligible(target, name, evidence=True)
        row = _file(target / name, old.get(name))
        if extract or row != old.get(name):
            row, blob = _file(target / name, body=True)
            _require(not scope.RISK.search(unicodedata.normalize('NFKC', blob.decode('utf-8-sig'))),
                     'REFRESH_LOCAL_REVIEW_REQUIRED')
        files[name] = row
    _require(sum(row['stamp'][2] for row in files.values()) <= (16 if strict else 4) * 1024 * 1024,
             'REFRESH_LOCAL_LIMIT')
    return files, sorted(views, key=lambda row: row['id'])


def _sources(plan, previous):
    project = Path(plan['project'])
    limits = dict(excludes=plan['options']['excludes'], deny_paths=plan['deny_paths'],
                  deny_globs=plan['deny_globs'])
    meta = scope.watch_candidates(project, source_scope=plan['source_scope'], **limits)
    prior = {s['path']: s for s in previous.get('sources', [])}
    stamps, records = {}, []
    for item in meta:
        name = item['path']
        stamp = stamps[name] = item['stamp']
        if name in prior and previous['stamps'].get(name) == stamp:
            records.append(prior[name])
            continue
        raw = scope.safe_read(project, name, **limits)
        _require(len(raw) == item['size'], 'REFRESH_FILE_CHANGED')
        records.append(dict(path=name, size=len(raw), kind=item['kind'], sha256=_sha(raw)))
    return records, stamps


def snapshot(target: Path, plan: dict, previous=None, *, managed=None) -> dict:
    """Recheck authorization before touching sources. Cache only unchanged metadata."""
    from configure import recheck
    from configure_decisions import enabled
    target = Path(target)
    _require(plan['options']['overview'] is True and plan['options']['watch'] is True and
             'kb' in plan['modules'] and target == Path(plan['target']), 'REFRESH_NOT_CONFIRMED')
    recheck(target, plan)
    # A native rebuild may need the whole *workspace* KB. A partial denial is
    # incompatible with that operation. Never bypass it or narrow the policy.
    guard = scope.GUARD
    cfg = guard['build_config']({k: plan[k] for k in ('deny_paths', 'deny_globs')}, str(plan['project']))
    if cfg['deny']:
        for name in ('knowledge', 'project.json', '.synapse/hooks/guard.py',
                     'docs/overview.html', 'ops/project_decisions.json'):
            node = str(target / name)
            _require(not guard['deny_hit'](node, None, cfg) and
                     not guard['ancestor_of_deny'](guard['norm'](node), cfg),
                     'REFRESH_WORKSPACE_DENIED')
    records = plan['options'].get('decisions') is True and enabled(target)
    first = previous is None
    previous = previous or {}
    managed = managed if first else previous['managed']
    _require(isinstance(managed, dict) and all(MANAGED.fullmatch(k) for k in managed),
             'REFRESH_BAD_MANIFEST')
    controls = _controls(target, previous)
    sources, stamps = _sources(plan, previous)
    if first:
        _require(sources == sorted(plan['sources'], key=lambda s: s['path']),
                 'REFRESH_INITIAL_SOURCES_CHANGED')
    local, _ = _local(target, previous, managed, decisions=plan['options'].get('decisions') is True)
    code = None
    try:
        code = _file(target / CODE, previous.get('code'))
    except FileNotFoundError:
        pass
    return dict(controls=controls, managed=managed, local=local, sources=sources, decisions=records,
                stamps=stamps, code=code, code_sha256=code['sha256'] if code else None)


def _check_outputs(target):
    # Native build writes its own generated state and local views. Do not follow
    # links even when they are outside the set of watched input files.
    for name in ('generated', 'views'):
        directory = target / 'knowledge' / name
        try:
            _plain(directory, True)
        except FileNotFoundError:
            continue
        for _ in _walk(directory):
            pass


def refresh(target: Path, plan: dict, previous: dict, current: dict) -> dict:
    """Update affected local indexes, then publish the same HTML path last."""
    import configure_code
    import configure_knowledge
    import configure_overview
    target = Path(target)
    _require(snapshot(target, plan, previous) == current, 'REFRESH_UNSTABLE')
    changed = [kind for kind in ('doc', 'code') if
               [s for s in current['sources'] if s['kind'] == kind] !=
               [s for s in previous['sources'] if s['kind'] == kind]]
    if _hashes(current['local']) != _hashes(previous['local']):
        changed.append('local')
    if 'code' not in changed:
        _require(current['code_sha256'] == previous['code_sha256'], 'REFRESH_CODE_CONFLICT')
    if current['decisions'] != previous['decisions']:
        changed.append('decisions')
    if not changed:
        return dict(ok=True, changed=[], snapshot=current)
    if changed == ['decisions']:
        page = configure_overview.set_decisions(target, current['decisions'])
        _require(page.get('ok') is True, 'REFRESH_OVERVIEW_FAILED')
        return dict(ok=True, changed=changed, snapshot=current, overview=page)
    _controls(target, current, verify=True)
    _check_outputs(target)
    local, views = _local(target, current, current['managed'], extract=True,
                          decisions=plan['options'].get('decisions') is True)
    _require(local == current['local'], 'REFRESH_LOCAL_UNSTABLE')
    approved = dict(plan, sources=current['sources'], ready=True,
                    options=dict(plan['options'], decisions=current['decisions']))
    if 'code' in changed:
        code = configure_code.update(target, approved, previous)
    elif 'codeindex' in plan['modules']:
        code = configure_code.read_current(target, approved)
    else:
        code = dict(status='not-requested', files=0, symbols=0, probes=[], paths=[],
                    diagnostics=[], probe=None, index=None, snapshot=False)
    knowledge = configure_knowledge.update(target, approved, dict(previous, code=code))
    _require(knowledge.get('ok') is True, 'REFRESH_KNOWLEDGE_FAILED')
    knowledge['_overview']['local'] = views
    after = snapshot(target, plan, dict(current, managed=knowledge['managed']))
    _require(after['sources'] == current['sources'] and after['local'] == current['local']
             and after['decisions'] == current['decisions'],
             'REFRESH_UNSTABLE')
    overview = configure_overview.write(target, approved, knowledge, refresh=True)
    _require(overview.get('ok') is True, 'REFRESH_OVERVIEW_FAILED')
    return dict(ok=True, changed=changed, snapshot=after, overview=overview)

