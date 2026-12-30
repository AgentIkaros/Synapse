"""带出处的本地知识库：校验、构建、检索、记决定。Python 3.10+，只用标准库。

常用：
  kb.py query "<关键词>"        先查，每条一行摘要；缺省只出现行的
  kb.py show <id>               再取全文（出处、关系、正式表述）
  kb.py decide ...              记决定（用户决定必须带原话，时间由工具盖）
  kb.py find --file/--by/--since/--status/--topic   结构化筛决定、收件箱、待办
  装了 collab 模块的项目另有：cloudcheck（放进协作区前检查）、scan / log-add（协作区改动扫描、补登）、
  migrate-private（把记录里的原话移到本机私有目录）
  kb.py validate / build        改完条目后校验、重建索引
项目差异全部放 knowledge/kb-config.json；本文件和 decisions.py、search.py 各项目保持同一份。
"""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import cloudsafe  # noqa: E402
except ImportError:          # 没装 collab 模块：一律按没开协作处理
    import cloudsafe_off as cloudsafe  # noqa: E402
import decisions as dec  # noqa: E402
import agi_decisions as agi_dec  # noqa: E402
import filelock  # noqa: E402
import source_policy as policy
import search  # noqa: E402
import worklog  # noqa: E402
from search import parse_when, review_due, stale_banner  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = {
    'project': '未命名项目',
    'source_suffixes': ['.md', '.txt', '.py', '.js', '.mjs', '.cjs', '.ts', '.json', '.ps1', '.cmd', '.sh', '.yml', '.yaml', '.kt', '.java', '.go', '.rs',
                        '.c', '.h', '.cpp', '.cs', '.lua', '.sql', '.toml', '.ini'],
    'doc_dirs': ['plans', 'runbook', 'handover', 'views'],   # 标题和小标题进索引，查询时列为“相关文档”
    'generations': [],              # 项目分代际或大版本时填，例如 ["v1", "v2"]；空 = 条目的 generations 字段可选
    'decision_generation': None,
    'runtime_data_dirs': [],        # 相对项目根；运行数据会变，条目来源不许摘录这里的文件
    'living_docs': [],              # 相对项目根（支持通配）；滚动活文档更新后，已核验 agi 决策的摘录漂移降为警告
    'external_decision_roots': [],  # 只读外部知识库根目录列表（其下含 decisions/）；供 agi 决策校验跨库 user_decisions，绝不写入
    'source_deny': [],              # 来源禁区（路径或通配）：校验、取全文时不读这些文件。project.json 的 guard 禁区自动算在内，不用重复写
    'source_deny_configs': [],      # 别的守卫配置文件（比如用户级那份 privacy_guard.json），里面的禁区同样不读
    'status_snapshot': None,        # 相对 knowledge/ 的脚本；有就在 kb.py status 前现场重生成
    'status_max_age_min': 90,
    'decisions_autocommit': False,
    'extra_relations': [],          # 项目自己加的关系类型
    'self_relations': [],           # 允许指向自己的关系类型
    'usage_cooldown_h': 6,
    'legacy': {'allow_decision_kind': False, 'user_decision_needs_id': 'error'},   # 旧项目迁移期可放宽，见模板的迁移说明
    'strict': [],                   # 把哪些警告当错误：temporary_without_expiry / generalized / incident_sections / control_chars
    'search': {
        'weights': [10, 5, 1],      # 标题 / 别名与范围 / 正文
        'min_coverage': 0.55, 'unknown_token_weight': 0.25, 'unknown_cap': 0.5, 'rel_cutoff': 0.25, 'name_bonus': 0.6,
        'coverage_unit': 'char',    # 覆盖度按字算（char）还是按二元组算（token，旧算法）。按字算不受跨词碎片影响，口语问句命中率高得多
        # min_coverage 是“相关到什么程度才算命中”的门槛。口语问句多的库可以降到 0.5；先用 kb.py eval --sweep 在自己的题库上看了再改
        'kind_weight': {'decision-record': 1.15, 'agi-decision': 1.05, 'snapshot': 0.85},
        'expand': True, 'seed_k': 5, 'expand_quota': 2, 'hop_decay': 0.6, 'link_floor': 0.25, 'hub_degree_max': 30,
        'edge_weight': {'constrains': 1, 'depends_on': 1, 'implements': 1, 'diagnosed_by': 1, 'decides': 1, 'refutes': 1,
                        'drives_experiment': 0.9, 'authorized_by': 0.8, 'explains': 0.8, 'supports': 0.8,
                        'related_to': 0.5, 'same_topic': 0.5, 'part_of': 0, '*': 0.5},
        'stopwords': ['为什么', '为何', '是否', '现在', '什么', '怎么', '这个', '那个', '一下', '是不是', '有没有', '能不能', '要不要', '该不该', '需不需要', '可不可以', '可以吗', '对吧', '然后'],
        'log_queries': True, 'log_query_text': True,
    },
    'inject': {
        'enabled': True, 'max_items': 3, 'min_coverage': 0.65, 'name_max_items': 5, 'short_chars': 2,
        'cues': ['之前', '上次', '以前', '定过', '说过', '还记得', '记得吗', '怎么定的', '为什么这么', '当时', '说好的', '约定', '规则'],
        'acks': ['嗯', '嗯嗯', '哦', '好', '好的', '行', '可以', '收到', '知道了', 'ok', 'okay', '对', '是', '是的', '没事', '谢谢', '批准', '同意', '继续',
                 '不用', '先这样', '开始吧', '去做吧', '做吧'],
        'commands': ['停', '停下', '暂停', '取消', '重来', '撤回', '退出'],
        'dedupe': True, 'dedupe_max': 300, 'dedupe_max_age_min': 360,
    },
}
_CONFIG_CACHE = {}


def cfg(root=ROOT):
    key = str(Path(root).resolve())
    if key not in _CONFIG_CACHE:
        path = Path(root) / 'kb-config.json'
        data = json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
        out = {}
        for k, v in DEFAULT_CONFIG.items():
            mine = data.get(k)
            out[k] = {**v, **mine} if isinstance(v, dict) and isinstance(mine, dict) else (v if mine is None else mine)
        for k, v in data.items():
            if k not in out and not k.startswith('_'):
                out[k] = v
        _CONFIG_CACHE[key] = out
    return _CONFIG_CACHE[key]


PRIVATE_REF = re.compile(r'private:[a-z0-9]+(?:[-/][a-z0-9]+)*')   # 另有隐私知识库时的引用：只存 id，本工具不解析
KINDS = {'fact', 'rationale', 'module', 'incident', 'procedure', 'snapshot', 'gap', 'decision', 'hypothesis', 'experiment'}   # decision 只为迁移期保留，缺省报错
STATUSES = {'confirmed', 'planned', 'historical', 'superseded', 'unresolved', 'snapshot'}
HYPOTHESIS_STATUS_MAP = {'待验证': 'unresolved', '初步支持': 'planned', '成立': 'confirmed', '被否定': 'historical'}
RELATIONS = {'depends_on', 'constrains', 'explains', 'supersedes', 'supports', 'related_to', 'implements', 'diagnosed_by', 'part_of', 'refutes'}
EVIDENCE = {'user_decision', 'specification', 'documentation', 'code', 'observation'}
DURABILITY = {'stable', 'temporary'}
# 批注式过时：先警告，存量修完后各项目可改成 True。
STALE_BANNER_IS_ERROR = True
# 写入时的程序复核（先警告；kb-config.json 的 strict 里列出的当错误）
TEMP_WORDS = ['目前', '暂时', '临时', '本周', '这周', '今天', '今晚', '在途', '进行中', '尚未', '待确认', '截至']
GENERALIZE_WORDS = ['总是', '一律', '永远', '从不', '从来', '向来', '每次']   # 只收频率副词；“所有、任何”太常见，误报多
INCIDENT_SECTIONS = [('现象',), ('根因', '原因'), ('修法', '处理', '修复'), ('怎么防', '预防', '防止')]


def now():
    return datetime.now(timezone.utc).isoformat()


def norm(value):
    return re.sub(r'\s+', ' ', value).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def src_path(root, raw):
    """来源路径：绝对路径，或相对项目根（knowledge/ 的上一级）的路径。"""
    p = Path(str(raw or ''))
    return p if p.is_absolute() else (Path(root).resolve().parent / p)


EXTRA_DENY = []        # 调用方临时追加的禁区（迁移体检的 --deny 用）：路径或通配
EXTRA_DENY_CONFIGS = []  # 调用方临时追加的守卫配置文件（迁移体检的 --deny-config 用）
_DENY_CACHE = {}


def _guard_module(root):
    """守卫脚本。判断禁区和 hook 用同一套规则，所以直接用它：先找项目自己的，再找和本工具一起发的那份。"""
    import importlib.util
    here = Path(__file__).resolve()
    # 项目里 kb.py 和守卫在同一个项目根下；在模板里 kb.py 放在 modules/kb/root/，守卫在 template/（薄核心）
    for base in (Path(root).resolve().parent, here.parents[2], *[q / 'template' for q in here.parents]):
        p = base / '.synapse' / 'hooks' / 'guard.py'
        if p.is_file():
            keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
            try:
                spec = importlib.util.spec_from_file_location('_kb_guard', p)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            finally:
                sys.dont_write_bytecode = keep
            return mod
    return None


def deny_rules(root=ROOT):
    """读来源文件时要避开的禁区，返回 (守卫模块, [判定用的配置])。合起来算：
    项目 project.json 的 guard；kb-config.json 的 source_deny（路径或通配）和 source_deny_configs（别的守卫配置文件，比如用户级那份）；
    调用方临时追加的。脚本读文件不经过 hook，所以这里要自己守。"""
    key = (str(Path(root).resolve()), tuple(EXTRA_DENY), tuple(EXTRA_DENY_CONFIGS))
    if key in _DENY_CACHE:
        return _DENY_CACHE[key]
    proj = Path(root).resolve().parent
    conf = cfg(root)
    inline = [str(x) for x in list(conf.get('source_deny') or []) + list(EXTRA_DENY) if x]
    files = [proj / 'project.json'] + [Path(str(x)) for x in list(conf.get('source_deny_configs') or []) + list(EXTRA_DENY_CONFIGS) if x]
    files = [f if f.is_absolute() else proj / f for f in files]
    mod, rules = None, []
    wanted = bool(inline) or len(files) > 1 or files[0].is_file()      # 列了别的守卫配置就算要守，哪怕那个文件不在：不在要报错，不能当没有
    if wanted:
        mod = _guard_module(root)
        if mod is None:
            raise SystemExit('DENY_UNAVAILABLE：配置了禁区，但找不到 .synapse/hooks/guard.py，没法判断哪些来源不能读。先把守卫脚本放回去。')
        try:
            for f in files:
                if f.is_file():
                    c = mod.load_config(str(f))
                    if c and c['deny']:
                        rules.append(c)
                elif f != proj / 'project.json':
                    raise SystemExit(f'DENY_UNAVAILABLE：source_deny_configs 里的守卫配置不存在：{f}')
            if inline:
                wild = re.compile(r'[*?\[]')
                rules.append(mod.build_config({'deny_paths': [x for x in inline if not wild.search(x)],
                                               'deny_globs': [x for x in inline if wild.search(x)]}, str(proj), 'source_deny'))
        except mod.ConfigError as exc:
            raise SystemExit(f'DENY_UNAVAILABLE：{exc}')
    _DENY_CACHE[key] = (mod, rules)
    return _DENY_CACHE[key]


def source_denied(root, path):
    """这个来源在禁区里：不读、不看它在不在。"""
    mod, rules = deny_rules(root)
    return bool(rules) and any(mod.deny_hit(str(path), None, c) for c in rules)


def overdue_reviews(entries, today=None):
    today = today or datetime.now(timezone.utc).date()
    rows = []
    for item in entries:
        due = review_due(item)
        if due and due < today:
            rows.append({'id': item['id'], 'kind': item['kind'], 'status': item['status'], 'updated': item['updated'],
                         'review_by': item.get('review_by') or f'{due.isoformat()}（缺省 updated+{search.REVIEW_DEFAULT_DAYS} 天）'})
    return sorted(rows, key=lambda r: (r['updated'], r['id']))


CONTROL_CHARS = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
CONTROL_HINT = ('里有控制字符（NUL 之类看不见的坏字节）。多半是在 shell 里写带反斜杠的 Windows 路径时，\\0、\\a、\\t 被当成了转义。'
                '把那几处路径改成正斜杠重写一遍；以后路径一律写正斜杠，大段文字用写文件的工具写')


def load_entries(root=ROOT):
    entries, errors = [], []
    for path in sorted(policy.permitted_files(root,root / 'entries')):
        if source_denied(root,path):raise ValueError(policy.BLOCK)
        try:
            raw = path.read_text(encoding='utf-8-sig').replace('\r\n', '\n')
            if not raw.startswith('---\n'):
                raise ValueError('必须以 --- 开始 JSON 元数据')
            header, body = raw[4:].split('\n---\n', 1)
            item = json.loads(header)
            item['body'] = body.strip()
            item['control_chars'] = bool(CONTROL_CHARS.search(raw))
            item['entry_path'] = str(path.resolve())
            item['entry_sha256'] = digest(path)
            item.setdefault('generations', [])
            entries.append(item)
        except (ValueError, OSError, TypeError) as exc:
            errors.append(f'{path.name}: {exc}')
    return entries, errors


def built_entry_shas(root=ROOT):
    path = root / 'generated' / 'manifest.json'
    try:
        return json.loads(path.read_text(encoding='utf-8')).get('entries', {}) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def _check_quote_in_file(root, label, raw_path, quote, cache, sources=None, suffixes=None, runtime=()):
    """核对单条摘录：后缀合法、避开禁区和运行目录、文件存在且原文含 quote。返回 (status, detail)。"""
    suffixes = suffixes if suffixes is not None else {s.lower() for s in cfg(root)['source_suffixes']}
    path = src_path(root, raw_path)
    if not raw_path or path.suffix.lower() not in suffixes:
        return 'error', f'{label}: 来源必须是本地文本文件（后缀见 kb-config.json 的 source_suffixes）: {raw_path}'
    if source_denied(root, path) or source_denied(root, path.resolve()):
        return 'denied', f'[denied_source] {label}: 来源在禁区里，没有读它，摘录没法核对: {raw_path}'
    if not path.is_file():
        return 'missing', (f'来源不可读 {path}: 文件不存在', path)
    if runtime and any(path.resolve().is_relative_to(r) for r in runtime):
        return 'runtime', ('来源不能摘录运行数据目录下的文件（内容会变）；改引用代码或文档，观测到的状态写进正文并注明时间', path)
    try:
        key = str(path.resolve())
        if key not in cache:
            data = path.read_bytes()
            cache[key] = data.decode('utf-8-sig'), hashlib.sha256(data).hexdigest()
        content, sha = cache[key]
        if sources is not None:
            sources[key] = {'sha256': sha, 'bytes': path.stat().st_size}
        if not isinstance(quote,str) or not norm(quote):
            return 'empty_quote', f'{label}: 来源缺少摘录 quote'
        if norm(quote) not in norm(content):
            return 'mismatch', (f'来源摘录未在原文找到: {path.name}: {quote[:65]}', path)
        return 'ok', quote
    except (OSError, UnicodeError) as exc:
        return 'error', f'{label}: 来源不可读 {path}: {exc}'


def validate(entries, root=ROOT, drift=None, only=None):
    """drift 传一个列表时：条目自上次构建没动、是来源被别人改了导致摘录找不到，记进 drift（待审，照样建索引），不算错误。
    only 传一组条目 id 时：只核对这几条的来源和写法（改完一条后的快速校验），其余条目只参与 id 和关系目标的检查。"""
    conf = cfg(root)
    errors, warnings, sources = [], [], {}
    built = built_entry_shas(root) if drift is not None else {}
    suffixes = {s.lower() for s in conf['source_suffixes']}
    gens = set(conf.get('generations') or [])
    strict = set(conf.get('strict') or [])
    rel_types = RELATIONS | set(conf.get('extra_relations') or [])
    self_ok = set(conf.get('self_relations') or [])
    runtime = [(Path(root).resolve().parent / d).resolve() for d in conf.get('runtime_data_dirs') or []]
    ids = [item.get('id') for item in entries]
    if len(set(ids)) != len(ids):
        errors.append('条目 id 重复：' + '、'.join(sorted({i for i in ids if ids.count(i) > 1})[:5]))
    by_id = {item.get('id'): item for item in entries}
    cache = {}

    def soft(code, message):
        (errors if code in strict else warnings).append(f'[{code}] {message}')
    for item in entries:
        label = item.get('id', '?')
        if only is not None and label not in only:
            continue
        required = {'id', 'title', 'kind', 'status', 'scope', 'aliases', 'tags', 'updated', 'sources', 'relations'}
        if required - item.keys():
            errors.append(f'{label}: 缺字段 {sorted(required - item.keys())}')
            continue
        if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', str(label)):
            errors.append(f'{label}: id 格式无效')
        if item.get('control_chars'):
            soft('control_chars', f'{label}: 条目{CONTROL_HINT}')
        if item['kind'] not in KINDS or item['status'] not in STATUSES:
            errors.append(f'{label}: kind/status 无效')
        if item['kind'] == 'decision':
            message = f'{label}: 决定不写成条目，用 kb.py decide 记进 decisions/；这条改成 fact 或 rationale 并在 decisions 字段挂上决定 id'
            (warnings if conf['legacy'].get('allow_decision_kind') else errors).append(message)
        if item['kind'] == 'hypothesis':
            hs = item.get('hypothesis_status')
            if hs not in HYPOTHESIS_STATUS_MAP:
                errors.append(f'{label}: hypothesis 条目须写 hypothesis_status（可选：{list(HYPOTHESIS_STATUS_MAP)}）')
            elif item['status'] != HYPOTHESIS_STATUS_MAP[hs]:
                errors.append(f'{label}: hypothesis_status={hs} 对应的 status 应为 {HYPOTHESIS_STATUS_MAP[hs]}，实际为 {item["status"]}')
        elif 'hypothesis_status' in item and item.get('hypothesis_status') is not None:
            errors.append(f'{label}: 非 hypothesis 条目不应设置 hypothesis_status')
        g = item.get('generations')
        if not isinstance(g, list) or any(not isinstance(x, str) for x in g):
            errors.append(f'{label}: generations 必须是字符串数组')
        elif gens and (not g or any(x not in gens | {'common', 'unknown'} for x in g)):
            errors.append(f'{label}: generations 必填，取值 {sorted(gens | {"common", "unknown"})}')
        for field in ('scope', 'aliases', 'tags', 'sources', 'relations'):
            if not isinstance(item[field], list):
                errors.append(f'{label}: {field} 必须是数组')
        if any(not isinstance(item[field], list) for field in ('scope', 'aliases', 'tags', 'sources', 'relations')):
            continue
        for field in ('scope', 'aliases', 'tags'):
            if any(not isinstance(x, str) for x in item[field]):
                errors.append(f'{label}: {field} 只能包含字符串')
        if not item['scope'] or not item['sources']:
            errors.append(f'{label}: scope/sources 不可为空')
        try:
            date.fromisoformat(item['updated'])
        except (TypeError, ValueError):
            errors.append(f'{label}: updated 必须为 ISO 日期')
        if item.get('durability') not in (None, *DURABILITY):
            errors.append(f'{label}: durability 只能是 stable 或 temporary')
        temporary = item['kind'] == 'snapshot' or item.get('durability') == 'temporary'
        if item['kind'] == 'snapshot' and not all(item.get(x) for x in ('observed_at', 'expires_at')):
            errors.append(f'{label}: snapshot 缺少 observed_at/expires_at')
        elif temporary and not (item.get('expires_at') or item.get('valid_until')):
            errors.append(f'{label}: 一时的事实（durability=temporary）必须带失效时间 expires_at')
        partial = item.get('partially_superseded_by', [])
        if not isinstance(partial, list) or any(not isinstance(p, dict) or p.get('target') not in by_id or not p.get('what') for p in partial):
            errors.append(f'{label}: partially_superseded_by 须为 [{{target: 已有条目 id, what: 被覆盖的部分}}]')
        elif any(p['target'] == label for p in partial):
            errors.append(f'{label}: partially_superseded_by 不允许指向自己')
        banner = stale_banner(item)
        if banner and not partial:
            message = (f'{label}: 批注式过时：正文开头写“{banner[:40]}”但 status={item["status"]}；'
                       '把现行值改进标题和结论、旧值挪到“历史变更”，并用 supersedes 或 partially_superseded_by 连到新条目')
            (errors if STALE_BANNER_IS_ERROR else warnings).append(message)
        if item.get('review_by'):
            try:
                date.fromisoformat(item['review_by'])
            except (TypeError, ValueError):
                errors.append(f'{label}: review_by 必须为 ISO 日期')
        for field in ('observed_at', 'expires_at', 'valid_from', 'valid_until'):
            if item.get(field):
                try:
                    dt = datetime.fromisoformat(item[field].replace('Z', '+00:00'))
                    if field in ('observed_at', 'expires_at') and dt.tzinfo is None:
                        raise ValueError('必须包含时区')
                except (TypeError, ValueError, AttributeError) as exc:
                    errors.append(f'{label}: {field} 无效: {exc}')
        refs = item.get('private_refs', [])
        if not isinstance(refs, list) or any(not isinstance(r, str) or not PRIVATE_REF.fullmatch(r) for r in refs):
            errors.append(f'{label}: private_refs 须为 ["private:<id>"] 数组（只写引用，不写隐私内容）')
        dids = item.get('decisions', [])
        if not isinstance(dids, list) or any(not isinstance(d, str) for d in dids):
            errors.append(f'{label}: decisions 须为决定 id 的数组')
            dids = []
        unchanged = drift is not None and built.get(item.get('entry_path')) == item.get('entry_sha256')

        def source_problem(message, path):
            if unchanged:
                drift.append({'entry': label, 'source': str(path), 'problem': message})
                item.setdefault('source_drift', []).append(f'{Path(path).name}: {message}')
            else:
                errors.append(f'{label}: {message}')
        quotes = []
        for source in item['sources']:
            if not isinstance(source, dict):
                errors.append(f'{label}: 无效来源')
                continue
            status, detail = _check_quote_in_file(root, label, source.get('path'), source.get('quote', ''), cache, sources, suffixes, runtime)
            if status == 'denied':
                warnings.append(detail)
                continue
            if status in ('missing', 'runtime'):
                source_problem(detail[0], detail[1])
                continue
            if status == 'error':
                errors.append(detail)
                continue
            if status == 'empty_quote':
                errors.append(detail)
            elif status == 'mismatch':
                quotes.append(source.get('quote', ''))
                source_problem(detail[0], detail[1])
            else:
                quotes.append(detail)
            if source.get('evidence') not in EVIDENCE:
                errors.append(f'{label}: evidence 无效')
            if source.get('evidence') == 'user_decision' and not dids:
                message = f'{label}: 证据写的是用户决定，就要在 decisions 字段挂上那条决定的 id（没有就先用 kb.py decide 记）'
                (warnings if conf['legacy'].get('user_decision_needs_id') == 'warn' else errors).append(message)
            if not source.get('heading'):
                errors.append(f'{label}: 来源缺少 heading')
        for ref in item.get('code_refs', []):
            if isinstance(ref, dict) and ref.get('path') and source_denied(root, src_path(root, ref.get('path'))):
                continue
            if not isinstance(ref, dict) or not src_path(root, ref.get('path')).is_file():
                errors.append(f'{label}: code_refs 文件不存在: {ref}')
        for rel in item['relations']:
            if not isinstance(rel, dict) or rel.get('type') not in rel_types or rel.get('target') not in by_id:
                errors.append(f'{label}: 无效关系 {rel}')
                continue
            if rel['target'] == label and rel['type'] not in self_ok:
                errors.append(f'{label}: 不允许自关联')
            if rel['type'] == 'supersedes':
                old = by_id[rel['target']]
                if old.get('status') != 'superseded':
                    errors.append(f'{label}: 被替代目标须标 superseded: {rel["target"]}')
                if temporary and not (old.get('kind') == 'snapshot' or old.get('durability') == 'temporary'):
                    errors.append(f'{label}: 一时的事实不能替代一直的事实 {rel["target"]}；一时的只顶一时的')
            if not rel.get('reason'):
                errors.append(f'{label}: 关系缺少 reason')
        # 写入时的程序复核：写的人只选 kind 和状态，这几样由程序查
        if item['status'] not in ('superseded', 'historical'):
            lead = item['title'] + ' ' + search.gist_of(item)
            said = ' '.join(quotes)
            if (not temporary and item['kind'] in ('fact', 'module', 'gap') and item.get('durability') != 'stable'
                    and not (item.get('expires_at') or item.get('valid_until') or item.get('review_by'))):
                hit = [w for w in TEMP_WORDS if w in lead]
                if hit:
                    soft('temporary_without_expiry', f'{label}: 标题或结论里有“{hit[0]}”，像是一时的状态，却没带失效时间或复核日；'
                         '是一时的就加 durability=temporary 和 expires_at，确实长期成立就写 durability=stable')
            if item['kind'] in ('fact', 'module', 'incident', 'snapshot'):
                hit = [w for w in GENERALIZE_WORDS if w in lead and w not in said]
                if hit:
                    soft('generalized', f'{label}: 标题或结论里有“{hit[0]}”，摘录里没有；确认不是把一次观察写成了普遍规则')
            if item['kind'] == 'incident':
                heads = ' '.join(l for l in item['body'].split('\n') if l.startswith('#'))
                lack = [names[0] for names in INCIDENT_SECTIONS if not any(n in heads for n in names)]
                if lack:
                    soft('incident_sections', f'{label}: 事故条目缺小节：{"、".join(lack)}（要有 现象 / 根因 / 修法 / 怎么防）')
    # 替代关系成环会让先后顺序无法判断
    adjacency = {i: [r['target'] for r in x.get('relations', []) if isinstance(r, dict) and r.get('type') == 'supersedes' and r.get('target') in by_id]
                 for i, x in by_id.items() if isinstance(x.get('relations'), list)}
    visited, active = set(), set()

    def visit(node):
        if node in active:
            errors.append(f'替代关系成环: {node}')
            return
        if node in visited:
            return
        active.add(node)
        for target in adjacency.get(node, []):
            visit(target)
        active.remove(node)
        visited.add(node)
    for node in adjacency:
        visit(node)
    for item in entries:
        if only is not None and item.get('id') not in only:
            continue
        if item.get('status') == 'superseded' and not any(item.get('id') in v for v in adjacency.values()):
            warnings.append(f'{item.get("id")}: 已废止，但未连接新条目')
    return errors, warnings, sources


def write_json(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


BUILD_LOCK_WAIT_S = 150    # 后来的等前一次跑完
BUILD_LOCK_STALE_S = 600   # 锁的进程不在、或超过 10 分钟，判为陈旧锁


def build_lock(root, wait_s=None):
    target = root / 'generated'
    target.mkdir(exist_ok=True)
    return filelock.hold(target / '.build.lock', wait_s=BUILD_LOCK_WAIT_S if wait_s is None else wait_s,
                         stale_s=BUILD_LOCK_STALE_S, label='BUILD_LOCKED', log_path=target / 'lock.log')


def source_changes(root=ROOT):
    """来源相对上次构建的变化：append（只追加）、changed（改了中间）、missing（没了）；外加条目、决定、代码索引有没有变。"""
    path = root / 'generated' / 'manifest.json'
    if not path.exists():
        return None
    manifest = json.loads(path.read_text(encoding='utf-8'))
    out = {'append': [], 'changed': [], 'missing': []}
    for key, meta in manifest.get('sources', {}).items():
        p = Path(key)
        if source_denied(root, p):      # 后来才划成禁区的：不再去读
            continue
        if not p.is_file():
            out['missing'].append(key)
            continue
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest() == meta['sha256']:
            continue
        n = meta.get('bytes', 0)
        if len(data) > n and hashlib.sha256(data[:n]).hexdigest() == meta['sha256']:
            out['append'].append((key, n, len(data)))
        else:
            out['changed'].append(key)
    current = {str(p.resolve()): digest(p) for p in (root / 'entries').rglob('*.md')}
    out['entries_changed'] = current != manifest.get('entries', {})
    current_dec = {str(p.resolve()): digest(p) for p in dec.ddir(root).rglob('*.md') if p.name not in dec.SKIP_FILES} if dec.ddir(root).is_dir() else {}
    out['decisions_changed'] = current_dec != manifest.get('decisions', {})
    current_agi = {str(p.resolve()): digest(p) for p in agi_dec.adir(root).rglob('*.md') if p.name not in agi_dec.SKIP_FILES} if agi_dec.adir(root).is_dir() else {}
    out['agi_decisions_changed'] = current_agi != manifest.get('agi_decisions', {})
    code = root / 'generated' / 'code-index.json'
    out['code_changed'] = (digest(code) if code.is_file() else None) != manifest.get('code_index')
    return out


def freshness(root=ROOT):
    """给人看的变化提示（构建和 doctor 用；查询不调它，免得每次查询都重算所有来源的哈希）。"""
    ch = source_changes(root)
    if ch is None:
        return ['尚未构建索引']
    msgs = [f'来源追加 {to - frm} 字节（构建时进待办，kb.py triage 查看）: {key}' for key, frm, to in ch['append']]
    msgs += [f'来源中间有改动（构建照常；进 kb.py review 待审）: {key}' for key in ch['changed']]
    msgs += [f'来源文件不见了（构建照常；引用它的条目标 source_drift）: {key}' for key in ch['missing']]
    if ch['entries_changed'] or ch['decisions_changed'] or ch.get('agi_decisions_changed') or ch['code_changed']:
        msgs.append('条目、决定记录、agi 决策或代码索引有变化，请重新构建')
    return msgs


def index_stale(root=ROOT):
    """查询时的便宜检查：原件比索引新就提示重建（只看修改时间，不算哈希）。"""
    db = root / 'generated' / 'index.sqlite'
    if not db.is_file():
        return True
    built = db.stat().st_mtime
    skip = dec.SKIP_FILES | agi_dec.SKIP_FILES
    for base in (root / 'entries', dec.ddir(root), agi_dec.adir(root)):
        if base.is_dir():
            for p in base.rglob('*.md'):
                if p.name not in skip and p.stat().st_mtime > built + 1:
                    return True
    return False


PATH_DEFAULTS = {'handover': 'knowledge/handover', 'plans': 'knowledge/plans'}


def project_paths(root=ROOT):
    """交接目录和方案目录在哪：读项目 project.json 的 paths（相对项目根或绝对路径），没配就是 knowledge 下的缺省位置。"""
    proj = Path(root).resolve().parent
    conf = {}
    pj = proj / 'project.json'
    if pj.is_file():
        try:
            data = json.loads(pj.read_text(encoding='utf-8-sig'))
            conf = data.get('paths') if isinstance(data, dict) and isinstance(data.get('paths'), dict) else {}
        except (OSError, ValueError):
            conf = {}
    out = {}
    for name, default in PATH_DEFAULTS.items():
        raw = str(conf.get(name) or default).strip() or default
        q = Path(raw)
        out[name] = q if q.is_absolute() else proj / q
    return out


def _dated(name):
    m = re.search(r'(20\d{6})', name.replace('-', '').replace('_', ''))
    return m.group(1) if m else ''


def paths_overview(root=ROOT):
    """给开工清单第 3 步用：最近一份交接在哪、有哪些方案专题。只列名字，不读内容。"""
    pp = project_paths(root)
    out = {'handover_dir': pp['handover'].as_posix(), 'plans_dir': pp['plans'].as_posix(), 'latest_handover': None, 'latest_handover_files': [], 'plan_topics': []}
    for key in ('handover', 'plans'):
        if source_denied(root, pp[key]):
            out[key + '_error'] = '这个目录在禁区里，没有去看'
            pp[key] = None
    h = pp['handover']
    if h and h.is_dir():
        items = [x for x in h.iterdir() if not x.name.startswith(('_', '.'))]
        if items:
            latest = max(items, key=lambda x: (_dated(x.name), x.stat().st_mtime))
            out['latest_handover'] = latest.as_posix()
            if latest.is_dir():
                out['latest_handover_files'] = sorted(x.name for x in latest.iterdir() if x.is_file())[:12]
    pl = pp['plans']
    if pl and pl.is_dir():
        topics = [x for x in pl.iterdir() if x.is_dir() and not x.name.startswith(('_', '.'))]
        out['plan_topics'] = [x.name for x in sorted(topics, key=lambda x: -x.stat().st_mtime)[:30]]
    return out


def paths_text(root=ROOT):
    o = paths_overview(root)
    lines = [f'交接目录：{o["handover_dir"]}' + (f'（{o["handover_error"]}）' if o.get('handover_error') else '')]
    if o['latest_handover']:
        files = '、'.join(o['latest_handover_files'])
        lines.append(f'  最近一份：{o["latest_handover"]}' + (f'（{files}）' if files else ''))
    elif not o.get('handover_error'):
        lines.append('  还没有交接')
    lines.append(f'方案目录：{o["plans_dir"]}' + (f'（{o["plans_error"]}）' if o.get('plans_error') else ''))
    if o['plan_topics']:
        lines.append('  专题（最近改过的在前）：' + '、'.join(o['plan_topics']))
    elif not o.get('plans_error'):
        lines.append('  还没有专题')
    lines.append('这两个目录的位置在 project.json 的 paths 里配；压缩前自动留的会话账固定在 knowledge/handover/_sessions/。')
    return '\n'.join(lines)


def load_docs(root=ROOT):
    docs = []
    bases = [(root / sub, root) for sub in cfg(root)['doc_dirs']]
    known = {str(b.resolve()).casefold() for b, _ in bases}
    for extra in project_paths(root).values():      # 交接、方案配到别处时，那边的文档同样进索引
        if str(extra.resolve()).casefold() not in known and not source_denied(root, extra):
            bases.append((extra, extra))
    seen = set()
    for base, rel_to in bases:
        if not base.is_dir():
            continue
        for p in sorted(base.rglob('*.md')):
            key = str(p.resolve()).casefold()
            if key in seen:
                continue
            seen.add(key)
            rel_parts = p.relative_to(rel_to).parts
            if any(part.startswith('_') or part.startswith('.') for part in rel_parts):   # _sessions 等留底目录不进索引
                continue
            if source_denied(root, p):
                continue
            try:
                lines = p.read_text(encoding='utf-8-sig', errors='replace').split('\n')[:400]
            except OSError:
                continue
            title = next((l[2:].strip() for l in lines if l.startswith('# ')), p.stem)
            heads = [l.lstrip('#').strip() for l in lines if l.startswith('## ') or l.startswith('### ')][:40]
            rel = p.relative_to(root).as_posix() if rel_to is root else p.resolve().as_posix()
            docs.append({'path': str(p.resolve()), 'rel': rel, 'title': title, 'heads': heads,
                         'control_chars': bool(CONTROL_CHARS.search('\n'.join(lines)))})
    return docs


def decision_item(r, topics=None, root=ROOT):
    """决定记录在索引里的样子（和条目同一套检索）。话题标题和话题别名也进 aliases，方便按话题词查到。"""
    t = (topics or {}).get(r['topic'], {})
    aliases = [r['topic']] + ([t['title']] if t.get('title') else []) + [str(a) for a in t.get('aliases', [])]
    gen = cfg(root).get('decision_generation')
    return {'id': r['id'], 'title': r['title'], 'kind': 'decision-record', 'record_type': 'decision', 'status': r['status'],
            'generations': [gen] if gen else [], 'scope': list(r.get('scope') or []) + [r['topic']], 'aliases': aliases, 'tags': [],
            'coexists_with': [c.get('id') if isinstance(c, dict) else c for c in r.get('coexists_with', [])],
            'updated': (r.get('recorded_at') or '1970-01-01T')[:10], 'sources': [], 'relations': [],
            'body': r.get('body', ''), 'user_quote': r.get('user_quote'), 'topic': r['topic'], 'authority': r.get('authority'),
            'statement': r.get('statement'), 'values': r.get('values'), 'basis': r.get('basis'), 'by': r.get('by'),
            'local_ref': r.get('local_ref'),
            'recorded_at': r.get('recorded_at'), 'said_at': r.get('said_at'), 'superseded_by': r.get('superseded_by', []),
            'supersedes': r.get('supersedes', []), 'decision_expires_at': r.get('expires_at'),
            'legacy_partly': [(x.get('id') or x.get('evidence', '')[:40]) + (f'（{x["what"]}）' if x.get('what') else '')
                              for x in r.get('partially_superseded_by', [])],
            'legacy': r.get('legacy'), 'entry_path': r.get('record_path')}


def agi_decision_item(r, root=ROOT):
    """agi 决策记录在索引里的样子（和条目、决定同一套检索）。"""
    ag = r.get('agent') or {}
    scopes = agi_dec._normalize_scope(r.get('project_scope'))
    aliases = [x for x in (r.get('topic'), ag.get('role'), ag.get('model'), ag.get('run_id'),
                           f'R{ag.get("round")}' if ag.get('round') is not None else '') if x]
    return {
        'id': r['id'], 'title': r['title'], 'kind': 'agi-decision', 'record_type': 'agi-decision',
        'status': r['status'], 'generations': [], 'scope': list(dict.fromkeys(scopes + [r.get('topic', '')])),
        'aliases': list(dict.fromkeys(aliases)), 'tags': [],
        'updated': (r.get('recorded_at') or '1970-01-01T')[:10], 'sources': [], 'relations': [],
        'body': r.get('body', ''), 'topic': r.get('topic'), 'agent': ag,
        'project_scope': r.get('project_scope'), 'trigger': r.get('trigger'),
        'inputs': r.get('inputs', []), 'options': r.get('options', []),
        'chosen': r.get('chosen'), 'rationale': r.get('rationale'), 'criteria': r.get('criteria'),
        'authority': r.get('authority') or {}, 'reversible': r.get('reversible'),
        'outcome': r.get('outcome', []), 'status_history': r.get('status_history', []),
        'links': r.get('links') or {}, 'superseded_by': r.get('superseded_by', []),
        'recorded_at': r.get('recorded_at'), 'entry_path': r.get('record_path'),
    }


def _make_agi_source_checker(root=ROOT):
    agi_cache = {}

    def check_agi_src(label, raw_path, quote):
        st, detail = _check_quote_in_file(root, label, raw_path, quote, agi_cache)
        if st == 'denied':
            return None, detail
        if st == 'ok':
            return None, None
        if st in ('missing', 'mismatch', 'runtime'):
            return f'{label}: {detail[0]}', None
        return detail, None

    return check_agi_src


def _validate_all_with_agi(root=ROOT, drift=None, only=None):
    entries, errors = load_entries(root)
    extra, warnings, sources = validate(entries, root, drift, only)
    errors += extra
    recs, derr = dec.load(root)
    errors += derr
    e2, w2 = dec.validate(recs, dec.load_topics(root), collab=cloudsafe.enabled(Path(root).resolve().parent))
    errors += e2
    warnings += w2
    dec_ids = {r['id'] for r in recs}
    entry_ids = {e.get('id') for e in entries if e.get('id')}
    for item in entries:
        if only is not None and item.get('id') not in only:
            continue
        for did in item.get('decisions', []) or []:
            if did not in dec_ids:
                errors.append(f'{item.get("id")}: decisions 指向不存在的决定 {did}')
    agi_recs, aerr = agi_dec.load(root)
    errors += aerr
    conf = cfg(root)
    ext_dec_ids = agi_dec.load_external_decision_ids(
        root, conf.get('external_decision_roots'), denied_fn=lambda p: source_denied(root, p)
    )
    e3, w3 = agi_dec.validate(
        agi_recs,
        entry_ids=entry_ids,
        decision_ids=dec_ids | ext_dec_ids,
        check_source_fn=_make_agi_source_checker(root),
        only=only,
        living_docs=conf.get('living_docs') or (),
        project_root=Path(root).resolve().parent,
    )
    errors += e3
    warnings += w3
    return entries, recs, agi_recs, errors, warnings, sources


def validate_all(root=ROOT, drift=None, only=None):
    entries, recs, _, errors, warnings, sources = _validate_all_with_agi(root, drift, only)
    return entries, recs, errors, warnings, sources


def build(root=ROOT, lock_wait_s=None):
    """整个构建持锁：两条线同时构建时，后一条等前一条跑完再从头读原件。"""
    with build_lock(root, lock_wait_s):
        return _build_unlocked(root)


def _build_unlocked(root=ROOT):
    policy_start=policy.current(root)
    start = time.perf_counter()
    conf = cfg(root)
    drift = []
    entries, recs, agi_recs, errors, warnings, sources = _validate_all_with_agi(root, drift)
    if errors:
        raise ValueError('\n'.join(errors))
    policy.check(root, entries + recs + agi_recs)
    changes = source_changes(root) or {'append': [], 'changed': []}
    previous_changes = freshness(root)
    with dec.lock(root):
        for key, frm, to in changes['append']:
            dec.note_appended_source(root, key, frm, to)
        cites = {}
        for item in entries:
            for src in item['sources']:
                cites.setdefault(str(src_path(root, src['path']).resolve()), set()).add(item['id'])
        for key in changes.get('changed', []):
            dec.note_changed_source(root, key, sorted(cites.get(key, ())))
        dec.note_drift(root, drift)
    dec.link_entries(root, entries, recs)
    docs = load_docs(root)
    for d in docs:
        if d.get('control_chars'):
            warnings.append(f'[control_chars] {d["rel"]}: 文档{CONTROL_HINT}')
    stamp = now()
    output = root / 'generated'
    code_path = output / 'code-index.json'
    code_index = None
    if source_denied(root,code_path):raise ValueError(policy.BLOCK)
    if code_path.is_file():
        try:
            code_index = json.loads(code_path.read_text(encoding='utf-8'))
        except ValueError:
            warnings.append('code-index.json 读不了，这次索引里没有代码文件')
    tempdb = output / 'index.tmp.sqlite'
    tempdb.unlink(missing_ok=True)
    con = sqlite3.connect(tempdb)
    try:
        topics = dec.load_topics(root)
        items = entries + [decision_item(r, topics, root) for r in recs] + [agi_decision_item(r, root) for r in agi_recs]
        extra = search.build_index(con, items, docs, conf, search.usage_counts(root), code_index)
        policy.stamp(root,con,policy_start,items)
    finally:
        con.close()
    dec.write_current(root)
    agi_dec.write_views(root, agi_recs)
    for rel, text in worklog.index_pages(Path(root).resolve().parent, recs, topics).items():
        dec.write_if_changed(root / rel, text)
    if (root / 'decisions' / 'modules.json').is_file():
        import views
        views.write_views(root, entries, recs)
    manifest = {'schema_version': 3, 'generated_at': stamp, 'entries': {x['entry_path']: x['entry_sha256'] for x in entries},
                'decisions': {str(p.resolve()): digest(p) for p in dec.ddir(root).rglob('*.md') if p.name not in dec.SKIP_FILES} if dec.ddir(root).is_dir() else {},
                'agi_decisions': {str(p.resolve()): digest(p) for p in agi_dec.adir(root).rglob('*.md') if p.name not in agi_dec.SKIP_FILES} if agi_dec.adir(root).is_dir() else {},
                'code_index': digest(code_path) if code_path.is_file() else None,
                'sources': sources, 'stats': {'entries': len(entries), 'decisions': len(recs), 'agi_decisions': len(agi_recs), 'docs': len(docs),
                                              'relations': extra['edges'], 'sources': len(sources),
                                              'code_files': len((code_index or {}).get('files') or {})},
                'warnings': warnings, 'changes_before_build': previous_changes,
                'seconds': round(time.perf_counter() - start, 3)}
    if policy.current(root)!=policy_start:raise ValueError(policy.BLOCK)
    tempdb.replace(output / 'index.sqlite')
    write_json(output / 'manifest.json', manifest)
    result = {k: v for k, v in manifest.items() if k in ('generated_at', 'stats', 'warnings', 'seconds')}
    result['triage_open'] = len(dec.triage(root, entries))
    result['review_open'] = len(review_items(root))
    if drift:
        result['source_drift'] = len(drift)
    return result


def render_graph(root=ROOT):
    search._open(root).close()
    """图谱页（可选，给人看）：需要可视化分析时手动跑 kb.py render，构建不自动生成。"""
    entries, _ = load_entries(root)
    agi_recs, _ = agi_dec.load(root)
    nodes = [{'id': x['id'], 'label': x['title'], 'kind': x['kind'], 'status': x['status'], 'generations': x.get('generations', []), 'path': x['entry_path']}
             for x in entries]
    for r in agi_recs:
        nodes.append({'id': r['id'], 'label': r['title'], 'kind': 'agi-decision', 'status': r['status'],
                      'generations': [], 'path': r['record_path']})
    node_ids = {n['id'] for n in nodes}
    edges = [{'source': x['id'], 'target': r['target'], 'type': r['type'], 'reason': r.get('reason', '')}
             for x in entries for r in x.get('relations', [])]
    graph_entries = list(entries)
    for r in agi_recs:
        links = r.get('links') or {}
        for eid in links.get('entries') or []:
            if eid in node_ids:
                edges.append({'source': r['id'], 'target': eid, 'type': 'decides', 'reason': 'agi 决策关联条目'})
        for eid in links.get('experiments') or []:
            if eid in node_ids:
                edges.append({'source': r['id'], 'target': eid, 'type': 'drives_experiment', 'reason': 'agi 决策驱动实验'})
        for sid in links.get('supersedes') or []:
            if sid in node_ids:
                edges.append({'source': r['id'], 'target': sid, 'type': 'supersedes', 'reason': '推翻旧 agi 决策'})
        graph_entries.append({
            'id': r['id'], 'title': r['title'], 'kind': 'agi-decision', 'status': r['status'],
            'generations': [], 'scope': agi_dec._normalize_scope(r.get('project_scope')) + [r.get('topic', '')],
            'body': r.get('body', ''),
            'sources': [{'heading': '输入依据', 'quote': x.get('quote', ''), 'path': x.get('path', '')} for x in r.get('inputs') or []],
            'code_refs': [],
        })
    graph = {'schema_version': 1, 'generated_at': now(), 'project': cfg(root)['project'], 'nodes': nodes, 'edges': edges, 'entries': graph_entries}
    root_path = Path(root)
    required = (
        root_path / 'tools' / 'render.py',
        root_path / 'tools' / 'viewer.html',
        root_path / 'tools' / 'vendor' / 'manifest.json',
    )
    if not all(p.is_file() for p in required):
        raise SystemExit('图谱页在 kbviz 模块里，没装：ops/module.py install kbviz')
    try:
        from render import render
    except ImportError:
        raise SystemExit('图谱页在 kbviz 模块里，没装：ops/module.py install kbviz')
    return render(root_path, graph)


REVIEW_SOURCE_KINDS = ('appended_source', 'changed_source', 'source_drift', 'note')


def review_items(root=ROOT):
    """来源审阅清单：来源追加、来源中间改动、条目摘录因来源改动找不到。构建从不因为这些停；定期统一审一次、销账。"""
    return [x for x in dec.triage(root) if x['kind'] in REVIEW_SOURCE_KINDS]


def review(root=ROOT, done=None, all_items=False, by=None):
    items = review_items(root)
    if not (done or all_items):
        kinds = {}
        for x in items:
            kinds[x['kind']] = kinds.get(x['kind'], 0) + 1
        return {'open': len(items), 'by_kind': kinds, 'items': items,
                'how': '读完对应来源、改好受影响条目后：kb.py review --done <id ...> --by <谁>，或 --all --by <谁> 全部销账'}
    keys = [x['id'] for x in items] if all_items else list(done)
    unknown = sorted(set(keys) - {x['id'] for x in items})
    if unknown:
        raise ValueError(f'这些不在待审清单里：{unknown}')
    if not (by or '').strip():
        raise ValueError('销账要写 --by（谁审的）')
    with dec.lock(root):
        dec.triage_done(root, keys)
        dec.log_review(root, keys, by)
    return {'done': len(keys), 'by': by, 'left': len(review_items(root))}


def _quote_line(content, source):
    """Match the validated whitespace convention. Refuse to guess between duplicates."""
    quote = norm(source.get('quote') or '')
    if not quote:
        return None, 'empty_quote'
    heading = norm(source.get('heading') or '').lstrip('#').strip()
    # Preserve original offsets across spaces and line breaks. ATX headings may nest.
    sections = []
    stack = []
    fence = None
    # A Markdown code sample can contain strings that look like section headings.
    for match in re.finditer(r'(?m)^ {0,3}(?:(#{1,6})[ \t]+(.+)|([\x60~])\3{2,}.*)$', content):
        text = match[0].lstrip()
        if fence:
            if re.fullmatch(re.escape(fence[0])+'{'+str(len(fence))+r',}[ \t]*',text):
                fence = None
            continue
        if match[3]:
            fence = re.match(re.escape(match[3])+'+',text)[0]
            continue
        level = len(match[1])
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, norm(match[2]).rstrip('#').strip()))
        sections.append((match.start(), any(name == heading for _,name in stack)))
    use_section = bool(heading and sections and str(source.get('path','')).lower().endswith(('.md','.markdown')))
    pattern = r'\s+'.join(re.escape(x) for x in quote.split())
    found = None
    current = -1
    for match in re.finditer('(?='+pattern+')', content):
        while current+1 < len(sections) and sections[current+1][0] <= match.start():
            current += 1
        if use_section and (current < 0 or not sections[current][1]):
            continue
        if found is not None:
            return None, 'ambiguous'
        found = match.start()
    if found is None:
        return None, 'section_or_quote_mismatch' if use_section else 'quote_mismatch'
    return content.count('\n',0,found)+1, None


def locate_sources(item, root=ROOT):
    policy.current(root)
    policy.check(root,[item])
    locations = []
    sources_list = item.get('inputs', []) if (item.get('record_type') == 'agi-decision' or ('inputs' in item and 'sources' not in item)) else item.get('sources', [])
    for source in sources_list:
        result = dict(source, located_line=None)
        result.pop('error',None)
        try:
            path = src_path(root, source['path'])
            policy.path_ok(root,path)
            content = path.read_text(encoding='utf-8-sig')
            line, error = _quote_line(content,source)
            result['located_line'] = line
            if error:
                result['error'] = error
        except (OSError, KeyError, UnicodeError):
            result['error'] = 'source_unavailable'
        locations.append(result)
    return locations


def show(item_id, root=ROOT, as_json=False, count=True):
    started=policy.current(root)
    answer=_show_checked(item_id,root,as_json,count)
    policy.recheck(root,started)
    return answer

def _show_checked(item_id, root=ROOT, as_json=False, count=True):
    """两步取的第二步：一条的全文、出处、关系。打开一次记一笔用量。"""
    item, info = search.payload(root, item_id)
    if item is None:
        raise ValueError(f'{item_id} 不在索引里（id 写错了，或者还没 build）')
    if count:
        search.note_usage(root, item_id, cfg(root)['usage_cooldown_h'])
    locs = locate_sources(item, root)
    if as_json:
        return {**item, 'head': info['head'], 'currency': info['currency'], 'source_locations': locs, 'edges': info['edges']}
    if item.get('record_type') == 'agi-decision':
        text = agi_dec.format_show(item, locs)
        if info['edges']:
            text += '\n\n图谱关系：\n' + '\n'.join(
                f'- {"→" if e["direction"] == "out" else "←"} {e["type"]} {e["other"]}：{e["reason"]}' for e in info['edges']
            )
        return text
    lines = [f'{info["head"]} {item["id"]}', f'# {item["title"]}', '']
    if item.get('record_type') == 'decision':
        lines.append(f'话题：{item.get("topic")}；记录时间：{item.get("recorded_at")}；谁定的：{item.get("by") or item.get("authority")}（authority={item.get("authority")}）')
        if item.get('statement'):
            lines.append(f'正式表述：{item["statement"]}')
        if item.get('values'):
            lines.append(f'涉及的数和适用范围：{item["values"]}')
        if item.get('local_ref'):
            pdir = cloudsafe.private_dir(Path(root).resolve().parent, required=False)
            f = pdir / f'{item["local_ref"]}.md' if pdir else None
            lines.append('原话和语境：' + (f'本机附件 {f.as_posix()}' if f and f.is_file() else '在记录人的电脑上（这台没有本机附件）'))
        if item.get('supersedes'):
            lines.append('覆盖：' + '、'.join(item['supersedes']))
        if item.get('superseded_by'):
            lines.append('被覆盖：' + '、'.join(item['superseded_by']))
    else:
        meta = [f'kind={item["kind"]}', f'status={item["status"]}', f'updated={item["updated"]}']
        meta += [f'{k}={item[k]}' for k in ('durability', 'expires_at', 'valid_until', 'review_by') if item.get(k)]
        lines.append('；'.join(meta) + '；范围：' + '、'.join(item.get('scope', [])))
        if item.get('decisions'):
            lines.append('依据的决定：' + '、'.join(item['decisions']))
    lines += ['', item.get('body', '')]
    if locs:
        lines += ['', '出处：'] + [f'- {s.get("path")}:{s.get("located_line") or "?"}（{s.get("heading")}）“{s.get("quote")}”' + (' [待复核 ' + s['error'] + ']' if s.get('error') else '') for s in locs]
    if info['edges']:
        lines += ['', '关系：'] + [f'- {"→" if e["direction"] == "out" else "←"} {e["type"]} {e["other"]}：{e["reason"]}' for e in info['edges']]
    if item.get('code_refs'):
        lines += ['', '相关代码：'] + [f'- {r.get("path")}' + (f'#{r["symbol"]}' if r.get('symbol') else '') + f'（{r.get("reason", "")}）' for r in item['code_refs']]
    return '\n'.join(lines)


ENTRY_LOCK_STALE_S = 60


def entry_path(entry_id, root=ROOT):
    hits = [p for p in (root / 'entries').rglob(f'{entry_id}.md')]
    return hits[0] if hits else None


def entry_sha(entry_id, root=ROOT):
    """读条目前先记下它的哈希，改完用 entry_put 带回来比对。"""
    p = entry_path(entry_id, root)
    if not p:
        raise ValueError(f'条目 {entry_id} 不存在')
    return {'id': entry_id, 'path': str(p.resolve()), 'sha256': digest(p)}


def entry_put(entry_id, new_text, base_sha=None, create=False, root=ROOT, subdir=None, actor=None, name=None):
    """防覆盖写条目：改已有条目必须带读入时的 sha256，文件在这之间被别人改过就拒绝；新建时同名已存在就拒绝。"""
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', entry_id or ''):
        raise ValueError('条目 id 格式无效')
    raw = new_text.lstrip('﻿').replace('\r\n', '\n')
    if not raw.startswith('---\n') or '\n---\n' not in raw[4:]:
        raise ValueError('新内容必须以 --- 开始 JSON 元数据')
    head = json.loads(raw[4:].split('\n---\n', 1)[0])
    if head.get('id') != entry_id:
        raise ValueError(f'新内容里的 id 是 {head.get("id")}，和 {entry_id} 不一致')
    with filelock.hold(root / 'entries' / '.write.lock', wait_s=20, stale_s=ENTRY_LOCK_STALE_S,
                       label='ENTRY_LOCKED', log_path=root / 'generated' / 'lock.log'):
        current = entry_path(entry_id, root)
        if create:
            if current:
                raise ValueError(f'ENTRY_EXISTS: 条目 {entry_id} 已存在（{current}）；先读它再决定是改还是换名')
            target = root / 'entries' / (subdir or '') / f'{entry_id}.md'
        else:
            if not current:
                raise ValueError(f'条目 {entry_id} 不存在；新建请用 --new')
            if not base_sha:
                raise ValueError('改已有条目必须带 --base-sha（先用 kb.py entry-sha 取）')
            now_sha = digest(current)
            if now_sha != base_sha:
                raise ValueError(f'ENTRY_CHANGED: 条目 {entry_id} 在您读入之后被改过（现在 {now_sha[:12]}，您读的是 {base_sha[:12]}）；'
                                 '重新读，把您的改动合进最新内容再写')
            target = current
        target.parent.mkdir(parents=True, exist_ok=True)
        proj = Path(root).resolve().parent
        if cloudsafe.in_collab(proj, target):
            rel = worklog.rel_of(proj, target)
            _h, _b = raw[4:].split('\n---\n', 1)
            cloudsafe.refuse_if_dirty(_h, rel, '.md', oral=False, root=proj)   # 头部 sources 的摘录要和原文逐字一致，只查字段和路径
            cloudsafe.refuse_if_dirty(_b, rel, root=proj)
        before = None if create else digest(target)
        tmp = target.with_suffix('.md.tmp')
        tmp.write_text(raw, encoding='utf-8', newline='\n')
        tmp.replace(target)
        worklog.log(proj, target, before, digest(target), ('新建条目 ' if create else '修改条目 ') + entry_id,
                    head.get('decisions') or [], tool='kb.py entry-put', actor=actor, name=name)
        return {'id': entry_id, 'path': str(target.resolve()), 'sha256': digest(target)}


def data_report(root=ROOT):
    """装了 data 模块时它的扫描结果（ops/data/report.json）；没装返回 None。"""
    proj = Path(root).resolve().parent
    try:
        pj = json.loads((proj / 'project.json').read_text(encoding='utf-8-sig'))
        d = Path(str((((pj.get('modules') or {}).get('data') or {}).get('config') or {}).get('reports_dir') or 'ops/data'))
        if 'data' not in (pj.get('modules') or {}):
            return None
        f = (d if d.is_absolute() else proj / d) / 'report.json'
        return json.loads(f.read_text(encoding='utf-8')) if f.is_file() else {'items': [], 'at': None}
    except (OSError, ValueError):
        return None


def status_lookup(key=None, root=ROOT):
    """status 页（脚本现场回读出来的配置现行值）。超过时限标为过期。key 写成 data:<id> 时查数据目录（data 模块）。"""
    if key and key.startswith('data:'):
        rep_ = data_report(root)
        if rep_ is None:
            return {'error': '这个项目没装 data 模块'}
        it = next((x for x in rep_.get('items', []) if x.get('id') == key[5:]), None)
        if not it:
            return {'error': f'数据目录报告里没有 {key[5:]}（运行 modules/data/tools/data.py report）', 'report_at': rep_.get('at')}
        return {'id': it['id'], 'path': it['path'], 'codes': it['codes'], 'tier': it.get('tier'), 'access': it.get('access'),
                'bytes': it.get('bytes'), 'latest': it.get('latest'), 'info': it.get('info'), 'report_at': rep_.get('at')}
    conf = cfg(root)
    path = root / 'status' / 'config' / 'flat.json'
    script = conf.get('status_snapshot')
    if script and (root / script).is_file():
        import runpy
        runpy.run_path(str(root / script), run_name='kb_status')['snapshot'](root)
    if not path.is_file():
        return {'error': 'status 页还没生成（knowledge/status/config/flat.json）；配置值请现场回读，不凭记忆'}
    data = json.loads(path.read_text(encoding='utf-8'))
    age = (datetime.now(timezone.utc) - parse_when(data['generated_at'])).total_seconds() / 60
    out = {'generated_at': data['generated_at'], 'age_min': round(age, 1), 'stale': age > conf['status_max_age_min']}
    if out['stale']:
        out['note'] = f'快照已 {age:.0f} 分钟没更新，值可能过时，请现场回读'
    if key:
        k = key.lower()
        out['values'] = {kk: v for kk, v in data['values'].items() if k in kk.lower()}
    else:
        out['keys'] = sorted(data.get('values', {}))
    return out


def show_cmd(root=ROOT):
    return f'python "{Path(root) / "tools" / "kb.py"}" show <id>'


def main():
    parser = argparse.ArgumentParser(description=f'{cfg()["project"]} 知识库')
    parser.add_argument('--as', dest='as_name', help='以哪个名字记协作日志（缺省：环境变量 AGENT_NAME，再缺省 project.json 的 agent_name，再缺省 main）')
    sub = parser.add_subparsers(dest='command', required=True)
    q = sub.add_parser('query', help='检索：每条一行摘要，缺省只出现行的；全文用 show')
    q.add_argument('text')
    q.add_argument('--limit', type=int, default=8)
    q.add_argument('--history', action='store_true', help='连被覆盖、撤回、历史、过期的一起出')
    q.add_argument('--json', action='store_true')
    q.add_argument('--no-expand', action='store_true', help='这次不沿关系外扩')
    q.add_argument('--scope', help='精确限定 scope')
    q.add_argument('--generation', help='限定代际（项目配置了 generations 时用）')
    sh = sub.add_parser('show', help='取一条的全文、出处、关系')
    sh.add_argument('id', nargs='+')
    sh.add_argument('--json', action='store_true')
    b = sub.add_parser('build', help='校验后重建索引和现行决定一览')
    b.add_argument('--if-changed', action='store_true', help='没有任何变化就跳过（给自动构建用）')
    v = sub.add_parser('validate', help='校验条目和决定记录')
    v.add_argument('--only', nargs='+', help='只核对这几条（改完一条后的快速校验）')
    sub.add_parser('doctor', help='校验 + 待办 + 逾期复核')
    sub.add_parser('render', help='生成图谱页 generated/index.html（可选，给人看）')
    d = sub.add_parser('decide', help='记一条决定（时间由工具盖；用户决定必须带原话。装了 collab 模块时 --statement、--values 必填，原话只存本机私有目录）')
    d.add_argument('--topic', required=True, help='话题，例如 pricing/discount；新话题另加 --new-topic')
    d.add_argument('--title', required=True, help='决定本身，一句话')
    d.add_argument('--authority', required=True, choices=sorted(dec.AUTHORITIES))
    d.add_argument('--statement', help='正式表述（装了 collab 模块时必填）：书面语一两句，保留全部数值、单位、条件、范围。'
                                       '语音输入先校正错字，写校正后的理解，保留合理推断')
    d.add_argument('--statement-file', help='从文件读正式表述（有引号或很长时用）')
    d.add_argument('--values', help='涉及的数和适用范围（装了 collab 模块时必填），如 "包邮门槛 99 元；适用全部订单"；没有数写 无')
    d.add_argument('--by', dest='decided_by', help='决定人，写角色不写人名（缺省：user 记“用户”，coordinator 记“总协调”，line 记“执行线”）')
    d.add_argument('--quote', help='用户原话（authority=user 必填，逐字。装了 collab 模块时只写本机私有目录，不进决定记录）')
    d.add_argument('--quote-file', help='从文件读用户原话。原话里有引号或很长时用它：PowerShell 会把中文引号当成字符串边界，直接写在命令行里会被拆坏')
    d.add_argument('--context-file', help='当时语境（装了 collab 模块时用，只存本机私有目录）')
    d.add_argument('--prompt-file', help='提示词（装了 collab 模块时用，只存本机私有目录）')
    d.add_argument('--human', action='store_true', help='人自己运行时加（协作日志记“本人”）；缺省记为 agent')
    d.add_argument('--summary', help='补充说明（正式表述以外的说明）')
    d.add_argument('--basis', help='依据（authority=coordinator/line 必填）')
    d.add_argument('--relayed-by', help='谁转达的')
    d.add_argument('--supersedes', action='append', default=[], help='覆盖的决定 id，可多次')
    d.add_argument('--coexists', action='append', default=[], help='与之并存的现行决定，格式 id:理由，可多次')
    d.add_argument('--partly', action='append', default=[], help='只覆盖旧决定的一部分，格式 id:被覆盖的部分')
    d.add_argument('--entries', action='append', default=[], help='受这条决定约束的条目 id（写进条目的 decisions 字段），可多次')
    d.add_argument('--scope', action='append', default=[])
    d.add_argument('--expires', help='临时决定的到期时间（ISO，带 Z）')
    d.add_argument('--new-topic', help='话题不存在时，用这个标题新建')
    d.add_argument('--topic-alias', action='append', default=[])
    d.add_argument('--said-at', help='用户大概何时说的（自述，另栏保存，不当记录时间）')
    d.add_argument('--background')
    d.add_argument('--impact')
    d.add_argument('--dry-run', action='store_true')
    c = sub.add_parser('classify', help='给未归类的旧决定归话题、标覆盖 / 部分覆盖 / 并存（迁移用）')
    c.add_argument('id')
    c.add_argument('--topic', required=True)
    c.add_argument('--by', required=True, help='谁归的类')
    c.add_argument('--scope', action='append', default=[])
    c.add_argument('--supersedes', action='append', default=[])
    c.add_argument('--partly', action='append', default=[], help='id:被覆盖的部分')
    c.add_argument('--coexists', action='append', default=[], help='id:理由')
    c.add_argument('--new-topic')
    c.add_argument('--topic-alias', action='append', default=[])
    s = sub.add_parser('supersede', help='补记：旧决定被新决定覆盖')
    s.add_argument('old')
    s.add_argument('--by', required=True)
    w = sub.add_parser('withdraw', help='撤回一条决定')
    w.add_argument('id')
    w.add_argument('--reason', required=True)
    w.add_argument('--authority', required=True, choices=sorted(dec.AUTHORITIES))
    w.add_argument('--quote', help='撤回时的原话（装了 collab 模块时只存本机私有目录）')
    w.add_argument('--quote-file')
    w.add_argument('--human', action='store_true')
    mp = sub.add_parser('migrate-private', help='装了 collab 模块的项目用：记录里的原话移到本机私有目录，补正式表述')
    mp.add_argument('--dry-run', action='store_true')
    cc = sub.add_parser('cloudcheck', help='放进协作区前检查文件：口语、原话字段、本机路径、邮箱')
    cc.add_argument('files', nargs='+')
    sc = sub.add_parser('scan', help='和上次快照比，找出不经工具写入的改动（来源未知），记进协作日志')
    sc.add_argument('--json', action='store_true')
    sc.add_argument('--no-record', action='store_true', help='只报，不记日志、不更新快照')
    fd = sub.add_parser('find', help='按文件、人、日期、状态、话题筛决定、协作日志、收件箱、待办（不建库，直接扫数据文件）')
    fd.add_argument('--file')
    fd.add_argument('--by', dest='who', help='人或线的名字、角色')
    fd.add_argument('--since', help='YYYY-MM-DD')
    fd.add_argument('--until', help='YYYY-MM-DD')
    fd.add_argument('--status', help='决定：current/superseded/withdrawn；收件箱：done/blocked/need_decision/failed；待办：todo/done；日志：unknown/backfill')
    fd.add_argument('--topic')
    fd.add_argument('--kind', action='append', choices=['decision', 'log', 'inbox', 'task'])
    fd.add_argument('--limit', type=int, default=40)
    fd.add_argument('--json', action='store_true')
    la = sub.add_parser('log-add', help='事后补登一条协作日志（扫描报了来源未知、或人手改了文件时）')
    la.add_argument('file')
    la.add_argument('--what', required=True)
    la.add_argument('--decision', action='append', default=[])
    la.add_argument('--on-behalf', help='替谁补登（名字或角色）')
    la.add_argument('--human', action='store_true')
    rv = sub.add_parser('review', help='来源审阅清单（来源追加 / 改动 / 摘录找不到）：不挡构建，定期统一审')
    rv.add_argument('--done', nargs='+')
    rv.add_argument('--all', action='store_true')
    rv.add_argument('--by')
    tr = sub.add_parser('triage', help='待办：决定待归类、来源追加待读、条目引用了失效决定')
    tr.add_argument('--done', nargs='+')
    es = sub.add_parser('entry-sha', help='取条目当前哈希（脚本改条目前先取，写回时带上）')
    es.add_argument('id')
    ep = sub.add_parser('entry-put', help='防覆盖写条目：改已有的要带 --base-sha，新建用 --new')
    ep.add_argument('id')
    ep.add_argument('--from', dest='src', required=True, help='新内容文件（完整条目文本）')
    ep.add_argument('--base-sha')
    ep.add_argument('--new', action='store_true')
    ep.add_argument('--subdir')
    st = sub.add_parser('status', help='配置、开关、版本的现行值（status 页）')
    st.add_argument('key', nargs='?')
    ev = sub.add_parser('eval', help='跑检索评测集 eval/queries.json，报命中率')
    ev.add_argument('--compare-expand', action='store_true', help='开和关外扩各跑一遍，对比')
    ev.add_argument('--sweep', action='store_true', help='换几档 min_coverage 各跑一遍，看命中率和误报怎么变（定门槛前用）')
    sub.add_parser('stats', help='检索和用量统计（只有数字）；维护用')
    pa = sub.add_parser('paths', help='交接目录和方案目录在哪、最近一份交接是哪份、有哪些方案专题（开工清单第 3 步用）')
    pa.add_argument('--json', action='store_true')
    ij = sub.add_parser('inject', help='给 UserPromptSubmit hook 用：从 stdin 读 hook 的 JSON，按规则门决定要不要注入')
    ij.add_argument('--reset', nargs='?', const='*', help='清掉“已在上文”的去重表：给会话 id 清一个，不给清全部')
    ad = sub.add_parser('agi-decide', help='记一条智能体自主决策（存放在 knowledge/agi-decisions/，时间由工具盖）')
    ad.add_argument('--from-json', help='从 JSON 文件读入完整决策字段（命令行参数可覆盖）')
    ad.add_argument('--title', help='决策标题（一句话）')
    ad.add_argument('--topic', help='话题，如 exp/lr-schedule')
    ad.add_argument('--slug', help='编号后缀 slug（缺省从 topic 生成）')
    ad.add_argument('--role', help='智能体角色（如 supervisor / executor）')
    ad.add_argument('--model', help='智能体模型名')
    ad.add_argument('--run-id', help='本次自主迭代 run_id')
    ad.add_argument('--round', dest='round_val', help='轮次（整数或字符串）')
    ad.add_argument('--project-scope', action='append', default=[], help='作用范围，可多次')
    ad.add_argument('--trigger', help='触发原因')
    ad.add_argument('--input', action='append', default=[], help='输入依据，格式 path::quote 或 path|quote，可多次')
    ad.add_argument('--inputs-json', help='输入依据 JSON 文件（[{path, quote}]）')
    ad.add_argument('--option', action='append', default=[], help='候选方案，格式 plan::pros::cons 或 plan|pros|cons，可多次')
    ad.add_argument('--options-json', help='候选方案 JSON 文件（[{plan, pros, cons}]）')
    ad.add_argument('--chosen', help='选定的方案')
    ad.add_argument('--rationale', help='选择理由')
    ad.add_argument('--criteria', help='成功判据')
    ad.add_argument('--basis', help='授权依据（总纲或决定说明）')
    ad.add_argument('--user-decision', action='append', default=[], help='关联的用户决定 d-...，可多次')
    rev_grp = ad.add_mutually_exclusive_group()
    rev_grp.add_argument('--reversible', action='store_true', default=None)
    rev_grp.add_argument('--irreversible', action='store_true', default=None)
    ad.add_argument('--status', choices=list(agi_dec.INIT_STATUSES), help='初始状态：提议（默认）或 已执行')
    ad.add_argument('--entry', action='append', default=[], help='关联条目 id，可多次')
    ad.add_argument('--experiment', action='append', default=[], help='关联实验条目 id，可多次')
    ad.add_argument('--supersedes', action='append', default=[], help='推翻的旧 agi 决策 id，可多次')
    ad.add_argument('--body', help='补充正文')
    ad.add_argument('--body-file', help='从文件读补充正文')
    ad.add_argument('--dry-run', action='store_true')
    au = sub.add_parser('agi-update', help='给 agi 决策追加执行结果（outcome）或合法推进状态（不改原有字段）')
    au.add_argument('id')
    au.add_argument('--outcome', help='执行结果摘要')
    au.add_argument('--outcome-file', help='从文件读执行结果摘要')
    au.add_argument('--evidence', action='append', default=[], help='支撑证据路径或条目 id，可多次')
    au.add_argument('--status', choices=list(agi_dec.STATUSES), help='新状态')
    au.add_argument('--reason', help='状态变更原因')
    au.add_argument('--by', help='更新者角色或模型')
    au.add_argument('--superseded-by', help='若被推翻，指向新 agi 决策 id')
    au.add_argument('--link-entry', action='append', default=[], help='补充关联条目 id，可多次')
    au.add_argument('--link-experiment', action='append', default=[], help='补充关联实验 id，可多次')
    aq = sub.add_parser('agi-query', help='按角色、模型、轮次、状态、话题、时间范围、关键词筛选 agi 决策')
    aq.add_argument('keyword', nargs='?', help='关键词')
    aq.add_argument('-k', '--keyword', dest='kw_opt', help='关键词')
    aq.add_argument('--role', help='按角色筛选')
    aq.add_argument('--model', help='按模型筛选')
    aq.add_argument('--run-id', help='按 run_id 筛选')
    aq.add_argument('--round', dest='round_val', help='按轮次筛选')
    aq.add_argument('--status', choices=list(agi_dec.STATUSES), help='按状态筛选')
    aq.add_argument('--topic', help='按话题前缀筛选')
    aq.add_argument('--since', help='YYYY-MM-DD')
    aq.add_argument('--until', help='YYYY-MM-DD')
    aq.add_argument('--limit', type=int, default=40)
    aq.add_argument('--json', action='store_true')
    ash = sub.add_parser('agi-show', help='查看 agi 决策全文、输入依据定位与执行结果历史')
    ash.add_argument('id', nargs='+')
    ash.add_argument('--json', action='store_true')
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        if args.command == 'inject':
            return _inject_cli(args)
        if args.command == 'query':
            started = policy.current(ROOT)
            res = search.query(ROOT, args.text, limit=max(1, min(args.limit, 50)), include_history=args.history, generation=args.generation,
                               scope=args.scope, conf=cfg(), expand=False if args.no_expand else None)
            policy.recheck(ROOT,started)
            if index_stale():
                res['stale_index'] = '原件比索引新，结果可能不全；先运行 kb.py build'
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=1))
            else:
                if res.get('stale_index'):
                    print('注意：' + res['stale_index'])
                print(search.render_text(res, show_cmd()))
            return 0
        if args.command == 'show':
            started = policy.current(ROOT)
            outs = [show(i, as_json=args.json) for i in args.id]
            policy.recheck(ROOT,started)
            print(json.dumps(outs if len(outs) > 1 else outs[0], ensure_ascii=False, indent=1) if args.json else '\n\n----\n\n'.join(outs))
            return 0
        if args.command == 'build':
            result = {'skipped': '没有变化'} if args.if_changed and not policy.stale(ROOT) and not freshness() else build()
        elif args.command == 'validate':
            drift = []
            entries, recs, agi_recs, errors, warnings, sources = _validate_all_with_agi(drift=drift, only=set(args.only) if args.only else None)
            result = {'errors': errors, 'warnings': warnings, 'source_drift': drift,
                      'entries': len(entries), 'decisions': len(recs), 'agi_decisions': len(agi_recs)}
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 1 if errors else 0
        elif args.command == 'doctor':
            drift = []
            entries, recs, agi_recs, errors, warnings, _ = _validate_all_with_agi(drift=drift)
            dec.link_entries(ROOT, entries, recs)
            kinds = {}
            for x in dec.triage(ROOT, entries):
                kinds[x['kind']] = kinds.get(x['kind'], 0) + 1
            result = {'errors': errors, 'warnings': warnings, 'freshness': freshness(), 'triage_open': kinds,
                      'review_open': len(review_items()), 'source_drift': drift, 'overdue_reviews': overdue_reviews(entries)}
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 1 if errors else 0
        elif args.command in ('decide', 'classify', 'supersede', 'withdraw'):
            if getattr(args, 'quote_file', None):
                if args.quote:
                    raise ValueError('--quote 和 --quote-file 只给一个')
                args.quote = Path(args.quote_file).read_text(encoding='utf-8-sig').strip()
            dry = getattr(args, 'dry_run', False)
            before = None if dry else dec.snapshot(ROOT)
            actor = worklog.actor_of(getattr(args, 'human', False))
            rd = lambda f: Path(f).read_text(encoding='utf-8-sig').strip() if f else None   # noqa: E731
            if args.command == 'decide':
                if args.statement_file:
                    args.statement = rd(args.statement_file)
                result = dec.decide(ROOT, topic=args.topic, title=args.title, authority=args.authority, quote=args.quote,
                                    statement=args.statement, values=args.values, by=args.decided_by,
                                    context=rd(args.context_file), prompt_text=rd(args.prompt_file), actor=actor, name=args.as_name,
                                    summary=args.summary, basis=args.basis, relayed_by=args.relayed_by, supersedes=args.supersedes,
                                    coexists=args.coexists, scope=args.scope, expires=args.expires, new_topic=args.new_topic,
                                    topic_aliases=args.topic_alias, said_at=args.said_at, background=args.background,
                                    impact=args.impact, dry_run=dry, partly=args.partly, entries=args.entries)
            elif args.command == 'classify':
                result = dec.classify(ROOT, args.id, topic=args.topic, scope=args.scope, supersedes=args.supersedes, partly=args.partly,
                                      coexists=args.coexists, new_topic=args.new_topic, topic_aliases=args.topic_alias, by=args.by)
            elif args.command == 'supersede':
                result = dec.supersede(ROOT, args.old, args.by, actor=actor, name=args.as_name)
            else:
                result = dec.withdraw(ROOT, args.id, args.reason, args.authority, args.quote, actor=actor, name=args.as_name)
            if not dry:
                rid = result.get('id') or getattr(args, 'id', None) or getattr(args, 'old', None)
                verb = {'decide': '决定', 'classify': '决定归类', 'supersede': '决定覆盖', 'withdraw': '撤回决定'}[args.command]
                ac = dec.autocommit(ROOT, before, f'{verb} {rid}')
                if ac is not None:
                    result['autocommit'] = ac
                result['next'] = '索引还没更新：运行 kb.py build 后才能查到'
        elif args.command == 'review':
            result = review(done=args.done, all_items=args.all, by=args.by)
        elif args.command == 'triage':
            if args.done:
                result = dec.triage_done(ROOT, args.done)
            else:
                entries, _ = load_entries()
                recs, _ = dec.load(ROOT)
                dec.link_entries(ROOT, entries, recs)
                result = {'open': dec.triage(ROOT, entries)}
                rep_ = data_report()
                if rep_:
                    # 现场按决定的现行状态判断，不用等下一次数据扫描
                    st = {r['id']: r.get('status') for r in recs}
                    stale = [{'id': x['id'], 'path': x['path'],
                              'why': '、'.join(f'{d} {({"superseded": "被覆盖", "withdrawn": "撤回"}).get(st.get(d), "不存在")}'
                                              for d in x.get('decision_ids') or [] if st.get(d) != 'current')}
                             for x in rep_.get('items', []) if any(st.get(d) != 'current' for d in x.get('decision_ids') or [])]
                    if stale:
                        result['data_rule_stale'] = stale
        elif args.command == 'entry-sha':
            result = entry_sha(args.id)
        elif args.command == 'entry-put':
            result = entry_put(args.id, Path(args.src).read_text(encoding='utf-8-sig'), args.base_sha, args.new, subdir=args.subdir,
                               name=args.as_name)
        elif args.command == 'migrate-private':
            result = dec.migrate_private(ROOT, dry_run=args.dry_run, name=args.as_name)
            if not args.dry_run:
                result['next'] = '运行 kb.py validate 和 kb.py build'
        elif args.command == 'cloudcheck':
            bad = cloudsafe.check_files(ROOT.parent, args.files)
            for rel, hits in bad.items():
                print(cloudsafe.describe(hits, rel))
            print(f'检查 {len(args.files)} 个文件：' + (f'{len(bad)} 个不能放进协作区。{cloudsafe.REFUSE_TIP}' if bad else '都可以放进协作区'))
            return 1 if bad else 0
        elif args.command == 'scan':
            res = worklog.scan(ROOT.parent, record=not args.no_record, update=not args.no_record, name=args.as_name)
            if not args.json:
                print(worklog.scan_text(res))
                return 0
            result = res
        elif args.command == 'find':
            recs, _ = dec.load(ROOT)
            rows = worklog.find(ROOT.parent, recs, args.file, args.who, args.since, args.until, args.status, args.topic, args.kind)
            if not args.json:
                for r in rows[:args.limit]:
                    print(f'[{r["kind"]}] {(r.get("at") or "")[:16]} {r.get("id")}｜{r["text"]}')
                print(f'共 {len(rows)} 条' + (f'，只列前 {args.limit} 条' if len(rows) > args.limit else '') if rows else '未命中')
                return 0
            result = rows[:args.limit]
        elif args.command == 'log-add':
            result = worklog.backfill(ROOT.parent, args.file, args.what, args.decision, args.on_behalf, args.human, args.as_name)
        elif args.command == 'status':
            result = status_lookup(args.key)
        elif args.command == 'render':
            result = {'page': str(render_graph())}
        elif args.command == 'eval':
            if args.sweep:
                print(search.sweep_text(ROOT, cfg()))
                return 0
            if args.compare_expand:
                off, on = search.evaluate(ROOT, cfg(), expand=False), search.evaluate(ROOT, cfg(), expand=True)
                result = {'关外扩': {k: v for k, v in off.items() if k != 'misses'}, '开外扩': {k: v for k, v in on.items() if k != 'misses'},
                          '开外扩后仍未命中': on['misses']}
            else:
                result = search.evaluate(ROOT, cfg())
        elif args.command == 'stats':
            result = search.stats(ROOT)
        elif args.command == 'paths':
            if not args.json:
                print(paths_text())
                return 0
            result = paths_overview()
        elif args.command == 'agi-decide':
            payload = json.loads(Path(args.from_json).read_text(encoding='utf-8-sig')) if args.from_json else {}
            for k in ('title', 'topic', 'trigger', 'chosen', 'rationale', 'criteria', 'status'):
                v = getattr(args, k, None)
                if v is not None:
                    payload[k] = v
            if args.body_file:
                payload['body'] = Path(args.body_file).read_text(encoding='utf-8-sig')
            elif args.body is not None:
                payload['body'] = args.body
            if args.project_scope:
                payload['project_scope'] = args.project_scope
            ag = dict(payload.get('agent') or {})
            for k, attr in (('role', 'role'), ('model', 'model'), ('run_id', 'run_id')):
                if getattr(args, attr, None) is not None:
                    ag[k] = getattr(args, attr)
            if args.round_val is not None:
                ag['round'] = int(args.round_val) if args.round_val.isdigit() else args.round_val
            if ag:
                payload['agent'] = ag
            if args.inputs_json:
                payload['inputs'] = json.loads(Path(args.inputs_json).read_text(encoding='utf-8-sig'))
            elif args.input:
                parsed_in = []
                for raw_in in args.input:
                    sep = '::' if '::' in raw_in else ('|' if '|' in raw_in else None)
                    if not sep:
                        raise ValueError(f'--input 须写成 path::quote 或 path|quote：{raw_in}')
                    p_str, q_str = raw_in.split(sep, 1)
                    parsed_in.append({'path': p_str.strip(), 'quote': q_str.strip()})
                payload['inputs'] = parsed_in
            if args.options_json:
                payload['options'] = json.loads(Path(args.options_json).read_text(encoding='utf-8-sig'))
            elif args.option:
                parsed_opt = []
                for raw_opt in args.option:
                    sep = '::' if '::' in raw_opt else '|'
                    parts = [x.strip() for x in raw_opt.split(sep, 2)]
                    parsed_opt.append({'plan': parts[0], 'pros': parts[1] if len(parts) > 1 else '', 'cons': parts[2] if len(parts) > 2 else ''})
                payload['options'] = parsed_opt
            auth = dict(payload.get('authority') or {})
            if args.basis is not None:
                auth['basis'] = args.basis
            if args.user_decision:
                auth['user_decisions'] = args.user_decision
            elif 'user_decisions' not in auth:
                auth['user_decisions'] = []
            if auth:
                payload['authority'] = auth
            if args.reversible:
                payload['reversible'] = True
            elif args.irreversible:
                payload['reversible'] = False
            links = dict(payload.get('links') or {})
            if args.entry:
                links['entries'] = args.entry
            if args.experiment:
                links['experiments'] = args.experiment
            if args.supersedes:
                links['supersedes'] = args.supersedes
            if links:
                payload['links'] = links
            conf = cfg(ROOT)
            result = agi_dec.decide(
                ROOT,
                payload,
                slug=args.slug,
                dry_run=args.dry_run,
                check_source_fn=_make_agi_source_checker(ROOT),
                external_decision_roots=conf.get('external_decision_roots'),
                denied_fn=lambda p: source_denied(ROOT, p),
            )
            if not args.dry_run:
                result['next'] = '索引还没更新：运行 kb.py build 后才能查到'
        elif args.command == 'agi-update':
            out_txt = Path(args.outcome_file).read_text(encoding='utf-8-sig').strip() if args.outcome_file else args.outcome
            result = agi_dec.update(ROOT, args.id, outcome=out_txt, evidence=args.evidence, new_status=args.status,
                                    reason=args.reason, by=args.by, superseded_by=args.superseded_by,
                                    add_entries=args.link_entry, add_experiments=args.link_experiment)
            result['next'] = '索引还没更新：运行 kb.py build 后才能查到'
        elif args.command == 'agi-query':
            kw = args.kw_opt if args.kw_opt is not None else args.keyword
            hits = agi_dec.query(ROOT, role=args.role, model=args.model, run_id=args.run_id, round_val=args.round_val,
                                 status=args.status, topic=args.topic, since=args.since, until=args.until,
                                 keyword=kw, limit=max(1, min(args.limit, 200)))
            if args.json:
                result = hits
            else:
                print(agi_dec.format_query(hits))
                return 0
        elif args.command == 'agi-show':
            outs = [agi_dec.show_record(ROOT, i, as_json=args.json, locate_fn=lambda r: locate_sources(r, ROOT)) for i in args.id]
            print(json.dumps(outs if len(outs) > 1 else outs[0], ensure_ascii=False, indent=1) if args.json else '\n\n----\n\n'.join(outs))
            return 0
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        print(f'KB_ERROR: {exc}', file=sys.stderr)
        return 1



def read_host_event(expected, root):
    import importlib.util
    location = Path(root) / ".synapse" / "host_protocol.py"
    if not location.is_file():
        raise ValueError("neutral host protocol unavailable")
    spec = importlib.util.spec_from_file_location("synapse_host_protocol", location)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_event(expected, root)

def _inject_cli(args):
    """hook 入口：任何错误都静默放过（退出码 0、不输出），不能因为知识库的问题挡住用户说话。"""
    try:
        if args.reset:
            search.reset_seen(ROOT, None if args.reset == '*' else args.reset)
            return 0
        hook = read_host_event('user.prompt', ROOT.parent)
        started=policy.current(ROOT)
        text, reason = search.inject(ROOT, hook, cfg(), show_cmd())
        policy.recheck(ROOT,started)
        search.bump_stat(ROOT, reason)
        if text:
            print(text)
    except Exception as exc:    # noqa: BLE001
        try:
            search.bump_stat(ROOT, 'error')
            print(f'kb inject: {exc}', file=sys.stderr)
        except Exception:       # noqa: BLE001
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
