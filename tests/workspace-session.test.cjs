'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {once}=require('node:events');
const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const {Session}=require('../workspace-session.cjs');
const {WorkspaceStore}=require('../workspace-store.cjs');
const WorkerClient=require('../worker-client.cjs');
const runFile=promisify(execFile);
const ROWS=143, tail=ROWS-1;
const raw='depth,signal,pressure,site\n'+Array.from({length:ROWS},(_,i)=>[i,i+10,i+20,'G01'].join(',')).join('\n')+'\n';
const spec={kind:'multiX',x:'depth',x2:'pressure',y:'signal',group:'site',style:{legendAliases:{'G01 · depth':'Field run'}}};
const reduced={...spec,x2:''};

async function phase(name,base){
  const rawPath=path.join(base,'instrument.csv'),archived=path.join(base,'relocated.csv');
  const worker=new WorkerClient(),store=new WorkspaceStore(path.join(base,'backups'));
  const session=new Session(worker,store,()=>{});
  const page=async()=>{const p=await worker.call({op:'tablePage',offset:tail,limit:1});return p.rows[0];};
  try{
    await session.init();
    if(name==='edit'){
      assert.equal(session.state().available,false);
      await fs.writeFile(rawPath,raw,{flag:'wx'});
      const ds=await session.load({path:rawPath},{header:true},'',spec);
      const result=await session.change(ds.dataId,spec,[{row:tail,column:'signal',value:'431.5'}]);
      assert.equal(result.count,ROWS);assert.deepEqual(await page(),[tail,431.5,tail+20,'G01']);
      await session.change(ds.dataId,spec,[],['pressure']);assert.deepEqual(session.state().spec,reduced);
      assert.equal(await fs.readFile(rawPath,'utf8'),raw);
      // No .sciplot file is saved here. Later sessions cannot find the original at its linked path.
      await fs.rename(rawPath,archived);
    }else if(name==='reopen-and-clear'){
      assert.deepEqual(session.state().dataset.columns,['depth','signal','site']);
      assert.deepEqual(session.state().spec,reduced);
      assert.deepEqual(await page(),[tail,431.5,'G01']);
      const before=await session.list(),id=session.state().dataset.dataId;
      // Exercise the compensation path after an edit reached Python but before the new index is committed.
      const writeVersion=store.update;
      try{
        store.update=async()=>{throw new Error('injected index write failure');};
        await assert.rejects(session.change(id,reduced,[{row:tail,column:'signal',value:'-123'}]),/injected index write failure/);
      }finally{store.update=writeVersion;}
      assert.equal(session.state().dataset.dataId,id);assert.deepEqual(await page(),[tail,431.5,'G01']);
      assert.deepEqual(await session.list(),before);
      await session.clear(id,reduced);assert.equal(session.state().dataset,null);
    }else if(name==='recover'){
      assert.deepEqual(session.state(),{available:true,dataset:null,spec:null});
      const history=await session.list();assert.ok(history.length>1);
      const beforeClear=history.find(e=>e.reason==='移除字段'),beforeRemoval=history.find(e=>e.reason==='应用数据修改');
      assert.ok(beforeClear?.id);assert.ok(beforeRemoval?.id);
      const reducedVersion=await session.restore(beforeClear.id,null);
      assert.deepEqual(reducedVersion.dataset.columns,['depth','signal','site']);assert.deepEqual(reducedVersion.spec,reduced);
      assert.deepEqual(await page(),[tail,431.5,'G01']);
      const fullVersion=await session.restore(beforeRemoval.id,reduced);
      assert.deepEqual(fullVersion.dataset.columns,['depth','signal','pressure','site']);
      assert.deepEqual(fullVersion.spec,spec);assert.deepEqual(await page(),[tail,431.5,tail+20,'G01']);
    }else if(name==='verify-recovery'){
      assert.deepEqual(session.state().spec,spec);assert.equal(session.state().dataset.count,ROWS);
      assert.deepEqual(await page(),[tail,431.5,tail+20,'G01']);
    }else throw Error('Unknown test phase: '+name);
    if(name!=='edit'){
      await assert.rejects(fs.stat(rawPath),e=>e.code==='ENOENT');
      assert.equal(await fs.readFile(archived,'utf8'),raw);
    }
  }finally{
    if(worker.child){const done=once(worker.child,'close');worker.close();await done;}
  }
}

if(process.argv[2]==='--workspace-test-phase'){
  phase(process.argv[3],process.argv[4]).catch(e=>{console.error(e);process.exitCode=1;});
}else{
  require('node:test').test('fresh Node and Python processes recover edited rows, removed fields, cleared and prior versions without raw file',async()=>{
    const dir=await fs.mkdtemp(path.join(os.tmpdir(),'sciplot-fresh-session-'));
    try{
      for(const stage of ['edit','reopen-and-clear','recover','verify-recovery'])
        await runFile(process.execPath,[__filename,'--workspace-test-phase',stage,dir],{windowsHide:true,timeout:90_000});
    }finally{
      const backups=path.join(dir,'backups');
      for(const f of await fs.readdir(backups).catch(()=>[]))await fs.unlink(path.join(backups,f));
      await fs.rmdir(backups).catch(e=>{if(e.code!=='ENOENT')throw e;});
      for(const f of ['instrument.csv','relocated.csv'])await fs.unlink(path.join(dir,f)).catch(e=>{if(e.code!=='ENOENT')throw e;});
      await fs.rmdir(dir);
    }
  });
}
