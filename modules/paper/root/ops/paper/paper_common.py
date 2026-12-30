"""paper 模块共享配置与只读辅助库（纯 Python 标准库，零网络请求）。"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

sys.dont_write_bytecode = True

DEFAULT_CONFIG = {
    'paper_dir': 'paper',
    'latex_dir': 'paper/latex',
    'figures_dir': 'paper/latex/figures',
    'tables_dir': 'paper/latex/tables',
    'build_dir': 'paper/build',
    'reviews_dir': 'paper/reviews',
    'deliverables_dir': 'paper/deliverables',
    'results_db': 'auto/results.sqlite',
    'hypotheses_pool': 'auto/hypotheses.jsonl',
    'min_confirmed_claims': 3,
    'min_retro_rounds': 1,
    'require_repro_verified': True,
    'only_confirmed_in_main': True,
    'allow_preliminary_in_main': False,
    'max_review_rounds': 3,
    'models': {
        'propose_and_outline': '',
        'self_review': '',
        'self_review_alt': '',
        'draft_en': '',
        'revise_en': '',
        'report_zh_and_figures': '',
        'require_cross_family_review': True,
    },
    'bib_verify': {
        'mode': 'offline_draft_then_once_readonly_verify',
        'executor': 'coordinator',
        'allowed_executors': ['coordinator', 'independent_verifier', 'owner_local_bib'],
        'allowed_sources': ['CrossRef', 'arXiv', 'Semantic Scholar'],
        'require_owner_approval': True,
        'auto_fetch': False,
    },
    'external_review_hook': {
        'enabled': False,
        'provider': 'none',
        'require_owner_trigger': True,
        'trigger_keyword': '审稿',
        'require_layer_a_pass': True,
        'max_external_rounds': 2,
    },
}


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def find_project_root(start=None):
    cur = Path(start or __file__).resolve()
    if cur.is_file():
        cur = cur.parent
    for p in (cur, *cur.parents):
        if (p / 'project.json').is_file():
            return p
    return Path.cwd().resolve()


def _deep_merge(base, extra):
    out = json.loads(json.dumps(base))
    if not isinstance(extra, dict):
        return out
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_project_config(project_root):
    pj = Path(project_root) / 'project.json'
    if not pj.is_file():
        return {}
    try:
        data = json.loads(pj.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_paper_config(project_root):
    pj = load_project_config(project_root)
    mod_cfg = ((pj.get('modules') or {}).get('paper') or {}).get('config') or {}
    config = _deep_merge(DEFAULT_CONFIG, mod_cfg)
    models = config.get('models') or {}
    if not isinstance(models, dict):
        raise ValueError('INVALID_MODEL_CONFIG')
    if any(isinstance(value, str) and value.strip() and model_family(value) == 'unknown' for value in models.values()):
        raise ValueError('ALLOWED_MODEL_CONFIG: registered source family required; no automatic fallback')
    return config


def project_python(project_root):
    pj = load_project_config(project_root)
    return str(pj.get('python') or sys.executable)


def resolve_path(project_root, raw_path):
    p = Path(str(raw_path))
    return p.resolve() if p.is_absolute() else (Path(project_root).resolve() / p).resolve()


def rel_posix(project_root, path):
    p = Path(path).resolve()
    try:
        return p.relative_to(Path(project_root).resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def write_text_atomic(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(text, encoding='utf-8', newline='\n')
    os.replace(tmp, p)


def write_json_atomic(path, obj):
    write_text_atomic(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 18), b''):
            h.update(chunk)
    return h.hexdigest()


def model_family(model_name):
    """Resolve registered source families; unregistered values remain unknown."""
    s = str(model_name or '').strip().lower()
    if not s:
        return 'unknown'
    canonical = {'openai':'openai', 'codex':'openai', 'google':'google', 'agy':'google',
                 'deepseek':'deepseek', 'dsh':'deepseek', 'local':'local',
                 'qwen':'qwen', 'llama':'llama', 'mistral':'mistral'}
    explicit = re.split(r'[:/]', s, maxsplit=1)
    if len(explicit) == 2 and explicit[0] in canonical and explicit[1].strip():
        return canonical[explicit[0]]
    prefixes = {'gpt':'openai', 'codex':'openai', 'gemini':'google',
                'neon':'google', 'carbon':'google', 'flash':'google', 'deepseek':'deepseek',
                'dsh':'deepseek', 'qwen':'qwen', 'llama':'llama', 'mistral':'mistral'}
    for prefix, family in prefixes.items():
        if re.match(re.escape(prefix) + r'(?:[-_./:]|$)', s):
            return family
    if re.match(r'o[134](?:[-_./:]|$)', s):
        return 'openai'
    return 'unknown'


def is_cross_family(model_a, model_b):
    fa, fb = model_family(model_a), model_family(model_b)
    if fa not in {'openai','google','deepseek','local','qwen','llama','mistral'} or fb not in {'openai','google','deepseek','local','qwen','llama','mistral'}:
        return False, fa, fb
    return fa != fb, fa, fb


def connect_db(db_path):
    p = Path(db_path)
    if not p.is_file():
        raise FileNotFoundError(f'结果库不存在：{p.as_posix()}')
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    return con


def _table_exists(con, name):
    row = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def fetch_claims(db_path):
    con = connect_db(db_path)
    try:
        if not _table_exists(con, 'claims'):
            return []
        rows = con.execute('SELECT * FROM claims ORDER BY claim_id').fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d['evidence_runs'] = json.loads(d.get('evidence_runs') or '[]')
            d['metric_keys'] = json.loads(d.get('metric_keys') or '[]')
            d['repro_verified'] = bool(d.get('repro_verified'))
            out.append(d)
        return out
    finally:
        con.close()


def fetch_runs(db_path):
    con = connect_db(db_path)
    try:
        if not _table_exists(con, 'runs'):
            return []
        return [dict(r) for r in con.execute('SELECT * FROM runs ORDER BY iter_num, run_id').fetchall()]
    finally:
        con.close()


def fetch_negatives(db_path):
    con = connect_db(db_path)
    try:
        if not _table_exists(con, 'negatives'):
            return []
        return [dict(r) for r in con.execute('SELECT * FROM negatives ORDER BY neg_id').fetchall()]
    finally:
        con.close()


def fetch_metrics(db_path):
    con = connect_db(db_path)
    try:
        if not _table_exists(con, 'metrics'):
            return []
        return [dict(r) for r in con.execute('SELECT * FROM metrics ORDER BY id').fetchall()]
    finally:
        con.close()
