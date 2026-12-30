(function () {
  "use strict";
  if (window.panelIOStarted === true) return;
  window.panelIOStarted = true;
  const maxBytes = 524288, ttl = 120000;
  const paths = ["atlas/index.html", "atlas/references.csv", "architecture/interfaces.md",
    "architecture/01-collaboration.png", "architecture/02-research.png", "TASK.md", "STATUS.md"];
  const top = "schema project name demo seq now ttl rows";
  const line = "key round post node title owner host runtime attention deps parent next observedAt ok proof";
  const plain = /^[A-Za-z0-9\u3400-\u9fff ，。、；：？！·《》（）【】“”‘’—…()_+%-]+$/u;
  const key = /^[a-z0-9-]{1,48}$/;
  function check(ok) { if (!ok) throw new Error("Invalid snapshot"); }
  function exact(item, fields) {
    const names = fields.split(" ");
    check(item && typeof item === "object" && !Array.isArray(item) &&
      Object.keys(item).length === names.length && names.every(k => Object.hasOwn(item,k)));
  }
  function label(value, n) {
    check(typeof value === "string" && value.length <= n && value.trim() === value && plain.test(value));
  }
  function id(value) { check(typeof value === "string" && key.test(value)); }
  function count(value) { check(Number.isSafeInteger(value) && value >= 0); }
  function time(value, end) { check(Number.isSafeInteger(value) && value >= 1000000000000 && value <= end); }
  // JSON.parse alone silently keeps the last occurrence, including escaped key aliases.
  function decode(text) {
    check(typeof text === "string" && text.length <= maxBytes && new TextEncoder().encode(text).length <= maxBytes);
    const stack = [];
    for (const [token] of text.matchAll(/"(?:[^"\\]|\\.)*"\s*:?|[{}[\]]/g)) {
      if (token === "{" || token === "[") {
        check(stack.length < 8);
        stack.push(new Set());
      } else if (token === "}" || token === "]") stack.pop();
      else if (token.endsWith(":")) {
        const k = JSON.parse(token.slice(0,-1));
        const seen = stack[stack.length-1];
        check(seen && !seen.has(k));
        seen.add(k);
      }
    }
    const x = JSON.parse(text);
    exact(x,top);
    id(x.project); label(x.name,80); count(x.seq); time(x.now,9999999999999);
    check(x.schema === "team-board/1" && typeof x.demo === "boolean" && x.ttl === ttl &&
          Array.isArray(x.rows) && x.rows.length <= 100);
    const graph = new Map();
    for (const r of x.rows) {
      exact(r,line);
      id(r.key); count(r.round); label(r.title,80); label(r.owner,48); label(r.next,240);
      check(typeof r.post === "string" && /^P[0-9]$/.test(r.post) &&
            typeof r.node === "string" && /^(?:E(?:0[1-9]|1[1-9]|2[0-7])|R(?:0[1-9]|1[0-9]|2[0-4]))$/.test(r.node));
      check(["Codex","AGY","DSH","Local"].includes(r.host) &&
            ["active","idle","unknown"].includes(r.runtime) &&
            ["none","input","approval","internal"].includes(r.attention) && typeof r.ok === "boolean");
      if (r.ok || r.observedAt !== null) time(r.observedAt,x.now);
      if (r.proof !== null) {
        exact(r.proof,"at kind text artifact");
        time(r.proof.at,x.now); label(r.proof.text,240);
        check(["delivered","checked"].includes(r.proof.kind) &&
              (r.proof.artifact === null || paths.includes(r.proof.artifact)));
      }
      check(!graph.has(r.key) && Array.isArray(r.deps) && r.deps.length <= 99 &&
            new Set(r.deps).size === r.deps.length);
      r.deps.forEach(id);
      if (r.parent !== null) id(r.parent);
      graph.set(r.key, r.parent === null ? r.deps : [...r.deps,r.parent]);
    }
    const open = new Set(), closed = new Set();
    function visit(k) {
      if (closed.has(k)) return;
      check(graph.has(k) && !open.has(k));
      open.add(k); graph.get(k).forEach(visit); open.delete(k); closed.add(k);
    }
    graph.forEach((_,k) => visit(k));
    return x;
  }
  function canonical(value) {
    return JSON.stringify(value, (_,v) => v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(Object.keys(v).sort().map(k => [k,v[k]])) : v);
  }
  const byId = id => document.getElementById(id);
  const input = byId("import-file"), button = byId("live-toggle");
  function endpoint() {
    try {
      const u = new URL(window.location.href);
      if (!["http:","https:"].includes(u.protocol) || !["127.0.0.1","[::1]"].includes(u.hostname) ||
          u.username || u.password) return null;
      return new URL("status.json",u).href;
    } catch { return null; }
  }
  const url = endpoint();
  const unsupported = "仅可手动导入，实时读取需要数字回环地址的本地同源页面";
  let snapshot, history = new Map(), mode, message = "", enabled = false, etag = "";
  let generation = 0, request = null, timer = null, retry = 5000, suspended = false;
  let mono = performance.now(), wall = Date.now(), activity = mono;
  function clock() {
    const p = performance.now();
    wall = Math.max(Date.now(), wall + Math.max(0,p-mono));
    mono = p;
    return Math.floor(wall);
  }
  function accept(x, live) {
    if (live) check(x.now <= clock());
    if (snapshot) {
      check(x.project === snapshot.project && x.demo === snapshot.demo && x.name === snapshot.name);
      check(x.seq >= snapshot.seq && x.now >= snapshot.now);
      if (x.seq === snapshot.seq) { check(canonical(x) === canonical(snapshot)); return; }
    }
    const updated = new Map(history);
    for (const r of x.rows) {
      const old = history.get(r.key);
      const at = r.proof?.at;
      if (old) {
        check(r.round >= old.round);
        if (r.observedAt !== null) check(r.observedAt >= old.observedAt);
        if (at !== undefined) check(at > old.at || (at === old.at && canonical(r.proof) === old.proof));
      }
      updated.set(r.key,{round:r.round,observedAt:r.observedAt ?? old?.observedAt ?? 0,
        at:at ?? old?.at ?? 0,proof:canonical(r.proof)});
    }
    const present = new Set(x.rows.map(r => r.key));
    for (const [k,old] of updated) if (!present.has(k)) updated.set(k,{...old,proof:null});
    history = updated;
    snapshot = x;
  }
  function paint() {
    button.disabled = !url;
    button.setAttribute("aria-pressed",String(enabled));
    button.textContent = enabled ? "断开连接" : "连接本机";
    button.title = url ? "仅从同目录读取 status.json" : unsupported;
    window.showPanel(JSON.parse(JSON.stringify(snapshot)),{mode,enabled,supported:!!url,
      now:mode === "demo" ? snapshot.now : clock(), message:message || (!url ? unsupported : "")});
  }
  function cancel() {
    generation++; clearTimeout(timer); timer = null;
    if (request) { request.abort(); request = null; }
    etag = ""; retry = 5000;
  }
  function inactive() {
    return suspended || document.hidden || window.navigator.onLine === false ||
           performance.now()-activity >= ttl;
  }
  function pause(reason) {
    cancel(); mode = "disconnected"; message = reason; paint();
  }
  async function readResponse(response) {
    check(Number(response.headers.get("Content-Length") || 0) <= maxBytes);
    if (!response.body?.getReader) return response.text();
    const reader = response.body.getReader(), decoder = new TextDecoder("utf-8",{fatal:true});
    let size = 0, text = "";
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) return text + decoder.decode();
      size += chunk.value.byteLength;
      if (size > maxBytes) { await reader.cancel(); throw new Error("Oversize"); }
      text += decoder.decode(chunk.value,{stream:true});
    }
  }
  async function poll() {
    timer = null;
    if (!enabled || request || !url) return;
    if (inactive()) { pause("暂时停止读取，回到前台后重新核对"); return; }
    const token = generation, controller = new AbortController();
    request = controller;
    const timeout = setTimeout(()=>controller.abort(),4000);
    try {
      const response = await window.fetch(url,{method:"GET",mode:"same-origin",credentials:"omit",
        cache:"no-store",referrerPolicy:"no-referrer",redirect:"error",signal:controller.signal,
        headers:etag ? {"If-None-Match":etag} : {}});
      if (generation !== token) return;
      check(!response.redirected && (!response.url || response.url === url) && !controller.signal.aborted);
      const tag = response.headers.get("ETag") || "";
      check(!tag || /^(?:W\/)?"[!-!#-~]{1,160}"$/.test(tag));
      if (response.status === 304) {
        check(etag && mode === "live" && (!tag || tag === etag));
      } else {
        check(response.status === 200 && /^application\/json(?:\s*;|$)/i.test(response.headers.get("Content-Type") || ""));
        const text = await readResponse(response);
        if (generation !== token) return;
        check(!controller.signal.aborted);
        const x = decode(text);
        if (tag && tag === etag) check(x.seq === snapshot.seq);
        accept(x,true); etag = tag;
      }
      retry = 5000; mode = "live"; message = "";
    } catch {
      if (generation !== token) return;
      etag = ""; mode = "disconnected"; message = "读取中断或快照未通过核验，等待完整数据";
      retry = Math.min(30000,retry*2);
    } finally {
      clearTimeout(timeout);
      if (generation === token) {
        request = null;
        if (inactive()) pause("暂时停止读取，回到前台后重新核对");
        else { paint(); timer = setTimeout(poll,retry); }
      }
    }
  }
  function resume() {
    activity = performance.now();
    if (enabled && !request && timer === null && !inactive()) poll();
  }
  try { accept(decode(byId("snapshot").textContent),false); }
  catch {
    input.disabled = button.disabled = true;
    button.textContent = "内嵌快照无效，无法确认项目"; return;
  }
  mode = snapshot.demo ? "demo" : "offline";
  button.addEventListener("click",()=>{
    if (!url) return;
    enabled = !enabled;
    pause(enabled ? "正在核对完整快照" : "已停止实时读取");
    if (enabled) resume();
  });
  input.addEventListener("change",async()=>{
    const file = input.files?.[0]; input.value = "";
    if (!file) return;
    const prior = mode === "demo" || mode === "offline" ? mode : "disconnected";
    enabled = false; pause("正在核对手动快照");
    const token = generation;
    try {
      check(file.size <= maxBytes);
      const text = new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
      if (token !== generation) return;
      const x = decode(text);
      accept(x,false); mode = x.demo ? "demo" : "offline"; message = "已导入历史快照";
    } catch {
      if (token !== generation) return;
      mode = prior; message = "导入失败，已保留上次快照";
    }
    paint();
  });
  document.addEventListener("visibilitychange",()=>{
    if (document.hidden) { if (enabled) pause("页面已隐藏"); } else resume();
  });
  window.addEventListener("pagehide",()=>{suspended=true;if(enabled)pause("页面已暂停");});
  window.addEventListener("pageshow",()=>{suspended=false;resume();});
  window.addEventListener("offline",()=>{if(enabled)pause("当前离线");});
  window.addEventListener("online",resume);
  for (const event of ["pointerdown","keydown","wheel","touchstart"]) document.addEventListener(event,resume,{passive:true});
  setInterval(()=>{if(enabled && !document.hidden && !suspended) {
    if (performance.now()-activity >= ttl && (request || timer !== null)) pause("闲置暂停，操作后重新读取");
    else if (mode === "live") paint();
  }},1000);
  paint();
}());
