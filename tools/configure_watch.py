"""Optional single-project watcher for a confirmed local configuration.

Run from the trusted kit, never from a project's own code. No login task or
network. The generated workspace, installed kit and Python must remain trusted;
checksums catch accidental edits, not malicious code running as the same user.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
DEFAULT = 3
LIMIT = 4 * 1024 * 1024
PAGE = '<!doctype html><!-- synapse-watch-v1 -->'
FIELDS = ('project', 'target', 'guard', 'kit_fingerprint', 'privacy_fingerprint',
          'policy_fingerprint', 'project_identity', 'target_identity', 'source_scope',
          'group', 'modules', 'sources', 'fingerprint', 'plan_id', 'signals', 'skipped',
          'detected_kinds')
LABEL = dict(starting='启动中', running='正在检测', paused='已暂停', updating='正在更新',
             stopped='已停止', error='更新异常', offline='进程已退出')


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _error(exc):
    if isinstance(exc, ValueError) and re.fullmatch('[A-Z][A-Z_0-9]{1,79}', str(exc)):
        return str(exc)
    return 'WATCH_IO_OR_VALIDATION_ERROR'


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode()


def _plain(path, *, directory=False, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return False
        raise
    valid = (stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT)
    if not valid or getattr(info, 'st_file_attributes', 0) & (0x400 | 0x1000 | 0x40000 | 0x400000):
        raise ValueError('UNSAFE_WATCH_PATH')
    return True


def _directory(path):
    if not path.is_absolute() or not path.name or '..' in path.parts or path.anchor.startswith(('\\\\', '//')):
        raise ValueError('INVALID_WATCH_PATH')
    for p in (*reversed(path.parents), path):
        _plain(p, directory=True)
    return path


def _home(target):
    return _directory(target / 'ops' / 'overview-watch')


def _read(path):
    _plain(path)
    data = path.read_bytes()
    doc = json.loads(data)
    if hashlib.sha256(_bytes(doc['value'])).hexdigest() != doc['check']:
        raise ValueError('WATCH_STATE_CHANGED')
    return doc['value']


def _put(path, value, *, html=False):
    _directory(path.parent)
    present = _plain(path, optional=True)
    if html:
        if present and not path.read_bytes().startswith(PAGE.encode()):
            raise ValueError('STATUS_PAGE_CHANGED')
        data = value.encode()
    else:
        data = _bytes(dict(value=value, check=hashlib.sha256(_bytes(value)).hexdigest()))
    if len(data) > LIMIT:
        raise ValueError('WATCH_STATE_TOO_LARGE')
    tmp = path.with_name('.watch-' + secrets.token_hex(12))
    with tmp.open('xb') as stream:
        stream.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _lock(path):
    # Keep an open OS lock. The OS releases it on exit, including a crash.
    _plain(path)
    with path.open('r+b') as handle:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('WATCH_BUSY') from None
        yield


def _active(home):
    try:
        with _lock(home / 'worker.lock'):
            return False
    except ValueError as exc:
        if str(exc) != 'WATCH_BUSY':
            raise
        return True


def _status(home):
    state = _read(home / 'status.json')
    state['active'] = _active(home)
    if not state['active'] and state['status'] not in ('error', 'stopped'):
        state['status'] = 'offline'
    return state


def _publish(target, state, status, error=''):
    state.update(status=status, at=_now(), error=error, pid=os.getpid())
    _put(_home(target) / 'status.json', state)
    # No scripts, imported assets, customer paths, file names or error text.
    last = datetime.fromisoformat(state['last_success']).isoformat(timespec='seconds')
    hint = '请让总控核实权限、原文件和磁盘状态，保留上一版总览。' if error else ''
    page = PAGE + f"""<html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>总览更新状态</title><h1>{LABEL[status]} {error}</h1>
<p>最近成功生成总览 {last}。{hint}</p>
<p>最近状态 {state['at']}。超过 90 秒未更新，可能已经离线。请刷新本页，或让总控检查进程。</p>
<a href="overview.html">返回项目总览</a></html>"""
    _put(target / 'docs' / 'overview-status.html', page, html=True)


def _tool(name):
    path = HERE / ('configure' + name + '.py')
    _plain(path)
    return runpy.run_path(str(path))


def _session(target):
    home = _home(target)
    plan = _read(home / 'binding.json')
    if (plan.get('target') != str(target) or plan['options'].get('watch') is not True
            or plan['options'].get('overview') is not True):
        raise ValueError('WATCH_NOT_CONFIRMED')
    core = _tool('')
    core['recheck'](target, plan, kit=True)
    core['prepare_runtime'](target)
    return plan, _tool('_refresh'), core['recheck']


def _stamps(home):
    stats = []
    for name in ('binding.json', 'snapshot.json'):
        path = home / name
        _plain(path)
        info = path.lstat()
        stats.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return stats


def _worker(target, interval, *, once=False, ticket=None):
    home = _home(target)
    with _lock(home / 'worker.lock'):
        state = _read(home / 'status.json')
        state['interval'] = interval
        if not once and _read(home / 'command.json') != dict(action='run', ticket=ticket):
            raise ValueError('WATCH_START_CANCELLED')
        try:
            plan, tools, recheck = _session(target)
            baseline = _read(home / 'snapshot.json')
            write_lock = _tool('_decisions')['write_lock']
            binding = _read(home / 'binding.json')
            stamps = _stamps(home)
            _publish(target, state, 'running')
        except Exception as exc:
            _publish(target, state, 'error', _error(exc))
            raise
        pending = None
        due = heartbeat = 0
        last_error = ''
        while True:
            now = time.monotonic()
            if not once:
                cmd = _read(_home(target) / 'command.json')
                if cmd['ticket'] != ticket or cmd['action'] == 'stop':
                    _publish(target, state, 'stopped', last_error)
                    return
                paused = cmd['action'] == 'pause'
                if paused != (state['status'] == 'paused'):
                    pending = None
                    due = 0
                    _publish(target, state, 'paused' if paused else 'running', last_error)
                if paused or now < due:
                    if now >= heartbeat:
                        _publish(target, state, state['status'], last_error)
                        heartbeat = now + 30
                    time.sleep(0.5)
                    continue
            try:
                # Bind to the original consent. Recheck policies inside snapshot.
                if stamps != _stamps(home):
                    if _read(home / 'binding.json') != binding or _read(home / 'snapshot.json') != baseline:
                        raise ValueError('WATCH_STATE_CHANGED')
                    stamps = _stamps(home)
                with write_lock(target):
                    current = tools['snapshot'](target, plan, baseline)
                    current = json.loads(_bytes(current))
                    if current == baseline:
                        pending = None
                    elif once or pending == current:
                        _publish(target, state, 'updating')
                        recheck(target, plan, kit=True)
                        result = tools['refresh'](target, plan, baseline, current)
                        if result.get('ok') is not True:
                            raise ValueError('REFRESH_FAILED')
                        fresh = json.loads(_bytes(result['snapshot']))
                        _put(home / 'snapshot.json', fresh)
                        baseline = fresh
                        stamps = _stamps(home)
                        pending = None
                        if result['changed']:
                            state['last_success'] = _now()
                            state['updates'] += 1
                    else:
                        pending = current
                last_error = ''
                if once or state['status'] != 'running' or now >= heartbeat:
                    _publish(target, state, 'stopped' if once else 'running')
                    heartbeat = time.monotonic() + 30
                if once:
                    return
                due = time.monotonic() + interval
            except BlockingIOError:
                if once:
                    raise ValueError('WORKSPACE_BUSY') from None
                due = time.monotonic() + interval
            except Exception as exc:
                pending = None
                last_error = _error(exc)
                _publish(target, state, 'error', last_error)
                if once:
                    raise
                due = time.monotonic() + max(interval, 10)


def _start(target, interval):
    home = _home(target)
    ticket = secrets.token_hex(12)
    _put(home / 'command.json', dict(action='run', ticket=ticket))
    flags = (dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
             if os.name == 'nt' else dict(start_new_session=True))
    cmd = [sys.executable, '-I', '-B', '-X', 'utf8', str(HERE / 'configure_watch.py'),
           '_serve', '--target', str(target), '--ticket', ticket, '--interval', str(interval)]
    env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR', 'COMSPEC', 'PATHEXT') if k in os.environ}
    child = subprocess.Popen(cmd, cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, env=env, **flags)
    try:
        until = time.monotonic() + 20
        while child.poll() is None and time.monotonic() < until:
            state = _read(home / 'status.json')
            if state['pid'] == child.pid and state['status'] in ('running', 'updating'):
                return dict(state, active=True)
            time.sleep(0.1)
        raise ValueError(_read(home / 'status.json').get('error') or 'WATCH_START_FAILED')
    except BaseException:
        _put(home / 'command.json', dict(action='stop', ticket=ticket))
        try:
            child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            child.terminate()
            child.wait(timeout=10)
        raise


def control(target, action, interval=DEFAULT):
    home = _home(target)
    if action == 'status':
        return _status(home)
    with _lock(home / 'control.lock'):
        active = _active(home)
        if action in ('start', 'scan'):
            if active:
                raise ValueError('WATCH_ALREADY_ACTIVE')
            if action == 'start':
                return _start(target, interval)
            _worker(target, interval, once=True)
            return _status(home)
        if not active:
            if action == 'stop':
                return _status(home)
            raise ValueError('WATCH_NOT_RUNNING')
        cmd = _read(home / 'command.json')
        cmd['action'] = dict(stop='stop', pause='pause', resume='run')[action]
        _put(home / 'command.json', cmd)
        until = time.monotonic() + 30
        while time.monotonic() < until:
            state = _status(home)
            if action == 'stop' and not state['active']:
                return state
            if state['active'] and state['status'] in {'pause': ['paused'], 'resume': ['running', 'updating']}.get(action, []):
                return state
            time.sleep(0.1)
        raise ValueError('WATCH_COMMAND_PENDING')


def install(target, plan, knowledge):
    opts = plan['options']
    if opts.get('watch') is not True or opts.get('overview') is not True:
        raise ValueError('WATCH_NOT_CONFIRMED')
    bound = {k: plan[k] for k in FIELDS if k in plan}
    bound['options'] = {k: opts[k] for k in ('excludes', 'overview', 'watch', 'sources',
                                             'remove', 'group') if k in opts}
    # A missing flag is never permission to add or display decision records.
    bound['options']['decisions'] = opts.get('decisions') is True
    if bound['target'] != str(target):
        raise ValueError('WATCH_TARGET_MISMATCH')
    with _tool('_decisions')['write_lock'](target):
        initial = _tool('_refresh')['snapshot'](target, plan, managed=knowledge['managed'])
    home = _directory(target / 'ops') / 'overview-watch'
    home.mkdir(mode=0o700)
    (home / '.gitignore').write_bytes(b'*\n')
    for name in ('worker.lock', 'control.lock'):
        (home / name).write_bytes(b'0')
    _put(home / 'binding.json', bound)
    _put(home / 'snapshot.json', initial)
    _publish(target, dict(updates=0, interval=DEFAULT, last_success=_now()), 'starting')
    return dict(control(target, 'start'), enabled=True, ok=True,
                path=str(target / 'docs' / 'overview-status.html'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=['status', 'start', 'stop', 'pause', 'resume', 'scan', '_serve'])
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--interval', type=int, default=DEFAULT)
    parser.add_argument('--ticket', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if not sys.flags.isolated:
            raise ValueError('USE_ISOLATED_PYTHON')
        target = _directory(args.target.absolute())
        if not DEFAULT <= args.interval <= 3600:
            raise ValueError('INVALID_INTERVAL')
        if args.action == '_serve':
            if not args.ticket:
                raise ValueError('MISSING_START_TICKET')
            _worker(target, args.interval, ticket=args.ticket)
            return 0
        result = dict(control(target, args.action, args.interval), ok=True)
        code = 0
    except Exception as exc:
        result = dict(ok=False, error=_error(exc))
        code = 2
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())

