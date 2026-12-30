#!/usr/bin/env python3
"""会话账：显式接入的宿主 压缩上下文前，机械地把这一段的用户原话、改过的文件、记过的决定留底。不调模型。

用法（<根> = 往上找到含 project.json 的目录；输出在 <根>/knowledge/handover/_sessions/）：
  python -I ops/ledger.py capture --transcript <会话记录.jsonl> --session <id> [--trigger auto|manual]
  python -I ops/ledger.py capture --hook        # PreCompact hook：从 stdin 读 transcript_path、session_id、trigger
  python -I ops/ledger.py pending [--brief] [--json]
  python -I ops/ledger.py done <id> --by <谁>

capture 只取上次 capture 之后的新行（进度记在 _sessions/.state.json），抽取：
  用户亲手输入的消息（逐字，带时间戳和会话记录行号；单条超过 4000 字符截断并注明）；
  其他会话转来的消息（文本含 <cross-session-message）单列；
  排除系统提醒/元消息（isMeta，或以 <system-reminder、<local-command、<command-name、<task-notification 开头）、工具结果、子智能体（isSidechain）；
  改过的文件（Edit、Write、NotebookEdit、MultiEdit 的 file_path，去重）；
  含 kb.py decide / withdraw / supersede、inbox.py send 的命令（每条截到 300 字符）。
没有新的用户消息（也没有转来的消息）就不生成文件，进度也不推进，留给下次。
project.json 的 features.ledger 为 false 时 capture 什么都不做。
--hook 模式出错时退出码 0（只在 stderr 写一句），不挡压缩。
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_MSG = 4000
MAX_CMD = 300
SKIP_PREFIX = ('<system-reminder', '<local-command', '<command-name', '<task-notification', '<command-message',
               '<command-args')
CMD_MARKS = re.compile(r'kb\.py["\']?\s+(?:decide|withdraw|supersede)\b|inbox\.py["\']?\s+send\b')
EDIT_TOOLS = {'Edit', 'Write', 'NotebookEdit', 'MultiEdit'}
SHELL_TOOLS = {'Bash', 'PowerShell'}


class Fail(Exception):
    pass


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return d.parent


def load_project(root):
    pj = root / 'project.json'
    if not pj.is_file():
        return {}
    try:
        return json.loads(pj.read_text(encoding='utf-8-sig'))
    except Exception as e:  # noqa: BLE001
        raise Fail(f'project.json 读不了：{e}')


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


class DirLock:
    def __init__(self, path, timeout=15, stale_s=120):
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
                    raise Fail(f'拿不到锁 {self.path}')
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


def sessions_dir(root):
    return root / 'knowledge' / 'handover' / '_sessions'


def atomic_write(path, text):
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, path)


# ---------- 抽取 ----------

def texts_of(content):
    """返回 (文本列表, 是否含工具结果)。"""
    if isinstance(content, str):
        return [content], False
    out, tool = [], False
    if isinstance(content, list):
        for it in content:
            if not isinstance(it, dict):
                continue
            if it.get('type') == 'tool_result':
                tool = True
            elif it.get('type') == 'text' and isinstance(it.get('text'), str):
                out.append(it['text'])
    return out, tool


def clip(text, n):
    if len(text) <= n:
        return text
    return text[:n] + f'\n…（原文 {len(text)} 字符，已截断到 {n}）'


def extract(lines, first_no):
    """lines: 原始行文本列表；first_no: 第一行在会话记录里的行号（1 起）。"""
    users, cross, files, cmds = [], [], [], []
    for no, raw in enumerate(lines, first_no):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        t = d.get('type')
        msg = d.get('message') if isinstance(d.get('message'), dict) else {}
        if t == 'user':
            if d.get('isMeta') or d.get('isSidechain') or 'toolUseResult' in d:
                continue
            texts, tool = texts_of(msg.get('content'))
            if tool:
                continue
            keep = [x for x in texts if x.strip() and not x.lstrip().startswith(SKIP_PREFIX)
                    and not x.lstrip().startswith('[Request interrupted')]
            if not keep:
                continue
            text = '\n\n'.join(keep)
            item = (str(d.get('timestamp') or ''), no, clip(text, MAX_MSG))
            (cross if '<cross-session-message' in text else users).append(item)
        elif t == 'assistant':
            content = msg.get('content')
            if not isinstance(content, list):
                continue
            for it in content:
                if not isinstance(it, dict) or it.get('type') != 'tool_use':
                    continue
                name, inp = it.get('name'), it.get('input') if isinstance(it.get('input'), dict) else {}
                if name in EDIT_TOOLS:
                    fp = inp.get('file_path') or inp.get('notebook_path')
                    if isinstance(fp, str) and fp not in files:
                        files.append(fp)
                elif name in SHELL_TOOLS:
                    c = inp.get('command')
                    if isinstance(c, str) and CMD_MARKS.search(c):
                        cmds.append(c[:MAX_CMD])
    return users, cross, files, cmds


def fence(text):
    n = max([len(m) for m in re.findall(r'`+', text)] + [2]) + 1
    return '`' * n


def render(meta, users, cross, files, cmds):
    out = ['---', json.dumps(meta, ensure_ascii=False), '---', '',
           f'# 会话账 {meta["id"]}', '',
           f'会话 {meta["session"]}，会话记录第 {meta["line_from"]}–{meta["line_to"]} 行，{meta["captured_at"]} 留底（{meta["trigger"]}）。',
           '原话逐字照录；整理进知识库后用 `ledger.py done <id> --by <谁>` 标记。', '']

    def msgs(title, items):
        out.append(f'## {title}')
        out.append('')
        if not items:
            out.extend(['（无）', ''])
            return
        for i, (ts, no, text) in enumerate(items, 1):
            f = fence(text)
            out.extend([f'### {i}. {ts or "（无时间戳）"}（第 {no} 行）', '', f + 'text', text, f, ''])

    msgs('用户原话', users)
    msgs('其他会话转来', cross)
    out.extend(['## 改过的文件', ''])
    out.extend([f'- `{x}`' for x in files] or ['（无）'])
    out.extend(['', '## 记过的决定和通知', ''])
    if cmds:
        for c in cmds:
            f = fence(c)
            out.extend([f + 'text', c, f])
    else:
        out.append('（无）')
    out.append('')
    return '\n'.join(out)


# ---------- 命令 ----------

def load_state(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def capture(root, transcript, session, trigger):
    proj = load_project(root)
    if (proj.get('features') or {}).get('ledger') is False:
        return None
    tp = Path(transcript)
    if not tp.is_file():
        raise Fail(f'会话记录不存在：{transcript}')
    sid = re.sub(r'[^A-Za-z0-9_-]', '', session or '') or 'unknown'
    sd = sessions_dir(root)
    sd.mkdir(parents=True, exist_ok=True)
    state_path = sd / '.state.json'
    with DirLock(sd / '.lock'):
        state = load_state(state_path)
        done = int((state.get(sid) or {}).get('line', 0))
        with open(tp, 'rb') as f:
            data = f.read()
        if data and not data.endswith(b'\n'):          # 最后一行可能还在写，不算
            data = data[:data.rfind(b'\n') + 1]
        all_lines = data.decode('utf-8', 'replace').split('\n')[:-1] if data else []
        if done > len(all_lines):                      # 会话记录被换掉或截短：从头来
            done = 0
        new = all_lines[done:]
        if not new:
            return None
        users, cross, files, cmds = extract(new, done + 1)
        if not users and not cross:
            return None
        now = utcnow().replace(microsecond=0)
        while True:          # 同一秒撞名就往后挪一秒，保持文件名按时间排序
            out = sd / f'{now.strftime("%Y%m%dT%H%M%SZ")}-{sid[:8]}.md'
            if not out.exists():
                break
            now += timedelta(seconds=1)
        meta = {'id': out.stem, 'session': sid, 'transcript': str(tp), 'line_from': done + 1,
                'line_to': len(all_lines), 'captured_at': iso(now), 'trigger': trigger, 'status': 'open'}
        atomic_write(out, render(meta, users, cross, files, cmds))
        state[sid] = {'line': len(all_lines), 'transcript': str(tp), 'at': iso(now)}
        atomic_write(state_path, json.dumps(state, ensure_ascii=False, indent=1) + '\n')
    return out


def read_meta(path):
    with open(path, encoding='utf-8-sig') as f:
        head = [f.readline() for _ in range(3)]
    if head[0].strip() != '---' or head[2].strip() != '---':
        return None
    try:
        return json.loads(head[1])
    except ValueError:
        return None


def all_ledgers(root):
    sd = sessions_dir(root)
    if not sd.is_dir():
        return []
    out = []
    for p in sorted(sd.glob('*.md')):
        m = read_meta(p)
        if m:
            out.append((p, m))
    return out


def cmd_pending(root, a):
    rows = [(p, m) for p, m in all_ledgers(root) if m.get('status') == 'open']
    if a.json:
        print(json.dumps([dict(m, path=str(p)) for p, m in rows], ensure_ascii=False))
    elif a.brief:
        if rows:
            print(f'未整理的会话账 {len(rows)} 份，最早 {rows[0][0].name}')
    elif rows:
        for p, m in rows:
            print(f'{m["id"]}  会话 {str(m.get("session", ""))[:8]}  第 {m.get("line_from")}–{m.get("line_to")} 行  {m.get("captured_at")}')
    else:
        print('没有未整理的会话账')
    return 0


def cmd_done(root, a):
    want = a.id[:-3] if a.id.endswith('.md') else a.id
    sd = sessions_dir(root)
    path = sd / f'{want}.md'
    if not re.fullmatch(r'[A-Za-z0-9_-]+', want) or not path.is_file():
        raise Fail(f'没有这份会话账：{a.id}')
    with DirLock(sd / '.lock'):
        text = path.read_text(encoding='utf-8-sig')
        lines = text.split('\n')
        try:
            meta = json.loads(lines[1])
        except (ValueError, IndexError):
            raise Fail(f'{path.name} 开头不是 ---/JSON/---')
        if lines[0].strip() != '---':
            raise Fail(f'{path.name} 开头不是 ---/JSON/---')
        meta.update(status='done', done_by=a.by, done_at=iso(utcnow()))
        lines[1] = json.dumps(meta, ensure_ascii=False)
        atomic_write(path, '\n'.join(lines))
    print(f'{want} 已标记整理完（{a.by}）')
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', newline='\n')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace', newline='\n')
    except Exception:  # noqa: BLE001
        pass
    p = argparse.ArgumentParser(description='会话账')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('capture')
    s.add_argument('--transcript', default='')
    s.add_argument('--session', default='')
    s.add_argument('--trigger', default='', choices=['', 'auto', 'manual'])
    s.add_argument('--hook', action='store_true')
    s = sub.add_parser('pending')
    s.add_argument('--brief', action='store_true')
    s.add_argument('--json', action='store_true')
    s = sub.add_parser('done')
    s.add_argument('id')
    s.add_argument('--by', required=True)
    a = p.parse_args(argv)
    root = find_root()
    hook = a.cmd == 'capture' and a.hook
    try:
        if a.cmd == 'capture':
            tr, sid, trig = a.transcript, a.session, a.trigger
            if hook:
                try:
                    ev = json.loads(sys.stdin.buffer.read().decode('utf-8-sig') or '{}')
                except ValueError:
                    raise Fail('hook 输入不是 JSON')
                tr = tr or ev.get('transcript_path') or ''
                sid = sid or ev.get('session_id') or ''
                trig = trig or ev.get('trigger') or 'auto'
            if not tr or not sid:
                raise Fail('要给 --transcript 和 --session（或用 --hook 从 stdin 读）')
            out = capture(root, tr, sid, trig if trig in ('auto', 'manual') else 'auto')
            if out and not hook:
                print(f'会话账：{out}')
            return 0
        if a.cmd == 'pending':
            return cmd_pending(root, a)
        return cmd_done(root, a)
    except Fail as e:
        sys.stderr.write(f'ledger.py：{e}\n')
        return 0 if hook else 1
    except Exception as e:  # noqa: BLE001
        if hook:
            sys.stderr.write(f'ledger.py：内部错误 {type(e).__name__}，跳过\n')
            return 0
        raise


if __name__ == '__main__':
    sys.exit(main())
