import { readFileSync } from 'node:fs';
import { openFileRefs } from './file-refs.mjs';
// Isolated only: the local operator picks test roles. This is not an authentication layer.
const [db,role,op,input,option]=process.argv.slice(2);
const usage='node cli.mjs DB ROLE bootstrap|group|register|link|current|view|reverse|relink|revoke|organize INPUT [--apply]';
function parse(p){return JSON.parse(readFileSync(p,'utf8').replace(/^\uFEFF/,''));}
let api;
try{
 if(!db||!role||!op||!input||(option&&(op!=='organize'||option!=='--apply')))throw new Error(usage);
 api=openFileRefs(db,{readOnly:['view','reverse'].includes(op)||(op==='organize'&&option!=='--apply')});
 let r,d;
 switch(op){
  case 'bootstrap':
   d=parse(input);for(const entry of d.objects)api.addObject(role,entry.object,entry.grants);
   for(const root of d.roots)api.allowRoot(role,root);r={ok:true};break;
  case 'group':d=parse(input);r=api.createGroup(role,d.object,d.group);break;
  case 'register':d=parse(input);r=api.register(role,d.object,d.file);break;
  case 'link':d=parse(input);api.link(role,d.object,d.fileId);r={fileId:d.fileId,linked:true};break;
  case 'current':d=parse(input);api.setCurrent(role,d.object,d.fileId);r={fileId:d.fileId,current:true};break;
  case 'view':r=api.list(role,parse(input));break;
  case 'reverse':r=api.reverse(role,input);break;
  case 'relink':d=parse(input);r=api.relink(role,d.object,d.fileId,d.newRelative);break;
  case 'revoke':r=api.revokeRoot(role,input);break;
  case 'organize':
   d=parse(input);r=api.organize(role,d,{apply:option==='--apply'});
   if(r.results.some(e=>e.status==='rejected'))process.exitCode=3;
   break;
  default:throw new Error(usage);
 }
 console.log(JSON.stringify(r,null,2));
}catch(e){
 console.error(e.message===usage?usage:/^(?:not found|invalid |identity not confirmed|file is not available|version conflict|reference conflict|overlapping approved root|stable root identity unavailable|allowed root requires)/.test(e.message)?e.message:'index operation failed');
 process.exitCode=1;
}finally{api?.close();}
