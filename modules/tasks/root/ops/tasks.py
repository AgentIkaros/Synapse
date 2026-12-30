#!/usr/bin/env python3
"""定时待办：按“几点之前应该做完”记，不按“几点去做”。醒来、每轮开始、做完一件事时先看 due。

用法（<根> = 往上找到含 project.json 的目录；数据 <根>/ops/tasks.jsonl）：
  python -I ops/tasks.py add --due <时间> --what <做什么> [--earliest <时间>] [--owner <谁>]
  python -I ops/tasks.py done <id> [--note 说明]
  python -I ops/tasks.py skip <id> --reason 原因
  python -I ops/tasks.py due [--owner X] [--brief] [--json]
  python -I ops/tasks.py list [--all] [--json]
  python -I ops/tasks.py board
时间写法：2026-11-23T07:00Z、2026-11-23T07:00:00Z、2026-11-23 07:00（按 UTC）、+30m、+2h、+1d。存储一律 UTC ISO。
每行一个任务：{id(t-YYYYMMDD-NNN), due, earliest, owner, what, status(todo|done|skipped), done_at, note, created_at}。
due 列出 status=todo 且（earliest 或 due）≤ 现在的；晚了也要补做，做完写 done。
改动时加锁、整文件原子重写；done/skipped 超过 7 天的在任何一次写入时挪到 tasks-archive.jsonl。
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ARCHIVE_DAYS = 7


class Fail(Exception):
    pass


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return d.parent


def utcnow():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def from_iso(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def parse_time(s, now=None):
    now = now or utcnow()
    t = s.strip()
    m = re.fullmatch(r'\+(\d+)\s*([mhd])', t, re.I)
    if m:
        n, u = int(m.group(1)), m.group(2).lower()
        return now + {'m': timedelta(minutes=n), 'h': timedelta(hours=n), 'd': timedelta(days=n)}[u]
    m = re.fullmatch(r'(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)(?::(\d\d))?\s*(Z|UTC|[+-]\d\d:?\d\d)?', t, re.I)
    if m:
        y, mo, d, h, mi = (int(x) for x in m.group(1, 2, 3, 4, 5))
        sec = int(m.group(6) or 0)
        try:
            dt = datetime(y, mo, d, h, mi, sec, tzinfo=timezone.utc)
        except ValueError:
            raise Fail(f'时间不对：{s}')
        tz = (m.group(7) or 'Z').upper()
        if tz not in ('Z', 'UTC'):
            sign = 1 if tz[0] == '+' else -1
            hh, mm = int(tz[1:3]), int(tz[-2:])
            dt -= sign * timedelta(hours=hh, minutes=mm)
        return dt
    raise Fail(f'看不懂的时间：{s}（写 2026-11-23T07:00Z、2026-11-23 07:00 或 +2h/+30m/+1d）')


class DirLock:
    def __init__(self, path, timeout=15, stale_s=60):
        self.path, self.timeout, self.stale_s = Path(path), timeout, stale_s

    def __enter__(self):
        end = time.time() + self.timeout
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale_s:
                        os.rmdir(self.path)
                        continue
                except OSError:
                    pass
                if time.time() > end:
                    raise Fail(f'拿不到锁 {self.path}（确认没人在用后删掉这个空目录）')
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


class Store:
    def __init__(self, root):
        self.root = root
        self.ops = root / 'ops'
        self.path = self.ops / 'tasks.jsonl'
        self.archive = self.ops / 'tasks-archive.jsonl'
        self.lock = self.ops / '.tasks.lock'

    def load(self):
        if not self.path.exists():
            return []
        out = []
        for i, ln in enumerate(self.path.read_text(encoding='utf-8-sig').splitlines(), 1):
            if not ln.strip():
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                raise Fail(f'{self.path} 第 {i} 行不是 JSON，先修好')
        return out

    def save(self, tasks, now):
        """原子重写；顺手把 7 天前完成/跳过的挪进归档。调用方持锁。"""
        keep, old = [], []
        cutoff = now - timedelta(days=ARCHIVE_DAYS)
        for t in tasks:
            if t.get('status') in ('done', 'skipped') and t.get('done_at') and from_iso(t['done_at']) < cutoff:
                old.append(t)
            else:
                keep.append(t)
        if old:
            with open(self.archive, 'a', encoding='utf-8', newline='\n') as f:
                for t in old:
                    f.write(json.dumps(t, ensure_ascii=False) + '\n')
        tmp = self.path.with_name(self.path.name + '.tmp')
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            for t in keep:
                f.write(json.dumps(t, ensure_ascii=False) + '\n')
        os.replace(tmp, self.path)
        return len(old)


def ready_at(t):
    times = [from_iso(t['due'])]
    if t.get('earliest'):
        times.append(from_iso(t['earliest']))
    return min(times)


def short(s, n):
    return re.sub(r'\s+', ' ', s or '').strip()[:n]


def hm(s):
    return s[:16].replace('T', ' ') + 'Z' if s else ''


def line(t, now=None):
    tail = ''
    if now and t['status'] == 'todo' and from_iso(t['due']) < now:
        tail = f'  逾期 {int((now - from_iso(t["due"])).total_seconds() // 60)} 分钟'
    owner = f'[{t["owner"]}] ' if t.get('owner') else ''
    st = '' if t['status'] == 'todo' else f'  ({t["status"]} {hm(t.get("done_at"))}{" " + t["note"] if t.get("note") else ""})'
    return f'{t["id"]}  应完成 {hm(t["due"])}  {owner}{t["what"]}{tail}{st}'


def find(tasks, tid):
    for t in tasks:
        if t['id'] == tid:
            return t
    raise Fail(f'没有这条待办：{tid}')


def cloud_guard(root, texts, rel, target=None):
    """开了协作、待办表又在协作区里时，写进待办的文字先过上云检查。cloudsafe.py 找不到（旧项目）就跳过。"""
    tools = Path(root) / 'knowledge' / 'tools'
    if not (tools / 'cloudsafe.py').is_file():
        return
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    try:
        import cloudsafe
    except Exception:  # noqa: BLE001
        return
    cloudsafe.guard(texts, rel, root, target=target, exc=Fail)


def cmd_add(st, a):
    cloud_guard(st.root, [a.what, a.owner], 'ops/tasks.jsonl', target=st.path)
    now = utcnow()
    due = parse_time(a.due, now)
    earliest = parse_time(a.earliest, now) if a.earliest else None
    if earliest and earliest > due:
        raise Fail('最早可做时间晚于应完成时间')
    if not a.what.strip():
        raise Fail('--what 不能空')
    with DirLock(st.lock):
        tasks = st.load()
        prefix = f't-{now.strftime("%Y%m%d")}-'
        n = max([int(t['id'][len(prefix):]) for t in tasks if t['id'].startswith(prefix)
                 and t['id'][len(prefix):].isdigit()] + [0]) + 1
        t = {'id': f'{prefix}{n:03d}', 'due': iso(due), 'earliest': iso(earliest) if earliest else None,
             'owner': a.owner or '', 'what': a.what.strip(), 'status': 'todo', 'done_at': None, 'note': '',
             'created_at': iso(now)}
        tasks.append(t)
        st.save(tasks, now)
    print(f'已记 {t["id"]}：应完成 {hm(t["due"])}  {t["what"]}')
    return 0


def finish(st, tid, status, note):
    cloud_guard(st.root, [note], 'ops/tasks.jsonl', target=st.path)
    now = utcnow()
    with DirLock(st.lock):
        tasks = st.load()
        t = find(tasks, tid)
        if t['status'] != 'todo':
            raise Fail(f'{tid} 已是 {t["status"]}')
        t['status'], t['done_at'], t['note'] = status, iso(now), note or ''
        late = (now - from_iso(t['due'])).total_seconds() // 60
        st.save(tasks, now)
    word = '已做' if status == 'done' else '已跳过'
    print(f'{tid} {word}' + (f'（迟 {int(late)} 分钟）' if status == 'done' and late > 0 else ''))
    return 0


def todo_due(tasks, now, owner=None):
    out = [t for t in tasks if t['status'] == 'todo' and ready_at(t) <= now and (not owner or t.get('owner') == owner)]
    return sorted(out, key=lambda t: t['due'])


def cmd_due(st, a):
    now = utcnow()
    rows = todo_due(st.load(), now, a.owner)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False))
    elif a.brief:
        if rows:
            print(f'到期待办 {len(rows)} 条（最早：{short(rows[0]["what"], 30)}，应完成 {hm(rows[0]["due"])}）')
    elif rows:
        for t in rows:
            print(line(t, now))
    else:
        print('没有到期待办')
    return 0


def cmd_list(st, a):
    now = utcnow()
    rows = st.load()
    if not a.all:
        rows = [t for t in rows if t['status'] == 'todo']
    rows = sorted(rows, key=lambda t: t['due'])
    if a.json:
        print(json.dumps(rows, ensure_ascii=False))
    elif rows:
        for t in rows:
            print(line(t, now))
    else:
        print('没有待办')
    return 0


def cmd_board(st, a):
    now = utcnow()
    tasks = st.load()
    if not tasks:
        print('没有待办')
        return 0
    groups = {}
    for t in tasks:
        groups.setdefault(t.get('owner') or '（未指定）', []).append(t)
    for owner in sorted(groups):
        ts = groups[owner]
        c = {s: sum(1 for t in ts if t['status'] == s) for s in ('todo', 'done', 'skipped')}
        print(f'{owner}：待做 {c["todo"]}，已做 {c["done"]}，跳过 {c["skipped"]}')
        for t in sorted([t for t in ts if t['status'] == 'todo'], key=lambda t: t['due'])[:3]:
            print('  ' + line(t, now))
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', newline='\n')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace', newline='\n')
    except Exception:  # noqa: BLE001
        pass
    p = argparse.ArgumentParser(description='定时待办')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('add')
    s.add_argument('--due', required=True)
    s.add_argument('--what', required=True)
    s.add_argument('--earliest', default='')
    s.add_argument('--owner', default='')
    s = sub.add_parser('done')
    s.add_argument('id')
    s.add_argument('--note', default='')
    s = sub.add_parser('skip')
    s.add_argument('id')
    s.add_argument('--reason', required=True)
    s = sub.add_parser('due')
    s.add_argument('--owner', default='')
    s.add_argument('--brief', action='store_true')
    s.add_argument('--json', action='store_true')
    s = sub.add_parser('list')
    s.add_argument('--all', action='store_true')
    s.add_argument('--json', action='store_true')
    sub.add_parser('board')
    a = p.parse_args(argv)
    st = Store(find_root())
    try:
        st.ops.mkdir(parents=True, exist_ok=True)
        if a.cmd == 'add':
            return cmd_add(st, a)
        if a.cmd == 'done':
            return finish(st, a.id, 'done', a.note)
        if a.cmd == 'skip':
            return finish(st, a.id, 'skipped', a.reason)
        return {'due': cmd_due, 'list': cmd_list, 'board': cmd_board}[a.cmd](st, a)
    except Fail as e:
        sys.stderr.write(f'tasks.py：{e}\n')
        return 1


if __name__ == '__main__':
    sys.exit(main())
