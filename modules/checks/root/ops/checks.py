#!/usr/bin/env python3
"""项目的测试和核查命令，一条命令跑完，统一计数口径。只用标准库。

  python -I ops/checks.py list
  python -I ops/checks.py run [名字 ...] [--json]

只运行已获授权的命令。在 project.json 里登记：
  "checks": [
    {"name": "单元测试", "cmd": "python -m unittest discover -s tests", "cwd": ".", "timeout_s": 600,
     "count": "Ran (\\\\d+) tests?", "fail": "FAILED \\\\((?:failures|errors)=(\\\\d+)"}
  ]
  count  从输出里取“一共几条”的正则（第一个括号是数）；fail 取“失败几条”的正则。都不写就只看退出码。
计数口径（回报一律照这个写）：每个检查一行“名字：通过/失败，共 N 条，失败 M 条（退出码 X）”；
  最后一行“检查 a/b 通过”。超时或已配置 count 却未测得正数时算失败。结果写进 ops/checks/last.json。
  run 退出码 0 为全部通过，1 为检查失败，2 为配置或选择有误（未运行，保留上次结果）。
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def conf():
    try:
        d = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as exc:
        raise ValueError('无法读取或解析 project.json') from exc
    if not isinstance(d, dict) or not isinstance(d.get('checks', []), list):
        raise ValueError('project.json 须为对象，checks 须为数组')
    checks = d.get('checks', [])
    seen = set()
    for index, c in enumerate(checks, 1):
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) and c[k].strip() for k in ('name', 'cmd')):
            raise ValueError(f'第 {index} 项的 name 和 cmd 须为非空字符串')
        name = c['name']
        if name in seen:
            raise ValueError(f'重复的检查名 {name}')
        seen.add(name)
        if 'timeout_s' in c and not re.fullmatch(r'[1-9][0-9]*', str(c['timeout_s'])):
            raise ValueError(f'{name} 的 timeout_s 须为正整数')
        for key in ('count', 'fail'):
            if key in c:
                try:
                    if not isinstance(c[key], str) or not c[key].strip():
                        raise ValueError
                    re.compile(c[key])
                except (ValueError, re.error, OverflowError) as exc:
                    raise ValueError(f'{name} 的 {key} 不是有效的非空正则表达式') from exc
    return checks


def observed_number(pattern, text, missing):
    matches = re.findall(pattern, text)
    return sum(int(x if isinstance(x, str) else x[0]) for x in matches) if matches else missing


def run_one(c):
    cwd = Path(str(c.get('cwd') or '.'))
    cwd = cwd if cwd.is_absolute() else ROOT / cwd
    try:
        p = subprocess.run(c['cmd'], shell=True, cwd=str(cwd), capture_output=True, timeout=int(c.get('timeout_s') or 600),
                           env=dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1'))
        rc, out = p.returncode, p.stdout.decode('utf-8', 'replace') + '\n' + p.stderr.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        rc, out = 'timeout', ''
    except (OSError, ValueError, OverflowError):
        rc, out = 'not_started', '未能启动检查，请核对命令、工作目录和超时设置'
    total = failed = None
    issue = ''
    try:
        if c.get('count'):
            total = observed_number(c['count'], out, None)
            if total is None or total < 1:
                issue = '未匹配到检查总数或总数不为正'
        if c.get('fail'):
            failed = observed_number(c['fail'], out, 0)
    except (ValueError, TypeError):
        issue = '计数匹配结果不是整数'
    ok = rc == 0 and not failed and not issue
    result = {'name': c['name'], 'ok': ok, 'rc': rc, 'total': total, 'failed': failed, 'tail': out[-800:]}
    if issue:
        result['issue'] = issue
    return result


def line(r):
    parts = [f'共 {r["total"]} 条'] if r['total'] is not None else []
    if r.get('issue'):
        parts.append(r['issue'])
    if r['failed'] is not None:
        parts.append(f'失败 {r["failed"]} 条')
    return f'- {r["name"]}：{"通过" if r["ok"] else "失败"}' + (f'，{"，".join(parts)}' if parts else '') + f'（退出码 {r["rc"]}）'


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='项目的测试和核查')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    r = sub.add_parser('run')
    r.add_argument('names', nargs='*')
    r.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        cs = conf()
        if not cs:
            msg = 'project.json 里还没登记检查（checks）。写法见 ops/checks.py 开头的说明'
            if a.cmd == 'list':
                print(msg)
                return 0
            raise ValueError(msg)
        if a.cmd == 'list':
            for c in cs:
                print(f'- {c["name"]}：{c["cmd"]}')
            return 0
        unknown = sorted(set(a.names) - {c['name'] for c in cs})
        if unknown:
            raise ValueError('未登记的检查名 ' + '、'.join(unknown))
    except ValueError as exc:
        msg = f'未执行检查。{exc}'
        if getattr(a, 'json', False):
            print(json.dumps({'ok': False, 'error': msg, 'results': []}, ensure_ascii=False))
        else:
            print(msg)
        return 2
    pick = [c for c in cs if not a.names or c['name'] in a.names]
    res = [run_one(c) for c in pick]
    out = ROOT / 'ops' / 'checks'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'last.json').write_text(json.dumps({'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'results': res},
                                              ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for x in res:
            print(line(x))
        print(f'检查 {sum(x["ok"] for x in res)}/{len(res)} 通过')
    return 0 if res and all(x['ok'] for x in res) else 1


if __name__ == '__main__':
    sys.exit(main())
