"""Run offline routing, packet readbacks and a synthetic frozen input through the CLI."""
import copy,hashlib,json,subprocess,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
KIT=HERE.parent
sys.path.insert(0,str(KIT))
import portal
from assign import engine,intake
from skills import order_check

def check(v,msg):
    if not v:raise ValueError(msg)
def run(*args,code=0):
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(KIT/'kit.py'),'route',*map(str,args)],
                     cwd=KIT,capture_output=True,timeout=20)
    check(p.returncode==code,'cli '+p.stderr.decode('utf8')[-150:])
    return json.loads(p.stdout)['packet']
def dump(path,v):
    path.write_text(json.dumps(v,ensure_ascii=False),'utf8')
    return path
def main():
    examples=HERE/'examples'
    src='increment05/case/bundle.json'
    job=engine.get(examples/'frozen.json')
    scope=engine.get(examples/'frozen.scope.json')
    listed=engine.get(examples/'frozen-listed.scope.json')
    events={}
    def invoke(case='executor',step='frozen',sc=None,*more,code=0):
        return run('--case',case,'--order',examples/(step+'.json'),sc or examples/(step+'.scope.json'),*more,code=code)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        queue=root/'parent'
        queue.mkdir()
        source=root/src
        source.parent.mkdir(parents=True)
        dump(source,dict(faces=list(range(32))))
        before=hashlib.sha256(source.read_bytes()).hexdigest()
        def issue(kind,path=None,s=None,log=False,code=0,bind=job):
            msg=dump(root/'event.json',dict(binding=bind,kind=kind,path=path))
            return invoke('executor','frozen',dump(root/'scope.json',scope if s is None else s),'--issue',msg,
                          *(['--parent-queue',queue] if log else []),code=code)
        for name,case in [('lead','coordinator'),('planning','planner'),('review','reviewer'),('study-flash','flash'),('study-agy','agy'),('frozen','executor')]:
            dst=root/name
            pkt=invoke(case,name,None,'--dest',dst)
            text=(dst/'AGENTS.md').read_text('utf8')
            check(all(x in text for x in ['直属上级','不直接问机主','可读输入','可写产物','不重复派单']),name)
            check(not pkt['access']['user_contact'] and 'parent_inputs' not in pkt['access'] and src not in text,'parent data')
            check(not pkt['receipt']['agent_accepted'] and not pkt['dispatch'],'offline')
        base=issue('read',src,log=True)
        again=issue('read',src.upper().replace('/','\\'),log=True)
        check(base['result']=='parent_add_one_or_snapshot' and base['recipient']=='project-lead' and base['hold_affected'] and base['continue_independent'],'parent')
        check(base['record']=='recorded' and again['record']=='same-notice' and len(list(queue.iterdir()))==1,'dedupe')
        check(issue('read','increment07/solver.py')['result']=='use_listed_read','parallel')
        check(issue('read','other/file.json')['result']=='parent_only','no implicit project read')
        new=invoke('executor','frozen',examples/'frozen-listed.scope.json','--dest',root/'issued')
        check(new['key']!=base['packet_key'] and new['access']['frozen_inputs']==[src] and src in (root/'issued/AGENTS.md').read_text('utf8'),'reissued')
        check(issue('read',src,listed,True)['record']=='not-needed','read')
        check(issue('read',src,listed)['result']=='use_listed_read' and len(json.loads(source.read_bytes())['faces'])==32,'synthetic')
        check(issue('write',src.upper(),listed)['result']=='reject_input_write','frozen write')
        check(issue('write','other/new.csv',listed)['result']=='reject_unlisted_write','other write')
        for kind in sorted((intake.BLOCKED|intake.LOCAL)-{'read','write'}):
            r=issue(kind)
            check(r['recipient']=='project-lead' and r['hold_affected'] and r['continue_independent']==(kind not in {'align','stop'}),kind)
            check(not any(r[k] for k in ['owner_request','user_contact','dispatch','grants_authority','executed']),kind)
            check(r['authority_check']==(kind in intake.BLOCKED or kind=='permission_unknown'),kind)
            check(r['result']==('hold_for_authority_check' if kind in intake.BLOCKED else
                  'await_source' if kind.endswith('_pending') else 'reconcile_without_retry' if kind in ('in_flight','unknown_result')
                  else 'hold_requested_scope' if kind in ('stop','align') else 'parent_only'),kind)
            events[kind]=r['result']
        for step,case in [('review','reviewer'),('planning','planner')]:
            for ident in ('unit-a','unit-b'):
                msg=dump(root/'query.json',dict(binding=engine.get(examples/(step+'.json')),kind='question',path=None,issue_id=ident))
                args=(case,step,None,'--issue',msg,'--parent-queue',queue)
                check(invoke(*args)['record']=='recorded' and invoke(*args)['record']=='same-notice','binding dedupe')
        check(len(list(queue.iterdir()))==5,'do not conflate independent questions')
        valid=copy.deepcopy(listed)
        valid['read_only']=False
        valid['access']['writable_outputs']=['results/score.csv']
        check(issue('write','results/score.csv',valid)['result']=='check_sole_writer','single writer')
        for k,v in [('writable_outputs',['increment05']),('writable_outputs',[src.upper()]),('parent','owner'),('parent','line-1'),
                    ('readable_inputs',['../other']),('readable_inputs',['private/file']),('readable_inputs',['data/users/other']),
                    ('readable_inputs',['.env.local']),('parent_inputs',['*'])]:
            bad=copy.deepcopy(valid)
            bad['access'][k]=v
            check(issue('read',src,bad,code=2)['status']=='refused',k)
        check(issue('read',src,code=2,bind=dict(job,round=12))['status']=='refused','old binding')
        check(issue('privacy',src,code=2)['status']=='refused','no sensitive path')
        check(issue('read',src,{k:v for k,v in scope.items() if k!='access'})['result']=='parent_only','legacy')
        for tool in ('functions.request_user_input_async','ask_user','send_message_to_user_async','mcp__message_user','ask'):
            req,grants,caps,now=portal.fixture('executor')
            req['tools']=[tool]
            check(portal.select(req,grants,caps,now)['reason']=='parent_only',tool)
        row=json.loads((KIT/'skills/ci/order.json').read_bytes())[0]
        check(order_check.lint([row])['schema_valid'],'order')
        check(not order_check.lint([row,dict(row,任务号='other',只读=False,写入集=['DEMO'])])['schema_valid'],'cross order write')
        check(before==hashlib.sha256(source.read_bytes()).hexdigest(),'input changed')
    return dict(synthetic=True,faces=32,input_intact=True,prompts=6,coalesced=1,notice=base['result'],events=events,live=False,ok=True)
if __name__=='__main__':print(json.dumps(main()))
