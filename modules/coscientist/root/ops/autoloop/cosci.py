"""autoloop 可选模块 coscientist：构思锦标赛（借鉴 Google Co-Scientist 的多智能体分工，纯 Python 标准库）。

定位：autoloop 的假设池前面加一段“生成—评审—锦标赛—进化—聚类—元评审”的构思循环；
优胜假设经 promote 改成 queued 后，才交给 autoloop 原有的实验、门禁与复现关卡去验证。
本脚本只做账本与机械规则（打分记录、Elo、配对、去重、收敛判定、反馈汇总），
各角色的“想”由监督/执行模型按 AGENTS 规则完成后，用下列子命令把结果写回。

缺省关闭：project.json 的 modules.coscientist.config.enabled 不是 true 时，除 status 外一律拒绝。

子命令（均接 --root <项目根>，缺省当前目录）：
  status                         看开关、计数与收敛状态（关闭时也能用）
  plan       --goal <文字> [--criterion 名 ...]       研究计划配置（缺省五条评判标准）
  add        --title --claim [--source generation|scientist]   生成角色或用户写入新假设（status=proposed）
  review     <hyp_id> --level initial|full|deep_verify|observation|simulation|tournament
             [--score 标准=分 ...] [--issue 标签 ...] [--search-ref SR-.../bib_key ...] [--assumption-file a.json]
             [--outcome already_explained|other_more_likely|missing_piece|neutral|disproved]（仅 observation）
  cluster                        近似聚类（相似图、簇、近重复标记）
  schedule   [--n 6] [--json]    排下一批对局（相近优先、新与高分优先；前 K 名用多轮辩论，其余单轮）
  match      --winner --loser [--mode debate|single] [--turns N] [--rationale] [--issue ...]   记一局，复用 hyp_pool.pair_rank 更新 Elo
  evolve     --parent H-... [--parent ...] --strategy <策略> --title --claim   进化：只生成新假设，不改父代
  meta-review [--lesson-draft out.json]    汇总评审与对局里的反复问题，写反馈与研究综述
  stats      [--checkpoint] [--json]       调度统计、各来源成效、收敛判定与下一步建议
  promote    [--top-k 2] [--dry]           把通过评审的优胜者（每簇至多一条）改为 queued，交 autoloop 实验
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hyp_pool  # noqa: E402

MODULE = 'coscientist'
VERSION = '1.1.0'
DEFAULT_CRITERIA = ('alignment', 'plausibility', 'novelty', 'testability', 'safety')
REVIEW_LEVELS = ('initial', 'full', 'deep_verify', 'observation', 'simulation', 'tournament')
GATING_LEVELS = ('initial', 'full', 'deep_verify')
SOURCES = ('generation', 'evolution', 'scientist')
SOURCE_ORIGIN = {'generation': 'supervisor', 'evolution': 'supervisor', 'scientist': 'user_addon'}
STRATEGIES = ('grounding', 'feasibility', 'inspiration', 'combination', 'simplification', 'out_of_box')
MATCH_MODES = ('debate', 'single')
DEFAULTS = {
    'enabled': False,
    'state_dir': 'auto/cosci',
    'pool': 'auto/hypotheses.jsonl',
    'criteria': list(DEFAULT_CRITERIA),
    'pass_mean': 6.0,
    'fail_floor': 4.0,
    'full_review_requires_search': True,
    'proximity': {'link_threshold': 0.35, 'dup_threshold': 0.8},
    'tournament': {'top_k_debate': 6, 'matches_per_call': 6, 'min_matches': 3, 'k_factor': 32.0,
                   'requires_full_review': True, 'max_matches_per_hyp': 10, 'max_debate_turns': 10},
    'evolve': {'parent_top_k': 5},
    'convergence': {'top_n': 10, 'patience': 3, 'min_gain': 5.0},
    'budget': {'max_hypotheses': 60, 'max_matches': 400},
    'observation_outcomes': ['already_explained', 'other_more_likely', 'missing_piece', 'neutral', 'disproved'],
    'promote': {'top_k': 2, 'one_per_cluster': True, 'require_full_review': True},
}


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------------- 配置与开关 ----------------

def _merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def load_cfg(root):
    pj = Path(root) / 'project.json'
    raw = {}
    if pj.is_file():
        data = json.loads(pj.read_text(encoding='utf-8-sig'))
        raw = ((data.get('modules') or {}).get(MODULE) or {}).get('config') or {}
    return _merge(DEFAULTS, raw)


def require_enabled(cfg):
    if cfg.get('enabled') is not True:
        raise ValueError('coscientist 模块未启用：在 project.json 的 modules.coscientist.config 里把 enabled 设为 true 才能用（缺省关闭）')


class Ctx:
    """一次调用的上下文：项目根、配置、状态文件与假设池路径。"""

    def __init__(self, root, *, need_enabled=True):
        self.root = Path(root)
        self.cfg = load_cfg(self.root)
        if need_enabled:
            require_enabled(self.cfg)
        self.dir = self.root / self.cfg['state_dir']
        self.pool = self.root / self.cfg['pool']
        self.state_path = self.dir / 'state.json'

    def load(self):
        if self.state_path.is_file():
            st = json.loads(self.state_path.read_text(encoding='utf-8-sig'))
        else:
            st = {}
        st.setdefault('version', 1)
        st.setdefault('plan', {})
        st.setdefault('hyps', {})
        st.setdefault('matches', [])
        st.setdefault('checkpoints', [])
        st.setdefault('clusters', [])
        st.setdefault('cluster_stamp', 0)
        st.setdefault('feedback_version', 0)
        return st

    def save(self, st):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(self.state_path.name + '.tmp')
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
        os.replace(tmp, self.state_path)

    def pool_by_id(self):
        return {x['hyp_id']: x for x in hyp_pool.load_pool(self.pool)}


# ---------------- 计划（研究目标 → 评判标准） ----------------

def plan(root, goal, criteria=None, constraints=None):
    c = Ctx(root)
    st = c.load()
    crit = [str(x).strip() for x in (criteria or c.cfg['criteria']) if str(x).strip()]
    if not str(goal or '').strip():
        raise ValueError('研究目标不能为空')
    st['plan'] = {'goal': str(goal).strip(), 'criteria': list(dict.fromkeys(crit)),
                  'constraints': [str(x).strip() for x in (constraints or []) if str(x).strip()], 'updated_at': utc_now()}
    c.save(st)
    return st['plan']


def _criteria(c, st):
    return list((st.get('plan') or {}).get('criteria') or c.cfg['criteria'])


# ---------------- 生成 / 用户写入 ----------------

def _register(c, st, payload, *, source, parents=(), strategy=''):
    if source not in SOURCES:
        raise ValueError(f'source 须为 {SOURCES}')
    if len(st['hyps']) >= int(c.cfg['budget']['max_hypotheses']):
        raise ValueError(f'已到假设数上限 {c.cfg["budget"]["max_hypotheses"]}（budget.max_hypotheses），先 promote 或收口')
    data = dict(payload)
    data.setdefault('origin', SOURCE_ORIGIN[source])
    data['status'] = 'proposed'
    rec = hyp_pool.add_hypothesis(c.pool, data)
    st['hyps'][rec['hyp_id']] = {'source': source, 'parents': list(parents), 'strategy': strategy, 'reviews': [],
                                 'matches': 0, 'wins': 0, 'cluster': None, 'dup_of': '', 'added_at': utc_now(),
                                 'feedback_version': st.get('feedback_version', 0)}
    return rec


def add(root, title, claim, *, source='generation', hyp_id=None, extra=None):
    if source == 'evolution':
        raise ValueError('进化产物用 evolve 子命令写入（要记父代与策略）')
    c = Ctx(root)
    st = c.load()
    payload = {'title': title, 'falsifiable_claim': claim, **(extra or {})}
    if hyp_id:
        payload['hyp_id'] = hyp_id
    rec = _register(c, st, payload, source=source)
    c.save(st)
    return rec


# ---------------- 反思评审 ----------------

def judge(level, scores, criteria, *, pass_mean, fail_floor, assumptions=None, outcome=''):
    """返回 (verdict, reason)。verdict ∈ pass/fail/info。门槛：均分 ≥ pass_mean 且每项 ≥ fail_floor；
    深度核验：任何“根本性”假定不成立即 fail，非根本性错误只记下留给进化去修。"""
    if level == 'deep_verify':
        bad = [a for a in (assumptions or []) if a.get('fundamental') and not a.get('holds', True)]
        if not assumptions:
            raise ValueError('deep_verify 须给出拆解后的假定清单（assumption-file）')
        if bad:
            return 'fail', '根本性假定不成立：' + '；'.join(str(a.get('text') or '?') for a in bad)
        minor = [a for a in assumptions if not a.get('holds', True)]
        return 'pass', (f'非根本性错误 {len(minor)} 处，留给进化修' if minor else '各假定成立')
    if level == 'observation' and outcome:
        # Note 9.2 的五类结论；观察结果与假设相矛盾即淘汰，其余只记录（“补上缺口”的观察附到假设上）
        return ('fail', '观察与假设矛盾（disproved）') if outcome == 'disproved' else ('info', f'观察结论：{outcome}')
    if level not in GATING_LEVELS:
        return 'info', ''
    missing = [k for k in criteria if k not in scores]
    if missing:
        raise ValueError(f'{level} 评审缺这些标准的分数：{missing}')
    vals = [float(scores[k]) for k in criteria]
    for v in vals:
        if not 0.0 <= v <= 10.0:
            raise ValueError('分数须在 0–10')
    mean = sum(vals) / len(vals)
    low = [k for k in criteria if float(scores[k]) < fail_floor]
    if low:
        return 'fail', f'低于底线 {fail_floor}：{low}'
    if mean < pass_mean:
        return 'fail', f'均分 {mean:.2f} < {pass_mean}'
    return 'pass', f'均分 {mean:.2f}'


def review(root, hyp_id, level, *, scores=None, issues=None, search_refs=None, assumptions=None, note='', outcome=''):
    if level not in REVIEW_LEVELS:
        raise ValueError(f'level 须为 {REVIEW_LEVELS}')
    c = Ctx(root)
    st = c.load()
    meta = st['hyps'].get(hyp_id)
    if meta is None:
        raise ValueError(f'{hyp_id} 不是本模块登记的假设（先 add 或 evolve）')
    refs = [str(x).strip() for x in (search_refs or []) if str(x).strip()]
    if level == 'full' and c.cfg.get('full_review_requires_search') and not refs:
        raise ValueError('full 评审必须带检索依据（--search-ref：search_broker 工单号或已核文献键）；不查文献的新颖性判断不可信')
    if level != 'initial' and not _passed(meta, 'initial'):
        raise ValueError(f'{hyp_id} 还没通过 initial 评审，先做初审')
    outcome = str(outcome or '').strip()
    if outcome and (level != 'observation' or outcome not in c.cfg['observation_outcomes']):
        raise ValueError(f'outcome 只用于 observation 评审，取值 {c.cfg["observation_outcomes"]}')
    verdict, why = judge(level, scores or {}, _criteria(c, st), pass_mean=float(c.cfg['pass_mean']),
                         fail_floor=float(c.cfg['fail_floor']), assumptions=assumptions, outcome=outcome)
    rec = {'level': level, 'verdict': verdict, 'reason': why, 'scores': {k: float(v) for k, v in (scores or {}).items()},
           'issues': [str(x).strip() for x in (issues or []) if str(x).strip()], 'search_refs': refs,
           'assumptions': list(assumptions or []), 'note': str(note or ''), 'outcome': outcome, 'at': utc_now(),
           'feedback_version': st.get('feedback_version', 0)}
    meta['reviews'].append(rec)
    if verdict == 'fail' and level in GATING_LEVELS + ('observation',):
        hyp_pool.update_hypothesis(c.pool, hyp_id, status='parked', blocked_reason=f'cosci {level} 评审未过：{why}')
    c.save(st)
    return rec


def _passed(meta, level):
    rs = [r for r in meta.get('reviews') or [] if r['level'] == level]
    return bool(rs) and rs[-1]['verdict'] == 'pass'


def _failed_any(meta):
    for lv in GATING_LEVELS + ('observation',):
        rs = [r for r in meta.get('reviews') or [] if r['level'] == lv]
        if rs and rs[-1]['verdict'] == 'fail':
            return True
    return False


def eligible(st, pool, need_full=True):
    """能进锦标赛的：本模块登记、池里仍是 proposed/queued、初审通过（need_full 时还要完整评审通过，
    对应补充材料 Note 8 伪代码里“评审完成后才加入锦标赛”）、没有门槛评审失败、不是近重复。"""
    out = []
    for hid, m in st['hyps'].items():
        h = pool.get(hid)
        if not h or h.get('status') not in ('proposed', 'queued'):
            continue
        if not _passed(m, 'initial') or _failed_any(m) or m.get('dup_of'):
            continue
        if need_full and not _passed(m, 'full'):
            continue
        out.append(hid)
    return out


def _need_full(c):
    return bool(c.cfg['tournament'].get('requires_full_review', True))


def _elo(pool, hid):
    return float((pool[hid].get('priority') or {}).get('elo', hyp_pool.DEFAULT_ELO))


# ---------------- 近似聚类 ----------------

_WORD = re.compile(r'[a-z0-9]+')
_CJK = re.compile(r'[一-鿿]')


def tokens(text):
    t = str(text or '').lower()
    out = set(w for w in _WORD.findall(t) if len(w) > 1)
    cjk = ''.join(_CJK.findall(t))
    out |= {cjk[i:i + 2] for i in range(len(cjk) - 1)}
    return out


def similarity(a, b):
    ta = tokens(f"{a.get('title', '')} {a.get('falsifiable_claim', '')}")
    tb = tokens(f"{b.get('title', '')} {b.get('falsifiable_claim', '')}")
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 4)


def cluster(root):
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    ids = [h for h in st['hyps'] if h in pool and pool[h].get('status') in ('proposed', 'queued')]
    link = float(c.cfg['proximity']['link_threshold'])
    dup = float(c.cfg['proximity']['dup_threshold'])
    parent = {h: h for h in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    edges, dups = [], []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            s = similarity(pool[a], pool[b])
            if s >= link:
                edges.append([a, b, s])
                parent[find(a)] = find(b)
            if s >= dup:
                # 留 Elo 高的；平分留先登记的
                keep, drop = (a, b) if (_elo(pool, a), -ids.index(a)) >= (_elo(pool, b), -ids.index(b)) else (b, a)
                if not st['hyps'][drop].get('dup_of'):
                    st['hyps'][drop]['dup_of'] = keep
                    dups.append([drop, keep, s])
    groups = {}
    for h in ids:
        groups.setdefault(find(h), []).append(h)
    clusters = sorted((sorted(g) for g in groups.values()), key=lambda g: (-len(g), g[0]))
    for n, g in enumerate(clusters):
        for h in g:
            st['hyps'][h]['cluster'] = n
    st['clusters'] = clusters
    st['edges'] = edges
    st['cluster_stamp'] = len(st['hyps'])
    c.save(st)
    out = {'clusters': clusters, 'edges': edges, 'duplicates': dups}
    (c.dir / 'proximity.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


# ---------------- 锦标赛 ----------------

def schedule(root, n=None):
    """排对局：相近的优先配对（来自近似图），新来的和高分的优先上场；两边都在前 K 名用多轮辩论，其余单轮。"""
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    t = c.cfg['tournament']
    cap = int(t.get('max_matches_per_hyp') or 0)
    ids = [h for h in eligible(st, pool, _need_full(c)) if not cap or st['hyps'][h]['matches'] < cap]
    n = int(n or t['matches_per_call'])
    remaining = int(c.cfg['budget']['max_matches']) - len(st['matches'])
    n = max(0, min(n, remaining))
    if len(ids) < 2 or n == 0:
        return []
    ranked = sorted(ids, key=lambda h: (-_elo(pool, h), h))
    top = set(ranked[:int(t['top_k_debate'])])
    edge_sim = {}
    for a, b, s in st.get('edges') or []:
        edge_sim[frozenset((a, b))] = s
    played = {}
    for m in st['matches']:
        k = frozenset((m['winner'], m['loser']))
        played[k] = played.get(k, 0) + 1
    cands = []
    for i, a in enumerate(ranked):
        for b in ranked[i + 1:]:
            k = frozenset((a, b))
            sim = edge_sim.get(k)
            if sim is None:
                sim = similarity(pool[a], pool[b])
            fresh = 1.0 / (1 + st['hyps'][a]['matches']) + 1.0 / (1 + st['hyps'][b]['matches'])
            topb = 0.5 * ((a in top) + (b in top))
            close = 1.0 - min(1.0, abs(_elo(pool, a) - _elo(pool, b)) / 400.0)  # Note 8：优先新的或 Elo 相近的
            pr = round(sim * 2.0 + fresh + topb + close - 1.5 * played.get(k, 0), 4)
            cands.append((-pr, a, b))
    cands.sort()
    use, out = {}, []
    for negp, a, b in cands:
        if len(out) >= n:
            break
        if use.get(a, 0) >= 2 or use.get(b, 0) >= 2:
            continue
        mode = 'debate' if a in top and b in top else 'single'
        out.append({'a': a, 'b': b, 'mode': mode, 'priority': -negp})
        use[a] = use.get(a, 0) + 1
        use[b] = use.get(b, 0) + 1
    (c.dir / 'pending_matches.json').parent.mkdir(parents=True, exist_ok=True)
    (c.dir / 'pending_matches.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


def match(root, winner, loser, *, mode='single', rationale='', issues=None, order_swapped=False, turns=None):
    if mode not in MATCH_MODES:
        raise ValueError(f'mode 须为 {MATCH_MODES}')
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    ok = set(eligible(st, pool, _need_full(c)))
    for h in (winner, loser):
        if h not in ok:
            raise ValueError(f'{h} 不在可参赛名单（未登记、未过初审、已淘汰或是近重复）')
    cap = int(c.cfg['tournament'].get('max_matches_per_hyp') or 0)
    for h in (winner, loser):
        if cap and st['hyps'][h]['matches'] >= cap:
            raise ValueError(f'{h} 已赛满 {cap} 局（tournament.max_matches_per_hyp）')
    if turns is not None:
        mx = int(c.cfg['tournament'].get('max_debate_turns') or 10)
        if mode != 'debate' or not 1 <= int(turns) <= mx:
            raise ValueError(f'turns 只用于 debate 对局，取 1–{mx}（Note 9.3：一般 3–5 轮，最多 10 轮）')
    if len(st['matches']) >= int(c.cfg['budget']['max_matches']):
        raise ValueError(f'已到对局上限 {c.cfg["budget"]["max_matches"]}（budget.max_matches）')
    res = hyp_pool.pair_rank(c.pool, winner, loser, k_factor=float(c.cfg['tournament']['k_factor']))
    st['hyps'][winner]['matches'] += 1
    st['hyps'][winner]['wins'] += 1
    st['hyps'][loser]['matches'] += 1
    rec = {'winner': winner, 'loser': loser, 'mode': mode, 'rationale': str(rationale or ''),
           'issues': [str(x).strip() for x in (issues or []) if str(x).strip()], 'order_swapped': bool(order_swapped),
           'turns': None if turns is None else int(turns),
           'elo': res, 'at': utc_now(), 'feedback_version': st.get('feedback_version', 0)}
    st['matches'].append(rec)
    c.save(st)
    return rec


# ---------------- 进化 ----------------

def evolve(root, parents, strategy, title, claim, *, extra=None):
    if strategy not in STRATEGIES:
        raise ValueError(f'strategy 须为 {STRATEGIES}')
    parents = list(dict.fromkeys(str(p).strip() for p in parents if str(p).strip()))
    if not parents:
        raise ValueError('进化至少要一个父代')
    if strategy == 'combination' and len(parents) < 2:
        raise ValueError('combination 要至少两个父代')
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    for p in parents:
        if p not in pool:
            raise ValueError(f'父代 {p} 不在假设池')
    k = int((c.cfg.get('evolve') or {}).get('parent_top_k') or 0)
    if k:  # Note 8：进化取锦标赛前 5 名
        top = sorted(eligible(st, pool, _need_full(c)), key=lambda h: (-_elo(pool, h), h))[:k]
        off = [p for p in parents if p not in top]
        if off:
            raise ValueError(f'父代须在锦标赛前 {k} 名内（evolve.parent_top_k）：{off}')
    before = {p: json.dumps(pool[p], sort_keys=True) for p in parents}
    rec = _register(c, st, {'title': title, 'falsifiable_claim': claim, **(extra or {})},
                    source='evolution', parents=parents, strategy=strategy)
    after = c.pool_by_id()
    for p in parents:  # 父代原样保留：新假设要自己去锦标赛里赢
        if json.dumps(after[p], sort_keys=True) != before[p]:
            raise RuntimeError(f'进化改动了父代 {p}')
    c.save(st)
    return rec


# ---------------- 元评审与研究综述 ----------------

def meta_review(root, *, min_count=2, lesson_draft=None):
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    crit = _criteria(c, st)
    issue_n, issue_src = {}, {}
    crit_sum, crit_n = {k: 0.0 for k in crit}, {k: 0 for k in crit}
    for hid, m in st['hyps'].items():
        for r in m.get('reviews') or []:
            for i in r.get('issues') or []:
                issue_n[i] = issue_n.get(i, 0) + 1
                issue_src.setdefault(i, set()).add(hid)
            for k, v in (r.get('scores') or {}).items():
                if k in crit_sum:
                    crit_sum[k] += float(v)
                    crit_n[k] += 1
    for mt in st['matches']:
        for i in mt.get('issues') or []:
            issue_n[i] = issue_n.get(i, 0) + 1
            issue_src.setdefault(i, set()).add(mt['loser'])
    recurring = sorted(((n, i) for i, n in issue_n.items() if n >= min_count), key=lambda x: (-x[0], x[1]))
    crit_mean = {k: round(crit_sum[k] / crit_n[k], 2) for k in crit if crit_n[k]}
    weakest = sorted(crit_mean.items(), key=lambda kv: kv[1])[:2]
    st['feedback_version'] = int(st.get('feedback_version', 0)) + 1
    fv = st['feedback_version']
    lines = [f'# 元评审反馈 v{fv}', '', f'生成时间：{utc_now()}；评审 {sum(len(m["reviews"]) for m in st["hyps"].values())} 条，对局 {len(st["matches"])} 局。', '',
             '## 给评审（反思）：下一轮每条评审都要检查这些点', '']
    lines += [f'- {i}（出现 {n} 次，涉及 {len(issue_src[i])} 条假设）' for n, i in recurring] or ['- 暂无反复出现的问题']
    lines += ['', '## 给生成与进化：选用，别为迎合评审而过拟合', '']
    lines += [f'- 平均分最低的标准：{k} = {v}' for k, v in weakest] or ['- 暂无评分数据']
    lines += [f'- 避开反复出现的问题：{i}' for n, i in recurring[:3]]
    c.dir.mkdir(parents=True, exist_ok=True)
    (c.dir / 'meta_review.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    ov = overview_lines(st, pool, top_n=int(c.cfg['convergence']['top_n']), need_full=_need_full(c))
    (c.dir / 'overview.md').write_text('\n'.join(ov) + '\n', encoding='utf-8')
    c.save(st)
    out = {'feedback_version': fv, 'recurring': [{'issue': i, 'count': n} for n, i in recurring], 'criteria_mean': crit_mean,
           'files': [(c.dir / 'meta_review.md').as_posix(), (c.dir / 'overview.md').as_posix()]}
    if lesson_draft and recurring:
        n, issue = recurring[0]
        draft = {
            'lesson_id': 'lesson-cosci-' + (re.sub(r'[^a-z0-9]+', '-', issue.lower()).strip('-') or f'issue-{fv}'),
            'title': f'构思锦标赛里反复出现的问题：{issue}', 'category': 'hypothesis_pattern', 'polarity': 'pitfall',
            'scope_level': 'project_specific', 'trigger_keywords': [issue], 'precondition': '构思阶段生成或进化假设时',
            'action_rule': f'写假设前先自查“{issue}”；评审时逐条核对', 'gate_check_id': '', 'priority_delta': -0.5,
            'evidence_runs': [], 'sources': [{'path': (c.dir / 'meta_review.md').as_posix(), 'heading': f'元评审反馈 v{fv}',
                                              'quote': issue, 'evidence': 'observation'}],
            'phenomenon': f'{n} 次评审或对局指出同一问题', 'root_cause': '待监督确认', 'fix': '待监督确认',
            'prevent': '把该问题写进评审清单与生成提示',
        }
        Path(lesson_draft).write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding='utf-8')
        out['lesson_draft'] = str(lesson_draft)
    return out


def overview_lines(st, pool, top_n=10, need_full=True):
    ids = sorted(eligible(st, pool, need_full), key=lambda h: (-_elo(pool, h), h))[:top_n]
    lines = ['# 研究综述（构思锦标赛当前前列）', '']
    if not ids:
        return lines + ['（还没有可参赛的假设）']
    for h in ids:
        m = st['hyps'][h]
        lines.append(f'## {h}  Elo {_elo(pool, h):.0f}  簇 {m.get("cluster")}  来源 {m["source"]}'
                     + (f'（{m["strategy"]}，父代 {"、".join(m["parents"])}）' if m['parents'] else ''))
        lines.append(f'- 标题：{pool[h]["title"]}')
        lines.append(f'- 可证伪声明：{pool[h]["falsifiable_claim"]}')
        for r in m.get('reviews') or []:
            lines.append(f'- 评审 {r["level"]}：{r["verdict"]} {r["reason"]}' + (f'；问题：{"、".join(r["issues"])}' if r['issues'] else ''))
        lines.append(f'- 对局 {m["matches"]} 局，胜 {m["wins"]}')
        lines.append('')
    return lines


# ---------------- 监督：统计、收敛与下一步 ----------------

def stats(root, *, checkpoint=False):
    c = Ctx(root, need_enabled=checkpoint)
    st = c.load()
    pool = c.pool_by_id()
    t, conv, bud = c.cfg['tournament'], c.cfg['convergence'], c.cfg['budget']
    ids = eligible(st, pool, _need_full(c))
    elos = sorted((_elo(pool, h) for h in ids), reverse=True)
    top_n = int(conv['top_n'])
    top_avg = round(sum(elos[:top_n]) / len(elos[:top_n]), 2) if elos else None
    best = elos[0] if elos else None
    unreviewed = [h for h, m in st['hyps'].items() if h in pool and pool[h].get('status') in ('proposed', 'queued')
                  and not any(r['level'] == 'initial' for r in m.get('reviews') or [])]
    need_full_rev = [h for h, m in st['hyps'].items() if _need_full(c) and h in pool
                     and pool[h].get('status') in ('proposed', 'queued') and _passed(m, 'initial')
                     and not _failed_any(m) and not m.get('dup_of')
                     and not any(r['level'] == 'full' for r in m.get('reviews') or [])]
    under = [h for h in ids if st['hyps'][h]['matches'] < int(t['min_matches'])]
    cap = int(t.get('max_matches_per_hyp') or 0)
    by_src = {}
    for h in ids:
        by_src.setdefault(st['hyps'][h]['source'], []).append(_elo(pool, h))
    eff = {s: round(sum(v) / len(v), 2) for s, v in by_src.items()}
    if checkpoint:
        st['checkpoints'].append({'at': utc_now(), 'top_avg': top_avg, 'best': best, 'n_matches': len(st['matches']),
                                  'n_hyps': len(st['hyps'])})
        c.save(st)
    cps = [x for x in st['checkpoints'] if x.get('top_avg') is not None]
    pat = int(conv['patience'])
    converged = plateau = False
    gain = None
    if len(cps) > pat:
        gain = round(cps[-1]['top_avg'] - cps[-1 - pat]['top_avg'], 2)
        plateau = gain < float(conv['min_gain']) and not under
        # Note 8：分数稳定后先让进化改前几名；平台期内已试过进化仍不涨，才判收敛
        since = cps[-1 - pat]['at']
        evolved = any(m['source'] == 'evolution' and m.get('added_at', '') >= since for m in st['hyps'].values())
        converged = plateau and evolved
    all_capped = bool(ids) and cap > 0 and all(st['hyps'][h]['matches'] >= cap for h in ids)
    budget_hit = (len(st['matches']) >= int(bud['max_matches']) or len(st['hyps']) >= int(bud['max_hypotheses'])
                  or all_capped)
    nxt = []
    if converged or budget_hit:
        nxt.append({'action': 'meta-review+promote', 'why': '已收敛' if converged else '已到预算上限'})
    elif plateau:
        nxt.append({'action': 'evolve', 'weight': 3, 'why': f'前 {top_n} 名均 Elo 在 {pat} 个检查点内涨幅不足，先进化前几名'})
    else:
        if need_full_rev:
            nxt.append({'action': 'review-full', 'weight': 3, 'why': f'{len(need_full_rev)} 条待完整评审（带检索）'})
        if unreviewed:
            nxt.append({'action': 'review', 'weight': 3, 'why': f'{len(unreviewed)} 条未初审'})
        if len(st['hyps']) > int(st.get('cluster_stamp', 0)):
            nxt.append({'action': 'cluster', 'weight': 2, 'why': '有新假设未聚类'})
        if under and len(ids) >= 2:
            nxt.append({'action': 'schedule+match', 'weight': 3, 'why': f'{len(under)} 条对局不足 {t["min_matches"]} 局'})
        g, e = eff.get('generation'), eff.get('evolution')
        if g is not None and e is not None:
            w_e = 2 if e > g else 1
            nxt.append({'action': 'evolve', 'weight': w_e, 'why': f'进化均 Elo {e} vs 生成 {g}'})
            nxt.append({'action': 'generate', 'weight': 3 - w_e, 'why': '保持探索面'})
        else:
            nxt.append({'action': 'evolve' if len(ids) >= 2 else 'generate', 'weight': 1, 'why': '样本不足，先扩充'})
    return {'enabled': c.cfg.get('enabled') is True, 'module_version': VERSION, 'n_hypotheses': len(st['hyps']),
            'eligible': len(ids), 'unreviewed': len(unreviewed), 'under_matched': len(under), 'n_matches': len(st['matches']),
            'top_avg_elo': top_avg, 'best_elo': best, 'source_mean_elo': eff, 'checkpoints': len(st['checkpoints']),
            'recent_gain': gain, 'plateau': plateau, 'converged': converged, 'awaiting_full_review': len(need_full_rev), 'budget_hit': budget_hit, 'next': nxt,
            'feedback_version': st.get('feedback_version', 0)}


# ---------------- 交给 autoloop ----------------

def promote(root, top_k=None, dry=False):
    c = Ctx(root)
    st = c.load()
    pool = c.pool_by_id()
    pc = c.cfg['promote']
    k = int(top_k or pc['top_k'])
    ids = sorted(eligible(st, pool, _need_full(c)), key=lambda h: (-_elo(pool, h), h))
    picked, seen = [], set()
    for h in ids:
        m = st['hyps'][h]
        if pool[h].get('status') != 'proposed':
            continue
        if pc.get('require_full_review') and not _passed(m, 'full'):
            continue
        if pc.get('one_per_cluster') and m.get('cluster') is not None:
            if m['cluster'] in seen:
                continue
            seen.add(m['cluster'])
        picked.append(h)
        if len(picked) >= k:
            break
    if not dry:
        for h in picked:
            hyp_pool.update_hypothesis(c.pool, h, status='queued')
            st['hyps'][h]['promoted_at'] = utc_now()
        c.save(st)
    return {'promoted': picked, 'dry': bool(dry)}


def status(root):
    return stats(root, checkpoint=False)


# ---------------- 命令行 ----------------

def _kv(pairs):
    out = {}
    for p in pairs or []:
        if '=' not in p:
            raise ValueError(f'--score 要写成 标准=分：{p!r}')
        k, v = p.split('=', 1)
        out[k.strip()] = float(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='autoloop 可选模块 coscientist：构思锦标赛（缺省关闭）')
    ap.add_argument('--root', default='.', help='项目根（含 project.json）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('status')
    p = sub.add_parser('plan')
    p.add_argument('--goal', required=True)
    p.add_argument('--criterion', action='append', default=[])
    p.add_argument('--constraint', action='append', default=[])
    p = sub.add_parser('add')
    p.add_argument('--title', required=True)
    p.add_argument('--claim', required=True)
    p.add_argument('--source', default='generation', choices=['generation', 'scientist'])
    p.add_argument('--hyp-id')
    p = sub.add_parser('review')
    p.add_argument('hyp_id')
    p.add_argument('--level', required=True, choices=list(REVIEW_LEVELS))
    p.add_argument('--score', action='append', default=[])
    p.add_argument('--issue', action='append', default=[])
    p.add_argument('--search-ref', action='append', default=[])
    p.add_argument('--assumption-file')
    p.add_argument('--note', default='')
    p.add_argument('--outcome', default='', help='observation 评审结论：already_explained|other_more_likely|missing_piece|neutral|disproved')
    sub.add_parser('cluster')
    p = sub.add_parser('schedule')
    p.add_argument('--n', type=int)
    p = sub.add_parser('match')
    p.add_argument('--winner', required=True)
    p.add_argument('--loser', required=True)
    p.add_argument('--mode', default='single', choices=list(MATCH_MODES))
    p.add_argument('--rationale', default='')
    p.add_argument('--turns', type=int, help='debate 对局的轮数（1–max_debate_turns）')
    p.add_argument('--issue', action='append', default=[])
    p.add_argument('--order-swapped', action='store_true')
    p = sub.add_parser('evolve')
    p.add_argument('--parent', action='append', required=True)
    p.add_argument('--strategy', required=True, choices=list(STRATEGIES))
    p.add_argument('--title', required=True)
    p.add_argument('--claim', required=True)
    p = sub.add_parser('meta-review')
    p.add_argument('--min-count', type=int, default=2)
    p.add_argument('--lesson-draft')
    p = sub.add_parser('stats')
    p.add_argument('--checkpoint', action='store_true')
    p = sub.add_parser('promote')
    p.add_argument('--top-k', type=int)
    p.add_argument('--dry', action='store_true')
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        if a.cmd == 'status':
            res = status(a.root)
        elif a.cmd == 'plan':
            res = plan(a.root, a.goal, a.criterion or None, a.constraint)
        elif a.cmd == 'add':
            res = add(a.root, a.title, a.claim, source=a.source, hyp_id=a.hyp_id)
        elif a.cmd == 'review':
            asm = json.loads(Path(a.assumption_file).read_text(encoding='utf-8-sig')) if a.assumption_file else None
            res = review(a.root, a.hyp_id, a.level, scores=_kv(a.score), issues=a.issue, search_refs=a.search_ref,
                         assumptions=asm, note=a.note, outcome=a.outcome)
        elif a.cmd == 'cluster':
            res = cluster(a.root)
        elif a.cmd == 'schedule':
            res = schedule(a.root, a.n)
        elif a.cmd == 'match':
            res = match(a.root, a.winner, a.loser, mode=a.mode, rationale=a.rationale, issues=a.issue, order_swapped=a.order_swapped,
                        turns=a.turns)
        elif a.cmd == 'evolve':
            res = evolve(a.root, a.parent, a.strategy, a.title, a.claim)
        elif a.cmd == 'meta-review':
            res = meta_review(a.root, min_count=a.min_count, lesson_draft=a.lesson_draft)
        elif a.cmd == 'stats':
            res = stats(a.root, checkpoint=a.checkpoint)
        elif a.cmd == 'promote':
            res = promote(a.root, a.top_k, a.dry)
        else:
            return 2
    except (ValueError, OSError) as exc:
        print(f'COSCI_ERROR: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
