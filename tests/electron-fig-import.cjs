'use strict';
// Opt-in regression for trusted, local reference figures; use an isolated user-data directory.
const {dialog}=require('electron');
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const assert=require('node:assert/strict');
module.exports=async function(win, inputs, log){
  const out=await fs.mkdtemp(path.join(os.tmpdir(),'sciplot-fig-gui-'));
  const exec=code=>win.webContents.executeJavaScript(code);
  const click=id=>exec('document.querySelector('+JSON.stringify(id)+').click()');
  const api=(name,...args)=>exec('window.studio['+JSON.stringify(name)+'](...'+JSON.stringify(args)+')');
  async function wait(check,ms=20000){
    const end=Date.now()+ms;
    while(Date.now()<end){
      if(await exec(check))return;
      const err=await exec("document.querySelector('.dialog-error')?.textContent||''");
      if(err)throw Error(err);
      await new Promise(r=>setTimeout(r,200));
    }
    throw Error('Timeout: '+check+' / '+await exec("document.querySelector('#status').textContent+' / '+document.querySelector('#previewEmpty').textContent"));
  }
  const rendered="document.querySelector('#previewStatus').textContent.includes('预览已更新') && !document.querySelector('#preview').hidden && document.querySelector('#preview').naturalWidth>0";
  const hash=async p=>crypto.createHash('sha256').update(await fs.readFile(p)).digest('hex');
  let file, save, accept=true;
  dialog.showOpenDialog=async()=>({canceled:false,filePaths:[file]});
  dialog.showSaveDialog=async()=>({canceled:false,filePath:save});
  dialog.showMessageBox=async()=>({response:accept?1:0});
  await wait(rendered,60000);
  file=inputs[0];const old=(await api('workspaceState')).dataset.dataId;
  accept=false;assert.equal(await api('importFigData','native'),null);
  assert.equal((await api('workspaceState')).dataset.dataId,old);accept=true;
  for(const [i,input] of inputs.entries()){
    file=input;const before=await hash(file);
    await click('#openFig');
    assert.equal(await exec("document.querySelector('#dialogBody select').value"),'import');
    await click('#dialogBody .dialog-actions button.primary');
    await wait("!document.querySelector('#dialog').open && document.querySelector('#sourceName').textContent==="+JSON.stringify(path.basename(file)),300000);
    await wait(rendered,60000);
    const s=await api('workspaceState'), ds=s.dataset;
    assert.equal(s.spec.kind,'importedFig');assert.ok(ds.count>1);
    assert.ok(ds.columns.includes('x')&&ds.columns.includes('y'));
    const axes=s.spec.scene.axes, objects=axes.reduce((n,a)=>n+a.series.length,0);
    assert.ok(objects>0);
    if(process.env.SCIPLOT_FIG_QA_ORACLE){
      const expected=JSON.parse(await fs.readFile(path.join(process.env.SCIPLOT_FIG_QA_ORACLE,'reference-'+(i+1)+'.json'),'utf8'));
      assert.equal(axes.length,expected.axes);
      const totals=await exec(`(async()=>{
        const ds=(await window.studio.workspaceState()).dataset, out=new Map();
        for(let n=0;n<ds.count;n+=500){
          const p=await window.studio.tablePage(ds.dataId,n,500);
          const ix=p.columns.indexOf('x'), iy=p.columns.indexOf('y'), ik=p.columns.indexOf('series_id');
          for(const r of p.rows){const a=r[ix],b=r[iy];if(!Number.isFinite(a)||!Number.isFinite(b))continue;
            const s=out.get(r[ik])||[0,0,0];s[0]++;s[1]+=a;s[2]+=b;out.set(r[ik],s);}
        }
        return [...out.values()];
      })()`);
      const same=(a,b)=>Math.abs(a-b)<1e-7*(1+Math.abs(b));
      for(const s of expected.series){
        const j=totals.findIndex(t=>t[0]===s.finite&&same(t[1],s.sum_x)&&same(t[2],s.sum_y));
        assert.ok(j>=0,'worksheet differs from MATLAB: '+JSON.stringify(s));
        totals.splice(j,1);
      }
    }
    await click('#styleTab');await wait("!!document.querySelector('#stylePanel select')");
    const report={file:path.basename(file),axes:axes.length,objects,rows:ds.count,warnings:s.spec.scene.warnings||[]};
    log.log('FIG_GUI '+JSON.stringify(report));
    const image=(await exec("document.querySelector('#preview').src")).split(',')[1];
    await fs.writeFile(path.join(out,'preview-'+i+'.png'),Buffer.from(image,'base64'));
    if(i===0){
      // A saved project links back to the FIG, never to the temporary decoded scene.
      save=path.join(out,'paper.sciplot');await api('saveProject',s.spec);
      const doc=JSON.parse(await fs.readFile(save,'utf8'));assert.ok(doc.options.nativeFig);assert.equal(doc.spec.kind,'importedFig');
      assert.equal(path.resolve(out,doc.source.path),path.resolve(file));
      const beforeEdit=await api('tablePage',ds.dataId,0,1);
      const col=beforeEdit.columns.indexOf('y'), row=beforeEdit.rows[0];
      if(typeof row[col]==='number'){
        await api('editCells',ds.dataId,[{row:0,column:'y',value:String(row[col]+1)}],s.spec);
        assert.equal((await api('tablePage',ds.dataId,0,1)).rows[0][col],row[col]+1);
      }
    }
    for(const ext of ['png','svg','pdf','tiff']){
      save=path.join(out,'fig-'+i+'.'+ext);await api('exportPlot',{...s.spec,style:{...s.spec.style,dpi:150}},ext);
      assert.ok((await fs.stat(save)).size>100);
    }
    if(i===1){
      await click('#export');
      const options=await exec("Array.from(document.querySelector('#dialogBody select').options,o=>o.value)");
      for(const fmt of ['png','tiff','svg','pdf'])assert.ok(options.includes(fmt));
      for(const fmt of ['svg','tiff']){
        await exec("(()=>{const f=document.querySelector('#dialogBody select');f.value="+JSON.stringify(fmt)+";f.dispatchEvent(new Event('change'));})()");
        if(fmt==='tiff')save=path.join(out,'from-dialog.tiff');
      }
      await click('#dialogBody .dialog-actions button.primary');
      await wait("!document.querySelector('#dialog').open",120000);
      assert.ok((await fs.stat(save)).size>100);
    }
    assert.equal(await hash(file),before);
    await click('#mappingTab');
  }
  log.log('FIG_QA_OUTPUT '+out);
};
