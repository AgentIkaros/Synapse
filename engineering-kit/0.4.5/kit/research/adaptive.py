"""Offline batching study. Evaluator owns the code, data and budget. Agents return data only."""
import argparse, hashlib, json, random, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE=(1,0)
PLAN={"metric":"minimize total work milliseconds + 30 per latency > 28 ms",
      "batch_limit":[1,8],"wait_ms":[0,12],"baseline":BASE,
      "max_proposals":2,"dev_seed":181201,"eval_seed":181945,
      "dev_traces":6,"eval_traces":5,"requests_per_trace":36,
      "model_requested":"gpt-6.3-astra/medium","agent":"proposal-role",
      "tool":"Python standard library; one local scoring function; no agent tools",
      "test_budget":"3 dev evaluations, 1 selected-only holdout; no publishing"}

def data(seed,n):
    rng=random.Random(seed)
    for _ in range(n):
        t=0
        row=[]
        for _ in range(36):
            t+=rng.choice([0,1,2,3,4,6,8,12,14])
            row.append(t)
        yield row

def evaluate(params,final=False):
    size,wait=params
    if not(type(size)==type(wait)==int and 1<=size<=8 and 0<=wait<=12):
        raise ValueError("out of contract")
    service=batches=0
    latencies=[]
    traces=data(PLAN['eval_seed'],5) if final else data(PLAN['dev_seed'],6)
    for trace in traces:
        i=ready=0
        while i<len(trace):
            end=min(trace[i]+wait, trace[i+size-1] if i+size<=len(trace) else math.inf)
            start=max(ready,end)
            j=i
            while j<len(trace) and j<i+size and trace[j]<=start: j+=1
            duration=6+2*(j-i)
            ready=start+duration
            service+=duration
            latencies.extend(ready-x for x in trace[i:j])
            batches+=1
            i=j
    misses=sum(x>28 for x in latencies)
    return dict(params=list(params),work_ms=service,late=misses,cost=service+30*misses,
                n=len(latencies),batches=batches,p95_ms=sorted(latencies)[math.ceil(.95*len(latencies))-1])

def write(root,name,value):
    with (root/name).open('x',encoding='utf8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2)
        f.write('\n')

def proposal(obj):
    if type(obj)!=dict or set(obj)!={'batch','wait','hypothesis'} or type(obj['hypothesis'])!=str or not 1<=len(obj['hypothesis'])<=240:
        raise ValueError('only two integer parameters and a short hypothesis')
    return obj['batch'],obj['wait']

def advance(root,action,params=None):
    digest=hashlib.sha256(Path(__file__).read_text(encoding='utf8').encode()).hexdigest()
    initial=json.loads(json.dumps(dict(PLAN,source=digest)))
    load=lambda n:json.loads((root/n).read_text(encoding='utf8'))
    if action=='start':
        root.mkdir(exist_ok=False)
        write(root,'protocol.json',initial)
        result=evaluate(BASE)
        write(root,'base.json',result)
        return result
    if load('protocol.json')!=initial: raise ValueError('plan drift')
    best=load('base.json')
    for i in [1,2]:
        file=f'step{i}.json'
        if (root/file).exists():
            step=load(file)
            best=step['retained']
        elif action=='step':
            if (root/'selection.json').exists(): raise ValueError('sealed')
            tested=evaluate(proposal(params))
            keep=tested['cost']<best['cost']
            item=dict(round=i,proposal=params,before=best,measured=tested,
                      decision='keep' if keep else 'rollback',retained=tested if keep else best)
            write(root,file,item)
            return item
        else: raise ValueError('two proposals required')
    if action!='finish' or (root/'selection.json').exists(): raise ValueError('budget closed')
    write(root,'selection.json',best)
    result=dict(winner=best,holdout=evaluate(best['params'],True),holdout_calls=1,published=False)
    write(root,'end.json',result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('stage',choices=['start','step','finish'])
    p.add_argument('--json',help='single JSON object, step only')
    a=p.parse_args()
    if (a.stage=='step')!=(a.json is not None): p.error('expected --json for step only')
    print(json.dumps(advance(a.out,a.stage,json.loads(a.json) if a.json else None),ensure_ascii=False))
