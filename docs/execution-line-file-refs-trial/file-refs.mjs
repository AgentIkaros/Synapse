import * as fs from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';

const schema=`
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS objects(project TEXT,kind TEXT,id TEXT,PRIMARY KEY(project,kind,id));
CREATE TABLE IF NOT EXISTS object_acl(project TEXT,kind TEXT,id TEXT,role TEXT,write INTEGER,PRIMARY KEY(project,kind,id,role),
 FOREIGN KEY(project,kind,id) REFERENCES objects(project,kind,id));
CREATE TABLE IF NOT EXISTS roots(id TEXT PRIMARY KEY,project TEXT,base TEXT,sig TEXT,active INTEGER);
CREATE TABLE IF NOT EXISTS root_acl(root_id TEXT REFERENCES roots(id),role TEXT,write INTEGER,PRIMARY KEY(root_id,role));
CREATE TABLE IF NOT EXISTS version_groups(id TEXT PRIMARY KEY,project TEXT,topic TEXT,current_file TEXT,anchor_kind TEXT,anchor_id TEXT);
CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,group_id TEXT REFERENCES version_groups(id),root_id TEXT REFERENCES roots(id),label TEXT,version TEXT,
 rel TEXT,identity TEXT,stamp TEXT, UNIQUE(group_id,version), UNIQUE(root_id,rel));
CREATE TABLE IF NOT EXISTS links(file_id TEXT REFERENCES files(id),project TEXT,kind TEXT,object_id TEXT,
 PRIMARY KEY(file_id,project,kind,object_id),FOREIGN KEY(project,kind,object_id) REFERENCES objects(project,kind,id));
`;
const idok=x=>typeof x==='string'&&/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$/.test(x);
const valid=(x,msg='invalid reference')=>{if(!idok(x))throw new Error(msg);return x;};
const harmlessDisplay=x=>typeof x==='string'&&x.trim().length>0&&x.length<=150&&!/[\\/\x00-\x1f]/.test(x);
const notFound=()=>{throw new Error('not found');};
const ensure=(ok,msg)=>{if(!ok)throw new Error(msg);};
const idOf=stat=>stat.ino>0n?String(stat.dev)+':'+String(stat.ino):null;
const stampOf=stat=>String(stat.size)+':'+String(stat.mtimeNs);
const inside=(base,candidate)=>{const r=path.relative(base,candidate);return r!==''&&!path.isAbsolute(r)&&r!=='..'&&!r.startsWith('..'+path.sep);};
function pieces(rel){
 if(typeof rel!=='string'||rel.length>300||path.isAbsolute(rel))throw new Error('invalid relative file');
 const parts=rel.split(/[\\/]/);
 if(parts.some(p=>!p||p==='.'||p==='..'||/[\x00-\x1f:<>|?*"\\]/.test(p)||/[. ]$/.test(p)||/^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)/i.test(p)))throw new Error('invalid relative file');
 return parts;
}
function inspect(root,rel){
 try{
  const baseReal=fs.realpathSync.native(root.base), bs=fs.statSync(baseReal,{bigint:true});
  if(!bs.isDirectory()||idOf(bs)!==root.sig||path.relative(root.base,baseReal)!=='')return null;
  let p=baseReal;
  for(const part of pieces(rel)){
   p=path.join(p,part);
   const s=fs.lstatSync(p,{bigint:true});
   if(s.isSymbolicLink())return null;
  }
  const real=fs.realpathSync.native(p);
  if(!inside(baseReal,real))return null;
  const s=fs.statSync(real,{bigint:true});
  const identity=idOf(s);
  if(!s.isFile()||!identity)return null;
  return {rel:path.relative(baseReal,real),identity,stamp:stampOf(s)};
 }catch(e){if(e.message==='invalid relative file')throw e;return null;}
}
export function openFileRefs(dbPath,{readOnly=false}={}){
 const db=new DatabaseSync(dbPath,{readOnly});
 db.exec('PRAGMA busy_timeout=5000;');
 if(!readOnly)db.exec(schema);
 const get=(q,...a)=>db.prepare(q).get(...a), all=(q,...a)=>db.prepare(q).all(...a), run=(q,...a)=>db.prepare(q).run(...a);
 const tx=f=>{db.exec('BEGIN IMMEDIATE');try{const r=f();db.exec('COMMIT');return r;}catch(e){db.exec('ROLLBACK');throw e;}};
 function node(actor,n,write=false){
  const a=get('SELECT write FROM object_acl WHERE project=? AND kind=? AND id=? AND role=?',n.projectId,n.kind,n.objectId,actor);
  if(!a||(write&&a.write!==1))notFound();
  return n;
 }
 function rootFor(actor,rootId,write=false){
  const r=get('SELECT r.*,a.write FROM roots r JOIN root_acl a ON a.root_id=r.id AND a.role=? WHERE r.id=? AND r.active=1',actor,rootId);
  if(!r||(write&&r.write!==1))notFound();
  return r;
 }
 function canRoot(actor,id){
  return Boolean(get('SELECT 1 FROM roots r JOIN root_acl a ON a.root_id=r.id AND a.role=? WHERE r.id=? AND r.active=1',actor,id));
 }
 function canLink(actor,f){
  return Boolean(get('SELECT 1 FROM links l JOIN object_acl a ON l.project=a.project AND l.kind=a.kind AND l.object_id=a.id AND a.role=? WHERE l.file_id=? LIMIT 1',actor,f));
 }
 function getFile(fileId){const f=get('SELECT f.*,g.project,g.current_file FROM files f JOIN version_groups g ON f.group_id=g.id WHERE f.id=?',fileId);if(!f)notFound();return f;}
 function addObject(actor,n,grants) {
  if(actor!=='policy-admin')notFound();
  ensure(['project','line','task'].includes(n.kind),'invalid object kind');
  tx(()=>{run('INSERT INTO objects VALUES (?,?,?)',valid(n.projectId),n.kind,valid(n.objectId));
   for(const [r,w] of Object.entries(grants))run('INSERT INTO object_acl VALUES (?,?,?,?,?)',n.projectId,n.kind,n.objectId,valid(r),w?1:0);});
 }
 function allowRoot(actor,{id,projectId,base,grants}) {
  if(actor!=='policy-admin')notFound();
  ensure(path.isAbsolute(base),'allowed root requires an absolute directory');
  const real=fs.realpathSync.native(base), st=fs.statSync(real,{bigint:true});
  ensure(st.isDirectory()&&idOf(st),'stable root identity unavailable');
  tx(()=>{for(const known of all('SELECT base FROM roots'))ensure(path.relative(known.base,real)!==''&&!inside(known.base,real)&&!inside(real,known.base),'overlapping approved root');
   run('INSERT INTO roots VALUES (?,?,?,?,1)',valid(id),valid(projectId),real,idOf(st));
   for(const [r,w] of Object.entries(grants))run('INSERT INTO root_acl VALUES (?,?,?)',id,valid(r),w?1:0);});
 }
 function createGroup(actor,n,{topic}){
  node(actor,n,true);
  ensure(harmlessDisplay(topic),'invalid topic');
  const groupId=randomUUID();
  run('INSERT INTO version_groups VALUES (?,?,?,NULL,?,?)',groupId,n.projectId,topic.trim(),n.kind,n.objectId);
  return {groupId};
 }
 function planRegister(actor,n,{groupId,rootId,rel,label,version}){
  node(actor,n,true);
  const root=rootFor(actor,rootId,true),group=get('SELECT * FROM version_groups WHERE id=?',groupId);
  if(!group||root.project!==n.projectId||group.project!==n.projectId)notFound();
  node(actor,{projectId:group.project,kind:group.anchor_kind,objectId:group.anchor_id},true);
  ensure(harmlessDisplay(label),'invalid label');
  valid(version,'invalid version');pieces(rel);
  const sample=inspect(root,rel);
  if(!sample)notFound();
  const found=get('SELECT * FROM files WHERE group_id=? AND version=?',groupId,version);
  if(found){
   if(found.root_id===rootId&&found.rel===sample.rel&&found.identity===sample.identity&&found.stamp===sample.stamp&&found.label===label.trim()&&
      get('SELECT 1 FROM links WHERE file_id=? AND project=? AND kind=? AND object_id=?',found.id,n.projectId,n.kind,n.objectId))return {existing:found.id};
   throw new Error('version conflict');
  }
  if(get('SELECT 1 FROM files WHERE root_id=? AND (identity=? OR rel=?)',rootId,sample.identity,sample.rel))throw new Error('reference conflict');
  return {sample};
 }
 function register(actor,n,args){
  return tx(()=>{
   const plan=planRegister(actor,n,args);
   if(plan.existing)return {fileId:plan.existing,changed:false};
   const {groupId,rootId,label,version}=args, sample=plan.sample;
   const fileId=randomUUID();
   run('INSERT INTO files VALUES (?,?,?,?,?,?,?,?)',fileId,groupId,rootId,label.trim(),version,sample.rel,sample.identity,sample.stamp);
   run('INSERT INTO links VALUES (?,?,?,?)',fileId,n.projectId,n.kind,n.objectId);
   return {fileId,changed:true};
  });
 }
 function link(actor,n,fileId){
  node(actor,n,true);
  const f=getFile(fileId);
  rootFor(actor,f.root_id,true);
  if(f.project!==n.projectId||!canLink(actor,fileId))notFound();
  run('INSERT INTO links VALUES (?,?,?,?) ON CONFLICT DO NOTHING',fileId,n.projectId,n.kind,n.objectId);
 }
 function setCurrent(actor,n,fileId){
  node(actor,n,true);
  const f=getFile(fileId),root=rootFor(actor,f.root_id,true);
  if(f.project!==n.projectId||!get('SELECT 1 FROM links WHERE file_id=? AND project=? AND kind=? AND object_id=?',fileId,n.projectId,n.kind,n.objectId))notFound();
  const group=get('SELECT anchor_kind,anchor_id FROM version_groups WHERE id=?',f.group_id);
  node(actor,{projectId:f.project,kind:group.anchor_kind,objectId:group.anchor_id},true);
  ensure(statusOf(f,root)==='available','file is not available');
  run('UPDATE version_groups SET current_file=? WHERE id=?',fileId,f.group_id);
 }
 function statusOf(f,root){
  const s=inspect(root,f.rel);
  if(!s||s.identity!==f.identity)return 'needs_relink';
  return f.stamp===s.stamp?'available':'changed';
 }
 function relink(actor,n,fileId,newRelative){
  node(actor,n,true);
  const f=getFile(fileId),root=rootFor(actor,f.root_id,true);
  if(f.project!==n.projectId||!get('SELECT 1 FROM links WHERE file_id=? AND project=? AND kind=? AND object_id=?',fileId,n.projectId,n.kind,n.objectId))notFound();
  const s=inspect(root,newRelative);
  ensure(s&&s.identity===f.identity&&s.stamp===f.stamp,'identity not confirmed');
  run('UPDATE files SET rel=? WHERE id=?',s.rel,fileId);
  return {fileId,state:'available'};
 }
 function list(actor,n){
  node(actor,n);
  const rows=all(`SELECT f.*,g.topic,g.current_file FROM links l JOIN files f ON l.file_id=f.id JOIN version_groups g ON f.group_id=g.id
   JOIN roots r ON f.root_id=r.id AND r.project=l.project AND r.active=1 JOIN root_acl a ON r.id=a.root_id AND a.role=?
   WHERE l.project=? AND l.kind=? AND l.object_id=? ORDER BY g.id,f.version`,actor,n.projectId,n.kind,n.objectId);
  const groups=new Map();
  for(const f of rows){
   const root=rootFor(actor,f.root_id);
   if(!groups.has(f.group_id))groups.set(f.group_id,{groupId:f.group_id,topic:f.topic,versions:[]});
   groups.get(f.group_id).versions.push({fileId:f.id,version:f.version,label:f.label,state:statusOf(f,root),current:f.current_file===f.id});
  }
  return {groups:[...groups.values()]};
 }
 function reverse(actor,fileId){
  const f=getFile(fileId);
  if(!canRoot(actor,f.root_id)||!canLink(actor,fileId))notFound();
  const rows=all(`SELECT l.project AS projectId,l.kind,l.object_id AS objectId FROM links l JOIN object_acl a ON l.project=a.project AND l.kind=a.kind AND l.object_id=a.id AND a.role=?
   WHERE l.file_id=? AND l.project=? ORDER BY l.kind,l.object_id`,actor,fileId,f.project);
  return {fileId,links:rows.map(r=>({...r}))};
 }
 function revokeRoot(actor,id){
  if(actor!=='policy-admin')notFound();
  const res=run('UPDATE roots SET active=0 WHERE id=? AND active=1',id);
  if(!res.changes)notFound();
  return {state:'revoked'};
 }
 function organize(actor,items,{apply=false}={}){
  ensure(Array.isArray(items)&&items.length>0&&items.length<=25,'manifest must have 1–25 references');
  const planned=new Set();
  return {mode:apply?'apply':'dry-run',results:items.map((entry,i)=>{
   try{
    const n=entry.object, f=entry.file;
    ensure(n&&f&&typeof n==='object'&&typeof f==='object','invalid manifest entry');
    if(apply){const r=register(actor,n,f);return {entry:i+1,status:r.changed?'indexed':'unchanged',fileId:r.fileId};}
    const r=planRegister(actor,n,f);
    if(!r.existing){
     const keys=[JSON.stringify([f.groupId,f.version]),JSON.stringify([f.rootId,r.sample.identity])];
     if(keys.some(k=>planned.has(k)))throw new Error('manifest duplicate');
     keys.forEach(k=>planned.add(k));
    }
    return r.existing?{entry:i+1,status:'unchanged',fileId:r.existing}:{entry:i+1,status:'would-index'};
   }catch(e){
    const reason=['invalid manifest entry','not found','version conflict','reference conflict','invalid relative file','invalid label','invalid version','manifest duplicate'].includes(e.message)?e.message:'index operation failed';
    return {entry:i+1,status:'rejected',reason};
   }
  })};
 }
 return {addObject,allowRoot,createGroup,register,organize,link,setCurrent,list,reverse,relink,revokeRoot,close:()=>db.close()};
}
