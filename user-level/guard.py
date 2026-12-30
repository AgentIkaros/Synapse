"""Neutral-host path-rule engine and explicit synapse-host-event/1 adapter.

No automatic host loading or global installation. The caller must authenticate
the event source and enforce the returned decision before performing any action.
"""
import json
import os
import posixpath
import re
import sys
from fnmatch import fnmatchcase

GUARD_VERSION = '1.1.0'
DEFAULT_READONLY_REASON = '这里对本会话只读：可以读，不要写文件、建文件，也不要在里面运行脚本或测试（会留下缓存等文件）'

TEXT_KEYS = {'content', 'old_string', 'new_string', 'new_source', 'description', 'prompt'}
# 消息、正文、提示词一类的参数：只是“提到”，不是访问
PROSE_KEYS = TEXT_KEYS | {'message', 'messages', 'text', 'body', 'summary', 'title', 'subject', 'note', 'notes', 'comment', 'comments',
                          'reason', 'instructions', 'instruction', 'remaining_plan', 'plan', 'question', 'questions', 'answer', 'answers',
                          'caption', 'label', 'recap', 'ask', 'markdown', 'html', 'system', 'system_prompt', 'task', 'goal', 'query',
                          'thought', 'memory', 'value', 'data', 'payload', 'action_summary', 'loading_messages', 'widget_code'}
# 参数名像路径的
PATH_KEY = re.compile(r'(?:^|[_\-.])(?:path|paths|file|files|filename|filenames|filepath|filepaths|dir|dirs|directory|directories|folder|folders'
                      r'|cwd|root|roots|src|source|sources|dst|dest|destination|target|targets|uri|uris|workdir|location)$', re.I)
# 内置文件工具：只查这些参数
FS_TOOL_KEYS = {'read': ('file_path',), 'write': ('file_path',), 'edit': ('file_path',), 'multiedit': ('file_path',),
                'notebookedit': ('notebook_path',), 'grep': ('path',), 'glob': ('path',)}
GREP_SKIP = {'pattern', 'glob', 'type'}
WILD = re.compile(r'[*?\[]')
ABS_RE = re.compile(r'(?<![\w/\\.:-])(?:[A-Za-z]:[\\/]|//?[A-Za-z](?=[\\/])|\\\\\?\\)[^\s"\'<>|;,()`]*')
TOKEN_RE = re.compile(r'''
    (?P<redir>\d*>>?&\d*|[0-9*]?>>?)
  | (?P<op>\|\||&&|[;|&\n(){}<])
  | (?P<word>(?:"(?:[^"\\]|\\.)*"?|'[^']*'?|[^\s;|&<>(){}"'])+)
''', re.X)

CD = {'cd', 'set-location', 'sl', 'pushd', 'chdir', 'push-location'}
SHELLS = {'bash', 'sh', 'zsh', 'powershell', 'pwsh', 'cmd'}
WRAPPERS = {'sudo', 'env', 'time', 'nohup', 'command', 'exec', 'xargs', 'nice', 'timeout'}
WIN_NATIVE = {'dir', 'findstr', 'tree', 'xcopy', 'robocopy', 'cmd', 'del', 'erase', 'rd', 'rmdir', 'copy', 'move'}
RG_VAL = {'-g', '--glob', '--iglob', '-t', '--type', '-T', '--type-not', '-e', '--regexp', '-f', '--file',
          '-m', '--max-count', '-A', '-B', '-C', '--context', '--after-context', '--before-context',
          '-j', '--threads', '-d', '--max-depth', '-M', '--max-columns', '-r', '--replace', '--type-add',
          '-E', '--encoding', '--sort', '--sortr', '--max-filesize', '--colors', '--color', '--ignore-file',
          '--pre', '--pre-glob', '--path-separator'}
GREP_VAL = {'-e', '--regexp', '-f', '--file', '-m', '--max-count', '-A', '-B', '-C', '-d', '--directories',
            '-D', '--devices', '--include', '--exclude', '--exclude-dir', '--exclude-from', '--label', '--color'}
PS_VAL = {'-filter', '-include', '-exclude', '-depth', '-attributes', '-pattern', '-encoding', '-context',
          '-destination', '-value', '-itemtype', '-name', '-newname'}
PS_PATH = {'-path', '-literalpath', '-lp', '-pspath', '-filepath'}
WRITE_VERBS = {'rm', 'del', 'erase', 'rmdir', 'rd', 'mv', 'move', 'ren', 'rename', 'remove-item', 'ri',
               'move-item', 'mi', 'rename-item', 'rni', 'set-content', 'sc', 'out-file', 'add-content', 'ac',
               'tee', 'tee-object', 'new-item', 'ni', 'touch', 'truncate', 'clear-content', 'clc', 'unlink',
               'shred', 'mkdir', 'md'}
TREE_KILLERS = {'rm', 'del', 'erase', 'rmdir', 'rd', 'mv', 'move', 'ren', 'rename', 'remove-item', 'ri',
                'move-item', 'mi', 'rename-item', 'rni', 'unlink'}
COPY_VERBS = {'cp', 'copy', 'copy-item', 'cpi', 'xcopy', 'robocopy', 'rsync', 'scp'}
ALWAYS_RECURSIVE = {'du', 'tar', 'zip', '7z', '7za', 'rsync', 'compress-archive', 'scp'}


class ConfigError(Exception):
    pass


# ---------- 路径 ----------

def norm(p, base=None, fold=True):
    """归一成小写、正斜杠、无尾斜杠的绝对路径；相对路径按 base 解析；解析不了返回 None。fold=False 时保留原大小写。"""
    if not isinstance(p, str):
        return None
    s = p.strip().strip('"\'')
    if not s or '\n' in s or '\x00' in s:
        return None
    s = s.replace('\\', '/')
    if s.startswith('//?/') or s.startswith('//./'):
        s = s[4:]
    if s == '~' or s.startswith('~/'):
        s = os.path.expanduser('~').replace('\\', '/') + s[1:]
    m = re.match(r'^/{1,2}([A-Za-z])(?=/|$)', s)
    if m:
        s = m.group(1) + ':' + s[m.end():]
    if re.match(r'^[A-Za-z]:', s):
        rest = s[2:]
        s = s[:2] + ('/' + rest if not rest.startswith('/') else rest)
    elif not s.startswith('/'):
        if base is None:
            return None
        s = base.rstrip('/') + '/' + s
    s = posixpath.normpath(s)
    return s.casefold() if fold else s


def segs(p):
    return [x for x in p.split('/') if x != ''] if not p.startswith('/') else [''] + [x for x in p.split('/') if x]


def segmatch(name, pat, lit):
    if lit or not WILD.search(pat):
        return name == pat
    return fnmatchcase(name, pat)


def inside(p, g, lit):
    """路径 p 在模式 g 的某个匹配上或其下。"""
    if not g:
        return True
    if not p:
        return all(x == '**' for x in g) and not lit
    if g[0] == '**' and not lit:
        return inside(p, g[1:], lit) or inside(p[1:], g, lit)
    return segmatch(p[0], g[0], lit) and inside(p[1:], g[1:], lit)


def reaches(p, g, lit):
    """在 p 上或 p 下面存在匹配 g 的路径。"""
    if not p:
        return True
    if not g:
        return False
    if g[0] == '**' and not lit:
        return reaches(p, g[1:], lit) or reaches(p[1:], g, lit)
    return segmatch(p[0], g[0], lit) and reaches(p[1:], g[1:], lit)


def literal_prefix(p):
    out = []
    for s in segs(p):
        if WILD.search(s):
            break
        out.append(s)
    return out


# ---------- 配置 ----------

def load_config(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8-sig') as f:
            data = json.load(f)
    except Exception as e:  # noqa: BLE001
        raise ConfigError(f'守卫配置 {path} 读不了（{type(e).__name__}），先修好配置再操作')
    return build_config(data, os.path.dirname(os.path.abspath(path)), path)


def build_config(data, base_dir, path='（内存里的配置）'):
    """把配置对象变成判定用的结构；相对路径按 base_dir 解析。别的脚本（知识库工具）要按同一套规则判断禁区时也用它。"""
    if not isinstance(data, dict):
        raise ConfigError(f'守卫配置 {path} 不是 JSON 对象')
    g = data['guard'] if 'guard' in data else data
    if not isinstance(g, dict):
        raise ConfigError(f'守卫配置 {path} 的 guard 不是对象')
    base = norm(base_dir)
    base_raw = norm(base_dir, fold=False)
    deny_raw = {}
    for key in ('deny_paths', 'deny_globs'):
        for raw in g.get(key) or []:
            n = norm(raw, base_raw, fold=False)
            if n:
                deny_raw[raw] = segs(n)
    mode = str(g.get('ancestor_search') or 'exclude').lower()
    if mode not in ('exclude', 'deny', 'allow'):
        raise ConfigError(f'守卫配置 {path} 的 ancestor_search 只能是 exclude、deny 或 allow')

    def pats(key, lit):
        out = []
        for raw in g.get(key) or []:
            n = norm(raw, base)
            if n:
                out.append((raw, segs(n), lit))
        return out

    readonly, ro_msgs = [], {}
    for item in g.get('readonly_paths') or []:
        raw, why = item, None
        if isinstance(item, dict):
            raw, why = item.get('path'), item.get('reason')
        n = norm(raw, base) if isinstance(raw, str) else None
        if not n:
            continue
        readonly.append((raw, segs(n), False))
        if why:
            ro_msgs[raw] = str(why)
    exempt = [segs(n) for n in (norm(x, base) for x in g.get('readonly_exempt_when_project_in') or []) if n]
    cmds = []
    for item in g.get('deny_commands') or []:
        try:
            cmds.append((re.compile(item['pattern'], re.I), item.get('reason') or '这个命令被项目禁用'))
        except Exception as e:  # noqa: BLE001
            raise ConfigError(f'守卫配置 {path} 的 deny_commands 有坏正则（{e}）')
    return {
        'deny': pats('deny_paths', True) + pats('deny_globs', False),
        'protect': [(r, s, False) for r, s, _ in pats('protect_paths', False)],
        'allow_cmds': {str(x).casefold() for x in g.get('protect_allow_commands') or []},
        'deny_cmds': cmds,
        'ancestor': mode,
        'deny_raw': deny_raw,
        'readonly': readonly,
        'readonly_msgs': ro_msgs,
        'readonly_exempt': exempt,
        'readonly_allow': {str(x).casefold() for x in g.get('readonly_allow_commands') or []},
        'readonly_reason': str(g.get('readonly_reason') or DEFAULT_READONLY_REASON),
    }


# ---------- 判定 ----------

def deny_hit(cand, base, cfg):
    """候选字符串命中禁区返回 True。"""
    n = norm(cand, base)
    if not n:
        return False
    p = segs(n)
    if WILD.search(n):
        # 单层通配（私*）直接点到禁区算命中；含 ** 的属于“上级递归搜索”，交给规则 2
        direct = '**' not in p and any(lit and reaches(g, p, False) for _, g, lit in cfg['deny'])
        return direct or any(inside(literal_prefix(n), g, lit) for _, g, lit in cfg['deny'])
    return any(inside(p, g, lit) for _, g, lit in cfg['deny'])


def ancestor_of_deny(root_norm, cfg):
    p = literal_prefix(root_norm)
    if p == segs(root_norm) and os.path.isfile(root_norm):
        return None   # 搜索根是文件（不在禁区里，上面已查过），不会下钻
    for raw, g, lit in cfg['deny']:
        if reaches(p, g, lit) and not inside(p, g, lit):
            return raw
    return None


def protected(cand, base, cfg, tree=False):
    """命中保护路径时返回命中的那一项（配置里的原写法，非空字符串），否则 None。"""
    n = norm(cand, base)
    if not n:
        return None
    p = literal_prefix(n) if WILD.search(n) else segs(n)
    for raw, g, lit in cfg['protect']:
        if inside(p, g, lit) or (tree and reaches(p, g, lit)):
            return raw or True
    return None


def r_deny(path):
    return f'{path} 是禁区，不读、不列、不搜、不复制、不改'


def r_ancestor(root, deny):
    return (f'搜索范围 {root} 是禁区（{deny}）的上级目录，不能在这里递归搜索或列目录；'
            f'请把搜索范围缩到具体子目录（不含禁区）再搜')


def r_protect(path, cfg=None, hit=None):
    cfg = cfg or {}
    msg = (cfg.get('protect_msgs') or {}).get(hit) if isinstance(hit, str) else None
    return f'{path}：' + (msg or cfg.get('protect_msg') or '这里只能经工具写（kb.py 等），不要手改')


# ---------- 命令解析 ----------

def unquote(w):
    return w.replace('"', '').replace("'", '')


def parse_segments(cmd):
    out, words, redirs, pending = [], [], [], False
    for m in TOKEN_RE.finditer(cmd):
        if m.group('redir') is not None:
            if '&' not in m.group('redir'):
                pending = True
            continue
        if m.group('op') is not None:
            if m.group('op') != '<':
                if words or redirs:
                    out.append((words, redirs))
                words, redirs = [], []
            continue
        w = unquote(m.group('word'))
        if pending:
            redirs.append(w)
            pending = False
        else:
            words.append(w)
    if words or redirs:
        out.append((words, redirs))
    return out


def cmdname(w):
    b = w.replace('\\', '/').rsplit('/', 1)[-1].casefold()
    return b[:-4] if b.endswith('.exe') else b


def opt_value(w):
    """-x=val / --x=val / -Path:val 形式取值。"""
    if '=' in w:
        return w.split('=', 1)[1]
    m = re.match(r'^-[A-Za-z]+:(.+)$', w)
    return m.group(1) if m else None


def is_flag(w, name):
    if w.startswith('-') and len(w) > 1:
        return True
    return name in WIN_NATIVE and re.match(r'^/[A-Za-z?]', w) is not None and len(w) <= 12 and w.count('/') <= 3 \
        and not re.match(r'^/[A-Za-z]/', w)


def split_args(words, name, val_opts=frozenset()):
    """返回 (位置参数, -Path 类命名参数值, 小写的选项列表)。"""
    pos, named, flags, i = [], [], [], 1
    while i < len(words):
        w = words[i]
        if is_flag(w, name):
            wl = w.casefold()
            key = re.split(r'[=:]', wl, 1)[0] if wl.startswith('-') else wl
            flags.append(w)
            v = opt_value(w) if wl.startswith('-') else None
            if v is not None:
                if key in PS_PATH:
                    named.append(v)
                i += 1
                continue
            if key in PS_PATH and i + 1 < len(words):
                named.append(words[i + 1])
                i += 2
                continue
            if w in val_opts or key in PS_VAL:
                i += 2
                continue
            i += 1
            continue
        pos.append(w)
        i += 1
    return pos, named, flags


def strip_wrappers(words):
    while words and cmdname(words[0]) in WRAPPERS:
        words = words[1:]
        while words and (re.match(r'^[A-Za-z_]\w*=', words[0]) or words[0].startswith('-') or words[0].isdigit()):
            words = words[1:]
    while words and re.match(r'^[A-Za-z_]\w*=', words[0]):
        words = words[1:]
    return words


def walk(cmd, cwd, kind, depth=0):
    """拆成片段 [(name, words, redirs, cwd, kind)]，跟踪 cd，展开 shell -c。"""
    out = []
    for words, redirs in parse_segments(cmd):
        words = strip_wrappers(words)
        name = cmdname(words[0]) if words else ''
        if name in CD and len(words) > 1:
            pos, named, _ = split_args(words, name)
            tgt = (named or pos or [None])[0]
            n = norm(tgt, cwd) if tgt else None
            out.append((name, words, redirs, cwd, kind))
            if n:
                cwd = n
            continue
        out.append((name, words, redirs, cwd, kind))
        if name in SHELLS and depth < 3:
            inner, ik = None, kind
            low = [w.casefold() for w in words]
            if name == 'cmd':
                for i, w in enumerate(low):
                    if w in ('/c', '/k'):
                        inner, ik = ' '.join(words[i + 1:]), 'cmd'
                        break
            elif name in ('powershell', 'pwsh'):
                for i, w in enumerate(low):
                    if w in ('-c', '-command', '-commandwithargs', '-cwa'):
                        inner, ik = ' '.join(words[i + 1:]), 'ps'
                        break
            else:
                for i, w in enumerate(low):
                    if w == '-c' and i + 1 < len(words):
                        inner, ik = words[i + 1], 'bash'
                        break
            if inner:
                out.extend(walk(inner, cwd, ik, depth + 1))
    return out


def ps_recurse(w):
    wl = w.casefold().split(':', 1)[0]
    return len(wl) >= 2 and '-recurse'.startswith(wl)


def short_has(flags, chars):
    for f in flags:
        if f.startswith('-') and not f.startswith('--') and f[1:].isalpha() and any(c in f[1:] for c in chars):
            return True
    return False


def recursive_targets(name, words, kind):
    """递归类工具返回目标词列表（空列表表示用 cwd）；不是递归调用返回 None。"""
    low = [w.casefold() for w in words[1:]]
    if name == 'rg':
        pos, _, flags = split_args(words, name, RG_VAL)
        given = any(f.split('=')[0] in ('-e', '--regexp', '-f', '--file', '--files', '--type-list') for f in flags)
        return pos if given else pos[1:]
    if name in ('grep', 'egrep', 'fgrep', 'zgrep'):
        pos, _, flags = split_args(words, name, GREP_VAL)
        rec = short_has(flags, 'rR') or any(f.startswith(('--recursive', '--dereference-recursive')) for f in low) \
            or any(f in ('--directories=recurse',) for f in low) or ('-d' in low and 'recurse' in low)
        if not rec:
            return None
        given = any(f.split('=')[0] in ('-e', '--regexp', '-f', '--file') for f in flags)
        return pos if given else pos[1:]
    if name == 'find':
        if '-maxdepth' in low:
            i = low.index('-maxdepth')
            if i + 1 < len(low) and low[i + 1].isdigit() and int(low[i + 1]) <= 1:
                return None
        tg = []
        for w in words[1:]:
            if w in ('-L', '-H', '-P') and not tg:
                continue
            if w.startswith(('-', '(', '!')):
                break
            tg.append(w)
        return tg
    if name in ('ls', 'dir', 'gci', 'get-childitem'):
        pos, named, flags = split_args(words, name)
        if name == 'dir' and any(re.match(r'^/[a-z/]*s', f.casefold()) for f in flags):
            return named + pos
        if kind == 'ps' or name in ('gci', 'get-childitem'):
            rec = any(ps_recurse(f) for f in flags)
            if '-depth' in low:
                i = low.index('-depth')
                rec = rec or (i + 1 < len(low) and low[i + 1] not in ('0',))
            if rec:
                return named + pos
            return None
        if short_has(flags, 'R') or '--recursive' in low:
            return pos
        return None
    if name == 'tree':
        if '-l' in low:
            i = low.index('-l')
            if i + 1 < len(low) and low[i + 1] in ('0', '1'):
                return None
        pos, _, _ = split_args(words, name, {'-L', '-P', '-I', '-o', '-H', '--charset', '--filelimit'})
        return pos
    if name == 'findstr':
        pos, _, flags = split_args(words, name)
        if not any(re.match(r'^/[a-z]*s[a-z]*$', f.casefold()) for f in flags):
            return None
        given = any(f.casefold().startswith(('/c:', '/g:')) for f in flags)
        files = pos if given else pos[1:]
        out = []
        for f in files:
            d = f.replace('\\', '/')
            out.append(d.rsplit('/', 1)[0] if '/' in d else '.')
        return out
    if name in ('select-string', 'sls'):
        pos, named, flags = split_args(words, name)
        if not any(ps_recurse(f) for f in flags):
            return None
        return named or pos[1:]
    if name in COPY_VERBS:
        pos, named, flags = split_args(words, name)
        if name in ('xcopy',):
            rec = any(f.casefold() in ('/s', '/e') for f in flags)
        elif name == 'robocopy':
            rec = any(f.casefold() in ('/s', '/e', '/mir') for f in flags)
        elif name in ('copy-item', 'cpi') or (kind == 'ps' and name in ('cp', 'copy')):
            rec = any(ps_recurse(f) for f in flags)
        elif name in ('rsync', 'scp'):
            rec = True
        else:
            rec = short_has(flags, 'rRa') or '--recursive' in low or '--archive' in low
        if not rec:
            return None
        src = named or (pos[:-1] if len(pos) > 1 else pos)
        return src[:1] if name == 'robocopy' else src
    if name in ALWAYS_RECURSIVE:
        pos, named, _ = split_args(words, name)
        return named + pos
    return None


def check_command(cmd, cwd, cfg, kind):
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    for rx, reason in cfg['deny_cmds']:
        if rx.search(cmd):
            return reason
    base = cwd
    for m in ABS_RE.finditer(cmd):
        if deny_hit(m.group(0), None, cfg):
            return r_deny(m.group(0))
    segments = walk(cmd, base, kind)
    need_exclude = []
    allowed_writer = False
    for name, words, redirs, scwd, skind in segments:
        for w in words:
            b = w.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1].casefold()
            if b in cfg['allow_cmds']:
                allowed_writer = True
    for name, words, redirs, scwd, skind in segments:
        # 规则 1：每个词和重定向目标
        if scwd and cfg['deny'] and any(inside(segs(scwd), g, lit) for _, g, lit in cfg['deny']):
            return r_deny(scwd)
        for w in list(words) + list(redirs):
            cands = [w]
            if w.startswith('-'):
                v = opt_value(w)
                cands = [v] if v else []
            for c in cands:
                if deny_hit(c, scwd, cfg):
                    return r_deny(c)
        # 规则 2：递归工具的目标
        if cfg['ancestor'] != 'allow' and cfg['deny'] and name:
            tg = recursive_targets(name, words, skind)
            if tg is not None:
                for t in (tg or ['.']):
                    n = norm(t, scwd)
                    if not n:
                        continue
                    hit = ancestor_of_deny(n, cfg)
                    if hit:
                        if cfg['ancestor'] == 'deny':
                            return r_ancestor(t if tg else n, hit)
                        need_exclude.append((t if tg else n, hit))
        # 规则 3：保护路径的写入
        if cfg['protect'] and not allowed_writer:
            for r in redirs:
                hit = protected(r, scwd, cfg)
                if hit:
                    return r_protect(r, cfg, hit)
            if not name:
                continue
            pos, named, flags = split_args(words, name)
            low = [w.casefold() for w in words]
            targets = []
            if name in COPY_VERBS:
                dest = None
                for i, w in enumerate(low):
                    if w.split(':')[0] == '-destination' and i + 1 < len(words):
                        dest = words[i + 1]
                if dest is None and len(pos) > 1:
                    dest = pos[1] if name == 'robocopy' else pos[-1]
                targets = [dest] if dest else []
            elif name in WRITE_VERBS or (name == 'sed' and any(f.startswith(('-i', '--in-place')) for f in flags)):
                targets = pos + named
            tree = name in TREE_KILLERS
            for t in targets:
                hit = protected(t, scwd, cfg, tree=tree)
                if hit:
                    return r_protect(t, cfg, hit)
    if need_exclude:
        return rewrite_command(cmd, cwd, cfg, kind, need_exclude)
    return None


# ---------- exclude 档：把禁区排除在搜索之外 ----------

SAFE_SEG = re.compile(r"^[^'\"`$\\{},\[\]\n\r;|&<>()!]+$")
FIND_BLOCKERS = {'-o', '-or', ',', '-delete', '-exec', '-execdir', '-ok', '-okdir', '-depth', '-d', '-fprint', '-fprint0',
                 '-fprintf', '-fls'}
FIND_GLOBAL = {'-maxdepth': 1, '-mindepth': 1, '-xdev': 0, '-mount': 0, '-noleaf': 0}


def r_unfixable(root, deny, why, tool):
    tips = {'glob': '把 path 指到不含禁区的具体子目录，或者改用 Grep',
            'grep': '去掉 glob 参数再搜，或者把 path 指到不含禁区的具体子目录',
            'cmd': '把范围缩到不含禁区的具体子目录；或者换成能自动排除的写法：rg、grep -r、find（不带 -o / -exec / -delete）、'
                   'ls -R，PowerShell 里用 Get-ChildItem -Recurse（不带 -Name），并且直接写在最外层'}
    return (f'搜索范围 {root} 是禁区（{deny}）的上级目录，这次没法自动把禁区排除掉：{why}。{tips[tool]}')


def exclusions_for(roots, cfg):
    """搜索根（归一后的路径）下面有哪些禁区：返回各禁区相对搜索根的路径段（保留原大小写；通配 ** 保留，结尾的 ** 去掉）。"""
    out = []
    for root in roots:
        p = literal_prefix(root)
        for raw, g, lit in cfg['deny']:
            if not (reaches(p, g, lit) and not inside(p, g, lit)):
                continue
            rs = cfg['deny_raw'].get(raw) or g
            cut = len(p)
            if not lit:
                first = next((i for i, x in enumerate(g) if x == '**'), len(g))
                cut = min(cut, first)
            tail = list(rs[cut:])
            while tail and tail[-1] == '**':
                tail.pop()
            merged = []
            for x in tail:
                if x == '**' and merged and merged[-1] == '**':
                    continue
                merged.append(x)
            if merged and merged not in out:
                out.append(merged)
    return out


def unsafe(ex, spaces_ok=True):
    for tail in ex:
        for seg in tail:
            if seg == '**':
                continue
            if not SAFE_SEG.match(seg) or (not spaces_ok and re.search(r'\s', seg)):
                return seg
    return None


def rg_patterns(ex):
    out = []
    for tail in ex:
        body = '/'.join(tail)
        pat = ('' if body.startswith('**/') else '**/') + body + '/**'
        if pat not in out:
            out.append(pat)
    return out


def star_variants(tail, sep):
    """** 在 find -path / PowerShell -like 里没有对应写法：展开成“没有这一层”和“有若干层（*）”两种。"""
    outs = [[]]
    for seg in tail:
        if seg == '**':
            outs = [o for o in outs] + [o + ['*'] for o in outs]
        else:
            outs = [o + [seg] for o in outs]
    res = []
    for o in outs:
        while o and o[0] == '*':
            o = o[1:]
        if o and sep.join(o) not in res:
            res.append(sep.join(o))
    return res


def dir_names(ex):
    out = []
    for tail in ex:
        lits = [x for x in tail if x != '**']
        if lits and lits[-1] not in out:
            out.append(lits[-1])
    return out


def note_excluded(ex):
    shown = '、'.join('/'.join(t) for t in ex)
    return f'守卫已自动把禁区排除在这次搜索之外（{shown}），结果里不含这些目录下的内容。其余范围照常搜索。'


def span_segments(cmd):
    """最外层的命令片段，带原文位置：[{words: [(文本, 起, 止)], redir_at: 第一个重定向的位置或 None, word_after_redir: bool}]。"""
    out, cur = [], None

    def fresh():
        return {'words': [], 'redir_at': None, 'word_after_redir': False, 'pending': False}
    cur = fresh()
    for m in TOKEN_RE.finditer(cmd):
        if m.group('redir') is not None:
            if cur['redir_at'] is None:
                cur['redir_at'] = m.start()
            if '&' not in m.group('redir'):
                cur['pending'] = True
            continue
        if m.group('op') is not None:
            if m.group('op') != '<':
                if cur['words']:
                    out.append(cur)
                cur = fresh()
            else:
                if cur['redir_at'] is None:
                    cur['redir_at'] = m.start()
                cur['pending'] = True
            continue
        if cur['pending']:
            cur['pending'] = False          # 这个词是重定向的目标
            continue
        if cur['redir_at'] is not None:
            cur['word_after_redir'] = True
        cur['words'].append((unquote(m.group('word')), m.start(), m.end()))
    if cur['words']:
        out.append(cur)
    return out


def rewrite_command(cmd, cwd, cfg, kind, need):
    """把排除条件插进命令。成功返回 {'command': 新命令, 'note': 说明}；改不了返回拒绝原因。"""
    root0, deny0 = need[0]

    def no(why):
        return r_unfixable(root0, deny0, why, 'cmd')
    if '$(' in cmd or '`' in cmd and kind == 'bash' or '<<' in cmd:
        return no('命令里有 $( )、反引号或 here-doc')
    if cmd.count("'") % 2 or cmd.count('"') % 2:
        return no('命令里的引号不成对')
    inserts, all_ex, found = [], [], 0
    scwd = cwd
    for seg in span_segments(cmd):
        words = [w for w, _, _ in seg['words']]
        name = cmdname(words[0])
        if name in CD and len(words) > 1:
            pos, named, _ = split_args(words, name)
            tgt = (named or pos or [None])[0]
            n = norm(tgt, scwd) if tgt else None
            if n:
                scwd = n
            continue
        if name in WRAPPERS or re.match(r'^[A-Za-z_]\w*=', words[0]):
            if recursive_targets(cmdname(strip_wrappers(words)[0]) if strip_wrappers(words) else '', strip_wrappers(words), kind) is not None:
                roots = []
                sw = strip_wrappers(words)
                for t in (recursive_targets(cmdname(sw[0]), sw, kind) or ['.']):
                    n = norm(t, scwd)
                    if n and ancestor_of_deny(n, cfg):
                        roots.append(n)
                if roots:
                    return no('递归命令包在 sudo、env、xargs 这类前缀后面')
            continue
        tg = recursive_targets(name, words, kind)
        if tg is None:
            continue
        roots = []
        for t in (tg or ['.']):
            n = norm(t, scwd)
            if n and ancestor_of_deny(n, cfg):
                roots.append(n)
        if not roots:
            continue
        found += len(roots)
        ex = exclusions_for(roots, cfg)
        bad = unsafe(ex)
        if bad or not ex:
            return no(f'禁区路径里有不能安全写进命令的字符（{bad}）')
        for t in ex:
            if t not in all_ex:
                all_ex.append(t)
        low = [w.casefold() for w in words]
        last_end = seg['words'][-1][2]
        if seg['word_after_redir']:
            return no('重定向后面还有参数，插入位置不确定')
        if name == 'rg':
            text = ''.join(f" --iglob '!{p}'" for p in rg_patterns(ex))
            dd = next((s for w, s, _ in seg['words'][1:] if w == '--'), None)
            inserts.append((dd - 1 if dd is not None and dd > 0 and cmd[dd - 1] == ' ' else (dd if dd is not None else last_end), text + (' ' if dd is not None and not (dd > 0 and cmd[dd - 1] == ' ') else '')))
        elif name in ('grep', 'egrep', 'fgrep') and kind == 'bash':
            inserts.append((seg['words'][0][2], ''.join(f" --exclude-dir='{n}'" for n in dir_names(ex))))
        elif name == 'find' and kind == 'bash':
            if any(w in FIND_BLOCKERS for w in low):
                return no('find 带了 -o、-delete、-exec、-depth 这类参数，插入排除条件后含义可能变')
            i = 1
            while i < len(words) and words[i] in ('-L', '-H', '-P'):
                i += 1
            while i < len(words) and not words[i].startswith(('-', '(', '!')):
                i += 1
            while i < len(words) and low[i] in FIND_GLOBAL:
                i += 1 + FIND_GLOBAL[low[i]]
            at = seg['words'][min(i, len(words)) - 1][2]
            pats = []
            for t in ex:
                for v in star_variants(t, '/'):
                    if v not in pats:
                        pats.append(v)
            inserts.append((at, ''.join(f" -not \\( -ipath '*/{v}' -prune \\)" for v in pats)))
        elif name == 'ls' and kind == 'bash':
            inserts.append((seg['words'][0][2], ''.join(f" --ignore='{n}'" for n in dir_names(ex))))
        elif name in ('gci', 'get-childitem') or (kind == 'ps' and name in ('ls', 'dir')):
            if kind != 'ps':
                return no('Get-ChildItem 只在 PowerShell 里能自动排除')
            if seg['redir_at'] is not None:
                return no('Get-ChildItem 后面直接接了重定向')
            if any(len(f) >= 2 and f.startswith('-') and '-name'.startswith(f.split(':', 1)[0]) for f in low[1:]):
                return no('Get-ChildItem 带了 -Name，输出的是字符串，没法按完整路径过滤')
            conds = []
            for t in ex:
                for v in star_variants(t, '\\'):
                    for c in (f"$_.FullName -notlike '*\\{v}\\*'", f"$_.FullName -notlike '*\\{v}'"):
                        if c not in conds:
                            conds.append(c)
            inserts.append((last_end, ' | Where-Object { ' + ' -and '.join(conds) + ' }'))
        else:
            return no(f'{name} 没有可靠的排除写法')
    if found < len(need) or not inserts:
        return no('递归命令不在最外层（包在 bash -c、powershell -Command 之类里面）')
    out = cmd
    for at, text in sorted(inserts, key=lambda x: -x[0]):
        out = out[:at] + text + out[at:]
    return {'command': out, 'note': note_excluded(all_ex)}


def collect(obj, skip, out):
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip:
                continue
            collect(v, skip, out)
    elif isinstance(obj, list):
        for v in obj:
            collect(v, skip, out)
    return out


def path_candidates(tool, ti):
    """从工具入参里挑出要当路径查的字符串：返回 (整查的, 只在整个值是路径时才查的)。"""
    full, whole = [], []
    if tool in FS_TOOL_KEYS:
        for k in FS_TOOL_KEYS[tool]:
            v = ti.get(k)
            if isinstance(v, str):
                full.append(v)
        return full, whole

    def walk_value(obj, key, pathish):
        if isinstance(obj, str):
            (full if pathish else whole).append(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).casefold()
                if kl in PROSE_KEYS:
                    continue
                walk_value(v, kl, pathish or bool(PATH_KEY.search(kl)))
        elif isinstance(obj, list):
            for v in obj:
                walk_value(v, key, pathish)
    walk_value(ti, '', False)
    return full, whole


def looks_like_path(s):
    return len(s) <= 400 and '\n' not in s and ('/' in s or '\\' in s) and not re.search(r'\s{2,}', s) and len(s.split()) <= 3


def evaluate(event, cfg):
    tool = str(event.get('tool_name') or '')
    tl = tool.casefold()
    ti = event.get('tool_input') or {}
    if not isinstance(ti, dict):
        ti = {}
    cwd = norm(event.get('cwd') or '') or norm(os.getcwd())
    rewrite = None

    if tl in ('bash', 'powershell'):
        r = check_command(ti.get('command'), cwd, cfg, 'ps' if tl == 'powershell' else 'bash')
        if isinstance(r, str):
            return r
        if isinstance(r, dict):
            rewrite = {'tool_input': dict(ti, command=r['command']), 'note': r['note']}

    # 规则 1：会去碰文件系统的参数（命令串上面已经查过）
    if cfg['deny'] and tl not in ('bash', 'powershell'):
        full, whole = path_candidates(tl, ti)
        for s in full:
            if '\n' not in s and deny_hit(s, cwd, cfg):
                return r_deny(s.strip())
            for m in ABS_RE.finditer(s):
                if deny_hit(m.group(0), None, cfg):
                    return r_deny(m.group(0))
        for s in whole:
            if looks_like_path(s) and deny_hit(s, cwd, cfg):
                return r_deny(s.strip())

    # 规则 1/2：Grep、Glob 的搜索根
    if tl in ('grep', 'glob') and cfg['deny']:
        root_raw = ti.get('path') or ''
        root = norm(root_raw, cwd) if root_raw else cwd
        if not root_raw:
            root_raw = f"{event.get('cwd') or root}（当前工作目录）"
        if tl == 'glob' and isinstance(ti.get('pattern'), str) and ti['pattern'].strip():
            full = norm(ti['pattern'], root)
            if full:
                if deny_hit(full, None, cfg):
                    return r_deny(ti['pattern'])
                root = '/'.join(literal_prefix(full)) or root
        if root:
            if any(inside(segs(root), g, lit) for _, g, lit in cfg['deny']):
                return r_deny(root_raw or root)
            if cfg['ancestor'] != 'allow':
                hit = ancestor_of_deny(root, cfg)
                if hit and cfg['ancestor'] == 'deny':
                    return r_ancestor(root_raw or root, hit)
                if hit:
                    where = root_raw or root
                    if tl == 'glob':
                        return r_unfixable(where, hit, 'Glob 工具没有排除参数', 'glob')
                    if isinstance(ti.get('glob'), str) and ti['glob'].strip():
                        return r_unfixable(where, hit, '这次 Grep 已经带了 glob 参数，没法再合并排除条件', 'grep')
                    ex = exclusions_for([root], cfg)
                    bad = unsafe(ex, spaces_ok=False)
                    if bad or not ex:
                        return r_unfixable(where, hit, f'禁区路径里有不能安全写进排除条件的字符（{bad}）', 'grep')
                    pats = rg_patterns(ex)
                    glob = '!' + (pats[0] if len(pats) == 1 else '{' + ','.join(pats) + '}')
                    rewrite = {'tool_input': dict(ti, glob=glob), 'note': note_excluded(ex)}

    # 规则 3：Edit/Write/NotebookEdit
    if tl in ('edit', 'write', 'notebookedit', 'multiedit') and cfg['protect']:
        for key in ('file_path', 'notebook_path'):
            v = ti.get(key)
            if isinstance(v, str) and protected(v, cwd, cfg):
                return r_protect(v)
    ro = readonly_check(event, ti, tl, cwd, cfg)
    if ro:
        return ro
    return rewrite


def session_project_dir(event):
    """Project identity is separate from the tool current directory."""
    return norm(event.get("project_root") or "") or norm(os.environ.get("SYNAPSE_PROJECT_ROOT") or "") or norm(event.get("cwd") or "")


def readonly_check(event, ti, tl, cwd, cfg):
    """只读路径：项目目录不在豁免目录里的会话，不许写。读和运行都不管。"""
    if not cfg.get('readonly'):
        return None
    home = session_project_dir(event)
    if home and any(inside(segs(home), ex, True) for ex in cfg['readonly_exempt']):
        return None
    sub = {'deny': [], 'deny_raw': {}, 'deny_cmds': [], 'ancestor': 'allow', 'protect': cfg['readonly'],
           'allow_cmds': cfg['readonly_allow'], 'protect_msg': cfg['readonly_reason'],
           'protect_msgs': cfg.get('readonly_msgs') or {}}
    if tl in ('bash', 'powershell'):
        cmd = ti.get('command')
        kind = 'ps' if tl == 'powershell' else 'bash'
        r = check_command(cmd, cwd, sub, kind)
        if isinstance(r, str):
            return r
        return readonly_git(cmd, cwd, sub, kind)
    if tl in ('edit', 'write', 'notebookedit', 'multiedit'):
        for key in ('file_path', 'notebook_path'):
            v = ti.get(key)
            hit = protected(v, cwd, sub) if isinstance(v, str) else None
            if hit:
                return r_protect(v, sub, hit)
    return None


# ---------- 只读区里的 git ----------

GIT_VAL_OPTS = {'-c', '--namespace', '--config-env', '--exec-path', '--super-prefix', '--list-cmds', '--attr-source'}
GIT_DIR_OPTS = {'--git-dir', '--work-tree'}
GIT_READ = {'diff', 'diff-tree', 'diff-index', 'diff-files', 'log', 'show', 'show-branch', 'whatchanged', 'ls-files', 'ls-tree',
            'ls-remote', 'rev-parse', 'rev-list', 'cat-file', 'count-objects', 'blame', 'annotate', 'describe', 'for-each-ref',
            'show-ref', 'shortlog', 'grep', 'merge-base', 'name-rev', 'check-ignore', 'check-attr', 'var', 'verify-commit',
            'verify-tag', 'help', 'version', 'cherry'}
BRANCH_WRITE = {'-d', '-D', '--delete', '-m', '-M', '--move', '-c', '-C', '--copy', '-f', '--force', '-u', '--set-upstream-to',
                '--unset-upstream', '--edit-description', '-t', '--track', '--no-track', '--create-reflog'}
BRANCH_VAL = {'--contains', '--no-contains', '--merged', '--no-merged', '--points-at', '--format', '--sort', '--color', '--column'}
BRANCH_LIST = {'-l', '--list', '-a', '--all', '-r', '--remotes', '--show-current'}
TAG_WRITE = {'-d', '--delete', '-a', '--annotate', '-s', '--sign', '-u', '--local-user', '-m', '--message', '-F', '--file',
             '-f', '--force', '-e', '--edit'}
CONFIG_READ = {'--get', '--get-all', '--get-regexp', '--get-urlmatch', '--get-color', '--get-colorbool', '-l', '--list',
               'get', 'list'}


def git_parse(words, scwd):
    """拆 git 调用：返回 (仓库目录列表, 子命令, 子命令后面的词, 全局选项)。目录已归一；解析不了的目录不收。"""
    dirs, here, i, glob = [], scwd, 1, []
    while i < len(words):
        w = words[i]
        wl = w.casefold()
        key = wl.split('=', 1)[0]
        if w == '-C':
            if i + 1 < len(words):
                n = norm(words[i + 1], here)
                if n:
                    here = n
            i += 2
            continue
        if key in GIT_DIR_OPTS:
            v = w.split('=', 1)[1] if '=' in w else (words[i + 1] if i + 1 < len(words) else None)
            n = norm(v, here) if v else None
            if n:
                dirs.append(n)
            i += 1 if '=' in w else 2
            continue
        if w.startswith('-'):
            glob.append(wl)
            i += 2 if (key in GIT_VAL_OPTS and '=' not in w) else 1
            continue
        break
    if here:
        dirs.insert(0, here)
    sub = cmdname(words[i]) if i < len(words) else ''
    return dirs, sub, words[i + 1:], glob


def git_is_read(sub, rest, glob):
    """只读区里这条 git 是不是纯读的。认不出的一律当写。"""
    low = [w.casefold() for w in rest]
    flags = {w.split('=', 1)[0] for w in low if w.startswith('-')}
    if not sub:
        return True                      # git --version、git -C X 这类
    if sub in GIT_READ:
        return True
    if sub == 'status':
        return '--no-optional-locks' in glob or '--no-optional-locks' in low
    if sub == 'hash-object':
        return '-w' not in flags
    if sub == 'archive':
        return not ({'-o', '--output'} & flags)
    if sub == 'stash':
        return bool(low) and low[0] in ('list', 'show')
    if sub in ('worktree', 'notes'):
        return bool(low) and low[0] in ('list', 'show')
    if sub == 'reflog':
        return not low or low[0] in ('show', 'exists') or low[0].startswith('-')
    if sub == 'remote':
        pos = [w for w in low if not w.startswith('-')]
        return not pos or pos[0] in ('show', 'get-url')
    if sub == 'config':
        return bool(flags & CONFIG_READ) or (bool(low) and low[0] in ('get', 'list'))
    if sub == 'branch':
        if flags & BRANCH_WRITE:
            return False
        pos, j = [], 0
        while j < len(rest):
            w = low[j]
            if w in BRANCH_VAL:
                j += 2
                continue
            if not w.startswith('-'):
                pos.append(w)
            j += 1
        return not pos or bool(flags & BRANCH_LIST)
    if sub == 'tag':
        if flags & TAG_WRITE:
            return False
        pos = [w for w in low if not w.startswith('-')]
        return not pos or bool({'-l', '--list'} & flags)
    return False


def readonly_git(cmd, cwd, sub, kind):
    """git 作用的仓库在只读路径里、又不是纯读命令时拦。只看 git 实际作用的目录，命令里只是提到只读路径的不算。"""
    if not isinstance(cmd, str) or 'git' not in cmd.casefold():
        return None
    for name, words, _redirs, scwd, _k in walk(cmd, cwd, kind):
        if name != 'git':
            continue
        dirs, gsub, rest, glob = git_parse(words, scwd)
        hit, where = None, None
        for d in dirs:
            hit = protected(d, None, sub)
            if hit:
                where = d
                break
        if not hit or git_is_read(gsub, rest, glob):
            continue
        what = ' '.join(['git'] + ([gsub] if gsub else []) + rest[:1])
        tip = ('只读区里 git 只能用读命令（diff、log、show、ls-files、rev-parse 等；status 要写成 git --no-optional-locks status）；'
               '要对别的仓库做写操作，用 git -C <那个仓库> 指明，或分开调用')
        return r_protect(where, sub, hit) + f'。这条 {what} 会改这个仓库。{tip}'
    return None


def err(msg):
    try:
        sys.stderr.buffer.write(msg.encode('utf-8'))
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass

def decode_event(event):
    """Accept the explicitly versioned neutral envelope, never an untyped tool event."""
    required = {"schema", "event", "tool", "project_root", "source"}
    if not isinstance(event, dict) or not required <= set(event) or set(event) - required - {"payload"}:
        raise ValueError("invalid neutral event")
    if event["schema"] != "synapse-host-event/1" or event["event"] != "tool.before":
        raise ValueError("unsupported neutral event")
    if event["source"] != "trusted-host":
        raise ValueError("unsupported event source")
    project = norm(event["project_root"])
    tool = event["tool"]
    if (not project or not isinstance(tool, dict) or set(tool) != {"name", "input"}
            or not isinstance(tool["name"], str) or not tool["name"].strip()
            or not isinstance(tool["input"], dict)):
        raise ValueError("invalid neutral event fields")
    payload = event.get("payload", {})
    if not isinstance(payload, dict):
        raise ValueError("invalid event payload")
    cwd = project
    if "cwd" in payload:
        cwd = norm(payload["cwd"], project)
        if not cwd:
            raise ValueError("invalid current directory")
    configured = norm(os.environ.get("SYNAPSE_PROJECT_ROOT") or "")
    if configured and configured != project:
        raise ValueError("project identity does not match trusted environment")
    return {"tool_name": tool["name"], "tool_input": tool["input"], "cwd": cwd, "project_root": project}

def decision_for(event, config):
    result = evaluate(decode_event(event), config)
    answer = {"schema": "synapse-host-decision/1", "decision": "allow"}
    if isinstance(result, str):
        answer.update(decision="deny", reason=result)
    elif isinstance(result, dict):
        answer.update(decision="rewrite", tool_input=result["tool_input"], reason=result.get("note", "request rewrite required"))
    return answer

def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description="Explicit neutral-host path guard")
    parser.add_argument("--config")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(GUARD_VERSION)
        return 0
    answer = {"schema": "synapse-host-decision/1", "decision": "deny", "reason": "invalid event or unavailable guard configuration"}
    try:
        if not args.config:
            raise ValueError("missing explicit configuration")
        config = load_config(args.config)
        if config is None:
            raise ValueError("missing configuration")
        event = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        answer = decision_for(event, config)
    except (Exception, SystemExit):
        pass
    sys.stdout.buffer.write((json.dumps(answer, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0 if answer["decision"] in ("allow", "rewrite") else 2

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
