'use strict';
const {fork}=require('node:child_process'), {once}=require('node:events');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const assert=require('node:assert/strict');
const {createSmokeLog}=require('./smoke-log.cjs');

if(process.argv[2]==='--writer'){
  const logger=createSmokeLog({userData:process.argv[3]});
  process.once('message',()=>{
    const forwarded=[logger.log('FIG_GUI pipe check'),logger.error('SCIPLOT_UI_FAILED test diagnostic'),
                     logger.log('SCIPLOT_UI_OK')];
    process.send({forwarded},()=>process.disconnect());
  });
  process.send('ready');
}else{
  const test=require('node:test');
  for(const closed of [false,true]){
    test(closed?'both OS pipes closed before first write: disk log survives without crash':
                'attached OS pipes still receive the original diagnostic lines',async t=>{
      const profile=fs.mkdtempSync(path.join(os.tmpdir(),'sciplot-output-test-'));
      t.after(()=>fs.rmSync(profile,{recursive:true,force:true}));
      const c=fork(__filename,['--writer',profile],{stdio:['ignore','pipe','pipe','ipc'],windowsHide:true});
      t.after(()=>{if(c.exitCode===null)c.kill();});
      const end=once(c,'exit');
      assert.equal((await once(c,'message'))[0],'ready');
      const text=[[],[]];
      const streams=[c.stdout,c.stderr];
      if(closed){
        await Promise.all(streams.map(s=>{const close=once(s,'close');s.destroy();return close;}));
      }else{
        streams.forEach((s,i)=>s.on('data',b=>text[i].push(b)));
      }
      const response=once(c,'message');c.send('write');
      const [{forwarded}]=await response;
      assert.deepEqual(await end,[0,null]);
      assert.deepEqual(forwarded,[!closed,!closed,!closed]);
      const log=fs.readFileSync(path.join(profile,'sciplot-smoke.log'),'utf8');
      assert.equal(log,'FIG_GUI pipe check\nSCIPLOT_UI_FAILED test diagnostic\nSCIPLOT_UI_OK\n');
      if(!closed){
        assert.equal(Buffer.concat(text[0]).toString(),'FIG_GUI pipe check\nSCIPLOT_UI_OK\n');
        assert.equal(Buffer.concat(text[1]).toString(),'SCIPLOT_UI_FAILED test diagnostic\n');
      }
    });
  }
  test('an unrelated sink error is not swallowed after the disk write',t=>{
    const profile=fs.mkdtempSync(path.join(os.tmpdir(),'sciplot-output-test-'));
    t.after(()=>fs.rmSync(profile,{recursive:true,force:true}));
    const fd=fs.openSync(path.join(profile,'closed.txt'),'w');fs.closeSync(fd);
    const logger=createSmokeLog({userData:profile,stdout:{fd}});
    assert.throws(()=>logger.log('nonpipe failure'),{code:'EBADF'});
    assert.equal(fs.readFileSync(logger.location,'utf8'),'nonpipe failure\n');
  });
}
