"""按模块生成视图页 knowledge/views/<模块>.md（kb build 时调用；定义在 decisions/modules.json）。

每页列：现行决定、沿革（被覆盖/撤回/部分覆盖）、未决问题（modules.json 的 open + 匹配到的 gap/unresolved/planned 条目）、
相关事故（incident 条目）、相关条目、关键文件。只读条目和决定记录，不读别的东西。内容没变就不写（不算生成时间那行）。
"""
import json
from pathlib import Path

import decisions as dec


def _load(root):
    return json.loads((Path(root) / 'decisions' / 'modules.json').read_text(encoding='utf-8'))['modules']


def _match(entry, terms):
    hay = ' '.join([entry.get('id', ''), entry.get('title', '')] + entry.get('scope', []) + entry.get('aliases', []) + entry.get('tags', [])).lower()
    return any(t.lower() in hay for t in terms)


def _short(text, n=90):
    text = ' '.join(str(text).split())
    return text if len(text) <= n else text[:n] + '…'


def _dec_line(r):
    q = f'；{_short(r["statement"], 80)}' if r.get('statement') else (f'；原话“{_short(r["user_quote"], 80)}”' if r.get('user_quote') else '')
    return f'- {dec.when_text(r)} {r["title"]}{q}{dec.partial_text(r)}（`{r["id"]}`）'


def write_views(root, entries, recs):
    root = Path(root)
    mods = _load(root)
    out = root / 'views'
    out.mkdir(exist_ok=True)
    stamp = dec.iso(dec.utc_now())
    index = ['# 模块视图（脚本生成，不要手改）', '', f'生成时间：{stamp}。定义在 `decisions/modules.json`，由 `kb.py build`（update.ps1）重建。', '',
             '| 模块 | 现行决定 | 未决 | 事故 | 页面 |', '|---|---|---|---|---|']
    for key, m in mods.items():
        mine = [r for r in recs if key in (r.get('scope') or []) or r['topic'].split('/')[0] == key]
        cur = sorted((r for r in mine if r['status'] == 'current'), key=lambda r: (r.get('recorded_at') or '', r['id']))
        hist = sorted((r for r in mine if r['status'] != 'current'), key=lambda r: (r.get('recorded_at') or '', r['id']))
        matched = [e for e in entries if _match(e, m.get('terms', []))]
        gaps = [e for e in matched if (e['kind'] == 'gap' or e['status'] in ('unresolved', 'planned')) and e['status'] not in ('historical', 'superseded')]
        incidents = sorted((e for e in matched if e['kind'] == 'incident'), key=lambda e: e['updated'], reverse=True)
        others = sorted((e for e in matched if e not in gaps and e not in incidents and e['status'] not in ('superseded',)),
                        key=lambda e: (e['kind'] != 'module', e['id']))
        lines = [f'# {m["title"]}（模块视图，脚本生成，不要手改）', '',
                 f'生成时间：{stamp}。现行决定取 scope 含 `{key}` 的决定记录；条目按关键词 {"、".join(m.get("terms", []))} 匹配。'
                 '引用前用 `kb.py query "<关键词>" --json` 看 head；要看沿革加 `--history`。', '',
                 f'## 现行决定（{len(cur)}）', '']
        lines += [_dec_line(r) for r in cur] or ['（无）']
        if hist:
            lines += ['', f'## 沿革（被覆盖 / 撤回，{len(hist)}）', '']
            for r in hist:
                by = '、'.join(r.get('superseded_by') or []) or '（撤回）'
                lines.append(f'- {dec.when_text(r)} {r["title"]}：{dec.STATUS_ZH[r["status"]]}，被 {by}（`{r["id"]}`）')
        lines += ['', '## 未决问题', '']
        lines += [f'- {x}' for x in m.get('open', [])]
        lines += [f'- 〔{e["kind"]}/{e["status"]}〕{e["title"]}（`{e["id"]}`，{e["updated"]}）' for e in gaps]
        if not m.get('open') and not gaps:
            lines.append('（无）')
        lines += ['', f'## 相关事故（{len(incidents)}）', '']
        lines += [f'- {e["updated"]} {e["title"]}（`{e["id"]}`）' for e in incidents] or ['（无）']
        lines += ['', f'## 相关条目（{len(others)}）', '']
        lines += [f'- 〔{e["kind"]}〕{e["title"]}（`{e["id"]}`）' + ('；引用的决定：' + '、'.join(c['id'] for c in e.get('cited_decisions', [])) if e.get('cited_decisions') else '')
                  for e in others[:40]] or ['（无）']
        if len(others) > 40:
            lines.append(f'- ……另有 {len(others) - 40} 条，用 kb.py query 查')
        files = list(m.get('key_files', []))
        for e in matched:
            if e['kind'] == 'module':
                files += [ref['path'] for ref in e.get('code_refs', []) if isinstance(ref, dict) and ref.get('path')]
        seen, uniq = set(), []
        for f in files:
            k = f.replace('\\', '/').rstrip('/').lower()
            if k not in seen:
                seen.add(k); uniq.append(f)
        lines += ['', '## 关键文件', '']
        lines += [f'- `{f}`' + ('' if Path(f).exists() else '（路径不存在，待核）') for f in uniq[:30]] or ['（无）']
        dec.write_if_changed(out / f'{key}.md', '\n'.join(lines) + '\n')
        index.append(f'| {m["title"]} | {len(cur)} | {len(m.get("open", [])) + len(gaps)} | {len(incidents)} | `views/{key}.md` |')
    index += ['', '现行决定总表：`decisions/CURRENT.md`。编号对照：`decisions/MIGRATION.md`。']
    dec.write_if_changed(out / 'README.md', '\n'.join(index) + '\n')
