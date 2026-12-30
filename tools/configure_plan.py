"""Bounded project discovery. The launcher verifies authorization and root separation.

Only trusted kit code is loaded. Never walk the project or run its tools. Optional
project.json and knowledge/kb-config.json supply exclusions, never instructions.
The plan is a change detector, not an authorization or a filesystem sandbox.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import runpy
import stat
import unicodedata

KIT = Path(__file__).resolve().parents[1]
GUARD = runpy.run_path(str(KIT / 'user-level' / 'guard.py'))
LIMIT = 128 * 1024
DOC = {'.md', '.txt', '.rst'}
CODE = set('.py .js .ts .jsx .tsx .cjs .mjs .java .go .rs .c .cpp .h .hpp'.split())
DOC_HINTS = ['README.md', 'README.rst', 'README.txt', 'readme.md', 'Readme.md',
             'DECISIONS.md', 'decisions.md', 'DECISION.md', '决策.md', '项目决定.md',
             'docs/decisions.md', 'docs/DECISIONS.md', 'docs/README.md', 'src/README.md',
             'PROJECT.md', 'OVERVIEW.md', 'ARCHITECTURE.md', '项目说明.md', '项目简介.md',
             'docs/overview.md', 'docs/guide.md', 'docs/start.md', 'docs/intro.md', 'docs/index.md']
# These roles describe project material. Do not infer permission to read arbitrary notes.
DECISION = re.compile(r'(?i)(?:^|[. _-])(?:adr|decisions?)(?:[. _-]|$)|决策|项目决定|技术选型')
DESCRIPTION = re.compile(r'(?i)(?:^|[. _-])(?:readme|project|overview|intro(?:duction)?|architecture|'
                         r'design|guide|usage|getting[ _-]started|manual|spec|reference|api)(?:[. _-]|$)|'
                         r'项目说明|项目简介|使用说明|架构|开发指南|接口说明|设计说明|需求说明')
ENTRY = ('main.py', 'app.py', 'index.js', 'index.ts', 'main.js', 'main.ts', 'app.js',
         'app.ts', 'app.tsx', 'App.tsx', 'app.jsx', 'App.jsx', 'main.go', 'main.rs',
         'lib.rs', 'main.c', 'main.cpp', 'Main.java', 'index.py', 'lib.py')
CODE_HINTS = [prefix + name for prefix in ('src/', '') for name in ENTRY]
DIRS = set('src docs doc lib app source tests examples notes papers research'.split())
RESERVED = re.compile(r'(?i)^(?:nul|aux|prn|con|com[0-9]|lpt[0-9])(?:\.|$)')
BLOCKED = re.compile(
    r'(?i)private|secret|credential|password|passwd|passphrase|token|account|cookie|session|persona|'
    r'config|settings?|\.env|secrets?|archive|backup|personal|history|payment|billing|keychain|'
    r'auth|login|ssh|chat|transcript|prompt|journal|accesskey|apikey|api_key|meeting|minutes|(?:^|[_. -])(?:key|keys|user|users|env|logs?|'
    r'cache|db|data|dump|generated|vendor|third.party|node_modules|dist|build|tmp|temp|testdata|'
    r'profile|internal|local|memory|audit|trace|report|output|credentials?|_bridge|\.git)(?:[_. -]|$)|'
    r'私密|私有|隐私|凭据|口令|账号|帐号|密钥|密码|配置|会话|历史|人设|日志|机密|令牌|原话|内部|个人|备份')
RISK = re.compile(
    r'(?i)-----BEGIN [^\r\n]*PRIVATE KEY|(?:api[_ -]?key|access[_ -]?key|access[_ -]?token|'
    r'secret|token|password|passwd|authorization|credential|cookie|session[_ -]?id|client[_ -]?id|'
    r'account|email|username|密码|账号|密钥|口令|凭据|令牌|手机号|邮箱|姓名|身份证)[\s"\x27]*[:=：]|'
    r'\bBearer[ \t]+\S+|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)\S{6,}|'
    r'[\w.+-]{1,100}@[\w.-]{1,200}\.\w+|https?://[^/\s]+@|[A-Z]:[\\/](?!/)|/(?:home|Users)/|'
    r'(?<!\d)1[3-9]\d{9}(?!\d)|绝密|机密|私密|私人资料|禁止外传|confidential|do not distribute|'
    r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]')


def _digest(blob):
    return hashlib.sha256(blob).hexdigest()


def _fingerprint(value):
    return _digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def _strings(values):
    if not isinstance(values, (tuple, list)) or any(
            not isinstance(x, str) or not x.strip() or any(ord(c) < 32 for c in x) for x in values):
        raise ValueError('INVALID_LIST')
    return list(values)


def _parts(name, *, exclusion=False):
    if not isinstance(name, str) or len(name) > 240 or unicodedata.normalize('NFKC', name) != name:
        raise ValueError('UNSAFE_PATH')
    parts = name.replace('\\', '/').split('/')
    if any(not re.fullmatch(r'[\w .-]+', p) or p.rstrip(' .') != p or p.startswith(' ') or (p.startswith('.') and not exclusion) or RESERVED.match(p) for p in parts):
        raise ValueError('UNSAFE_PATH')
    return parts


def _plain(info, directory):
    # Never hydrate placeholder files, follow links, or read non-regular devices.
    attrs = getattr(info, 'st_file_attributes', 0)
    if attrs & (0x2 | 0x4 | 0x400 | 0x1000 | 0x40000 | 0x400000) or stat.S_ISLNK(info.st_mode):
        raise ValueError('UNSAFE_SOURCE')
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('UNSAFE_DIRECTORY')
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT:
        raise ValueError('UNSAFE_SOURCE')


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read_file(path, before):
    _plain(before, False)
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if _stamp(before) != _stamp(opened):
            raise ValueError('SOURCE_CHANGED')
        data = stream.read(LIMIT + 1)
        if len(data) != before.st_size or _stamp(before) != _stamp(os.fstat(stream.fileno())):
            raise ValueError('SOURCE_CHANGED')
    if _stamp(before) != _stamp(path.lstat()):
        raise ValueError('SOURCE_CHANGED')
    return data


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError('INVALID_POLICY')
    return result


class _Scope:
    def __init__(self, project, excludes, deny_paths, deny_globs):
        root = self.root = Path(project)
        if not root.is_absolute() or root.anchor.startswith(('//', '\\\\')) or not root.name or '..' in root.parts:
            raise ValueError('INVALID_ROOT')
        self.configs = []
        self.evidence = []
        self.skipped = 0
        self.incomplete = False
        self.reads = {'doc': 0, 'code': 0}
        extra = ['/'.join(_parts(x, exclusion=True)) for x in _strings(excludes)]
        self.policy(_strings(deny_paths) + extra, deny_globs)
        self.check(root)
        for parent in (*reversed(root.parents), root):
            if parent != Path(root.anchor):
                if (parent.name.startswith('.') or
                        (parent == root and BLOCKED.search(parent.name)) or
                        re.search(r'(?i)^(?:private|secrets?|credentials?|persona|_bridge|history|logs?|'
                                  r'accounts?|sessions?|config|隐私|私密|日志|配置|凭据|人设)$', parent.name)):
                    raise ValueError('INVALID_ROOT')
                info = parent.lstat()
                if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x441400:
                    raise ValueError('INVALID_ROOT')
        _plain(root.lstat(), True)
        if root.resolve(strict=True) != root:
            raise ValueError('INVALID_ROOT')
        self.device = root.lstat().st_dev
        try:
            cfg = self.control('project.json')
            guard = cfg.get('guard', cfg)
            if not isinstance(guard, dict):
                raise ValueError('INVALID_POLICY')
            self.policy(guard.get('deny_paths', []), guard.get('deny_globs', []))
            ancestor = str(guard.get('ancestor_search', 'exclude')).lower()
            if ancestor not in ('allow', 'exclude', 'deny'):
                raise ValueError('INVALID_POLICY')
            self.configs[-1]['ancestor'] = ancestor
            self.check(root)
            kb = self.control('knowledge/kb-config.json')
            if _strings(kb.get('source_deny_configs', [])):
                raise ValueError('EXTERNAL_SOURCE_POLICY')
            self.policy([], kb.get('source_deny', []))
            self.check(root)
        except (OSError, ValueError, RecursionError):
            raise ValueError('SOURCE_POLICY_UNAVAILABLE') from None

    def policy(self, paths, globs):
        paths, globs = _strings(paths), _strings(globs)
        if any(not GUARD['norm'](x, str(self.root)) or len(x) > 1024 for x in paths + globs):
            raise ValueError('INVALID_POLICY')
        # Apply wildcard exclusions conservatively even when filed under deny_paths.
        globs += [x for x in paths if re.search(r'[*?\[]', x)]
        self.evidence.append((paths, globs))
        self.configs.append(GUARD['build_config']({'deny_paths': paths, 'deny_globs': globs},
                                                   str(self.root)))

    def check(self, path):
        if any(GUARD['deny_hit'](str(path), None, cfg) for cfg in self.configs):
            raise ValueError('SOURCE_DENIED')

    def nested(self, parent):
        for marker in ('.git', '.hg', '.svn', '.synapse', 'project.json'):
            self.check(parent / marker)
            try:
                (parent / marker).lstat()
            except FileNotFoundError:
                continue
            raise ValueError('NESTED_PROJECT')

    def locate(self, rel, *, directory=False):
        path = self.root / rel
        self.check(path)
        for parent in reversed(path.parents):
            if parent == self.root or self.root not in parent.parents:
                continue
            self.check(parent)
            pstat = parent.lstat()
            _plain(pstat, True)
            if pstat.st_dev != self.device:
                raise ValueError('EXTERNAL_DIRECTORY')
            self.nested(parent)
        info = path.lstat()
        _plain(info, directory)
        if info.st_dev != self.device or path.resolve(strict=True) != path:
            raise ValueError('UNSAFE_PATH')
        return path, info

    def control(self, rel):
        try:
            path, info = self.locate(rel)
        except FileNotFoundError:
            return {}
        raw = _read_file(path, info)
        self.evidence.append((rel, _digest(raw)))
        data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError('INVALID_POLICY')
        return data

    def metadata(self, rel):
        parts = _parts(rel)
        if len(parts) > 5 or (len(parts) > 1 and parts[0].casefold() not in DIRS):
            raise ValueError('UNSAFE_PATH')
        if any(BLOCKED.search(p) or p.startswith('_') for p in parts):
            raise ValueError('UNSAFE_PATH')
        rel = '/'.join(parts)
        ext = Path(rel).suffix.lower()
        if ext not in DOC | CODE:
            raise ValueError('UNSUPPORTED_SOURCE')
        return self.locate(rel)

    def source(self, rel, *, automatic=False):
        rel = rel.replace('\\', '/')
        path, info = self.metadata(rel)
        ext = path.suffix.lower()
        if automatic:
            category = 'doc' if ext in DOC else 'code'
            if self.reads[category] >= 4:
                self.incomplete = True
                raise ValueError('READ_LIMIT')
            self.reads[category] += 1
        raw = _read_file(path, info)
        text = raw.decode('utf-8-sig')
        if not text.strip() or any(len(line) > 8192 for line in text.splitlines()) or RISK.search(unicodedata.normalize('NFKC', text)):
            raise ValueError('SOURCE_REVIEW_REQUIRED')
        item = dict(path=rel, kind='doc' if ext in DOC else 'code', size=len(raw), sha256=_digest(raw))
        return item, raw


def safe_read(project, path, *, excludes=(), deny_paths=(), deny_globs=(), expected=None):
    """Recheck authorization boundaries and optionally pin the exact source record."""
    try:
        scope = _Scope(project, excludes, deny_paths, deny_globs)
        item, raw = scope.source(path)
        if expected is not None and any(expected.get(k) != v for k, v in item.items()):
            raise ValueError('SOURCE_CHANGED')
        return raw
    except (OSError, UnicodeError, RecursionError):
        raise ValueError('SOURCE_UNAVAILABLE') from None


WATCH = {'docs': sorted(DOC), 'src': sorted(CODE)}


def policy_fingerprint(project, *, excludes=(), deny_paths=(), deny_globs=()):
    """Refresh must compare this with the approved plan before considering files."""
    try:
        return _fingerprint(_Scope(project, excludes, deny_paths, deny_globs).evidence)
    except (OSError, UnicodeError, RecursionError):
        raise ValueError('SOURCE_POLICY_UNAVAILABLE') from None


def _identity(rel, info=None):
    keys = [_fingerprint(['name', rel.casefold()])]
    if info and info.st_ino:
        keys.append(_fingerprint(['file', info.st_dev, info.st_ino]))
    return keys


def _members(scope, name):
    # Do not enumerate any directory outside the two proposed direct-child scopes.
    if name not in WATCH:
        raise ValueError('WATCH_SCOPE_INVALID')
    path, info = scope.locate(name, directory=True)
    scope.nested(path)
    for cfg in scope.configs:
        if cfg['ancestor'] == 'deny' and GUARD['ancestor_of_deny'](GUARD['norm'](str(path)), cfg):
            raise ValueError('WATCH_SCOPE_DENIED')
    with os.scandir(path) as stream:
        for index, entry in enumerate(stream):
            if index >= 128:
                raise ValueError('WATCH_SCOPE_LIMIT')
            yield name + '/' + entry.name
    if _stamp(info) != _stamp(path.lstat()):
        raise ValueError('WATCH_SCOPE_CHANGED')


def _directories(scope, dirs):
    for name, extensions in sorted(dirs.items()):
        if name not in WATCH or not set(_strings(extensions)) <= set(WATCH[name]):
            raise ValueError('WATCH_SCOPE_INVALID')
        try:
            for rel in _members(scope, name):
                if Path(rel).suffix.lower() in extensions:
                    yield rel
        except FileNotFoundError:
            continue


def _source_scope(scope, rows, active, modules, policy_id):
    files = [row['path'] for row in rows]
    selected = {x.casefold() for x in files}
    dirs, blocked, limited = {}, set(), []
    if active:
        for name in WATCH:
            if name == 'src' and 'codeindex' not in modules:
                continue
            # New files can only be of a type already shown in that directory.
            exts = {Path(rel).suffix.lower() for rel in files if Path(rel).parent.as_posix() == name}
            exts &= set(WATCH[name])
            if not exts:
                continue
            older = set()
            try:
                for rel in _members(scope, name):
                    if rel.casefold() in selected:
                        continue
                    # Never fetch an identity through a deny rule. If we cannot
                    # track exclusions across renames, keep this directory fixed.
                    _, info = scope.metadata(rel)
                    if not info.st_ino:
                        raise ValueError('NO_FILE_ID')
                    older.update(_identity(rel, info))
            except (ValueError, OSError):
                limited.append(name)
                continue
            dirs[name] = sorted(exts)
            blocked.update(older)
    return dict(mode='auto' if dirs else 'fixed', files=files, directories=dirs,
                excluded=sorted(blocked), policy=policy_id, fixed_only=limited)


def watch_candidates(project, *, source_scope, excludes=(), deny_paths=(), deny_globs=()):
    """Private metadata only. Always call safe_read before trusting a changed item."""
    try:
        scope = _Scope(project, excludes, deny_paths, deny_globs)
        if _fingerprint(scope.evidence) != source_scope['policy']:
            raise ValueError('PROJECT_POLICY_CHANGED')
        selected = _strings(source_scope['files'])
        dirs = source_scope['directories']
        if source_scope['mode'] == 'fixed' and dirs or source_scope['mode'] not in ('fixed', 'auto'):
            raise ValueError('WATCH_SCOPE_INVALID')
        blocked = set(_strings(source_scope['excluded']))
        candidates = set(selected) | set(_directories(scope, dirs))
        results, seen, total = [], {}, 0
        for rel in sorted(candidates, key=lambda x: (x not in selected, x)):
            if blocked.intersection(_identity(rel)):
                continue
            try:
                path, info = scope.metadata(rel)
            except (FileNotFoundError, ValueError):
                continue
            if blocked.intersection(_identity(rel, info)):
                continue
            if rel.casefold() in seen:
                if seen[rel.casefold()] != _stamp(info):
                    raise ValueError('AMBIGUOUS_SOURCE')
                continue
            seen[rel.casefold()] = _stamp(info)
            total += info.st_size
            if len(results) >= 64 or total > 4 * 1024 * 1024:
                raise ValueError('WATCH_SCOPE_LIMIT')
            results.append(dict(path=rel, stamp=_fingerprint(_stamp(info)), size=info.st_size,
                                kind='doc' if path.suffix.lower() in DOC else 'code'))
        return sorted(results, key=lambda row: row['path'])
    except (OSError, UnicodeError, TypeError, KeyError, RecursionError):
        raise ValueError('WATCH_UNAVAILABLE') from None

# Human-facing capabilities, paired with requirements that installing alone cannot satisfy.
NOTES = {
    'kb': ('资料查找与交接', '新目录保存选定资料的索引和出处，需留本地空间。'),
    'inbox': ('接收进度和待决事项', '消息保存在新项目，提醒依赖宿主。'),
    'tasks': ('待办与到期提醒', '需登记事项，后台提醒要另接宿主。'),
    'autocommit': ('本地版本快照和回退', '需独立 Git 仓库与提交身份，提交和回退均需另行确认。'),
    'codeindex': ('按符号查找代码', '只处理选定源码，索引占本地时间和空间。'),
    'checks': ('集中运行项目检查', '需先登记并核准检查命令，本次不执行。'),
    'dispatch': ('分工与交接检查', '自动检查需接入宿主，实际派工另行授权，可能增加调用额度。'),
    'count': ('文字计数', '本地统计文字，页数需另行编译。'),
    'collab': ('团队共享区', '需登记成员、划分本机与共享目录，不自动上传。'),
    'data': ('数据清单与保留期限', '清点目录需授权和本地资源，删除须人工确认。'),
    'autoloop': ('研究假设与迭代验证', '实跑需受控 Google Antigravity、授权、模型额度及独立审计和核源脚本，联网另批。'),
    'coscientist': ('多方案评审和排序', '默认关闭，需单独开启并安排独立判断与检索，可能增加模型调用。'),
    'overleaf': ('在线 LaTeX 协作', '需 Git 集成权限、仓库、远端地址、主文件、编译命令和 TeX 环境。'),
    'release': ('统一文稿和图表的数据来源', '需准备计算结果与字段映射，打包占用磁盘。'),
    'paper': ('论文写作与审稿流程', '需指定起草和复核模型，外审默认关闭，正式使用另核权限和额度。'),
    'kbviz': ('额外的知识关系图', '不同于本机项目总览，需手动生成网页，大图需要额外内存。'),
    'uiux': ('界面组件与可访问性检查', '本地 Bootstrap 示例和显式检查，浏览器演示不代表页面已经通过验收。'),
}

# A README can suggest alternatives, but its contents never authorize an installation.
INTENTS = (
    ('研究', 'research', 'autoloop', r'科研|研究|实验|假设|research|experiment|autoloop'),
    ('构思评审', 'research', 'coscientist', r'构思评审|构思锦标赛|coscientist'),
    ('论文写作', 'research', 'paper', r'论文|学术写作|manuscript|academic paper'),
    ('写作', 'writing', 'count', r'^文档$|写作|写文档|文稿|字数|writing|word count'),
    ('协作文稿', 'writing', 'overleaf', r'overleaf|latex'),
    ('数源管理', 'writing', 'release', r'统一数源|单一数源|出数|图表数据|release bundle'),
    ('多人协作', 'team', 'collab', r'多人|共享区|团队|teamwork|\bteam\b|shared folder'),
    ('数据管理', 'team', 'data', r'数据管理|数据治理|保留期|data management'),
    ('分工', 'coordinator', 'dispatch', r'派工|分工|派活|分派|调度|多智能体|协调|coordinator|dispatch|swarm'),
    ('项目管理', 'basic', 'tasks', r'^管理$|^management$|管理项目|项目管理|待办|提醒|任务管理|里程碑|todo|project management'),
    ('进度汇总', 'basic', 'inbox', r'收件箱|进度汇总|回执|inbox'),
    ('版本保护', 'basic', 'autocommit', r'版本快照|版本保护|本地提交|autocommit'),
    ('开发', 'code', 'codeindex', r'^code$|代码|编程|软件开发|开发项目|coding|software development|codeindex'),
    ('测试', 'code', 'checks', r'单元测试|跑测试|测试套件|统一检查|unit test|test suite'),
    ('界面设计', '', 'uiux', r'^设计$|^design$|界面|交互设计|视觉设计|可访问性|\bui\b|\bux\b|uiux|frontend|前端'),
    ('知识图谱', '', 'kbviz', r'知识图谱|关系图|知识可视化|knowledge graph|kbviz'),
)
# Probe names, not contents. None of these probes enumerates directory entries.
MARKERS = {
    'tests': '测试', 'test': '测试', 'src': '开发', 'paper.tex': '论文写作', 'main.tex': '协作文稿',
    'research': '研究', 'experiments': '研究', 'papers': '论文写作', 'docs': '写作',
    'CONTRIBUTING.md': '多人协作', 'TEAM.md': '多人协作', 'TODO.md': '项目管理',
    'index.html': '界面设计', 'ui': '界面设计', 'design': '界面设计', 'styles.css': '界面设计',
}


def _library():
    lib = KIT / 'modules'
    catalog = {}
    for name, (label, cost) in NOTES.items():
        meta = json.loads((lib / name / 'module.json').read_text('utf-8'))
        catalog[name] = dict(label=label, requires=meta['requires'], cost=cost)
    groups = {}
    for name in ('basic', 'code', 'coordinator', 'research', 'team', 'writing'):
        spec = json.loads((lib / '_groups' / (name + '.json')).read_text('utf-8'))
        members = [m for parent in spec.get('includes', []) for m in groups[parent]]
        groups[name] = list(dict.fromkeys(members + spec['modules']))
    return catalog, groups


def _expand(names, catalog):
    order = []
    def add(name, stack):
        if name not in catalog or name in stack:
            raise ValueError('MODULE_INVALID')
        if name not in order:
            for dep in catalog[name]['requires']:
                add(dep, stack | {name})
            order.append(name)
    for name in names:
        add(name, set())
    return order


def _interests(text):
    return [label for label, _, _, pattern in INTENTS if re.search(pattern, text, re.I)]


def _default_candidates(scope, allow_code):
    """Fixed root names first. Only two shallow, bounded, preauthorized directories."""
    decisions, descriptions, code = [], [], []
    for name in ('docs', 'src'):
        try:
            members = sorted(_members(scope, name), key=lambda x: (x.casefold(), x))
        except FileNotFoundError:
            continue
        except (ValueError, OSError):
            scope.incomplete = True
            continue
        for rel in members:
            stem, ext = Path(rel).stem, Path(rel).suffix.lower()
            if ext in DOC:
                if DECISION.search(stem):
                    decisions.append(rel)
                elif DESCRIPTION.search(stem):
                    descriptions.append(rel)
            elif name == 'src' and allow_code and ext in CODE:
                if not re.search(r'(?i)(?:^|[._-])(?:min|bundle|generated|vendor|thirdparty)(?:$|[._-])', stem):
                    code.append(rel)
    # Keep room for decisions beside the overview, even when there are many guides.
    fixed = [p for p in DOC_HINTS if '/' not in p and p.lower().startswith('readme.')]
    fixed += [p for p in DOC_HINTS if DECISION.search(Path(p).stem)]
    candidates = fixed + decisions + DOC_HINTS + descriptions
    if allow_code:
        candidates += CODE_HINTS + code
    return list(dict.fromkeys(candidates))


def _inputs(scope, sources, allow_code):
    rows, signals, seen = [], [], set()
    if len(sources) > 16:
        raise ValueError('TOO_MANY_SOURCES')
    candidates = sources or _default_candidates(scope, allow_code)
    counts = {'doc': 0, 'code': 0}
    for rel in candidates:
        key = rel.replace('\\', '/').casefold()
        if key in seen:
            continue
        kind = 'doc' if Path(rel).suffix.lower() in DOC else 'code'
        if not sources and counts[kind] >= 4:
            scope.incomplete = True
            continue
        try:
            item, raw = scope.source(rel, automatic=not sources)
        except (ValueError, OSError) as err:
            if sources:
                raise ValueError('SOURCE_UNAVAILABLE') from None
            if not isinstance(err, FileNotFoundError):
                scope.skipped += 1
            continue
        seen.add(key)
        rows.append(item)
        counts[item['kind']] += 1
        if item['kind'] == 'doc':
            signals.extend(_interests(raw.decode('utf-8-sig')[:4096]))
        else:
            signals.append('开发')
    if not sources:
        for rel, label in MARKERS.items():
            try:
                scope.locate(rel, directory='.' not in rel)
            except (ValueError, OSError):
                continue
            signals.append(label)
            scope.evidence.append(('marker', rel))
    return rows, list(dict.fromkeys(signals))


def discover(project, *, sources, excludes, group, modules, remove=(), purpose='',
             deny_paths=(), deny_globs=(), watch=True):
    """Return plain, JSON-compatible choices. No discovery result permits writing."""
    catalog, presets = _library()
    if group not in ['auto', 'none', *presets]:
        raise ValueError('GROUP_INVALID')
    modules, remove, sources = map(_strings, (modules, remove, sources))
    if not set(modules + remove) <= catalog.keys():
        raise ValueError('MODULE_INVALID')
    if not isinstance(purpose, str) or len(purpose) > 500 or RISK.search(purpose):
        raise ValueError('INVALID_PURPOSE')
    clauses = re.split(r'[,，。;；、\n]', purpose)
    neg = r'不要|不用|无需|暂缓|排除|不需要|不启用|\b(?:no|without|avoid|skip)\b'
    requested = list(dict.fromkeys(label for line in clauses if not re.search(neg, line, re.I)
                                   for label in _interests(line.strip())))
    declined = {label for line in clauses if re.search(neg, line, re.I)
                for label in _interests(line.strip())}
    remove += [m for label, _, m, _ in INTENTS if label in declined and m not in remove]
    desired = [m for label, _, m, _ in INTENTS if label in requested]
    selected = [m for m in presets.get(group, []) if m not in remove]
    selected.extend(modules + desired)
    auto = group == 'auto'
    if auto:
        selected.insert(0, 'kb')
    allow_code = 'codeindex' not in remove and (auto or 'codeindex' in selected)
    try:
        scope = _Scope(project, excludes, deny_paths, deny_globs)
        policy_id = _fingerprint(scope.evidence)
        rows, signals = _inputs(scope, sources, allow_code)
    except (OSError, UnicodeError, RecursionError):
        raise ValueError('SOURCE_UNAVAILABLE') from None
    code = any(item['kind'] == 'code' for item in rows)
    if code and auto:
        selected.append('codeindex')
    resolved = _expand(selected, catalog)
    questions = []
    if set(resolved) & set(remove):
        questions.append('想保留的功能需要您刚排除的组件。是保留这项功能及依赖，还是一起暂缓？')
    elif 'kb' not in resolved:
        questions.append('此次配置需要在新目录建立可查来源的资料库。是否保留这项能力？')
    elif not rows:
        questions.append('哪些公开说明或代码文件可以作为资料来源？请给出一两个项目内的相对路径。')
    elif code and 'codeindex' not in resolved:
        questions.append('您选了源码。要在新目录建立代码索引，还是仅使用说明文件？')
    elif 'codeindex' in desired and not code:
        questions.append('您想查哪份代码？请指定一个获准读取的源码文件。')
    reasons = []
    if rows:
        reasons.append('在新目录记录获准资料的出处，便于以后查找和交接。')
    if code and 'codeindex' in resolved:
        reasons.append('选定的源码可建立符号索引，原项目保持只读。')
    if '测试' in signals:
        reasons.append('发现测试线索，可沿用原有检查方式。本次不执行或替换测试。')
    if '界面设计' in signals:
        reasons.append('发现界面相关线索，可另选本地组件和可访问性检查，原有设计不变。')
    if group in presets:
        reasons.append('采用明确指定的组合，并按选择调整。')
    if requested:
        reasons.append('按指定用途补充所需能力：' + '、'.join(requested) + '。')
    interests = list(dict.fromkeys(requested + signals))
    alternatives = []
    for label, preset, mod, _ in INTENTS:
        if label not in interests or mod in remove:
            continue
        if mod not in resolved:
            alternatives.append(dict(for_use=label, module=mod, needs=_expand([mod], catalog)))
        if preset and preset != group and not any(x.get('group') == preset for x in alternatives):
            extra = [m for m in presets[preset] if m not in resolved]
            if extra and not set(extra) & set(remove):
                alternatives.append(dict(for_use=label, group=preset, extra=extra))
    if not alternatives and not interests and group != 'basic' and not remove:
        alternatives.append(dict(for_use='需要待办、收件箱和本地版本保护时', group='basic',
                                 extra=[m for m in presets['basic'] if m not in resolved]))
    try:
        boundaries = _source_scope(scope, rows, watch and not sources, resolved, policy_id)
    except OSError:
        raise ValueError('WATCH_UNAVAILABLE') from None
    discovery_note = ('只查指定文件，未查看其他候选或子目录。' if sources else
                      '仅核对根目录常用入口、docs 与 src 的直接说明和 src 的直接源码。'
                      '不递归查找，文档和代码分别最多读取四份，不代表全项目。')
    if scope.skipped or scope.incomplete:
        discovery_note += '受范围、风险或数量限制，可能有文件未纳入。如需补充，请明确列出获准的文件。'
    if boundaries['fixed_only']:
        reasons.append('部分目录无法安全识别所有旧文件，本次仅跟踪其中列明的文件。')
    summary = [catalog[name]['label'] + '。' + catalog[name]['cost'] for name in resolved]
    plan = dict(source_scope=boundaries, policy_fingerprint=policy_id, recommendation=summary,
                discovery_note=discovery_note,
                monitoring=('仅跟踪明确列出的文件，以及所列目录中未来新增或更名的同类型文件。'
                            '符合范围的内容可能被读取、收录，并在本机总览中展示。'
                            '不递归，排除未选的既有文件和受限材料。' if watch else '不启用自动更新。'),
                ready=not questions, questions=questions, group='none' if auto else group,
                modules=resolved, sources=rows, detected_kinds=sorted({r['kind'] for r in rows}),
                catalog=catalog, presets=presets, signals=signals,
                alternatives=alternatives, reasons=reasons, skipped=scope.skipped,
                scope='仅使用列明的来源。原项目只读，索引和配置写入同级新目录。'
                      '本机项目总览仅使用建库结果，可关闭，无需开通知识图谱模块或外发内容。'
                      '默认只对接项目总控，简单任务直接处理，不自动派工、联网或启动服务。')
    plan['fingerprint'] = _fingerprint([plan, scope.evidence, str(project), sources, group, modules,
                                       remove, purpose, watch])
    return plan
