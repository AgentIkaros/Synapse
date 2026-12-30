#!/usr/bin/env python3
"""派活前检查：写入集和在途的线重叠没有、删减类有没有上限、任务书里有没有原话。只用标准库。

  python -I ops/dispatch_check.py check <任务书文件 | ->            只检查，不登记
  python -I ops/dispatch_check.py register --line <线名> <任务书文件>  检查通过就登记为在途（写入集进 ops/dispatch/active.json）
  python -I ops/dispatch_check.py close --line <线名>                线做完或撤了：从在途里去掉
  python -I ops/dispatch_check.py list
  python -I ops/dispatch_check.py hook                              PreToolUse hook：从 stdin 读派活工具的调用

任务书里怎么写才认得出（dispatch-gate 模板就是这样写的）：
  一行“写入集：a/b.md、src/x/”（顿号、逗号、分号或空格分隔；反引号可有可无）；一行“线名：xxx”（hook 自动登记要用）。
检查项：
  overlap   写入集和在途的线有同一个文件，或一个是另一个的上级目录 → 错误（hook 拒绝派出）。
            在途超过 dispatch.stale_hours（缺省 24）小时的只给警告。
  limit     出现删减、压缩、精简、缩写、删到、砍到，却没有“上限”两个字和一个数 → 错误。
  guard     按线配的护栏（project.json 的 dispatch.lines，可选）：{"<线名或通配>": {"allow": [可写的通配], "deny": [不许写的通配],
            "measure": true}}。写入集超出 allow、碰到 deny 是错误；measure 为 true 的线，任务书要有“度量：”一行（开工前实测、目标、怎么测）。
  quote     只在装了 collab 模块时查：出现“原话：”式引用是错误（协作区的任务书只写复述，原话只放本机）。
删减、大改类任务（删减、压缩、重写、重构、批量替换、迁移……）派出前，hook 提醒检查改前快照，不执行提交。
hook 只拦有错误的；没有写入集的普通提示词（只读搜索、问答）不受影响。检查通过且写了线名和写入集的，自动登记。
project.json 的 dispatch.enforce 设成 false，hook 只提醒不拦。
"""
import argparse
import fnmatch
import json
import os
import re
import sys

from datetime import datetime, timezone
from pathlib import Path

WRITESET_RE = re.compile(r'写入集\s*[：:]\s*(.+)')
LINE_RE = re.compile(r'线名\s*[：:]\s*([^\s，,。；;]+)')
BIG_RE = re.compile(r'重写|重构|大改|批量(?:替换|修改|改)|迁移|删除.{0,6}(?:文件|章|节|段|目录)')
CUT_RE = re.compile(r'删减|压缩|精简|缩写|删到|砍到|缩到|删掉.{0,6}(?:句|段|词|行|页)')
LIMIT_RE = re.compile(r'上限[^\n]{0,30}?\d')
QUOTE_RE = re.compile(r'(?<!不是)(?<!非)(?<!无)(?<!没有)(?:用户|组员|客户)?原话\s*[：:“"「]')
PROMPT_KEYS = ('prompt', 'message', 'task', 'description', 'instructions', 'text', 'background')
NONE_WORDS = {'无', '没有', '不写', '只读', '（无）', '(无)', '—', '-', 'none'}


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return d.parent


def pconf(root):
    try:
        d = json.loads((root / 'project.json').read_text(encoding='utf-8-sig'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def norm(p):
    p = p.strip().strip('`"\'“”（）()[]【】').replace('\\', '/')
    while p.startswith('./'):
        p = p[2:]
    return p.rstrip('/').lower()


def write_set(text):
    out = []
    for m in WRITESET_RE.finditer(text or ''):
        raw = re.split(r'（|\(', m.group(1))[0]
        for part in re.split(r'[、，,；;\s]+', raw):
            n = norm(part)
            if n and n not in NONE_WORDS and not n.startswith('【'):
                out.append(n)
    return sorted(set(out))


def overlaps(a, b):
    return a == b or a.startswith(b + '/') or b.startswith(a + '/')


def reg_path(root):
    return root / 'ops' / 'dispatch' / 'active.json'


def load_reg(root):
    try:
        d = json.loads(reg_path(root).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_reg(root, reg):
    p = reg_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, p)


def age_h(ts):
    try:
        t = datetime.strptime(ts, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 3600
    except (TypeError, ValueError):
        return 1e9


def check(root, text, line=None):
    conf = pconf(root)
    stale = float((conf.get('dispatch') or {}).get('stale_hours') or 24)
    collab = 'collab' in (conf.get('modules') or {}) or bool((conf.get('collab') or {}).get('enabled'))
    errors, warnings = [], []
    ws = write_set(text)
    for name, other in load_reg(root).items():
        if name == line:
            continue
        hit = [f'{a} ↔ {b}' for a in ws for b in other.get('write_set', []) if overlaps(a, b)]
        if hit:
            msg = f'[overlap] 写入集和在途的线 {name} 重叠：{"；".join(hit[:5])}'
            if age_h(other.get('at')) > stale:
                warnings.append(msg + f'（那条线登记已超过 {int(stale)} 小时，可能已做完：确认后 dispatch_check.py close --line {name}）')
            else:
                errors.append(msg + '。同一批文件同一时间只派一个写入者：等它做完，或改写入集')
    name = line or (LINE_RE.search(text or '') or [None, None])[1]
    for pat, g in ((conf.get('dispatch') or {}).get('lines') or {}).items():
        if not name or not fnmatch.fnmatch(name, pat):
            continue
        allow, deny = [norm(x) for x in g.get('allow') or []], [norm(x) for x in g.get('deny') or []]
        out = [w for w in ws if allow and not any(fnmatch.fnmatch(w, a) or w == a or w.startswith(a + '/') for a in allow)]
        bad = [w for w in ws if any(fnmatch.fnmatch(w, d) or w == d or w.startswith(d + '/') for d in deny)]
        if out:
            errors.append(f'[guard] 线 {name} 只许写 {"、".join(allow)}，写入集超出了：{"、".join(out[:5])}')
        if bad:
            errors.append(f'[guard] 线 {name} 不许写：{"、".join(bad[:5])}')
        if g.get('measure') and not re.search(r'度量\s*[：:]', text or ''):
            errors.append(f'[guard] 线 {name} 要写“度量：”一行：开工前实测多少、目标多少、做完怎么测')
    if CUT_RE.search(text or '') and not LIMIT_RE.search(text or ''):
        errors.append('[limit] 删减/压缩类任务没写上限：加一行“上限：最多删 N 句（或词、行、页），到上限就停下回报差额”')
    if collab and QUOTE_RE.search(text or ''):
        errors.append('[quote] 任务书里有“原话：”式引用：项目装了 collab 模块，任务书只写复述（校正错字后的理解），原话只放本机私有目录')
    return {'write_set': ws, 'line': name, 'errors': errors, 'warnings': warnings}


def register(root, line, text, res):
    reg = load_reg(root)
    reg[line] = {'write_set': res['write_set'], 'at': now()}
    save_reg(root, reg)


def read_text(src):
    if src == '-':
        return sys.stdin.read()
    return Path(src).read_text(encoding='utf-8-sig')


def prompt_of(tool_input):
    parts = []
    for k in PROMPT_KEYS:
        v = (tool_input or {}).get(k)
        if isinstance(v, str):
            parts.append(v)
    return '\n'.join(parts)



def read_host_event(expected, root):
    import importlib.util
    location = Path(root) / ".synapse" / "host_protocol.py"
    if not location.is_file():
        raise ValueError("neutral host protocol unavailable")
    spec = importlib.util.spec_from_file_location("synapse_host_protocol", location)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_event(expected, root)

def hook(root):
    try:
        data=read_host_event('tool.before',root)
        text=prompt_of(data.get('tool_input'))
        if '写入集' not in text and not CUT_RE.search(text) and not QUOTE_RE.search(text):
            return 0
        result=check(root,text)
        enforce=(pconf(root).get('dispatch') or {}).get('enforce',True) is not False
        if result['errors'] and enforce:
            print(json.dumps({'schema':'synapse-host-decision/1','decision':'deny','reason':'派活前检查未通过：\n'+'\n'.join(result['errors']+result['warnings'])},ensure_ascii=False))
            return 0
        if result['line'] and result['write_set'] and not result['errors']:
            register(root,result['line'],text,result)
        if (CUT_RE.search(text) or BIG_RE.search(text)) and (root/'ops/autocommit.py').is_file():
            result['warnings'].append('大改前请核对备份。如获本地提交授权，可显式运行 ops/autocommit.py snapshot --what "<改动说明>"。本次检查未创建快照。')
        notes=result['errors']+result['warnings']
        print(json.dumps({'schema':'synapse-host-decision/1','decision':'allow','reason':'\n'.join(notes)},ensure_ascii=False))
        return 0
    except (ValueError,OSError,TypeError,KeyError):
        print(json.dumps({'schema':'synapse-host-decision/1','decision':'deny','reason':'事件或派工检查不可用'},ensure_ascii=False))
        return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='派活前检查')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check')
    c.add_argument('src')
    r = sub.add_parser('register')
    r.add_argument('--line', required=True)
    r.add_argument('src')
    x = sub.add_parser('close')
    x.add_argument('--line', required=True)
    sub.add_parser('list')
    sub.add_parser('hook')
    a = ap.parse_args(argv)
    root = find_root()
    if a.cmd == 'hook':
        return hook(root)
    if a.cmd == 'list':
        reg = load_reg(root)
        print(f'在途 {len(reg)} 条线')
        for k, v in sorted(reg.items()):
            print(f'- {k}（{v.get("at")}）：{"、".join(v.get("write_set") or []) or "（没写写入集）"}')
        return 0
    if a.cmd == 'close':
        reg = load_reg(root)
        gone = reg.pop(a.line, None)
        save_reg(root, reg)
        print(f'已从在途去掉：{a.line}' if gone else f'在途里没有 {a.line}')
        return 0 if gone else 1
    text = read_text(a.src)
    res = check(root, text, getattr(a, 'line', None))
    if a.cmd == 'register' and not res['errors']:
        register(root, a.line, text, res)
        res['registered'] = a.line
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if res['errors'] else 0


if __name__ == '__main__':

    sys.exit(main())
