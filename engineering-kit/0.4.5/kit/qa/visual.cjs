'use strict';
// Optional offline visual QA. No dependency of the Python command.
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const hash = data => createHash('sha256').update(data).digest('hex');
const expectedFont = '763146584cf0710223441356b4395e279021b0806c196614377a7a0174ae074a';
const [src, output, baseline] = process.argv.slice(2);
const receipt = {
  schema: 1, approved: false, mode: baseline ? 'compare' : 'record',
  node: process.version, platform: process.platform, architecture: process.arch,
  scriptSha256: hash(fs.readFileSync(__filename)), sources: {}, captures: [], errors: []
};
const ensure = (ok, reason) => { if (!ok) throw new Error(reason); };
const exists = name => fs.lstatSync(name, {throwIfNoEntry:false});
const regular = file => {
  ensure(exists(file)?.isFile(), 'missing or non-regular file: ' + path.basename(file));
  return fs.readFileSync(file);
};

// Runs in an isolated static document. The figure contract uses simple horizontal text.
function inspect({ theme, layout, width }) {
  const errors = [];
  const roots = Array.from(document.querySelectorAll('svg')).filter(s => !s.ownerSVGElement);
  const shown = e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && e.checkVisibility({opacityProperty:true, visibilityProperty:true});
  };
  const visible = roots.filter(shown);
  const result = { roots: roots.length, visible: visible.length, errors };
  const variants = roots.map(s => s.dataset.layout + '-' + s.dataset.theme);
  if (variants.sort().join() !== 'desktop-dark,desktop-light,mobile-dark,mobile-light')
    errors.push('expected four distinct SVG variants');
  if (visible.length !== 1) { errors.push('expected one visible SVG'); return result; }
  const svg = visible[0], frame = svg.getBoundingClientRect();
  result.variant = svg.dataset.layout + '-' + svg.dataset.theme;
  result.width = frame.width;
  result.height = frame.height;
  if (result.variant !== layout + '-' + theme || innerWidth !== width ||
      !matchMedia('(prefers-color-scheme: ' + theme + ')').matches)
    errors.push('wrong media selection');
  if (Math.abs(frame.width - width) > .01 || Math.abs(frame.left) > .01 ||
      Math.abs(frame.top) > .01 || document.documentElement.scrollWidth !== width)
    errors.push('SVG must fill the viewport width, starting at (0,0)');
  const ctx = document.createElement('canvas').getContext('2d');
  const ink = [], layoutBoxes = [], sizes = [];
  const all = Array.from(document.querySelectorAll('svg text'));
  const indices = [];
  for (const text of svg.querySelectorAll('text')) {
    const i = indices.length + 1, s = getComputedStyle(text);
    indices.push(all.indexOf(text));
    if (!shown(text) || !text.textContent.trim() || text.childElementCount ||
        s.writingMode !== 'horizontal-tb' || s.direction !== 'ltr' ||
        text.hasAttribute('textLength') || text.hasAttribute('rotate') ||
        ['x','y','dx','dy'].some(k => text[k].baseVal.numberOfItems > 1)) {
      errors.push('unsupported or hidden text #' + i); continue;
    }
    const m = text.getScreenCTM(), r = text.getBoundingClientRect();
    const px = parseFloat(s.fontSize) * Math.min(Math.hypot(m.a,m.b), Math.hypot(m.c,m.d));
    sizes.push(px);
    if (!(px >= 12 - 1e-5)) errors.push('small text #' + i);
    layoutBoxes.push({i,l:r.left,r:r.right,t:r.top,b:r.bottom});
    ctx.font = s.fontStyle + ' ' + s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily;
    ctx.letterSpacing = s.letterSpacing === 'normal' ? '0px' : s.letterSpacing;
    ctx.wordSpacing = s.wordSpacing === 'normal' ? '0px' : s.wordSpacing;
    ctx.fontKerning = s.fontKerning;
    const words = text.textContent.trim().replace(/[\t\r\n ]+/g,' ');
    const metrics = ctx.measureText(words), p = text.getStartPositionOfChar(0);
    const corners = [];
    for (const x of [p.x - metrics.actualBoundingBoxLeft, p.x + metrics.actualBoundingBoxRight])
      for (const y of [p.y - metrics.actualBoundingBoxAscent, p.y + metrics.actualBoundingBoxDescent])
        corners.push(new DOMPoint(x,y).matrixTransform(m));
    const xs = corners.map(p=>p.x), ys = corners.map(p=>p.y);
    const box = { i, l:Math.min(...xs), r:Math.max(...xs), t:Math.min(...ys), b:Math.max(...ys) };
    ink.push(box);
    if (box.l < frame.left - .01 || box.r > frame.right + .01 ||
        box.t < frame.top - .01 || box.b > frame.bottom + .01 ||
        !(box.r > box.l && box.b > box.t)) errors.push('invalid or out-of-frame ink #' + i);
  }
  const overlaps = boxes => {
    const pairs = [];
    for (const a of boxes) for (const b of boxes)
      if (a.i < b.i && Math.min(a.r,b.r)-Math.max(a.l,b.l) > .01 &&
          Math.min(a.b,b.b)-Math.max(a.t,b.t) > .01) pairs.push([a.i,b.i]);
    return pairs;
  };
  result.textCount = indices.length;
  if (!indices.length) errors.push('no text');
  result.minFontPx = Math.min(...sizes);
  result.layoutOverlaps = overlaps(layoutBoxes);
  result.inkOverlaps = overlaps(ink);
  if (result.inkOverlaps.length) errors.push('overlapping ink boxes');
  result.indices = indices;
  return result;
}

async function capture(browser, html, spec, pass) {
  const {width, file} = spec;
  const record = {pass, requests:0, blocked:0, errors:[]};
  const context = await browser.newContext({
    viewport:{width,height:800}, deviceScaleFactor:1, locale:'zh-CN', timezoneId:'UTC',
    colorScheme:spec.theme, offline:true, javaScriptEnabled:false, serviceWorkers:'block'
  });
  try {
    const url = 'https://visual.invalid/index.html';
    await context.route('**/*', async route => {
      record.requests++;
      const request = route.request();
      if (record.requests === 1 && request.url() === url && request.resourceType() === 'document')
        await route.fulfill({status:200,contentType:'text/html; charset=utf-8', body:html});
      else { record.blocked++; await route.abort(); }
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.goto(url,{waitUntil:'load'});
    const height = await page.evaluate(async () => {
      await document.fonts.ready;
      return Math.ceil(Math.max(...Array.from(document.querySelectorAll('svg'),
          e=>e.getBoundingClientRect().bottom),1));
    });
    ensure(height > 0 && height <= 30000, 'unsupported page height');
    await page.setViewportSize({width,height});
    const data = await page.evaluate(inspect, spec);
    const {indices,errors,...metrics} = data;
    Object.assign(record,metrics);
    record.errors.push(...errors);
    if (indices?.length) {
      const cdp = await context.newCDPSession(page);
      await cdp.send('DOM.enable');
      await cdp.send('CSS.enable');
      const {root} = await cdp.send('DOM.getDocument');
      const {nodeIds} = await cdp.send('DOM.querySelectorAll',{nodeId:root.nodeId,selector:'svg text'});
      const totals = new Map();
      record.fontChecks = 0;
      for (let k=0;k<indices.length;k+=16) {
        const group = await Promise.all(indices.slice(k,k+16).map(i =>
          cdp.send('CSS.getPlatformFontsForNode',{nodeId:nodeIds[i]})));
        for (const [j,{fonts}] of group.entries()) {
          record.fontChecks++;
          if (!fonts.length || fonts.some(f=>f.familyName!=='Noto Sans SC' || f.isCustomFont || !f.glyphCount))
            record.errors.push('missing or unexpected platform font #' + (k+j+1));
          for (const f of fonts) {
            const name = f.familyName + '/' + f.postScriptName;
            totals.set(name,(totals.get(name)||0)+f.glyphCount);
          }
        }
      }
      record.glyphs = Object.fromEntries(totals);
    }
    const png = await page.screenshot({fullPage:true,type:'png'});
    record.pngWidth = png.readUInt32BE(16);
    record.pngHeight = png.readUInt32BE(20);
    if (record.pngWidth !== width || record.pngHeight !== Math.ceil(record.height))
      record.errors.push('unexpected full-page dimensions');
    record.sha256 = hash(png);
    record.bytes = png.length;
    if (pass === 1) fs.writeFileSync(path.join(output,file),png,{flag:'wx'});
    if (record.requests !== 1 || record.blocked) record.errors.push('unexpected resource requests');
    return {record,png};
  } finally { await context.close(); }
}

async function run() {
  const {PLAYWRIGHT_CORE,EDGE_BIN} = process.env;
  ensure(PLAYWRIGHT_CORE && EDGE_BIN, 'set PLAYWRIGHT_CORE and EDGE_BIN');
  const {chromium} = require(PLAYWRIGHT_CORE);
  receipt.playwright = require(path.join(PLAYWRIGHT_CORE,'package.json')).version;
  receipt.fontSha256 = hash(regular(path.join(process.env.WINDIR,'Fonts','NotoSansSC-VF.ttf')));
  ensure(receipt.fontSha256 === expectedFont, 'system font fingerprint mismatch');
  const browser = await chromium.launch({executablePath:EDGE_BIN,headless:true,
    args:['--disable-background-networking','--disable-sync','--disable-extensions',
          '--disable-gpu','--disable-gpu-rasterization',
          '--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {
    receipt.browser = browser.version();
    for (const folder of ['refactor','catalog']) {
      const html = regular(path.join(src,folder,'index.html'));
      receipt.sources[folder] = hash(html);
      for (const [layout,width] of [['desktop',1320],['mobile',390]]) for (const theme of ['light','dark']) {
        const file = [folder,layout,theme].join('-') + '.png';
        const item = {folder,layout,width,theme,file,passes:[],errors:[]};
        receipt.captures.push(item);
        try {
          const first = await capture(browser,html,{width,layout,theme,file},1);
          item.passes.push(first.record);
          const second = await capture(browser,html,{width,layout,theme,file},2);
          item.passes.push(second.record);
          item.repeatEqual = first.png.equals(second.png);
          if (!item.repeatEqual) item.errors.push('repeat drift');
          if (baseline) {
            const locked = regular(path.join(baseline,file));
            item.referenceSha256 = hash(locked);
            item.referenceEqual = first.png.equals(locked);
            if (!item.referenceEqual) item.errors.push('reference drift');
          }
        } catch (err) { item.errors.push(safeMessage(err)); }
        if (item.errors.length || item.passes.some(p=>p.errors.length)) receipt.errors.push(file);
      }
    }
    ensure(receipt.captures.length === 8,'incomplete matrix');
  } finally { await browser.close(); }
}

function safeMessage(err) {
  return err.message.split('\n')[0].replace(/[A-Za-z]:[\\/].*/,'[local path omitted]');
}
async function main() {
  ensure(src && output && process.argv.length<=5 && baseline!=='',
    'node qa/visual.cjs <figures> <new-output> [locked-images]');
  ensure(!exists(output), 'output already exists');
  if (baseline) {
    const relative = path.relative(path.resolve(baseline),path.resolve(output));
    ensure(path.isAbsolute(relative) || relative === '..' || relative.startsWith('..' + path.sep),
      'output must be outside the reference directory');
  }
  fs.mkdirSync(output);
  try { await run(); } catch (err) { receipt.errors.push(safeMessage(err)); }
  receipt.ok = !receipt.errors.length;
  fs.writeFileSync(path.join(output,'receipt.json'),JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
  console.log(receipt.ok ? receipt.mode + ' OK (not approval)' : 'FAIL ' + receipt.errors.join(', '));
  if (!receipt.ok) process.exitCode = 1;
}
main().catch(err=>{ console.error(safeMessage(err)); process.exitCode=1; });
