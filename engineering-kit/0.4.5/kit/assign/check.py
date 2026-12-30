"""Cross-check flow labels, actual CLI work packets and one local project board."""
import json, sys, subprocess, tempfile, itertools
from pathlib import Path
HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(KIT))
import kit, portal
from assign import engine, visual
from panel import viewer

def need(x, m):
    if not x:
        raise ValueError(m)

def run(*args, code=0):
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(KIT / 'kit.py'), *map(str, args)], capture_output=True, encoding='utf8', timeout=12)
    need(p.returncode == code, (args[0], p.returncode, p.stderr[:130]))
    return json.loads(p.stdout) if p.stdout else {}

def main():
    for (k, v) in visual.build().items():
        need((HERE / k).read_text('utf8') == v, 'generated ' + k)
    (doc, nodes, roles) = engine.contract()
    bits = {'executor': 'executor', 'reviewer': 'reviewer', 'coordinator': 'coordinator', 'planner': 'planner'}
    stats = {'allowed': 0, 'denied': 0, 'options': 0, 'rejected': 0, 'held': 0}

    def route(role):
        args = portal.fixture(bits[role])
        return (args[0], portal.select(*args))
    profile = {k: route(k) for k in bits}

    def job(node, post, role, options):
        (req, choice) = profile[role]
        o = dict(project='demo', target='report', task=req['task'], version='v1', round=1, node=node, post=post, options=list(options), actor=req['actor'], profile='astra')
        s = dict(binding=o, authors=[req['author']], available=list(kit.select_skills.CARDS) + list(doc['tools']), state='ready', read_only=role == 'reviewer')
        return (o, s, req, choice)
    for (node, binding) in doc['nodes'].items():
        for i in range(10):
            post = 'P' + str(i)
            role = roles.get(post, 'executor')
            if post not in binding['posts']:
                try:
                    engine.assemble(*job(node, post, role, []))
                except ValueError:
                    stats['denied'] += 1
                else:
                    raise ValueError('wrong post ' + node + post)
                continue
            stats['allowed'] += 1
            keys = binding['options']
            for size in range(1 + len(keys)):
                for opt in itertools.combinations(keys, size):
                    args = job(node, post, role, opt)
                    excluded = False
                    try:
                        r = engine.assemble(*args)
                    except ValueError:
                        need(excluded, 'unexpected refusal')
                        stats['rejected'] += 1
                        continue
                    need(not excluded and type(r) is tuple, 'unauthorized result')
                    (packet, files, body) = r
                    names = {p.split('/')[2] for p in files if p.endswith('/SKILL.md')}
                    need(set(packet['skills']) == names and (not packet['grants_authority']) and (not packet['dispatch']), 'packet contents')
                    need(not len(set(packet['tools']) - doc['tools'].keys()), 'tool list')
                    stats['options'] += 1
                    if packet['skills'] or packet['tools']:
                        args[1]['available'] = []
                        res = engine.assemble(*args)
                        need(res['status'] == 'waiting' and res['skills'] == res['tools'] == [], 'missing ability')
                        stats['held'] += 1
    receipts = {}
    examples = [('writing', 'executor', ['academic-paper-draft', 'handover']), ('basic', 'executor', []), ('lead', 'coordinator', ['dispatch', 'paper-writing-pipeline']), ('planning', 'planner', ['kb-read']), ('review', 'reviewer', ['kb-read']), ('study', 'executor', []), ('notes', 'executor', ['kb-note']), ('study-flash', 'flash', ['kb-read']), ('study-agy', 'agy', ['kb-read'])]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for (label, case, expected) in examples:
            step = HERE / 'examples' / (label + '.json')
            scope = HERE / 'examples' / (label + '.scope.json')
            dest = root / label
            cmd = ['route', '--case', case, '--order', step, scope, '--dest', dest]
            r = run(*cmd)
            need(r['synthetic'] and (not r['live_verified']) and (r['packet']['skills'] == expected), 'example ' + label)
            ack = run(*cmd, '--readback')['packet']['receipt']
            need(ack == r['packet']['receipt'] and (not ack['agent_accepted']), 'readback')
            receipts[label] = dict(profile=r['profile'], role=r['prompt_role'], skills=ack['skills'], tools=ack['tools'], prompt_bytes=(dest / 'AGENTS.md').stat().st_size)
        need({p.name for p in (root / 'basic').iterdir()} == {'AGENTS.md', 'ORDER.json'}, 'non-minimal packet')
        need('academic-paper-draft' not in (root / 'basic/AGENTS.md').read_text('utf8'), 'stale card')
        need(run('route', '--case', 'executor', '--order', HERE / 'examples/basic.json', HERE / 'examples/writing.scope.json', '--dest', root / 'bad', code=2)['packet']['status'] == 'refused', 'old scope')
        need(not (root / 'bad').exists(), 'wrote on mismatch')
        with (root / 'basic/AGENTS.md').open('a', encoding='utf8') as f:
            f.write('changed')
        need(run('route', '--case', 'executor', '--order', HERE / 'examples/basic.json', HERE / 'examples/basic.scope.json', '--dest', root / 'basic', '--readback', code=2)['packet']['status'] == 'refused', 'altered packet')
        for (i, change) in enumerate(({'state': 'revoked'}, {'state': 'hold'}, {'read_only': True}, {'authors': ['other']})):
            s = engine.get(HERE / 'examples/writing.scope.json')
            s.update(change)
            (root / 'scope.json').write_text(json.dumps(s), 'utf8')
            run('route', '--case', 'executor', '--order', HERE / 'examples/writing.json', root / 'scope.json', '--dest', root / 'bad', code=2)
            need(not (root / 'bad').exists(), 'scope')
        s = engine.get(HERE / 'examples/review.scope.json')
        s['authors'].append('independent')
        (root / 'scope.json').write_text(json.dumps(s), 'utf8')
        run('route', '--case', 'reviewer', '--order', HERE / 'examples/review.json', root / 'scope.json', '--dest', root / 'bad', code=2)
        run('init', 'astra', root / 'desk', '--demo-board')
        run('init', 'agy', root / 'empty', '--project', 'a-test')
        run('init', 'deepseek', root / 'demo', '--demo-board', '--project', 'x', code=2)
        run('init', 'astra', root / 'bad', '--title', ' spaced ', code=2)
        need((root / 'desk/BOARD.html').read_bytes() == (KIT / 'BOARD.html').read_bytes() == viewer.page(viewer.demo()), 'demo drift')
        for row in viewer.demo()['rows']:
            need(row['post'] in doc['nodes'][row['node']]['posts'], 'demo misroute')
            if row['proof'] and row['proof']['artifact']:
                need((root / 'desk' / row['proof']['artifact']).is_file(), 'broken link')
        empty = json.loads((root / 'empty/board/initial.json').read_bytes())
        need(not empty['demo'] and empty['rows'] == [] and (empty['project'] == 'a-test'), 'project isolation')
    need(stats['allowed'] == 62 and stats['denied'] == 438, 'workflow drift')
    print(json.dumps(dict(nodes=len(nodes), matrix=stats, cli=receipts, board_scopes=['demo', 'empty'], local_only=True, dispatch=False)))
if __name__ == '__main__':
    main()
