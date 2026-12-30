"""旧项目升级前的只读体检：用新版工具去读旧知识库，报出要处理的东西。不写旧项目的任何文件。

用法：
  python migrate_report.py <旧项目的 knowledge 目录> [--project-root <旧项目根>] [--trial <临时目录>] [--query "问题" ...]
                           [--deny <路径或通配> ...] [--deny-config <守卫配置.json> ...] [--rule-docs <文件或目录> ...]

禁区：条目的来源可以指向任何文件，校验时要去读原文核对摘录。来源落在禁区里的不读，只计数。禁区从这几处合起来：
  模板自带的用户级配置 user-level/privacy_guard.json（自动带上）；旧项目根下 project.json 的 guard（有就带上）；
  --deny-config 给的别的守卫配置；--deny 临时加的路径或通配（相对路径按旧项目根算）。
规则文档：缺省只看项目根和 knowledge 下几个常见文件名。规则写在别处（比如单独的协作目录）时用 --rule-docs 指过去，
  可以给文件，也可以给目录（取目录里第一层的 .md）。

报告内容（只有计数和 id，不打印条目正文）：
  1. 条目和决定记录的数量、类型分布。
  2. 新版校验会报的错，按原因归类；并给出“迁移期配置”，说明加了这份配置后还剩多少错。
  3. 现行性未判定的旧决定记录有多少（新版缺省不再出现在检索里）。
  4. 关系类型、代际取值里新版不认识的。
  5. 规则散落：在项目根的几份常见文档和 --rule-docs 指的文档里，重复出现的规则行有多少（给硬规则归一用）。
  6. 给了 --trial：在临时目录里试建一份新索引，报耗时和大小；给了 --query 就试查，给出前几条的 id 和标题。
"""
import argparse
import collections
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

sys.dont_write_bytecode = True      # 不往模板目录里写 __pycache__
TEMPLATE_TOOLS = Path(__file__).resolve().parents[1] / 'modules' / 'kb' / 'root' / 'knowledge' / 'tools'   # 知识库工具在 kb 模块里
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'template' / 'knowledge' / 'tools'))          # 核心共享库（filelock）
sys.path.insert(0, str(TEMPLATE_TOOLS))
import decisions as dec  # noqa: E402
import kb  # noqa: E402
import search  # noqa: E402

RULE_DOCS = ['HOST.md', 'AGENTS.md', 'COORDINATOR.md', 'README.md', 'KNOWLEDGE_INDEX.md']
USER_LEVEL_DENY = Path(__file__).resolve().parents[1] / 'user-level' / 'privacy_guard.json'


def bundled_module(rel):
    """只加载本套件的实现，被检工程只提供声明和数据。"""
    base = Path(__file__).resolve().parents[1] / 'template' / '.synapse'
    path = base / rel
    if not path.is_file() or path.resolve() != path:
        raise ValueError('missing or linked bundled implementation: ' + rel)
    spec = importlib.util.spec_from_file_location('_migration_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rule_doc_files(proj, root, extra):
    """要比对规则行的文档：项目根和 knowledge 下的常见文件名，加上 --rule-docs 给的文件或目录（目录只取第一层 .md）。禁区里的不读。"""
    files, skipped = [], 0
    cands = [base / name for name in RULE_DOCS for base in (proj, root)]
    for raw in extra:
        p = Path(raw)
        p = p if p.is_absolute() else proj / p
        if kb.source_denied(root, p):
            skipped += 1
            continue
        if p.is_dir():
            cands += sorted(x for x in p.glob('*.md'))
        else:
            cands.append(p)
    seen = set()
    for p in cands:
        key = str(p).casefold()
        if key in seen:
            continue
        seen.add(key)
        if kb.source_denied(root, p):
            skipped += 1
        elif p.is_file():
            files.append(p)
    return files, skipped


def classify_error(msg):
    table = [('决定不写成条目', 'kind=decision 的条目'), ('decisions 字段挂上', '自称用户决定却没挂决定 id'), ('无效关系', '关系类型不认识或目标不存在'),
             ('generations', '代际字段'), ('未在原文找到', '摘录在原文里找不到'), ('来源不可读', '来源文件不存在'), ('来源必须是本地文本文件', '来源后缀不在允许列表'),
             ('批注式过时', '批注式过时'), ('不允许自关联', '自关联'), ('snapshot 缺少', '快照缺时间'), ('失效时间', '一时的事实缺失效时间'),
             ('code_refs', 'code_refs 文件不存在'), ('缺字段', '缺必填字段'), ('决定', '决定记录本身的问题')]
    for key, name in table:
        if key in msg:
            return name
    return '其他'


def run_validate(root, conf_override):
    kb._migration_view=True
    kb._CONFIG_CACHE.clear()
    base = kb.cfg(root)
    conf = json.loads(json.dumps(base))
    for k, v in conf_override.items():
        conf[k] = {**conf.get(k, {}), **v} if isinstance(v, dict) and isinstance(conf.get(k), dict) else v
    kb._CONFIG_CACHE[str(Path(root).resolve())] = conf
    entries, recs, agi, errors, warnings, _ = kb._validate_all_with_agi(root, drift=[])
    return entries, recs, agi, errors, warnings, conf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('knowledge')
    ap.add_argument('--project-root')
    ap.add_argument('--trial')
    ap.add_argument('--query', action='append', default=[])
    ap.add_argument('--deny', action='append', default=[], help='临时加的禁区：路径或通配，可多次；相对路径按旧项目根算')
    ap.add_argument('--deny-config', action='append', default=[], help='别的守卫配置文件（里面的 deny_paths、deny_globs 算禁区），可多次')
    ap.add_argument('--no-user-level-deny', action='store_true', help='不自动带上模板自带的用户级禁区配置（一般不要用）')
    ap.add_argument('--rule-docs', action='append', default=[], help='另外要比对规则行的文件或目录，可多次；规则写在项目外的协作目录时用')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    root = Path(a.knowledge).resolve()
    proj = Path(a.project_root).resolve() if a.project_root else root.parent
    host = root.parent / '.synapse'
    protocol = host / 'host_protocol.py'
    if host.resolve() != host or protocol.is_symlink() or not protocol.is_file():
        ap.error('UNMANAGED_HOST: neutral project required')
    try:
        bundled_module('host_protocol.py').reject_legacy_host(root.parent)
        guard = bundled_module('hooks/guard.py')
    except (OSError, TypeError, ValueError, AttributeError) as exc:
        ap.error(str(exc))
    # kb 默认先查工程自身的守卫。体检只用随套件发行的实现，仍合并工程的访问规则。
    previous = kb._guard_module
    try:
        kb._guard_module = lambda root: guard
        return report(ap, a, root, proj)
    finally:
        kb._guard_module = previous
        kb._DENY_CACHE.clear()


def report(ap, a, root, proj):
    out = {'knowledge': str(root)}

    # 禁区先定好，后面任何一步读文件之前都会查
    deny_configs = [str(Path(x).resolve()) for x in a.deny_config]
    if not a.no_user_level_deny and USER_LEVEL_DENY.is_file():
        deny_configs.append(str(USER_LEVEL_DENY))
    if (proj / 'project.json').is_file() and proj != root.parent:
        deny_configs.append(str(proj / 'project.json'))
    kb.EXTRA_DENY_CONFIGS[:] = deny_configs
    kb.EXTRA_DENY[:] = [x if Path(x).is_absolute() else str(proj / x) for x in a.deny]

    import source_policy as policy
    original_policy=policy.current(root)
    if a.trial:
        trial=Path(a.trial).absolute()
        policy.path_ok(root,trial)
        if (trial.exists() or trial.is_symlink() or trial.resolve()!=trial or not trial.parent.is_dir()
                or trial.is_relative_to(proj) or trial.is_relative_to(root.parent)):
            ap.error("trial must be a new external directory under an existing authorized parent")
    entries, recs, agi, errors, warnings, _ = run_validate(root, {})
    # Restricted health check: only aggregate skipped citations. Never build or expose examples.
    skipped=sum(w.startswith('[denied_source]') for w in warnings)
    if skipped and not a.trial:
        policy.recheck(root,original_policy)
        summary={'status':'SOURCE_ACCESS_REQUIRED','limited':True,
                 '禁区':{'用了哪些守卫配置':deny_configs+([str(root.parent/'project.json')] if (root.parent/'project.json').is_file() else []),
                       '来源在禁区里、没有读的':skipped},
                 '新版校验_不加迁移配置':{'按原因':dict(collections.Counter(classify_error(m) for m in errors))}}
        print(json.dumps(summary,ensure_ascii=False,indent=1))
        return 0
    policy.check(root,entries+recs+agi)
    out['智能体决策数']=len(agi)
    out['条目'] = {'总数': len(entries), '按类型': dict(collections.Counter(e.get('kind') for e in entries).most_common()),
                 '按状态': dict(collections.Counter(e.get('status') for e in entries).most_common())}
    out['决定记录'] = {'总数': len(recs), '按状态': dict(collections.Counter(r.get('status') for r in recs).most_common()),
                   '未归话题且现行': sum(1 for r in recs if r.get('status') == 'current' and r.get('topic') == dec.UNSORTED)}
    out['禁区'] = {'用了哪些守卫配置': deny_configs + ([str(root.parent / 'project.json')] if (root.parent / 'project.json').is_file() else []),
                 '临时加的': list(kb.EXTRA_DENY), '来源在禁区里、没有读的': sum(1 for w in warnings if w.startswith('[denied_source]'))}
    out['新版校验_不加迁移配置'] = {'错误数': len(errors), '按原因': dict(collections.Counter(classify_error(m) for m in errors).most_common()),
                            '警告数': len(warnings)}

    rel_types = collections.Counter(r.get('type') for e in entries for r in (e.get('relations') or []) if isinstance(r, dict))
    extra_rel = sorted(t for t in rel_types if t not in kb.RELATIONS)
    self_rel = sorted({r.get('type') for e in entries for r in (e.get('relations') or []) if isinstance(r, dict) and r.get('target') == e.get('id')})
    gens = sorted({g for e in entries for g in (e.get('generations') or []) if isinstance(g, str)} - {'common', 'unknown'})
    suffixes = sorted({Path(str(s.get('path', ''))).suffix.lower() for e in entries for s in (e.get('sources') or []) if isinstance(s, dict)}
                      - set(kb.DEFAULT_CONFIG['source_suffixes']) - {''})
    override = {'legacy': {'allow_decision_kind': True, 'user_decision_needs_id': 'warn'}}
    if extra_rel:
        override['extra_relations'] = extra_rel
    if self_rel:
        override['self_relations'] = self_rel
    if gens:
        override['generations'] = gens
    if suffixes:
        override['source_suffixes'] = kb.DEFAULT_CONFIG['source_suffixes'] + suffixes
    if extra_rel:
        override['search'] = {'edge_weight': {**kb.DEFAULT_CONFIG['search']['edge_weight'], **{t: 0 for t in extra_rel}}}
    entries2, recs2, agi2, errors2, warnings2, conf2 = run_validate(root, override)
    out['建议的迁移期配置_写进kb-config.json'] = override
    out['新版校验_加迁移配置后'] = {'错误数': len(errors2), '按原因': dict(collections.Counter(classify_error(m) for m in errors2).most_common()),
                           '错误样例': errors2[:8], '警告数': len(warnings2),
                           '警告按类': dict(collections.Counter((re.match(r'\[(\w+)\]', w) or [None, 'legacy'])[1] for w in warnings2).most_common())}
    out['要逐步清的存量'] = {
        'kind=decision 的条目': sum(1 for e in entries if e.get('kind') == 'decision'),
        '证据写用户决定但没挂决定 id 的条目': sum(1 for e in entries if not e.get('decisions')
                                   and any(isinstance(s, dict) and s.get('evidence') == 'user_decision' for s in e.get('sources') or [])),
        '现行性未判定的旧决定（新版缺省不出现在检索里）': sum(1 for r in recs if r.get('status') == 'unknown'),
        '带失效时间的条目': sum(1 for e in entries if e.get('expires_at') or e.get('valid_until')),
    }

    # 规则散落：几份常见文档里以 “- ” 开头的行，去掉标点空白后相同或互相包含的算重复
    seen = collections.defaultdict(set)
    docs, skipped = rule_doc_files(proj, root, a.rule_docs)

    def shown(p):
        return str(p.relative_to(proj)) if p.is_relative_to(proj) else str(p)
    for p in docs:
        for line in p.read_text(encoding='utf-8-sig', errors='replace').splitlines():
            s = line.strip()
            if s.startswith('- ') and len(s) >= 14:
                seen[search.compact(s)[:40]].add(shown(p))
    out['规则散落'] = {'查了哪些文件': [shown(p) for p in docs], '在禁区里没读的': skipped,
                   '在两份以上文档里重复出现的规则行': sum(1 for v in seen.values() if len(v) >= 2),
                   '说明': '只是按行粗略比对；规则写在别处的用 --rule-docs 指过去；任务书模板、交接、角色说明里的复述要人工找'}

    if a.trial:
        policy.recheck(root,original_policy)
        policy.check(root,entries2+recs2+agi2)
        trial.mkdir(exist_ok=False)
        (trial / 'generated').mkdir(exist_ok=False)
        t0 = time.perf_counter()
        dec.link_entries(root, entries2, recs2)
        topics = dec.load_topics(root)
        items = entries2 + [kb.decision_item(r, topics, root) for r in recs2] + [kb.agi_decision_item(r,root) for r in agi2]
        db = trial / 'generated' / 'index.sqlite'
        policy.path_ok(root,db)
        with db.open('xb'):pass
        con = sqlite3.connect(db)
        try:
            extra = search.build_index(con, items, kb.load_docs(root), conf2)
            policy.stamp(root,con,original_policy,items)
        finally:
            con.close()
        out['试建索引'] = {'位置': str(db), '秒': round(time.perf_counter() - t0, 1), 'MB': round(db.stat().st_size / 1e6, 1), **extra}
        tries = []
        for q in a.query:
            r = search.query(root, q, conf=conf2, log=False,trial=trial)
            tries.append({'q': q, 'ms': r['ms'], '字节': len(json.dumps(r, ensure_ascii=False).encode('utf-8')), 'miss': r['miss'],
                          '前几条': [f'{x["id"]}｜{x["title"][:40]}' for x in r['results'][:4]],
                          '关联': [f'{x["id"]}（{x["rel"]}）' for x in r['expanded']]})
        out['试查'] = tries
    policy.recheck(root,original_policy)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
