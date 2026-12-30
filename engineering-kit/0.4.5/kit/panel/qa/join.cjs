'use strict';
// User-facing demo + two clean projects. The only test socket is ephemeral loopback with synthetic JSON.
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),os=require('node:os');
const {execFileSync}=require('node:child_process'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_CORE), tmp=fs.mkdtempSync(path.join(os.tmpdir(),'panel-proof-'));
const base=path.resolve(__dirname,'../..'),checks=[],logs=[],errors=[];
function ok(flag,name){assert(flag,name);checks.push(name)}
function project(tag,args){
 const root=path.join(tmp,tag);
 execFileSync(process.env.PYTHON_BIN||'python',['-I','-B','-X','utf8',path.join(base,'kit.py'),'init','astra',root,...args]);
 return {file:path.join(root,'BOARD.html'),data:JSON.parse(fs.readFileSync(path.join(root,'board','initial.json'),'utf8'))}
}
const demo=project('sample',['--demo-board']),a=project('one',['--project','blue','--title','蓝图']),b=project('two',['--project','yellow','--title','黄图']);
function fill(snapshot,seq=1){
 const now=Date.now()-100;
 return {...snapshot,seq,now,rows:structuredClone(demo.data.rows).map(row=>({...row,observedAt:now-6000}))}
}
let serving=fill(a.data), seq='one', failed=false;
const server=http.createServer((req,res)=>{
 if(!req.socket.remoteAddress.endsWith('127.0.0.1')||req.method!=='GET')return res.writeHead(403).end();
 if(req.url==='/BOARD.html')return res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'}).end(fs.readFileSync(a.file));
 if(req.url!=='/status.json')return res.writeHead(404).end();
 const prior=req.headers['if-none-match'];
 const code=failed?503:prior==='"'+seq+'"'?304:200;
 logs.push({code,conditional:!!prior});
 res.writeHead(code,{'Content-Type':'application/json','Cache-Control':'no-store','ETag':'"'+seq+'"'});
 res.end(code===200?JSON.stringify(serving):'');
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const baseURL='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch({executablePath:process.env.EDGE_BIN,headless:true,args:['--disable-extensions','--disable-background-networking','--disable-sync','--no-first-run','--disable-gpu']});
 try{
  const p=await browser.newPage({viewport:{width:1500,height:1000},serviceWorkers:'block'});
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/*',r=>{
   const u=r.request().url();
   return u.startsWith('file:')||u.startsWith(baseURL+'/')?r.continue():(errors.push('outside'),r.abort());
  });
  const mode=()=>p.locator('#mode').getAttribute('data-mode'), active=()=>p.locator('[data-running=true]').count();
  const open=async file=>{await p.goto(pathToFileURL(file).href);await p.waitForTimeout(180);};
  const upload=async d=>{await p.locator('#import-file').setInputFiles({name:'test.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(d))});await p.waitForTimeout(120)};
  await open(demo.file);
  ok(demo.data.rows.every(r=>!r.proof?.artifact||fs.existsSync(path.join(path.dirname(demo.file),r.proof.artifact))),'all three outputs present');
  ok(await mode()==='demo' && await p.locator('#tree button').count()===9 && await p.locator('#live-toggle').isDisabled(),'demo through init');
  const receipt=process.argv[2];
  if(receipt){
   fs.mkdirSync(receipt);
   await p.screenshot({path:path.join(receipt,'project.png'),fullPage:true,animations:'disabled'});
   await p.click('#theme');await p.waitForTimeout(200);
   await p.screenshot({path:path.join(receipt,'night.png'),fullPage:true,animations:'disabled'});
   await p.click('#theme');
   await p.setViewportSize({width:390,height:850});await p.waitForTimeout(180);
   await p.screenshot({path:path.join(receipt,'phone.png'),fullPage:true,animations:'disabled'});
   await p.setViewportSize({width:1500,height:1000});
  }
  await p.click('[data-key=plot]');await p.waitForSelector('#body a');
  const href=await p.locator('#body a').getAttribute('href');
  ok(href==='atlas/index.html'&&fs.existsSync(path.resolve(path.dirname(demo.file),href)),'bundled artifact');
  await open(a.file);
  ok(await mode()==='offline'&&await active()===0&&await p.locator('#tree button').count()===0,'new project empty');
  await upload(fill(b.data));ok((await p.locator('#message').textContent()).includes('失败')&&await p.locator('#tree button').count()===0,'wrong project rejected');
  const initial=fill(a.data);await upload(initial);
  ok(await mode()==='offline'&&await active()===0&&await p.locator('#tree button').count()===9,'manual import history only');
  const bad=fill(a.data,2);bad.rows[0].title='<img src=x onerror=alert(1)>';
  await upload(bad);ok((await p.locator('#message').textContent()).includes('失败')&&!await p.locator('img').count(),'script text rejected');
  const wrong=fill(a.data,3);wrong.rows[1].proof.artifact='https://invalid.example/';
  await upload(wrong);ok((await p.locator('#message').textContent()).includes('失败')&&!await p.locator('a[href^=http]').count(),'external artifact rejected');
  await p.goto(baseURL+'/BOARD.html');await p.waitForTimeout(200);
  ok(logs.length===0,'no poll until enabled');
  await p.click('#live-toggle');
  await p.waitForTimeout(350);
  if(await mode()!=='live')console.error('first read',logs,errors,await p.locator('#message').textContent(),await p.locator('#live-toggle').textContent(),await p.evaluate(()=>[document.hidden,navigator.onLine,Date.now()]),serving.now,a.data.now);
  await p.waitForSelector('#mode[data-mode=live]',{timeout:4500});
  ok(await active()>0,'explicit local update');
  await p.focus('[data-key=plot]');await p.waitForTimeout(5300);
  ok(logs.some(x=>x.code===304&&x.conditional)&&await p.evaluate(()=>document.activeElement.dataset.key==='plot'),'conditional read and retained focus');
  failed=true;
  await p.waitForSelector('#mode[data-mode=disconnected]',{timeout:7200});
  ok(await active()===0,'disconnect clears running');
  failed=false;serving=fill(a.data,2);serving.rows[5].proof=null;seq='two';
  await p.waitForSelector('#mode[data-mode=live]',{timeout:13000});
  ok(!logs.at(-1).conditional&&await active()>0,'reconnect full snapshot');
  await p.click('[data-cat=done]');
  ok(await p.locator('#tree button').count()===1,'withdrawal handled');
  ok(errors.length===0,'no browser errors or external request');
  console.log(JSON.stringify({checks,logs,realLoopback:true,syntheticSources:true,device:'desktop and mobile viewport'},null,2));
 }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);process.exitCode=1;server.close()});
