#!/usr/bin/env python3
"""适配器样板：把“编号 / 值 / 单位”一类的表格转成发布包的值文件（values.csv），带位数和单位换算的显示规则。只用标准库。

  python -I table_to_values.py --table <表.csv> [--table ...] --out <values.csv>
         [--id-col 编号] [--value-col 值] [--unit-col 单位] [--label-col 量] [--source-col 出处] [--fmt-col 位数]
         [--display <显示规则.csv>] [--previous <旧表.csv 或旧 values.json> ...] [--history-out <retired_extra.json>]

- 列名缺省按英文（id、value、unit、label、source、fmt），用 --*-col 改成您使用的列名（比如中文表头）。值不是数的行跳过并列出来。
- 位数：表里有位数列就用它（写 2 表示两位小数，或直接写 Python 格式 .2f）；没有就按表里写的样子保留小数位。
- 显示规则（--display，CSV 表头 key,unit,fmt[,factor]）：给某个键另加一个换了单位的键 <键>@<单位>，例如 mass 是 kg，
  规则 “mass,t,.1f” 就多出 mass@t（换算系数按单位表自动算；单位表认不出的写 factor）。文档里写 \\V{mass@t}。
- 旧表（--previous）：上一版的同类表或上一版发布包的 values.json。和现行值不同的数写进 --history-out，
  发包时 release.py make --retired-extra <它>，第一次发包的旧数扫描就有历代旧值可查。
写完后：release.py make --id <编号> --values <values.csv> [--retired-extra <retired_extra.json>]
这是样板：每个项目的表不一样，复制一份改列名和过滤条件即可，不要在这里写项目专有的规则。
"""
import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402


def num(s):
    try:
        return float(str(s).replace(',', '').replace('−', '-').strip())
    except ValueError:
        return None


def fmt_of(raw_value, fmt_cell):
    f = (fmt_cell or '').strip()
    if f.isdigit():
        return f'.{f}f'
    if f:
        return f
    s = str(raw_value).strip().replace(',', '')
    return f'.{len(s.split(".")[1])}f' if '.' in s and s.replace('.', '', 1).replace('-', '', 1).isdigit() else None


def read_table(path, cols):
    p = Path(path)
    if p.suffix.lower() == '.json':      # 上一版发布包的 values.json
        data = json.loads(p.read_text(encoding='utf-8-sig'))
        return {k: {'value': (v.get('value') if isinstance(v, dict) else v), 'unit': (v.get('unit') if isinstance(v, dict) else '')}
                for k, v in data.items()}, []
    out, skipped = {}, []
    with open(p, encoding='utf-8-sig', newline='') as fh:
        r = csv.DictReader(fh)
        miss = [c for c in (cols['id'], cols['value']) if c not in (r.fieldnames or [])]
        if miss:
            raise SystemExit(f'{p.name} 里没有列 {"、".join(miss)}（现有：{"、".join(r.fieldnames or [])}）；用 --id-col / --value-col 指定')
        for row in r:
            k = (row.get(cols['id']) or '').strip()
            if not k:
                continue
            x = num(row.get(cols['value']))
            if x is None:
                skipped.append(f'{p.name}:{k}={row.get(cols["value"])}')
                continue
            e = {'value': int(x) if x.is_integer() and '.' not in str(row.get(cols['value'])) else x,
                 'unit': (row.get(cols['unit']) or '').strip() if cols['unit'] else '',
                 'label': (row.get(cols['label']) or '').strip() if cols['label'] else '',
                 'source': (row.get(cols['source']) or '').strip() if cols['source'] else '',
                 'fmt': fmt_of(row.get(cols['value']), row.get(cols['fmt']) if cols['fmt'] else '')}
            out[k] = e
    return out, skipped


def convert(value, from_u, to_u, factor=None):
    if factor:
        return value * float(factor)
    t = release.units()
    a, b = t.get(release.norm_unit(from_u)), t.get(release.norm_unit(to_u))
    if not a or not b or a[0] != b[0]:
        raise SystemExit(f'没法把 {from_u} 换成 {to_u}：单位表里没有或量纲不同，在显示规则里写 factor')
    return value * a[1] / b[1]


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='表格 → 发布包值文件（样板）')
    ap.add_argument('--table', action='append', required=True)
    ap.add_argument('--out', required=True)
    for k, d in (('id', 'id'), ('value', 'value'), ('unit', 'unit'), ('label', 'label'), ('source', 'source'), ('fmt', 'fmt')):
        ap.add_argument(f'--{k}-col', default=d)
    ap.add_argument('--display')
    ap.add_argument('--previous', action='append', default=[])
    ap.add_argument('--history-out')
    a = ap.parse_args(argv)
    cols = {k: getattr(a, f'{k}_col') for k in ('id', 'value', 'unit', 'label', 'source', 'fmt')}
    vals, skipped = {}, []
    for t in a.table:
        v, s = read_table(t, cols)
        dup = sorted(set(v) & set(vals))
        if dup:
            raise SystemExit(f'编号重复：{"、".join(dup[:8])}（同一个编号只能在一张表里）')
        vals.update(v)
        skipped += s
    if a.display:
        with open(a.display, encoding='utf-8-sig', newline='') as fh:
            for r in csv.DictReader(fh):
                k, u = (r.get('key') or '').strip(), (r.get('unit') or '').strip()
                if k not in vals:
                    raise SystemExit(f'显示规则里的键 {k} 不在表里')
                e = vals[k]
                vals[f'{k}@{u}'] = {'value': convert(e['value'], e['unit'], u, r.get('factor')), 'unit': u,
                                    'fmt': (r.get('fmt') or '').strip() or e.get('fmt'), 'label': e.get('label', ''),
                                    'source': f'{k} 换算成 {u}'}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['key', 'value', 'unit', 'fmt', 'source', 'label'])
        for k in sorted(vals):
            e = vals[k]
            w.writerow([k, repr(e['value']) if isinstance(e['value'], float) else e['value'], e.get('unit') or '', e.get('fmt') or '',
                        e.get('source') or '', e.get('label') or ''])
    hist = {}
    for prev in a.previous:
        pv, _ = read_table(prev, cols)
        for k, e in pv.items():
            if k in vals and isinstance(e.get('value'), (int, float)) and e['value'] != vals[k]['value']:
                old = e['value'] * (convert(1.0, e['unit'], vals[k]['unit']) if e.get('unit') and vals[k].get('unit') and e['unit'] != vals[k]['unit'] else 1)
                if old not in hist.setdefault(k, []):
                    hist[k].append(old)
    if a.history_out:
        Path(a.history_out).write_text(json.dumps({k: v for k, v in hist.items() if v}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'写了 {out.as_posix()}：{len(vals)} 个值' + (f'；旧值 {sum(map(len, hist.values()))} 个 → {a.history_out}' if a.history_out else '')
          + (f'；跳过不是数的 {len(skipped)} 行：{"、".join(skipped[:8])}' if skipped else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
