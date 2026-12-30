#!/usr/bin/env python3
"""模块和模块组：列出、安装、卸载、查看状态。只用标准库。属于模板的薄核心。

  python -I ops/module.py list [--json]          模板里有哪些模块和模块组（一句话说明、本项目装没装），开场列表也用它
  python -I ops/module.py install <模块名> [--set 键=值 ...] [--no-hooks]   装进本项目（先自动装它依赖的模块；--set 顺手填接入信息）
  python -I ops/module.py install-group <组名> [--no-hooks]   一次装一组模块（组只是一份清单，见模板的 modules/_groups/）
  python -I ops/module.py hooks <模块名> on|off   单独启用或撤掉这个模块的 hook（状态记在 project.json 的 modules.<模块名>.hooks）
  python -I ops/module.py uninstall <模块名>      从本项目卸掉（有别的模块依赖它时拒绝）
  python -I ops/module.py status [--brief|--json] 本项目装了哪些、是不是最新、接入信息还差什么
  python -I ops/module.py config <模块名> 键=值 ...   补接入信息（写进 project.json 的 modules.<模块名>.config）

模块在模板目录的 modules/<模块名>/（project.json 的 template_root 指向模板目录）。module.json 里可以写：
  name、version、summary（一句话，不超过 30 字）、requires（必需的其他模块）
  files      复制到本项目 modules/<模块名>/ 下的文件（规则 RULES.md、工具）
  root       true：模块的 root/ 目录按原样的相对路径装进项目根（比如 root/knowledge/tools/kb.py → knowledge/tools/kb.py）；
             test_*.py 留在模板里不复制（例外：放在 tests/ 目录里的随模块装进项目，项目里能直接跑）；keep 里列的文件（项目自己会改的配置）已存在就不覆盖
  detect     这些文件都在、却没登记的，算“旧项目已装”（用旧模板建的项目）：不动它，依赖也算满足
  hooks      登记进 .synapse/host.json 的事件处理器，同一事件下按处理器 id 去重。
             装的时候加 --no-hooks 就不登记，project.json 记 hooks: "off"，以后更新也不会自己装上；要启用运行 hooks <模块> on。
             这个开关只管模块自己的 hook；薄核心的守卫（禁区、递归删除、模板只读）不受影响，模块登记进 guard 的禁区照样生效
  project    project.json 顶层缺省配置（只补缺的，不改已有的值）
  guard      project.json 的 guard 里追加的 protect_paths / protect_allow_commands
  agents     AGENTS.md 片段文件：按“## 段名”分段，写进 AGENTS.md 同名段的模块区（modules:段名 两行注释之间）；
             agents_marker 那段文字已经在 AGENTS.md 里（旧项目），就不再加；order 定先后
  config / required / setup / selfcheck   接入配置、必填项、装卸脚本、开工自检命令（同以前）
装：已装的再装一次就是更新：本模块装过、项目没改过的文件按新版覆盖（旧文件先改名成 .bak-<旧版本>）；配置只补缺的项，不动已填的值。
    项目里已有同名、但不是本模块装的那一版的文件（项目自己的工具、改过的文件、旧项目原有的），一律不覆盖：模块版另存为
    <文件名>.<模块>-<版本>，安装输出和开工自检都会提示；确认要换成模块版，加 --overwrite（旧的改名 .bak-<版本> 留着）。
    哪个文件是本模块装的那一版，看 modules/<模块>/installed.json 里记的哈希。
卸：AGENTS.md 里它写的、project.json 的登记、host.json 里它的 hook 去掉；文件挪到 modules/_removed/<模块名>-<时间>/，不删。
    项目数据（条目、记录、日志、收件箱）不是模块文件，一概不动。project.json 里补的缺省配置和 guard 条目留着。
缺必填的接入信息不卡安装：先装好、配置里留空，status 和开工自检报“还差：……”。
旧方式开的协作（project.json 里有 collab.enabled 为 true、没有 modules.collab）算作已装 collab；install collab 会把旧配置搬进模块。
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BEGIN, END = '<!-- modules:begin -->', '<!-- modules:end -->'
TEXT = {'.md', '.py', '.json', '.txt', '.sty', '.tex', '.ps1'}
ROOT_TEXT = {'.md', '.json', '.txt'}          # root/ 里只有这些填占位（和新建项目时一样；.py 原样复制）
NAME_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')
SUMMARY_MAX = 30          # 一句话简介的字数上限（module.json 的 summary）
SETTINGS = ROOT / '.synapse' / 'host.json'


class Fail(Exception):
    pass


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load_pj():
    p = ROOT / 'project.json'
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as e:
        raise Fail(f'project.json 读不了：{e}')


def save_json(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def save_pj(d):
    save_json(ROOT / 'project.json', d)


def library(pj=None):
    pj = pj or load_pj()
    tr = str(pj.get('template_root') or '').strip()
    lib = Path(os.environ.get('MODULES_LIBRARY') or ((ROOT / tr).resolve() / 'modules' if tr else ''))
    return lib if str(lib) and lib.is_dir() else None


def meta(lib, name):
    if not NAME_RE.fullmatch(name or ''):
        raise Fail(f'模块名只能用小写字母、数字、短横线：{name}')
    f = (lib / name / 'module.json') if lib else None
    if not f or not f.is_file():
        raise Fail(f'模板里没有模块 {name}（ops/module.py list 看有哪些）')
    m = json.loads(f.read_text(encoding='utf-8'))
    m['dir'] = f.parent
    return m


def installed_meta(name):
    try:
        return json.loads((ROOT / 'modules' / name / 'module.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- 占位

def values(pj):
    """(json 用的值, 文档用的值)，和新建项目时 tools/scaffold.py 填的一样。"""
    py = str(pj.get('python') or sys.executable)
    pyf = Path(py).as_posix()
    tr = (ROOT / str(pj.get('template_root') or '')).resolve().as_posix()
    v = {'PROJECT_NAME': str(pj.get('name') or ''), 'PROJECT_SLUG': str(pj.get('slug') or ''), 'PROJECT_ROOT': str(ROOT), 'PYTHON': py,
         'PROJECT_ROOT_FWD': ROOT.as_posix(), 'PYTHON_FWD': pyf, 'TEMPLATE_ROOT': tr}
    md = dict(v, PYTHON=f'"{pyf}"' if ' ' in pyf else pyf, PROJECT_ROOT=ROOT.as_posix())
    return v, md


def fill_vals(text, vals, as_json=False):
    for k, val in vals.items():
        tok = '{{' + k + '}}'
        if tok in text:
            text = text.replace(tok, json.dumps(val, ensure_ascii=False)[1:-1] if as_json else val)
    return text


def fill(text, pj):
    """modules/<名字>/ 下的文件：只换 {{PYTHON}} 和 {{PROJECT_ROOT}}（以前就这样）。"""
    py = Path(str(pj.get('python') or sys.executable)).as_posix()
    return text.replace('{{PYTHON}}', f'"{py}"' if ' ' in py else py).replace('{{PROJECT_ROOT}}', ROOT.as_posix())


# ---------------------------------------------------------------- 装了没有

def root_files(m):
    """模块 root/ 下要装进项目的文件（相对路径）。测试留在模板里，tests/ 目录里的除外。"""
    base = m['dir'] / 'root'
    if not m.get('root') or not base.is_dir():
        return []
    out = []
    for p in sorted(base.rglob('*')):
        rel = p.relative_to(base)
        if p.name.casefold() in {'desktop.ini', 'thumbs.db', '.ds_store'}:
            continue
        if p.is_file() and '__pycache__' not in rel.parts and p.suffix != '.pyc' and (not p.name.startswith('test_') or 'tests' in rel.parts[:-1]):
            out.append(rel.as_posix())
    return out


def legacy_collab(pj):
    c = pj.get('collab')
    return isinstance(c, dict) and c.get('enabled') and 'collab' not in (pj.get('modules') or {})


def detected(m, pj):
    """没登记，但 detect 列的文件都在（用旧模板建的项目）。"""
    d = m.get('detect') or []
    return bool(d) and m['name'] not in (pj.get('modules') or {}) and all((ROOT / r).is_file() for r in d)


def lib_modules(lib):
    out = {}
    for d in sorted(lib.iterdir()) if lib else []:
        if d.is_dir() and not d.name.startswith(('_', '.')) and (d / 'module.json').is_file():
            try:
                m = json.loads((d / 'module.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                m = {'name': d.name}
            m['dir'] = d
            out[d.name] = m
    return out


def present(pj, lib):
    """{名字: 'registered' | 'legacy'}：本项目算已装的模块（登记的、旧项目文件在的、旧方式开的协作）。"""
    have = {n: 'registered' for n in (pj.get('modules') or {})}
    for n, m in lib_modules(lib).items():
        if n not in have and detected(m, pj):
            have[n] = 'legacy'
    if legacy_collab(pj):
        have['collab'] = 'legacy'
    return have


def status_text(name, pj, have):
    if have.get(name) == 'registered':
        return f'已装 {(pj["modules"][name] or {}).get("version") or "?"}'
    if have.get(name) == 'legacy':
        return '已装（旧方式）' if name == 'collab' and legacy_collab(pj) else '已装（旧项目，文件在）'
    return '未装'


# ---------------------------------------------------------------- 依赖和组

def resolve(lib, names):
    """按依赖排好装的先后（依赖在前）。有环、缺模块就报错。"""
    order, seen, stack = [], set(), []

    def visit(n):
        if n in seen:
            return
        if n in stack:
            raise Fail('模块依赖有环：' + ' → '.join(stack + [n]))
        stack.append(n)
        for r in meta(lib, n).get('requires') or []:
            visit(r)
        stack.pop()
        seen.add(n)
        order.append(n)
    for n in names:
        visit(n)
    return order


def dependents(lib, name, have):
    """本项目已装的模块里，哪些依赖 name（看模板里的新版和装进来的那份，任一写了就算）。"""
    libm = lib_modules(lib)
    out = []
    for n in have:
        req = set(installed_meta(n).get('requires') or []) | set((libm.get(n) or {}).get('requires') or [])
        if n != name and name in req:
            out.append(n)
    return sorted(out)


def groups(lib):
    out = {}
    gdir = lib / '_groups' if lib else None
    for f in sorted(gdir.glob('*.json')) if gdir and gdir.is_dir() else []:
        try:
            g = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            g = {}
        g.setdefault('name', f.stem)
        out[f.stem] = g
    return out


def group_modules(lib, name, _stack=()):
    gs = groups(lib)
    if name not in gs:
        raise Fail(f'模板里没有模块组 {name}（ops/module.py list 看有哪些）')
    if name in _stack:
        raise Fail('模块组互相包含成环：' + ' → '.join(_stack + (name,)))
    out = []
    for inc in gs[name].get('includes') or []:
        out += [x for x in group_modules(lib, inc, _stack + (name,)) if x not in out]
    out += [x for x in gs[name].get('modules') or [] if x not in out]
    return out


# ---------------------------------------------------------------- host.json、project.json、AGENTS.md

def hooks_apply(m, vals, remove=False):
    want = m.get('hooks') or {}
    if not want:
        return ''
    st = json.loads(SETTINGS.read_text(encoding='utf-8-sig')) if SETTINGS.is_file() else {'schema':'synapse-host-config/1','events':{}}
    if st.get('schema') != 'synapse-host-config/1' or not isinstance(st.get('events'),dict):
        raise Fail('UNMANAGED_HOST: unsupported integration format')
    events = st['events']
    count = 0
    allowed = {'tool.before','tool.after','user.prompt','session.start','session.compact','agent.start'}
    for event, handlers in want.items():
        if event not in allowed or not isinstance(handlers,list):
            raise Fail('unsupported neutral event metadata')
        cur = events.setdefault(event,[])
        for handler in handlers:
            if (not isinstance(handler,dict) or not isinstance(handler.get('id'),str)
                    or not isinstance(handler.get('handler'),str) or not isinstance(handler.get('args',[]),list)):
                raise Fail('invalid neutral handler')
            existing = [row for row in cur if row.get('id') == handler['id']]
            if remove:
                for row in existing:
                    cur.remove(row)
                    count += 1
            elif not existing:
                cur.append(json.loads(fill_vals(json.dumps(handler,ensure_ascii=False),vals,as_json=True)))
                count += 1
        if not cur:
            events.pop(event,None)
    if count:
        save_json(SETTINGS,st)
    return f'.synapse/host.json {"撤掉" if remove else "登记"} {count} 个处理器' if count else ''


def setdefault_deep(dst, src):
    for k, v in src.items():
        if k not in dst:
            dst[k] = json.loads(json.dumps(v))
        elif isinstance(v, dict) and isinstance(dst[k], dict):
            setdefault_deep(dst[k], v)


def project_apply(pj, m):
    setdefault_deep(pj, m.get('project') or {})
    g = pj.setdefault('guard', {})
    for k, items in (m.get('guard') or {}).items():
        cur = g.setdefault(k, [])
        cur += [x for x in items if x not in cur]


def pointer(m):
    return f'- 装了 `{m["name"]}` 模块（{m["summary"]}）：做相关的事之前读 `modules/{m["name"]}/RULES.md` 并照做。'


def agents_set(name, line):
    """在 AGENTS.md 的模块区里加、换或去掉某个模块那一行；区里空了就整个去掉。"""
    p = ROOT / 'AGENTS.md'
    if not p.is_file():
        return
    s = p.read_text(encoding='utf-8')
    lines = []
    if BEGIN in s and END in s:
        a, rest = s.split(BEGIN, 1)
        mid, b = rest.split(END, 1)
        lines = [ln for ln in mid.strip('\n').split('\n') if ln.strip() and f'`{name}` 模块' not in ln]
        s = a.rstrip('\n') + '\n\n' + b.lstrip('\n')
    if line:
        lines.append(line)
    if lines:
        block = BEGIN + '\n' + '\n'.join(lines) + '\n' + END + '\n'
        mm = re.search(r'\n## 遇到这些事', s)
        if mm:
            s = s[:mm.start()].rstrip('\n') + '\n\n' + block + s[mm.start():]
        else:
            s = s.rstrip('\n') + '\n\n' + block
    p.write_text(s, encoding='utf-8', newline='\n')


def parse_fragment(text):
    """“## 段名”分段 → {段名: [行]}。"""
    out, cur = {}, None
    for ln in text.splitlines():
        mm = re.match(r'^##\s+(.+?)\s*$', ln)
        if mm:
            cur = out.setdefault(mm.group(1), [])
        elif cur is not None and ln.strip():
            cur.append(ln.rstrip())
    return out


def outside_regions(s):
    return re.sub(r'<!-- modules:(.+?) -->.*?<!-- /modules:\1 -->', '', s, flags=re.S)


def agents_regen(pj):
    """按登记的模块重写 AGENTS.md 各段的模块区（modules:段名 两行注释之间）。区外的内容不动。"""
    p = ROOT / 'AGENTS.md'
    if not p.is_file():
        return
    s = p.read_text(encoding='utf-8')
    secs = {}
    mods = pj.get('modules') or {}
    for n in sorted(mods, key=lambda n: (installed_meta(n).get('order', 100), n)):
        if (mods[n] or {}).get('agents') == 'skip':
            continue
        f = ROOT / 'modules' / n / 'AGENTS.part.md'
        if f.is_file():
            for sec, lines in parse_fragment(f.read_text(encoding='utf-8')).items():
                secs.setdefault(sec, []).extend(lines)
    for sec in re.findall(r'<!-- modules:(.+?) -->', s):
        secs.setdefault(sec, [])
    for sec, lines in secs.items():
        body = ''.join(ln + '\n' for ln in lines)
        a, b = f'<!-- modules:{sec} -->', f'<!-- /modules:{sec} -->'
        if a in s and b in s:
            s = re.sub(re.escape(a) + r'.*?' + re.escape(b), lambda _m: a + '\n' + body + b, s, count=1, flags=re.S)
            continue
        if not lines:
            continue
        region = a + '\n' + body + b + '\n'
        mm = re.search(r'^##\s+' + re.escape(sec) + r'\s*$', s, re.M)
        if mm:                                      # 旧项目的 AGENTS.md：这一段末尾补一个模块区
            nxt = re.search(r'^## ', s[mm.end():], re.M)
            end = mm.end() + nxt.start() if nxt else len(s)
            s = s[:end].rstrip('\n') + '\n' + region + '\n' + s[end:].lstrip('\n')
        else:
            s = s.rstrip('\n') + f'\n\n## {sec}\n\n' + region
    p.write_text(s, encoding='utf-8', newline='\n')


# ---------------------------------------------------------------- 装、卸

def digest(b):
    return hashlib.sha256(b.replace(b'\r\n', b'\n')).hexdigest()


def place_root(rel, dst, new, m, prev_sha, overwrite=False, keep=False):
    """装 root/ 里的一个文件。返回 (结果, 另存的相对路径)。结果：new 新写、same 一样、updated 更新、kept 不动、conflict 同名不覆盖。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.is_file():
        dst.write_bytes(new)
        return 'new', None
    cur = digest(dst.read_bytes())
    if cur == digest(new):
        return 'same', None
    if keep or dst.name == '.gitkeep':
        return 'kept', None
    if overwrite or prev_sha.get(rel) == cur:          # 是本模块上次装的那一版（项目没改过），或者用户说了要覆盖
        bak = dst.with_name(dst.name + f'.bak-{prev_sha.get("__version__") or "旧项目"}')
        if bak.exists():
            bak = dst.with_name(bak.name + f'-{datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")}')
        os.replace(dst, bak)
        dst.write_bytes(new)
        return 'updated', None
    side = dst.with_name(dst.name + f'.{m["name"]}-{m["version"]}')
    side.write_bytes(new)                                # 项目自己的同名文件：不覆盖，模块版另存
    return 'conflict', side.relative_to(ROOT).as_posix()


def copy_file(src, dst, new, old_v, keep=False):
    """返回 True 表示写了。已存在且内容不同：keep 的不动，其余旧文件先改名 .bak-<旧版本>。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file():
        if dst.read_bytes().replace(b'\r\n', b'\n') == new.replace(b'\r\n', b'\n') or keep or dst.name == '.gitkeep':
            return False
        bak = dst.with_name(dst.name + f'.bak-{old_v or "旧项目"}')
        if bak.exists():
            bak = dst.with_name(dst.name + f'.bak-{old_v or "旧项目"}-{datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")}')
        os.replace(dst, bak)
    dst.write_bytes(new)
    return True


def install_one(pj, lib, name, sets=(), why='', no_hooks=False, overwrite=False):
    m = meta(lib, name)
    have_all = present(pj, lib)
    entry0 = (pj.get('modules') or {}).get(m['name'])
    old_v = entry0.get('version') if entry0 else None
    vals, md_vals = values(pj)
    dst_root = ROOT / 'modules' / m['name']
    copied = []
    for rel in m.get('files') or []:
        src = m['dir'] / rel
        if not src.is_file():
            raise Fail(f'模块 {m["name"]} 缺文件 {rel}（模板问题，告诉模板那条线）')
        new = fill(src.read_text(encoding='utf-8'), pj).encode('utf-8') if src.suffix.lower() in TEXT else src.read_bytes()
        if copy_file(src, dst_root / rel, new, old_v):
            copied.append(rel)
    placed, conflicts, sha = [], {}, {}
    keep = set(m.get('keep') or [])
    try:
        prev = json.loads((dst_root / 'installed.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        prev = {}
    prev_sha = dict(prev.get('sha') or {}, __version__=old_v)
    for rel in root_files(m):
        src = m['dir'] / 'root' / rel
        if src.suffix.lower() in ROOT_TEXT:
            new = fill_vals(src.read_text(encoding='utf-8-sig'), vals if src.suffix.lower() == '.json' else md_vals,
                            src.suffix.lower() == '.json').encode('utf-8')
        else:
            new = src.read_bytes()
        how, side = place_root(rel, ROOT / rel, new, m, prev_sha, overwrite=overwrite, keep=rel in keep)
        if how in ('new', 'updated'):
            placed.append(rel)
        if how == 'conflict':
            conflicts[rel] = side
        elif how in ('new', 'updated', 'same'):
            sha[rel] = digest(new)
    dst_root.mkdir(parents=True, exist_ok=True)
    save_json(dst_root / 'module.json', {k: v for k, v in m.items() if k != 'dir'})
    if m.get('root'):
        save_json(dst_root / 'installed.json', {'version': m['version'], 'files': root_files(m), 'sha': sha, 'conflicts': conflicts})
    if m.get('agents') and (m['dir'] / m['agents']).is_file():
        (dst_root / 'AGENTS.part.md').write_text(fill_vals((m['dir'] / m['agents']).read_text(encoding='utf-8'), md_vals),
                                                  encoding='utf-8', newline='\n')
    mods = pj.setdefault('modules', {})
    entry = mods.setdefault(m['name'], {})
    cfg = entry.setdefault('config', {})
    if m['name'] == 'collab' and isinstance(pj.get('collab'), dict):      # 旧方式开的协作：配置搬进模块
        old = pj.pop('collab')
        for k in ('dir', 'private_dir', 'allow_marker', 'extra_path_patterns', 'synced_dir_names'):
            if k in old:
                cfg.setdefault(k, old[k])
    for k, v in (m.get('config') or {}).items():
        cfg.setdefault(k, v)
    set_pairs(cfg, sets or [])
    if no_hooks and m.get('hooks'):
        entry['hooks'] = 'off'
    if not entry0 or entry.get('agents') == 'skip':
        marker = m.get('agents_marker')
        agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8') if (ROOT / 'AGENTS.md').is_file() else ''
        if marker and marker in outside_regions(agents):
            entry['agents'] = 'skip'                 # 旧项目的 AGENTS.md 里已经有这些规则，不重复加
    entry.update(version=m['version'], installed_at=entry.get('installed_at') or now(), updated_at=now())
    project_apply(pj, m)
    save_pj(pj)
    if 'RULES.md' in (m.get('files') or []):
        agents_set(m['name'], pointer(m))
    agents_regen(pj)
    hk = hooks_apply(m, vals) if entry.get('hooks') != 'off' else ''
    if entry.get('hooks') == 'off' and m.get('hooks'):
        hk = '没登记 hook（--no-hooks；要启用：ops/module.py hooks ' + m['name'] + ' on）'
        hooks_apply(m, vals, remove=True)         # 以前装上的也撤掉，和记下的状态一致
    extra = run_setup(m['name'], 'install', pj)
    verb = '已更新' if entry0 else ('已登记（旧项目文件已在，按新版更新）' if have_all.get(m['name']) == 'legacy' else '已装')
    parts = []
    if copied:
        parts.append(f'复制 {len(copied)} 个文件到 modules/{m["name"]}/')
    if placed:
        parts.append(f'装好 {len(placed)} 个文件（{"、".join(sorted({r.split("/")[0] for r in placed}))}）')
    if 'RULES.md' in (m.get('files') or []):
        parts.append(f'规则 modules/{m["name"]}/RULES.md')
    if (dst_root / 'AGENTS.part.md').is_file() and entry.get('agents') != 'skip':
        parts.append('AGENTS.md 补了规则')
    if hk:
        parts.append(hk)
    if conflicts:
        parts.append(f'{len(conflicts)} 个同名文件是项目自己的，没覆盖，模块版另存为 ' + '、'.join(conflicts.values())
                     + f'（确认要换成模块版：ops/module.py install {m["name"]} --overwrite）')
    print(f'{verb} {m["name"]} {m["version"]}' + (f'（原来 {old_v}）' if entry0 and old_v != m['version'] else '')
          + (f'（{why}）' if why else '') + ('：' + '；'.join(parts) if parts else ''))
    if extra:
        print(extra)
    lack = missing(m, cfg)
    if lack:
        print(f'还差接入信息：{"、".join(lack)}。补上：ops/module.py config {m["name"]} ' + ' '.join(f'{k}=<值>' for k in lack)
              + f'（每项是什么见模板里的 modules/{m["name"]}/README.md）')


def install_many(names, sets_for=None, no_hooks=False, overwrite=False):
    pj = load_pj()
    lib = library(pj)
    if not lib:
        raise Fail('找不到模板里的模块库（project.json 的 template_root）')
    order = resolve(lib, names)
    have = present(pj, lib)
    for n in order:
        if n not in names:
            if n in have:
                continue                            # 依赖已经在（登记的或旧项目文件在的），不动它
            install_one(pj, lib, n, why='依赖：' + '、'.join(x for x in names if n in resolve(lib, [x])) + ' 需要它', no_hooks=no_hooks)
        else:
            install_one(pj, lib, n, (sets_for or {}).get(n) or (), no_hooks=no_hooks, overwrite=overwrite)
        pj = load_pj()
    return 0


def cmd_install(a):
    return install_many([a.name], {a.name: a.set}, no_hooks=a.no_hooks, overwrite=a.overwrite)


def cmd_hooks(a):
    """单独启用或撤掉一个已装模块的 hook；状态记在 project.json，以后 install 更新时照这个状态办。"""
    pj = load_pj()
    entry = (pj.get('modules') or {}).get(a.name)
    if entry is None:
        raise Fail(f'本项目没装 {a.name}：先 ops/module.py install {a.name}（不要 hook 就加 --no-hooks）')
    m = installed_meta(a.name)
    if not m.get('hooks'):
        print(f'{a.name} 模块没有 hook，不用开关')
        return 0
    vals, _ = values(pj)
    if a.state == 'on':
        entry.pop('hooks', None)
        save_pj(pj)
        print(f'{a.name}：' + (hooks_apply(m, vals) or '.synapse/host.json 里已经有它的 hook'))
    else:
        entry['hooks'] = 'off'
        save_pj(pj)
        print(f'{a.name}：' + (hooks_apply(m, vals, remove=True) or '.synapse/host.json 里本来就没有它的 hook')
              + '；状态记为 off，以后更新也不会自己装上。守卫和禁区不受影响')
    return 0


def cmd_install_group(a):
    pj = load_pj()
    lib = library(pj)
    if not lib:
        raise Fail('找不到模板里的模块库（project.json 的 template_root）')
    names = group_modules(lib, a.name)
    have = present(pj, lib)
    todo = [n for n in names if have.get(n) != 'registered']
    print(f'装模块组 {a.name}：{"、".join(names)}' + (f'（已装的跳过：{"、".join(n for n in names if n not in todo)}）' if len(todo) < len(names) else ''))
    if todo:
        install_many(todo, no_hooks=a.no_hooks)
    return 0


def set_pairs(cfg, pairs):
    for kv in pairs:
        k, sep, v = kv.partition('=')
        if not sep or not k.strip():
            raise Fail(f'要写成 键=值：{kv}')
        old = cfg.get(k.strip())
        cfg[k.strip()] = int(v) if isinstance(old, int) and v.strip().isdigit() else ([x for x in v.split(',') if x] if isinstance(old, list) else v)


def missing(m, cfg):
    return [k for k in m.get('required') or [] if cfg.get(k) in (None, '', [])]


def run_setup(name, action, pj):
    """跑模块装进项目里的 setup 脚本；没有就跳过。返回它的输出。"""
    m = installed_meta(name)
    if not m.get('setup'):
        return ''
    f = ROOT / 'modules' / name / m['setup']
    if not f.is_file():
        return ''
    py = str(pj.get('python') or sys.executable)
    p = subprocess.run([py, '-I', '-B', str(f), action], capture_output=True, timeout=60, cwd=str(ROOT),
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'), stdin=subprocess.DEVNULL,
                       creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
    out = (p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')).strip()
    if p.returncode != 0:
        raise Fail(f'{name} 的 setup {action} 失败：{out}')
    return out


def cmd_config(a):
    pj = load_pj()
    entry = (pj.get('modules') or {}).get(a.name)
    if entry is None:
        raise Fail(f'本项目没装 {a.name}：先 ops/module.py install {a.name}')
    cfg = entry.setdefault('config', {})
    set_pairs(cfg, a.pairs)
    save_pj(pj)
    extra = run_setup(a.name, 'config', pj)
    lack = missing(installed_meta(a.name), cfg)
    print(f'已写进 project.json 的 modules.{a.name}.config：' + '、'.join(kv.partition('=')[0] for kv in a.pairs)
          + (f'。还差：{"、".join(lack)}' if lack else '。接入信息齐了'))
    if extra:
        print(extra)
    return 0


def claimed_by_others(pj, name):
    out = set()
    for n in pj.get('modules') or {}:
        if n == name:
            continue
        try:
            out |= set(json.loads((ROOT / 'modules' / n / 'installed.json').read_text(encoding='utf-8')).get('files') or [])
        except (OSError, ValueError):
            pass
    return out


def cmd_uninstall(a):
    pj = load_pj()
    lib = library(pj)
    mods = pj.get('modules') or {}
    have = present(pj, lib) if lib else {n: 'registered' for n in mods}
    deps = [n for n in dependents(lib, a.name, have)] if lib else []
    if deps:
        print(f'不卸 {a.name}：{"、".join(deps)} 依赖它。要卸先卸掉 {"、".join(deps)}')
        return 1
    if a.name == 'collab' and legacy_collab(pj):
        pj['collab']['enabled'] = False
        save_pj(pj)
        print('已关掉旧方式开的协作（project.json 的 collab.enabled 改成 false）；COLLAB.md 和协作区目录留着，不删')
        return 0
    if have.get(a.name) == 'legacy':
        print(f'{a.name} 是旧项目里本来就有的文件，没登记成模块，不动它。要卸先 ops/module.py install {a.name} 登记，再卸')
        return 1
    if a.name not in mods:
        print(f'本项目没装 {a.name}')
        return 1
    extra = run_setup(a.name, 'uninstall', pj)
    m = installed_meta(a.name)
    vals, _ = values(pj)
    hk = hooks_apply(m, vals, remove=True)
    try:
        inst = json.loads((ROOT / 'modules' / a.name / 'installed.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        inst = {}
    conflicts = inst.get('conflicts') or {}
    files = [r for r in inst.get('files') or [] if r not in conflicts] + list(conflicts.values())   # 项目自己的同名文件不是模块的，不挪
    shared = claimed_by_others(pj, a.name)
    keep = set(m.get('keep') or [])
    mods.pop(a.name)
    if not mods:
        pj.pop('modules', None)
    save_pj(pj)
    agents_set(a.name, None)
    agents_regen(pj)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    dst = ROOT / 'modules' / '_removed' / f'{a.name}-{stamp}'
    moved_n = 0
    for rel in files:
        src = ROOT / rel
        if rel in shared or rel in keep or src.name == '.gitkeep' or not src.is_file():
            continue
        t = dst / 'root' / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, t)
        moved_n += 1
    src = ROOT / 'modules' / a.name
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for p in sorted(src.iterdir()):
            shutil.move(str(p), str(dst / p.name))
        try:
            src.rmdir()
        except OSError:
            pass
    print(f'已卸 {a.name}：AGENTS.md 里它的规则、project.json 的登记已去掉' + (f'；{hk}' if hk else '')
          + f'；文件挪到 {dst.relative_to(ROOT).as_posix()}/（{moved_n} 个装在项目里的文件，不删，确认不要了再逐个删）'
          + '；项目数据没动')
    if extra:
        print(extra)
    return 0


# ---------------------------------------------------------------- 列表、状态

def catalog(pj, lib):
    """扫描模块库：每个带 module.json 的文件夹一项（名字、一句话简介、本项目装了没有）。新加的模块自动出现。"""
    have = present(pj, lib)
    rows = []
    for n, m in lib_modules(lib).items():
        summary = str(m.get('summary') or '').strip() or '（module.json 缺一句话简介 summary）'
        rows.append({'name': n, 'summary': summary, 'installed': n in have, 'status': status_text(n, pj, have), 'latest': m.get('version'),
                     'requires': m.get('requires') or []})
    return rows


def group_rows(pj, lib):
    have = present(pj, lib)
    out = []
    for g, d in groups(lib).items():
        try:
            mods = group_modules(lib, g)
        except Fail:
            mods = []
        n_in = sum(1 for x in mods if x in have)
        st = '已全装' if mods and n_in == len(mods) else (f'装了 {n_in}/{len(mods)}' if n_in else '未装')
        out.append({'name': g, 'summary': str(d.get('summary') or '').strip() or '（缺一句话简介 summary）', 'modules': mods, 'status': st})
    return out


def catalog_lines(rows):
    return [f'- {r["name"]} —— {r["summary"]} —— {r["status"]}' for r in rows]


def group_lines(rows):
    return [f'- {r["name"]} —— {r["summary"]} —— {"、".join(r["modules"])}（{r["status"]}）' for r in rows]


def cmd_list(a):
    pj = load_pj()
    lib = library(pj)
    if not lib:
        if a.json:
            print('{"modules": [], "groups": []}')
            return 0
        print('找不到模板里的模块库（project.json 的 template_root 指向模板目录，或设环境变量 MODULES_LIBRARY）')
        return 1
    rows, grows = catalog(pj, lib), group_rows(pj, lib)
    if a.json:
        print(json.dumps({'modules': rows, 'groups': grows}, ensure_ascii=False))
        return 0
    if grows:
        print('模块组：')
        for line in group_lines(grows):
            print(line)
    print('可选模块：' if rows else '可选模块：模板里还没有')
    for line in catalog_lines(rows):
        print(line)
    if rows:
        print('需要哪个说一句“给本项目装 <名字> 组 / 模块”就装（ops/module.py install-group <组> / install <模块>）')
    return 0


def status(pj=None):
    pj = pj or load_pj()
    lib = library(pj)
    out = []
    for n, e in sorted((pj.get('modules') or {}).items()):
        latest = None
        try:
            latest = meta(lib, n)['version'] if lib else None
        except Fail:
            pass
        m = installed_meta(n)
        if m.get('root'):
            try:
                files = json.loads((ROOT / 'modules' / n / 'installed.json').read_text(encoding='utf-8')).get('files') or []
            except (OSError, ValueError):
                files = []
            ok_files = all((ROOT / r).is_file() for r in files)
            try:
                conflicts = json.loads((ROOT / 'modules' / n / 'installed.json').read_text(encoding='utf-8')).get('conflicts') or {}
            except (OSError, ValueError):
                conflicts = {}
        else:
            conflicts = {}
            ok_files = (ROOT / 'modules' / n / 'RULES.md').is_file()
        out.append({'name': n, 'version': e.get('version'), 'latest': latest, 'files_ok': ok_files, 'hooks_off': e.get('hooks') == 'off',
                    'conflicts': conflicts,
                    'up_to_date': latest is None or latest == e.get('version'), 'missing': missing(m, e.get('config') or {})})
    if legacy_collab(pj):
        out.append({'name': 'collab', 'version': '旧方式', 'latest': None, 'files_ok': True, 'up_to_date': False, 'missing': [],
                    'legacy': True})
    for n, how in (present(pj, lib) if lib else {}).items():
        if how == 'legacy' and n != 'collab':
            out.append({'name': n, 'version': '旧项目', 'latest': None, 'files_ok': True, 'up_to_date': True, 'missing': [], 'adopt': True})
    return out


def problem(x):
    if x.get('adopt'):
        return ''
    if x.get('legacy'):
        return '按旧方式开的协作，算已装；换成模块：ops/module.py install collab（配置会搬过去）'
    if not x['files_ok']:
        return '文件缺了，重装：ops/module.py install ' + x['name']
    if not x['up_to_date']:
        return f'不是最新（{x["version"]} → {x["latest"]}），更新：ops/module.py install {x["name"]}'
    if x['missing']:
        return f'已装，还差：{"、".join(x["missing"])}（ops/module.py config {x["name"]} 键=值）'
    if x.get('conflicts'):
        return (f'{len(x["conflicts"])} 个同名文件用的是项目自己的版本，模块版另存为 ' + '、'.join(x['conflicts'].values())
                + f'；要换成模块版：ops/module.py install {x["name"]} --overwrite')
    return ''


def cmd_status(a):
    st = status()
    if a.json:
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return 0
    bad = [x for x in st if problem(x)]
    if a.brief:
        if bad:
            print('模块：' + '；'.join(f'{x["name"]} {problem(x)}' for x in bad))
        return 0
    if not st:
        print('本项目只有薄核心，没装模块（ops/module.py list 看有哪些）')
    for x in st:
        if x.get('adopt'):
            print(f'- {x["name"]}：旧项目里本来就有，算已装（要换成模块方式管理：ops/module.py install {x["name"]}）')
        else:
            print(f'- {x["name"]} {x["version"]}：' + (problem(x) or '最新，接入信息齐了') + ('；hook 没登记（hooks ' + x['name'] + ' on 启用）' if x.get('hooks_off') else ''))
    return 0



def reject_legacy_host(root):
    import importlib.util
    location=Path(root)/'.synapse'/'host_protocol.py'
    if not location.is_file():raise Fail('UNMANAGED_HOST: neutral project required')
    spec=importlib.util.spec_from_file_location('synapse_host_protocol',location)
    protocol=importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(protocol)
    finally:
        sys.dont_write_bytecode = previous
    try:protocol.reject_legacy_host(root)
    except (ValueError,OSError,TypeError,KeyError) as exc:raise Fail(str(exc))

def cmd_rebuild(a):
    pj = load_pj()
    vals, _ = values(pj)
    current = json.loads(SETTINGS.read_text(encoding='utf-8-sig'))
    if current.get('schema') != 'synapse-host-config/1':
        raise Fail('unsupported neutral configuration')
    # Keep independently registered handlers; module id de-duplication is stable.
    for name, entry in (pj.get('modules') or {}).items():
        m = installed_meta(name)
        hooks_apply(m,vals,remove=entry.get('hooks')=='off')
    print('已核对中性宿主登记；未安装或启动执行端。')
    return 0

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='模块和模块组')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list').add_argument('--json', action='store_true')
    ins = sub.add_parser('install')
    ins.add_argument('name')
    ins.add_argument('--set', action='append', default=[], help='顺手填接入信息：键=值，可多次')
    ins.add_argument('--no-hooks', action='store_true', help='不往 .synapse/host.json 登记这个模块（和它的依赖）的 hook；守卫不受影响')
    ins.add_argument('--overwrite', action='store_true', help='项目里同名的文件也换成模块版（旧的改名 .bak-<版本> 留着）')
    ig = sub.add_parser('install-group')
    ig.add_argument('name')
    ig.add_argument('--no-hooks', action='store_true', help='这一组的模块都不登记 hook；守卫不受影响')
    hk = sub.add_parser('hooks')
    hk.add_argument('name')
    hk.add_argument('state', choices=['on', 'off'])
    sub.add_parser('uninstall').add_argument('name')
    sub.add_parser('rebuild')
    c = sub.add_parser('config')
    c.add_argument('name')
    c.add_argument('pairs', nargs='+', help='键=值；列表用逗号分隔')
    s = sub.add_parser('status')
    s.add_argument('--brief', action='store_true')
    s.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        if a.cmd not in ('list','status'): reject_legacy_host(ROOT)
        return {'rebuild':cmd_rebuild, 'list': cmd_list, 'install': cmd_install, 'install-group': cmd_install_group, 'uninstall': cmd_uninstall,
                'status': cmd_status, 'config': cmd_config, 'hooks': cmd_hooks}[a.cmd](a)
    except Fail as e:
        sys.stderr.write(f'module.py：{e}\n')
        return 1


if __name__ == '__main__':
    sys.exit(main())

