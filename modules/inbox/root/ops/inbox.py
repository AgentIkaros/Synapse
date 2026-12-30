#!/usr/bin/env python3
"""收件箱：各线做完、卡住、要决定时给协调会话发一条通知；协调会话挂着等。

用法（<根> = 往上找到含 project.json 的目录；收件箱目录、唤醒状态、攒批秒数读 project.json 的 inbox）：
  python -I ops/inbox.py send --task T --status DONE|BLOCKED|NEED_DECISION|FAILED|PROGRESS --summary S [--file F] [--from 名字]
                               [--key 去重键] [--to 收件人] [--recommend 推荐项]
  python -I ops/inbox.py wait [--consumer coordinator] [--timeout-s N] [--once]
  python -I ops/inbox.py turn --kind user|event       每轮开头：记这一轮是谁发起的，打印这一轮该怎么报待决（见下）
  python -I ops/inbox.py ask --key K --question Q [--recommend R] [--task T]   总控自己要问用户的事，记进待决清单
  python -I ops/inbox.py answer --key K [--answer A] [--decision id]           用户答了：关掉这一项
  python -I ops/inbox.py pending [--all] [--json]     给用户的待决清单
  python -I ops/inbox.py unread [--consumer coordinator] [--brief] [--json]
  python -I ops/inbox.py digest [--date YYYYMMDD] [--show]
  python -I ops/inbox.py rotate
  python -I ops/inbox.py skip [--consumer coordinator]

数据：<根>/ops/inbox/inbox.jsonl，每行 {id, ts, task, status, summary, file, from}。
  游标 .cursor-<consumer> 记字节位置；超过 2 MB 时 send 先轮转进 archive/inbox-<YYYYMM>.jsonl。
外部共享文件：project.json 的 inbox.file 填一个文件路径（绝对路径，或相对项目根），通知就读写那个文件，
  用于多个项目共用一个收件箱、或者协调会话在别的项目里的情况。这时：
  - 那个文件不归本项目管：不轮转、不改写，只在末尾追加；它所在的目录必须已经存在。
  - 每行多带一个 project（本项目的通道名）。别的程序写进去的行只要有 ts、task、status、summary 就能读。
  - 游标、汇总、锁仍放在本项目的 inbox.dir 里。
  - 刚接到一个已有历史的文件上时，先跑一次 skip 把游标放到末尾，不然第一次 wait 会把旧通知全读一遍。
  INBOX_SUPPRESS=1 时 send 写到 test_suppressed.jsonl（测试用）。
wait：status 在 wake_status 里的才唤醒；其余追加进 digest/AWAY_DIGEST_<UTC日期>.md（10 分钟内同 task 同 summary 不重复）。
  出现第一条要处理的，再等 batch_wait_s 秒攒批，一次打印、推进游标、退出码 0。
  --timeout-s 到时没有要处理的：退出码 3、不输出。--once 只处理当前积压：没有要处理的也是退出码 3。
  只看 status 字段决定唤醒，不看正文。
去重键 key：同一件事重复发，只保留最新一条。缺省 key = task（外部共享文件里再加 project 前缀）。
  wait 一批里同 key 的只打印最新一条；索引页和待决清单也按 key 合并。原始行照旧只追加，不改写。
收件人 to：给了 to 的只送到 consumer 等于它的等待命令（独立会话之间互发用）；没给的照旧送给所有 consumer。
待决清单（<inbox.dir>/pending.json）：
  - NEED_DECISION 自动按 key 记进清单（--recommend 写推荐项）；同 key 后来报了 DONE 自动关掉。总控自己的问题用 ask 记。
  - turn 判断用户在不在场：最近 inbox.away_after_turns 轮（缺省 1）都是 --kind event（别的会话的消息、通知、定时事件触发的），
    就当不在场。不在场时只打印一行“新增 N 项待决，已记入清单”，本轮回复照抄这一行，不重复列问题；
    用户回来后的第一轮（--kind user）打印一次汇总：待决（每项带推荐）、不在场期间做完的、失败或卡住的。
  - 用户答了的用 answer 关掉，之后不再出现。
装了 collab 模块、收件箱又放在协作区里时，send 和 ask 的文字先过上云检查（knowledge/tools/cloudsafe.py）。
只追加 JSON；不要写任何凭据、token、口令。
"""
import argparse
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATUSES = ['DONE', 'BLOCKED', 'NEED_DECISION', 'FAILED', 'PROGRESS']
DEFAULTS = {'dir': 'ops/inbox', 'wake_status': ['NEED_DECISION', 'BLOCKED', 'FAILED'], 'batch_wait_s': 60, 'away_after_turns': 1}
KEEP_TURNS = 30
ROTATE_BYTES = 2 * 1024 * 1024
KEEP_TAIL_BYTES = 1024 * 1024
POLL_S = 5
DEDUP_MIN = 10


class Fail(Exception):
    pass


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return d.parent


def load_cfg(root):
    cfg = dict(DEFAULTS)
    pj = root / 'project.json'
    if pj.is_file():
        try:
            data = json.loads(pj.read_text(encoding='utf-8-sig'))
        except Exception as e:  # noqa: BLE001
            raise Fail(f'project.json 读不了：{e}')
        cfg.update((data.get('inbox') or {}))
    d = Path(cfg['dir'])
    cfg['path'] = d if d.is_absolute() else root / d
    cfg['wake'] = {str(s).upper() for s in cfg.get('wake_status') or []}
    ext = str(cfg.get('file') or '').strip()
    cfg['external'] = None
    if ext:
        f = Path(ext)
        cfg['external'] = f if f.is_absolute() else root / f
    cfg['slug'] = str(data.get('slug') or '') if pj.is_file() else ''
    cfg['root'] = root
    return cfg


def cloud_guard(root, texts, rel, target=None):
    """开了协作、收件箱又在协作区里时，检查要写进去的文字。cloudsafe.py 找不到（旧项目）就跳过。"""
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


def key_of(item):
    k = str(item.get('key') or item.get('task') or item.get('id') or '')
    return (str(item['project']) + '/' + k) if item.get('project') and not item.get('key') else k


def for_me(item, consumer):
    to = str(item.get('to') or '').strip()
    return not to or to == consumer


def latest_by_key(items):
    out = {}
    for it in items:
        out.pop(key_of(it), None)
        out[key_of(it)] = it
    return list(out.values())


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_ts(s):
    try:
        return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return utcnow()


class DirLock:
    """mkdir 目录锁；超过 stale_s 的视为残留，清掉再拿。"""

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
                    raise Fail(f'拿不到锁 {self.path}（别的进程占着；确认没人在用后删掉这个空目录）')
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


class Box:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = cfg['path']
        self.external = cfg.get('external')
        self.inbox = self.external or self.dir / 'inbox.jsonl'
        self.lock = self.dir / '.lock'
        self.digest_dir = self.dir / 'digest'
        self.archive_dir = self.dir / 'archive'

    def ensure(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        if self.external and not self.external.parent.is_dir():
            raise Fail(f'inbox.file 指的目录不存在：{self.external.parent}（外部共享文件的目录不由本项目创建）')

    def cursor_path(self, consumer):
        return self.dir / f'.cursor-{consumer}'

    def get_cursor(self, consumer):
        try:
            return int(self.cursor_path(consumer).read_text(encoding='utf-8').strip() or 0)
        except (FileNotFoundError, ValueError):
            return 0

    def set_cursor(self, consumer, pos):
        p = self.cursor_path(consumer)
        tmp = p.with_name(p.name + '.tmp')
        tmp.write_text(str(pos), encoding='utf-8')
        os.replace(tmp, p)

    def read_new(self, consumer, pos=None):
        """从游标（或给定位置）读完整新行，返回 (行列表, 新字节位置)。调用方持锁。"""
        if pos is None:
            pos = self.get_cursor(consumer)
        try:
            size = self.inbox.stat().st_size
        except FileNotFoundError:
            return [], 0
        if pos > size:
            pos = 0
        if pos == size:
            return [], pos
        with open(self.inbox, 'rb') as f:
            f.seek(pos)
            data = f.read()
        end = data.rfind(b'\n')
        if end < 0:
            return [], pos
        chunk = data[:end + 1]
        lines = [ln for ln in chunk.decode('utf-8', 'replace').split('\n') if ln.strip()]
        return lines, pos + len(chunk)

    # ---- 轮转 ----
    def rotate_locked(self):
        if self.external or not self.inbox.exists():      # 外部共享文件不归本项目管，不动它
            return 0, 0
        data = self.inbox.read_bytes()
        cursors = [p for p in self.dir.glob('.cursor-*') if not p.name.endswith('.tmp')]
        vals = []
        for p in cursors:
            try:
                vals.append(min(int(p.read_text(encoding='utf-8').strip() or 0), len(data)))
            except ValueError:
                vals.append(0)
        cut = min(vals) if vals else len(data)
        if len(data) - cut > KEEP_TAIL_BYTES:      # 有人长期不读：全部归档
            cut = len(data)
        nl = data.rfind(b'\n', 0, cut)
        cut = nl + 1 if cut < len(data) else len(data)
        head, tail = data[:cut], data[cut:]
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        arch = self.archive_dir / f'inbox-{utcnow().strftime("%Y%m")}.jsonl'
        if head:
            with open(arch, 'ab') as f:
                f.write(head)
        tmp = self.inbox.with_name('inbox.jsonl.tmp')
        tmp.write_bytes(tail)
        os.replace(tmp, self.inbox)
        for p, v in zip(cursors, vals):
            self.set_cursor(p.name[len('.cursor-'):], max(0, v - cut))
        return len(head), len(tail)


# ---- 汇总 ----

def digest_path(box, dt):
    return box.digest_dir / f'AWAY_DIGEST_{dt.strftime("%Y%m%d")}.md'


def digest_add(box, item):
    dt = parse_ts(str(item.get('ts', '')))
    summ = re.sub(r'\s+', ' ', str(item.get('summary', ''))).strip()[:160]
    rest = f"{item.get('task', '')}：{summ}"
    path = digest_path(box, dt)
    box.digest_dir.mkdir(parents=True, exist_ok=True)
    minute = dt.hour * 60 + dt.minute
    if path.exists():
        for ln in path.read_text(encoding='utf-8-sig').splitlines()[-400:]:
            m = re.match(r'^- (\d\d):(\d\d)Z (.*)$', ln)
            if m and m.group(3) == rest and abs(int(m.group(1)) * 60 + int(m.group(2)) - minute) <= DEDUP_MIN:
                return False
    with open(path, 'a', encoding='utf-8', newline='\n') as f:
        f.write(f'- {dt.strftime("%H:%M")}Z {rest}\n')
    return True


def parse_line(ln):
    try:
        d = json.loads(ln)
        if isinstance(d, dict):
            return d
    except ValueError:
        pass
    return {'ts': iso(utcnow()), 'task': '(坏行)', 'status': '', 'summary': ln[:200]}


def fmt(item):
    f = f"（{item['file']}）" if item.get('file') else ''
    return f"[{item.get('status', '')}] {item.get('task', '')}：{item.get('summary', '')}{f}"


# ---- 命令 ----

def cmd_send(box, a):
    if a.summary_file:
        try:
            a.summary = Path(a.summary_file).read_text(encoding='utf-8-sig').strip()
        except OSError as e:
            raise Fail(f'读不了 --summary-file：{e}')
    if not (a.summary or '').strip():
        raise Fail('要给 --summary 或 --summary-file')
    box.ensure()
    cloud_guard(box.cfg['root'], [a.task, a.summary, a.recommend], 'ops/inbox', target=box.inbox)
    now = utcnow()
    item = {'id': f'{now.strftime("%Y%m%dT%H%M%SZ")}-{secrets.token_hex(2)}', 'ts': iso(now), 'task': a.task,
            'status': a.status, 'summary': a.summary[:600], 'file': a.file or '',
            'from': a.sender or os.environ.get('INBOX_FROM', '')}
    for k, v in (('key', a.key), ('to', a.to), ('recommend', a.recommend)):
        if (v or '').strip():
            item[k] = v.strip()[:300]
    if box.external and box.cfg.get('slug'):
        item['project'] = box.cfg['slug']
    line = (json.dumps(item, ensure_ascii=False) + '\n').encode('utf-8')
    suppress = os.environ.get('INBOX_SUPPRESS') == '1'
    target = box.dir / 'test_suppressed.jsonl' if suppress else box.inbox
    with DirLock(box.lock):
        if not suppress and target.exists() and target.stat().st_size > ROTATE_BYTES:
            box.rotate_locked()
        fd = os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, 'O_BINARY', 0), 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    if not suppress:
        pending_note(box, item)
    print(f"notified: {item['id']}" + ('（INBOX_SUPPRESS，写到 test_suppressed.jsonl）' if suppress else ''))
    return 0


# ---- 待决清单、在场判断 ----

def pending_path(box):
    return box.dir / 'pending.json'


def load_pending(box):
    try:
        d = json.loads(pending_path(box).read_text(encoding='utf-8'))
        if isinstance(d, dict):
            d.setdefault('items', {})
            d.setdefault('presence', {})
            return d
    except (OSError, ValueError):
        pass
    return {'items': {}, 'presence': {}}


def save_pending(box, d):
    p = pending_path(box)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, p)


def upsert(d, key, question, recommend='', task='', file='', source='', ts=None):
    ts = ts or iso(utcnow())
    it = d['items'].get(key)
    if it and it.get('status') == 'open':
        it.update(question=question or it['question'], recommend=recommend or it.get('recommend', ''), last_at=ts,
                  count=int(it.get('count', 1)) + 1, file=file or it.get('file', ''))
        return it, False
    it = {'key': key, 'question': question, 'recommend': recommend, 'task': task, 'file': file, 'from': source,
          'first_at': ts, 'last_at': ts, 'count': 1, 'status': 'open', 'announced': False}
    d['items'][key] = it
    return it, True


def close(d, key, status, answer='', decision=''):
    it = d['items'].get(key)
    if not it or it.get('status') != 'open':
        return None
    it.update(status=status, closed_at=iso(utcnow()), answer=answer, decision=decision)
    return it


def pending_note(box, item):
    """send 之后：NEED_DECISION 记进待决清单；同 key 报 DONE 就关掉。"""
    st = str(item.get('status', '')).upper()
    if st not in ('NEED_DECISION', 'DONE'):
        return
    with DirLock(box.lock):
        d = load_pending(box)
        if st == 'NEED_DECISION':
            upsert(d, key_of(item), item.get('summary', ''), item.get('recommend', ''), item.get('task', ''), item.get('file', ''),
                   item.get('from', ''), item.get('ts'))
        else:
            close(d, key_of(item), 'resolved', '对方报告完成')
        save_pending(box, d)


def open_items(d):
    return sorted((x for x in d['items'].values() if x.get('status') == 'open'), key=lambda x: x.get('first_at') or '')


def item_line(x):
    rec = f'（推荐：{x["recommend"]}）' if x.get('recommend') else '（推荐：待补）'
    return f'- [{x["key"]}] {x["question"]}{rec}' + (f'（{x["file"]}）' if x.get('file') else '')


def all_messages(box):
    out = []
    try:
        with open(box.inbox, 'rb') as f:
            for ln in f.read().decode('utf-8', 'replace').split('\n'):
                if ln.strip():
                    out.append(parse_line(ln))
    except FileNotFoundError:
        pass
    return out


def cmd_ask(box, a):
    box.ensure()
    cloud_guard(box.cfg['root'], [a.question, a.recommend, a.task], 'ops/inbox/pending.json', target=box.dir)
    with DirLock(box.lock):
        d = load_pending(box)
        it, new = upsert(d, a.key, a.question, a.recommend or '', a.task or '', a.file or '', 'coordinator')
        save_pending(box, d)
    print(('已记入待决清单：' if new else '已在清单里，更新了内容：') + a.key)
    return 0


def cmd_answer(box, a):
    box.ensure()
    with DirLock(box.lock):
        d = load_pending(box)
        it = close(d, a.key, 'answered', a.answer or '', a.decision or '')
        save_pending(box, d)
    if not it:
        print(f'清单里没有未决的 {a.key}（可能已经关掉了）')
        return 1
    print(f'已关掉：{a.key}' + (f'（决定 {a.decision}）' if a.decision else ''))
    return 0


def cmd_pending(box, a):
    d = load_pending(box)
    items = sorted(d['items'].values(), key=lambda x: x.get('first_at') or '') if a.all else open_items(d)
    if a.json:
        print(json.dumps({'open': len(open_items(d)), 'items': items}, ensure_ascii=False, indent=1))
        return 0
    print(f'待决 {len(open_items(d))} 项' + ('（含已关）' if a.all else ''))
    for x in items:
        print(item_line(x) + ('' if x.get('status') == 'open' else f'　→ {x.get("status")}：{x.get("answer") or ""}'))
    return 0


def back_summary(box, d, since):
    """用户回来后的第一轮：待决（带推荐）、不在场期间做完的、失败或卡住的。"""
    msgs = [m for m in all_messages(box) if str(m.get('ts', '')) >= (since or '')]
    latest = latest_by_key(msgs)
    done = [m for m in latest if str(m.get('status', '')).upper() == 'DONE']
    bad = [m for m in latest if str(m.get('status', '')).upper() in ('FAILED', 'BLOCKED')]
    op = open_items(d)
    L = [f'【您不在时的汇总】自 {since or "上次"} 起：待决 {len(op)} 项，做完 {len(done)} 件，失败或卡住 {len(bad)} 件。']
    if op:
        L.append('待您决定的事项（每项给了推荐，回一句“按推荐”即可）：')
        L += [item_line(x) for x in op]
    if done:
        L.append('已完成：')
        L += [f'- {m.get("task")}：{m.get("summary", "")[:100]}' + (f'（{m["file"]}）' if m.get('file') else '') for m in done]
    if bad:
        L.append('失败或卡住：')
        L += [f'- [{m.get("status")}] {m.get("task")}：{m.get("summary", "")[:100]}' for m in bad]
    return '\n'.join(L)


def cmd_turn(box, a):
    box.ensure()
    need = max(1, int(box.cfg.get('away_after_turns') or 1))
    with DirLock(box.lock):
        d = load_pending(box)
        pr = d['presence']
        now = iso(utcnow())
        turns = (pr.get('turns') or [])[-(KEEP_TURNS - 1):] + [{'at': now, 'kind': a.kind}]
        pr['turns'] = turns
        streak = 0
        for t in reversed(turns):
            if t['kind'] == 'user':
                break
            streak += 1
        new = [x for x in open_items(d) if not x.get('announced')]
        op = open_items(d)
        if a.kind == 'user':
            was_away = pr.get('away_since')
            if was_away:
                out = back_summary(box, d, was_away)
            elif new:
                out = f'新增待决 {len(new)} 项（共 {len(op)} 项）：\n' + '\n'.join(item_line(x) for x in new)
            else:
                out = ''
            for x in op:
                x['announced'] = True
            pr.update(away_since=None, last_user_at=now)
        elif streak >= need:
            if not pr.get('away_since'):
                pr['away_since'] = pr.get('last_user_at') or now
            for x in new:
                x['announced'] = True
            out = (f'用户不在场（连续 {streak} 轮不是本人发起）。本轮回复只写这一行：' +
                   (f'新增 {len(new)} 项待决，已记入清单（共 {len(op)} 项未决）。' if new else f'待决无新增（共 {len(op)} 项未决）。') +
                   '不要重复列问题；用户回来后第一轮会自动给汇总。')
        else:
            for x in new:
                x['announced'] = True
            out = (f'新增待决 {len(new)} 项：\n' + '\n'.join(item_line(x) for x in new)) if new else ''
        save_pending(box, d)
    if a.json:
        print(json.dumps({'kind': a.kind, 'away': bool(d['presence'].get('away_since')), 'streak': streak,
                          'new': len(new), 'open': len(op), 'text': out}, ensure_ascii=False))
    elif out:
        print(out)
    return 0


def take(box, consumer, wake, collected, pos=None):
    """读新行：非唤醒的进汇总，唤醒的加进 collected。返回新位置。调用方持锁。"""
    lines, pos = box.read_new(consumer, pos)
    for ln in lines:
        item = parse_line(ln)
        if not for_me(item, consumer):
            continue
        if str(item.get('status', '')).upper() in wake:
            collected.append(item)
        else:
            digest_add(box, item)
    return pos


def cmd_wait(box, a):
    box.ensure()
    wake = box.cfg['wake']
    batch = float(box.cfg.get('batch_wait_s') or 0)
    start = time.time()
    got = []
    while True:
        with DirLock(box.lock):
            pos = take(box, a.consumer, wake, got)
            if not got:
                box.set_cursor(a.consumer, pos)
        if got:
            break
        if a.once:
            return 3
        if a.timeout_s is not None and time.time() - start >= a.timeout_s:
            return 3
        wait = POLL_S if a.timeout_s is None else max(0.0, min(POLL_S, a.timeout_s - (time.time() - start)))
        time.sleep(wait)
    if not a.once and batch > 0:
        time.sleep(batch)
    with DirLock(box.lock):
        # 游标在攒批前没推进（被打断时不丢唤醒），这里从游标重读一遍；中途被轮转也安全。
        again = []
        pos = take(box, a.consumer, wake, again)
        box.set_cursor(a.consumer, pos)
    if again:
        got = again
    for item in latest_by_key(got):     # 同一件事重复发，只打印最新一条
        print(fmt(item))
    return 0


def cmd_unread(box, a):
    lines, _ = box.read_new(a.consumer)
    items = [i for i in (parse_line(ln) for ln in lines) if for_me(i, a.consumer)]
    if not a.all:
        items = latest_by_key(items)
    wake = [i for i in items if str(i.get('status', '')).upper() in box.cfg['wake']]
    if a.json:
        print(json.dumps({'unread': len(items), 'wake': len(wake), 'items': items}, ensure_ascii=False))
    elif a.brief:
        if items:
            print(f'收件箱未读 {len(items)} 条（要处理 {len(wake)} 条）')
    else:
        print(f'未读 {len(items)} 条（要处理 {len(wake)} 条）')
        for i in items:
            print(fmt(i))
    return 0


def cmd_digest(box, a):
    if a.date:
        if not re.fullmatch(r'\d{8}', a.date):
            raise Fail('--date 要写成 YYYYMMDD')
        dt = datetime.strptime(a.date, '%Y%m%d')
    else:
        dt = utcnow()
    path = digest_path(box, dt)
    text = path.read_text(encoding='utf-8-sig') if path.exists() else ''
    print(f'{path}（{len(text.splitlines())} 行）' if path.exists() else f'{path}（这一天的汇总还是空的）')
    if a.show:
        sys.stdout.write(text)
        if not a.date:
            # 汇总是等待命令处理通知时才写的；没人挂等待时，新通知还躺在收件箱里。这里一并列出来（只读，不动游标），免得漏看。
            lines, _ = box.read_new(a.consumer)
            pending = latest_by_key([i for i in (parse_line(ln) for ln in lines) if for_me(i, a.consumer)])
            op = open_items(load_pending(box))
            if op:
                print(f'给用户的待决清单 {len(op)} 项（inbox.py pending 看全部）：')
                for x in op:
                    print(item_line(x))
            if pending:
                print(f'还没被等待命令取走的通知 {len(pending)} 条（运行 wait 或 wait --once 后会归进汇总）：')
                for item in pending:
                    print(fmt(item))
    return 0


def cmd_skip(box, a):
    """把游标放到文件末尾：之前的通知都当作看过。刚接到一个已有历史的外部共享文件上时用一次。"""
    box.ensure()
    with DirLock(box.lock):
        try:
            size = box.inbox.stat().st_size
        except FileNotFoundError:
            size = 0
        old = box.get_cursor(a.consumer)
        box.set_cursor(a.consumer, size)
    print(f'游标 {a.consumer}：{old} → {size}（文件末尾）。之前的通知不会再被 wait 读到。')
    return 0


def cmd_rotate(box, a):
    box.ensure()
    if box.external:
        print(f'用的是外部共享文件 {box.external}，不归本项目管，不轮转。')
        return 0
    with DirLock(box.lock):
        moved, kept = box.rotate_locked()
    print(f'轮转完成：归档 {moved} 字节，留下未读 {kept} 字节')
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', newline='\n')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace', newline='\n')
    except Exception:  # noqa: BLE001
        pass
    p = argparse.ArgumentParser(description='收件箱')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('send')
    s.add_argument('--task', required=True)
    s.add_argument('--status', required=True, choices=STATUSES)
    s.add_argument('--summary', default=None)
    s.add_argument('--summary-file', default=None, help='从文件读摘要（摘要里有引号、换行或特殊符号时用，免得被命令行拆坏）')
    s.add_argument('--file', default='')
    s.add_argument('--from', dest='sender', default='')
    s.add_argument('--key', default='', help='去重键：同一件事重复发只保留最新一条。缺省用 --task')
    s.add_argument('--to', default='', help='只送给这个 consumer（独立会话之间互发）；缺省送给所有等待者')
    s.add_argument('--recommend', default='', help='NEED_DECISION 时写推荐项，进待决清单')
    for name in ('wait', 'unread'):
        w = sub.add_parser(name)
        w.add_argument('--consumer', default='coordinator')
        if name == 'wait':
            w.add_argument('--timeout-s', type=float, default=None)
            w.add_argument('--once', action='store_true')
        else:
            w.add_argument('--brief', action='store_true')
            w.add_argument('--json', action='store_true')
            w.add_argument('--all', action='store_true', help='同 key 的旧通知也列出来')
    d = sub.add_parser('digest')
    d.add_argument('--date', default='')
    d.add_argument('--show', action='store_true')
    d.add_argument('--consumer', default='coordinator')
    sub.add_parser('rotate')
    t = sub.add_parser('turn', help='每轮开头运行：记这一轮是用户本人发起（user）还是消息/通知触发（event），打印该怎么报待决')
    t.add_argument('--kind', required=True, choices=['user', 'event'])
    t.add_argument('--json', action='store_true')
    ak = sub.add_parser('ask', help='把要问用户的事记进待决清单（同 key 不重复）')
    ak.add_argument('--key', required=True)
    ak.add_argument('--question', required=True)
    ak.add_argument('--recommend', default='')
    ak.add_argument('--task', default='')
    ak.add_argument('--file', default='')
    an = sub.add_parser('answer', help='用户答了：关掉待决清单里的这一项')
    an.add_argument('--key', required=True)
    an.add_argument('--answer', default='')
    an.add_argument('--decision', default='', help='记成了哪条决定（kb.py decide 的 id）')
    pe = sub.add_parser('pending', help='给用户的待决清单')
    pe.add_argument('--all', action='store_true')
    pe.add_argument('--json', action='store_true')
    k = sub.add_parser('skip')
    k.add_argument('--consumer', default='coordinator')
    a = p.parse_args(argv)
    try:
        if getattr(a, 'consumer', None) is not None and not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,40}', a.consumer):
            raise Fail('consumer 只能用小写字母、数字、短横线、下划线')
        box = Box(load_cfg(find_root()))
        return {'send': cmd_send, 'wait': cmd_wait, 'unread': cmd_unread, 'digest': cmd_digest,
                'rotate': cmd_rotate, 'skip': cmd_skip, 'turn': cmd_turn, 'ask': cmd_ask, 'answer': cmd_answer,
                'pending': cmd_pending}[a.cmd](box, a)
    except Fail as e:
        sys.stderr.write(f'inbox.py：{e}\n')
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
