'use strict';
const path=require('node:path'),{randomUUID}=require('node:crypto');
const {checkSpec}=require('./file-io.cjs');
const blank=()=>({edits:[],removedColumns:[]});
function combine(old,cells=[],removed=[]){
 const gone=new Set([...old.removedColumns,...removed]);
 const map=new Map();for(const cell of [...old.edits,...cells])if(!gone.has(cell.column))map.set(JSON.stringify([cell.row,cell.column]),cell);
 return {edits:[...map.values()],removedColumns:[...gone]};
}
function viewSpec(s){
 if(s==null)return null;
 // A partially mapped chart can be backed up and completed later.
 if(s.kind==='multiX')checkSpec({...s,x:s.x||'?',x2:s.x2||'?',y:s.y||'?'});
 else checkSpec(s);
 return s;
}
function remap(spec,cols){
 if(!spec)return null;const r={...spec};
 for(const k of ['x','x2','y','y2','z','group'])if(r[k]&&!cols.includes(r[k]))r[k]='';
 if(Array.isArray(r.ys))r.ys=r.ys.filter(c=>cols.includes(c));
 return r;
}
class Session{
 constructor(worker,store,onSource){this.worker=worker;this.store=store;this.onSource=onSource;this.active=null;this.ready=false;this.names=[];this.tail=Promise.resolve();}
 run(fn){const p=this.tail.then(fn);this.tail=p.catch(()=>{});return p;}
 guard(id){if(!this.active||this.active.dataset.dataId!==id)throw Error('数据源已切换，请重新打开当前数据表。');return this.active;}
 async readEntry(e,oldId){
   if(!e?.base){await this.worker.call({op:'clear'});this.active=null;this.names=[];return;}
   const meta=await this.store.meta(e.base);
   const t=await this.worker.call({op:'loadTableSnapshot',path:this.store.file(e.base,'.jsonl.gz'),...e.delta});
   const dataset={...t,name:e.name,dataId:oldId||randomUUID(),notice:''};
   if(meta.importedSpec)dataset.importedSpec=meta.importedSpec;
   this.active={...meta,entry:e,dataset};this.names=[];this.onSource(meta.source);
 }
 async init(){
   if(!this.ready){const entries=await this.store.init();if(entries.length)await this.readEntry(entries[0]);this.ready=true;}
 }
 state(){return {available:!!this.store.state?.length,dataset:this.active?.dataset||null,spec:this.active?.entry?.spec||null};}
 async rollback(err,old){
   try{await this.readEntry(old?.entry,old?.dataset.dataId);}catch(e){this.active=null;this.ready=false;throw Error(err.message+'；恢复上次自动备份也失败：'+e.message);}
   throw err;
 }
 async load(source,options,notice,spec,changes,stamp,trustedFig=false){
   await this.init();const old=this.active;const project=changes||blank();
   const data=await this.worker.call({op:'load',source,options,edits:project.edits,removedColumns:project.removedColumns,trustedFig});const meta={source,options,stamp};
   if(data.importedSpec)meta.importedSpec=data.importedSpec;
   try{
     const base=await this.store.base(meta,p=>this.worker.call({op:'saveTableSnapshot',path:p}));
     const name=source.path?path.basename(source.path):source.sample?'内置示例':'粘贴的数据';
     const entry=await this.store.update({base,delta:blank(),project,count:data.count,name,spec:viewSpec(spec||data.importedSpec),reason:'载入工作表'});
     const dataset={...data,name,notice,dataId:randomUUID()};this.active={...meta,dataset,entry};this.names=[];this.onSource(source);return dataset;
   }catch(e){return this.rollback(e,old);}
 }
 async view(id,spec){
   const a=this.guard(id),s=viewSpec(spec);
   if(JSON.stringify(s)!==JSON.stringify(a.entry.spec))a.entry=await this.store.update({...a.entry,spec:s},true);
   return true;
 }
 async change(id,spec,cells,removed){
   const a=this.guard(id);
   if(removed&&removed.length===a.dataset.columns.length&&new Set(removed).size===removed.length&&removed.every(c=>a.dataset.columns.includes(c)))return this.clear(id,spec);
   if(spec)await this.view(id,spec);
   const t=await this.worker.call(removed?{op:'removeColumns',columns:removed}:{op:'editCells',edits:cells});
   try{
     const old=a.entry;
     const entry=await this.store.update({...old,reason:removed?'移除字段':'应用数据修改',
       delta:combine(old.delta,cells,removed),project:combine(old.project,cells,removed),
       spec:removed?remap(old.spec,t.columns):old.spec});
     a.dataset={...a.dataset,...t,notice:removed?'字段已移除。':'已应用修改并自动备份。'};a.entry=entry;this.names=[];
     return removed?this.state():a.dataset;
   }catch(e){return this.rollback(e,a);}
 }
 async clear(id,spec){
   const a=this.guard(id);if(spec)await this.view(id,spec);
   await this.worker.call({op:'clear'});try{
     await this.store.update({base:null,name:'空工作区',count:0,spec:null,reason:'清空工作区'});
     this.active=null;this.names=[];return this.state();
   }catch(e){return this.rollback(e,a);}
 }
 async restore(id,spec){
   await this.init();const e=this.store.state.find(r=>r.id===id);
   if(!e?.base)throw Error('没有找到该数据备份。');const old=this.active;
   if(old&&spec)await this.view(old.dataset.dataId,spec);
   await this.readEntry(e);
   try{this.active.entry=await this.store.update({...e,reason:'恢复历史备份'});return this.state();}
   catch(err){return this.rollback(err,old);}
 }
 async list(){await this.init();return (await this.store.list()).slice(1).filter(e=>e.count>0);}
}
module.exports={Session,blank};
