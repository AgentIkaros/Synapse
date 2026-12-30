"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const read = file => fs.readFileSync(path.join(__dirname,"..",file),"utf8");
const io = read("io.js"), demo = JSON.parse(read("demo.json")), schema = JSON.parse(read("schema.json"));
const tests = [];
function test(label,ok) { assert.ok(ok,label); tests.push(label); }
const flush = () => new Promise(resolve => setImmediate(resolve));
function target() {
  const listeners = {};
  return {addEventListener(k,fn){listeners[k]=fn;},emit(k){return listeners[k]?.();},
          setAttribute(k,v){this[k]=v;}};
}
function make(href="file:///BOARD.html",seed=demo) {
  const cells={"import-file":target(),"live-toggle":target(),snapshot:{textContent:JSON.stringify(seed)}};
  const input=cells["import-file"], button=cells["live-toggle"];
  const calls=[], paints=[], timers=new Map();
  let utc=demo.now, perf=0, idx=0, redraw;
  const window={...target(),navigator:{onLine:true},location:{href},
    showPanel:(snapshot,connection)=>paints.push({snapshot,...connection}),
    fetch:(url,options)=>new Promise((resolve,reject)=>calls.push({url,options,resolve,reject}))};
  const document={...target(),getElementById:id=>cells[id],hidden:false};
  const box={window,document,URL,AbortController,TextDecoder,TextEncoder,
    Date:{now:()=>utc},performance:{now:()=>perf},setInterval(fn){redraw=fn;},
    setTimeout(fn,ms){timers.set(++idx,{fn,ms});return idx;},clearTimeout(i){timers.delete(i);}};
  vm.runInNewContext(io,box);
  return {window,document,button,calls,paints,get last(){return paints.at(-1);},
    step(ms,frozen=false){perf+=ms;if(!frozen)utc+=ms;redraw();},
    fire(ms){const item=[...timers].find(([,t])=>t.ms===ms);assert.ok(item,"missing timer "+ms);
      timers.delete(item[0]);item[1].fn();},
    async load(x){const data=new TextEncoder().encode(typeof x==="string"?x:JSON.stringify(x));
      input.files=[{size:data.length,arrayBuffer:async()=>data.buffer}];await input.emit("change");},
    async reply(status,x=demo,tag='"v1"',i=calls.length-1,extra={}){
      const c=calls[i];assert.ok(c);
      c.resolve({status,url:c.url,headers:new Headers({"Content-Type":"application/json",ETag:tag}),
        text:async()=>JSON.stringify(x),...extra});await flush();}
  };
}
function edit(fn) {const x=structuredClone(demo);x.seq++;fn(x,x.rows[0]);return x;}
async function run() {
  const offline=make();
  test("sync-start",offline.window.panelIOStarted===true && offline.last.mode==="demo");
  offline.button.emit("click");
  test("file-no-network",offline.button.disabled && !offline.calls.length && offline.last.message);
  const mutations = {
    project:x=>x.project="other", scope:x=>x.demo=false, name:x=>x.name="other",
    "unknown-field":x=>x.extra=0, "row-extra":(_,r)=>r.extra=1,
    "proof-extra":x=>x.rows[1].proof.raw="x", "duplicate-row":x=>x.rows.push(x.rows[0]),
    "parent-cycle":(_,r)=>r.parent="review", "deps-cycle":(_,r)=>r.deps=["scope"],
    "bad-ref":(_,r)=>r.deps=["absent"], "duplicate-edge":x=>x.rows[1].deps=["lead","lead"],
    "long-name":x=>x.name="n".repeat(81), "link":(_,r)=>r.title="https://example.test",
    "markup":(_,r)=>r.next="<script>", "bad-path":x=>x.rows[1].proof.artifact="../TASK.md",
    "bad-node":(_,r)=>r.node="E10", "bad-post":(_,r)=>r.post="P10",
    "bad-host":(_,r)=>r.host="foreign", "millis":x=>x.now=1797688800,
    "bad-ttl":x=>x.ttl=121000, "future-proof":x=>x.rows[1].proof.at=x.now+1,
    "future-row":(x,r)=>r.observedAt=x.now+1, "rollback":x=>x.seq=0,
    "same-seq-conflict":(x,r)=>{x.seq=1;r.ok=false;},
    "row-regression":(_,r)=>r.observedAt--,"proof-regression":x=>x.rows[1].proof.at--,
    "counter-type":x=>x.seq=true,"bad-count":x=>x.rows=Array(101).fill(x.rows[0]),
    "bad-status":(_,r)=>r.attention="external", "null-active":(_,r)=>r.observedAt=null
  };
  for(const [label,mutate] of Object.entries(mutations)){
    await offline.load(edit(mutate));
    test(label,offline.last.snapshot.seq===1 && /失败/.test(offline.last.message));
  }
  await offline.load(JSON.stringify(edit(()=>{})).replace('"key":','"k\\u0065y":"lead","key":'));
  test("escaped-duplicate-key",offline.last.snapshot.seq===1);
  await offline.load(" ".repeat(524289));test("size-limit",offline.last.snapshot.seq===1);
  await offline.load(edit((x,r)=>{r.ok=false;r.observedAt=null;}));
  test("manual-accepted",offline.last.snapshot.seq===2 && offline.last.mode==="demo");
  const empty=make();await empty.load(edit(x=>x.rows=[]));
  test("empty-snapshot",empty.last.snapshot.rows.length===0);
  await empty.load({...demo,seq:3});
  test("removed-proof-replay",empty.last.snapshot.rows.length===0 && empty.last.mode==="demo");
  for(const origin of ["http://localhost","https://example.test","http://u@127.0.0.1"]){
    const p=make(origin+"/BOARD.html");p.button.emit("click");test("restricted-"+origin,!p.calls.length);
  }
  const tcp="http://127.0.0.1:1234/sub/BOARD.html?ignored", live=make(tcp);
  test("explicit-only",!live.calls.length);
  live.button.emit("click");live.window.emit("online");
  const {url,options}=live.calls[0];
  test("single-get",live.calls.length===1 && url==="http://127.0.0.1:1234/sub/status.json" &&
       options.credentials==="omit" && options.mode==="same-origin" && options.redirect==="error" &&
       options.method==="GET" && options.referrerPolicy==="no-referrer" && options.cache==="no-store");
  await live.reply(200);
  test("live",live.last.mode==="live");
  live.step(114000,true);live.fire(5000);
  test("etag",live.calls[1].options.headers["If-None-Match"]==='"v1"');
  await live.reply(304);
  test("304-no-extension",live.last.now-live.last.snapshot.rows[0].observedAt===120000 &&
       live.last.snapshot.rows[1].proof.at===demo.rows[1].proof.at);
  live.fire(5000);await live.reply(503);
  test("fail-closed",live.last.mode==="disconnected");
  live.fire(10000);test("full-recovery-request",!live.calls.at(-1).options.headers["If-None-Match"]);
  await live.reply(200);
  test("monotone-after-reconnect",live.last.mode==="live" && live.last.now===demo.now+114000);
  live.step(6000,true);test("idle-suspend",live.last.mode==="disconnected");
  live.document.emit("keydown");const late=live.calls.length-1;
  live.document.hidden=true;live.document.emit("visibilitychange");
  test("background-cancel",live.calls[late].options.signal.aborted && live.last.mode==="disconnected");
  live.document.hidden=false;live.document.emit("visibilitychange");
  test("foreground-full",live.calls.length===late+2 && !live.calls.at(-1).options.headers["If-None-Match"]);
  const revoked=edit(x=>x.rows[1].proof=null);
  await live.reply(200,revoked,'"v2"');await live.reply(200,demo,'"v1"',late);
  test("late-cannot-undo-revocation",live.last.snapshot.rows[1].proof===null && live.last.mode==="live");
  live.fire(5000);await live.reply(200,{...demo,seq:3},'"v3"');
  test("new-seq-old-proof",live.last.snapshot.seq===2 && live.last.mode==="disconnected");
  live.fire(10000);await live.reply(304);
  test("unsolicited-304",live.last.mode==="disconnected");
  const transfer=make(tcp);transfer.button.emit("click");await transfer.load(revoked);
  await transfer.reply(200);
  test("manual-over-pending",transfer.last.snapshot.seq===2 && !transfer.last.enabled);
  const ipv6=make("https://[::1]/BOARD.html");ipv6.button.emit("click");
  await ipv6.reply(200,demo,'"ok"',0,{redirected:true});test("redirect-rejected",ipv6.last.mode==="disconnected");
  const dropped=make(tcp);dropped.button.emit("click");await dropped.reply(200);
  dropped.window.navigator.onLine=false;dropped.window.emit("offline");
  test("offline-immediate",dropped.last.mode==="disconnected");
  const artifacts=schema.properties.rows.items.properties.proof.anyOf[0].properties.artifact.enum;
  test("artifact-count",artifacts.length===8 && artifacts.includes(null));
  for(const artifact of artifacts) {
    const p=make();await p.load(edit(x=>{x.rows[1].proof.at=x.now;x.rows[1].proof.artifact=artifact;}));
    test("artifact-"+artifact,p.last.snapshot.seq===2);
  }
  const result={ok:true,checks:tests.length,scope:"synthetic Node VM, mocked fetch and clock",tests};
  fs.writeFileSync(path.join(__dirname,"io.json"),JSON.stringify(result,null,2)+"\n");
  console.log(JSON.stringify(result));
}
run().catch(err=>{console.error(err);process.exitCode=1;});
