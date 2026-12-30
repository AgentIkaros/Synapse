#!/usr/bin/env python3
"""单一数源：计算程序每次定稿产出一个带编号的发布包，下游（文档、表格、图、脚本）只读它。只用标准库。

  python -I release.py make --id <编号> --values <values.json|values.csv> [--inputs <文件> ...] [--note 说明] [--retired-extra 旧值.json]
  python -I release.py list | current | show [<编号>] [--key 键] | get <键> [--id 编号] | diff <旧编号> <新编号>
  python -I release.py export --format tex|csv|json [--id 编号] [--out 文件]
  python -I release.py scan [<文件或通配> ...] [--id 编号] [--strict] [--repo 仓库 --rev 提交 [--baseline 基线提交]]
                           [--allow 豁免表] [--draft-allow 草稿] [--json]

发布包：<releases_dir>/<编号>/ 下三个文件，建好以后不再改（同一编号不许重发）：
  values.json   {键: {value, unit, fmt, source, label}}。fmt 是 Python 格式（如 .2f），决定显示位数
  manifest.json 编号、时间、上一版、输入文件和 values.json 的 sha256、git commit（项目是 git 仓库时）、说明
  retired.json  到这一版为止，每个键被替换掉的历代旧值 {键: [旧值, ...]}，给 scan 查旧数用
  <releases_dir>/CURRENT 一行，现行编号。
values 文件：JSON 写 {键: 值} 或 {键: {value, unit, fmt, source, label}}；CSV 表头 key,value[,unit,fmt,source,label]。
export tex：生成 \\V{键}（数 + 单位）和 \\Vn{键}（只有数）两个宏；文档里写 \\V{key}，换版只重新 export。
scan：从文档里抽出数（认单位并换算：kg 和 t、mm 和 m……；按文中写的位数四舍五入后比对；40,000 算一个数），报三类：
  old       命中某个键的旧值、又不等于它的现行值 → 改成现行值或改用宏
  mismatch  同一行写了某个键的 label，旁边的数却不是现行值
  nosource  （--strict）带了 scan_units 里单位的数，对不上任何现行值
  行里写 numscan:ok 的、豁免表（allow.csv：file,value,unit,note；file 留空表示所有文件）登记过的跳过。
  --repo/--rev 用 git show 读某个提交，不碰工作区；--baseline 再扫一遍基线提交，原来就有的标“原来就有”，只提示不算问题。
  退出码：1 有新增的旧值或不符；0 没有；2 用法错。单位表可在 config.units 里补：{"单位": ["量纲", 换算到基准单位的系数]}。
配置在 project.json 的 modules.release.config：releases_dir、scan_units、scan_globs。
"""
import argparse
import csv
import fnmatch
from datetime import datetime, timezone
import glob as globmod
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MOD = 'release'
DEFAULTS = {'releases_dir': 'releases', 'scan_units': [], 'scan_globs': ['**/*.tex']}
ID_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,40}')


class Fail(Exception):
    pass


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return Path.cwd()


ROOT = find_root()


def cfg():
    try:
        pj = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        pj = {}
    c = dict(DEFAULTS)
    c.update(((pj.get('modules') or {}).get(MOD) or {}).get('config') or {})
    return c


def rdir():
    p = Path(str(cfg()['releases_dir']))
    return p if p.is_absolute() else ROOT / p


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, p)


def current_id():
    f = rdir() / 'CURRENT'
    return f.read_text(encoding='utf-8').strip() if f.is_file() else None


def load(rid=None):
    rid = rid or current_id()
    if not rid:
        raise Fail('还没有发布包：先 release.py make --id <编号> --values <文件>')
    d = rdir() / rid
    if not (d / 'values.json').is_file():
        raise Fail(f'没有这个发布包：{rid}（release.py list 看有哪些）')
    rd = lambda n: json.loads((d / n).read_text(encoding='utf-8')) if (d / n).is_file() else {}  # noqa: E731
    return rid, rd('values.json'), rd('manifest.json'), rd('retired.json')


def norm_entry(v):
    if isinstance(v, dict):
        e = {k: v.get(k) for k in ('value', 'unit', 'fmt', 'source', 'label') if v.get(k) not in (None, '')}
    else:
        e = {'value': v}
    if 'value' not in e:
        raise Fail(f'值缺 value：{v}')
    try:
        x = float(str(e['value']).replace(',', ''))
        e['value'] = int(x) if re.fullmatch(r'-?\d+', str(e['value']).strip()) else x
    except ValueError:
        pass
    return e


def read_values(path):
    p = Path(path)
    if p.suffix.lower() == '.csv':
        with open(p, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        if not rows or 'key' not in rows[0] or 'value' not in rows[0]:
            raise Fail('CSV 要有表头 key,value（可选 unit,fmt,source,label）')
        return {r['key'].strip(): norm_entry(r) for r in rows if (r.get('key') or '').strip()}
    data = json.loads(p.read_text(encoding='utf-8-sig'))
    return {str(k): norm_entry(v) for k, v in data.items()}


def git_commit():
    try:
        p = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True, timeout=10)
        d = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain'], capture_output=True, timeout=10)
        if p.returncode == 0:
            return p.stdout.decode().strip() + ('（工作区有未提交的改动）' if d.stdout.strip() else '')
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def make(rid, values_path, inputs=(), note=None, retired_extra=None):
    if not ID_RE.fullmatch(rid or ''):
        raise Fail('编号只能用字母、数字、点、下划线、短横线，如 R01、2026-12-a')
    d = rdir() / rid
    if d.exists():
        raise Fail(f'发布包 {rid} 已存在：发布包不改，换一个新编号')
    vals = read_values(values_path)
    prev = current_id()
    retired = {}
    if prev:
        _, pv, _, pr = load(prev)
        retired = {k: list(v) for k, v in pr.items()}
        for k, e in pv.items():
            if k in vals and vals[k]['value'] != e['value'] and e['value'] not in retired.setdefault(k, []):
                retired[k].append(e['value'])
            if k not in vals:
                retired.setdefault(k, []).append(e['value'])
        retired = {k: v for k, v in retired.items() if v}
    if retired_extra:
        for k, olds in json.loads(Path(retired_extra).read_text(encoding='utf-8-sig')).items():
            for o in olds:
                if o not in retired.setdefault(k, []) and (k not in vals or o != vals[k]['value']):
                    retired[k].append(o)
        retired = {k: v for k, v in retired.items() if v}
    d.mkdir(parents=True)
    write_json(d / 'values.json', vals)
    write_json(d / 'retired.json', retired)
    man = {'id': rid, 'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'previous': prev,
           'values_sha256': sha(d / 'values.json'), 'inputs': {}, 'git_commit': git_commit(), 'note': note or ''}
    for f in inputs:
        fp = Path(f)
        fp = fp if fp.is_absolute() else ROOT / fp
        if not fp.is_file():
            raise Fail(f'输入文件不存在：{f}')
        try:
            key = fp.resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:
            key = fp.name
        man['inputs'][key] = sha(fp)
    write_json(d / 'manifest.json', man)
    (rdir() / 'CURRENT').write_text(rid + '\n', encoding='utf-8')
    changed = sum(1 for k in vals if prev and k in retired)
    return f'已发布 {rid}：{len(vals)} 个值' + (f'，相对 {prev} 有 {changed} 个键换过值' if prev else '') + f'；现行编号改成 {rid}'


def fmt_value(e):
    v, f = e['value'], e.get('fmt')
    if f and isinstance(v, (int, float)):
        try:
            return format(v, f)
        except ValueError:
            pass
    return str(v)


def tex_escape_unit(u):
    return u.replace('%', '\\%')


def export(fmt, rid=None):
    rid, vals, _, _ = load(rid)
    if fmt == 'json':
        return json.dumps({k: {**e, 'text': fmt_value(e)} for k, e in vals.items()}, ensure_ascii=False, indent=1, sort_keys=True)
    if fmt == 'csv':
        rows = ['key,value,unit,source']
        for k, e in sorted(vals.items()):
            rows.append(','.join('"' + str(x).replace('"', '""') + '"' for x in (k, fmt_value(e), e.get('unit', ''), e.get('source', ''))))
        return '\n'.join(rows) + '\n'
    L = [f'% 由 release.py export 从发布包 {rid} 生成，不要手改。换版只重新 export。',
         '\\makeatletter',
         '\\providecommand\\V[1]{\\@ifundefined{relv@#1}{\\textbf{??#1}}{\\csname relv@#1\\endcsname}}',
         '\\providecommand\\Vn[1]{\\@ifundefined{relvn@#1}{\\textbf{??#1}}{\\csname relvn@#1\\endcsname}}']
    for k, e in sorted(vals.items()):
        num = fmt_value(e)
        unit = e.get('unit')
        both = num + ('\\,' + tex_escape_unit(unit) if unit else '')
        L.append(f'\\expandafter\\def\\csname relv@{k}\\endcsname{{{both}}}')
        L.append(f'\\expandafter\\def\\csname relvn@{k}\\endcsname{{{num}}}')
    L += ['\\makeatother', f'\\def\\ReleaseId{{{rid}}}']
    return '\n'.join(L) + '\n'


def _num(s):
    try:
        return float(s.replace('−', '-').replace(',', ''))
    except ValueError:
        return None


def _same(a, b):
    if a is None or b is None:
        return False
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _matches(lit, e):
    """字面数 lit（字符串）是不是这个值：按 fmt 显示的文字一致，或数值相等。"""
    x = _num(lit)
    if lit == fmt_value(e):
        return True
    v = e['value'] if isinstance(e['value'], (int, float)) else _num(str(e['value']))
    return _same(x, v)


# ---------- 旧数扫描：认单位、换算、按文中位数比对 ----------

# 单位 → (量纲, 换算到基准单位的系数)。project.json 的 modules.release.config.units 可以补充或改写：{"单位": ["量纲", 系数]}
UNITS = {
    'g': ('mass', 1e-3), 'kg': ('mass', 1.0), 't': ('mass', 1e3),
    'mm': ('len', 1e-3), 'cm': ('len', 1e-2), 'm': ('len', 1.0), 'km': ('len', 1e3), 'in': ('len', 0.0254), 'ft': ('len', 0.3048),
    'mm2': ('area', 1e-6), 'cm2': ('area', 1e-4), 'm2': ('area', 1.0), 'mm3': ('vol', 1e-9), 'm3': ('vol', 1.0), 'L': ('vol', 1e-3),
    'ms': ('time', 1e-3), 's': ('time', 1.0), 'min': ('time', 60.0), 'h': ('time', 3600.0),
    'm/s': ('speed', 1.0), 'km/h': ('speed', 1 / 3.6),
    'N': ('force', 1.0), 'kN': ('force', 1e3), 'MN': ('force', 1e6),
    'Pa': ('press', 1.0), 'kPa': ('press', 1e3), 'MPa': ('press', 1e6), 'GPa': ('press', 1e9), 'bar': ('press', 1e5),
    'J': ('energy', 1.0), 'kJ': ('energy', 1e3), 'MJ': ('energy', 1e6), 'kWh': ('energy', 3.6e6),
    'W': ('power', 1.0), 'kW': ('power', 1e3), 'MW': ('power', 1e6),
    'V': ('volt', 1.0), 'kV': ('volt', 1e3), 'A': ('amp', 1.0), 'mA': ('amp', 1e-3),
    'Hz': ('freq', 1.0), 'kHz': ('freq', 1e3), 'MHz': ('freq', 1e6),
    'deg': ('angle', 1.0), 'rad': ('angle', 57.29577951308232), '%': ('pct', 1.0), 'K': ('temp', 1.0),
}
ALIASES = {'tonne': 't', 'tonnes': 't', '°': 'deg', 'degrees': 'deg', 'kph': 'km/h', 'l': 'L'}
NUM_RE = re.compile(r'(?<![\w.,])[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w,]\d|[\w])')   # 40,000 算一个数
SKIP_CMDS = re.compile(r'\\(?:label|ref|eqref|cref|Cref|pageref|cite[a-z]*|includegraphics|input|include|href|url|hspace|vspace|'
                       r'setlength|addtolength|resizebox|scalebox|rule|Vn?)\*?(?:\[[^\]]*\])*(?:\{[^{}]*\})*')
LENGTH_CTX = re.compile(r'(?:width|height|scale|trim|angle)\s*=\s*$')


def units():
    t = dict(UNITS)
    for u, v in (cfg().get('units') or {}).items():
        if isinstance(v, (list, tuple)) and len(v) == 2:
            t[u] = (str(v[0]), float(v[1]))
    return t


def norm_unit(u):
    u = (u or '').strip()
    u = u.replace('²', '2').replace('³', '3').replace('^2', '2').replace('^3', '3')
    return ALIASES.get(u, u)


def detex(line):
    """把 LaTeX 写法化成“数 单位”的纯文本，便于抽取。"""
    s = re.sub(r'(?<!\\)%.*$', '', line)
    s = re.sub(r'\\(?:SI|qty)\{([^{}]*)\}\{([^{}]*)\}', lambda m: m.group(1) + ' ' + m.group(2).replace('\\', ''), s)
    s = re.sub(r'\\num\{([^{}]*)\}', r'\1', s)
    s = SKIP_CMDS.sub(' ', s)
    s = re.sub(r'\$?\^\{?\\circ\}?\$?|\\textdegree|\\degree', ' deg', s)
    s = s.replace('\\%', '%')
    s = re.sub(r'\$\^\{?([23])\}?\$|\^\{([23])\}', lambda m: m.group(1) or m.group(2), s)
    s = re.sub(r'\\[,;: ]|~|\\thinspace|\{\}', ' ', s)
    return s


def decimals(s):
    return len(s.split('.')[1]) if '.' in s else 0


def literal_pool(vals, retired, table):
    """把现行值和旧值换成基准单位：[(量纲, 基准值, 键)]。"""
    def dimf(e):
        return table.get(norm_unit((e or {}).get('unit')))
    cur, old = [], []
    for k, e in vals.items():
        df = dimf(e)
        if df and isinstance(e.get('value'), (int, float)):
            cur.append((df[0], e['value'] * df[1], k))
    for k, olds in retired.items():
        df = dimf(vals.get(k)) or None
        for o in olds if df else []:
            if isinstance(o, (int, float)):
                old.append((df[0], o * df[1], k))
    return cur, old


def near(x_base, dec, f, pool, dim):
    tol = 0.5 * 10 ** (-dec) * f * 1.0001 + 1e-12
    return [k for d, v, k in pool if d == dim and abs(v - x_base) <= tol]


def read_allow(path):
    out = []
    if path and Path(path).is_file():
        with open(path, encoding='utf-8-sig', newline='') as fh:
            for r in csv.DictReader(fh):
                out.append(((r.get('file') or '').strip(), (r.get('value') or '').strip(), norm_unit(r.get('unit') or '')))
    return out


def scan_one(name, text, vals, retired, cur, old, table, allow, strict):
    out = []
    unit_alt = '|'.join(re.escape(u) for u in sorted(set(table) | set(ALIASES), key=len, reverse=True))
    tok = re.compile(r'(' + NUM_RE.pattern + r')\s*(' + unit_alt + r')(?![A-Za-z0-9])')
    for i, line in enumerate(text.split('\n'), 1):
        if 'numscan:ok' in line or line.lstrip().startswith('%'):
            continue
        body = detex(line)
        if not body.strip():
            continue
        used = []
        for m in tok.finditer(body):
            if LENGTH_CTX.search(body[:m.start()]):
                continue
            lit, u = m.group(1), norm_unit(m.group(2))
            if u not in table:
                continue
            used.append(m.span(1))
            if any(af in ('', name) and av == lit and au == u for af, av, au in allow):
                continue
            dim, f = table[u]
            x = _num(lit)
            hit = near(x * f, decimals(lit), f, cur, dim)
            if hit:
                continue
            o = near(x * f, decimals(lit), f, old, dim)
            if o:
                k = o[0]
                out.append({'kind': 'old', 'file': name, 'line': i, 'text': f'{lit} {u}', 'key': k,
                            'now': (fmt_value(vals[k]) + (' ' + vals[k].get('unit', '') if vals[k].get('unit') else '')) if k in vals else '（已删掉）',
                            'context': line.strip()[:160]})
            elif strict:
                out.append({'kind': 'nosource', 'file': name, 'line': i, 'text': f'{lit} {u}', 'key': None, 'now': None, 'unit': u, 'value': lit,
                            'context': line.strip()[:160]})
        for m in NUM_RE.finditer(body):        # 没带单位的数：只对没有单位的键查旧值
            if any(a <= m.start() < b for a, b in used):
                continue
            lit = m.group(0)
            for k, olds in retired.items():
                e = vals.get(k)
                if e and table.get(norm_unit(e.get('unit'))):
                    continue
                if any(_matches(lit, {'value': ov, 'fmt': (e or {}).get('fmt')}) for ov in olds) and not (e and _matches(lit, e)):
                    out.append({'kind': 'old', 'file': name, 'line': i, 'text': lit, 'key': k, 'now': fmt_value(e) if e else '（已删掉）',
                                'context': line.strip()[:160]})
                    break
        for k, e in vals.items():
            lab = e.get('label')
            if lab and lab in body and not any(x['line'] == i and (x['key'] == k or x['kind'] == 'old') for x in out):
                after = body.split(lab, 1)[1][:60]
                nums = [mm.group(0) for mm in NUM_RE.finditer(after)]
                df = table.get(norm_unit(e.get('unit')))
                ok_unit = df and isinstance(e.get('value'), (int, float)) and any(
                    table.get(norm_unit(mm.group(2))) and table[norm_unit(mm.group(2))][0] == df[0]
                    and near(_num(mm.group(1)) * table[norm_unit(mm.group(2))][1], decimals(mm.group(1)), table[norm_unit(mm.group(2))][1],
                             [(df[0], e['value'] * df[1], k)], df[0]) for mm in tok.finditer(after))
                if nums and not ok_unit and not any(_matches(n, e) for n in nums[:2]):
                    out.append({'kind': 'mismatch', 'file': name, 'line': i, 'text': nums[0], 'key': k, 'now': fmt_value(e),
                                'context': line.strip()[:160]})
    return out


def git_out(repo, *args):
    p = subprocess.run(['git', '-C', str(repo), *args], capture_output=True)
    if p.returncode != 0:
        raise Fail(f'git {" ".join(args)} 失败：{p.stderr.decode("utf-8", "replace").strip()}')
    return p.stdout.decode('utf-8', 'replace')


def sources(patterns, repo=None, rev=None):
    """[(名字, 文本)]。给了 repo 和 rev 就用 git show 读那个提交里的文件，不碰工作区。"""
    if repo and rev:
        names = git_out(repo, 'ls-tree', '-r', '--name-only', rev).splitlines()
        pats = patterns or ['**/*.tex']
        pick = [n for n in names if any(fnmatch.fnmatch(n, p) or fnmatch.fnmatch(n, p.replace('**/', '')) or n == p for p in pats)]
        return [(n, git_out(repo, 'show', f'{rev}:{n}')) for n in pick]
    files = []
    for pat in patterns:
        p = Path(pat)
        hits = [Path(x) for x in globmod.glob(str(p if p.is_absolute() else ROOT / p), recursive=True)]
        files += [h for h in hits if h.is_file()]
    out = []
    for f in sorted(set(files)):
        try:
            rel = f.resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:
            rel = f.as_posix()
        out.append((rel, f.read_text(encoding='utf-8', errors='replace')))
    return out


def scan(patterns, rid=None, strict=False, repo=None, rev=None, baseline=None, allow_file=None):
    """baseline：另一个提交（通常是远端现稿）。给了就只把“这次新增的”算问题，原来就有的标 known。"""
    rid, vals, _, retired = load(rid)
    table = units()
    cur, old = literal_pool(vals, retired, table)
    allow = read_allow(allow_file or (rdir() / 'allow.csv'))
    srcs = sources(patterns, repo, rev)
    rows = []
    for name, text in srcs:
        rows += scan_one(name, text, vals, retired, cur, old, table, allow, strict)
    if baseline and repo:
        base = set()
        for name, text in sources(patterns, repo, baseline):
            base |= {(x['kind'], x['file'], x['text'], x['context']) for x in scan_one(name, text, vals, retired, cur, old, table, allow, strict)}
        for x in rows:
            x['known'] = (x['kind'], x['file'], x['text'], x['context']) in base
    seen, uniq = set(), []
    for x in rows:
        k = (x['kind'], x['file'], x['line'], x['text'], x['key'])
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return rid, len(srcs), uniq


def write_allow_draft(path, rows):
    """把这次对不上的数（nosource、old）写成豁免草稿，人核过再并进 allow.csv。"""
    p = Path(path)
    p = p if p.is_absolute() else ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with open(p, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['file', 'value', 'unit', 'note'])
        for x in rows:
            if x['kind'] not in ('nosource', 'old'):
                continue
            parts = x['text'].split(' ', 1)
            k = (x['file'], parts[0], parts[1] if len(parts) > 1 else '')
            if k not in seen:
                seen.add(k)
                w.writerow([*k, ('待核（命中旧值 ' + str(x['key']) + '）：' if x['kind'] == 'old' else '待核：') + x.get('context', '')[:60]])
    return p


def blocking(rows):
    return [x for x in rows if x['kind'] in ('old', 'mismatch') and not x.get('known')]


def scan_text(rid, n, rows):
    zh = {'old': '旧值', 'mismatch': '和现行值不符', 'nosource': '没有来源'}
    new = blocking(rows)
    known = [x for x in rows if x.get('known')]
    L = [f'对照发布包 {rid} 扫了 {n} 个文件：' + ('没发现问题' if not rows else f'{len(rows)} 处要看' + (f'（其中 {len(known)} 处原来就有）' if known else ''))]
    for x in rows[:200]:
        tail = f'；{x["key"]} 现行 {x["now"]}' if x['key'] else ''
        L.append(f'- {x["file"]}:{x["line"]} [{zh[x["kind"]]}] {x["text"]}{tail}' + ('（原来就有）' if x.get('known') else ''))
    if rows:
        L.append('改成现行值，或改用宏 \\V{键}；确实不是这个量的，在那一行写 numscan:ok，或登记进豁免表（--draft-allow 出草稿）')
    if known and not new:
        L.append('这次改动没有新增旧数；原来就有的只提示，不拦')
    return '\n'.join(L)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='单一数源：发布包')
    sub = ap.add_subparsers(dest='cmd', required=True)
    mk = sub.add_parser('make')
    mk.add_argument('--id', required=True)
    mk.add_argument('--values', required=True)
    mk.add_argument('--inputs', nargs='*', default=[])
    mk.add_argument('--note')
    mk.add_argument('--retired-extra', help='另外的历代旧值 {键: [旧值...]}（比如适配器从旧表里算出来的），并进 retired.json')
    sub.add_parser('list')
    sub.add_parser('current')
    sh = sub.add_parser('show')
    sh.add_argument('id', nargs='?')
    sh.add_argument('--key')
    g = sub.add_parser('get')
    g.add_argument('key')
    g.add_argument('--id')
    df = sub.add_parser('diff')
    df.add_argument('old')
    df.add_argument('new')
    ex = sub.add_parser('export')
    ex.add_argument('--format', required=True, choices=['tex', 'csv', 'json'])
    ex.add_argument('--id')
    ex.add_argument('--out')
    sc = sub.add_parser('scan')
    sc.add_argument('files', nargs='*')
    sc.add_argument('--id')
    sc.add_argument('--strict', action='store_true')
    sc.add_argument('--json', action='store_true')
    sc.add_argument('--repo', help='从这个 git 仓库读（配 --rev），不碰工作区')
    sc.add_argument('--rev', help='读哪个提交，例如 origin/main 或 HEAD')
    sc.add_argument('--baseline', help='基线提交（通常是远端现稿）：只把这次新增的旧数算问题，原来就有的只提示')
    sc.add_argument('--allow', help='豁免表 CSV（file,value,unit,note），缺省 <releases_dir>/allow.csv')
    sc.add_argument('--draft-allow', help='把这次对不上的数写成豁免草稿（人核过再并进豁免表）')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'make':
            print(make(a.id, a.values, a.inputs, a.note, a.retired_extra))
        elif a.cmd == 'list':
            d = rdir()
            cur = current_id()
            ids = sorted(x.name for x in d.iterdir() if (x / 'values.json').is_file()) if d.is_dir() else []
            print(f'发布包 {len(ids)} 个' + (f'，现行 {cur}' if cur else ''))
            for i in ids:
                man = json.loads((d / i / 'manifest.json').read_text(encoding='utf-8'))
                print(f'- {i}（{man.get("at")}）' + (f'：{man["note"]}' if man.get('note') else '') + ('  ← 现行' if i == cur else ''))
        elif a.cmd == 'current':
            print(current_id() or '还没有发布包')
        elif a.cmd == 'show':
            rid, vals, man, _ = load(a.id)
            if a.key:
                if a.key not in vals:
                    raise Fail(f'{rid} 里没有键 {a.key}')
                print(json.dumps(vals[a.key], ensure_ascii=False))
            else:
                print(json.dumps({'manifest': man, 'values': len(vals)}, ensure_ascii=False, indent=1))
        elif a.cmd == 'get':
            rid, vals, _, _ = load(a.id)
            if a.key not in vals:
                raise Fail(f'{rid} 里没有键 {a.key}')
            print(fmt_value(vals[a.key]))
        elif a.cmd == 'diff':
            _, va, _, _ = load(a.old)
            _, vb, _, _ = load(a.new)
            keys = sorted(set(va) | set(vb))
            rows = [(k, fmt_value(va[k]) if k in va else '—', fmt_value(vb[k]) if k in vb else '—') for k in keys
                    if (va.get(k) or {}).get('value') != (vb.get(k) or {}).get('value')]
            print(f'{a.old} → {a.new}：{len(rows)} 个键变了')
            for k, x, y in rows:
                print(f'- {k}：{x} → {y}')
        elif a.cmd == 'export':
            text = export(a.format, a.id)
            if a.out:
                o = Path(a.out)
                o = o if o.is_absolute() else ROOT / o
                o.parent.mkdir(parents=True, exist_ok=True)
                o.write_text(text, encoding='utf-8', newline='\n')
                print(f'已写 {o.as_posix()}')
            else:
                sys.stdout.write(text)
        elif a.cmd == 'scan':
            pats = a.files or cfg()['scan_globs']
            if (a.rev or a.baseline) and not a.repo:
                raise Fail('--rev、--baseline 要和 --repo 一起用')
            rid, n, rows = scan(pats, a.id, a.strict, a.repo, a.rev or ('HEAD' if a.repo else None), a.baseline, a.allow)
            if a.draft_allow:
                print(f'豁免草稿：{write_allow_draft(a.draft_allow, rows).as_posix()}（人核过再并进豁免表）', file=sys.stderr)
            print(json.dumps(rows, ensure_ascii=False, indent=1) if a.json else scan_text(rid, n, rows))
            return 1 if blocking(rows) else 0
        return 0
    except Fail as e:
        sys.stderr.write(f'release.py：{e}\n')
        return 2
    except (OSError, ValueError) as e:
        sys.stderr.write(f'release.py：{e}\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
