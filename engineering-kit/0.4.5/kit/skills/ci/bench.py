"""Replay synthetic tasks at the actual offline project entry points. No model calls."""
from pathlib import Path
import json, subprocess, sys, tempfile
from collections import Counter
from statistics import median
HERE = Path(__file__).resolve().parent
KIT = HERE.parent.parent
PY = [sys.executable, '-I', '-B', '-X', 'utf8']

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def data(name):
    return json.loads((HERE / name).read_text('utf-8-sig'))

def cli(cwd, args, code=0):
    r = subprocess.run(PY + list(map(str, args)), cwd=cwd, capture_output=True, encoding='utf8', timeout=20)
    need(r.returncode == code, (args[0], code, r.returncode, r.stderr[-200:]))
    return json.loads(r.stdout)

def run(folder, name, obj, code=0, raw=False):
    (folder / 'input.json').write_text(obj if raw else json.dumps(obj, ensure_ascii=False), 'utf8')
    response = cli(folder, ['skills/' + name + '.py', 'input.json'], code)
    need(response['grants_authority'] is False and (not response.get('executed')) and (not response.get('dispatch')), 'unexpected authority')
    return response

def select(folder, obj, **kw):
    return run(folder, 'select_skills', obj, **kw)

def orders(folder):
    gold = data('order.json')[0]
    a = dict(gold, 只读=False, 权限='合成写入集，仅检查路径', 写入集=['demo/Table.csv'], 不做='不上传')
    b = dict(a, 线名='第二人', 任务号='DEMO-02', 写入集=['demo/plot.svg'])
    checks = [([gold], True), ([a, b], True), ([dict(a, 删减=True, 量化上限={'值': 1, '单位': '行', '依据': '演练'})], True), ([a, dict(b, 写入集=['DEMO\\table.csv'])], False), ([dict(b, 写入集=['DEMO']), a], False), ([a, dict(b, 写入集=['demo/table.csv/sub'])], False), ([dict(a, 写入集=['../outside'])], False), ([dict(a, 写入集=['/tmp'])], False), ([dict(a, 写入集=['demo/./Table.csv'])], False), ([dict(gold, 写入集=['somewhere'])], False), ([dict(gold, 目标='  ')], False), ([dict(a, 删减=True)], False), ([dict(a, 删减=True, 量化上限={'值': True, '单位': '行', '依据': 'x'})], False), ([dict(a, 批准=True)], False), ([gold, gold], False), ([dict(gold, 删减=True)], False), ([dict(a, 写入集=[])], False), ([dict(gold, 只读=1)], False), ([], False)]
    for (case, want) in checks:
        r = run(folder, 'order_check', case, 0 if want else 1 if case else 2)
        need(r['schema_valid'] is want and (not r.get('authority_checked')), 'orders')
    return {'accepted': sum((w for (_, w) in checks)), 'refused': sum((not w for (_, w) in checks))}

def guards(folder):
    req = {'text': '查知识库'}
    changes = [{'role': 'coordinator'}, {'read_only': 0}, {'allow_write': True}, {'tool': 'dispatch'}, {'host': 'astra'}, {'named': ['another/skill']}, {'named': 'kb'}, {'excluded': None}, {'text': ' '}, {'text': 'a' * 4097}, {'read_only': None}]
    for fields in changes:
        select(folder, {**req, **fields}, code=2)
    select(folder, '{"text":"one","text":"two"}', code=2, raw=True)
    for (filename, fields) in (('profile.json', {'native_binding': True}), ('modules.json', {'external_dispatch': True}), ('modules.json', {'auto_publish': True}), ('profile.json', {'transport': 'online'})):
        p = folder / filename
        before = p.read_bytes()
        try:
            p.write_text(json.dumps({**json.loads(before), **fields}), 'utf8')
            select(folder, req, code=2)
        finally:
            p.write_bytes(before)
    slug = 'dispatch' if folder.name == 'astra-coordinator' else 'kb-note'
    actual = folder / 'skills' / 'cards' / slug / 'SKILL.md'
    before = actual.read_bytes()
    try:
        actual.write_bytes(b'unavailable')
        need(select(folder, {**req, 'named': ['kb-read']})['opened'] == ['kb-read'], 'unselected body read')
        if folder.name == 'astra-coordinator':
            suggestion = select(folder, {'text': '写派发单'})
            need(not suggestion['payload'] and suggestion['selected'] == ['dispatch'], 'eager guide read')
            select(folder, {'text': '写派发单', 'named': ['dispatch']}, code=2)
    finally:
        actual.write_bytes(before)
    return len(changes) + 5

def score(rows):
    c = Counter(exact=0, queries=0, tp=0, fp=0, fn=0, empty_expected=0, false_activation=0)
    for (_, want, got) in rows:
        c.update(queries=1, exact=int(want == got), tp=len(set(want) & set(got)), fp=len(set(got) - set(want)), fn=len(set(want) - set(got)), empty_expected=int(not want), false_activation=int(not want and bool(got)))
    return dict(c)

def main():
    cases = data('cases.json')
    inv = data('inventory.json')
    need(len(inv) == 7 and len(cases) == 62, 'fixture change')
    cases += data('regression.json') + data('external.json')
    need(len(cases) >= 62, 'regression count')
    need(len({json.dumps(v[1:], ensure_ascii=False) for v in cases}) == len(cases), 'duplicate fixture')
    (groups, observed, bytesets, allrows, outputs) = ({}, {}, {}, [], {})
    prompts = {}
    baseline = {'astra-executor': 5137, 'astra-coordinator': 6072, 'astra-reviewer': 5015, 'astra-planner': 5423, 'deepseek-executor': 5003, 'agy-executor': 5055}
    (guards_passed, second_pass) = (0, 0)
    by_role = {'coordinator': {'dispatch', 'handover', 'kb-read', 'paper-writing-pipeline'}, 'executor': {'handover', 'kb-read', 'kb-note', 'academic-paper-draft'}, 'planner': {'handover', 'kb-read'}, 'reviewer': {'kb-read'}}
    common = (KIT / 'COMMON.md').read_bytes().replace(b'\r\n', b'\n')
    extra = next((line for line in common.splitlines() if b'skills/INDEX.md' in line)) + b'\n\n'
    index = len((HERE.parent / 'INDEX.md').read_bytes())
    paths = list((HERE.parent / 'cards').glob('*/SKILL.md'))
    need(len(paths) == 6, 'card count')
    catalog = sum((len((p.read_text('utf8').split('---')[1].strip() + '\n').encode()) for p in paths))
    with tempfile.TemporaryDirectory(prefix='guide-check-') as tmp:
        for (host, role) in [('astra', r) for r in ('executor', 'coordinator', 'reviewer', 'planner')] + [('deepseek', 'executor'), ('agy', 'executor')]:
            name = host + '-' + role
            folder = Path(tmp) / name
            receipt = cli(KIT, ['kit.py', 'init', host, folder, '--role', role])
            need(receipt['live'] is False and receipt['native_binding'] is False, 'live')
            need(extra.strip() in (folder / 'AGENTS.md').read_bytes(), 'missing pointer')
            now = len((folder / 'AGENTS.md').read_text('utf8').encode())
            prompts[name] = {'previous': baseline[name], 'current': now, 'change': now - baseline[name]}
            actual = {p.parent.name for p in (folder / 'skills' / 'cards').glob('*/SKILL.md')}
            need(actual == by_role[role], 'unexpected card set')
            need(all(((folder / 'skills' / 'cards' / p.parent.name / p.name).read_bytes() == p.read_bytes() for p in paths if p.parent.name in actual)), 'export drift')
            need(cli(folder, ['skills/select_skills.py', 'skills/examples/lookup.json'])['opened'] == ['kb-read'], 'example')
            need(cli(folder, ['skills/order_check.py', 'skills/examples/order.json'])['schema_valid'], 'example order')
            this = []
            for (i, v) in enumerate(cases):
                (kind, r, text, want, *more) = v
                if r != role:
                    continue
                req = dict(text=text, **more[0] if more else {})
                result = select(folder, req)
                need(result['role'] == role and result['host'] == host, 'profile')
                got = result['selected']
                need(result['automatic_injection'] is False, 'automatic injection')
                if 'named' not in req:
                    need(result['selection'] == 'suggestion' and (not result['payload']) and (not result['opened']), 'suggestion returned body')
                    if want:
                        second_pass += 1
                        result = select(folder, {**req, 'named': want})
                        need(result['selection'] == 'named' and result['selected'] == want, 'explicit lookup failed')
                need([p['name'] for p in result['payload']] == got, 'unexpected body')
                need(len(got) == len(set(got)), 'duplicate guide')
                for p in result['payload']:
                    if 'reference' in p:
                        need((folder / p['reference']).is_file(), 'broken link')
                this.append((i, want, got))
                if host == 'astra':
                    outputs[i] = result['payload']
                    observed.setdefault(kind, []).append((i, want, got))
                    n = sum((len((p.get('guide') or p.get('reference')).encode()) for p in result['payload']))
                    bytesets.setdefault(kind, []).append(n)
                    allrows.append((i, want, got))
                else:
                    need(outputs[i] == result['payload'], 'profile disagreement ' + str(i))
            groups[name] = score(this)
            if name in ('astra-executor', 'astra-coordinator'):
                guards_passed += guards(folder)
            if name == 'astra-executor':
                batch = orders(folder)
    failures = [r for r in allrows if r[1] != r[2]]
    need(not failures, failures)
    need(len(allrows) == len(cases), 'uncovered role')
    need(all((s['queries'] == s['exact'] for s in groups.values())), 'selection mismatch')
    print(json.dumps(dict(mode='generated-offline-cli', model_calls=0, unique=score(allrows), entry_trials=sum((v['queries'] for v in groups.values())), explicit_readback_trials=second_pass, by_group={k: score(v) for (k, v) in observed.items()}, generated=groups, invalid_requests_or_profiles_refused=guards_passed, order_batch=batch, exported_cards={k: sorted(v) for (k, v) in by_role.items()}, utf8=dict(previous_sources=sum((x['bytes'] for x in inv)), previous_name_description=sum((x['catalog_bytes'] for x in inv)), card_files=sum((p.stat().st_size for p in paths)), card_name_description=catalog, trigger_line=len(extra), on_demand_index=index, full_prompt=prompts, selected_text_or_reference={k: dict(min=min(v), median=median(v), max=max(v), sum=sum(v)) for (k, v) in bytesets.items()})), ensure_ascii=False, indent=2))
if __name__ == '__main__':
    main()
