// Offline SVG geometry inspection using actual local font layout.
const fs=require("node:fs"),path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_CORE);
function inspect(){
  const texts = [...document.querySelectorAll("svg text")].map(t=>({box:t.getBoundingClientRect(),title:t.textContent}));
  const errors=[], lids={};
  for (const n of document.querySelectorAll('[data-node]')){
    const shape=n.querySelector('path+path');
    if(!shape)continue;
    const label=n.querySelector("text").getBoundingClientRect();
    const gap=label.top-shape.getBoundingClientRect().bottom-1.4;
    lids[n.dataset.node]=Number(gap.toFixed(2));
    if(gap<6)errors.push({node:n.dataset.node,gap});
  }
  let count=0;
  for(const p of document.querySelectorAll('[data-edge] > path,[data-overview-edge] > path')){
    const edge=p.parentNode.dataset.edge||p.parentNode.dataset.overviewEdge;
    const pts=p.getAttribute("d").split(/[ML]/).filter(Boolean).map(z=>z.trim().split(/\s+/).map(Number));
    for(let i=1;i<pts.length;i++){
      const a=pts[i-1],b=pts[i];
      count++;
      const l=Math.min(a[0],b[0])-2.3,r=Math.max(a[0],b[0])+2.3;
      const t=Math.min(a[1],b[1])-2.3,u=Math.max(a[1],b[1])+2.3;
      for(const {box,title} of texts){
        if(l<box.right&&r>box.left&&t<box.bottom&&u>box.top)errors.push({edge,title});
      }
    }
  }
  const pairs=[];
  for(let i=0;i<texts.length;i++)for(let j=i+1;j<texts.length;j++){
    const a=texts[i].box,b=texts[j].box;
    if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)
      pairs.push([texts[i].title,texts[j].title]);
  }
  return {edges:document.querySelectorAll('[data-edge]').length,segments:count,labels:texts.length,lidClearance:lids,errors,textBoxPairs:pairs};
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.EDGE_BIN,headless:true,args:['--disable-gpu','--disable-gpu-rasterization','--disable-background-networking','--disable-sync','--disable-extensions','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND']});
  try{
    const page=await browser.newPage({viewport:{width:4320,height:2900},deviceScaleFactor:1.25,offline:true,serviceWorkers:"block",javaScriptEnabled:false});
    await page.route("**/*",r=>r.abort());
    const stats={};
    for(const name of ["01-work","02-study"]){
      const html=fs.readFileSync(path.join(__dirname,name+".html"),"utf8").replace(/<nav[\s\S]*?<\/nav>/,"");
      await page.setContent(html);
      await page.evaluate(()=>document.fonts.ready);
      stats[name]=await page.evaluate(inspect);
      if(stats[name].errors.length||stats[name].textBoxPairs.length)throw Error(JSON.stringify(stats[name]));
      const image=await page.screenshot({animations:'disabled'});
      if(!(await page.screenshot({animations:'disabled'})).equals(image))throw Error("drift");
      const p=path.join(__dirname,name+'.png');
      if(fs.existsSync(p)) {
        if(!fs.readFileSync(p).equals(image))throw Error("pixel drift");
      } else fs.writeFileSync(p,image,{flag:'wx'});
      stats[name].repeated=true;
    }
    console.log(JSON.stringify(stats,null,2));
  }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
