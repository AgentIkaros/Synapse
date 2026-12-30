"""Build the optional code index for a confirmed, newly scaffolded project.

Use only the source bytes approved by the plan. The native parser extracts
positions in memory. Only symbols and dependencies between selected paths are
retained, never source bodies, comment summaries or external import strings.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import uuid

KIT = Path(__file__).resolve().parents[1]
TOOLS = Path('knowledge/tools')
INDEX = 'knowledge/generated/code-index.json'
PYTHON = [sys.executable, '-I', '-B', '-X', 'utf8']


def _native():
    sys.path[:0] = [str(KIT / 'modules/codeindex/root' / TOOLS), str(KIT / 'template' / TOOLS)]
    import code_scan
    return code_scan


def _parse(sources, known):
    """Bound native parsing in a child process. No project on the import path."""
    native = _native()

    start = time.monotonic()
    files, diagnostics = {}, []
    resolver = native.Resolver(known, ['.'])
    for path, text in sources.items():
        lang = native.LANG_BY_EXT[Path(path).suffix.lower()]
        _, symbols, imports, warning = native.parse_file(lang, text)
        if warning:
            diagnostics.append(f'{path}: {warning}')
        lines = text.split('\n')
        # Keep only locators that can be checked on the stated line.
        verified = [s for s in symbols if 1 <= s['line'] <= len(lines)
                    and len(s['name']) <= 128 and s['name'].rsplit('.', 1)[-1] in lines[s['line'] - 1]]
        if len(verified) < len(symbols):
            diagnostics.append(f'{path}: 已省略过长或无法逐行定位的符号')
        if len(verified) > native.MAX_SYMBOLS:
            diagnostics.append(f'{path}: 仅保留前 {native.MAX_SYMBOLS} 个符号')
        if not verified:
            diagnostics.append(f'{path}: 已核文件，未定位到符号')
        files[path] = {'lang': lang, 'lines': len(lines) - int(not lines[-1]),
                       'summary': '', 'symbols': verified[:native.MAX_SYMBOLS], 'imports': [],
                       'deps': resolver.deps(path, lang, imports)}
    return {'schema_version': native.SCHEMA_VERSION, 'generated_at': native.now_iso(),
            'files': files, 'diagnostics': diagnostics,
            'stats': {'files': len(files), 'parsed': len(files), 'rescanned': len(files),
                      'symbols': sum(len(row['symbols']) for row in files.values()),
                      'removed': 0, 'seconds': round(time.monotonic() - start, 3)}}


def _run_json(script, args, cwd, data=b''):
    try:
        prefix = cwd / ('.unused-' + uuid.uuid4().hex)
        p = subprocess.run([*PYTHON, '-X', 'pycache_prefix=' + str(prefix), str(script), *args], cwd=cwd, input=data,
                           capture_output=True, timeout=12, check=True,
                           creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
        return json.loads(p.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        raise ValueError('CODE_INDEX_TOOL_FAILED') from None


def _local(root, rel):
    """No linked destinations or shared underlying files in the new project."""
    path = root
    for name in Path(rel).parts:
        path = path / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or (not stat.S_ISDIR(info.st_mode) and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
            raise ValueError('CODE_INDEX_TARGET_UNSAFE')
    return path


def _lock_snapshot(config, original, doc):
    scan = doc.setdefault('scan', {})
    if scan.get('authorized_snapshot') is True:
        raise ValueError('CODE_INDEX_ALREADY_CONFIGURED')
    scan.update(enabled=False, authorized_snapshot=True)
    tmp = config.with_name('project.json.configure-code.tmp')
    with tmp.open('x', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write('\n')
    if config.read_bytes() != original:
        raise ValueError('CODE_INDEX_CONFIG_CHANGED')
    os.replace(tmp, config)
    if json.loads(config.read_bytes()) != doc:
        raise ValueError('CODE_INDEX_CONFIG_MISMATCH')


def _probes(index):
    native = _native()
    result = []
    for path, row in index['files'].items():
        expected = (row['symbols'] or [{'name': Path(path).name, 'kind': 'file', 'line': 1}])[0]
        query = path if expected['kind'] == 'file' else expected['name']
        hits = native.query(index, query, limit=13000)
        if not any(h['path'] == path and all(h[k] == v for k, v in expected.items()) for h in hits):
            raise ValueError('CODE_INDEX_QUERY_MISMATCH')
        result.append({'path': path, 'query': query, **expected})
    return result


def _empty(snapshot=False):
    return dict(status='not-requested', index=None, files=0, symbols=0, paths=[],
                diagnostics=[], probes=[], probe=None, snapshot=snapshot, sha256=None)


def _selected(target, plan, *, first=False):
    project = Path(plan['project'])
    if (target != Path(plan['target']) or target == project or target.parent != project.parent
            or not target.is_absolute() or target.resolve() != target or project.resolve() != project
            or not plan['plan_id'] or not plan['ready']):
        raise ValueError('CODE_INDEX_TARGET_MISMATCH')
    selected = [s for s in plan['sources'] if s['kind'] == 'code']
    if 'codeindex' not in plan['modules']:
        if selected:
            raise ValueError('CODE_INDEX_MODULE_REQUIRED')
        return None
    config = _local(target, 'project.json')
    doc = json.loads(config.read_bytes())
    if 'codeindex' not in doc.get('modules', {}) or Path(doc['root']) != target:
        raise ValueError('CODE_INDEX_MODULE_NOT_INSTALLED')
    scan = doc.get('scan', {})
    if not first and (scan.get('authorized_snapshot') is not True or scan.get('enabled') is not False):
        raise ValueError('CODE_INDEX_SNAPSHOT_REQUIRED')
    for file, directory in [('code_scan.py', 'modules/codeindex/root'), ('scanlib.py', 'template')]:
        if _local(target, TOOLS / file).read_bytes() != (KIT / directory / TOOLS / file).read_bytes():
            raise ValueError('CODE_INDEX_TOOL_MISMATCH')
    items = {s['path']: s for s in selected}
    if len(items) != len(selected):
        raise ValueError('CODE_INDEX_DUPLICATE')
    return items


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _existing(target):
    dest = _local(target, INDEX)
    if not dest.exists():
        return None
    if dest.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('CODE_INDEX_UNEXPECTED_SIZE')
    return dest.read_bytes()


def _validated(data, plan, items):
    index = json.loads(data)
    if (index.get('scope') != 'authorized-snapshot' or index.get('plan_id') != plan['plan_id']
            or index.get('root') != Path(plan['project']).as_posix()
            or set(index['files']) != set(items)):
        raise ValueError('CODE_INDEX_SCOPE_MISMATCH')
    for path, row in index['files'].items():
        if (row['sha256'] != items[path]['sha256'] or row['bytes'] != items[path]['size']
                or not set(row['deps']) <= set(items)):
            raise ValueError('CODE_INDEX_STALE')
    return index


def _make(plan, items, old=None):
    from configure_plan import safe_read

    project = Path(plan['project'])
    prior = old['files'] if old else {}
    # A path addition/removal can change even an unchanged file's imports.
    # Resolve the selected set again then. Never cache external import text.
    reuse = {p for p, item in items.items() if prior.keys() == items.keys()
             and item['sha256'] == prior[p]['sha256']}
    sources = {}
    for path, item in items.items():
        if path in reuse:
            continue
        data = safe_read(project, path, expected=item, excludes=plan['options']['excludes'],
                         deny_paths=plan['deny_paths'], deny_globs=plan['deny_globs'])
        if len(data) != item['size'] or _digest(data) != item['sha256']:
            raise ValueError('CODE_INDEX_SOURCE_CHANGED')
        sources[path] = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    request = dict(sources=sources, known=list(items))
    index = _run_json(Path(__file__).resolve(), ['--parse'], KIT,
                      json.dumps(request, ensure_ascii=False).encode('utf-8'))
    if set(index['files']) != set(sources):
        raise ValueError('CODE_INDEX_SCOPE_MISMATCH')
    if reuse:
        index['diagnostics'].extend(d for d in old['diagnostics'] if d.partition(':')[0] in reuse)
    index.update(root=project.as_posix(), plan_id=plan['plan_id'], scope='authorized-snapshot')
    index['files'] = {p: prior[p] if p in reuse else index['files'][p] for p in items}
    for path, item in items.items():
        index['files'][path].update(sha256=item['sha256'], bytes=item['size'])
    index['stats'].update(files=len(items), parsed=len(items), removed=len(prior.keys()-items.keys()),
                          symbols=sum(len(r['symbols']) for r in index['files'].values()))
    return (json.dumps(index, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')


def _receipt(target, plan, items, data):
    if data is None and not items:
        return _empty(True)
    if data is None:
        raise ValueError('CODE_INDEX_MISSING')
    index = _validated(data, plan, items)
    probes = _run_json(Path(__file__).resolve(), ['--verify'], KIT, data)
    probe = next((p for p in probes if p['kind'] != 'file'), probes[0] if probes else None)
    if probe:
        # Verify the generated CLI itself, in addition to native probes for every source.
        hits = _run_json(target / TOOLS / 'code_scan.py',
                         ['--query=' + probe['query'], '--limit', '13000', '--json'], target)
        if not any(all(h[k] == probe[k] for k in ('path', 'name', 'kind', 'line')) for h in hits):
            raise ValueError('CODE_INDEX_QUERY_MISMATCH')
    if _existing(target) != data:
        raise ValueError('CODE_INDEX_READBACK_MISMATCH')
    return dict(status='verified' if items else 'not-requested', index=INDEX, sha256=_digest(data),
                paths=list(items), files=len(items), symbols=index['stats']['symbols'],
                diagnostics=index['diagnostics'], probes=probes, probe=probe, snapshot=True)


def build(target: Path, plan: dict) -> dict:
    """First setup, before KB build. Refuse any pre-existing code index."""
    target = Path(target)
    items = _selected(target, plan, first=True)
    if items is None:
        return _empty()
    if _existing(target) is not None:
        raise ValueError('CODE_INDEX_ALREADY_EXISTS')
    config = _local(target, 'project.json')
    raw = config.read_bytes()
    data = _make(plan, items) if items else None
    _lock_snapshot(config, raw, json.loads(raw))
    if data is not None:
        dest = _local(target, INDEX)
        dest.parent.mkdir(exist_ok=True)
        with dest.open('xb') as out:
            out.write(data)
    return _receipt(target, plan, items, data)


def read_current(target: Path, plan: dict) -> dict:
    """Caller has checked source scope, current fingerprints and owned index digest."""
    target = Path(target)
    items = _selected(target, plan)
    return _empty() if items is None else _receipt(target, plan, items, _existing(target))


def update(target: Path, plan: dict, previous: dict) -> dict:
    """Refresh only a bound snapshot, after the watcher revalidates its scope."""
    target = Path(target)
    items = _selected(target, plan)
    if items is None:
        return _empty()
    before = _existing(target)
    old_items = {s['path']: s for s in previous['sources'] if s['kind'] == 'code'}
    if _digest(before) != previous['code_sha256']:
        # Interrupted after replacement? Only reuse if a fresh parse agrees.
        if before is None:
            raise ValueError('CODE_INDEX_MISSING')
        current = _validated(before, plan, items)
        expected = json.loads(_make(plan, items))
        if (current['files'] != expected['files'] or sorted(current['diagnostics']) != sorted(expected['diagnostics'])
                or current['stats']['symbols'] != expected['stats']['symbols']):
            raise ValueError('CODE_INDEX_CONFLICT')
        return _receipt(target, plan, items, before)
    if before is None and old_items:
        raise ValueError('CODE_INDEX_MISSING')
    old = _validated(before, plan, old_items) if before is not None else None
    if items == old_items:
        return _receipt(target, plan, items, before)
    data = _make(plan, items, old)
    dest = _local(target, INDEX)
    dest.parent.mkdir(exist_ok=True)
    if before is None:
        with dest.open('xb') as out:
            out.write(data)
    else:
        tmp = dest.with_name(dest.name + '.' + uuid.uuid4().hex + '.tmp')
        with tmp.open('xb') as out:
            out.write(data)
        if _existing(target) != before:
            raise ValueError('CODE_INDEX_CONFLICT')
        os.replace(tmp, dest)
    return _receipt(target, plan, items, data)


if __name__ == '__main__':
    if sys.argv[1:] == ['--parse']:
        result = _parse(**json.loads(sys.stdin.buffer.read()))
    elif sys.argv[1:] == ['--verify']:
        result = _probes(json.loads(sys.stdin.buffer.read()))
    else:
        raise SystemExit('Use configure.py plan and apply.')
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
