"""Map an already routed, scoped job to ONE working packet. No model or process calls."""
from pathlib import Path
import json, re, hashlib
from skills import select_skills as cards
from assign import intake
HERE = Path(__file__).resolve().parent
KEYS = {'project', 'target', 'task', 'round', 'version', 'node', 'post', 'options', 'actor', 'profile'}

def require(x, reason):
    if not x:
        raise ValueError(reason)

def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
ORDER_LIMIT = 128 * 1024

def get(p):
    return _bounded_json(p, 65536)

def get_order(p):
    return _bounded_json(p, ORDER_LIMIT)

def _bounded_json(p, limit):
    p = Path(p)
    require(p.is_file() and (not p.is_symlink()) and (p.stat().st_size <= limit), 'single local JSON required')
    return cards.read_json(p)

def sequence(rows):
    return list(dict.fromkeys(rows))

def names(v):
    return isinstance(v, list) and len(v) <= 32 and all((isinstance(s, str) and re.fullmatch('[a-z][a-z0-9-]{0,47}', s) for s in v)) and (len(v) == len(set(v)))

def contract():
    doc = get(HERE / 'bindings.json')
    chart = cards.read_json(HERE.parent / 'architecture/workflow.json')
    c = chart['contract']
    duty = {post: role for (role, posts) in c['roles'].items() for post in posts}
    nodes = {r['id']: r for r in chart['nodes']}
    require(doc['schema'] == 'work-guide/1' and doc['kit'] == cards.KIT_VERSION and (doc['workflow'] == c['edition'] == chart['version']) and (set(nodes) == set(doc['nodes'])), 'node drift')
    require(set(doc['tools']) == {'method', 'interfaces', 'atlas', 'order-check'}, 'tool contract')
    for path in doc['tools'].values():
        p = HERE.parent / path
        require(p.resolve().is_relative_to(HERE.parent.resolve()) and p.is_file() and (not p.is_symlink()), 'tool missing')
    for (node, b) in doc['nodes'].items():
        require(set(b) == {'posts', 'required', 'options', 'tag'} and 0 < len(b['tag']) <= 5, 'node fields')
        require(bool(b['posts']) == (b['required'] is not None), 'closed node')
        require(names(b['options']) and b['required'] not in b['options'], 'options')
        for post in b['posts']:
            require(post in duty and post not in c['host_only'], 'host post')
            for action in [b['required'], *b['options']]:
                spec = doc['actions'][action]
                require(all((duty[post] in cards.CARDS[x] for x in spec['skills'])) and set(spec['tools']) <= doc['tools'].keys() and (type(spec['write']) is bool), 'card/role mismatch')
    return (doc, nodes, duty)

def assemble(job, scope, request, choice):
    require(type(job) is dict and set(job) == KEYS and (type(scope) is dict) and ('authors' in scope), 'job or scope fields')
    require(choice.get('profile') == job['profile'] and request['actor'] == job['actor'] and (request['task'] == job['task']) and (request['mode'] == 'offline') and (choice['dispatch'] is False), 'wrong endpoint')
    require(names(scope['authors']) and request['author'] in scope['authors'], 'missing authors')
    require(not intake.blocked_tools(request), 'child contact')
    result = _packet_spec(job, scope, choice['prompt_role'])
    if isinstance(result, dict):
        return result
    return _assets(*result)

def check_record(order, scope):
    result = _packet_spec(scope['binding'], scope, order['role'])
    require(not isinstance(result, dict) and intake.same(result[0], order), 'changed order')

def _packet_spec(job, scope, role):
    (doc, nodes, roles) = contract()
    require(type(job) is dict and set(job) == KEYS and (type(job['round']) is int) and (0 < job['round'] <= 999999), 'job fields')
    require(all((isinstance(job[k], str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,63}', job[k]) for k in KEYS - {'round', 'options'})), 'id')
    require(names(job['options']) and bool(re.fullmatch('[a-z0-9][a-z0-9-]{0,47}', job['project'])), 'options')
    require(type(scope) is dict and set(scope) - {'access', 'execution'} == {'binding', 'state', 'read_only', 'authors', 'available'} and (digest(scope['binding']) == digest(job)), 'binding mismatch')
    require(scope['state'] == 'ready' and type(scope['read_only']) is bool and names(scope['available']), 'step on hold')
    node = job['node']
    b = doc['nodes'].get(node)
    require(b and job['post'] in b['posts'] and (roles.get(job['post']) == role) and (set(job['options']) <= set(b['options'])), 'wrong post or step')
    require(names(scope['authors']) and scope['authors'], 'missing authors')
    access = intake.checks(scope, job, role)
    if role == 'reviewer':
        require(job['actor'].casefold() not in {s.casefold() for s in scope['authors']} and scope['read_only'], 'reviewer conflict')
    required = [b['required'], *job['options']]
    specs = [doc['actions'][a] for a in required]
    skills = sequence((k for s in specs for k in s['skills']))
    tools = sequence((k for s in specs for k in s['tools']))
    if scope['read_only']:
        require(set(skills) <= cards.READ_ONLY and (not any((s['write'] for s in specs))), 'read-only')
    missing = [key for key in skills + tools if key not in scope['available']]
    if missing:
        return dict(status='waiting', missing=missing, skills=[], tools=[], recipient=access['parent'], user_contact=False, owner_request=False, dispatch=False, grants_authority=False, fallback='只报直属上级核缺项，继续独立工作，不加载替代全集。')
    review = None
    if job['profile'] == 'agy' or 'execution' in scope:
        from assign import evidence
        execution = scope.get('execution', {})
        require(isinstance(execution, dict) and (job['profile'] != 'agy' or 'agy' in (execution.get('channels') or [])), 'Google Antigravity requires independent sources')
        review = evidence.policy(dict(job, execution=execution), scope['authors'])
    token = digest([job, role, scope, doc['schema'], doc['kit'], skills, tools])
    packet = dict(schema='work-packet/2', kit=doc['kit'], binding=job, role=role, skills=skills, tools=tools, access=access, requires=required, read_only=scope['read_only'], key=token, status='prepared', dispatch=False, grants_authority=False, accepted=False)
    if review is not None:
        packet['source_review'] = review
    return (packet, doc, nodes[node], specs, scope)

def _assets(packet, doc, detail, specs, scope):
    job = packet['binding']
    node = job['node']
    (access, skills, tools) = (packet['access'], packet['skills'], packet['tools'])
    review = packet.get('source_review')
    lines = ['## 本轮工单 ' + node + ' · ' + detail['title'], f"{job['project']} / {job['target']} / {job['task']} / 第 {job['round']} 轮 / {job['version']} / {job['actor']} / {job['post']}", '本单仅核对，不写入。' if scope['read_only'] else '可写范围仍由原项目授权限定。此单不授予写入权。', '只执行本轮约定的步骤，先前工单的技能不沿用。以下指引已带入，无需重复读取。']
    lines.extend(intake.outline(access))
    lines.extend((s['when'] for s in specs))
    files = {}
    for k in skills:
        name = 'skills/cards/' + k + '/SKILL.md'
        p = HERE.parent / name
        require(p.is_file() and (not p.is_symlink()) and p.resolve().is_relative_to((HERE.parent / 'skills/cards').resolve()), 'card missing')
        blob = p.read_bytes()
        raw = blob.decode('utf-8-sig').replace('\r\n', '\n')
        require(raw.startswith('---\nname: ' + k + '\ndescription: ') and '\n---\n' in raw, 'card mismatch')
        body = raw.split('\n---\n', 1)[1].strip()
        require(body, 'empty card')
        lines += ['', '### ' + k, body.lstrip('# ').strip()]
        files[name] = blob
    for key in tools:
        path = doc['tools'][key]
        lines += ['本步按需参考 ' + path + '，未执行。']
        files[path] = (HERE.parent / path).read_bytes()
    if 'order-check' in tools:
        files['skills/select_skills.py'] = (HERE.parent / 'skills/select_skills.py').read_bytes()
    if 'atlas' in tools:
        from atlas import atlas
        files.update(atlas.export())
    if review and review['required']:
        lines += ['独立来源审查待完成。审查人 ' + review['reviewer'] + '。核对每条出处和原文支持，修改后复审。']
    return (packet, files, '\n'.join(lines) + '\n')

def readback(folder, expected):
    (packet, files, body) = expected
    dst = Path(folder)
    require(dst.is_dir() and (not dst.is_symlink()), 'packet location')
    actual = get_order(dst / 'ORDER.json')
    require(digest(actual) == digest(packet), 'wrong receipt')
    files = {**files, 'AGENTS.md': body.encode()}
    expected_files = {Path(k) for k in files} | {Path('ORDER.json')}
    directories = {parent for name in expected_files for parent in name.parents}
    for rel in sorted(directories, key=lambda p: len(p.parts)):
        here = dst / rel
        require(here.is_dir() and (not here.is_symlink()) and (here.resolve() == dst.resolve() / rel), 'packet directory')
        expected_names = {p.name for p in expected_files | directories if p.parts and p.parent == rel}
        require({p.name for p in here.iterdir()} == expected_names, 'unexpected assets')
    for (key, value) in files.items():
        path = dst / key
        require(path.is_file() and (not path.is_symlink()) and path.resolve().is_relative_to(dst.resolve()) and (path.read_bytes() == value), 'packet readback')
    return dict(status='local-readback', key=packet['key'], skills=packet['skills'], tools=packet['tools'], agent_accepted=False, dispatch=False, executed=False, grants_authority=False)

def prepare(jobfile, scopefile, request, choice, dest, prompt, readback_only=False):
    built = assemble(get(jobfile), get(scopefile), request, choice)
    if isinstance(built, dict):
        return built
    (packet, assets, body) = built
    header = prompt(choice['profile'], choice['prompt_role'])
    scoped = []
    for line in header.splitlines():
        if 'skills/INDEX.md' in line:
            continue
        if 'atlas/README.md' in line and 'atlas' not in packet['tools']:
            continue
        if 'TASK.md' in line:
            line = '交接、恢复先核 ORDER.json 与当前工单、上级和有效权限。缺项只报直属上级，禁止沿用旧单或加载全部技能。'
        if 'kit.py work' in line:
            line = '设计架构由受信任模板在已授权条件下调用既定图工具，缺许可或样式校验失败就回报，不另画替代。'
        scoped.append(line)
    header = '\n'.join(scoped)
    text = header.rstrip() + '\n\n' + body
    folder = Path(dest).absolute()
    if not readback_only:
        encoded = json.dumps(packet, ensure_ascii=False, indent=2).encode('utf8')
        require(len(encoded) <= ORDER_LIMIT, 'generated order too large')
        require(folder.parent.is_dir() and (not folder.is_symlink()), 'fresh packet destination')
        folder.mkdir(exist_ok=False)
        for (name, data) in {**assets, 'AGENTS.md': text.encode()}.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as stream:
                stream.write(data)
        with (folder / 'ORDER.json').open('xb') as stream:
            stream.write(encoded)
    return {**packet, 'receipt': readback(folder, (packet, assets, text))}
