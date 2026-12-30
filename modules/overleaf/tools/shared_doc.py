#!/usr/bin/env python3
"""在线协作 LaTeX 文档（通过 git 同步）：安全地改、推，查页数，补缺的宏包。只用标准库，git 要在 PATH 里。

  python -I shared_doc.py check [--remote-test]                接入自检：配置齐不齐、clone 对不对、主文件在不在（只汇报）
  python -I shared_doc.py lock acquire|release|status [--who 线名] [--steal]
  python -I shared_doc.py prepare --who 线名 [--name 短名]     拿写锁 → fetch → 整包备份并记下 commit → 开独立 worktree
  python -I shared_doc.py push --who 线名 --worktree 目录       fetch → 远端有新提交就把自己的提交重放到新稿上 → 推（不 force）
  python -I shared_doc.py freeze set --deadline 时间 [--worktree 目录] | status | clear
  python -I shared_doc.py build (--rev 提交 [--repo 仓库] | --dir 目录) [--json]
        跑 compile_cmd，报总页数、每章页数、页数预算、未定义引用、溢出框。--rev 先用 git archive 把那个提交导出到
        ops/shared-doc/builds/ 再编译，正文起止标记只加在导出副本里（不碰 clone 和 worktree）
  python -I shared_doc.py pages --aux main.aux [--toc main.toc] [--log main.log] [--level chapter|section] [--json]
  python -I shared_doc.py stub --log main.log [--dir 目录]      编译缺宏包时写空壳 .sty 顶替，不下载

配置（project.json 的 modules.overleaf.config）：
  remote_url     远端 git 地址（不带凭据）
  repo           本机 clone 的路径（相对项目根或绝对）。只在它的 .git 里加 worktree 和分支，不碰它工作区里未提交的改动
  main_file      主文件名（相对文档根，如 main.tex）；compile_cmd 本地编译命令（记下来给人和智能体照着跑）
  backup_dir     备份放哪（缺省 ops/shared-doc/backups）；backup_mode zip（整包）或 tag（在 clone 里打 bk/ 标签，省空间）
  page_budget    页数预算 {"body": 正文最多几页, "<章标题里的字>": 这一章最多几页}；build 超了就报
  owners         章节所有权 {"<文件通配>": "<线名>"}；push 时改了别人名下的文件就拒绝
  prepush        推送前要过的检查，["build"]、["build", "scan"]（scan 要装 release 模块）
  build_timeout_s  编译超时（缺省 600 秒）
  markers        导出副本里自动加正文起止标记：{"start_before": "<正则：正文第一行>", "end_after": "<正则：正文最后一行>"}，
                 例如 {"start_before": "^\\\\input\\{chapters/01", "end_after": "^\\\\input\\{chapters/09"}
编译时会设两个环境变量：SHARED_DOC_STUBS（空壳宏包目录）和 TEXINPUTS（TeX Live 用）。MiKTeX 不认 TEXINPUTS，
  用 tools/compile_miktex.cmd（-include-directory 引入空壳、-disable-installer 不自动下载、低优先级、跑三遍）。
  remote、branch 远端名和分支（缺省 origin、master）
  worktree_root  独立 worktree 放哪（缺省 ops/shared-doc/worktrees）
  retries        推送时远端又有新提交，最多重放几次（缺省 3）
  lock_stale_hours  写锁多久算过期（缺省 6；过期也不自动抢，要 --steal）
状态都在 <项目根>/ops/shared-doc/：write.lock（写锁）、state.json（冻结、上次推送）、backups/（备份 zip 和说明）。
每次推送追加一行到 ops/shared-doc/pushes.jsonl（时间、线、commit、文件、提交说明里的决定 id、推前检查结果）。
退出码：0 成功；1 用法或前提不满足；2 冲突（已停下，没推）；3 重试用完；4 截止后拒绝推送；5 推前检查没过。
"""
import argparse
import fnmatch
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MOD = 'overleaf'
DEFAULTS = {'remote_url': '', 'repo': '', 'remote': 'origin', 'branch': 'master', 'main_file': 'main.tex', 'compile_cmd': '',
            'backup_dir': 'ops/shared-doc/backups', 'backup_mode': 'zip', 'worktree_root': 'ops/shared-doc/worktrees', 'retries': 3,
            'lock_stale_hours': 6, 'page_budget': {}, 'owners': {}, 'prepush': [], 'build_timeout_s': 600, 'markers': {}}


class Fail(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return Path.cwd()


ROOT = find_root()
STATE_DIR = ROOT / 'ops' / 'shared-doc'


def utcnow():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_time(s):
    s = s.strip().replace(' ', 'T')
    if not s.endswith('Z') and '+' not in s[10:]:
        s += 'Z'
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(timezone.utc)
    except ValueError:
        raise Fail(f'时间写不对：{s}（写成 2026-12-01T09:00Z，按 UTC）')


def cfg():
    try:
        pj = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        pj = {}
    c = dict(DEFAULTS)
    c.update(((pj.get('modules') or {}).get(MOD) or {}).get('config') or {})
    return c


def path_of(raw):
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def git(cwd, *args, check=True):
    p = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, stdin=subprocess.DEVNULL)
    out, err = p.stdout.decode('utf-8', 'replace').strip(), p.stderr.decode('utf-8', 'replace').strip()
    if check and p.returncode != 0:
        raise Fail(f'git {" ".join(args)} 失败：{err or out}')
    return p.returncode, out, err


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def write_json(p, d):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, p)


# ---------- 写锁：同一时间只有一条写入线 ----------

LOCK = STATE_DIR / 'write.lock'


def lock_info():
    return read_json(LOCK, None)


def lock_acquire(who, steal=False):
    if not who:
        raise Fail('要写 --who <线名>')
    cur = lock_info()
    if cur and cur.get('who') != who:
        age = (utcnow() - parse_time(cur['at'])).total_seconds() / 3600
        stale = age > float(cfg()['lock_stale_hours'])
        if not steal:
            raise Fail(f'写锁在 {cur["who"]} 手里（{cur["at"]} 拿的' + ('，已过期，确认那条线不写了再加 --steal' if stale else '') + '）。同一时间只允许一条写入线')
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    write_json(LOCK, {'who': who, 'at': iso(utcnow()), 'pid': os.getpid()})
    return f'写锁归 {who}'


def lock_release(who):
    cur = lock_info()
    if not cur:
        return '没有人拿着写锁'
    if who and cur.get('who') != who:
        raise Fail(f'写锁在 {cur["who"]} 手里，不是 {who}')
    LOCK.unlink()
    return f'已放开写锁（原来在 {cur["who"]} 手里）'


def need_lock(who):
    cur = lock_info()
    if not cur or cur.get('who') != who:
        raise Fail(f'{who} 没拿写锁：先 prepare（或 lock acquire --who {who}）' + (f'；现在锁在 {cur["who"]} 手里' if cur else ''))


# ---------- 准备：fetch、整包备份、独立 worktree ----------

def repo_dir(c):
    if not c['repo']:
        raise Fail(f'project.json 的 modules.{MOD}.config.repo 还没填：填本机 clone 的路径')
    r = path_of(c['repo'])
    if not (r / '.git').exists():
        raise Fail(f'不是 git clone：{r.as_posix()}')
    return r


def prepare(who, name=None):
    c = cfg()
    repo = repo_dir(c)
    msg = [lock_acquire(who)]
    ref = f'{c["remote"]}/{c["branch"]}'
    git(repo, 'fetch', c['remote'])
    _, commit, _ = git(repo, 'rev-parse', ref)
    stamp = utcnow().strftime('%Y%m%d-%H%M%S')
    bdir = path_of(c['backup_dir'])
    bdir.mkdir(parents=True, exist_ok=True)
    if c['backup_mode'] == 'tag':
        tag = f'bk/{stamp}-{commit[:10]}'
        git(repo, 'tag', tag, commit)
        zipf, what = None, f'标签：`{tag}`（在本机 clone 里，不推到远端）'
    else:
        zipf = bdir / f'{stamp}-{commit[:10]}.zip'
        git(repo, 'archive', '--format=zip', '-o', str(zipf), commit)
        what = f'整包：`{zipf.name}`（git archive，只含已提交的内容）'
    note = bdir / f'{stamp}-{commit[:10]}.md'
    note.write_text(f'# 备份 {stamp}\n\n- 远端 {ref} 当时的 commit：`{commit}`\n- {what}\n- 谁要改：{who}\n\n'
                    '## 回退\n\n1. 先拿写锁，确认没有别的线在写。\n'
                    f'2. 在一个新的 worktree 里 `git checkout {commit} -- .` 恢复全部文件，或只恢复某个文件 `git checkout {commit} -- <文件>`。\n'
                    '3. 提交成一个新的“回退”提交，再用本工具 push 推上去（不改写历史，不 force）。\n'
                    '4. 远端历史已经乱了、需要整体替换的，停下问用户，不要自己 force。\n', encoding='utf-8')
    wt = path_of(c['worktree_root']) / (name or who)
    if wt.exists():
        raise Fail(f'worktree 目录已存在：{wt.as_posix()}（换个 --name，或先处理旧的）')
    branch = f'shared-doc/{name or who}-{stamp}'
    git(repo, 'worktree', 'add', '-b', branch, str(wt), commit)
    st = read_json(STATE_DIR / 'state.json', {})
    st.setdefault('worktrees', {})[str(wt.as_posix())] = {'who': who, 'branch': branch, 'base': commit, 'at': iso(utcnow())}
    write_json(STATE_DIR / 'state.json', st)
    msg += [f'备份：{(zipf.as_posix() if zipf else what)}（commit {commit[:10]}，回退办法在 {note.as_posix()}）',
            f'worktree：{wt.as_posix()}（分支 {branch}）。只在这里改，用文件写入工具改 .tex；改完 git commit，再 push']
    return '\n'.join(msg)


# ---------- 推送：先 fetch、重放、不 force，冲突就停 ----------

def push(who, worktree):
    c = cfg()
    need_lock(who)
    wt = path_of(worktree)
    st = read_json(STATE_DIR / 'state.json', {})
    fz = st.get('freeze')
    if fz and utcnow() > parse_time(fz['deadline']):
        raise Fail(f'已过截止时间 {fz["deadline"]}，不再推送（候选提交 {fz.get("candidate", "")[:10]}）。确需再推，先问用户，再 freeze clear', 4)
    _, dirty, _ = git(wt, 'status', '--porcelain', '--untracked-files=no')   # 编译产物（aux、log）不算
    if dirty:
        raise Fail('worktree 里有没提交的改动：先 git commit（或丢掉），再 push')
    ref = f'{c["remote"]}/{c["branch"]}'
    git(wt, 'fetch', c['remote'])
    _, names, _ = git(wt, 'diff', '--name-only', f'{ref}...HEAD')
    files = [x for x in names.splitlines() if x.strip()]
    others = [(f, o) for f in files for pat, o in (c.get('owners') or {}).items() if fnmatch.fnmatch(f, pat) and o != who]
    if others:
        raise Fail('改了别人名下的文件：' + '；'.join(f'{f}（归 {o}）' for f, o in others[:8]) + '。先问那条线或用户，改 owners 再推', 5)
    checks = {}
    for step in c.get('prepush') or []:
        if step == 'build':
            r = build(rev='HEAD', repo=wt)
            checks['build'] = r['ok']
            if not r['ok']:
                raise Fail('推前编译检查没过：' + '；'.join(r['problems']) + f'（详情 {BUILD_REPORT.as_posix()}）', 5)
        elif step == 'scan':
            rel_tool = ROOT / 'modules' / 'release' / 'tools' / 'release.py'
            if not rel_tool.is_file():
                raise Fail('prepush 里有 scan，但没装 release 模块（ops/module.py install release）', 5)
            texs = [f for f in files if f.endswith('.tex')]
            if texs:
                # 只拦这次新增的旧数：远端现稿里原来就有的只提示（不然谁碰那一章都推不了）
                pr = subprocess.run([sys.executable, '-I', str(rel_tool), 'scan', *texs, '--repo', str(wt), '--rev', 'HEAD', '--baseline', ref],
                                    capture_output=True, timeout=300)
                checks['scan'] = pr.returncode == 0
                if pr.returncode != 0:
                    raise Fail('推前旧数扫描：这次改动新增了旧数，没推：\n' + pr.stdout.decode('utf-8', 'replace')[-1500:], 5)
                if '原来就有' in pr.stdout.decode('utf-8', 'replace'):
                    checks['scan_known'] = True
    tries = max(1, int(c['retries']))
    for i in range(1, tries + 1):
        git(wt, 'fetch', c['remote'])
        rc, _, _ = git(wt, 'merge-base', '--is-ancestor', ref, 'HEAD', check=False)
        if rc != 0:
            rc, out, err = git(wt, 'rebase', ref, check=False)
            if rc != 0:
                git(wt, 'rebase', '--abort', check=False)
                raise Fail(f'远端有新提交，和您的改动冲突（第 {i} 次）：已停下，没推。到 worktree 里看冲突的文件，'
                           f'和改那部分的人确认后再改：{(err or out)[:300]}', 2)
        _, ahead, _ = git(wt, 'rev-list', '--count', f'{ref}..HEAD')
        if ahead == '0':
            return '没有要推的提交'
        _, base, _ = git(wt, 'rev-parse', ref)
        rc, out, err = git(wt, 'push', c['remote'], f'HEAD:{c["branch"]}', check=False)
        if rc == 0:
            _, head, _ = git(wt, 'rev-parse', 'HEAD')
            st['last_push'] = {'who': who, 'commit': head, 'at': iso(utcnow()), 'tries': i}
            write_json(STATE_DIR / 'state.json', st)
            _, msgs, _ = git(wt, 'log', '--format=%s %b', f'{base}..HEAD', check=False)
            row = {'at': iso(utcnow()), 'who': who, 'commit': head, 'files': files, 'checks': checks,
                   'decisions': sorted(set(re.findall(r'd-\d{8}-\d{6}-[a-z0-9-]+', msgs or '')))}
            with open(STATE_DIR / 'pushes.jsonl', 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')
            return f'已推送 {head[:10]} 到 {ref}（第 {i} 次尝试；没有 force）。做完了运行 lock release --who {who}'
    raise Fail(f'推了 {tries} 次，远端一直在变：停下，等别人推完再来', 3)


# ---------- 接入自检 ----------

CRED_RE = re.compile(r'://[^/@\s]+@')


def check(remote_test=False):
    """只汇报。返回 (好的, 要处理的) 两个列表。"""
    c = cfg()
    ok, todo = [], []
    if subprocess.run(['git', '--version'], capture_output=True).returncode == 0:
        ok.append('git 能用')
    else:
        todo.append('git 不在 PATH 里：先装 git')
    if not c['remote_url']:
        todo.append('还差远端地址：ops/module.py config overleaf remote_url=<git 地址>')
    elif CRED_RE.search(c['remote_url']):
        todo.append('远端地址里带了用户名或令牌：去掉，凭据交给系统凭据管理器')
    else:
        ok.append(f'远端地址 {c["remote_url"]}')
    repo = path_of(c['repo']) if c['repo'] else None
    if not repo:
        todo.append('还差本地 clone 路径：ops/module.py config overleaf repo=<本机 clone 目录>')
    elif not (repo / '.git').exists():
        todo.append(f'本地 clone 不存在或不是 git 仓库：{repo.as_posix()}（照模块 README 的接入步骤 clone）')
    else:
        rc, url, _ = git(repo, 'remote', 'get-url', c['remote'], check=False)
        if rc != 0:
            todo.append(f'clone 里没有远端 {c["remote"]}')
        elif CRED_RE.search(url):
            todo.append('clone 的远端地址里带了凭据：git remote set-url 改成不带凭据的地址')
        elif c['remote_url'] and url.rstrip('/') != c['remote_url'].rstrip('/'):
            todo.append(f'clone 的远端是 {url}，和配置的 remote_url 不一致')
        else:
            ok.append(f'本地 clone {repo.as_posix()}')
        rc, _, _ = git(repo, 'cat-file', '-e', f'{c["remote"]}/{c["branch"]}:{c["main_file"]}', check=False)
        if rc != 0:
            rc, _, _ = git(repo, 'cat-file', '-e', f'HEAD:{c["main_file"]}', check=False)
        (ok if rc == 0 else todo).append(f'主文件 {c["main_file"]}' + ('' if rc == 0 else
                                         f' 在 {c["remote"]}/{c["branch"]} 和 HEAD 里都找不到：ops/module.py config overleaf main_file=<主文件>'))
        rc_id, ident, _ = git(repo, 'var', 'GIT_COMMITTER_IDENT', check=False)     # 认 clone 的配置、全局配置和环境变量
        if rc_id == 0 and ident:
            ok.append('git 身份 ' + ident.split('<')[0].strip())
        else:
            todo.append('clone 里没配 git 身份，推送时重放提交会失败：git -C "<clone>" config user.name "<名字>" 和 user.email "<邮箱>"'
                        '（只配在这个 clone 里，不用改全局）')
        if remote_test:
            rc, _, err = git(repo, 'ls-remote', c['remote'], check=False)
            (ok if rc == 0 else todo).append('连得上远端' if rc == 0 else f'连不上远端（凭据或网络）：{err[:200]}')
    if not c['compile_cmd']:
        todo.append('还差编译命令：ops/module.py config overleaf compile_cmd="<本地编译命令>"（例如 latexmk -pdf main.tex）')
    else:
        ok.append(f'编译命令 {c["compile_cmd"]}')
    try:
        path_of(c['backup_dir']).mkdir(parents=True, exist_ok=True)
        ok.append(f'备份目录 {path_of(c["backup_dir"]).as_posix()}')
    except OSError as e:
        todo.append(f'备份目录建不了：{e}')
    cur = lock_info()
    ok.append(f'写锁在 {cur["who"]} 手里' if cur else '写锁空着')
    return ok, todo


# ---------- 截止冻结 ----------

def freeze(action, deadline=None, worktree=None):
    st = read_json(STATE_DIR / 'state.json', {})
    if action == 'set':
        c = cfg()
        d = parse_time(deadline)
        if worktree:
            _, cand, _ = git(path_of(worktree), 'rev-parse', 'HEAD')
        else:
            _, cand, _ = git(repo_dir(c), 'rev-parse', f'{c["remote"]}/{c["branch"]}')
        st['freeze'] = {'deadline': iso(d), 'candidate': cand, 'at': iso(utcnow())}
        write_json(STATE_DIR / 'state.json', st)
        return f'已登记：截止 {iso(d)}，候选提交 {cand[:10]}。截止后本工具拒绝推送'
    if action == 'clear':
        st.pop('freeze', None)
        write_json(STATE_DIR / 'state.json', st)
        return '已取消冻结'
    fz = st.get('freeze')
    if not fz:
        return '没有登记截止时间'
    left = (parse_time(fz['deadline']) - utcnow()).total_seconds() / 60
    return f'截止 {fz["deadline"]}（' + (f'还有 {int(left)} 分钟' if left > 0 else '已过') + f'），候选提交 {fz["candidate"][:10]}'


# ---------- 页数：只认本地编译结果 ----------

def _groups_from_end(s):
    """取一行末尾连续的顶层 {…} 组，从右往左。"""
    out, i = [], len(s.rstrip().rstrip('%').rstrip()) - 1
    s = s.rstrip().rstrip('%').rstrip()
    while i >= 0 and s[i] == '}':
        depth, j = 0, i
        while j >= 0:
            if s[j] == '}':
                depth += 1
            elif s[j] == '{':
                depth -= 1
                if depth == 0:
                    break
            j -= 1
        if j < 0:
            break
        out.append(s[j + 1:i])
        i = j - 1
        while i >= 0 and s[i] == ' ':
            i -= 1
    return out


def _clean(title):
    title = re.sub(r'\\numberline\s*\{([^{}]*)\}', r'\1 ', title)
    title = re.sub(r'\\[a-zA-Z@]+\*?\s*', '', title)
    return re.sub(r'[{}]', '', title).strip()


def toc_entries(text, level):
    out = []
    for ln in text.splitlines():
        m = re.match(r'\\contentsline\s*\{(\w+)\}', ln)
        if not m or m.group(1) != level:
            continue
        gs = _groups_from_end(ln[m.end():])
        if len(gs) < 2:
            continue
        # 带 hyperref 时最后一组是锚点：{标题}{页码}{锚点}
        page, title = (gs[1], gs[2]) if len(gs) >= 3 else (gs[0], gs[1])
        out.append({'title': _clean(title), 'page': page.strip()})
    return out


def label_page(aux, name):
    m = re.search(r'\\newlabel\{' + re.escape(name) + r'\}\{\{[^{}]*\}\{([^{}]*)\}', aux)
    return m.group(1) if m else None


def fill_ratio(aux, name):
    m = re.search(r'\\pagecheckfill\{' + re.escape(name) + r'\}\{([\d.]+)pt\}\{([\d.]+)pt\}', aux)
    if not m:
        return None
    tot, goal = float(m.group(1)), float(m.group(2))
    return 0.0 if goal <= 0 or goal > 16000 else round(min(1.0, tot / goal), 3)


def as_int(p):
    return int(p) if p and p.isdigit() else None


def pages(aux_path, toc_path=None, log_path=None, level='chapter'):
    aux = Path(aux_path).read_text(encoding='utf-8', errors='replace')
    toc_path = Path(toc_path) if toc_path else Path(aux_path).with_suffix('.toc')
    log_path = Path(log_path) if log_path else Path(aux_path).with_suffix('.log')
    toc = toc_path.read_text(encoding='utf-8', errors='replace') if toc_path.is_file() else ''
    total = None
    if log_path.is_file():
        m = re.search(r'Output written on .*?\((\d+) pages?', log_path.read_text(encoding='utf-8', errors='replace'), re.S)
        total = int(m.group(1)) if m else None
    ents = toc_entries(toc, level) or (toc_entries(toc, 'section') if level == 'chapter' else [])
    start, end = as_int(label_page(aux, 'pagecheck-start')), as_int(label_page(aux, 'pagecheck-end'))
    notes = []
    if start is None or end is None:
        notes.append('没找到正文起止标记：在正文开头写 \\bodystart、正文结尾写 \\bodyend（\\usepackage{pagecheck}），重新编译两遍')
    if total is None:
        notes.append('没找到编译日志里的总页数（log 不在或没编译完）')
    body = [e for e in ents if as_int(e['page']) is not None and (start is None or as_int(e['page']) >= start)
            and (end is None or as_int(e['page']) <= end)]
    if len(body) < len([e for e in ents if as_int(e['page']) is None]):
        notes.append('有的页码不是阿拉伯数字（比如前言用罗马数字），这些不算进每章页数')
    rows = []
    for i, e in enumerate(body):
        a = as_int(e['page'])
        b = as_int(body[i + 1]['page']) if i + 1 < len(body) else end
        n = (b - a + 1) if (i + 1 == len(body) and b is not None) else (b - a if b is not None else None)
        rows.append({'title': e['title'], 'start': a, 'pages': n})
    return {'total_pages': total, 'body_start': start, 'body_end': end,
            'body_pages': (end - start + 1) if start is not None and end is not None else None,
            'last_page_fill': fill_ratio(aux, 'end'), 'sections': rows, 'notes': notes,
            'basis': '本地编译结果（aux/toc/log），不是估算'}


def pages_text(r):
    L = [f'总页数：{r["total_pages"] if r["total_pages"] is not None else "未知"}（来自编译日志）']
    if r['body_start'] is not None and r['body_end'] is not None:
        fill = f'；最后一页约占 {int(r["last_page_fill"] * 100)}%' if r['last_page_fill'] is not None else ''
        L.append(f'正文：印刷页第 {r["body_start"]} 页到第 {r["body_end"]} 页，共 {r["body_pages"]} 页{fill}')
    for x in r['sections']:
        n = '与下一节同页开始' if x['pages'] == 0 else (f'{x["pages"]} 页' if x['pages'] is not None else '页数未知')
        L.append(f'- {x["title"]}：从第 {x["start"]} 页起，{n}')
    L += [f'注意：{n}' for n in r['notes']]
    return '\n'.join(L)


# ---------- 编译检查：一条命令出页数和问题 ----------

BUILD_REPORT = STATE_DIR / 'build_report.json'


STUBS = STATE_DIR / 'stubs'


def export_rev(repo, rev):
    """git archive 把 rev 导出到 ops/shared-doc/builds/<短号>-<时间>/，返回目录。不碰 clone 的工作区。"""
    import io
    import tarfile
    _, short, _ = git(repo, 'rev-parse', '--short', rev)
    base = STATE_DIR / 'builds' / f'{short}-{utcnow().strftime("%Y%m%d-%H%M%S")}'
    out, n = base, 1
    while out.exists():
        n += 1
        out = base.with_name(f'{base.name}-{n}')
    out.mkdir(parents=True)
    p = subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar', rev], capture_output=True)
    if p.returncode != 0:
        raise Fail(f'git archive 失败：{p.stderr.decode("utf-8", "replace")}')
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as t:
        for m in t.getmembers():
            if m.name.startswith(('/', '..')) or '..' in Path(m.name).parts:
                raise Fail(f'归档里有越界路径：{m.name}')
        t.extractall(out)
    return out


def add_markers(main_tex, markers):
    """只在导出副本里加 \\usepackage{pagecheck}、\\bodystart、\\bodyend。返回提示。"""
    s = main_tex.read_text(encoding='utf-8', errors='replace')
    notes = []
    if '\\usepackage{pagecheck}' not in s:
        s = s.replace('\\begin{document}', '\\usepackage{pagecheck}\n\\begin{document}', 1)
    for mark, key, before in (('\\bodystart', 'start_before', True), ('\\bodyend', 'end_after', False)):
        if mark in s:
            continue
        pat = (markers or {}).get(key)
        if not pat:
            notes.append(f'没配 markers.{key}，也没写 {mark}：正文{"起点" if before else "终点"}没标，页数按全文算')
            continue
        m = re.search(pat, s, re.M)
        if not m:
            notes.append(f'markers.{key} 在主文件里没找到：{pat}')
            continue
        ls = s.rfind('\n', 0, m.start()) + 1
        le = s.find('\n', m.end())
        le = len(s) if le < 0 else le
        s = s[:ls] + mark + '\n' + s[ls:] if before else s[:le] + '\n' + mark + s[le:]
    main_tex.write_text(s, encoding='utf-8')
    return notes


def build(doc_dir=None, rev=None, repo=None):
    c = cfg()
    if not c['compile_cmd']:
        raise Fail('还没登记编译命令：ops/module.py config overleaf compile_cmd="<命令>"')
    notes = []
    if rev:
        d = export_rev(path_of(repo) if repo else repo_dir(c), rev)
        sty = Path(__file__).resolve().parent / 'pagecheck.sty'
        if sty.is_file():
            (d / 'pagecheck.sty').write_bytes(sty.read_bytes())
        if (d / c['main_file']).is_file():
            notes = add_markers(d / c['main_file'], c.get('markers'))
    else:
        d = path_of(doc_dir)
    stem = Path(c['main_file']).stem
    t0 = utcnow()
    STUBS.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, SHARED_DOC_STUBS=str(STUBS), TEXINPUTS=str(STUBS) + '//' + os.pathsep + os.environ.get('TEXINPUTS', ''))
    try:
        p = subprocess.run(c['compile_cmd'], shell=True, cwd=str(d), capture_output=True, timeout=int(c['build_timeout_s']), env=env)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        rc = 'timeout'
    log = d / f'{stem}.log'
    text = log.read_text(encoding='utf-8', errors='replace') if log.is_file() else ''
    undefined = sorted(set(re.findall(r"(?:Reference|Citation) [`']([^']+)' on page", text)))
    missing = sorted(set(re.findall(r"File [`']([\w.-]+\.(?:sty|cls))' not found", text)))
    overfull = len(re.findall(r'Overfull \\hbox', text))
    pg = pages(d / f'{stem}.aux', log_path=log) if (d / f'{stem}.aux').is_file() else None
    problems = []
    if rc != 0:
        problems.append(f'编译命令没成功（{rc}）')
    if undefined:
        problems.append(f'未定义的引用 {len(undefined)} 个：{"、".join(undefined[:8])}')
    if missing:
        problems.append(f'缺宏包 {"、".join(missing)}：shared_doc.py stub --log {log.as_posix()}')
    over = []
    budget = c.get('page_budget') or {}
    if pg:
        if budget.get('body') and pg['body_pages'] and pg['body_pages'] > int(budget['body']):
            over.append(f'正文 {pg["body_pages"]} 页，预算 {budget["body"]} 页')
        for sec in pg['sections']:
            for k, lim in budget.items():
                if k != 'body' and k in sec['title'] and sec['pages'] and sec['pages'] > int(lim):
                    over.append(f'{sec["title"]} {sec["pages"]} 页，预算 {lim} 页')
    problems += [f'超页数预算：{x}' for x in over]
    stubs = sorted(x.stem for x in STUBS.glob('*.sty'))
    r = {'at': iso(t0), 'dir': d.as_posix(), 'rev': rev, 'compile_rc': rc, 'ok': not problems, 'problems': problems, 'notes': notes,
         'overfull_hbox': overfull, 'undefined': undefined, 'missing_packages': missing, 'pages': pg,
         'stubs_used': stubs, 'basis': '本地编译结果' + ('（用了空壳宏包，版面近似）' if stubs else '')}
    write_json(BUILD_REPORT, r)
    return r


def build_text(r):
    L = [('编译检查通过' if r['ok'] else '编译检查有问题') + f'（{r["dir"]}）']
    L += [f'- {x}' for x in r['problems']] + [f'- 注意：{x}' for x in r.get('notes') or []]
    if r.get('stubs_used'):
        L.append(f'- 用了空壳宏包 {"、".join(r["stubs_used"])}：版面近似，最终以在线编译为准')
    if r['overfull_hbox']:
        L.append(f'- 溢出框（Overfull hbox）{r["overfull_hbox"]} 处，看一眼版面')
    if r['pages']:
        L.append(pages_text(r['pages']))
    return '\n'.join(L)


# ---------- 缺宏包：写空壳顶替，不下载 ----------

def stub(log_path, out_dir=None):
    text = Path(log_path).read_text(encoding='utf-8', errors='replace')
    names = sorted(set(re.findall(r"File [`']([\w.-]+)\.sty' not found", text)))
    classes = sorted(set(re.findall(r"File [`']([\w.-]+)\.cls' not found", text)))
    d = path_of(out_dir) if out_dir else ROOT / 'ops' / 'shared-doc' / 'stubs'
    d.mkdir(parents=True, exist_ok=True)
    made = []
    for n in names:
        f = d / f'{n}.sty'
        if not f.exists():
            f.write_text(f'% 空壳：本机没有 {n}.sty，只为能编译看版面。不要提交进共享文档。\n\\NeedsTeXFormat{{LaTeX2e}}\n\\ProvidesPackage{{{n}}}[stub]\n',
                         encoding='utf-8')
        made.append(n)
    L = [f'缺的宏包 {len(names)} 个，已在 {d.as_posix()} 写空壳：{"、".join(made) or "无"}。不自动下载。']
    if names:
        L.append(f'用 shared_doc.py build 编译会自动带上这个目录（TeX Live 认 TEXINPUTS；MiKTeX 不认，用 tools/compile_miktex.cmd，它用 -include-directory）。'
                 f'自己手动编译：TeX Live 设 TEXINPUTS={d.as_posix()}//; ，MiKTeX 加 -include-directory="{d.as_posix()}"')
        L.append('空壳只让编译跑通，用到这些宏包的版面会和真实环境不一样：页数结果要标“缺宏包，空壳顶替”')
    if classes:
        L.append(f'缺文档类 {"、".join(classes)}：空壳顶替不了，停下告诉用户')
    return '\n'.join(L)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='在线协作 LaTeX 文档（git 同步）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    ck = sub.add_parser('check')
    ck.add_argument('--remote-test', action='store_true', help='再试一次连远端（git ls-remote，要凭据和网络）')
    lk = sub.add_parser('lock')
    lk.add_argument('action', choices=['acquire', 'release', 'status'])
    lk.add_argument('--who', default='')
    lk.add_argument('--steal', action='store_true')
    pr = sub.add_parser('prepare')
    pr.add_argument('--who', required=True)
    pr.add_argument('--name')
    pu = sub.add_parser('push')
    pu.add_argument('--who', required=True)
    pu.add_argument('--worktree', required=True)
    fz = sub.add_parser('freeze')
    fz.add_argument('action', choices=['set', 'status', 'clear'])
    fz.add_argument('--deadline')
    fz.add_argument('--worktree')
    bd = sub.add_parser('build')
    bd.add_argument('--dir', help='直接在这个目录里编译')
    bd.add_argument('--rev', help='先把这个提交导出到 ops/shared-doc/builds/ 再编译（推荐：不碰工作区，标记只加在副本里）')
    bd.add_argument('--repo', help='--rev 从哪个仓库导出（缺省配置里的 clone；也可以给 worktree）')
    bd.add_argument('--json', action='store_true')
    pg = sub.add_parser('pages')
    pg.add_argument('--aux', required=True)
    pg.add_argument('--toc')
    pg.add_argument('--log')
    pg.add_argument('--level', default='chapter', choices=['chapter', 'section'])
    pg.add_argument('--json', action='store_true')
    sb = sub.add_parser('stub')
    sb.add_argument('--log', required=True)
    sb.add_argument('--dir')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'check':
            ok, todo = check(a.remote_test)
            print('接入自检（只汇报）：\n' + '\n'.join(f'- 好：{x}' for x in ok) + ('\n' if todo else '')
                  + '\n'.join(f'- 要处理：{x}' for x in todo))
            return 0
        if a.cmd == 'lock':
            if a.action == 'acquire':
                print(lock_acquire(a.who, a.steal))
            elif a.action == 'release':
                print(lock_release(a.who))
            else:
                cur = lock_info()
                print(f'写锁在 {cur["who"]} 手里（{cur["at"]}）' if cur else '没有人拿着写锁')
        elif a.cmd == 'prepare':
            print(prepare(a.who, a.name))
        elif a.cmd == 'push':
            print(push(a.who, a.worktree))
        elif a.cmd == 'freeze':
            if a.action == 'set' and not a.deadline:
                raise Fail('freeze set 要写 --deadline')
            print(freeze(a.action, a.deadline, a.worktree))
        elif a.cmd == 'build':
            if not (a.dir or a.rev):
                raise Fail('build 要给 --rev <提交> 或 --dir <目录>')
            r = build(a.dir, a.rev, a.repo)
            print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else build_text(r))
            return 0 if r['ok'] else 5
        elif a.cmd == 'pages':
            r = pages(a.aux, a.toc, a.log, a.level)
            print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else pages_text(r))
        elif a.cmd == 'stub':
            print(stub(a.log, a.dir))
        return 0
    except Fail as e:
        sys.stderr.write(f'shared_doc.py：{e}\n')
        return e.code
    except OSError as e:
        sys.stderr.write(f'shared_doc.py：{e}\n')
        return 1


if __name__ == '__main__':
    sys.exit(main())
