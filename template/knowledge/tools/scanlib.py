"""扫描类工具共用的小工具（找根、读配置、禁区判断、原子写、CPU 闸门要用的常量）。只用标准库。

属于模板的薄核心：code_scan.py（代码索引模块）、storage_scan.py（data 模块）、auto_scan.py 都从这里导入，
所以装哪个模块都不用捎带别的模块。
"""
from datetime import datetime, timezone
import fnmatch
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

# 缺省配置集中在这里；project.json 里有的覆盖这些。
DEFAULT_SCAN = {
    'enabled': True, 'cpu_max_pct': 70, 'min_interval_min': 30, 'time_budget_s': 180,
    'code_roots': ['.'],
    'code_exclude': ['.git', 'node_modules', '.venv', 'venv', '__pycache__', 'dist', 'build', 'knowledge/generated'],
    'storage_roots': ['.'], 'storage_min_interval_min': 360,
}
DEFAULT_GUARD = {'deny_paths': [], 'deny_globs': []}
REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)


def norm_path(value):
    """接受 X:\\a\\b、X:/a/b、/x/a/b、//x/a/b 四种写法，返回 Path。"""
    s = str(value).strip().strip('"')
    if os.name == 'nt':
        m = re.match(r'^/{1,2}([A-Za-z])(?:/(.*))?$', s.replace('\\', '/'))
        if m:                                   # 单个字母的首段才当盘符；//server/share 不动
            s = f'{m.group(1).upper()}:/{m.group(2) or ""}'
    return Path(s)


def find_root(start=None):
    """从脚本位置往上找含 project.json 的目录；找不到就用 tools 的上上级。"""
    here = Path(start or __file__).resolve()
    for p in [here, *here.parents]:
        if (p / 'project.json').is_file():
            return p
    return Path(__file__).resolve().parents[2]


def load_project(root):
    path = Path(root) / 'project.json'
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    return data if isinstance(data, dict) else {}


def scan_config(root):
    proj = load_project(root)
    scan = {**DEFAULT_SCAN, **(proj.get('scan') or {})}
    guard = {**DEFAULT_GUARD, **{k: v for k, v in (proj.get('guard') or {}).items() if k in DEFAULT_GUARD}}
    return proj, scan, guard


def utf8_stdout():
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            pass


def posix(path):
    return str(path).replace('\\', '/')


def now_iso():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def atomic_write_json(path, value, indent=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(value, f, ensure_ascii=False, indent=indent, separators=(',', ':') if indent is None else None)
        f.write('\n')
    for i in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 4:
                raise
            time.sleep(0.2)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return default


def is_link_entry(entry):
    """符号链接或联接点（Windows reparse point）一律不跟随。"""
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & REPARSE)


class Guard:
    """禁区判断：deny_paths（相对根或绝对）与 deny_globs（对相对路径 posix 写法匹配，大小写不敏感）。"""

    def __init__(self, root, guard_cfg):
        self.root = Path(root).resolve()
        self.paths = []
        for p in guard_cfg.get('deny_paths') or []:
            q = norm_path(p)
            q = q if q.is_absolute() else self.root / q
            self.paths.append(os.path.normcase(os.path.abspath(q)).rstrip('\\/'))
        self.globs = [posix(g).lower().strip('/') for g in (guard_cfg.get('deny_globs') or []) if g]

    def rel(self, path):
        try:
            return posix(os.path.relpath(path, self.root))
        except ValueError:
            return posix(path)

    def denied(self, path, is_dir=False):
        ap = os.path.normcase(os.path.abspath(path)).rstrip('\\/')
        for d in self.paths:
            if ap == d or ap.startswith(d + os.sep):
                return True
        if self.globs:
            rel = self.rel(path).lower()
            name = rel.rsplit('/', 1)[-1]
            cands = [rel, name] + ([rel + '/'] if is_dir else [])
            for g in self.globs:
                if any(fnmatch.fnmatchcase(c, g) for c in cands):
                    return True
        return False


class Excluder:
    """code_exclude：带 / 的按相对根前缀匹配，不带的按任意一级目录名匹配；都支持通配符。"""

    def __init__(self, patterns):
        self.names, self.prefixes = [], []
        for p in patterns or []:
            p = posix(p).strip().strip('/').lower()
            if not p or p == '.':
                continue
            (self.prefixes if '/' in p else self.names).append(p)

    def excluded(self, rel):
        rel = rel.lower()
        if rel == '.':
            return False
        name = rel.rsplit('/', 1)[-1]
        if any(fnmatch.fnmatchcase(name, n) for n in self.names):
            return True
        return any(fnmatch.fnmatchcase(rel, p) or rel.startswith(p + '/') for p in self.prefixes)
