'use strict';
/** Export two lossless frames of a locally built atlas. No network, no overwrite. */
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_CORE||'playwright-core');
const names=['01_圆点总览.png','02_原位短签.png'];
const launch=()=>chromium.launch({...process.env.EDGE_BIN?{executablePath:process.env.EDGE_BIN}:{channel:'msedge'},headless:true,args:['--disable-background-networking']});
async function frames(browser,input){
 const ctx=await browser.newContext({viewport:{width:1700,height:1190},deviceScaleFactor:2,offline:true});
 const p=await ctx.newPage(),issues=[];
 try{
  p.on('pageerror',e=>issues.push(e.message));p.on('request',r=>{if(/^https?:/.test(r.url()))issues.push('unexpected request')});
  p.setDefaultTimeout(4500);await p.goto(pathToFileURL(input).href);
  await p.waitForSelector('svg .node');await p.evaluate(async()=>{
   await document.fonts.ready;
   document.querySelector('nav').style.display='none';document.querySelector('footer').style.display='none';
   M.style.height='1060px';x=y=0;z=1;render();
  });
  const images=[],coordinates=[];
  for(const state of ['dot','label']){
   await p.evaluate(s=>setMode(s),state);await p.mouse.move(0,0);
   coordinates.push(await p.evaluate(()=>[...S.querySelectorAll('.node')].map(n=>{
    const m=n.getScreenCTM();return [n.dataset.id,m.e*2,m.f*2]
   })));
   images.push(await p.locator('svg').screenshot());
  }
  assert.deepEqual(coordinates[0],coordinates[1]);assert.deepEqual(issues,[]);
  const positions=coordinates[0].map(([id,x,y])=>({id,dot:[x,y],label:[x,y]}));
  return {images,positions};
 }finally{await ctx.close()}
}
module.exports={frames,launch,names};
if(require.main===module)(async()=>{
 const [input,out]=process.argv.slice(2);
 if(!input||!out||!fs.statSync(input).isFile()||fs.existsSync(out))throw Error('Use render.cjs INDEX.HTML NEW_FOLDER');
 const browser=await launch();
 try{
  const {images,positions}=await frames(browser,path.resolve(input));
  fs.mkdirSync(out);
  names.forEach((f,i)=>fs.writeFileSync(path.join(out,f),images[i],{flag:'wx'}));
  fs.writeFileSync(path.join(out,'positions.json'),JSON.stringify(positions,null,2),{flag:'wx'});
  console.log(JSON.stringify({browser:browser.version(),rendered:names,pointsWithCenter:positions.length,maxDrift:0}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
