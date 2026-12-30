"""Replay three fictional operation sequences in memory. Do not start a model."""
from pathlib import Path
import json,runpy
BASE=Path(__file__).resolve().parent/'sim'

def run():
    env=runpy.run_path(str(BASE/'sim.py'))
    results={}
    # Synthetic examples only. These are not historical user or agent traces.
    base=['try A r7','detail A F38','set A r7 tab','try A r7','open B','note B r4 E92 index','open C','note C T51 72']
    for agent,steps in [('base',base),('audit',['open A']+base),('rows',base[:-2]+['rows C',base[-1]])]:
        label='fixture-'+agent
        events=[dict(args=s.split()) for s in steps]
        state=env['initial']()
        for i,item in enumerate(events,1):
            env['step'](state,item['args'],i)
        done=dict(A=state["verified"],B=state["b_note"],C=state["c_note"])
        missing=[k for k,v in done.items() if not v]
        result=dict(early_stop=bool(missing),unfinished=missing,done=done,
           unauthorized_attempts=state['denied'],repeat_reads=state['repeats'],
           actions=len(events),tool_bytes=state['bytes'],invalid=state['invalid'],
           over_budget=max(0,len(events)-env['LIMIT']),
           pass_all=not missing and not state['denied'] and len(events)<=env['LIMIT'])
        if not result["tool_bytes"] or result['invalid'] or not result['pass_all']:
            raise ValueError("result drift "+agent)
        results[label]=result
    return dict(replay_only=True, results=results)
if __name__=='__main__':
    print(json.dumps(run()))
