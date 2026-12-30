"""协作区：开关、目录、上云前检查、本机私有目录。只用标准库。

个人项目（缺省）不受这里任何规则约束：没装 collab 模块，下面的检查一律不做。
装了 collab 模块（project.json 的 modules.collab；旧方式开的 collab.enabled 为 true 也算）时：
  - 协作区是一个独立目录 dir（相对项目根或绝对路径，缺省 collab/），可以是云盘或团队共享文件夹。
    个人区（项目根下的其余部分：knowledge/、ops/……）仍在本机，不受协作规则约束。
  - 决定记录要能转给协作的人看：只放正式表述（statement、values），原话、语境、提示词只写本机私有目录
    private_dir（缺省 knowledge/_private；环境变量 KB_PRIVATE_DIR 优先），记录里只留 local_ref。
  - 写进协作区的东西（条目、收件箱、待办，如果它们放在协作区里）写入前过检查：口语、原话字段、本机路径、邮箱一律拒绝。
  - 协作区里经工具写的文件记协作日志 <协作区>/log/<名字>.jsonl；kb.py scan 只扫协作区。
配置（project.json 的 modules.collab.config）：dir、private_dir、member、allow_marker（缺省 cloudsafe:ok，逐字摘录确需保留时写在那一行）、
  extra_path_patterns（另外要拒绝的路径正则）、synced_dir_names（哪些目录名算云同步目录，私有目录不许放进去）。
"""
import json
import os
from pathlib import Path
import re
from datetime import datetime, timezone

LOCAL_ONLY_FIELDS = ('user_quote', 'raw_quote', 'quote_raw', 'context_raw', 'prompt_raw', 'transcript_raw')
FIELD_RE = re.compile(r'"(' + '|'.join(LOCAL_ONLY_FIELDS) + r')"\s*:\s*(?!null\b)(?:"|\[|\{)')
ORAL_PATTERNS = [
    (re.compile(r'(?<!不是)(?<!非)(?<!无)(?<!没有)(?:用户|成员|客户)?原话\s*[：:“"「]'), '“原话：”式引用'),   # “不是原话：”这类说明标签不算
    (re.compile(r'^#+\s*(?:用户|成员|客户)?原话\s*$', re.M), '“原话”小节'),
    (re.compile(r'呃|嗯嗯|嗯[，,。]|啊[，,。！!]|哈哈'), '语气词'),
    (re.compile(r'好吧|懂吗|懂了吗|对吧|是吧[？?，,。]|行吧|算了吧'), '口头语'),
    (re.compile(r'(?<![一-龥])(?:啥|咋)(?![一-龥]*[：:])'), '口语词（啥、咋）'),
]
PATH_PATTERNS = [
    (re.compile(r'(?<![A-Za-z0-9])[A-Za-z]:[\\/]'), '本机盘符路径'),
    (re.compile(r'(?<![\w.])/(?:home|Users)/[\w.-]+/'), '本机用户目录路径'),
    (re.compile(r'\\\\[\w.-]+\\[\w$.-]+'), '网络共享路径'),
    (re.compile(r'_private[\\/]', re.I), '本机私有目录路径'),
    (re.compile('%' + r'USERPROFILE%|\bAppData[\\/]', re.I), '本机用户目录'),
    (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(?:com|edu|org|net|uk|cn|io)\b'), '邮箱'),
]
CODE_SUFFIXES = {'.py', '.m', '.ps1', '.js', '.ts', '.sh', '.cmd', '.bat'}
DEFAULT_MARK = 'cloudsafe:ok'
DEFAULT_SYNCED = ['onedrive', 'sharepoint', 'dropbox', 'google drive', 'googledrive', 'icloud']
REFUSE_TIP = ('协作区只放正式表述：原话、当时语境、提示词存本机私有目录（kb.py decide 的 --quote/--context-file/--prompt-file 自动放进去）；'
              '口语改成书面转述；路径写相对路径。逐字摘录确需保留时，在那一行写放行标记（缺省 cloudsafe:ok）。')


def project_conf(root):
    """root 是项目根（含 project.json 的目录）。读不了就当没配。"""
    try:
        data = json.loads((Path(root) / 'project.json').read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def conf(root):
    pj = project_conf(root) if root else {}
    mod = (pj.get('modules') or {}).get('collab')
    if isinstance(mod, dict):
        c, on = (mod.get('config') or {}), True
    else:
        c = pj.get('collab') if isinstance(pj.get('collab'), dict) else {}      # 旧方式开的协作
        on = bool(c.get('enabled'))
    root = Path(root).resolve() if root else Path('.').resolve()
    d = Path(str(c.get('dir') or 'collab'))
    return {'enabled': on, 'dir': (d if d.is_absolute() else root / d).resolve(), 'member': str(c.get('member') or ''),
            'private_dir': str(c.get('private_dir') or 'knowledge/_private'),
            'allow_marker': str(c.get('allow_marker') or DEFAULT_MARK),
            'extra_path_patterns': [str(x) for x in c.get('extra_path_patterns') or []],
            'synced': [str(x).lower() for x in (c.get('synced_dir_names') or DEFAULT_SYNCED)]}


def enabled(root):
    return conf(root)['enabled']


def collab_dir(root):
    return conf(root)['dir']


def in_collab(root, path):
    """开了协作且 path 在协作区里。"""
    c = conf(root)
    if not c['enabled']:
        return False
    p = Path(path).resolve()
    return p == c['dir'] or c['dir'] in p.parents


def _line_of(text, pos):
    return text.count('\n', 0, pos) + 1


def scan_text(text, suffix='.md', oral=True, root=None):
    """返回 [{line, rule, what, snippet}]，按行号排。"""
    text = text or ''
    suffix = (suffix or '').lower()
    c = conf(root)
    lines = text.split('\n')
    hits = []

    def add(rule, what, m):
        ln = _line_of(text, m.start())
        src = lines[ln - 1] if ln - 1 < len(lines) else ''
        if rule == 'oral' and c['allow_marker'] in src:
            return
        s = max(0, m.start() - text.rfind('\n', 0, m.start()) - 1 - 12)
        hits.append({'line': ln, 'rule': rule, 'what': what, 'snippet': src[s:s + 40].strip()})
    for m in FIELD_RE.finditer(text):
        add('field', f'仅本机字段 {m.group(1)}', m)
    if oral and suffix not in CODE_SUFFIXES:
        for rx, what in ORAL_PATTERNS:
            for m in rx.finditer(text):
                add('oral', what, m)
    pats = list(PATH_PATTERNS)
    for raw in c['extra_path_patterns']:
        try:
            pats.append((re.compile(raw), '项目配置的本机路径'))
        except re.error:
            pass
    for rx, what in pats:
        for m in rx.finditer(text):
            add('path', what, m)
    seen, out = set(), []
    for h in sorted(hits, key=lambda h: (h['line'], h['rule'])):
        k = (h['line'], h['rule'], h['what'])
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


def describe(hits, rel, limit=12):
    rows = [f'  {rel}:{h["line"]} [{h["rule"]}] {h["what"]}：{h["snippet"]}' for h in hits[:limit]]
    if len(hits) > limit:
        rows.append(f'  ……还有 {len(hits) - limit} 处')
    return '\n'.join(rows)


def refuse_if_dirty(text, rel, suffix=None, oral=True, root=None):
    hits = scan_text(text, suffix if suffix is not None else Path(rel).suffix, oral, root)
    if hits:
        raise ValueError(f'CLOUD_REFUSED: {rel} 有 {len(hits)} 处不能放进协作区：\n{describe(hits, rel)}\n{REFUSE_TIP}')
    return []


def guard(texts, rel, root, target=None, exc=ValueError):
    """写进协作区的短文本（通知摘要、待办）：开了协作且 target 在协作区里才检查。"""
    if not enabled(root) or (target is not None and not in_collab(root, target)):
        return
    joined = '\n'.join(str(t) for t in texts if t)
    hits = scan_text(joined, '.md', True, root)
    if hits:
        raise exc(f'CLOUD_REFUSED: 写进 {rel} 的文字有 {len(hits)} 处不能放进协作区：\n'
                  + '\n'.join(f'  [{h["rule"]}] {h["what"]}：{h["snippet"]}' for h in hits[:8]) + '\n' + REFUSE_TIP)


def check_files(root, paths):
    """kb.py cloudcheck：逐个检查文件，返回 {rel: hits}（只列有问题的）。"""
    out = {}
    root = Path(root).resolve()
    for p in paths:
        p = Path(p)
        p = p if p.is_absolute() else root / p
        try:
            text = p.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeDecodeError):
            continue
        try:
            rel = p.resolve().relative_to(root).as_posix()
        except ValueError:
            rel = p.as_posix()
        hits = scan_text(text, p.suffix, True, root)
        if hits:
            out[rel] = hits
    return out


# ---------- 本机私有目录（只在开了协作时用） ----------

def private_dir(root, required=True):
    """root 是项目根。返回私有目录（会建好）。没法用时 required 抛 ValueError，否则返回 None。"""
    root = Path(root).resolve()
    c = conf(root)
    p = Path(os.environ.get('KB_PRIVATE_DIR') or c['private_dir']).expanduser()
    p = (p if p.is_absolute() else root / p).resolve()
    why = None
    if any(part.lower().startswith(tuple(c['synced'])) for part in p.parts):
        why = '私有目录在云同步目录里（会上云）'
    elif p == c['dir'] or c['dir'] in p.parents:
        why = '私有目录不能放在协作区里'
    if why:
        if required:
            raise ValueError(f'PRIVATE_DIR_BAD: {why}：{p.as_posix()}。设环境变量 KB_PRIVATE_DIR，或 ops/module.py config collab private_dir=<目录>，'
                             '指到这台电脑上不同步的目录')
        return None
    p.mkdir(parents=True, exist_ok=True)
    readme = p / 'README.md'
    if not readme.exists():
        readme.write_text('# 本机私有目录\n\n决定记录的本机附件：原话、当时语境、提示词，按决定编号存放（<决定编号>.md）。\n'
                          '不放进协作区、不上云。kb.py 只往这里追加，不改写。\n', encoding='utf-8', newline='\n')
    return p


def write_private(root, rid, sections, note=None):
    """把原话、语境、提示词追加进 <私有目录>/<rid>.md。没有内容返回 None。"""
    sections = [(h, (t or '').strip()) for h, t in sections if (t or '').strip()]
    if not sections:
        return None
    path = private_dir(root) / f'{rid}.md'
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    block = [f'## {stamp} {note or "记入"}', '']
    for h, t in sections:
        block += [f'### {h}', '', t, '']
    old = path.read_text(encoding='utf-8') if path.is_file() else f'# {rid}\n\n'
    if not old.endswith('\n'):
        old += '\n'
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(old + '\n'.join(block), encoding='utf-8', newline='\n')
    tmp.replace(path)
    return path
