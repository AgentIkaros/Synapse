"""轻量代码索引：只用标准库，给智能体查符号、文件和依赖。

产物 <根>/knowledge/generated/code-index.json（可重建，不手改）。增量：只重扫 mtime 或大小变了的文件。
用法：
  code_scan.py                         普通项目执行扫描。授权快照项目只支持下列查询。
  code_scan.py --query <词> [--limit 8]  按符号名/文件名/summary 子串查
  code_scan.py --map [--budget-chars 4000] [--path <前缀>]   仓库地图
  code_scan.py --file <相对路径>        这个文件的符号、依赖、被谁依赖
  公共选项：--root <目录>  --json
共用的小工具（找根、读配置、禁区判断、原子写）在 scanlib.py（核心共享库）。
"""
import argparse
import ast
import bisect
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

SCHEMA_VERSION = 1
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 20000
MAX_SYMBOLS = 200
MAX_DIAGNOSTICS = 200
THROTTLE_EVERY = 200
INDEX_REL = 'knowledge/generated/code-index.json'

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scanlib import (DEFAULT_GUARD, DEFAULT_SCAN, REPARSE, Excluder, Guard, atomic_write_json, find_root,  # noqa: E402,F401
                     is_link_entry, load_project, norm_path, now_iso, posix, read_json, scan_config, utf8_stdout)


# ---------------------------------------------------------------- 语言表

LANG_BY_EXT = {
    '.py': 'py', '.js': 'js', '.mjs': 'js', '.cjs': 'js', '.jsx': 'js', '.ts': 'ts', '.tsx': 'ts',
    '.ps1': 'ps1', '.psm1': 'ps1', '.sh': 'sh', '.kt': 'kt', '.java': 'java', '.go': 'go', '.rs': 'rs',
    '.c': 'c', '.h': 'c', '.cpp': 'cpp', '.hpp': 'cpp', '.cs': 'cs', '.lua': 'lua', '.rb': 'rb', '.php': 'php',
}
JS_EXTS = ['.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx']
KEYWORDS = {'if', 'for', 'while', 'switch', 'return', 'catch', 'sizeof', 'else', 'new', 'delete', 'do', 'try',
            'function', 'typeof', 'await', 'throw', 'case', 'with', 'elif', 'until', 'foreach', 'using', 'lock'}
M = re.M
_JS_SYMS = [
    (re.compile(r'^[ \t]*(?:export[ \t]+)?(?:default[ \t]+)?(?:async[ \t]+)?function\*?[ \t]*(?P<name>[\w$]+)', M), 'func'),
    (re.compile(r'^[ \t]*(?:export[ \t]+)?(?:default[ \t]+)?(?:abstract[ \t]+)?class[ \t]+(?P<name>[\w$]+)', M), 'class'),
    (re.compile(r'^(?:export[ \t]+)?(?:const|let|var)[ \t]+(?P<name>[\w$]+)[ \t]*(?::[^=\n]+)?=[ \t]*(?:async[ \t]+)?'
                r'(?:function|\([^)\n]*\)[ \t]*(?::[^=\n]+)?=>|[\w$]+[ \t]*=>)', M), 'func'),
    (re.compile(r'^(?:export[ \t]+)?const[ \t]+(?P<name>[A-Z][A-Z0-9_]+)[ \t]*(?::[^=\n]+)?=', M), 'const'),
    (re.compile(r'^(?:export[ \t]+)?(?:declare[ \t]+)?(?:interface|type|enum)[ \t]+(?P<name>[A-Za-z_$][\w$]*)', M), 'class'),
    (re.compile(r'^[ \t]+(?:(?:public|private|protected|static|async|get|set|readonly|override)[ \t]+)*'
                r'(?P<name>[A-Za-z_$][\w$]*)[ \t]*\([^)\n]*\)[ \t]*(?::[^{\n]+)?\{', M), 'method'),
]
_JS_IMPS = [
    re.compile(r'(?:^|[\s;])(?:import|export)\s[^\'";]*?\sfrom\s*[\'"]([^\'"\n]+)[\'"]'),
    re.compile(r'(?:^|[\s;])import\s*[\'"]([^\'"\n]+)[\'"]'),
    re.compile(r'\brequire\(\s*[\'"]([^\'"\n]+)[\'"]\s*\)'),
    re.compile(r'\bimport\(\s*[\'"]([^\'"\n]+)[\'"]\s*\)'),
]
_JAVA_METHOD = (re.compile(r'^[ \t]+(?:(?:public|private|protected|internal|static|final|abstract|synchronized|override|'
                           r'virtual|async|sealed|native|extern|unsafe|new)[ \t]+)+[\w<>\[\],.?]+(?:[ \t]*<[^>\n]*>)?[ \t]+'
                           r'(?P<name>\w+)[ \t]*(?:<[^>\n]*>)?\(', M), 'method')
_C_FUNC = (re.compile(r'^(?:[\w:*&<>,~]+[ \t*&]+)+(?P<name>[A-Za-z_~][\w:~]*)[ \t]*\([^;{}\n]*\)[ \t]*'
                      r'(?:const[ \t]*)?(?:noexcept[ \t]*)?(?:\{|$)', M), 'func')
LANG_RULES = {
    'js': (_JS_SYMS, _JS_IMPS),
    'ts': (_JS_SYMS, _JS_IMPS),
    'ps1': ([(re.compile(r'^[ \t]*function[ \t]+(?P<name>[\w-]+)', M | re.I), 'func'),
             (re.compile(r'^[ \t]*class[ \t]+(?P<name>\w+)', M | re.I), 'class')],
            [re.compile(r'^[ \t]*Import-Module[ \t]+[\'"]?([^\s\'"]+)', M | re.I),
             re.compile(r'^[ \t]*\.[ \t]+[\'"]?([^\s\'"]+\.ps1)', M | re.I),
             re.compile(r'^[ \t]*using[ \t]+module[ \t]+[\'"]?([^\s\'"]+)', M | re.I)]),
    'sh': ([(re.compile(r'^[ \t]*(?:function[ \t]+)?(?P<name>[\w-]+)[ \t]*\(\)[ \t]*\{?', M), 'func'),
            (re.compile(r'^[ \t]*function[ \t]+(?P<name>[\w-]+)', M), 'func')],
           [re.compile(r'^[ \t]*(?:source|\.)[ \t]+[\'"]?([^\s\'";]+)', M)]),
    'kt': ([(re.compile(r'^[ \t]*(?:[\w]+[ \t]+)*fun[ \t]+(?:<[^>\n]*>[ \t]*)?(?:[\w.]+\.)?(?P<name>\w+)', M), 'func'),
            (re.compile(r'^[ \t]*(?:[\w]+[ \t]+)*(?:class|object|interface)[ \t]+(?P<name>\w+)', M), 'class'),
            (re.compile(r'^[ \t]*(?:private[ \t]+|internal[ \t]+)?const[ \t]+val[ \t]+(?P<name>\w+)', M), 'const')],
           [re.compile(r'^[ \t]*import[ \t]+([\w.*]+)', M)]),
    'java': ([(re.compile(r'^[ \t]*(?:[\w]+[ \t]+)*(?:class|interface|enum|record)[ \t]+(?P<name>\w+)', M), 'class'),
              _JAVA_METHOD,
              (re.compile(r'^[ \t]+(?:(?:public|private|protected)[ \t]+)?static[ \t]+final[ \t]+[\w<>\[\]]+[ \t]+(?P<name>[A-Z][A-Z0-9_]*)', M), 'const')],
             [re.compile(r'^[ \t]*import[ \t]+(?:static[ \t]+)?([\w.*]+)', M)]),
    'go': ([(re.compile(r'^func[ \t]+\([^)]*\)[ \t]*(?P<name>\w+)', M), 'method'),
            (re.compile(r'^func[ \t]+(?P<name>\w+)', M), 'func'),
            (re.compile(r'^type[ \t]+(?P<name>\w+)[ \t]+(?:struct|interface)', M), 'class'),
            (re.compile(r'^const[ \t]+(?P<name>\w+)', M), 'const')],
           [re.compile(r'^import[ \t]+(?:\w+[ \t]+)?"([^"]+)"', M)]),
    'rs': ([(re.compile(r'^[ \t]*(?:pub(?:\([^)]*\))?[ \t]+)?(?:async[ \t]+)?(?:unsafe[ \t]+)?fn[ \t]+(?P<name>\w+)', M), 'func'),
            (re.compile(r'^[ \t]*(?:pub(?:\([^)]*\))?[ \t]+)?(?:struct|enum|trait|union)[ \t]+(?P<name>\w+)', M), 'class'),
            (re.compile(r'^[ \t]*(?:pub(?:\([^)]*\))?[ \t]+)?(?:const|static)[ \t]+(?P<name>[A-Z][A-Z0-9_]*)', M), 'const')],
           [re.compile(r'^[ \t]*(?:pub[ \t]+)?use[ \t]+([^;]+);', M),
            re.compile(r'^[ \t]*(?:pub[ \t]+)?mod[ \t]+(\w+)[ \t]*;', M)]),
    'c': ([_C_FUNC,
           (re.compile(r'^[ \t]*(?:typedef[ \t]+)?(?:struct|union|enum)[ \t]+(?P<name>\w+)[ \t]*\{?[ \t]*$', M), 'class'),
           (re.compile(r'^[ \t]*#[ \t]*define[ \t]+(?P<name>[A-Z][A-Z0-9_]*)\b', M), 'const')],
          [re.compile(r'^[ \t]*#[ \t]*include[ \t]*["<]([^">\n]+)[">]', M)]),
    'cpp': ([_C_FUNC,
             (re.compile(r'^[ \t]*(?:template[ \t]*<[^>\n]*>[ \t]*)?(?:class|struct|union|enum(?:[ \t]+class)?)[ \t]+(?P<name>\w+)[^;\n]*$', M), 'class'),
             (re.compile(r'^[ \t]*#[ \t]*define[ \t]+(?P<name>[A-Z][A-Z0-9_]*)\b', M), 'const')],
            [re.compile(r'^[ \t]*#[ \t]*include[ \t]*["<]([^">\n]+)[">]', M)]),
    'cs': ([(re.compile(r'^[ \t]*(?:[\w]+[ \t]+)*(?:class|interface|struct|enum|record)[ \t]+(?P<name>\w+)', M), 'class'),
            _JAVA_METHOD,
            (re.compile(r'^[ \t]+(?:(?:public|private|protected|internal)[ \t]+)?const[ \t]+\w+[ \t]+(?P<name>\w+)', M), 'const')],
           [re.compile(r'^[ \t]*using[ \t]+(?:static[ \t]+)?([\w.]+)[ \t]*;', M)]),
    'lua': ([(re.compile(r'^[ \t]*(?:local[ \t]+)?function[ \t]+(?P<name>[\w.:]+)', M), 'func'),
             (re.compile(r'^[ \t]*(?:local[ \t]+)?(?P<name>[\w.]+)[ \t]*=[ \t]*function\b', M), 'func')],
            [re.compile(r'\brequire[ \t]*\(?[ \t]*[\'"]([^\'"\n]+)[\'"]')]),
    'rb': ([(re.compile(r'^[ \t]*def[ \t]+(?:self\.)?(?P<name>[\w?!=]+)', M), 'func'),
            (re.compile(r'^[ \t]*(?:class|module)[ \t]+(?P<name>[\w:]+)', M), 'class'),
            (re.compile(r'^[ \t]*(?P<name>[A-Z][A-Z0-9_]+)[ \t]*=', M), 'const')],
           [re.compile(r'\b(require_relative|require|load)[ \t]*\(?[ \t]*[\'"]([^\'"\n]+)[\'"]')]),
    'php': ([(re.compile(r'^[ \t]*(?:(?:public|private|protected|static|abstract|final)[ \t]+)*function[ \t]+&?(?P<name>\w+)', M), 'func'),
             (re.compile(r'^[ \t]*(?:abstract[ \t]+|final[ \t]+)?(?:class|interface|trait|enum)[ \t]+(?P<name>\w+)', M), 'class'),
             (re.compile(r'^[ \t]*(?:const|define\([ \t]*[\'"])[ \t]*(?P<name>[A-Z][A-Z0-9_]*)', M), 'const')],
            [re.compile(r'\b(?:require|include)(?:_once)?[ \t]*\(?[ \t]*[\'"]([^\'"\n]+)[\'"]'),
             re.compile(r'^[ \t]*use[ \t]+([\w\\]+)', M)]),
}
INDENT_METHOD_LANGS = {'kt', 'rb', 'php'}     # 这些语言里缩进的函数定义算 method
_GO_BLOCK = re.compile(r'^import[ \t]*\(([^)]*)\)', M)
_COMMENT_HEAD = re.compile(r'^\s*(?://+|#+|--+|/\*+|\*+|<#|;+|\'\'\'|"""|\(\*)\s?(.*?)\s*(?:\*/|#>|\*\))?\s*$')


def first_line(text):
    for line in (text or '').splitlines():
        line = line.strip()
        if line:
            return line[:120]
    return ''


def head_comment(text):
    """文件头注释的第一行有内容的文字。"""
    for i, line in enumerate(text.splitlines()[:40]):
        s = line.strip()
        if not s or (i == 0 and s.startswith('#!')) or re.match(r'^#.*coding[:=]', s):
            continue
        if s in ('"use strict";', "'use strict';", '<?php', '/*', '/**', '<#', '"""', "'''", '--[[', '#'):
            continue
        m = _COMMENT_HEAD.match(s)
        if not m or not re.match(r'^\s*(?://|#|--|/\*|\*|<#|;|\'\'\'|"""|\(\*)', s):
            return ''
        body = m.group(1).strip().strip('-=*#/ ')
        if body and not re.match(r'^(?:-\*-|@ts-|eslint|prettier|jshint|SPDX|Copyright|\(c\)|license|permission is hereby)', body, re.I):
            return body[:120]
    return ''


# ---------------------------------------------------------------- 解析

def parse_python(text):
    tree = ast.parse(text)
    syms, imports = [], []
    summary = first_line(ast.get_docstring(tree) or '') or head_comment(text)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            syms.append({'name': node.name, 'kind': 'func', 'line': node.lineno})
        elif isinstance(node, ast.ClassDef):
            syms.append({'name': node.name, 'kind': 'class', 'line': node.lineno})
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    syms.append({'name': f'{node.name}.{sub.name}', 'kind': 'method', 'line': sub.lineno})
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name) and re.match(r'^_?[A-Z][A-Z0-9_]*$', t.id):
                    syms.append({'name': t.id, 'kind': 'const', 'line': node.lineno})
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = '.' * node.level + (node.module or '')
            imports.append(base)
            # from pkg import sub 可能是子模块：记 base + 名字，解析时两种都试
            for a in node.names:
                if a.name != '*':
                    imports.append(f'{base}{"" if base.endswith(".") else "."}{a.name}' if base else a.name)
    return summary, syms, imports


def parse_regex(lang, text):
    sym_rules, imp_rules = LANG_RULES[lang]
    starts = [0] + [m.end() for m in re.finditer('\n', text)]
    seen, syms = set(), []
    for rx, kind in sym_rules:
        for m in rx.finditer(text):
            name = m.group('name')
            if not name or name in KEYWORDS:
                continue
            line = bisect.bisect_right(starts, m.start())
            k = kind
            if kind == 'func' and lang in INDENT_METHOD_LANGS and m.group(0)[:1] in (' ', '\t'):
                k = 'method'
            if (name, line) in seen:
                continue
            seen.add((name, line))
            syms.append({'name': name, 'kind': k, 'line': line})
    syms.sort(key=lambda s: s['line'])
    imports = []
    for rx in imp_rules:
        for m in rx.finditer(text):
            if lang == 'rb':
                imports.append(('./' if m.group(1) == 'require_relative' and not m.group(2).startswith('.') else '') + m.group(2))
            else:
                imports.append(m.group(1).strip())
    if lang == 'go':
        for m in _GO_BLOCK.finditer(text):
            imports.extend(re.findall(r'"([^"]+)"', m.group(1)))
    return head_comment(text), syms, list(dict.fromkeys(i for i in imports if i))


class Resolver:
    """把 import 尽力解析成本项目内文件的相对路径。known：所有被索引文件的相对路径集合。"""

    def __init__(self, known, code_roots_rel):
        self.known = set(known)
        self.lower = {k.lower(): k for k in known}
        self.bases = [r for r in dict.fromkeys(['.'] + list(code_roots_rel))]

    def hit(self, rel):
        rel = posix(os.path.normpath(rel))
        if rel.startswith('../'):
            return None
        if rel in self.known:
            return rel
        return self.lower.get(rel.lower())

    def py(self, src, mod):
        src_dir = posix(os.path.dirname(src)) or '.'
        level = len(mod) - len(mod.lstrip('.'))
        name = mod[level:]
        parts = [p for p in name.split('.') if p]
        if level:
            base = src_dir
            for _ in range(level - 1):
                base = posix(os.path.dirname(base)) or '.'
            bases = [base]
        else:
            bases = [src_dir] + self.bases
        for b in bases:
            stem = '/'.join([b] + parts) if parts else b
            for cand in ([stem + '.py', stem + '/__init__.py'] if parts else [stem + '/__init__.py']):
                r = self.hit(cand)
                if r and r != src:
                    return r
        return None

    def path_like(self, src, spec, exts, relative_only=False):
        src_dir = posix(os.path.dirname(src)) or '.'
        spec = spec.replace('$PSScriptRoot', '.').replace('${PSScriptRoot}', '.').replace('\\', '/')
        is_rel = spec.startswith('./') or spec.startswith('../')
        if relative_only and not is_rel:
            return None
        bases = [src_dir] if is_rel else [src_dir] + self.bases
        for b in bases:
            stem = f'{b}/{spec}'
            cands = [stem] + [stem + e for e in exts] + [f'{stem}/index{e}' for e in exts]
            for c in cands:
                r = self.hit(c)
                if r and r != src:
                    return r
        return None

    def deps(self, src, lang, imports):
        out = []
        for imp in imports:
            r = None
            if lang == 'py':
                r = self.py(src, imp)
            elif lang in ('js', 'ts'):
                r = self.path_like(src, imp, JS_EXTS, relative_only=True)
            elif lang in ('c', 'cpp'):
                r = self.path_like(src, imp, [])
            elif lang == 'lua':
                r = self.path_like(src, imp.replace('.', '/'), ['.lua', '/init.lua'])
            elif lang == 'rb':
                r = self.path_like(src, imp, ['.rb'])
            elif lang == 'php':
                r = self.path_like(src, imp, ['.php']) if ('/' in imp or imp.endswith('.php')) else None
            elif lang in ('ps1', 'sh'):
                r = self.path_like(src, imp, ['.ps1', '.psm1'] if lang == 'ps1' else ['.sh'])
            elif lang == 'rs' and re.match(r'^\w+$', imp):
                r = self.path_like(src, imp, ['.rs', '/mod.rs'])
            if r and r not in out:
                out.append(r)
        return out


def parse_file(lang, text):
    """返回 (summary, symbols, imports, diag)；Python 语法错时退回正则。"""
    if lang == 'py':
        try:
            s, syms, imps = parse_python(text)
            return s, syms, imps, None
        except (SyntaxError, ValueError, RecursionError) as e:
            syms = [{'name': m.group(2), 'kind': 'class' if m.group(1) == 'class' else ('method' if m.group(0)[:1].isspace() else 'func'),
                     'line': text.count('\n', 0, m.start()) + 1}
                    for m in re.finditer(r'^[ \t]*(?:async[ \t]+)?(def|class)[ \t]+(\w+)', text, M)]
            imps = re.findall(r'^[ \t]*(?:from[ \t]+([\w.]+)[ \t]+import|import[ \t]+([\w.]+))', text, M)
            return head_comment(text), syms, [a or b for a, b in imps], f'语法错误，改用正则：{type(e).__name__} {getattr(e, "lineno", "")}'
    s, syms, imps = parse_regex(lang, text)
    return s, syms, imps, None


# ---------------------------------------------------------------- 扫描

def index_path(root):
    return Path(root) / INDEX_REL


def iter_files(root, cfg, guard_cfg, diags):
    """遍历 code_roots，产出 (abs_path, rel_posix, stat)。不进 exclude、禁区、符号链接/联接点。"""
    root = Path(root).resolve()
    guard = Guard(root, guard_cfg)
    exc = Excluder(list(cfg.get('code_exclude') or []) + ['knowledge/generated'])
    seen_dirs = set()
    for r in cfg.get('code_roots') or ['.']:
        start = norm_path(r)
        start = start if start.is_absolute() else root / start
        start = Path(os.path.abspath(start))
        if not start.is_dir() or guard.denied(start, True):
            if not start.is_dir():
                diags.append(f'代码根不存在：{r}')
            continue
        stack = [start]
        while stack:
            d = stack.pop()
            key = os.path.normcase(str(d))
            if key in seen_dirs:
                continue
            seen_dirs.add(key)
            try:
                entries = sorted(os.scandir(d), key=lambda e: e.name)
            except OSError as e:
                diags.append(f'读不了目录 {guard.rel(d)}：{type(e).__name__}')
                continue
            subdirs = []
            for e in entries:
                p = Path(e.path)
                rel = guard.rel(p)
                if is_link_entry(e):
                    continue
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if exc.excluded(rel) or guard.denied(p, is_dir):
                    continue
                if is_dir:
                    subdirs.append(p)
                elif e.is_file(follow_symlinks=False):
                    try:
                        yield p, rel, e.stat(follow_symlinks=False)
                    except OSError:
                        continue
            stack.extend(reversed(subdirs))


def scan(root, throttle=None):
    """扫描 root，增量更新 code-index.json，返回索引 dict。throttle() 每约 200 个文件调一次，返回真值则提前停。"""
    t0 = time.monotonic()
    root = Path(root).resolve()
    local = Path(__file__).resolve().parents[2]
    if root != local and (local / 'project.json').is_file() and scan_config(local)[1].get('authorized_snapshot') is True:
        raise ValueError('授权快照工具不允许切换目录重扫。请用 configure.py 在全新同级目录重新计划并确认配置。')
    _, cfg, guard_cfg = scan_config(root)
    if cfg.get('authorized_snapshot') is True:
        raise ValueError('不能用协作工程覆盖原项目的授权快照。请用 configure.py 在全新同级目录重新计划并确认配置。')
    old = read_json(index_path(root), {}) or {}
    old_files = old.get('files') if old.get('schema_version') == SCHEMA_VERSION else None
    old_files = old_files if isinstance(old_files, dict) else {}
    diags = []
    files = {}
    seen_total = rescanned = 0
    stopped = False
    for i, (p, rel, st) in enumerate(iter_files(root, cfg, guard_cfg, diags)):
        if throttle and i and i % THROTTLE_EVERY == 0 and throttle():
            stopped = True
            diags.append(f'提前停止：已处理 {i} 个文件，未处理的保留旧记录')
            break
        seen_total += 1
        if seen_total > MAX_FILES:
            diags.append(f'文件数超过上限 {MAX_FILES}，其余未扫')
            stopped = True
            break
        lang = LANG_BY_EXT.get(p.suffix.lower())
        if not lang:
            continue
        if st.st_size > MAX_FILE_BYTES:
            diags.append(f'跳过超大文件（>{MAX_FILE_BYTES // 1024} KB）：{rel}')
            continue
        prev = old_files.get(rel)
        if prev and prev.get('mtime') == st.st_mtime and prev.get('bytes') == st.st_size:
            files[rel] = prev
            continue
        try:
            data = p.read_bytes()
        except OSError as e:
            diags.append(f'读不了 {rel}：{type(e).__name__}')
            continue
        text = data.decode('utf-8-sig', errors='replace')
        rescanned += 1
        summary, syms, imps, diag = parse_file(lang, text)
        if diag:
            diags.append(f'{rel}: {diag}')
        if len(syms) > MAX_SYMBOLS:
            diags.append(f'{rel}: 符号 {len(syms)} 个，只留前 {MAX_SYMBOLS}')
            syms = syms[:MAX_SYMBOLS]
        files[rel] = {
            'lang': lang, 'bytes': st.st_size,
            'lines': text.count('\n') + (1 if text and not text.endswith('\n') else 0),
            'mtime': st.st_mtime, 'sha1': hashlib.sha1(data).hexdigest(),
            'summary': summary[:120], 'symbols': syms, 'imports': list(dict.fromkeys(imps)), 'deps': [],
        }
    if stopped:
        for rel, rec in old_files.items():
            files.setdefault(rel, rec)   # 没走到的文件保留旧记录，不当作删除
    removed = sum(1 for rel in old_files if rel not in files)
    # deps 每次全量重算（新增/删除文件会影响别的文件能否解析），只是内存里的字符串匹配，很快。
    roots_rel = []
    for r in cfg.get('code_roots') or ['.']:
        q = norm_path(r)
        q = q if q.is_absolute() else root / q
        try:
            rr = posix(os.path.relpath(os.path.abspath(q), root))
        except ValueError:          # 不同盘符
            continue
        if not rr.startswith('..'):
            roots_rel.append(rr)
    res = Resolver(files.keys(), roots_rel)
    for rel, rec in files.items():
        deps = res.deps(rel, rec['lang'], rec.get('imports') or [])
        if deps != rec.get('deps'):
            files[rel] = {**rec, 'deps': deps}
    if len(diags) > MAX_DIAGNOSTICS:
        diags = diags[:MAX_DIAGNOSTICS] + [f'……另有 {len(diags) - MAX_DIAGNOSTICS} 条诊断省略']
    index = {
        'schema_version': SCHEMA_VERSION, 'generated_at': now_iso(), 'root': posix(root),
        'files': dict(sorted(files.items())), 'diagnostics': diags,
        'stats': {'files': seen_total, 'parsed': len(files), 'symbols': sum(len(r['symbols']) for r in files.values()),
                  'rescanned': rescanned, 'removed': removed, 'seconds': round(time.monotonic() - t0, 3)},
    }
    atomic_write_json(index_path(root), index)
    return index


# ---------------------------------------------------------------- 查询

def load_index(root):
    data = read_json(index_path(root))
    if not isinstance(data, dict) or not isinstance(data.get('files'), dict):
        return None
    return data


def reverse_deps(files):
    rev = {}
    for rel, rec in files.items():
        for d in rec.get('deps') or []:
            rev.setdefault(d, []).append(rel)
    return rev


def query(index, word, limit=8):
    w = word.lower()
    hits = []   # (rank, path, line, kind, name, summary)
    for rel, rec in index['files'].items():
        base = rel.rsplit('/', 1)[-1].lower()
        summ = rec.get('summary') or ''
        if w in rel.lower() or w in summ.lower():
            rank = 0 if base.rsplit('.', 1)[0] == w else (1 if w in base else 3)
            hits.append((rank, rel, 1, 'file', rel.rsplit('/', 1)[-1], summ))
        for s in rec.get('symbols') or []:
            n = s['name'].lower()
            short = n.rsplit('.', 1)[-1]
            if w in n:
                rank = 0 if short == w or n == w else (1 if short.startswith(w) else 2)
                hits.append((rank, rel, s['line'], s['kind'], s['name'], None))
    hits.sort(key=lambda h: (h[0], h[1], h[2]))
    return [{'path': h[1], 'line': h[2], 'kind': h[3], 'name': h[4], **({'summary': h[5]} if h[5] is not None else {})}
            for h in hits[:limit]]


def repo_map(index, budget=4000, prefix=None):
    files = index['files']
    pre = posix(prefix).strip('/') if prefix else ''
    rev = reverse_deps(files)
    cand = [r for r in files if not pre or r == pre or r.startswith(pre + '/')]
    score = {r: (len(rev.get(r, [])), len(files[r].get('symbols') or [])) for r in cand}
    order = sorted(cand, key=lambda r: (-score[r][0], -score[r][1], r))

    def line_for(r):
        rec = files[r]
        top = [s['name'] for s in rec.get('symbols') or [] if s['kind'] in ('class', 'func')][:5]
        if not top:
            top = [s['name'] for s in rec.get('symbols') or []][:5]
        parts = ['  ' + r.rsplit('/', 1)[-1]]
        if rev.get(r):
            parts.append(f'[←{len(rev[r])}]')
        if rec.get('summary'):
            parts.append('— ' + rec['summary'][:80])
        if top:
            parts.append('| ' + ', '.join(top))
        return ' '.join(parts)

    def dir_of(r):
        return r.rsplit('/', 1)[0] + '/' if '/' in r else './'

    chosen, dirs, used = [], set(), 0
    tail_reserve = 40
    for r in order:
        ln = line_for(r)
        cost = len(ln) + 1 + (0 if dir_of(r) in dirs else len(dir_of(r)) + 1)
        if used + cost > budget - tail_reserve:
            continue
        chosen.append(r)
        dirs.add(dir_of(r))
        used += cost
    out = []
    for d in sorted(dirs):
        out.append(d)
        for r in sorted(x for x in chosen if dir_of(x) == d):
            out.append(line_for(r))
    left = len(cand) - len(chosen)
    if left:
        out.append(f'（另有 {left} 个文件未列出）')
    text = '\n'.join(out)
    if len(text) > budget:          # 预算极小时兜底截断
        text = text[:max(0, budget)]
    return text


def file_info(index, rel):
    files = index['files']
    rel = posix(rel).strip('/')
    if rel.startswith('./'):
        rel = rel[2:]
    rec = files.get(rel) or next((files[k] for k in files if k.lower() == rel.lower()), None)
    if rec is None:
        return None
    rel = next(k for k in files if files[k] is rec)
    return {'path': rel, 'lang': rec['lang'], 'lines': rec['lines'], 'summary': rec.get('summary', ''),
            'symbols': rec.get('symbols') or [], 'deps': rec.get('deps') or [],
            'dependents': sorted(reverse_deps(files).get(rel, [])), 'imports': rec.get('imports') or []}


# ---------------------------------------------------------------- 命令行

def main(argv=None):
    ap = argparse.ArgumentParser(description='轻量代码索引')
    ap.add_argument('--root')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--query')
    ap.add_argument('--limit', type=int, default=8)
    ap.add_argument('--map', action='store_true')
    ap.add_argument('--budget-chars', type=int, default=4000)
    ap.add_argument('--path')
    ap.add_argument('--file')
    a = ap.parse_args(argv)
    utf8_stdout()
    root = norm_path(a.root).resolve() if a.root else find_root()
    if not a.query and not a.map and not a.file:
        idx = scan(root)
        print(json.dumps({**idx['stats'], 'diagnostics': len(idx['diagnostics'])}, ensure_ascii=False))
        return 0
    idx = load_index(root)
    if idx is None:
        if scan_config(root)[1].get('authorized_snapshot') is True:
            print('没有已授权代码快照。请用 configure.py 另选全新同级目录，列出代码来源，重新计划并确认。', file=sys.stderr)
            return 1
        print('还没有代码索引，先运行 code_scan.py 扫描一次', file=sys.stderr)
        return 1
    if a.query:
        hits = query(idx, a.query, a.limit)
        if a.json:
            print(json.dumps(hits, ensure_ascii=False))
        elif not hits:
            print('没有匹配')
        for h in [] if a.json else hits:
            line = f"{h['path']}:{h['line']} {h['kind']} {h['name']}"
            if h['kind'] == 'file' and h.get('summary'):
                line += f" — {h['summary']}"
            print(line)
        return 0
    if a.map:
        text = repo_map(idx, a.budget_chars, a.path)
        print(json.dumps({'map': text}, ensure_ascii=False) if a.json else text)
        return 0
    info = file_info(idx, a.file)
    if info is None:
        print(f'索引里没有这个文件：{a.file}', file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(info, ensure_ascii=False))
        return 0
    print(f"{info['path']} ({info['lang']}, {info['lines']} 行){' — ' + info['summary'] if info['summary'] else ''}")
    for s in info['symbols']:
        print(f"  {s['line']} {s['kind']} {s['name']}")
    print('依赖：' + (', '.join(info['deps']) or '无'))
    print('被依赖：' + (', '.join(info['dependents']) or '无'))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f'code_scan 出错：{type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(2)
