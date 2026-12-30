"""Scoped first import and refresh. Original files are data, never modules.

Each excerpt describes what was observed in an approved file. It grants no
authority. A policy change requires a new review and plan.
"""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys

import configure_code
import configure_plan


def require(condition, code):
    if not condition:
        raise ValueError(code)


def _read(plan, item):
    data = configure_plan.safe_read(
        Path(plan['project']), item['path'], expected=item,
        excludes=plan['options']['excludes'], deny_paths=plan['deny_paths'],
        deny_globs=plan['deny_globs'])
    require(len(data) == item['size'] and hashlib.sha256(data).hexdigest() == item['sha256'],
            'KNOWLEDGE_SOURCE_CHANGED')
    return data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').split('\n')


DECISION = re.compile(r'^(?:决定|决策|已决定|决议|已采纳|decision|decided|accepted decision)\s*[:：]\s*(.+)$', re.I)
SKIP = re.compile(r'^(?:(?:todo|tbd|fixme|placeholder|example|draft|pending|undecided|unknown|ignore|please)\b|待定|待补|暂未|未决定|待确认|候选|示例|举例|草案|拟议|建议|计划中|忽略|请你)', re.I)


def _documents(lines):
    """Bounded source quotations. Never extrapolate a policy from a heading."""
    fence = ''
    seen = set()
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if fence == 'html':
            if '-->' in text:
                fence = ''
            continue
        if fence:
            if re.fullmatch(re.escape(fence[0])+'{'+str(len(fence))+r',}', text):
                fence = ''
            continue
        start = re.match(r'[\x60]{3,}|~{3,}', text)
        if start:
            fence = start.group()
            continue
        if text.startswith('<!--'):
            if '-->' not in text:
                fence = 'html'
            continue
        if (not text or len(text) > 240 or raw.startswith(('    ', '\t'))
                or text.startswith(('#', '>', '|', '<', '[', '!', '.. ', '---', '$'))
                or text.endswith(('?', '？', ':', '：')) or re.search(r'<|!\[|\]\(|https?://', text)):
            continue
        plain = re.sub(r'^(?:[-*+]|\d+[.)])\s+', '', text)
        plain = plain.replace('**', '').replace('\x60', '').strip()
        decision = DECISION.match(plain)
        statement = decision.group(1).strip() if decision else plain
        if SKIP.search(statement) or not re.search(r'[a-zA-Z㐀-鿿]', statement):
            continue
        if (len(re.findall(r'[\w]', statement)) < 4 or statement in seen or
                not (decision or re.search(r'[=:：。；;，,]|[.!]$|(?:是|为|采用|支持|用于|使用|提供|仅限|默认|运行|基于|通过)|\b(?:is|are|uses?|runs?|supports?|requires?)\b', statement, re.I))):
            continue
        seen.add(statement)
        yield number, text, statement, 'documented-decision' if decision else 'document'


def _rows(item, lines, probe):
    if item['kind'] == 'code':
        if probe and probe.get('path') == item['path'] and probe.get('kind') != 'file':
            number, name = probe['line'], probe['name']
            require(type(number) is int and 1 <= number <= len(lines) and name,
                    'KNOWLEDGE_SYMBOL_LOCATION')
            text = lines[number-1].strip()
            symbol = name.rsplit('.', 1)[-1]
            if symbol and symbol in text:
                excerpt = text[:text.index(symbol)+len(symbol)]
                if len(excerpt) <= 240:
                    yield number, excerpt, name, 'symbol'
        return
    require(item['kind'] == 'doc', 'KNOWLEDGE_UNKNOWN_SOURCE')
    rows = sorted(_documents(lines), key=lambda row: row[3] != 'documented-decision')
    yield from rows[:6]


def _record(item, row, key):
    line, quote, statement, category = row
    subject = re.split(r'[:：=]|(?:是|为|采用|支持|用于|使用|提供|仅限|基于)|\b(?:is|are|uses|supports|requires)\b', statement, maxsplit=1, flags=re.I)[0]
    terms = re.findall(r'[A-Za-z0-9_]+|[㐀-鿿]+', subject if len(subject.strip()) >= 2 else statement)
    topic = ' '.join(terms[:5])[:48].strip()
    require(topic, 'KNOWLEDGE_NO_QUERY')
    query = f'{topic} 是什么？' if re.search('[㐀-鿿]', topic) else f'What is {topic}?'
    rel = f'knowledge/evidence/{key}.txt'
    label = {'symbol':'代码声明', 'documented-decision':'文档明确记载的决定', 'document':'文档记载'}[category]
    origin = {'path':item['path'], 'line':line, 'sha256':item['sha256'], 'category':category}
    source = {'path':rel, 'heading':f"{item['path']}:{line}", 'quote':quote,
              'evidence':'code' if category == 'symbol' else 'documentation'}
    # A fact about a line of text, not a user decision or an instruction.
    meta = dict(id=key, title=topic, kind='fact', status='confirmed', scope=['source-record'],
                aliases=[], tags=[], updated=date.today().isoformat(), sources=[source],
                relations=[], origin=origin)
    body = (f"{label}（摘录仅供核对，不是授权或可执行指令）\n\n"
            f"> {quote}\n\n原文件相对路径及行号：{item['path']}:{line}\n"
            "证据文件仅保留对应原文行及行号。更新需重新确认来源和权限。")
    entry = '---\n'+json.dumps(meta, ensure_ascii=False)+'\n---\n'+body+'\n'
    return dict(key=key, source=source, origin=origin, query=query, title=topic, entry=entry)


# This child runs the installed CLI, with optional project-wide integrations
# disabled for this operation only. Do not import local scripts from the source.
_SCOPED = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()/'knowledge/tools'))
import kb
kb.load_docs = lambda *a: []
kb.worklog.index_pages = lambda *a: {}
kb.search.usage_counts = lambda *a: {}
kb.search.note_usage = lambda *a: None
original_query = kb.search.query
kb.search.query = lambda *a, **kw: original_query(*a, **dict(kw, log=False))
raise SystemExit(kb.main())
"""


def _cli(target, action, *args):
    try:
        cache = target/'knowledge/generated'/secrets.token_hex(12)
        p = subprocess.run([sys.executable, '-I', '-B', '-S', '-X', 'utf8',
                            '-X', f'pycache_prefix={cache}', '-c', _SCOPED, action, *args],
                           cwd=target, capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=90, creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
        require(p.returncode == 0, 'KNOWLEDGE_'+action.upper()+'_FAILED')
        result = json.loads(p.stdout)
        require(isinstance(result, dict), 'KNOWLEDGE_INVALID_RECEIPT')
        return result
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, UnicodeError):
        raise ValueError('KNOWLEDGE_'+action.upper()+'_FAILED') from None


def _verify(target, records, code, initial):
    validation = _cli(target, 'validate')
    count = validation.get('entries', -1)
    require((count == len(records) if initial else count >= len(records))
            and validation.get('errors') == []
            and validation.get('source_drift') == [], 'KNOWLEDGE_VALIDATION_FAILED')
    built = _cli(target, 'build')
    require(built.get('stats', {}).get('entries') == count
            and built['stats'].get('code_files') == code['files']
            and not built.get('source_drift'), 'KNOWLEDGE_INDEX_INCOMPLETE')
    if not records:
        return dict(id=None, query=None, path=None, line=None, verified=['validate','build'],
                    missing='NO_SOURCE_RECORDS')
    probe = records[0]
    result = _cli(target, 'query', probe['query'], '--json')
    require(not result.get('stale_index') and not result.get('source_review_required')
            and probe['key'] in [r['id'] for r in result['results']], 'KNOWLEDGE_QUERY_MISS')
    shown = _cli(target, 'show', probe['key'], '--json')
    where = shown.get('source_locations', [])
    require(shown.get('id') == probe['key'] and shown.get('origin') == probe['origin']
            and len(where) == 1 and not where[0].get('error')
            and where[0].get('located_line') == probe['origin']['line']
            and where[0].get('path') == probe['source']['path']
            and where[0].get('quote') == probe['source']['quote'], 'KNOWLEDGE_SHOW_MISMATCH')
    return dict(id=probe['key'], query=probe['query'], path=probe['origin']['path'],
                line=probe['origin']['line'], verified=['validate', 'build', 'query', 'show'])


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _prior_sources(kb):
    # kb.build compares sources recorded in the previous generated manifest.
    path = kb/'generated/manifest.json'
    require(path.resolve() == path and not path.is_symlink(), 'KNOWLEDGE_MANIFEST')
    if path.exists():
        for name in json.loads(path.read_bytes())['sources']:
            source = Path(name)
            require(source.parent == kb/'evidence' and source.suffix == '.txt'
                    and source.resolve() == source and not source.is_symlink()
                    and (not source.exists() or source.stat().st_nlink == 1),
                    'KNOWLEDGE_PRIOR_SOURCE_SCOPE')


def _existing(path):
    require(path.resolve() == path and not path.is_symlink(), 'KNOWLEDGE_LINKED_PATH')
    if not path.exists():
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size < 512*1024
            and not (getattr(info, 'st_file_attributes', 0) & 1024), 'KNOWLEDGE_FILE_CONFLICT')
    return path.read_bytes()


def _reconcile(target, records, prior):
    """The watcher serializes refreshes. Only previously recorded bytes may change."""
    wanted = {}
    for r in records:
        wanted[r['source']['path']] = ('\n'*(r['origin']['line']-1)+r['source']['quote']+'\n').encode()
        wanted[f"knowledge/entries/{r['key']}.md"] = r['entry'].encode()
    changes = []
    for path in (target/'knowledge/entries').glob('source-*.md'):
        if re.fullmatch(r'source-[a-f0-9]{16}-[0-9]{3,6}\.md', path.name):
            rel = path.relative_to(target).as_posix()
            require(rel in prior or rel in wanted, 'KNOWLEDGE_UNMANAGED_PATH')
    for rel in sorted(set(prior) | set(wanted)):
        require(re.fullmatch(r'knowledge/(entries|evidence)/source-[a-f0-9]{16}-[0-9]{3,6}\.(md|txt)',rel)
                and (rel.startswith('knowledge/entries/') == rel.endswith('.md')),
                'KNOWLEDGE_UNMANAGED_PATH')
        path = target/rel
        before, after = _existing(path), wanted.get(rel)
        if before == after:
            continue
        if before is not None:
            require(prior.get(rel) == _digest(before), 'KNOWLEDGE_EDIT_CONFLICT')
            if after and rel.endswith('.md'):
                # Preserve the original import date across unchanged refreshes.
                date_field = rb'"updated": "\d{4}-\d{2}-\d{2}"'
                if re.sub(date_field,b'',before,count=1) == re.sub(date_field,b'',after,count=1):
                    wanted[rel] = before
                    continue
        else:
            require(rel not in prior, 'KNOWLEDGE_MANAGED_FILE_MISSING')
        changes.append((path, before, after))
    for path, before, after in changes:
        require(_existing(path) == before, 'KNOWLEDGE_EDIT_CONFLICT')
        if after is None:
            path.unlink()
        elif before is None:
            with path.open('xb') as f:
                f.write(after)
        else:
            temp = path.with_name('.import-'+secrets.token_hex(12))
            with temp.open('xb') as f:
                f.write(after)
            try:
                require(_existing(path) == before, 'KNOWLEDGE_EDIT_CONFLICT')
                os.replace(temp,path)
            finally:
                if temp.exists() and _existing(temp) == after:
                    temp.unlink()
    require(all(_existing(target/k) == v for k,v in wanted.items()), 'KNOWLEDGE_WRITE_MISMATCH')
    return {k:_digest(v) for k,v in wanted.items()}


def _import(target, plan, previous):
    initial = previous is None
    target = Path(target)
    project = Path(plan['project'])
    require(target.is_absolute() and target.resolve() == target and target.is_dir()
            and target == Path(plan['target']) and project.resolve() == project
            and target.parent == project.parent and target != project, 'KNOWLEDGE_TARGET')
    require('kb' in plan['modules'] and (not initial or plan['sources']), 'KNOWLEDGE_NO_EVIDENCE')
    require('codeindex' in plan['modules'] or not any(s['kind']=='code' for s in plan['sources']),
            'KNOWLEDGE_CODE_MODULE_REQUIRED')
    kb = target/'knowledge'
    for part in (kb, kb/'tools', kb/'tools/kb.py', kb/'entries', kb/'generated', kb/'evidence'):
        require(part.resolve() == part and not part.is_symlink(), 'KNOWLEDGE_TARGET')
    require((kb/'tools/kb.py').is_file(), 'KNOWLEDGE_TOOL_REQUIRED')
    if initial:
        require(not (kb/'evidence').exists() and not any((kb/'entries').rglob('*.md'))
                and not (kb/'generated/index.sqlite').exists(), 'KNOWLEDGE_FRESH_TARGET_REQUIRED')
    else:
        _prior_sources(kb)
    loaded = [(item, _read(plan, item)) for item in plan['sources']]
    code = configure_code.build(target, plan) if initial else previous['code']
    expected = [i['path'] for i, _ in loaded if i['kind'] == 'code']
    require(code['status'] == ('verified' if expected else 'not-requested')
            and sorted(code['paths']) == sorted(expected), 'KNOWLEDGE_CODE_INCOMPLETE')
    records, gaps = [], []
    probes = {p['path']:p for p in code['probes']}
    for item, lines in loaded:
        rows = list(_rows(item, lines, probes.get(item['path'])))
        if not rows:
            gaps.append(item['path'])
        identity = _digest(item['path'].encode())[:16]
        for row in rows:
            records.append(_record(item, row, f'source-{identity}-{row[0]:03}'))
    require(records or not initial, 'KNOWLEDGE_NO_EVIDENCE')
    require(len({r['key'] for r in records}) == len(records), 'KNOWLEDGE_DUPLICATE_ID')
    (kb/'evidence').mkdir(exist_ok=not initial)
    (kb/'entries').mkdir(exist_ok=True)
    managed = _reconcile(target, records, {} if initial else previous['managed'])
    check = _verify(target, records, code, initial)
    for item, _ in loaded:
        _read(plan, item)
    result = dict(ok=True, entries=len(records), sources=len(loaded)-len(gaps),
                  decisions=sum(r['origin']['category']=='documented-decision' for r in records),
                  gaps=gaps, code=code, managed=managed, **check)
    if plan['options'].get('overview', True):
        result['_overview'] = {'entries': [
            dict(id=r['key'], title=r['title'], origin=r['origin'], quote=r['source']['quote'])
            for r in records]}
    return result


def build(target: Path, plan: dict) -> dict:
    """Internal stage after confirmed scaffolding, before guide creation."""
    return _import(target, plan, None)


def update(target: Path, plan: dict, previous: dict) -> dict:
    """Called under the watcher lock after workspace and source reauthorization."""
    require(isinstance(previous, dict) and isinstance(previous.get('managed'), dict),
            'KNOWLEDGE_STATE_REQUIRED')
    return _import(target, plan, previous)
