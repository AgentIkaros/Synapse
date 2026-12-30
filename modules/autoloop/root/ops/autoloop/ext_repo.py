"""autoloop 外部代码仓适配与 G-SCOPE-EXT 门禁（可选，缺省关闭；纯 Python 标准库）。

从一个试点项目回写（autoloop 3.1.0）。只有 project.json 的 modules.autoloop.config.external_repo.repo 配了外部仓库路径才生效；
没配时 load_cfg 返回 None，调度器行为与 3.0.0 相同。

问题：autoloop 的分支 worktree 与 G-SCOPE 写边界只针对项目自己的仓库；有的项目要改的代码在外部仓库。
做法（最小、可审计）：
- project.json -> modules.autoloop.config.external_repo 声明外部仓库、基线分支、worktree 根目录与分支前缀；
- 假设 write_scope 里以 `ext:` 开头的条目表示“外部仓库工作树内的相对路径”，其余仍是项目内路径；
- 有 ext 条目的分支，调度器在 worktree_root 下从基线分支新开一个专属 worktree + 分支（不碰外部仓库主工作区），
  只把这个 worktree 加进 Google Antigravity 的 write_file 白名单；
- 执行结束后做 G-SCOPE-EXT：外部 worktree 相对基线提交的全部改动（已提交 + 未提交 + 未跟踪）必须落在 ext 白名单内；
  同时对外部仓库主工作区的 `git status` 指纹做前后比对（变化只告警：主工作区可能有他人在改）；
- 外部 worktree 与分支保留不回收，供复核与 repro_runner 复现；登记到 <artifacts>/ext_worktrees.jsonl。
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

DEFAULT_PREFIX = 'ext:'
_SAFE_TAG = re.compile(r'[^A-Za-z0-9._-]+')


def _git(repo, *args, timeout=60):
    p = subprocess.run(['git', '-C', str(repo), '-c', 'core.quotepath=false', *args], capture_output=True,
                       text=True, encoding='utf-8', errors='replace', timeout=timeout)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def _norm(s):
    s = str(s or '').strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    return s.rstrip('/')


def load_cfg(mod_cfg):
    """读 external_repo 配置；未配置返回 None。路径统一成带盘符正斜杠。"""
    raw = (mod_cfg or {}).get('external_repo')
    if not isinstance(raw, dict) or not raw.get('repo'):
        return None
    cfg = {
        'repo': Path(raw['repo']).resolve().as_posix(),
        'base_ref': str(raw.get('base_ref') or 'HEAD'),
        'worktree_root': Path(raw.get('worktree_root') or (str(raw['repo']) + '-wt')).resolve().as_posix(),
        'branch_prefix': str(raw.get('branch_prefix') or 'auto/'),
        'scope_prefix': str(raw.get('scope_prefix') or DEFAULT_PREFIX),
        'forbid_main_worktree': bool(raw.get('forbid_main_worktree', True)),
        'python': Path(raw['python']).as_posix() if raw.get('python') else None,
        'env_prefix': str(raw.get('env_prefix') or 'AUTOLOOP_EXT'),
        'tmp_root': Path(raw.get('tmp_root') or (Path(raw.get('worktree_root') or (str(raw['repo']) + '-wt')) / '_tmp')).resolve().as_posix(),
    }
    if not cfg['tmp_root'].isascii():
        raise ValueError(f"external_repo.tmp_root 必须是纯英文路径（部分库在非 ASCII 临时路径下写文件会失败）：{cfg['tmp_root']}")
    repo = Path(cfg['repo'])
    wtr = Path(cfg['worktree_root'])
    if wtr == repo or wtr.is_relative_to(repo):
        raise ValueError(f'external_repo.worktree_root 不能在外部仓库主工作区内：{wtr.as_posix()}')
    return cfg


def split_scope(scopes, prefix=DEFAULT_PREFIX):
    """把 write_scope 拆成 (项目内条目, 外部仓库条目)。外部条目去掉前缀。"""
    proj, ext = [], []
    for s in scopes or ():
        t = _norm(s)
        if not t:
            continue
        if t.startswith(prefix):
            e = _norm(t[len(prefix):])
            if e:
                ext.append(e)
        else:
            proj.append(t)
    return proj, ext


def plan_for(cfg, run_id, iter_name, ext_scopes):
    """只计算外部 worktree 的路径与分支名，不落盘（空跑预览与正式创建共用）。"""
    tag = _SAFE_TAG.sub('-', f'{run_id}-{iter_name}').strip('-').lower()
    return {
        'repo': cfg['repo'],
        'base_ref': cfg['base_ref'],
        'worktree': (Path(cfg['worktree_root']) / f'auto-{tag}').as_posix(),
        'branch': f"{cfg['branch_prefix']}{tag}",
        'ext_scope': list(ext_scopes),
        'python': cfg.get('python'),
        'python_exists': bool(cfg.get('python')) and Path(cfg['python']).is_file(),
        'tmp_dir': (Path(cfg['tmp_root']) / tag).as_posix(),
        'env_prefix': cfg.get('env_prefix') or 'AUTOLOOP_EXT',
    }


def resolve_base(cfg):
    rc, out, err = _git(cfg['repo'], 'rev-parse', '--verify', f"{cfg['base_ref']}^{{commit}}")
    return out.strip() if rc == 0 else None


def main_status_fingerprint(repo):
    """外部仓库主工作区 git status 指纹（只读）。"""
    rc, out, err = _git(repo, 'status', '--porcelain', timeout=120)
    if rc != 0:
        return {'ok': False, 'error': (err or out).strip()[-300:]}
    lines = sorted(x for x in out.splitlines() if x.strip())
    return {'ok': True, 'count': len(lines), 'sha256': hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest(),
            'lines': lines}


def create(cfg, plan):
    """git worktree add -b <branch> <worktree> <base_ref>；已存在则拒绝（不覆盖、不删除）。"""
    wt = Path(plan['worktree'])
    if wt.exists():
        raise RuntimeError(f'外部 worktree 已存在，拒绝覆盖：{wt.as_posix()}')
    if plan.get('python') and not plan.get('python_exists'):
        raise RuntimeError(f"外部仓库解释器不存在：{plan['python']}")
    base_sha = resolve_base(cfg)
    if not base_sha:
        raise RuntimeError(f"外部仓库基线 {cfg['base_ref']} 无法解析")
    rc, out, err = _git(cfg['repo'], 'worktree', 'add', '-b', plan['branch'], wt.as_posix(), base_sha, timeout=300)
    if rc != 0:
        raise RuntimeError(f'创建外部 worktree 失败：{(err or out).strip()[-300:]}')
    Path(plan['tmp_dir']).mkdir(parents=True, exist_ok=True)
    return dict(plan, base_sha=base_sha)


def exec_env(info):
    """执行模型子进程的环境：TMP/TEMP 指向英文临时目录；<前缀>_EXT_WORKTREE 指向专属 worktree；
    配了 python 时 <前缀>_PYTHON 指向复用的解释器。前缀取 external_repo.env_prefix，缺省 AUTOLOOP_EXT。"""
    pre = info.get('env_prefix') or 'AUTOLOOP_EXT'
    env = {'TMP': info['tmp_dir'], 'TEMP': info['tmp_dir'], f'{pre}_EXT_WORKTREE': info['worktree']}
    if info.get('python'):
        env[f'{pre}_PYTHON'] = info['python']
    return env


def changed_files(wt, base_sha):
    """相对基线提交的全部改动：已提交 diff + 未提交 + 未跟踪。"""
    files = []
    rc, out, _ = _git(wt, 'diff', '--name-only', f'{base_sha}', 'HEAD')
    if rc == 0:
        files += [_norm(x) for x in out.splitlines() if x.strip()]
    rc, out, _ = _git(wt, 'status', '--porcelain', '-uall')
    if rc == 0:
        for line in out.splitlines():
            if len(line) < 4:
                continue
            raw = line[3:].strip()
            if ' -> ' in raw:
                raw = raw.split(' -> ', 1)[1].strip()
            if raw.startswith('"') and raw.endswith('"'):
                raw = raw[1:-1]
            files.append(_norm(raw))
    return sorted(dict.fromkeys(f for f in files if f))


def _match(rel, pat):
    import fnmatch
    if rel == pat:
        return True
    if pat.endswith('/**'):
        pre = pat[:-3].rstrip('/')
        return rel == pre or rel.startswith(pre + '/')
    if any(c in pat for c in '*?['):
        return fnmatch.fnmatch(rel, pat)
    return rel.startswith(pat + '/')


def check_scope(wt, base_sha, ext_scopes, *, main_fp_before=None, repo=None):
    """G-SCOPE-EXT：外部 worktree 改动必须全部命中 ext 白名单；主工作区指纹变化只告警。"""
    errs, warns = [], []
    files = changed_files(wt, base_sha)
    allows = [_norm(s) for s in ext_scopes or ()]
    for f in files:
        if not any(_match(f, a) for a in allows):
            errs.append(f'G-SCOPE-EXT 拦截：外部仓库路径 {f} 超出允许写入白名单 {allows}')
    rc, head, _ = _git(wt, 'rev-parse', 'HEAD')
    main_diff = None
    if main_fp_before is not None and repo:
        after = main_status_fingerprint(repo)
        if after.get('ok') and main_fp_before.get('ok') and after['sha256'] != main_fp_before['sha256']:
            b = set(main_fp_before.get('lines') or [])
            a = set(after.get('lines') or [])
            main_diff = {'added': sorted(a - b)[:50], 'removed': sorted(b - a)[:50]}
            warns.append('外部仓库主工作区 git status 在本轮内有变化（可能是他人改动），请监督人工核对 main_worktree_diff')
    return {
        'status': 'FAIL' if errs else 'PASS', 'hard': bool(errs), 'errors': errs, 'warnings': warns,
        'checked': len(files), 'changed_files': files, 'head': head.strip() if rc == 0 else None,
        'base_sha': base_sha, 'main_worktree_diff': main_diff,
    }


def commit_in_scope(wt, files, message):
    """门禁通过后把白名单内仍未提交的改动提交到该分支（只本地提交，不 push、不合并）。"""
    if not files:
        return None
    rc, out, err = _git(wt, 'add', '--', *files)
    if rc != 0:
        return {'ok': False, 'error': (err or out).strip()[-300:]}
    rc, out, err = _git(wt, 'diff', '--cached', '--quiet')
    if rc == 0:
        return {'ok': True, 'committed': False}
    rc, out, err = _git(wt, '-c', 'user.name=autoloop', '-c', 'user.email=autoloop@localhost', 'commit', '-m', message)
    rc2, head, _ = _git(wt, 'rev-parse', 'HEAD')
    return {'ok': rc == 0, 'committed': rc == 0, 'head': head.strip(), 'error': None if rc == 0 else (err or out)[-300:]}


def merge_into_report(rep, ext_res):
    """把 G-SCOPE-EXT 并入 gate_report（硬失败则整体不通过）。"""
    rep = dict(rep)
    gates = dict(rep.get('gates') or {})
    gates['G-SCOPE-EXT'] = ext_res
    rep['gates'] = gates
    if ext_res.get('hard'):
        rep['failed_gates'] = list(rep.get('failed_gates') or []) + ['G-SCOPE-EXT']
        rep['hard_failures'] = list(rep.get('hard_failures') or []) + list(ext_res.get('errors') or [])
        rep['passed'] = False
        rep['only_g_num_failed'] = False
    rep['warnings'] = list(rep.get('warnings') or []) + list(ext_res.get('warnings') or [])
    return rep


def prompt_block(info):
    """给执行模型的外部仓库说明。"""
    return (
        f"\n外部代码仓：只在专属 worktree {info['worktree']}（分支 {info['branch']}，基线 {info.get('base_sha') or info['base_ref']}）里改代码；"
        f"允许改动的仓内路径：{'、'.join(info['ext_scope'])}。外部仓库主工作区 {info['repo']} 一律不碰（不写、不 checkout、不 stash）；"
        f"不 push、不 merge、不删分支。"
        + (f"跑脚本与测试一律在该 worktree 根目录用解释器 {info['python']}（环境变量 {info.get('env_prefix') or 'AUTOLOOP_EXT'}_PYTHON；新 worktree 没有虚拟环境，不要自建、不要 pip 安装）。" if info.get('python') else '')
        + (f"临时目录已设 TMP/TEMP={info['tmp_dir']}（英文路径；临时文件都放这里或 worktree 内，不写项目的非 ASCII 路径）。" if info.get('tmp_dir') else '')
        + f"代码改完在该 worktree 内 git commit 到本分支；iter_metrics.json 的 repro_spec 里写清 ext_commit 与在该 worktree 下的命令。"
    )


def log_worktree(artifacts_dir, rec):
    p = Path(artifacts_dir) / 'ext_worktrees.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
