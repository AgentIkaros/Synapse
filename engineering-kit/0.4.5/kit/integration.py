"""Closed simulation. The only persistent effect exists inside a temporary SQLite DB."""
from dataclasses import replace
from pathlib import Path
import json, sys, tempfile, time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from portal import fixture, select, roles_text
from roles import Context,Stop
from roles.demo import Host
from handoff import Order,Ledger,Grant,Refused,diagnose,digest

def require(value):
    if not value:raise ValueError("failed integration invariant")

def negative(expected,operation):
    try: operation()
    except expected:return True
    raise ValueError("expected refusal")

def scenario():
    with tempfile.TemporaryDirectory(prefix="project-lab-") as tmp:
        root=Path(tmp)
        host=Host(root)
        selected={}
        def select_profile(name):
            spec=fixture(name)
            selected[name]=spec[0]
            decision=select(*spec)
            require(decision["reason"]=="eligible" and decision["dispatch"] is False)
            require(roles_text(decision["prompt_role"]))
            return decision
        leader=select_profile("coordinator")
        worker=select_profile("agy")
        plan=select_profile("planner")
        review=select_profile("reviewer")
        ctx=Context("study","lead","demo-7-v1","v1",leader["prompt_role"],"lead","build",("designer","line-1"))
        worker_ctx=replace(ctx,role=worker["prompt_role"],actor="line-1",session="build")
        design_ctx=replace(ctx,role=plan["prompt_role"],actor="designer",session="plan")
        review_ctx=replace(ctx,role=review["prompt_role"],actor="independent",session="review")
        try:
            for c,name in ((ctx,"coordinator"),(worker_ctx,"agy"),(design_ctx,"planner"),(review_ctx,"reviewer")):
                spec=selected[name]
                require(c.actor==spec["actor"] and c.task==spec["task"] and spec["author"] in c.authors)
                host.start(c)
            require(host.run(design_ctx,"plan")["action"]=="plan")
            negative(Stop,lambda:host.run(design_ctx,"audit"))
            negative(Stop,lambda:host.run(ctx,"implement"))
            negative(Stop,lambda:host.run(ctx,"audit"))
            negative(Stop,lambda:host.run(review_ctx,"implement"))
            host.run(ctx,"plan",note="local output",add_pending=("independent review",))
            host.run(ctx,"dispatch",target="build")
            payload={"input":"synthetic fixture","version":"v1","project":"study",
                     "role":worker["prompt_role"],"model":worker["model"],"effort":worker["effort"]}
            job=Order(1,ctx.project,ctx.task,1,"mock-put","report",digest(payload),leader["harness"],
                      worker["harness"],"call-1","local-only")
            grant=Grant(job.binding,True,int(time.time())+300)
            filename=root/"ledger.sqlite"
            with Ledger(filename) as db:
                host.run(worker_ctx,"implement")
                receipt=db.register(job,grant,sender=leader["harness"])
            # Drop the response to the requester. Only the original receiver retains this receipt.
            recovered=host.run(ctx,"restore")
            require(recovered["pending"]==["device","independent review"])
            with Ledger(filename) as db:
                state=diagnose(db,job,"Reconnecting 5/5")
                require(state["state"]=="LOCAL_EFFECT_FOUND" and not state["automatic_retry"])
                negative(Refused,lambda:db.register(job,grant,sender=leader["harness"]))
                negative(Refused,lambda:db.acknowledge(job,receipt,observed_issuer="impostor"))
                host.run(worker_ctx,"test")
                host.run(worker_ctx,"report")
                db.acknowledge(job,receipt,observed_issuer=worker["harness"])
                verified=db.status(job)
                require(verified["state"]=="ACK_VERIFIED")
                count=db.db.execute("select count(*) from mock_objects").fetchone()[0]
                require(count==1)
            # The fixture provides a distinct reviewer and independent expected digest.
            host.run(review_ctx,"audit")
            require(verified["evidence_sha256"]==digest(["mock-object-v1",job.binding,digest(payload)]))
            note=host.run(ctx,"accept",verified=("independent review",),note="fixture receipt matched")
            require(note["pending"]==["device"])
            negative(Stop,lambda:host.run(ctx,"publish"))
            return dict(synthetic=True,source=job.source,target=job.target,task=job.task,
                        local_effects=count,simulated_disconnect=state["state"],receipt=verified["state"],
                        pending=note["pending"],outbound_calls=0,real_audits=0,release=False)
        finally:host.db.close()
if __name__=="__main__":print(json.dumps(scenario()))
