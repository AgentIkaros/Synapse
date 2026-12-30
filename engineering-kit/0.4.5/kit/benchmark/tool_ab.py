"""One fixed synthetic trace. The comparison isolates a receipt ledger. No real tools or writes."""
import json,runpy
from pathlib import Path
D=Path(__file__).resolve().parents[1]/'tools'
def run():
    sim=runpy.run_path(str(D/'demo.py'))['simulate']
    policy=json.loads((D/'contracts.json').read_text(encoding="utf8"))
    q=dict(task="demo-1",revision="v1",request_id="read-1",tool="kb.lookup",resource="fixture:article")
    w=dict(q,request_id="stage-1",tool="research.stage",resource="fixture:proposal")
    seq=[q,q,w,w,dict(w,revision='old'),dict(w,tool='dispatch.send'),dict(q,request_id='read-2')]
    result={}
    for persistent in (False, True):
        receipts={}
        actual=[sim(policy,'worker',x,receipts if persistent else {},readonly=False) for x in seq]
        expected=['SIMULATED','REPLAY' if persistent else 'SIMULATED']*2+['SCOPE','DENIED','SIMULATED']
        if actual!=expected: raise ValueError("regression in synthetic trace")
        result['reuse' if persistent else 'reset']=dict(decisions=actual,performed=actual.count("SIMULATED"),
                                                           replay=actual.count("REPLAY"))
    return dict(synthetic=True,requests=len(seq),**result)
if __name__=='__main__': print(json.dumps(run()))
