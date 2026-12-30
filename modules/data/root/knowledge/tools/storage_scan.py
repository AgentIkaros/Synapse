"""空间盘点：只读文件元数据（不读内容），不跟随符号链接/联接点，不进禁区。

每次运行有时间预算；没扫完就把进度存到 knowledge/generated/storage-state.json，下次接着扫；
全部扫完一轮才更新正式结果 knowledge/generated/storage.json（还没有正式结果时先写一份 complete=false 的部分结果）。
上一轮完整结果另存 storage-prev.json，用来算增长。
用法：
  storage_scan.py [--budget-s 60]   扫描，打印一行统计 JSON
  storage_scan.py --summary         给智能体看的摘要（≤20 行）
  公共选项：--root <目录>  --json
"""
import argparse
import heapq
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scanlib import (Guard, atomic_write_json, find_root, is_link_entry, norm_path, now_iso,  # noqa: E402
                       posix, read_json, scan_config, utf8_stdout)

SCHEMA_VERSION = 1
DEPTH = 3
TOP_FILES = 20
TOP_GROWTH = 10
DIRS_CAP = 1000
THROTTLE_EVERY = 200
GEN = 'knowledge/generated'


def out_paths(root):
    g = Path(root) / GEN
    return g / 'storage.json', g / 'storage-state.json', g / 'storage-prev.json'


def storage_roots(root, cfg, guard):
    """存在、不在禁区、互不包含的盘点根（绝对路径）。"""
    roots = []
    for r in cfg.get('storage_roots') or ['.']:
        p = norm_path(r)
        p = Path(os.path.abspath(p if p.is_absolute() else Path(root) / p))
        if p.is_dir() and not guard.denied(p, True):
            roots.append(p)
    roots.sort(key=lambda p: len(str(p)))
    keep = []
    for p in roots:
        k = os.path.normcase(str(p))
        if not any(k == os.path.normcase(str(q)) or k.startswith(os.path.normcase(str(q)).rstrip('\\/') + os.sep) for q in keep):
            keep.append(p)
    return keep


def dir_key(root, d):
    """目录聚合键：相对根，截到 3 层；根外的目录用绝对路径（同样截 3 层）。"""
    try:
        rel = posix(os.path.relpath(d, root))
    except ValueError:
        rel = '..'
    if rel.startswith('..'):
        parts = posix(d).split('/')
        return '/'.join(parts[:DEPTH + 1])
    if rel == '.':
        return '.'
    return '/'.join(rel.split('/')[:DEPTH])


def fresh_state(root, roots):
    return {'schema_version': SCHEMA_VERSION, 'started_at': now_iso(), 'roots': [posix(r) for r in roots],
            'pending': [str(r) for r in roots], 'agg': {}, 'largest': [], 'total_bytes': 0, 'total_files': 0,
            'errors': 0, 'runs': 0}


def build_result(state, complete, prev):
    agg = state['agg']
    dirs = sorted(({'path': k, 'bytes': v[0], 'files': v[1]} for k, v in agg.items()), key=lambda x: (-x['bytes'], x['path']))
    growth = []
    if prev and prev.get('complete'):
        before = {d['path']: d['bytes'] for d in prev.get('dirs') or []}
        deltas = [{'path': k, 'bytes': v[0], 'delta': v[0] - before.get(k, 0)} for k, v in agg.items()]
        growth = sorted((g for g in deltas if g['delta'] > 0), key=lambda g: (-g['delta'], g['path']))[:TOP_GROWTH]
    largest = [{'path': p, 'bytes': b} for b, p in sorted(state['largest'], reverse=True)]
    return {'schema_version': SCHEMA_VERSION, 'generated_at': now_iso(), 'complete': complete,
            'total_bytes': state['total_bytes'], 'total_files': state['total_files'],
            'dirs': dirs[:DIRS_CAP], 'largest_files': largest, 'growth': growth, 'errors': state['errors']}


def scan(root, budget_s=60, throttle=None):
    """扫到时间预算用完或全部扫完。返回 {'complete', 'total_bytes', 'total_files', 'pending', 'seconds', ...}。"""
    t0 = time.monotonic()
    root = Path(root).resolve()
    _, cfg, guard_cfg = scan_config(root)
    guard = Guard(root, guard_cfg)
    result_p, state_p, prev_p = out_paths(root)
    roots = storage_roots(root, cfg, guard)
    state = read_json(state_p)
    if not (isinstance(state, dict) and state.get('schema_version') == SCHEMA_VERSION
            and state.get('roots') == [posix(r) for r in roots] and isinstance(state.get('pending'), list)):
        state = fresh_state(root, roots)
    state['runs'] = state.get('runs', 0) + 1
    agg, largest, pending = state['agg'], state['largest'], state['pending']
    heapq.heapify(largest)
    since_throttle = 0
    stopped = False
    done_dirs = 0
    while pending:
        if done_dirs and time.monotonic() - t0 >= budget_s:     # 每次至少扫一个目录，保证有进展
            stopped = True
            break
        if throttle and since_throttle >= THROTTLE_EVERY:
            since_throttle = 0
            if throttle():
                stopped = True
                break
        d = pending.pop()
        done_dirs += 1
        key = dir_key(root, d)
        try:
            it = os.scandir(d)
        except OSError:
            state['errors'] += 1
            continue
        subdirs = []
        with it:
            for e in it:
                since_throttle += 1
                try:
                    if is_link_entry(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if not guard.denied(e.path, True):
                            subdirs.append(e.path)
                        continue
                    if guard.denied(e.path):
                        continue
                    size = e.stat(follow_symlinks=False).st_size
                except OSError:
                    state['errors'] += 1
                    continue
                a = agg.setdefault(key, [0, 0])
                a[0] += size
                a[1] += 1
                state['total_bytes'] += size
                state['total_files'] += 1
                item = [size, _rel_file(root, e.path)]
                if len(largest) < TOP_FILES:
                    heapq.heappush(largest, item)
                elif size > largest[0][0]:
                    heapq.heapreplace(largest, item)
        pending.extend(sorted(subdirs, reverse=True))
    complete = not pending
    prev = read_json(result_p)
    if complete:
        if isinstance(prev, dict) and prev.get('complete'):
            atomic_write_json(prev_p, prev)
        else:
            prev = read_json(prev_p)
        atomic_write_json(result_p, build_result(state, True, prev))
        try:
            state_p.unlink()
        except FileNotFoundError:
            pass
    else:
        atomic_write_json(state_p, state)
        if not (isinstance(prev, dict) and prev.get('complete')):
            atomic_write_json(result_p, build_result(state, False, None))
    return {'complete': complete, 'stopped': stopped, 'total_bytes': state['total_bytes'], 'total_files': state['total_files'],
            'pending_dirs': len(pending), 'errors': state['errors'], 'runs': state['runs'],
            'seconds': round(time.monotonic() - t0, 3)}


def _rel_file(root, path):
    try:
        rel = posix(os.path.relpath(path, root))
    except ValueError:
        return posix(path)
    return posix(path) if rel.startswith('..') else rel


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if abs(n) < 1024 or unit == 'TB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024
    return str(n)


def summary(root):
    result_p, state_p, _ = out_paths(root)
    data = read_json(result_p)
    if not isinstance(data, dict):
        return None
    head = f"空间盘点（{'完整' if data.get('complete') else '部分结果，未扫完'}，{data.get('generated_at', '?')}）：" \
           f"总 {human(data.get('total_bytes', 0))}，{data.get('total_files', 0)} 个文件，错误 {data.get('errors', 0)}"
    if state_p.is_file() and data.get('complete'):
        head += '；新一轮在进行'
    lines = [head, '最大目录（3 层内聚合）：']
    lines += [f"  {d['path']}  {human(d['bytes'])}（{d['files']}）" for d in (data.get('dirs') or [])[:10]]
    if data.get('growth'):
        lines.append('增长最多：')
        lines += [f"  {g['path']}  +{human(g['delta'])}" for g in data['growth'][:3]]
    if data.get('largest_files'):
        lines.append('最大文件：')
        lines += [f"  {f['path']}  {human(f['bytes'])}" for f in data['largest_files'][:3]]
    return '\n'.join(lines[:20])


def main(argv=None):
    ap = argparse.ArgumentParser(description='空间盘点')
    ap.add_argument('--root')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--budget-s', type=float, default=60)
    ap.add_argument('--summary', action='store_true')
    a = ap.parse_args(argv)
    utf8_stdout()
    root = norm_path(a.root).resolve() if a.root else find_root()
    if a.summary:
        if a.json:
            data = read_json(out_paths(root)[0])
            if data is None:
                print('还没有空间盘点结果，先运行 storage_scan.py', file=sys.stderr)
                return 1
            print(json.dumps(data, ensure_ascii=False))
            return 0
        text = summary(root)
        if text is None:
            print('还没有空间盘点结果，先运行 storage_scan.py', file=sys.stderr)
            return 1
        print(text)
        return 0
    print(json.dumps(scan(root, a.budget_s), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f'storage_scan 出错：{type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(2)
