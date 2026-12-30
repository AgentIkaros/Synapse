'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking','--disable-sync','--disable-component-update']});
 try{
 const board=path.resolve(__dirname,'..','board.html'),url=pathToFileURL(board).href;
 const p=await browser.newPage({offline:true,viewport:{width:1440,height:950},serviceWorkers:'block',deviceScaleFactor:1});
 const errors=[],tests=[],layouts=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push('unexpected network access')});
 await p.goto(url);
 const settle=()=>p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
 const check=(ok,id)=>{assert.ok(ok,id);tests.push(id)};
 async function layout(w,h,image){
  await p.setViewportSize({width:w,height:h});await settle();
  const data=await p.evaluate(()=>{
   const boxes=[...document.querySelectorAll('#tree button')];
   const graph=document.getElementById('wires'),region=graph.getBoundingClientRect();
   const center=e=>{const b=e.getBoundingClientRect();return [b.x+b.width/2-region.x,b.y+b.height/2-region.y]};
   const paths=[...graph.children];
   const count=paths.filter(line=>{
    const first=boxes.find(b=>b.dataset.key===line.dataset.from);
    const last=boxes.find(b=>b.dataset.key===line.dataset.to);
    const [x,y]=center(first.querySelector('.out')),[a,b]=center(last.querySelector('.in'));
    const start=line.getPointAtLength(0),end=line.getPointAtLength(line.getTotalLength());
    return Math.hypot(start.x-x,start.y-y)<1&&Math.hypot(end.x-a,end.y-b)<1;
   }).length;
   return {width:innerWidth,theme:document.documentElement.dataset.theme||'light',height:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,boardOverflow:document.getElementById('viewport').scrollWidth-document.getElementById('viewport').clientWidth,taskCount:boxes.length,overwide:boxes.filter(b=>[...b.children].some(n=>!n.classList.contains("port")&&n.getBoundingClientRect().right>b.getBoundingClientRect().right+1)).length,wires:paths.length,linked:count};
  });
  layouts.push(data);
  check(!data.overflow&&!data.boardOverflow&&!data.overwide&&data.taskCount===9&&data.wires===data.linked,'layout-'+w+'-'+data.theme);
  if(image)await p.screenshot({path:path.join(__dirname,image),fullPage:true,animations:'disabled'});
 }
 check(await p.locator('#mode').getAttribute('data-mode')==='demo','demo');
 await layout(1440,950,'demo.png');
 check(layouts[0].wires===11,'dependency count');
 await p.click('#theme');await layout(1440,950,'dark.png');await p.click('#theme');
 await layout(390,844,'mobile.png');await layout(320,800);await layout(960,800);await layout(961,800);
 await layout(1440,950);
 const art=p.locator('[data-key=art]'),plot=p.locator('[data-key=plot]');
 await art.hover();await settle();
 check(await p.locator('.hot[data-key=mock]').count()===1&&await p.locator('.dim[data-key=plot]').count()===1,'hover upstream downstream');
 await p.mouse.move(0,0);
 await plot.focus();await p.keyboard.press('Enter');await settle();
 check(await p.locator('#body a').getAttribute('href')==='atlas/index.html','relative artifact');
 check(await p.locator('.hot[data-key=review]').count()===1&&await p.locator('.hot[data-key=scope]').count()===1,'keyboard relation');
 await p.keyboard.press('Escape');
 check(await plot.evaluate(n=>n===document.activeElement)&&await p.locator('#detail').isHidden(),'esc focus');
 await p.click('[data-cat=done]');check(await p.locator('#tree button').count()===2,'delivery filter');
 await p.click('[data-cat=all]');
 const result=await p.evaluate(()=>{
  const demo=JSON.parse(document.querySelector('#snapshot').textContent);
  const snap=structuredClone(demo);snap.demo=false;
  const status=(mode,now)=>{window.showPanel(snap,{mode,now,message:'test'});return document.querySelectorAll('[data-running=true]').length};
  const before=status('offline',snap.now),fresh=status('live',snap.now);
  const el=document.querySelector('[data-key=plot]');el.focus();el.click();
  const active=snap.rows.find(x=>x.runtime==='active');
  const tick=status('live',active.observedAt+119999);
  const boundary=status('live',active.observedAt+120000);
  const stale=status('live',snap.now+120000),disconnected=status('disconnected',snap.now);
  const kept=document.activeElement===el&&document.querySelector('#body').textContent.includes('星图已生成');
  const resumed=status('live',snap.now);
  snap.rows.find(x=>x.key==='plot').proof.artifact='../private';
  status('live',snap.now);
  const safe=!document.querySelector('#body a');
  snap.rows=[];status('offline',snap.now);
  return {before,fresh,tick,boundary,stale,disconnected,resumed,kept,safe,empty:!!document.querySelector('.empty')};
 });
 check(!result.before&&result.fresh>0&&!result.stale&&!result.disconnected&&result.resumed===result.fresh,'mode transitions');
 check(result.tick>0&&result.boundary===0,'ttl exact boundary');
 check(result.kept&&result.safe&&result.empty,'evidence focus path and empty');
 check(errors.length===0,'no page or network errors');
 const out={ok:true,synthetic:true,offline:true,browser:'Edge '+browser.version(),tests,layouts,result,utc:new Date().toISOString()};
 fs.writeFileSync(path.join(__dirname,'view.json'),JSON.stringify(out,null,2)+'\n');console.log(JSON.stringify(out));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
