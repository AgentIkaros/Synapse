"""Read-only checks for generated projects. Only a missing library guard copy can be restored.

The generated module manager and event bindings belong to scaffold + bridge.
Never migrate or replace them with raw template files.
"""
import argparse
import json
import os
import re
import stat
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'tools'))
import scaffold  # noqa: E402


def require_neutral_target(root):
    """An explicit neutral project/library, never an automatic old-install migration."""
    root = canonical_root(root)
    allowed_hidden = {'.git', '.gitignore', '.synapse', '.venv'}
    allowed_documents = {'AGENTS.md', 'HOST.md', 'README.md', 'RULES.md', 'TASK.md',
                         'SPEC.md', 'PROJECT_STATUS.md', 'ENGINEERING-KIT.md',
                         'CAPABILITIES.md', 'PROMPT_new_project.md',
                         'SHARE_NOTICE.md', 'SOURCE-REVIEW.md', 'START.md',
                         'CHANGELOG.md', 'CONTRIBUTING.md',
                         'STATUS.md','API.md','ARCHITECTURE.md','DESIGN.md',
                         'USAGE.md','INSTALL.md','FAQ.md','SECURITY.md','SUPPORT.md',
                         'TESTING.md','ROADMAP.md','HISTORY.md','DECISIONS.md',
                         'RELEASE_NOTES.md','CODE_OF_CONDUCT.md'}
    unknown_documents=[]
    for child in root.iterdir():
        if child.name.startswith('.') and child.name not in allowed_hidden:
            raise ValueError('UNSUPPORTED_HOST_STATE: target contains an unknown host marker')
        if child.suffix.lower()=='.md' and child.stem.isupper() and child.name not in allowed_documents:
            unknown_documents.append(child.name)
    candidates = [root/'.synapse'/'host.json', root/'template'/'.synapse'/'host.json']
    paths = [p for p in candidates if local(root, p.relative_to(root)).is_file()]
    path = paths[0] if len(paths) == 1 else None
    if path is None:
        raise ValueError('NEUTRAL_HOST_REQUIRED: explicit neutral project/library required')
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    fields={'schema','project_root','automatic_host_binding','documents','events'}
    if (not isinstance(doc,dict) or set(doc)!=fields or doc.get('schema')!='synapse-host-config/1'
        or not isinstance(doc.get('project_root'),str) or doc.get('automatic_host_binding') is not False
        or not isinstance(doc.get('documents'),list) or any(not isinstance(p,str) or not p for p in doc['documents'])
        or not isinstance(doc.get('events'),dict)):
        raise ValueError('NEUTRAL_HOST_REQUIRED: unsupported host schema')
    library_config=path==root/'template'/'.synapse'/'host.json'
    if library_config and doc['project_root']!='{{PROJECT_ROOT_FWD}}':
        raise ValueError('wrong library format')
    if not library_config:
        declared=Path(doc['project_root'])
        if not declared.is_absolute() or declared != root:
            raise ValueError('NEUTRAL_HOST_REQUIRED: project root mismatch')
    registered={p for p in doc['documents'] if '/' not in p and '\\' not in p}
    if any(name not in registered for name in unknown_documents):
        raise ValueError('UNSUPPORTED_HOST_STATE: unknown instruction entry is not registered')
    config_dir = path.parent
    if any(p.name not in {'host.json','host_protocol.py','hooks','skills','native-kit','agent-kit','README.md','__pycache__','.gitkeep'} for p in config_dir.iterdir()):
        raise ValueError('UNSUPPORTED_HOST_STATE: unknown host configuration member')
    return doc



def canonical_root(path):
    path = Path(os.path.abspath(path))
    if not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError('use an existing directory without links')
    return path


def local(root, rel):
    path = root
    for part in Path(rel).parts:
        if part in ('..', '.') or ':' in part or Path(part).anchor:
            raise ValueError('invalid local path')
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))):
            raise ValueError('unmanaged file or directory')
    return path


def generated(root, host, rights):
    """Check the generated layout without importing target code or rebuilding state."""
    config = json.loads(local(root, 'project.json').read_text('utf-8-sig'))
    if (not isinstance(config, dict) or Path(config['root']) != root
            or (root / config['template_root']).resolve() != BASE):
        raise ValueError('project or template mismatch')
    for name, wanted in rights.items():
        if local(root, 'licenses/synapse/' + name).read_bytes() != wanted:
            raise ValueError('rights mismatch')
    manager = local(root, 'ops/module.py').read_text('utf-8-sig')
    if not all(key in manager for key in ('_order_kit', "['module_entry']", "['rules']")):
        raise ValueError('generated manager missing')
    for name in ('ENGINEERING-KIT.md', 'ops/compat/rules.py', 'ops/work_order.py', '.synapse/host_protocol.py'):
        if not local(root, name).is_file():
            raise ValueError('required generated component missing')
    values = {'PROJECT_ROOT_FWD': root.as_posix(), 'PROJECT_ROOT': str(root),
              'TEMPLATE_ROOT': BASE.as_posix(), 'PYTHON': config['python'],
              'PYTHON_FWD': Path(config['python']).as_posix(),
              'PROJECT_NAME': config['name'], 'PROJECT_SLUG': config['slug']}
    expected = json.loads(scaffold.fill((scaffold.TEMPLATE / '.synapse/host.json').read_text('utf-8-sig'), values, True))
    modules = config.get('modules', {})
    if not isinstance(modules, dict):
        raise ValueError('invalid module registration')
    for name, entry in modules.items():
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,40}', name) or not isinstance(entry, dict):
            raise ValueError('invalid module registration')
        rel = f'modules/{name}/module.json'
        module = json.loads(local(BASE, rel).read_text('utf-8-sig'))
        if json.loads(local(root, rel).read_text('utf-8-sig')) != module:
            raise ValueError('module version mismatch')
        if entry.get('hooks') == 'off':
            continue
        for event, bindings in module.get('hooks', {}).items():
            rows = json.loads(scaffold.fill(json.dumps(bindings), values, True))
            expected['events'].setdefault(event, []).extend(rows)
    if host != expected:
        raise ValueError('event bindings differ from the selected modules')
    for handlers in host['events'].values():
        for entry in handlers:
            if not local(root, entry['handler']).is_file():
                raise ValueError('missing handler')
    if 'kb' in modules and not local(root, 'knowledge/tools/kb.py').is_file():
        raise ValueError('missing knowledge tool')


def check_project(path):
    root = canonical_root(path)
    host = require_neutral_target(root)
    if not local(root, '.synapse/host.json').is_file():
        raise ValueError('generated project required')
    generated(root, host, scaffold.rights_bundle())


def library_pair(root, rights):
    # Never infer a project root from a library or materialize tests in its root.
    for name, expected in rights.items():
        if local(root, name).read_bytes() != expected:
            raise ValueError('library rights mismatch')
    for name in ('project.json', 'tools/scaffold.py', 'template/.synapse/host.json',
                 'template/.synapse/hooks/guard.py', 'engineering-kit/0.4.5/bridge.py'):
        if local(root, name).read_bytes() != (BASE / name).read_bytes():
            raise ValueError('library version mismatch')
    if not local(root, 'user-level').is_dir() or local(root, 'ENGINEERING-KIT.md').exists():
        raise ValueError('library layout required')
    return local(root, 'user-level/guard.py'), (scaffold.TEMPLATE / '.synapse/hooks/guard.py').read_bytes()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, help='Explicit same-version library or freshly generated project')
    ap.add_argument('--write', action='store_true', help='Restore a missing library user-level/guard.py only')
    a = ap.parse_args(argv)
    if a.write and a.root is None:
        ap.error('--write requires an explicit --root')
    try:
        root = canonical_root(a.root or BASE)
        host = require_neutral_target(root)
        rights = scaffold.rights_bundle()
        if local(root, '.synapse/host.json').is_file():
            if a.write:
                sys.stderr.write('NEUTRAL_SYNC_REFUSED: generated projects are read-only. See docs/START.md.\n')
                return 2
            generated(root, host, rights)
            print('Project binding, rights, manager markers and module events checked. No target code executed.')
            return 0
        dst, expected = library_pair(root, rights)
        if dst.exists():
            if dst.read_bytes() != expected:
                sys.stderr.write('Library guard differs. Existing file preserved. Review manually.\n')
                return 2 if a.write else 1
            print('Library guard copy agrees.')
            return 0
        if not a.write:
            print('Library user-level/guard.py is missing. No files written.')
            return 1
        with dst.open('xb') as output:
            output.write(expected)
        print('Restored missing library user-level/guard.py.')
        return 0
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, AttributeError):
        sys.stderr.write('NEUTRAL_SYNC_REFUSED: incompatible target, host bindings or rights. See docs/START.md.\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
