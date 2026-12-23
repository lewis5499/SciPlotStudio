'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID}=require('node:crypto');
const {writeOutput}=require('./file-io.cjs');
const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const KEEP=12;

// Each imported table is compressed once. Later versions share that base and
// contain only cell overrides, removed fields and the view specification.
class WorkspaceStore{
 constructor(dir){this.dir=dir;this.state=null;}
 file(id,ext){if(!uuid.test(id))throw Error('无效备份编号。');return path.join(this.dir,id+ext);}
 async init(){
   if(this.state)return this.state;
   await fs.mkdir(this.dir,{recursive:true});let failed=false;
   for(const name of ['index.json','previous.json']){
     try{const doc=JSON.parse(await fs.readFile(path.join(this.dir,name),'utf8'));
       if(doc.version!==1||!Array.isArray(doc.entries)||!doc.entries.every(e=>uuid.test(e.id)&&(!e.base||uuid.test(e.base))))throw Error('备份目录损坏');
       this.state=doc.entries;return this.state;
     }catch(e){if(e.code!=='ENOENT')failed=true;}
   }
   if(failed)throw Error('无法读取工作区备份目录。现有备份未被覆盖。');
   this.state=[];return this.state;
 }
 async base(meta,writer){
   await this.init();const id=randomUUID(),snapshot=this.file(id,'.jsonl.gz'),metadata=this.file(id,'.source.json');
   try{await writer(snapshot);await fs.writeFile(metadata,JSON.stringify(meta),{encoding:'utf8',flag:'wx'});return id;}
   catch(e){await fs.unlink(snapshot).catch(()=>{});await fs.unlink(metadata).catch(()=>{});throw e;}
 }
 async meta(id){return JSON.parse(await fs.readFile(this.file(id,'.source.json'),'utf8'));}
 async update(entry,replace=false){
   const old=await this.init(),head={...entry,id:replace&&old.length?old[0].id:randomUUID(),createdAt:new Date().toISOString()};
   const next=[head,...old.slice(replace?1:0)].slice(0,KEEP);
   const index=path.join(this.dir,'index.json'),prev=path.join(this.dir,'previous.json');
   let prior=[];try{prior=JSON.parse(await fs.readFile(prev,'utf8')).entries||[];}catch{}
   const save=(dest,entries)=>writeOutput(dest,[],tmp=>fs.writeFile(tmp,JSON.stringify({version:1,entries}),'utf8'));
   if(old.length)await save(prev,old);
   await save(index,next);this.state=next;
   const live=new Set([...next,...old].map(e=>e.base));
   for(const id of new Set(prior.map(e=>e.base)))if(id&&uuid.test(id)&&!live.has(id)){
     await fs.unlink(this.file(id,'.jsonl.gz')).catch(()=>{});await fs.unlink(this.file(id,'.source.json')).catch(()=>{});
   }
   return head;
 }
 async list(){return (await this.init()).map(({id,createdAt,reason,name,count})=>({id,createdAt,reason,name,count}));}
}
module.exports={WorkspaceStore};
