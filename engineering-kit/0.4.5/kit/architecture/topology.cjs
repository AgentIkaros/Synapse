const {chromium}=require(process.env.PLAYWRIGHT_CORE);
const path=require('path'),fs=require('fs');
const dir=path.resolve(process.argv[2]||__dirname);
const name="03-conversation-topology";
const html=fs.readFileSync(path.join(dir,name+".html"),"utf8");
const check=(x,s)=>{if(!x)throw new Error(s)};
const file=path.join(dir,name+'.png');
const test=async(browser,mobile)=>{
  const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:4320,height:3060},
      deviceScaleFactor:mobile?1:1.25,offline:true,javaScriptEnabled:false,
      hasTouch:mobile,serviceWorkers:'block',reducedMotion:"reduce"});
  try{
    let requests=0;await page.route("**/*",r=>{requests++;return r.abort()});
    await page.setContent(html);await page.evaluate(()=>document.fonts.ready);
    const route=page.locator('main svg');
    check(await route.count()===1,"svg");
    const expected=fs.existsSync(file);
    const ss=async()=>route.screenshot({animations:"disabled",type:"png"});
    const baseline=mobile?null:await ss();
    if(!mobile&&!expected&&process.argv.includes('--create'))fs.writeFileSync(file,baseline,{flag:'wx'});
    let modes=[];
    for (const mode of ['light','eng','study','audit','all']){
      const q=page.locator('label[for="'+mode+'"]');
      if(mobile)await q.tap();else await q.click();
      check(await page.locator('#'+mode).isChecked(),'selection '+mode);
      const vals=await page.locator('[data-band]').evaluateAll(els=>els.map(e=>[e.getAttribute("data-band"),Number(getComputedStyle(e).opacity)]));
      for(const [band,op] of vals){
        const bright=mode==='all'||band==='main'||band.split(' ').includes(mode);
        check(bright?op===1:op<.3,mode+' '+band+' '+op);
      }
      modes.push(mode);
    }
    const fit=await page.evaluate(()=>{
        const m=document.querySelector('main'),nav=document.querySelector('nav');
        const first=m.scrollLeft;
        m.scrollLeft=100000;
        const end=m.scrollLeft;
        m.scrollLeft=first;
        return {nav:nav.scrollWidth<=nav.clientWidth+1,pan:end>first,width:m.scrollWidth};
    });
    check(fit.nav&&fit.pan===mobile,'responsive layout');
    check(requests===0,"network");
    const result={mobile,modes,requests,...fit};
    if(!mobile){
      const after=await ss();
      result.dimensions=[baseline.readUInt32BE(16),baseline.readUInt32BE(20)];
      result.reset=baseline.equals(after);result.samePng=baseline.equals(fs.readFileSync(file));
      check(result.reset,'initial state');
      check(result.samePng,'mismatch export')
    }
    return result;
  }finally{await page.close()}
};
(async()=>{
const browser=await chromium.launch({executablePath:process.env.EDGE_BIN,headless:true,args:['--disable-background-networking','--disable-gpu','--disable-gpu-rasterization','--disable-sync','--disable-extensions','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND']});
try{ console.log(JSON.stringify([await test(browser,false),await test(browser,true)],null,2));}
finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})
