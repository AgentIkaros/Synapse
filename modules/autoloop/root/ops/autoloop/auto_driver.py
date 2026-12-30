"""通用自主迭代研究调度脚本（仅调度，不含具体项目实验逻辑，只用 Python 标准库）。

核心能力（向后兼容 v1.0 状态文件、目录布局与 CLI 参数）：
- 假设池与优先级调度（hyp_pool.py）：支持多来源假设、依赖阻塞与 write_scope 冲突判定；
- 受控并行分支（git worktree 隔离）：缺省最多 2 分支（硬上限 3），均分 CPU 线程，串行交监督汇聚；
- 结构化结果库（results_db.py，SQLite）+ 定长上下文摘要（<= 8000 字）；
- 五道机械硬门禁（gate.py：时间闸/写边界/数字零偏差/切分契约/静态反作弊），仅 G-NUM 失败支持 1 次轻重试；
- 独立复现关卡（repro_runner.py）：结论升格 confirmed 前必须由另一分支或另一种子复现；
- 预算护栏（单脚本默认 15 min、--probe 探针 2 min、单轮 90 min）、边际收益递减停机与二期“转写论文”钩子。
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import ext_repo  # noqa: E402
import gate as gate_mod  # noqa: E402
import hyp_pool  # noqa: E402
import results_db  # noqa: E402

DRIVER_VERSION = '3.1.0'
DEFAULT_AGY = os.environ.get('AGY_BIN', 'agy')
DEFAULT_AUDIT = os.environ.get('AGY_AUDIT_SCRIPT', '')
DEFAULT_SUP_MODEL = ''
DEFAULT_EXE_MODEL = ''
MAX_GRACE_HOURS = 4.0
GRACE_RATIO = 0.10

DEFAULT_ROUND_MAX_MIN = 90
DEFAULT_SCRIPT_MAX_MIN = 15
DEFAULT_PROBE_MAX_MIN = 2
DEFAULT_MAX_BRANCHES = 2
HARD_MAX_BRANCHES = 3
DEFAULT_CPU_THREADS = 2  # 本地演练示例，按项目预算再配置
DEFAULT_PORTFOLIO_EVAL_EVERY = 3
BELOW_NORMAL = 0x00004000 if os.name == 'nt' else 0
DEFAULT_RETRO_EVERY = 4
DEFAULT_DIMINISHING_PATIENCE = 2
DEFAULT_MIN_CONFIRMED_FOR_PAPER = 3
NUM_RETRY_MAX_MIN = 10
DEFAULT_SUMMARY_FILE = '结论汇总.md'
PILOT_SUMMARY_FILE = '试点结论汇总.md'
SUMMARY_GENERATED_MARKER = '由 results_db.py 生成'

STALE_LIVE_KEYS = ('dry_run', '预览轮次', '审计', '最近问题', '停止原因')
_SYNC_LOCK = threading.Lock()


def now_str():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def ts_str(epoch):
    return dt.datetime.fromtimestamp(epoch).strftime('%Y-%m-%d %H:%M:%S')


def calc_grace_seconds(hours):
    """延长上限：计划时长的 10%，且最多 4 小时。"""
    h = max(0.0, float(hours))
    return min(h * 3600.0 * GRACE_RATIO, MAX_GRACE_HOURS * 3600.0)


def clamp_max_branches(requested, hard_cap=HARD_MAX_BRANCHES):
    cap = max(1, min(int(hard_cap), HARD_MAX_BRANCHES))
    return max(1, min(int(requested), cap))


def find_project_root(start=None):
    cur = Path(start or __file__).resolve()
    if cur.is_file():
        cur = cur.parent
    for p in (cur, *cur.parents):
        if (p / 'project.json').is_file():
            return p
    return Path.cwd().resolve()


def load_project_config(project_root):
    pj = Path(project_root) / 'project.json'
    if not pj.is_file():
        return {}
    try:
        return json.loads(pj.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def build_settings(project_root, artifacts_dir, template_path=None, extra_write_roots=()):
    """仅预览待核写入路径，不作为真实授权。"""
    project_root = Path(project_root).resolve()
    artifacts_dir = Path(artifacts_dir).resolve()
    tpl_file = Path(template_path) if template_path else (HERE / 'agy_settings_template.json')
    data = json.loads(tpl_file.read_text(encoding='utf-8-sig'))
    perms = data.setdefault('permissions', {})
    allow = [x for x in perms.get('allow', []) if '{{' not in str(x)]
    write_rules = [f'write_file({project_root.as_posix()})']
    if artifacts_dir != project_root and not artifacts_dir.is_relative_to(project_root):
        write_rules.append(f'write_file({artifacts_dir.as_posix()})')
    for extra in extra_write_roots or ():
        write_rules.append(f'write_file({Path(extra).resolve().as_posix()})')
    for wr in write_rules:
        if wr not in allow:
            allow.append(wr)
    perms['allow'] = allow
    return data


def write_json_atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, path)


def append_jsonl(log_path, rec):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    row = dict(rec)
    row.setdefault('t', now_str())
    with open(log_path, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def clean_live_state(state):
    """正式启动时清理历史残留的空跑字段、旧审计错误与旧告警。"""
    cleaned = dict(state or {})
    for k in STALE_LIVE_KEYS:
        cleaned.pop(k, None)
    return cleaned



def require_permitted_host(executable, *models):
    """Accept explicit registered host/model families; never infer or substitute."""
    allowed_bins = {'agy', 'agy.exe', 'agy.cmd', 'agy.bat'}
    if Path(str(executable)).name.casefold() not in allowed_bins:
        raise ValueError("UNREGISTERED_HOST: configure an explicitly supported execution adapter")
    families = ('gpt', 'codex', 'gemini', 'neon', 'carbon', 'flash', 'deepseek', 'dsh', 'qwen', 'llama', 'mistral')
    named = {'openai', 'codex', 'google', 'agy', 'deepseek', 'dsh', 'local', 'qwen', 'llama', 'mistral'}
    for value in models:
        model = str(value).strip().casefold()
        if not model or model.startswith('preview-'):
            continue
        prefix = re.split(r'[:/]', model, maxsplit=1)
        explicit = len(prefix) == 2 and prefix[0] in named and bool(prefix[1].strip())
        if not explicit and not any(re.match(re.escape(family)+r'(?:[-_./:]|$)', model) for family in families):
            raise ValueError("UNREGISTERED_MODEL_FAMILY: explicit allowed family required; no automatic fallback")

def build_agy_cmd(agy_bin, prompt, model, timeout_min, settings_path, remote_control=True):
    require_permitted_host(agy_bin, model)
    cmd = [
        str(agy_bin),
        '-p', prompt,
        '--model', model,
        '--output-format', 'json',
        '--print-timeout', f'{int(max(1, timeout_min))}m',
        '--disable-slash-commands',
    ]
    if remote_control:
        cmd.append('--remote-control')
    cmd += ['--settings', str(settings_path)]
    return cmd


def did_real_work(rec, required_files, audit_ok):
    """按 Google Antigravity CLI 调用手册四重核验：非仅看退出码，需无 auto-denied、产物落盘非空且隐私审计通过。"""
    if not rec or rec.get('exit') != 0 or rec.get('denied'):
        return False
    if str(rec.get('status') or '').upper() == 'ERROR':
        return False
    if not audit_ok:
        return False
    for f in required_files or ():
        p = Path(f)
        if not p.is_file() or p.stat().st_size == 0:
            return False
    return True


def audit_session(conv_id, audit_script, python_exe=sys.executable):
    if not conv_id:
        return False, '无会话 id'
    script = Path(audit_script)
    if not script.is_file():
        return False, f'审计脚本不存在：{script.as_posix()}'
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    try:
        p = subprocess.run(
            [str(python_exe), '-X', 'utf8', str(script), str(conv_id)],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            env=env,
            timeout=600,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f'审计进程异常：{exc}'
    out_s = p.stdout or ''
    err_s = p.stderr or ''
    ok = p.returncode == 0 and ('命中私密路径 0 条' in out_s)
    detail = (out_s.strip() or err_s.strip() or f'exit={p.returncode}')[-300:]
    return ok, detail


def run_agy(role, model, prompt, timeout_min, tag, *, agy_bin, settings_path, project_root, artifacts_dir,
            log_path, remote_control=True, extra_env=None):
    out = Path(artifacts_dir) / '_agy' / f'{tag}_out.json'
    err = Path(artifacts_dir) / '_agy' / f'{tag}_err.txt'
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_agy_cmd(agy_bin, prompt, model, timeout_min, settings_path, remote_control=remote_control)
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    if extra_env:
        env.update({str(k): str(v) for k, v in extra_env.items()})
    t0 = time.time()
    with open(out, 'w', encoding='utf-8') as fo, open(err, 'w', encoding='utf-8') as fe:
        env.setdefault('OMP_NUM_THREADS', '1')
        env.setdefault('MKL_NUM_THREADS', '1')
        p = subprocess.run(cmd, cwd=str(project_root), env=env, stdout=fo, stderr=fe, timeout=int(timeout_min) * 60 + 600,
                           creationflags=BELOW_NORMAL)
    secs = round(time.time() - t0)
    try:
        d = json.loads(out.read_text(encoding='utf-8'))
    except Exception:
        d = {}
    resp = d.get('response') or ''
    errtxt = err.read_text(encoding='utf-8', errors='replace')
    denied = ('auto-denied' in resp) or ('auto-denied' in errtxt) or ('no output produced' in errtxt)
    rec = {
        'role': role,
        'tag': tag,
        'model': model,
        'exit': p.returncode,
        'status': d.get('status'),
        'secs': secs,
        'conv': d.get('conversation_id'),
        'denied': denied,
        'tail': resp[-600:],
    }
    append_jsonl(log_path, rec)
    return rec


# ---------------------------------------------------------------- worktree 隔离与并行调度

def is_git_repo(project_root):
    root = Path(project_root)
    if not (root / '.git').exists():
        return False
    try:
        p1 = subprocess.run(['git', '-C', str(root), 'rev-parse', '--is-inside-work-tree'], capture_output=True, timeout=15)
        p2 = subprocess.run(['git', '-C', str(root), 'rev-parse', '--verify', 'HEAD'], capture_output=True, timeout=15)
        return p1.returncode == 0 and p2.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def create_branch_worktree(project_root, artifacts_dir, branch_tag):
    """在 <artifacts>/_worktrees/<branch_tag> 拉出独立 detached worktree 隔离分支写入。"""
    wt_root = Path(artifacts_dir).resolve() / '_worktrees' / branch_tag
    wt_root.parent.mkdir(parents=True, exist_ok=True)
    if wt_root.exists():
        remove_branch_worktree(project_root, wt_root)
    p = subprocess.run(
        ['git', '-C', str(Path(project_root).resolve()), 'worktree', 'add', '--detach', str(wt_root), 'HEAD'],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=60,
    )
    if p.returncode != 0:
        raise RuntimeError(f'创建 worktree 失败（{branch_tag}）：{(p.stderr or p.stdout).strip()}')
    return wt_root


def remove_branch_worktree(project_root, wt_path):
    """安全回收独立 worktree（使用 git worktree remove，不做递归 rm）。"""
    wt = Path(wt_path)
    root = Path(project_root).resolve()
    if wt.exists():
        subprocess.run(
            ['git', '-C', str(root), 'worktree', 'remove', '--force', str(wt)],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=60,
        )
    subprocess.run(['git', '-C', str(root), 'worktree', 'prune'], capture_output=True, timeout=30)


def _infer_main_project_root(main_artifacts_dir, artifacts_rel):
    """由主产物目录与相对产物路径反推主项目根目录（用于旧版 4 参数调用回拷 agi-decisions）。"""
    art_dir = Path(main_artifacts_dir).resolve()
    rel_str = str(artifacts_rel or '').strip().replace('\\', '/').strip('/')
    if not rel_str:
        return art_dir
    rel_p = Path(rel_str)
    if rel_p.is_absolute() or '..' in rel_p.parts:
        return None
    parts = rel_p.parts
    if len(art_dir.parts) >= len(parts):
        tail = tuple(x.casefold() for x in art_dir.parts[-len(parts):])
        want = tuple(x.casefold() for x in parts)
        if tail == want:
            cur = art_dir
            for _ in parts:
                cur = cur.parent
            return cur
    return None


def sync_branch_artifacts(wt_root, main_artifacts_dir, artifacts_rel, iter_branch_name,
                          *, main_project_root=None):
    """把分支 worktree 内产出的独立 iter_NN_bK/ 目录与新建的 knowledge/agi-decisions/** 同步回主工作区。

    - iter_NN_bK/：同步该分支专属产物目录；
    - knowledge/agi-decisions/**：只补主工作区尚不存在的新文件，绝不覆盖已有决策记录。
    """
    wt_root = Path(wt_root)
    src = wt_root / artifacts_rel / iter_branch_name
    dst = Path(main_artifacts_dir) / iter_branch_name
    copied = []
    if src.is_dir():
        for p in sorted(src.rglob('*')):
            if p.is_file():
                rel = p.relative_to(src)
                target = dst / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, target)
                copied.append(target.as_posix())

    main_root = (
        Path(main_project_root).resolve()
        if main_project_root is not None
        else _infer_main_project_root(main_artifacts_dir, artifacts_rel)
    )
    src_agi = wt_root / 'knowledge' / 'agi-decisions'
    if main_root is not None and src_agi.is_dir():
        dst_agi = main_root / 'knowledge' / 'agi-decisions'
        for p in sorted(src_agi.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(src_agi)
            target = dst_agi / rel
            with _SYNC_LOCK:
                if target.exists():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, target)
            copied.append(target.as_posix())
    return copied


def plan_iteration_branches(project_root, artifacts_dir, it_num, *, max_branches=DEFAULT_MAX_BRANCHES,
                            hard_cap=HARD_MAX_BRANCHES, cpu_threads_total=DEFAULT_CPU_THREADS,
                            external_ready=()):
    """按假设池与 git 能力决定本轮单线或受控并行分支计划（无假设池或仅 1 项时退化为 v1 单目录布局）。"""
    pool_path = Path(artifacts_dir) / 'hypotheses.jsonl'
    eff_max = clamp_max_branches(max_branches, hard_cap=hard_cap)
    pool = hyp_pool.load_pool(pool_path) if pool_path.is_file() else []
    port_path = Path(artifacts_dir) / 'portfolio.json'
    if port_path.is_file():
        # v3：配额感知选批（方向权重、槽位配额、经验修正、两分支 cpu_procs 之和 <= cpu_threads_total）
        batch = hyp_pool.pick_batch_v3(pool, max_branches=eff_max, hard_cap=hard_cap, satisfied_externals=external_ready,
                                       portfolio=hyp_pool.load_portfolio(port_path), cpu_total=int(cpu_threads_total))
    else:
        batch = hyp_pool.pick_batch(pool, max_branches=eff_max, hard_cap=hard_cap, satisfied_externals=external_ready)

    if len(batch) <= 1:
        return [{
            'branch_name': 'main',
            'iter_name': f'iter_{it_num:02d}',
            'hyp': batch[0] if batch else None,
            'write_scope': (batch[0].get('write_scope') or []) if batch else [],
            'use_worktree': False,
            'threads': max(1, int(cpu_threads_total)),
        }]

    if not is_git_repo(project_root):
        # 非 git 仓库无法用 worktree 隔离，安全退化为单分支运行最高优假设
        top = batch[0]
        return [{
            'branch_name': 'main',
            'iter_name': f'iter_{it_num:02d}',
            'hyp': top,
            'write_scope': top.get('write_scope') or [],
            'use_worktree': False,
            'threads': max(1, int(cpu_threads_total)),
            'fallback_note': '非 git 仓库，自动退化为单分支运行',
        }]

    threads_each = max(1, int(cpu_threads_total) // len(batch))
    plans = []
    for idx, h in enumerate(batch, 1):
        plans.append({
            'branch_name': f'b{idx}',
            'iter_name': f'iter_{it_num:02d}_b{idx}',
            'hyp': h,
            'write_scope': h.get('write_scope') or [],
            'use_worktree': True,
            'threads': threads_each,
        })
    return plans


# ---------------------------------------------------------------- 停止条件与二期转写作钩子

def run_paper_readiness_hook(*, project_root, artifacts_dir, db_path, pool_path, min_confirmed,
                             repro_required, paper_hook_cfg, python_exe=sys.executable):
    """检查转写论文成熟度并触发二期钩子（严禁自动起草论文，仅输出立项钩子并待用户拍板）。"""
    cfg = dict(paper_hook_cfg or {})
    if cfg.get('enabled') is False:
        return {'ready': False, 'disabled': True}

    project_root = Path(project_root).resolve()
    artifacts_dir = Path(artifacts_dir).resolve()
    gate_rel = str(cfg.get('gate_script') or 'ops/paper/paper_gate.py')
    gate_script = Path(gate_rel) if Path(gate_rel).is_absolute() else (project_root / gate_rel)
    proposal_rel = str(cfg.get('proposal_out') or 'paper/PROPOSAL.md')
    proposal_path = Path(proposal_rel) if Path(proposal_rel).is_absolute() else (project_root / proposal_rel)

    if gate_script.is_file():
        # 二期 modules/paper 已安装：优先调用外部 paper_gate.py check
        p = subprocess.run(
            [str(python_exe), '-X', 'utf8', str(gate_script), 'check', '--db', str(db_path)],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=120,
        )
        try:
            maturity = json.loads(p.stdout or '{}')
        except ValueError:
            maturity = {'ready': p.returncode == 0, 'raw': (p.stdout or p.stderr)[-300:]}
        maturity.setdefault('ready', p.returncode == 0)
        maturity['hook_provider'] = gate_script.as_posix()
    else:
        # 一期内置成熟度检查：为二期 paper_gate.py 预留标准 JSON 协议
        maturity = results_db.check_maturity(
            db_path,
            min_confirmed=min_confirmed,
            min_retro_rounds=1,
            require_repro=repro_required,
        )
        maturity['hook_provider'] = 'builtin:results_db.check_maturity'

    pool = hyp_pool.load_pool(pool_path) if (pool_path and Path(pool_path).is_file()) else []
    high_queued = hyp_pool.has_high_priority_queued(pool)
    if not maturity.get('ready') or high_queued:
        maturity['blocked_by_high_priority_queued'] = bool(high_queued)
        return maturity

    hook_file = artifacts_dir / 'paper_ready_hook.json'
    payload = {
        'ready': True,
        'triggered_at': now_str(),
        'db_path': Path(db_path).resolve().as_posix(),
        'proposal_out': proposal_path.as_posix(),
        'paper_module_installed': gate_script.is_file(),
        'auto_draft': False,
        'maturity': maturity,
        'next_step': '等待用户拍板立项；如已安装 modules/paper 可运行 paper_gate.py propose',
    }
    if gate_script.is_file():
        subprocess.run(
            [str(python_exe), '-X', 'utf8', str(gate_script), 'propose', '--db', str(db_path), '--out', str(proposal_path)],
            cwd=str(project_root),
            capture_output=True,
            timeout=120,
        )
        payload['proposal_generated'] = proposal_path.is_file()
    write_json_atomic(hook_file, payload)

    inbox_script = project_root / 'ops' / 'inbox.py'
    if inbox_script.is_file():
        summary = f'已达转写作门槛（已复现 confirmed 结论 {maturity.get("repro_confirmed_count", 0)} 条），待用户拍板立项'
        subprocess.run(
            [str(python_exe), '-X', 'utf8', str(inbox_script), 'send',
             '--task', 'autoloop-paper-ready', '--status', 'NEED_DECISION',
             '--summary', summary, '--file', hook_file.as_posix()],
            cwd=str(project_root),
            capture_output=True,
            timeout=60,
        )
    payload['hook_file'] = hook_file.as_posix()
    return payload


def evaluate_stop_conditions(*, artifacts_dir, now_t, hard_deadline, it_num, max_iters, fails,
                             no_progress_rounds=0, diminishing_patience=DEFAULT_DIMINISHING_PATIENCE,
                             db_path=None, pool_path=None, min_confirmed=DEFAULT_MIN_CONFIRMED_FOR_PAPER,
                             repro_required=True, check_paper=False, paper_hook_cfg=None,
                             project_root=None, python_exe=sys.executable):
    """统一评估 5 类停机条件，返回 (code, 状态文本, 详情字典)；未触发返回 (None, None, {})。"""
    art = Path(artifacts_dir)
    if (art / 'STOP').exists():
        return 'STOP_FILE', '已停（STOP 文件）', {}
    if now_t >= hard_deadline:
        return 'HARD_DEADLINE', '已停（达到延长硬截止时间）', {}
    if it_num > max_iters:
        return 'MAX_ITERS', '已停（达到轮数上限）', {}
    if fails >= 3:
        return 'CONSECUTIVE_FAILS', '已停（连续 3 次失败）', {}

    if check_paper and db_path and project_root:
        hook_res = run_paper_readiness_hook(
            project_root=project_root,
            artifacts_dir=art,
            db_path=db_path,
            pool_path=pool_path,
            min_confirmed=min_confirmed,
            repro_required=repro_required,
            paper_hook_cfg=paper_hook_cfg,
            python_exe=python_exe,
        )
        if hook_res.get('ready') and not hook_res.get('blocked_by_high_priority_queued'):
            return 'PAPER_READY', '已达转写作门槛（待用户立项拍板）', hook_res

    pool = hyp_pool.load_pool(pool_path) if (pool_path and Path(pool_path).is_file()) else []
    if int(diminishing_patience) > 0 and int(no_progress_rounds) >= int(diminishing_patience):
        if not hyp_pool.has_high_priority_queued(pool):
            return 'DIMINISHING_RETURNS', '已停（边际收益递减）', {
                'no_progress_rounds': int(no_progress_rounds),
                'diminishing_patience': int(diminishing_patience),
            }
    return None, None, {}


def count_confirmed_claims(db_path):
    if not db_path or not Path(db_path).is_file():
        return 0
    return results_db.check_maturity(db_path, min_confirmed=1, min_retro_rounds=0, require_repro=False)['confirmed_count']


def resolve_summary_rel(artifacts_dir, artifacts_rel, *, cli_summary=None, mod_cfg=None):
    """解析结论汇总输出路径。

    优先级：CLI --summary-file > project.json 的 summary_file / summary_filename >
    若产物目录已有非 results_db.py 生成的历史手写定稿 结论汇总.md，自动切至 试点结论汇总.md 以保留原定稿 >
    缺省 结论汇总.md。
    """
    cfg = mod_cfg or {}
    raw = cli_summary or cfg.get('summary_file') or cfg.get('summary_filename')
    art_rel = str(artifacts_rel or '').strip().replace('\\', '/').rstrip('/')
    if raw and str(raw).strip():
        s = str(raw).strip().replace('\\', '/')
        while s.startswith('./'):
            s = s[2:]
        if '/' in s or Path(s).is_absolute():
            return s
        return f'{art_rel}/{s}' if art_rel else s

    default_path = Path(artifacts_dir) / DEFAULT_SUMMARY_FILE
    if default_path.is_file():
        try:
            lines = default_path.read_text(encoding='utf-8-sig').splitlines()
            head = lines[0] if lines else ''
        except OSError:
            head = ''
        if SUMMARY_GENERATED_MARKER not in head:
            return f'{art_rel}/{PILOT_SUMMARY_FILE}' if art_rel else PILOT_SUMMARY_FILE
    return f'{art_rel}/{DEFAULT_SUMMARY_FILE}' if art_rel else DEFAULT_SUMMARY_FILE


# ---------------------------------------------------------------- 提示词构造

def make_sup_prompt(*, model, project_root, artifacts_rel, outline_rel, iter_name, prev_name,
                    closing, is_retro, left_min, run_id, it_num, user_decisions, python_exe,
                    branch_plans=None, script_max_min=DEFAULT_SCRIPT_MAX_MIN,
                    probe_max_min=DEFAULT_PROBE_MAX_MIN, repro_required=True, summary_rel=None):
    py_fwd = Path(python_exe).as_posix()
    kb_cmd = f'{py_fwd} -X utf8 knowledge/tools/kb.py'
    auto_dir = 'ops/autoloop'
    ud_flags = ' '.join(f'--user-decision {d}' for d in user_decisions)
    plans = branch_plans or [{'iter_name': iter_name, 'branch_name': 'main', 'hyp': None}]
    targets = '、'.join(f'{artifacts_rel}/{p["iter_name"]}/任务书.md' for p in plans)
    default_summary_rel = f'{artifacts_rel}/{DEFAULT_SUMMARY_FILE}' if artifacts_rel else DEFAULT_SUMMARY_FILE
    eff_summary_rel = summary_rel or default_summary_rel
    summary_name = Path(eff_summary_rel).name
    keep_legacy_note = f'（保留既有 {default_summary_rel} 不动）' if eff_summary_rel != default_summary_rel else ''
    base = (
        f'你是自主迭代研究的监督（模型 {model}）。第一行自报模型名，全程用中文。\n'
        f'项目根：{Path(project_root).as_posix()}；产物目录：{artifacts_rel}。\n'
        f'先读 {outline_rel}（硬规则必须遵守）、{artifacts_rel}/_context_digest.md（结构化摘要，缺省可查 {eff_summary_rel}）与 {artifacts_rel}/hypotheses.jsonl。\n'
        f'上一轮目录：{artifacts_rel}/{prev_name}。若有上一轮：先核对各分支 gate_report.json 与 iter_metrics.json，'
        f'确认无门禁拦截后，把审过结论登记到 `{py_fwd} -X utf8 {auto_dir}/results_db.py upsert-claim` '
        f'并运行 `{py_fwd} -X utf8 {auto_dir}/results_db.py --db {artifacts_rel}/results.sqlite render-summary --out {eff_summary_rel}` 更新 {eff_summary_rel}{keep_legacy_note}，'
        f'在 {artifacts_rel}/研究日志.md 追加审核与优化建议；'
        f'并用 `{kb_cmd} agi-update <上一轮决策id> --status 已核验 --outcome "..." --by supervisor` 更新上一轮自主决策（被推翻时改用 --status 被推翻）。\n'
    )
    if repro_required:
        base += (
            f'独立复现硬约束：任何结论从 preliminary 升格为 confirmed 之前，必须先由另一分支或另一种子运行 '
            f'`{py_fwd} -X utf8 {auto_dir}/repro_runner.py --project-root . --claim-id <Ax> --source-iter <目录> --db {artifacts_rel}/results.sqlite --pool {artifacts_rel}/hypotheses.jsonl` 复现通过。\n'
        )
    if closing:
        return base + (
            f'已进入收口阶段（距硬截止约 {max(1, round(left_min))} 分钟）：本次只做审核、入库、更新 agi 决策结局和运行 `{kb_cmd} build`，不开新题、不写新任务书。'
            f'最后一行输出 FINAL_DONE。'
        )
    retro_note = (
        f'本轮是周期性复盘轮：不要开新题，安排回头复核 {summary_name} / results.sqlite 中的重要结论、'
        '触发独立复现关卡（另一分支或另一种子）并更新猜想/结论状态。\n'
    ) if is_retro else ''
    parallel_note = (
        '【v3】轮前：读 _context_digest.md 的“历史经验召回”节，在任务书里逐条写“采纳/不适用及理由”；'
        f'跑 `{py_fwd} -X utf8 {auto_dir}/lesson_mgr.py score-adjust` 更新经验修正；所有并行脚本导入限流护栏、--procs 合计不超过 CPU 预算；'
        '遇到证伪（T3）、复现失败或发散率 >20%（T2）时，先用 search_broker.py request 开检索工单再写替代假设。\n'
    ) + (
        f'本轮已选出 {len(plans)} 条写入作用域不冲突的假设用于受控并行（worktree 隔离），请分别写清任务书：{targets}。\n'
    ) if len(plans) >= 2 else ''
    return base + retro_note + parallel_note + (
        f'记自主决策用 `{kb_cmd} agi-decide --role supervisor --model {model} --run-id {run_id} --round {it_num} {ud_flags} ...` '
        f'（inputs 摘录优先锚定定稿/只追加文件如 判定标准_事先登记.md、iter_metrics.json、结论.md，路径不带 :行号），'
        f'并维护假设池 `{py_fwd} -X utf8 {auto_dir}/hyp_pool.py`；然后写出本轮任务书：{targets}，'
        f'写清问题、假设编号、量化判据（带 Hx.y 编号）、对照、--probe 探针上限（<= {probe_max_min} 分钟）、单脚本上限（<= {script_max_min} 分钟）与交付物'
        f'（判定标准_事先登记.md、代码、results.json、iter_metrics.json、结果.md、结论.md）。'
        f'完成后运行 `{kb_cmd} build`。距计划截止约 {max(0, round(left_min))} 分钟。'
        f'若判断研究已可终止，不写任务书，最后一行输出 STOP_RESEARCH:<理由>；否则最后一行输出 NEXT_OK。'
    )


def make_exe_prompt(*, model, project_root, artifacts_rel, outline_rel, iter_name,
                    run_id, it_num, user_decisions, round_max_min, python_exe,
                    script_max_min=DEFAULT_SCRIPT_MAX_MIN, probe_max_min=DEFAULT_PROBE_MAX_MIN,
                    branch_name='main', cpu_threads=None, write_scope=(), ext_info=None):
    py_fwd = Path(python_exe).as_posix()
    kb_cmd = f'{py_fwd} -X utf8 knowledge/tools/kb.py'
    ud_flags = ' '.join(f'--user-decision {d}' for d in user_decisions)
    write_scope, _ext = ext_repo.split_scope(write_scope)
    scope_txt = '、'.join(write_scope) if write_scope else f'仅 {artifacts_rel}/{iter_name}/'
    thr_txt = f'；本分支可用线程上限 CPU_THREADS_LIMIT={cpu_threads}' if cpu_threads else ''
    return (
        f'你是自主迭代研究的执行（模型 {model}，分支 {branch_name}）。第一行自报模型名，全程用中文。\n'
        f'工作目录：{Path(project_root).as_posix()}；产物目录：{artifacts_rel}/{iter_name}/（允许写入：{scope_txt}{thr_txt}）。\n'
        f'先读 {outline_rel}（硬规则必须遵守）、{artifacts_rel}/_context_digest.md（若有）和 {artifacts_rel}/{iter_name}/任务书.md 并完整执行。\n'
        f'硬流程：\n'
        f'1. 先写 {artifacts_rel}/{iter_name}/判定标准_事先登记.md（带明确判据编号如 H1.1）再运行任何计算；开算后不得回改判据文件（G-TIME 机械门禁会严格检查 mtime）。\n'
        f'2. 级联探针：实验脚本先实现 `--probe`（单种子快速试跑 <= {probe_max_min} 分钟）并在日志打印外推全量耗时；若外推超单脚本上限 {script_max_min} 分钟（本轮总上限 {round_max_min} 分钟），须按预案缩容并说明。\n'
        f'3. 跑完实验同时落盘 {artifacts_rel}/{iter_name}/results.json、结构化 {artifacts_rel}/{iter_name}/iter_metrics.json（含 metrics / verdicts / used_assets / eval_splits / repro_spec）、结果.md 与 结论.md，确保正文与表格数值与 iter_metrics.json 完全一致（G-NUM 机械门禁 0 容忍抄录偏差）。\n'
        f'4. 方案选型用 `{kb_cmd} agi-decide --role executor --model {model} --run-id {run_id} --round {it_num} {ud_flags} ...` 留痕（inputs 写纯文件路径不带 :行号），完结后用 `agi-update --status 已执行` 追加实测结局。'
    ) + (ext_repo.prompt_block(ext_info) if ext_info else '')


def make_num_fix_prompt(*, model, project_root, artifacts_rel, iter_name, gate_errors):
    err_lines = '\n'.join(f'- {e}' for e in gate_errors[:12])
    return (
        f'你是自主迭代研究的执行（模型 {model}），现在执行轻量文案修正（限时 <= {NUM_RETRY_MAX_MIN} 分钟）。第一行自报模型名，全程用中文。\n'
        f'项目根：{Path(project_root).as_posix()}；目录：{artifacts_rel}/{iter_name}/。\n'
        f'机械门禁 G-NUM 检出以下数字或判据不一致（严禁重跑实验或修改判定标准_事先登记.md，只允许对照 iter_metrics.json / results.json 修正 结果.md、结论.md 或 verdicts 的 passed 布尔值）：\n'
        f'{err_lines}\n'
        f'修正后请确认数字零偏差。'
    )


# ---------------------------------------------------------------- 主循环

def verified_result(record,artifacts_dir,args,python_exe):
    passed,msg=audit_session(record["conv"],args.audit_script,python_exe)
    if not passed:return False,msg
    try:
        import runpy
        review=runpy.run_path(str(Path(__file__).with_name("source_review.py")))
        source=(Path(artifacts_dir)/"_agy"/(record["tag"]+"_out.json"))
        if source.is_symlink() or not source.resolve().is_relative_to(Path(artifacts_dir).resolve()):return False,"invalid result location"
        data=json.loads(source.read_text("utf8"))
        material=data["response"]
        if record["exit"] or record["denied"] or not material.strip():return False,"no admissible material"
        if not record.get("conv"):return False,"missing execution binding"
        request={"project":args.source_project,"target":args.source_target,"version":args.source_version,
                 "run":args.review_run_id,"invocation":review["digest"](record["conv"]),
                 "authors":args.source_author,"actor":record["role"],"reviewer":args.source_reviewer,"task":record["tag"],
                 "material_digest":review["digest"](material)}
        if request["actor"].casefold()==args.source_reviewer.casefold():return False,"reviewer conflict"
        proc=subprocess.run([python_exe,"-I","-B","-X","utf8",str(Path(args.source_review_script).resolve())],
             input=json.dumps(dict(request=request,material=material),ensure_ascii=False),timeout=1800,
             encoding="utf8",capture_output=True,check=True)
        reply=json.loads(proc.stdout)
        review["verify_response"](request,material,reply)
        return True,"review record verified, no authority granted"
    except Exception:
        return False,"independent source review missing or invalid"

def main(argv=None):
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--project-root')
    known, _ = pre.parse_known_args(argv)
    project_root = Path(known.project_root).resolve() if known.project_root else find_project_root()
    pj = load_project_config(project_root)
    mod_cfg = ((pj.get('modules') or {}).get('autoloop') or {}).get('config') or {}
    default_py = str(pj.get('python') or sys.executable)
    ext_cfg = ext_repo.load_cfg(mod_cfg)

    hard_cap_cfg = int(mod_cfg.get('max_branches_hard_cap') or HARD_MAX_BRANCHES)
    default_branches = clamp_max_branches(mod_cfg.get('max_branches') or DEFAULT_MAX_BRANCHES, hard_cap=hard_cap_cfg)

    ap = argparse.ArgumentParser(description=f'通用自主迭代研究双模型调度器 v{DRIVER_VERSION}')
    ap.add_argument('--project-root', help='指定项目根目录（缺省从脚本位置向上查找 project.json）')
    ap.add_argument('--hours', type=float, default=12.0, help='计划运行时长（小时）')
    ap.add_argument('--sup-model', default=mod_cfg.get('supervisor_model') or DEFAULT_SUP_MODEL, help='监督模型')
    ap.add_argument('--exe-model', default=mod_cfg.get('executor_model') or DEFAULT_EXE_MODEL, help='执行模型')
    ap.add_argument('--artifacts', default=mod_cfg.get('artifacts_dir') or 'auto', help='产物目录（相对项目根或绝对路径）')
    ap.add_argument('--round-max-min', type=int, default=int(mod_cfg.get('round_max_min') or DEFAULT_ROUND_MAX_MIN), help='执行单轮总上限（分钟，默认 90）')
    ap.add_argument('--script-max-min', type=int, default=int(mod_cfg.get('script_max_min') or DEFAULT_SCRIPT_MAX_MIN), help='单脚本计算上限（分钟，默认 15）')
    ap.add_argument('--probe-max-min', type=int, default=int(mod_cfg.get('probe_max_min') or DEFAULT_PROBE_MAX_MIN), help='--probe 探针上限（分钟，默认 2）')
    ap.add_argument('--max-branches', type=int, default=default_branches, help='受控并行分支数上限（默认 2，硬上限 3）')
    ap.add_argument('--cpu-threads', type=int, default=int(mod_cfg.get('cpu_threads_total') or DEFAULT_CPU_THREADS), help='并行分支均分的总 CPU 线程预算')
    ap.add_argument('--portfolio-eval-every', type=int, default=int(mod_cfg.get('portfolio_eval_every') or DEFAULT_PORTFOLIO_EVAL_EVERY), help='v3：每隔几轮做一次方向组合评估（默认 3）')
    ap.add_argument('--retro-every', type=int, default=int(mod_cfg.get('retro_every') or DEFAULT_RETRO_EVERY), help='每隔几轮进入一次复盘轮（默认 4）')
    ap.add_argument('--diminishing-patience', type=int, default=int(mod_cfg.get('diminishing_patience') if mod_cfg.get('diminishing_patience') is not None else DEFAULT_DIMINISHING_PATIENCE), help='边际收益递减容忍轮数（默认 2）')
    ap.add_argument('--min-confirmed', type=int, default=int(mod_cfg.get('min_confirmed_for_paper') or DEFAULT_MIN_CONFIRMED_FOR_PAPER), help='转写作门槛所需已复现 confirmed 结论数（默认 3）')
    ap.add_argument('--no-repro-gate', action='store_true', help='关闭 confirmed 结论的独立复现强约束（默认开启）')
    ap.add_argument('--disable-paper-hook', action='store_true', help='关闭复盘后转写作钩子检查')
    ap.add_argument('--external-ready', action='append', default=[], help='已就绪的外部依赖键（如 dataset:foo），可多次')
    ap.add_argument('--sup-timeout-min', type=int, default=90, help='监督单次上限（分钟）')
    ap.add_argument('--max-iters', type=int, default=999, help='最大轮数上限')
    ap.add_argument('--outline', help='总纲文件路径（缺省 <产物目录>/总纲.md，没有则回退 ops/autoloop/OUTLINE_TEMPLATE.md）')
    ap.add_argument('--summary-file', help='结论汇总文件名或相对路径（缺省读 project.json summary_file；已有手写 结论汇总.md 时自动用 试点结论汇总.md）')
    ap.add_argument('--user-decision', action='append', default=[], help='授权依据的用户决定 d-...，可多次')
    ap.add_argument('--run-id', help='本次运行 run_id（缺省自动生成）')
    ap.add_argument('--agy-bin', default=DEFAULT_AGY)
    ap.add_argument('--audit-script', default=DEFAULT_AUDIT)
    ap.add_argument('--settings', help='经授权的 settings JSON 路径，正式运行必填。空跑仅生成预览')
    ap.add_argument('--no-remote-control', action='store_true')
    ap.add_argument('--dry', action='store_true', help='空跑模式：生成配置、计算截止时间并预览第 1 轮，不调用 Google Antigravity')
    ap.add_argument("--source-author",action="append",default=[],help="Actual author ID, repeat per contributing author")
    ap.add_argument("--source-project",help="Non-sensitive project slug")
    ap.add_argument("--source-target",help="Approved target identifier")
    ap.add_argument("--source-version",help="Current artifact version")
    ap.add_argument("--source-review-script",help="Authorized independent local source-review adapter")
    ap.add_argument("--source-reviewer",help="Independent reviewer ID, distinct from the author")
    args = ap.parse_args(argv)
    require_permitted_host(args.agy_bin, args.sup_model, args.exe_model)
    if args.dry:
        args.sup_model = args.sup_model or 'preview-supervisor'
        args.exe_model = args.exe_model or 'preview-executor'
    elif (not all(v.strip() and not v.startswith('preview-') for v in (args.sup_model,args.exe_model))
          or not args.user_decision or not all(x.strip() for x in args.user_decision)
          or not args.settings or not Path(args.settings).is_file()):
        ap.error("live execution requires explicit models, approval reference and approved settings")
    if not args.dry and (not args.source_author or not all(isinstance(x,str) and x.strip()==x and x for x in
        [args.source_project,args.source_target,args.source_version,args.source_reviewer,*args.source_author])
        or args.source_reviewer.casefold() in {x.casefold() for x in args.source_author}):
        ap.error("provide project, target, version and authors distinct from reviewer")
    if not args.dry and (not args.source_review_script or not Path(args.source_review_script).is_file()
            or not args.source_reviewer or not args.source_reviewer.strip()):
        ap.error("live execution requires a separate independent source-review adapter and reviewer")
    if not args.dry and args.audit_script and Path(args.source_review_script).resolve()==Path(args.audit_script).resolve():
        ap.error("source review must be separate from the session audit")
    if not args.dry and (not args.audit_script or not Path(args.audit_script).is_file()):
        ap.error("live execution requires an authorized independent review script")
    if not args.dry and args.no_remote_control:
        ap.error("live execution requires remote control")

    max_branches = clamp_max_branches(args.max_branches, hard_cap=hard_cap_cfg)
    repro_required = (not args.no_repro_gate) and bool(mod_cfg.get('repro_required_for_confirmed', True))
    paper_hook_cfg = dict(mod_cfg.get('paper_hook') or {'enabled': True, 'gate_script': 'ops/paper/paper_gate.py', 'proposal_out': 'paper/PROPOSAL.md', 'auto_draft': False})
    if args.disable_paper_hook:
        paper_hook_cfg['enabled'] = False

    art = Path(args.artifacts)
    artifacts_dir = (art if art.is_absolute() else project_root / art).resolve()
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    try:
        artifacts_rel = artifacts_dir.relative_to(project_root).as_posix()
    except ValueError:
        artifacts_rel = artifacts_dir.as_posix()
    summary_rel = resolve_summary_rel(artifacts_dir, artifacts_rel, cli_summary=args.summary_file, mod_cfg=mod_cfg)

    if args.outline:
        op = Path(args.outline)
        outline_path = (op if op.is_absolute() else project_root / op).resolve()
    elif (artifacts_dir / '总纲.md').is_file():
        outline_path = artifacts_dir / '总纲.md'
    else:
        outline_path = HERE / 'OUTLINE_TEMPLATE.md'
    try:
        outline_rel = outline_path.resolve().relative_to(project_root).as_posix()
    except ValueError:
        outline_rel = outline_path.resolve().as_posix()

    settings_path = Path(args.settings).resolve() if args.settings else (artifacts_dir / '_agy_host.json')
    if args.dry:
        settings_path = artifacts_dir / '_agy_host.json'
        write_json_atomic(settings_path, build_settings(project_root, artifacts_dir))
    elif settings_path in ((artifacts_dir / '_agy_host.json').resolve(), (HERE / 'agy_settings_template.json').resolve()):
        ap.error('preview is not a live settings file')

    db_path = artifacts_dir / 'results.sqlite'
    pool_path = artifacts_dir / 'hypotheses.jsonl'
    splits_path = artifacts_dir / 'splits.json'
    digest_path = artifacts_dir / '_context_digest.md'

    results_db.init_db(db_path)
    if pool_path.is_file():
        results_db.sync_hypotheses(db_path, pool_path)
    if splits_path.is_file():
        results_db.sync_splits(db_path, splits_path)

    state_path = artifacts_dir / '状态.json'
    log_path = artifacts_dir / 'runs.jsonl'
    raw_state = json.loads(state_path.read_text(encoding='utf-8-sig')) if state_path.is_file() else {}
    v1_compat = bool(raw_state) and ('driver_version' not in raw_state)
    state = raw_state if args.dry else clean_live_state(raw_state)
    # 空跑留下的 run_id 不给正式运行沿用（正式运行只续用上一次正式运行的 run_id）；
    # 已有完成轮次的状态（含 v1 遗留的 dry_run 脏字段）照旧续用原 run_id
    pure_dry = bool(raw_state.get('dry_run')) and int(raw_state.get('已完成轮数') or 0) == 0
    prev_run_id = None if pure_dry else raw_state.get('run_id')
    run_id = args.run_id or prev_run_id or dt.datetime.now(dt.timezone.utc).strftime('run-%Y%m%d-%H%M%S')
    args.review_run_id=run_id
    it = int(state.get('已完成轮数', 0)) + 1

    start = time.time()
    planned_deadline = start + max(0.0, args.hours) * 3600.0
    grace_s = calc_grace_seconds(args.hours)
    hard_deadline = planned_deadline + grace_s

    def save_state(*, drop_keys=(), **kw):
        cur = json.loads(state_path.read_text(encoding='utf-8-sig')) if state_path.is_file() else {}
        for dk in drop_keys:
            cur.pop(dk, None)
        cur.update(kw)
        cur['driver_version'] = DRIVER_VERSION
        cur['run_id'] = run_id
        cur['更新时间'] = now_str()
        write_json_atomic(state_path, cur)
        return cur

    if not args.dry and state_path.is_file():
        write_json_atomic(state_path, state)

    save_state(
        开始=now_str(),
        计划截止=ts_str(planned_deadline),
        延长上限秒=round(grace_s),
        延长上限小时=round(grace_s / 3600.0, 2),
        硬截止=ts_str(hard_deadline),
        监督模型=args.sup_model,
        执行模型=args.exe_model,
        预算={'单轮上限分': args.round_max_min, '单脚本上限分': args.script_max_min, '探针上限分': args.probe_max_min,
             '并行分支上限': max_branches, '并行硬上限': HARD_MAX_BRANCHES, '总线程预算': args.cpu_threads},
        状态='空跑检查中' if args.dry else '运行中',
    )

    branch_plans = plan_iteration_branches(
        project_root,
        artifacts_dir,
        it,
        max_branches=max_branches,
        hard_cap=hard_cap_cfg,
        cpu_threads_total=args.cpu_threads,
        external_ready=args.external_ready,
    )

    if args.dry:
        d = f'iter_{it:02d}'
        prev = f'iter_{it - 1:02d}' if it > 1 else '无（这是第一轮）'
        results_db.build_digest(db_path, pool_path=pool_path, max_chars=8000, out_path=digest_path)
        sup_prompt = make_sup_prompt(
            model=args.sup_model, project_root=project_root, artifacts_rel=artifacts_rel,
            outline_rel=outline_rel, iter_name=d, prev_name=prev, closing=False,
            is_retro=(args.retro_every > 0 and it % args.retro_every == 0),
            left_min=args.hours * 60.0, run_id=run_id, it_num=it,
            user_decisions=args.user_decision, python_exe=default_py,
            branch_plans=branch_plans, script_max_min=args.script_max_min,
            probe_max_min=args.probe_max_min, repro_required=repro_required,
            summary_rel=summary_rel,
        )
        first_plan = branch_plans[0]
        ext_preview = []
        if ext_cfg:
            base_sha = ext_repo.resolve_base(ext_cfg)
            for p in branch_plans:
                _ps, _es = ext_repo.split_scope(p['write_scope'], ext_cfg['scope_prefix'])
                if _es:
                    info = ext_repo.plan_for(ext_cfg, run_id, p['iter_name'], _es)
                    info['base_sha'] = base_sha
                    info['project_scope'] = _ps
                    info['settings_write_rules'] = [r for r in build_settings(project_root, artifacts_dir, extra_write_roots=[info['worktree']])['permissions']['allow'] if str(r).startswith('write_file(')]
                    ext_preview.append(info)
        first_ext = next((x for x in ext_preview if x.get('worktree')), None) if ext_preview else None
        exe_prompt = make_exe_prompt(
            model=args.exe_model, project_root=project_root, artifacts_rel=artifacts_rel,
            outline_rel=outline_rel, iter_name=first_plan['iter_name'], run_id=run_id, it_num=it,
            user_decisions=args.user_decision, round_max_min=args.round_max_min, python_exe=default_py,
            script_max_min=args.script_max_min, probe_max_min=args.probe_max_min,
            branch_name=first_plan['branch_name'], cpu_threads=first_plan['threads'],
            write_scope=first_plan['write_scope'],
            ext_info=first_ext if (first_ext and ext_repo.split_scope(first_plan['write_scope'], ext_cfg['scope_prefix'])[1]) else None,
        )
        sup_cmd = build_agy_cmd(args.agy_bin, sup_prompt, args.sup_model, args.sup_timeout_min,
                                settings_path, remote_control=not args.no_remote_control)
        exe_cmd = build_agy_cmd(args.agy_bin, exe_prompt, args.exe_model, args.round_max_min,
                                settings_path, remote_control=not args.no_remote_control)
        append_jsonl(log_path, {
            'role': 'dry_run', 'tag': f'{d}_dry', 'run_id': run_id, 'driver_version': DRIVER_VERSION,
            'sup_model': args.sup_model, 'exe_model': args.exe_model,
            'settings': settings_path.as_posix(), 'grace_hours': round(grace_s / 3600.0, 2),
            'branches_planned': len(branch_plans),
        })
        st = save_state(状态='试跑结束（未调用 Google Antigravity）', dry_run=True, 预览轮次=d)
        out_obj = {
            'dry_run': True,
            'driver_version': DRIVER_VERSION,
            'v1_state_detected': v1_compat,
            'run_id': run_id,
            'project_root': project_root.as_posix(),
            'artifacts_dir': artifacts_dir.as_posix(),
            'results_db': db_path.as_posix(),
            'digest_file': digest_path.as_posix(),
            'summary_file': summary_rel,
            'outline': outline_rel,
            'settings_file': settings_path.as_posix(),
            'planned_hours': args.hours,
            'grace_hours': round(grace_s / 3600.0, 2),
            'budget': {
                'round_max_min': args.round_max_min,
                'script_max_min': args.script_max_min,
                'probe_max_min': args.probe_max_min,
                'max_branches': max_branches,
                'max_branches_hard_cap': HARD_MAX_BRANCHES,
                'cpu_threads_total': args.cpu_threads,
            },
            'parallel_plan': [
                {'branch': p['branch_name'], 'iter_name': p['iter_name'], 'use_worktree': p['use_worktree'],
                 'threads': p['threads'], 'hyp_id': (p['hyp'] or {}).get('hyp_id')}
                for p in branch_plans
            ],
            'repro_required_for_confirmed': repro_required,
            'paper_hook': paper_hook_cfg,
            'external_repo': ({'config': ext_cfg, 'branches': ext_preview,
                               'main_worktree_status_count': ext_repo.main_status_fingerprint(ext_cfg['repo']).get('count')}
                              if ext_cfg else None),
            'exe_prompt_preview': exe_prompt,
            'sup_cmd_head': sup_cmd[:10],
            'exe_cmd_head': exe_cmd[:10],
            'state': st,
        }
        print(json.dumps(out_obj, ensure_ascii=False, indent=2))
        return 0

    fails = 0
    no_progress_rounds = int(state.get('连续无进展轮数', 0))
    last_confirmed_n = count_confirmed_claims(db_path)
    last_gate_report = None
    last_was_retro = False

    while True:
        now_t = time.time()
        stop_code, stop_msg, stop_detail = evaluate_stop_conditions(
            artifacts_dir=artifacts_dir,
            now_t=now_t,
            hard_deadline=hard_deadline,
            it_num=it,
            max_iters=args.max_iters,
            fails=fails,
            no_progress_rounds=no_progress_rounds,
            diminishing_patience=args.diminishing_patience,
            db_path=db_path,
            pool_path=pool_path,
            min_confirmed=args.min_confirmed,
            repro_required=repro_required,
            check_paper=last_was_retro,
            paper_hook_cfg=paper_hook_cfg,
            project_root=project_root,
            python_exe=default_py,
        )
        if stop_code:
            save_state(状态=stop_msg, 停止原因=stop_code, 停止详情=stop_detail)
            break

        if pool_path.is_file():
            results_db.sync_hypotheses(db_path, pool_path)
        if splits_path.is_file():
            results_db.sync_splits(db_path, splits_path)
        results_db.build_digest(db_path, pool_path=pool_path, max_chars=8000,
                                last_gate_report=last_gate_report, out_path=digest_path)

        close_buf = min(5400.0, max(900.0, args.round_max_min * 60.0 * 0.5))
        closing = (now_t >= planned_deadline) or (it > 1 and (planned_deadline - now_t) < close_buf)
        left_hard_min = max(1, int((hard_deadline - now_t) // 60))
        sup_tmo = min(args.sup_timeout_min, left_hard_min)

        is_retro = (not closing) and (args.retro_every > 0) and (it % args.retro_every == 0)
        d = f'iter_{it:02d}'
        prev = f'iter_{it - 1:02d}' if it > 1 else '无（这是第一轮）'
        branch_plans = [
            {'branch_name': 'main', 'iter_name': d, 'hyp': None, 'write_scope': [], 'use_worktree': False, 'threads': args.cpu_threads}
        ] if (closing or is_retro) else plan_iteration_branches(
            project_root, artifacts_dir, it, max_branches=max_branches,
            hard_cap=hard_cap_cfg, cpu_threads_total=args.cpu_threads,
            external_ready=args.external_ready,
        )

        sup_prompt = make_sup_prompt(
            model=args.sup_model, project_root=project_root, artifacts_rel=artifacts_rel,
            outline_rel=outline_rel, iter_name=d, prev_name=prev, closing=closing,
            is_retro=is_retro,
            left_min=(hard_deadline - now_t) / 60.0 if closing else (planned_deadline - now_t) / 60.0,
            run_id=run_id, it_num=it, user_decisions=args.user_decision, python_exe=default_py,
            branch_plans=branch_plans, script_max_min=args.script_max_min,
            probe_max_min=args.probe_max_min, repro_required=repro_required,
            summary_rel=summary_rel,
        )
        if (not closing) and args.portfolio_eval_every > 0 and it % args.portfolio_eval_every == 0 \
                and (Path(artifacts_dir) / 'portfolio.json').is_file():
            sup_prompt += (
                f'\n【v3 组合评估轮】本轮末先跑 `{Path(default_py).as_posix()} -X utf8 ops/autoloop/portfolio_mgr.py eval-draft --cycle C{it // args.portfolio_eval_every} '
                f'--round-start {it - args.portfolio_eval_every + 1} --round-end {it} --j-file <J1–J4 打分 JSON> --out {artifacts_rel}/eval/eval_c{it // args.portfolio_eval_every}.json`，'
                '复核后 apply-eval；大转向（止损任一方向、换顶级方向、越界）只写 pending 并发 NEED_DECISION，不自行执行。'
            )
        sup = run_agy(
            '监督', args.sup_model, sup_prompt, sup_tmo, f'{d}_sup',
            agy_bin=args.agy_bin, settings_path=settings_path, project_root=project_root,
            artifacts_dir=artifacts_dir, log_path=log_path, remote_control=not args.no_remote_control,
        )
        ok, msg = verified_result(sup,artifacts_dir,args,default_py)
        if not ok:
            save_state(状态='已停（隐私审计或独立来源审查未完成）', 审计=msg, 轮=it)
            break
        save_state(drop_keys=('审计',))

        if closing or 'FINAL_DONE' in sup['tail']:
            save_state(状态='已完成（到期收口，已做最后审核）', 已完成轮数=it - 1)
            break
        if 'STOP_RESEARCH' in sup['tail']:
            save_state(状态='已停（监督判断无下一步）', 理由=sup['tail'][-300:])
            break

        # 确认监督产出了本轮任务书（并行时若监督只写了单任务书 iter_NN/任务书.md，平滑退化为单分支）
        task_files = [artifacts_dir / p['iter_name'] / '任务书.md' for p in branch_plans]
        if len(branch_plans) >= 2 and not all(tf.is_file() and tf.stat().st_size > 0 for tf in task_files):
            single_tf = artifacts_dir / d / '任务书.md'
            if single_tf.is_file() and single_tf.stat().st_size > 0:
                branch_plans = [{'branch_name': 'main', 'iter_name': d, 'hyp': branch_plans[0]['hyp'],
                                 'write_scope': branch_plans[0]['write_scope'], 'use_worktree': False,
                                 'threads': args.cpu_threads}]
                task_files = [single_tf]

        if not did_real_work(sup, task_files, ok):
            fails += 1
            save_state(连续失败=fails, 最近问题=f'{d} 监督未产出有效任务书')
            if fails >= 3:
                save_state(状态='已停（连续 3 次失败）')
                break
            continue

        if (artifacts_dir / 'STOP').exists():
            save_state(状态='已停（STOP 文件）')
            break
        now_t = time.time()
        if now_t >= hard_deadline:
            save_state(状态='已停（达到延长硬截止时间）')
            break

        exe_tmo = min(args.round_max_min, max(1, int((hard_deadline - now_t) // 60)))

        def run_one_branch(plan):
            b_iter = plan['iter_name']
            b_name = plan['branch_name']
            wt_path = None
            work_root = project_root
            b_settings = settings_path
            proj_scope, ext_scope = ext_repo.split_scope(plan['write_scope'], (ext_cfg or {}).get('scope_prefix', ext_repo.DEFAULT_PREFIX))
            ext_info = None
            main_fp = None
            try:
                if ext_scope:
                    if not ext_cfg:
                        return {'audit_ok': True, 'good': False, 'iter_name': b_iter,
                                'reason': 'write_scope 含 ext: 条目但 project.json 未配置 external_repo'}
                    main_fp = ext_repo.main_status_fingerprint(ext_cfg['repo'])
                    ext_info = ext_repo.create(ext_cfg, ext_repo.plan_for(ext_cfg, run_id, b_iter, ext_scope))
                    ext_repo.log_worktree(artifacts_dir, dict(ext_info, t=now_str(), hyp_id=(plan.get('hyp') or {}).get('hyp_id')))
                if plan['use_worktree']:
                    wt_path = create_branch_worktree(project_root, artifacts_dir, b_iter)
                    work_root = wt_path
                    # 把任务书同步进分支 worktree，仍由宿主核验该分支工作区的权限
                    src_task = artifacts_dir / b_iter / '任务书.md'
                    dst_task = wt_path / artifacts_rel / b_iter / '任务书.md'
                    dst_task.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_task, dst_task)
                    if digest_path.is_file():
                        dst_dig = wt_path / artifacts_rel / '_context_digest.md'
                        dst_dig.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(digest_path, dst_dig)
                    # The host-supplied settings remain read-only for every branch.
                thr_env = {
                    'CPU_THREADS_LIMIT': str(plan['threads']),
                    'OMP_NUM_THREADS': str(plan['threads']),
                    'OPENBLAS_NUM_THREADS': str(plan['threads']),
                    'MKL_NUM_THREADS': str(plan['threads']),
                }
                if ext_info:
                    thr_env.update(ext_repo.exec_env(ext_info))
                exe_prompt = make_exe_prompt(
                    model=args.exe_model, project_root=work_root, artifacts_rel=artifacts_rel,
                    outline_rel=outline_rel, iter_name=b_iter, run_id=run_id, it_num=it,
                    user_decisions=args.user_decision, round_max_min=args.round_max_min,
                    python_exe=default_py, script_max_min=args.script_max_min,
                    probe_max_min=args.probe_max_min, branch_name=b_name,
                    cpu_threads=plan['threads'], write_scope=plan['write_scope'], ext_info=ext_info,
                )
                exe = run_agy(
                    '执行', args.exe_model, exe_prompt, exe_tmo, f'{b_iter}_exe',
                    agy_bin=args.agy_bin, settings_path=b_settings, project_root=work_root,
                    artifacts_dir=artifacts_dir, log_path=log_path,
                    remote_control=not args.no_remote_control, extra_env=thr_env,
                )
                aud_ok, aud_msg = verified_result(exe,artifacts_dir,args,default_py)
                if not aud_ok:
                    return {'audit_ok': False, 'audit_msg': aud_msg, 'good': False, 'iter_name': b_iter}

                b_dir = work_root / artifacts_rel / b_iter
                reg_file = b_dir / '判定标准_事先登记.md'
                conc_file = b_dir / '结论.md'
                real_ok = did_real_work(exe, [reg_file, conc_file], aud_ok)
                if not real_ok:
                    return {'audit_ok': True, 'good': False, 'iter_name': b_iter, 'reason': '执行未产出完整基础文件'}

                gate_out = b_dir / 'gate_report.json'
                work_art_dir = work_root / artifacts_rel
                rep = gate_mod.run_all_gates(
                    work_root,
                    b_dir,
                    db_path=db_path,
                    splits_path=splits_path if splits_path.is_file() else None,
                    write_allow_globs=proj_scope,
                    artifacts_dir=work_art_dir,
                    script_max_min=args.script_max_min,
                    probe_max_min=args.probe_max_min,
                    out_path=gate_out,
                )
                # 仅 G-NUM 文案数字不符时，触发一次轻量文案修正重试（<= 10 min，不重跑计算）
                if (not rep['passed']) and rep.get('only_g_num_failed'):
                    fix_tmo = min(NUM_RETRY_MAX_MIN, max(1, int((hard_deadline - time.time()) // 60)))
                    fix_prompt = make_num_fix_prompt(
                        model=args.exe_model, project_root=work_root, artifacts_rel=artifacts_rel,
                        iter_name=b_iter, gate_errors=rep.get('hard_failures') or [],
                    )
                    fix_rec = run_agy(
                        '执行修正', args.exe_model, fix_prompt, fix_tmo, f'{b_iter}_numfix',
                        agy_bin=args.agy_bin, settings_path=b_settings, project_root=work_root,
                        artifacts_dir=artifacts_dir, log_path=log_path,
                        remote_control=not args.no_remote_control, extra_env=thr_env,
                    )
                    f_ok, f_msg = verified_result(fix_rec,artifacts_dir,args,default_py)
                    if not f_ok:
                        return {'audit_ok': False, 'audit_msg': f_msg, 'good': False, 'iter_name': b_iter}
                    rep = gate_mod.run_all_gates(
                        work_root,
                        b_dir,
                        db_path=db_path,
                        splits_path=splits_path if splits_path.is_file() else None,
                        write_allow_globs=proj_scope,
                        artifacts_dir=work_art_dir,
                        script_max_min=args.script_max_min,
                        probe_max_min=args.probe_max_min,
                        out_path=gate_out,
                    )

                if ext_info:
                    ext_res = ext_repo.check_scope(ext_info['worktree'], ext_info['base_sha'], ext_scope,
                                                   main_fp_before=main_fp, repo=ext_cfg['repo'])
                    if not ext_res['hard']:
                        ext_res['commit'] = ext_repo.commit_in_scope(
                            ext_info['worktree'], ext_res['changed_files'], f'autoloop {run_id} {b_iter} 收尾提交')
                    ext_res['worktree'] = ext_info['worktree']
                    ext_res['branch'] = ext_info['branch']
                    rep = ext_repo.merge_into_report(rep, ext_res)
                    write_json_atomic(gate_out, rep)
                if wt_path is not None:
                    sync_branch_artifacts(
                        wt_path, artifacts_dir, artifacts_rel, b_iter, main_project_root=project_root
                    )

                main_b_dir = artifacts_dir / b_iter
                if (main_b_dir / 'iter_metrics.json').is_file():
                    results_db.ingest_iter(db_path, main_b_dir, gate_passed=rep['passed'], project_root=project_root)

                return {
                    'audit_ok': True,
                    'good': bool(rep['passed']),
                    'iter_name': b_iter,
                    'gate_report': (main_b_dir / 'gate_report.json').as_posix(),
                    'gate_passed': bool(rep['passed']),
                }
            finally:
                if wt_path is not None:
                    remove_branch_worktree(project_root, wt_path)

        if len(branch_plans) == 1:
            results = [run_one_branch(branch_plans[0])]
        else:
            results = []
            with ThreadPoolExecutor(max_workers=len(branch_plans)) as ex:
                futs = [ex.submit(run_one_branch, pl) for pl in branch_plans]
                for fut in as_completed(futs):
                    results.append(fut.result())

        audit_fail = next((r for r in results if not r.get('audit_ok')), None)
        if audit_fail:
            save_state(状态='已停（隐私审计或独立来源审查未完成）', 审计=audit_fail.get('audit_msg', ''), 轮=it)
            break

        good = any(r.get('good') for r in results)
        last_gate_report = next((r.get('gate_report') for r in results if r.get('gate_report')), last_gate_report)
        fails = 0 if good else fails + 1

        cur_confirmed_n = count_confirmed_claims(db_path)
        if not is_retro and good:
            no_progress_rounds = 0 if cur_confirmed_n > last_confirmed_n else (no_progress_rounds + 1)
        elif cur_confirmed_n > last_confirmed_n:
            no_progress_rounds = 0
        last_confirmed_n = cur_confirmed_n
        last_was_retro = is_retro

        save_state(
            已完成轮数=it if good else it - 1,
            连续失败=fails,
            连续无进展轮数=no_progress_rounds,
            最近一轮=d,
            最近一轮分支数=len(branch_plans),
            最近一轮产物齐全=good,
            drop_keys=('审计',),
        )
        if fails >= 3:
            save_state(状态='已停（连续 3 次失败）')
            break
        if good:
            it += 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
