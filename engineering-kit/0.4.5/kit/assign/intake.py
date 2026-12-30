"""Side-effect-free triage for scoped offline orders. The host, never the child, owns scope."""
from pathlib import Path
import hashlib,json,re,unicodedata

KEYS={'parent','readable_inputs','writable_outputs','frozen_inputs','parent_inputs'}
BLOCKED={'platform','privacy','sensitive','external','cross_project','production','new_scope'}
LOCAL={'source_pending','artifact_pending','permission_unknown','in_flight','unknown_result','question','read','write','stop','align'}
def need(ok):
    if not ok:raise ValueError('input or reporting boundary')
def same(a,b):
    return json.dumps(a,sort_keys=True,ensure_ascii=False)==json.dumps(b,sort_keys=True,ensure_ascii=False)
def key(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def canonical(path):
    need(type(path) is str and 0<len(path)<=320 and path==unicodedata.normalize('NFKC',path))
    parts=path.replace('\\','/').casefold().split('/')
    for x in parts:
        need(x and x==x.strip() and x not in {'.','..'} and not x.endswith('.') and
             re.fullmatch(r'[\w .()+-]+',x) and not re.fullmatch(r'(aux|nul|con|prn|com[0-9]|lpt[0-9])(\..*)?',x) and
             x not in {'private','secrets','persona','_bridge','.git','.env','_guardtest'} and not x.startswith('.env.'))
    need(not any(parts[i:i+2]==['data','users'] for i in range(len(parts)-1)))
    return '/'.join(parts)
def paths(seq):
    need(type(seq) is list and len(seq)<=100)
    d={canonical(p):p for p in seq}
    need(len(d)==len(seq))
    return d
def overlaps(a,b):
    return a==b or a.startswith(b+'/') or b.startswith(a+'/')
def checks(scope,job,role):
    a=scope.get('access')
    if 'access' not in scope:
        # Backward compatibility. Missing metadata gives no implicit file access.
        a=dict(parent='assigned-parent',readable_inputs=[],writable_outputs=[],frozen_inputs=[],parent_inputs=[])
    need(type(a) is dict and set(a)==KEYS and type(a['parent']) is str
         and re.fullmatch('[a-z][a-z0-9-]{0,47}',a['parent']) and
         a['parent'] not in {'user','human','owner','client','end-user',job['actor'].casefold()})
    rd,wr,fr,more=(paths(a[k]) for k in ('readable_inputs','writable_outputs','frozen_inputs','parent_inputs'))
    need(set(fr)<=set(rd)|set(more))
    need(not wr or (not scope['read_only'] and role=='executor' and job['actor']==scope['binding']['actor']))
    need(not any(overlaps(w,x) for w in wr for x in set(rd)|set(more)|set(fr)))
    return dict(parent=a['parent'],readable_inputs=list(rd.values()),writable_outputs=list(wr.values()),
                frozen_inputs=[fr[x] for x in fr if x in rd],user_contact=False,
                question_target='parent',owner_request=False,redispatch=False)
def outline(access):
    def items(k):
        return '、'.join(access[k]) or '未列，本单不新增'
    return ['直属上级 '+access['parent']+'。缺项只向该上级报事实，不直接问机主或触发用户确认。',
            '可读输入 '+items('readable_inputs'),'可写产物 '+items('writable_outputs'),
            '冻结只读 '+items('frozen_inputs'),
            '已有同项目授权的必要输入照读。漏列单件先报上级补列或提供获准快照，照常做其余检查。']
def blocked_tools(request):
    # Filter only direct human-contact tools for this execution lane, not platform approval requirements.
    tools=request.get('tools',[])
    if not isinstance(tools,(list,tuple)):return True
    for t in tools:
        if not isinstance(t,str):return True
        if t.casefold() in ('ask','ask_user_question','问用户','询问机主','向用户提问'):return True
        name=re.sub('[^a-z]','',t.casefold())
        if any(s in name for s in ('askuser','askowner','askhuman','messageuser','sendmessagetouser',
                'requestuserinput','requesthumaninput','notifyuser','contactowner','promptuser','needdecision','contactuser','sendtoowner','messageowner')):
            return True
    return False
def triage(packet,scope,event):
    """Only project-relative metadata. Do not test the existence of requested files here."""
    job=packet['binding']
    need(type(event) is dict and set(event)-{'issue_id'}=={'binding','kind','path'} and same(event['binding'],job))
    issue_id=event.get('issue_id','main')
    need(type(issue_id) is str and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,47}',issue_id))
    kind=event['kind']
    need(isinstance(kind,str) and kind in BLOCKED|LOCAL)
    gate=packet['access']
    need(gate==checks(scope,job,packet['role']))
    # Only read and write cases require a path. Sensitive cases must never report a raw path.
    path=canonical(event['path']) if kind in {'read','write'} else None
    need(path is not None or event['path'] is None)
    rd=paths(gate['readable_inputs'])
    wr=paths(gate['writable_outputs'])
    prior=paths(scope.get('access',{}).get('parent_inputs',[]))
    frozen=paths(scope.get('access',{}).get('frozen_inputs',[]))
    outcome='parent_only'
    if kind=='read':
        if path in rd:outcome='use_listed_read'
        elif path in prior:outcome='parent_add_one_or_snapshot'
    elif kind=='write':
        if path in frozen or path in rd:outcome='reject_input_write'
        elif not packet['read_only'] and path in wr:outcome='check_sole_writer'
        else:outcome='reject_unlisted_write'
    elif kind in BLOCKED:outcome='hold_for_authority_check'
    elif kind in ('source_pending','artifact_pending'):outcome='await_source'
    elif kind in ('in_flight','unknown_result'):outcome='reconcile_without_retry'
    elif kind in ('align','stop'):outcome='hold_requested_scope'
    affected=outcome not in ('use_listed_read','check_sole_writer')
    # Parent queue is internal. No sender, no direct question and no claim of operator approval.
    group=key([packet['key'],gate['parent'],kind,path,issue_id])
    return dict(schema='input-notice/1',result=outcome,recipient=gate['parent'] if affected else None,
                event=kind,resource=path if path in prior or path in rd or path in wr else None,
                key=group,packet_key=packet['key'],issue_id=issue_id,hold_affected=affected,continue_independent=kind not in {'align','stop'},
                authority_check=kind in BLOCKED or kind=='permission_unknown',owner_request=False,user_contact=False,
                dispatch=False,grants_authority=False,executed=False)
def record(queue,notice):
    """Optional parent-side deduplication. A dry child check never writes to a queue."""
    if not notice['recipient']:return 'not-needed'
    folder=Path(queue)
    need(folder.is_dir() and not folder.is_symlink())
    target=folder/(notice['key']+'.json')
    try:
        with target.open('x',encoding='utf8',newline='\n') as f:
            json.dump(notice,f,ensure_ascii=False,indent=2)
            f.write('\n')
        return 'recorded'
    except FileExistsError:
        need(target.is_file() and not target.is_symlink() and target.stat().st_size<=8192)
        from skills.select_skills import read_json
        prev=read_json(target)
        need(type(prev) is dict)
        need(prev.get('key')==notice['key'] and prev.get('packet_key')==notice['packet_key'] and prev.get('recipient')==notice['recipient']
             and prev.get('event')==notice['event'] and prev.get('user_contact') is False)
        return 'same-notice' if same(prev,notice) else 'reconcile-prior'
