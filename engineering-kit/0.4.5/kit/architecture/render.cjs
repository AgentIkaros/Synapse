// Optional offline PNG export with a local Edge/Chromium and playwright-core.
const fs = require('node:fs'),path=require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_CORE);
async function capture(browser,html) {
  const ctx=await browser.newContext({viewport:{width:4320,height:2900},deviceScaleFactor:1.25,
     offline:true,javaScriptEnabled:false,serviceWorkers:'block',reducedMotion:'reduce'});
  try {
    await ctx.route('**/*',r=>r.abort());
    const page=await ctx.newPage();
    await page.setContent(html);
    await page.evaluate(()=>document.fonts.ready);
    if(await page.locator('svg').count()!==1) throw Error('expected a single inline SVG');
    return await page.screenshot({type:'png',animations:'disabled'});
  } finally { await ctx.close(); }
}
(async()=>{
  const dest=process.argv[2];
  if(!dest) throw Error('supply a new directory');
  fs.mkdirSync(dest);
  const browser=await chromium.launch({executablePath:process.env.EDGE_BIN,headless:true,
    args:['--disable-background-networking','--disable-gpu','--disable-gpu-rasterization',
          '--disable-sync','--disable-extensions','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {
    for (const name of ['01-collaboration','02-research']){
      const html=fs.readFileSync(path.join(__dirname,name+'.html'),'utf8');
      const a=await capture(browser,html), b=await capture(browser,html);
      if(!a.equals(b)||a.readUInt32BE(16)!==5400||a.readUInt32BE(20)!==3625) throw Error(name+' unstable render');
      fs.writeFileSync(path.join(dest,name+'.png'),a,{flag:'wx'});
      console.log(JSON.stringify({name,repeatEqual:true,width:5400,height:3625,bytes:a.length}));
    }
  } finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
