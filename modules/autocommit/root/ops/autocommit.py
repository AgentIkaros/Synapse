#!/usr/bin/env python3
"""显式本地提交，不初始化仓库、不配置身份、不推送。用法见模块 README。

  python -I ops/autocommit.py done --line NAME --what TEXT [--task NAME]
  python -I ops/autocommit.py snapshot --what TEXT
  python -I ops/autocommit.py daily
  python -I ops/autocommit.py undo [--to COMMIT]
  python -I ops/autocommit.py list
  python -I ops/autocommit.py status [--brief] [--json]
"""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SYNCED = ('onedrive', 'sharepoint', 'dropbox', 'google drive', 'googledrive', 'icloud')
STATE = ROOT / 'ops' / 'autocommit' / 'state.json'
TRAILER = 'autocommit: '


def pconf():
    conf = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
    if not isinstance(conf, dict):
        raise ValueError('project.json 无效')
    return conf


def settings():
    raw = pconf().get('autocommit', True)
    c = raw if isinstance(raw, dict) else {'enabled': raw}
    enabled, limit = c.get('enabled', True), c.get('max_file_mb', 20)
    if type(enabled) is not bool or type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0:
        raise ValueError('autocommit 配置无效，enabled 应为布尔值，max_file_mb 应为正数')
    return {'enabled': enabled, 'max_file_mb': limit}


def git(*args, check=False, input=None):
    # 保留 Git 自身的忽略规则、身份设置和钩子，不推断或写入身份。
    literal = ['--literal-pathspecs'] if args[0] in ('add', 'restore') else []
    p = subprocess.run(['git', '--no-optional-locks', *literal, '-C', str(ROOT),
                        '-c', 'user.useConfigOnly=true', *args],
                       capture_output=True, input=input, stdin=subprocess.DEVNULL if input is None else None)
    if check and p.returncode:
        raise RuntimeError(f'git {args[0]} 失败（{p.returncode}），请核对本地仓库状态')
    return p.returncode, p.stdout.decode('utf-8').rstrip('\r\n')


def read(*args):
    return git(*args, check=True)[1]


def why_skip():
    if not settings()['enabled']:
        return '自动提交关着（project.json 的 autocommit）'
    if any(part.lower().startswith(SYNCED) for part in ROOT.resolve().parts):
        return '项目在云同步目录里，不用 git'
    if any(k in os.environ for k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR',
                                     'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES',
                                     'GIT_NAMESPACE', 'GIT_CONFIG_PARAMETERS', 'GIT_CONFIG_COUNT')):
        return '存在重定向 Git 环境变量，请从独立的项目仓库重试'
    try:
        rc, top = git('rev-parse', '--show-toplevel')
        if rc != 0 or not top:
            return '项目不在 git 仓库里'
        if Path(top).resolve() != ROOT:
            return '仓库根与项目根不同，拒绝在父仓中操作'
        local = ROOT / '.git'
        if (local.resolve() != local or Path(read('rev-parse', '--absolute-git-dir')).resolve() != local
                or (ROOT / read('rev-parse', '--git-common-dir')).resolve() != local):
            return '需要独立的项目仓库，不支持共享仓库或外部 Git 目录'
    except OSError:
        return 'git 不可用'
    return None


def require_repo():
    reason = why_skip()
    if reason:
        raise RuntimeError(reason)
    for marker in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply',
                   'sequencer', 'index.lock'):
        if (ROOT / '.git' / marker).exists():
            raise RuntimeError(f'仓库有未结束的操作（{marker}），请先人工处理')


def ensure_identity():
    for key in ('GIT_AUTHOR_IDENT', 'GIT_COMMITTER_IDENT'):
        if git('var', key)[0]:
            raise RuntimeError('缺少可用的 Git 提交身份，请自行确认；未修改配置')


def names(*args):
    data = read(*args)
    if not data:
        return []
    if not data.endswith('\0'):
        raise RuntimeError('Git 返回的路径清单不完整')
    return data[:-1].split('\0')


def safe_path(name):
    rel = Path(name)
    if not name or rel.is_absolute() or '..' in rel.parts or rel.drive or rel.anchor:
        raise RuntimeError('无法确认项目内相对路径')
    path = ROOT / rel
    if (path.resolve() != path or path.is_symlink() or path == STATE.parent or STATE.parent in path.parents
            or (ROOT / '.git') in path.parents):
        raise RuntimeError(f'拒绝链接、内部状态或仓库元数据路径：{name!r}')
    return path


def check_paths(paths):
    conf = pconf()
    denied = [(ROOT / p).resolve() for p in (conf.get('guard') or {}).get('deny_paths', [])]
    limit = settings()['max_file_mb']
    large = []
    for name in sorted(paths):
        p = safe_path(name)
        if any(p == d or d in p.parents for d in denied):
            raise RuntimeError('有改动位于项目禁区，未处理')
        try:
            size = p.lstat().st_size
        except FileNotFoundError:
            continue  # 候选删除项
        if not p.is_file():
            raise RuntimeError(f'非普通文件或嵌套仓库：{name!r}')
        if size > limit * 1024 * 1024:
            large.append(name)
    if large:
        raise RuntimeError(f'超过 {limit:g} MiB，停止整批操作：{large!r}')


def staged():
    return set(names('diff', '--cached', '--no-renames', '--name-only', '-z', '--'))


def changes():
    require_repo()
    if staged():
        raise RuntimeError('已有暂存或部分暂存内容，请先自行处理；未动暂存区')
    for entry in names('ls-files', '-v', '-z'):
        if not entry.startswith('H '):
            raise RuntimeError('存在跳过检查、稀疏检出或冲突的文件，无法确认完整性')
    files = set()
    for row in names('status', '--porcelain=v1', '--no-renames', '--untracked-files=all',
                     '--ignore-submodules=none', '-z'):
        if row[:3] not in (' M ', ' D ', '?? '):
            raise RuntimeError(f'存在暂存、类型变更或无法处理的状态：{row[:2]!r}')
        files.add(row[3:])
    check_paths(files)
    return files


def path_input(paths):
    return b''.join(name.encode('utf-8') + b'\0' for name in sorted(paths))


def commit_index(kind, subject, body, paths):
    require_repo()
    if staged() != paths or git('diff', '--quiet', '--ignore-submodules=none', '--')[0]:
        raise RuntimeError('暂存集合或工作区发生变化，停止提交')
    if names('ls-files', '--others', '--exclude-standard', '-z'):
        raise RuntimeError('尚有未跟踪文件，停止提交')
    msg = subject.strip() + ('\n\n' + body.strip() if body.strip() else '') + f'\n\n{TRAILER}{kind}'
    tree = read('write-tree')
    git('commit', '-q', '-m', msg, check=True)
    sha = resolve_commit('HEAD')
    if read('rev-parse', f'{sha}^{{tree}}') != tree or changes():
        raise RuntimeError(f'提交 {sha} 后一致性检查失败，请人工检查')
    return {'committed': True, 'commit': sha, 'kind': kind}


def commit(kind, subject, body=''):
    files = changes()
    if not files:
        return {'committed': False, 'clean': True, 'skipped': '没有改动，不提交'}
    ensure_identity()
    if changes() != files:
        raise RuntimeError('准备期间工作区变化，停止提交')
    try:
        git('add', '-A', '--pathspec-from-file=-', '--pathspec-file-nul', input=path_input(files), check=True)
        return commit_index(kind, subject, body, files)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError(f'{exc}。可能已暂存或提交，请查看 git status 和 git log；未自动撤销') from exc


def report(r):
    if r.get('committed'):
        s = f'已提交 {r["commit"]}（{r["kind"]}，只在本地）'
    else:
        s = f'没提交：{r.get("skipped")}'
    return '\n'.join([s] + [f'- {n}' for n in r.get('notes') or []])


def load_state():
    if STATE.resolve() != STATE or STATE.is_symlink():
        raise RuntimeError('本地快照记录不能是链接')
    try:
        st = json.loads(STATE.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(st, dict) or not isinstance(st.get('snapshots', []), list):
        raise ValueError('本地快照记录格式不正确')
    return st


def save_state(d):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=STATE.parent, encoding='utf-8', delete=False) as tmp:
        json.dump(d, tmp, ensure_ascii=False, indent=1)
        tmp.write('\n')
    os.replace(tmp.name, STATE)


def editable_state():
    require_repo()
    state = load_state()
    if git('check-ignore', '-q', '--', 'ops/autocommit/state.json')[0]:
        raise RuntimeError('请先在 .gitignore 中排除 ops/autocommit/，本机状态不能提交')
    return state


def today():
    return os.environ.get('AUTOCOMMIT_TODAY') or datetime.now().strftime('%Y-%m-%d')


def daily():
    st = editable_state()
    day = today()
    if st.get('last_daily') == day:
        return {'committed': False, 'skipped': '今天已经整理过'}
    r = commit('daily', f'每日整理：{day} 开工前留下的未提交改动', f'上次整理：{st.get("last_daily") or "（第一次）"}')
    st['last_daily'] = day
    save_state(st)
    return r


def autocommits(n=20):
    rc, out = git('log', f'-{n * 5}', '--format=%h%x09%cI%x09%s%x09%(trailers:key=autocommit,valueonly,separator=)', '--', '.')
    rows = []
    for ln in out.splitlines() if rc == 0 else []:
        parts = ln.split('\t')
        if len(parts) >= 4 and parts[3].strip():
            rows.append({'commit': parts[0], 'at': parts[1], 'subject': parts[2], 'kind': parts[3].strip()})
    return rows[:n]



def resolve_commit(value):
    sha = read('rev-parse', '--verify', '--end-of-options', f'{value}^{{commit}}')
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', sha):
        raise RuntimeError('没有可验证的提交')
    return sha


def snapshot(what):
    st = editable_state()
    r = commit('snapshot', f'改前快照：{what}')
    sha = resolve_commit('HEAD')
    if (not r.get('committed') and not r.get('clean')) or changes() or (r.get('committed') and r['commit'] != sha):
        raise RuntimeError('未完整记录改动，未登记快照')
    if not r.get('committed'):
        r['skipped'] = f'没有改动，不提交；当前提交 {sha} 记成快照点'
    st.setdefault('snapshots', []).append({'commit': sha, 'what': what, 'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
    st['snapshots'] = st['snapshots'][-50:]
    save_state(st)
    return r


def restore_plan(before, target):
    affected = set(names('diff', '--no-renames', '--name-only', '-z', before, target, '--'))
    if not affected:
        return affected
    check_paths(affected)
    # 目标可能重新引入一个现已忽略的文件；不允许覆盖本地副本。
    current = {}
    for row in names('ls-files', '--stage', '-z'):
        info, name = row.split('\t', 1)
        mode, oid, stage = info.split()
        if name in affected:
            if mode not in ('100644', '100755') or stage != '0':
                raise RuntimeError(f'不支持回退链接、子模块或冲突文件：{name!r}')
            current[name] = oid
    limit = settings()['max_file_mb'] * 1024 * 1024
    for row in names('ls-tree', '-r', '-l', '-z', target):
        info, name = row.split('\t', 1)
        if name not in affected:
            continue
        mode, kind, _, size = info.split()
        if mode not in ('100644', '100755') or kind != 'blob' or int(size) > limit:
            raise RuntimeError(f'目标含非普通文件或超限项，未回退：{name!r}')
    for name in sorted(affected):
        path = ROOT / name
        if name in current:
            # Git 的过滤器或换行转换可能让 clean 的磁盘文件仍与留底字节不同。
            if read('hash-object', '--no-filters', '--', name) != current[name]:
                raise RuntimeError(f'磁盘内容与留底字节不一致，未回退：{name!r}')
        elif path.exists() or path.is_symlink():
            raise RuntimeError(f'路径存在被忽略或未留底的内容，未回退：{name!r}')
    return affected


def undo(to=None):
    require_repo()
    if to is None:
        snaps = load_state().get('snapshots') or []
        if snaps:
            to = snaps[-1]['commit']
        else:
            found = [x for x in autocommits(50) if x['kind'] == 'snapshot']
            if not found:
                raise RuntimeError('没有“改前”快照可退（先 snapshot）')
            to = found[0]['commit']
    target = resolve_commit(to)  # 在留底前固定 HEAD 等相对目标。
    pre = commit('undo', f'退回前留底（准备退回到 {target}）')
    before = resolve_commit('HEAD')
    if (not pre.get("committed") and not pre.get("clean")) or changes() or (pre.get('committed') and pre.get('commit') != before):
        raise RuntimeError('存在未完整留底的改动，未回退')
    affected = restore_plan(before, target)
    if not affected:
        return {'committed': False, 'skipped': '已核对两个提交，文件相同，无需恢复'}
    ensure_identity()
    if changes() or resolve_commit('HEAD') != before:
        raise RuntimeError('恢复前仓库状态变化，未回退')
    try:
        git('restore', f'--source={target}', '--staged', '--worktree',
            '--pathspec-from-file=-', '--pathspec-file-nul', input=path_input(affected), check=True)
        if read('write-tree') != read('rev-parse', f'{target}^{{tree}}'):
            raise RuntimeError('恢复后的暂存树与目标不符')
        result = commit_index('undo', f'退回到快照 {target}', f'快照：{target}', affected)
    except (RuntimeError, OSError, ValueError) as exc:
        raise RuntimeError(f'{exc}。恢复可能未完成，检查工作区和暂存区；回退前提交 {before}') from exc
    result['notes'] = [f'退回前的改动已留底：{before}']
    return result


def status(brief=False):
    skip = why_skip()
    if skip:
        return {'enabled': False, 'text': skip}
    rc, last = git('log', '-1', '--format=%cI %h %s')
    ac = autocommits(1)
    st = load_state()
    return {'enabled': True, 'last_commit': last if rc == 0 and last else None, 'last_auto': ac[0] if ac else None,
            'last_daily': st.get('last_daily'),
            'text': '开着；上次提交 ' + (last.split(' ')[0] if rc == 0 and last else '（还没有）')}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='本地 git 自动提交（不推送）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('done')
    d.add_argument('--line', required=True)
    d.add_argument('--what', required=True)
    d.add_argument('--task', default='')
    s = sub.add_parser('snapshot')
    s.add_argument('--what', required=True)
    sub.add_parser('daily')
    u = sub.add_parser('undo')
    u.add_argument('--to')
    sub.add_parser('list')
    t = sub.add_parser('status')
    t.add_argument('--brief', action='store_true')
    t.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'done':
            r = commit('done', f'{a.line}：{a.what}', f'任务：{a.task}' if a.task else '')
        elif a.cmd == 'snapshot':
            r = snapshot(a.what)
        elif a.cmd == 'daily':
            r = daily()
        elif a.cmd == 'undo':
            r = undo(a.to)
        elif a.cmd == 'list':
            require_repo()
            rows = autocommits(20)
            print(f'自动提交 {len(rows)} 条（最近的在前）' if rows else '还没有自动提交')
            for x in rows:
                print(f'- {x["commit"]} {x["at"][:16]} [{x["kind"]}] {x["subject"]}')
            return 0
        else:
            st = status(a.brief)
            print(json.dumps(st, ensure_ascii=False) if a.json else ('自动提交：' + st['text']))
            return 0
        print(report(r))
        return 0
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as e:
        sys.stderr.write(f'autocommit.py：{e}\n')
        return 1


if __name__ == '__main__':
    sys.exit(main())
