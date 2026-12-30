"""Record resolved project decisions, never conversations.

The coordinator must first check consent, scope, meaning and sensitivity.
--confirmed asserts that check; it cannot prove that a user made a decision.
The installed copy in ops/ supports local current/history reads only.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time
import unicodedata

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute()
LOCAL = HERE.name == 'project_decisions.py'
BINDING = 'ops/project_decisions.json'
READER = 'ops/project_decisions.py'
LOCK = 'ops/.synapse-write.lock'
FIELDS = ('project', 'target', 'target_identity', 'project_identity', 'guard',
          'kit_fingerprint', 'privacy_fingerprint', 'policy_fingerprint')
SOURCE = '本项目用户明确拍板，由项目总控代记'
NO_REASON = '未说明理由'
RELAY = 'synapse-project'
DISABLED = '只停止新记录，未删除原决定。已授权查看历史时可核对 knowledge/decisions/。'


class Refused(ValueError):
    pass


def require(test, code):
    if not test:
        raise Refused(code)


def plain(path, directory=False):
    s = path.lstat()
    valid = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    require(valid and not getattr(s, 'st_file_attributes', 0) & 0x441400, 'UNSAFE_PATH')
    return s


def folder(path):
    require(path.is_absolute() and '..' not in path.parts and not path.anchor.startswith(('//', '\\\\')),
            'LOCAL_PATH_REQUIRED')
    for parent in reversed(path.parents):
        plain(parent, True)
    return plain(path, True)


def read(path):
    require(plain(path).st_size <= 4 * 1024 * 1024, 'FILE_TOO_LARGE')
    return path.read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_value(data):
    return digest(json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())


def code_identity(target):
    # Check installed code before import. Never import from the source project.
    tools = target / 'knowledge/tools'
    folder(tools)
    paths = [target / 'project.json', target / 'knowledge/kb-config.json',
             target / '.synapse/hooks/guard.py']
    folder(paths[-1].parent)
    for child in sorted(tools.iterdir()):
        if child.name in ('__pycache__', 'vendor'):
            plain(child, True)
            continue
        require(child.suffix == '.py' or child.name in ('.gitkeep', 'viewer.html'), 'UNEXPECTED_TOOL')
        paths.append(child)
    return check_value([(p.name, digest(read(p))) for p in paths])


def install(target, plan):
    """Only called by configure.apply after a fresh, approved scaffold."""
    target = Path(target)
    folder(target / 'ops')
    s = folder(target)
    require(str(target) == plan['target'] and [s.st_dev, s.st_ino] == plan['target_identity'],
            'WORKSPACE_CHANGED')
    state = {k: plan[k] for k in FIELDS}
    state['options'] = {k: plan['options'][k] for k in ('excludes', 'watch', 'overview', 'decisions')}
    state.update(kit=str(HERE.parents[1]), enabled=state['options']['decisions'],
                 installed=code_identity(target))
    require(type(state['enabled']) is bool, 'MISSING_CONSENT')
    state['check'] = check_value(state)
    with (target / LOCK).open('xb') as f:
        f.write(b'0')
    with (target / READER).open('xb') as f:
        f.write(read(HERE))
    with (target / BINDING).open('x', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return dict(ok=True, enabled=state['enabled'], reader=READER)


@contextmanager
def write_lock(target):
    """Shared with the watcher. The OS releases ownership even on process exit."""
    path = Path(target) / LOCK
    folder(path.parent)
    require(plain(path).st_size == 1, 'BAD_LOCK')
    with path.open('r+b') as stream:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise BlockingIOError('DECISION_BUSY') from None
        yield


@contextmanager
def wait_for_turn(target):
    from contextlib import ExitStack
    with ExitStack() as stack:
        until = time.monotonic() + 15
        while True:
            try:
                stack.enter_context(write_lock(target))
                break
            except BlockingIOError:
                require(time.monotonic() < until, 'DECISION_BUSY')
                time.sleep(.15)
        yield


def local_state(target):
    folder(target / 'ops')
    s = folder(target)
    state = json.loads(read(target / BINDING))
    require(state.pop('check') == check_value(state), 'BINDING_CHANGED')
    require(Path(state['target']) == target and [s.st_dev, s.st_ino] == state['target_identity'],
            'WORKSPACE_CHANGED')
    return state


def enabled(target):
    """For snapshot callers already holding the same workspace lock."""
    state = local_state(Path(target))
    return state['enabled'] is True and state['options']['decisions'] is True


def binding(target, project):
    state = local_state(target)
    if not LOCAL:
        require(Path(state['kit']) == HERE.parents[1] and Path(state['project']) == project,
                'WRONG_PROJECT')
        import configure
        configure.recheck(target, dict(state), kit=True)
    return state


def guard_tree(kb, root, base):
    """Reject linked paths before native knowledge reads, writes or rebuilds."""
    kb.policy.path_ok(root, base)
    try:
        plain(base, True)
    except FileNotFoundError:
        return
    for child in base.iterdir():
        kb.policy.path_ok(root, child)
        if stat.S_ISDIR(child.lstat().st_mode):
            guard_tree(kb, root, child)
        else:
            plain(child)


def open_kb(target, state, writing):
    require(code_identity(target) == state['installed'], 'WORKSPACE_CODE_OR_CONFIG_CHANGED')
    root = target / 'knowledge'
    # Never use stale project bytecode. -B prevents this prefix being created.
    sys.pycache_prefix = str(target / 'ops' / secrets.token_hex(16))
    sys.path.insert(0, str(root / 'tools'))
    import kb
    require(kb.ROOT == root, 'WRONG_PROJECT')
    kb.policy.current(root)
    guard_tree(kb, root, root / 'decisions')
    if writing:
        import configure_knowledge
        import configure_refresh
        configure_refresh._local(target, {}, {}, strict=True)
        configure_refresh._check_outputs(target)
        configure_knowledge._prior_sources(root)
        # Same limited build as the initial import. Do not read project logs
        # or document trees outside the approved local knowledge records.
        kb.load_docs = lambda *a: []
        kb.worklog.index_pages = lambda *a: {}
        kb.search.usage_counts = lambda *a: {}
        if kb.cloudsafe.enabled(target):
            collab = kb.cloudsafe.collab_dir(target)
            require(collab == target / 'collab', 'NONLOCAL_COLLAB')
            for p in (collab, collab / 'log'):
                if os.path.lexists(p):
                    plain(p, True)
            audit = collab / 'log/coordinator.jsonl'
            if os.path.lexists(audit):
                plain(audit)
        require((root / 'generated/index.sqlite').is_file(), 'KNOWLEDGE_NOT_READY')
    return kb


def records(kb, topic, history):
    root = kb.ROOT
    rows, errors = kb.dec.load(root)
    require(not errors and not kb.dec.validate(rows, kb.dec.load_topics(root))[0], 'INVALID_DECISIONS')
    result = []
    for row in rows:
        if (row.get('relayed_by') != RELAY or row.get('authority') != 'coordinator'
                or row.get('basis') != SOURCE or (topic and row['topic'] != topic)
                or (not history and row['status'] != 'current')):
            continue
        require(not row.get('user_quote') and not row.get('local_ref')
                and row['statement'] and len(row['scope']) == 1, 'INVALID_DECISION')
        data = {k: row[k] for k in ('id', 'topic', 'status', 'supersedes', 'superseded_by')}
        data.update(decision=row['statement'], scope=row['scope'][0], reason=row['summary'],
                    source=row['basis'], path=Path(row['record_path']).relative_to(root.parent).as_posix())
        if row['status'] == 'withdrawn':
            data['withdrawal_reason'] = row['withdrawn']['reason']
        result.append(data)
    return sorted(result, key=lambda row: row['id'], reverse=True)


def clean(text):
    from configure_plan import RISK
    original = text.strip()
    text = unicodedata.normalize('NFKC', text)
    require(1 <= len(text.strip()) <= 240 and not text.lstrip().startswith(('-', '#'))
            and all(c.isprintable() for c in text)
            and not RISK.search(text) and not re.search(
                r'(?i)[<>@\\\x60]|\]\(|://|[?？]|(?:\d[ -]?){10}|[a-zA-Z0-9_-]{32,}|'
                r'原话|对话|聊天|私密|隐私|保密|口令|密码|密钥|凭据|身份证|手机号|账号|帐号|邮箱|联系人|'
                r'待定|待确认|未定|建议|考虑|也许|或许|假如|尚未|先不|暂不|不(?:要)?(?:记|存)|别(?:记|存)|'
                r'仅供讨论|好不好|怎么样|就按第|其他项目|跨项目|所有项目|全部项目|全局生效|'
                r'(?:无需|不要|别|不用|不许|禁止|不想)(?:把.{0,12})?(?:写|录|保存|留存|入库|记录)|'
                r'\b(?:secret|token|password|private|tentative|maybe|proposal|discuss|suggest|'
                r'do not (?:save|record)|other projects?|all projects?)\b', text),
            'AMBIGUOUS_OR_SENSITIVE')
    return original


def same(text):
    return ' '.join(text.split()).rstrip('。.!！')


def prepare(args):
    if args.action == 'current':
        return
    require(args.confirmed, 'EXPLICIT_DECISION_REQUIRED')
    if args.action == 'disable':
        return
    require(re.fullmatch(r'[a-z0-9]+(?:[-/][a-z0-9]+)*', args.topic)
            and 2 <= len(args.topic) <= 60 and args.topic != 'unsorted', 'INVALID_TOPIC')
    clean(args.topic)
    require(not re.search('private|secret|credential|session|persona|passwd|password|token|transcript',
                          args.topic), 'AMBIGUOUS_OR_SENSITIVE')
    if args.reason is not None:
        args.reason = clean(args.reason)
    if args.action == 'record':
        args.decision, args.scope = clean(args.decision), clean(args.scope)
        require(len(same(args.decision)) >= 2 and not re.fullmatch(
                r'(?:好[的]?|同意|确定|可以|明白|确认|照办|就这样|就这么办|按这个|用它|'
                r'(?:(?:就)?[用按选]|采用)?(?:方案)?第?(?:[一二三四五六七八九十0-9]+|[A-Za-z])(?:种|个|项|套|版|方案)?'
                r'|(?:go with |use )?(?:option )?(?:one|two|three|[a-z0-9])|yes|ok|okay|agreed)',
                same(args.decision), re.I) and re.search('[A-Za-z\u3400-\u9fff]', args.decision),
                'RESOLVE_THE_CHOICE')

def verify(kb, rid, topic, status, *, rebuild=True):
    root = kb.ROOT
    if rebuild:
        result = kb.build(root)
        require(not result.get('source_drift'), 'SOURCE_CHANGED')
    rows = records(kb, topic, True)
    record = next(r for r in rows if r['id'] == rid)
    shown = kb.show(rid, root=root, as_json=True, count=False)
    require(shown['status'] == status == record['status']
            and shown['statement'] == record['decision']
            and shown['basis'] == SOURCE and record['reason'] in shown['body']
            and shown['supersedes'] == record['supersedes'], 'READBACK_FAILED')
    hits = kb.search.query(root, topic, scope=topic, conf=kb.cfg(root), expand=False, log=False)
    ids = {r['id'] for r in hits['results']}
    require((rid in ids) == (status == 'current') and not ids.intersection(record['supersedes']),
            'CURRENT_QUERY_FAILED')
    for old in record['supersedes']:
        previous = kb.show(old, root=root, as_json=True, count=False)
        require(previous['status'] == 'superseded' and rid in previous['superseded_by'],
                'PREDECESSOR_NOT_VERIFIED')
    return record


def update(args, kb, state, progress):
    root = kb.ROOT
    rows = records(kb, args.topic, False)
    require(len(rows) <= 1, 'CONFLICTING_DECISIONS')
    old = rows[0] if rows else None
    reason = args.reason or NO_REASON
    if args.action == 'record':
        if (old and same(args.decision) == same(old['decision']) and same(args.scope) == same(old['scope'])
                and (not args.reason or same(args.reason) == same(old['reason']))):
            require(not args.supersedes or args.supersedes in [old['id'], *old['supersedes']],
                    'STALE_DECISION')
            progress.update(status='unverified', stage='verification', id=old['id'])
            verify(kb, old['id'], args.topic, 'current', rebuild=False)
            return dict(status='unchanged', written=False, record=old, verified=['query', 'show'])
        require(args.supersedes == (old['id'] if old else None), 'CHECK_CURRENT_AND_SUPERSEDES')
        data = dict(topic=args.topic, title=args.decision, statement=args.decision,
                    scope=[args.scope], values=args.scope, summary=reason, background=reason,
                    by='项目用户', basis=SOURCE, relayed_by=RELAY, authority='coordinator',
                    supersedes=[old['id']] if old else [], new_topic=args.topic,
                    actor='agent', name='coordinator')
        kb.dec.decide(root, dry_run=True, **data)
    else:
        require(old and old['id'] == args.id, 'NOT_CURRENT_IN_THIS_TOPIC')
    drift = []
    _, _, errors, _, _ = kb.validate_all(root, drift=drift)
    require(not errors and not drift, 'REVIEW_KNOWLEDGE_BEFORE_WRITING')
    # Call kb.py's native operations, not its optional Git or quotation paths.
    progress.update(status='unverified', written=None, stage=args.action)
    if args.action == 'record':
        result = kb.dec.decide(root, **data)
        status = 'current'
    else:
        result = kb.dec.withdraw(root, args.id, '本项目用户明确撤销。' + reason,
                                 'coordinator', name='coordinator', actor='agent')
        status = 'withdrawn'
    progress.update(id=result['id'], written=True, stage='verification')
    record = verify(kb, result['id'], args.topic, status)
    return dict(status='recorded' if status == 'current' else 'withdrawn',
                written=True, record=record, verified=['validate', 'build', 'query', 'show'],
                overview='watch-if-running' if state['options']['watch'] else 'not-watched')


def run(args, progress):
    prepare(args)
    if LOCAL:
        target, project = HERE.parents[1], None
    else:
        sys.path.insert(0, str(HERE.parent))
        import configure
        target, project = configure.path_of(args.target), configure.path_of(args.project)
    with wait_for_turn(target):
        state = binding(target, project)
        if args.action == 'disable':
            if state['enabled']:
                state['enabled'] = False
                state['check'] = check_value(state)
                path = target / BINDING
                tmp = path.with_suffix('.pending')
                with tmp.open('x', encoding='utf-8') as stream:
                    json.dump(state, stream, ensure_ascii=False, indent=2)
                tmp.replace(path)
                page = 'watch-if-running' if state['options']['watch'] else 'not-generated'
                if state['options']['overview'] and not state['options']['watch']:
                    try:
                        import configure_overview
                        configure_overview.set_decisions(target, False)
                        page = 'switch-updated'
                    except (ValueError, OSError):
                        page = 'switch-not-updated'
                return dict(status='disabled', enabled=False, written=True, note=DISABLED,
                            overview=page)
            return dict(status='disabled', enabled=False, written=False, note=DISABLED)
        if not state['enabled'] or not state['options']['decisions']:
            require(args.action == 'current', 'DECISIONS_DISABLED')
            return dict(status='disabled', enabled=False, written=False, note=DISABLED)
        kb = open_kb(target, state, args.action != 'current')
        if args.action == 'current':
            return dict(status='history' if args.history else 'current', written=False, enabled=True,
                        records=records(kb, args.topic, args.history))
        return update(args, kb, state, progress)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused('INVALID_ARGUMENTS')


def cli():
    p = Parser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest='action', required=True)
    for action in ['current'] if LOCAL else ['current', 'record', 'withdraw', 'disable']:
        a = sub.add_parser(action, allow_abbrev=False)
        if not LOCAL:
            a.add_argument('--project', required=True)
            a.add_argument('--target', required=True)
        if action != 'current':
            a.add_argument('--confirmed', action='store_true')
        if action != 'disable':
            a.add_argument('--topic', required=action != 'current')
        if action == 'current':
            a.add_argument('--history', action='store_true')
        if action in ('record', 'withdraw'):
            a.add_argument('--reason')
        if action == 'record':
            a.add_argument('--scope', required=True)
            a.add_argument('--decision', required=True)
            a.add_argument('--supersedes')
        if action == 'withdraw':
            a.add_argument('--id', required=True)
    flags = [a.split('=', 1)[0] for a in sys.argv[1:] if a.startswith('--')]
    require(len(set(flags)) == len(flags), 'DUPLICATE_ARGUMENT')
    return p.parse_args()


def main():
    progress = dict(status='refused', written=False)
    try:
        args = cli()
        require(sys.flags.isolated, 'USE_ISOLATED_PYTHON')
        if not LOCAL:
            sys.path.insert(0, str(HERE.parent))
        reply = run(args, progress)
    except (Exception, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code == 0:
            return 0
        code = str(exc) if isinstance(exc, ValueError) else ''
        progress['error'] = code if re.fullmatch('[A-Z][A-Z_0-9]{1,79}', code) else 'CHECK_WORKSPACE_AND_POLICY'
        if progress['status'] == 'unverified':
            progress['next'] = '写入或复核未完成，请先核对本地决定记录和索引，不要重写或声称已记好。'
        print(json.dumps(progress, ensure_ascii=False))
        return 1 if progress['status'] == 'unverified' else 2
    print(json.dumps(reply, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

