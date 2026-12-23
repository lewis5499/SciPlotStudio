'use strict';
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict');
const {dialog}=require('electron');
module.exports=async function(win,log){
 if(process.env.SCIPLOT_FIG_QA_INPUTS)return require('./electron-fig-import.cjs')(win,JSON.parse(process.env.SCIPLOT_FIG_QA_INPUTS),log);
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'sciplot-e2e-'));
 const exec=code=>win.webContents.executeJavaScript(code);
 const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 async function until(condition,ms=45000){const limit=Date.now()+ms;while(Date.now()<limit){if(await exec(condition))return;await sleep(180);}throw Error('等待界面超时：'+condition+' / '+await exec("document.body.innerText.slice(-750)"));}
 const warns=[];win.webContents.on('console-message',(...args)=>{const d=args[1];if(d?.level==='error')warns.push(d.message);});
 let openTo='',saveTo='';dialog.showOpenDialog=async()=>({canceled:false,filePaths:[openTo]});dialog.showSaveDialog=async()=>({canceled:false,filePath:saveTo});dialog.showMessageBox=async()=>({response:1});
 async function capture(name){
   const folder=process.env.SCIPLOT_DESIGN_QA;if(!folder)return;
   await fs.mkdir(folder,{recursive:true});await win.webContents.capturePage();await sleep(320);
   const snap=await win.webContents.capturePage();assert.ok(!snap.isEmpty());await fs.writeFile(path.join(folder,name+'.png'),snap.toPNG());
 }
 const click=sel=>exec('document.querySelector('+JSON.stringify(sel)+').click()');
 const waitFor=sel=>until('!!document.querySelector('+JSON.stringify(sel)+')');
 const setControl=(sel,value,event='change')=>exec('(()=>{const c=document.querySelector('+JSON.stringify(sel)+');if(!c)throw Error("找不到控件:"+ '+JSON.stringify(sel)+');c.value='+JSON.stringify(value)+';c.dispatchEvent(new Event('+JSON.stringify(event)+',{bubbles:true}));})()');
 const api=(name,...args)=>exec('window.studio['+JSON.stringify(name)+'](...'+JSON.stringify(args)+')');
 const isClosed="!document.querySelector('#dialog').open";
 const drawn="document.querySelector('#previewStatus').textContent==='预览已更新' && !document.querySelector('#preview').hidden && document.querySelector('#preview').complete && document.querySelector('#preview').naturalWidth>0";
 const pageCell=(row,column)=>'textarea.table-cell[data-row="'+row+'"][data-column="'+column+'"]';
 const field=(action,col)=>'#fieldList .field-'+action+'[data-column="'+col+'"]';
 const files=['raw.csv','plot.png','plot.svg','plot.pdf','project.sciplot','raw.bin'];
 const n=237,input=path.join(dir,'raw.csv'),payload='x,y,z,group\n'+Array.from({length:n},(_,i)=>[i,i+1,(i+2)/100,i%2?'B':'A'].join(',')).join('\n')+'\n';
 async function endCell(column){await waitFor('#tableLast');await until("!document.querySelector('#tableLast').disabled");await click('#tableLast');const selector=pageCell(n-1,column);await waitFor(selector);return selector;}
 async function currentData(){return (await api('workspaceState')).dataset;}
 async function lastVal(column){const ds=await currentData(),p=await api('tablePage',ds.dataId,n-1,1);return p.rows[0][p.columns.indexOf(column)];}
 try{
   await waitFor('#import');await until("document.querySelector('.brand img')?.naturalWidth>0");
   await until(drawn+" || document.querySelector('#previewStatus').textContent==='工作区为空'");
   await capture('00-default');
   assert.equal(await exec("!!document.querySelector('#examples') || document.body.innerText.includes('载入绘图样例')"),false);
   const iconFolder=path.join(__dirname,'..','assets');
   const ico=await fs.readFile(path.join(iconFolder,'sciplot.ico'));assert.equal(ico.readUInt32LE(0),65536);assert.ok(ico.readUInt16LE(4)>=1);
   assert.equal(require('electron').nativeImage.createFromPath(path.join(iconFolder,'sciplot.png')).isEmpty(),false);
   await click('#about');await until("document.querySelector('#dialog').open && document.querySelector('.about-identity img')?.naturalWidth>0");
   assert.deepEqual(await exec("Array.from(document.querySelectorAll('.about-details dd'),d=>d.textContent)"),['© 2026 刘恒祯','lewis5499@outlook.com']);
   await click('#closeDialog');await until(isClosed);
   await fs.writeFile(input,payload);openTo=input;await click('#import');await waitFor('#dialogBody .dialog-actions button.primary');await click('#dialogBody .dialog-actions button.primary');
   await until(isClosed+" && document.querySelector('#sourceName').textContent==='raw.csv'");await until(drawn);
   const ds=await currentData();assert.equal(ds.count,n);assert.deepEqual(ds.columns,['x','y','z','group']);
   async function assertSourceAbove(){assert.ok(await exec("document.querySelector('#sourceName').getBoundingClientRect().bottom <= document.querySelector('#fieldList').getBoundingClientRect().top && !document.querySelector('.data-side').contains(document.querySelector('#sourceName')) && document.querySelector('#paste').getBoundingClientRect().right<=document.querySelector('.data-side').getBoundingClientRect().right+1 && document.documentElement.scrollWidth<=innerWidth+1"),'top source status, no horizontal overflow');}
   await assertSourceAbove();await capture('01-workspace');
   if(process.env.SCIPLOT_DESIGN_QA){const prev=win.getSize();win.setSize(960,690);await sleep(250);await assertSourceAbove();await capture('02-compact');win.setSize(...prev);await sleep(250);}
   await setControl('#kind','line');await setControl('#mappingFields select[data-role="x"]','x');
   await setControl('#mappingFields select[data-role="y"]','y');await setControl('#mappingFields select[data-role="group"]','');await until(drawn);
   const previewURL=()=>exec("(async()=>{const im=document.querySelector('#preview');await im.decode();return im.currentSrc})()");
   const originalPlot=await previewURL();

   // Exercise all rows through the visible table, not through the small source card snippet.
   await click('#table');const sel=await endCell('y');
   assert.equal(await exec('document.querySelector('+JSON.stringify(sel)+').value'),String(n));await capture('03-table');
   await setControl(sel,'99999','input');await click('#tableCancel');await until(isClosed);
   assert.equal(Number(await lastVal('y')),n,'cancel must discard cell drafts');
   await click(field('open','y'));await waitFor('#tableJumpRow');await setControl('#tableJumpRow',String(n),'input');await click('#tableJump');await waitFor(sel);
   await setControl(sel,'439.25','input');await click('#tableApply');await until(isClosed);
   assert.equal(Number(await lastVal('y')),439.25);assert.equal(await fs.readFile(input,'utf8'),payload);
   await until(drawn);assert.notEqual(await previewURL(),originalPlot,'applied cell must change the actual chart preview');await click('#table');await endCell('y');
   assert.equal(await exec('document.querySelector('+JSON.stringify(sel)+').value'),'439.25');
   await click('#tableCancel');await until(isClosed);

   // Select charts through the regular editor. Neither the test nor users need example buttons.
   await setControl('#kind','log');await until(drawn);
   await setControl('#kind','multiX');await setControl('#mappingFields select[data-role="x"]','x');
   await setControl('#mappingFields select[data-role="x2"]','z');await setControl('#mappingFields select[data-role="y"]','y');
   await setControl('#mappingFields select[data-role="group"]','');await until(drawn);
   const maps=()=>exec("Object.fromEntries(Array.from(document.querySelectorAll('#mappingFields select'),s=>[s.dataset.role,s.value]))");
   assert.deepEqual(await maps(),{x:'x',x2:'z',y:'y',group:''});
   if(process.env.SCIPLOT_DUALX_SMOKE_PNG){
     const filepath=process.env.SCIPLOT_DUALX_SMOKE_PNG,url=await exec("(async()=>{const im=document.querySelector('#preview');await im.decode();return im.currentSrc})()");
     await fs.writeFile(filepath.replace(/\.png$/i,'-preview.png'),Buffer.from(url.split(',')[1],'base64'));await sleep(450);
     const img=await win.webContents.capturePage();assert.ok(!img.isEmpty());await fs.writeFile(filepath,img.toPNG());
   }
   if(process.env.SCIPLOT_SMOKE_PNG){await sleep(400);const img=await win.webContents.capturePage();assert.ok(!img.isEmpty());await fs.writeFile(process.env.SCIPLOT_SMOKE_PNG,img.toPNG());}
   const spec={kind:'multiX',x:'x',x2:'z',y:'y',style:{width:12,height:8,dpi:150,x2label:'TOP AXIS',xlabel:'BOTTOM AXIS',x2Min:0,x2Max:10,textInterpreter:'mathtext',title:'$v^2$'}};
   for(const fmt of ['png','svg','pdf']){
     saveTo=path.join(dir,'plot.'+fmt);assert.equal(await api('exportPlot',spec,fmt),saveTo);
     const bytes=await fs.readFile(saveTo);assert.ok(bytes.length>500);
     if(fmt==='png')assert.equal(bytes[1],80);
     if(fmt==='svg'){for(const label of ['<svg','TOP AXIS','BOTTOM AXIS'])assert.ok(bytes.includes(Buffer.from(label)),label);}
     if(fmt==='pdf')assert.equal(bytes.subarray(0,4).toString(),'%PDF');
   }
   await click('#styleTab');await waitFor('#legendAliasEditor');await exec("document.querySelector('#legendAliasEditor').open=true");
   const legendField='#legendAliasEditor input[data-legend-name="x"]';
   await waitFor(legendField);await setControl(legendField,'Bottom trace');await until(drawn);
   await setControl('[data-style="xColor"]','#9f381a');await setControl('[data-style="x2Color"]','#165782');
   await setControl('[data-axis-hex="yColor"]','874D97');await click('[data-axis-reset="yColor"]');
   await click('[data-legend-visible="z"]');await until(drawn);
   assert.deepEqual(await api('legendNames'),['x','z']);assert.equal(await exec("document.querySelector('[data-legend-visible=z]').checked"),false);
   await exec("document.querySelector('#legendAliasEditor').parentElement.closest('details').open=true;document.querySelector('#legendAliasEditor').scrollIntoView({block:'center'})");await capture('04-legends');
   await exec("document.querySelector('[data-style=x2Color]').scrollIntoView({block:'center'})");await capture('05-axis-colors');
   await click('#mappingTab');const beforeOpen=(await currentData()).dataId;
   await click('#openProject');await waitFor('.confirm-dialog[open]');await capture('06-switch-confirm');
   await click('.confirm-dialog .dialog-actions button:first-child');await until("document.querySelector('.confirm-dialog')===null");
   assert.equal((await currentData()).dataId,beforeOpen);
   saveTo=path.join(dir,'project.sciplot');await click('#saveProject');await until("document.querySelector('#status').textContent.includes('project.sciplot')");
   const savedDoc=JSON.parse(await fs.readFile(saveTo,'utf8'));assert.equal(savedDoc.spec.style.legendAliases.x,'Bottom trace');
   const opt=savedDoc.spec.style;assert.deepEqual(opt.legendHidden,['z']);assert.equal(opt.xColor,'#9f381a');assert.equal(opt.x2Color,'#165782');assert.ok(!opt.yColor);
   saveTo=path.join(dir,'plot.svg');await api('exportPlot',savedDoc.spec,'svg');const styled=await fs.readFile(saveTo,'utf8');
   for(const word of ['Bottom trace','#9f381a','#165782'])assert.ok(styled.includes(word),word);
   saveTo=path.join(dir,'project.sciplot');
   openTo=saveTo;await click('#openProject');await until("document.querySelector('#canvasTitle').textContent==='双横轴图' && document.querySelector('#sourceName').textContent==='raw.csv'");
   // The source id must change, not merely the title; this also avoids inspecting the previous session.
   await until("(async()=>{const s=await window.studio.workspaceState();return !!s.dataset && s.dataset.dataId!=="+JSON.stringify(beforeOpen)+"})()");
   assert.equal(Number(await lastVal('y')),439.25);assert.deepEqual(await maps(),{x:'x',x2:'z',y:'y',group:''});
   const initialBackups=await api('listBackups');
   await click(field('remove','z'));await waitFor('#workspaceConfirm');await click('#closeDialog');await until(isClosed);
   assert.deepEqual((await currentData()).columns,['x','y','z','group']);assert.equal((await api('listBackups')).length,initialBackups.length);
   await click(field('remove','z'));await waitFor('#workspaceConfirm');await click('#workspaceConfirm');
   await until(isClosed+" && !document.querySelector('#fieldList .field-open[data-column=\"z\"]')");
   assert.deepEqual((await currentData()).columns,['x','y','group']);assert.equal(Number(await lastVal('y')),439.25);
   const removedBackup=(await api('listBackups')).find(b=>!initialBackups.some(o=>o.id===b.id));assert.ok(removedBackup?.id,'removal generated backup');
   await click('#restoreBackups');await waitFor('#restoreSelected');await setControl('#backupList',removedBackup.id);await click('#restoreSelected');
   await until(isClosed+" && !!document.querySelector('#fieldList .field-open[data-column=\"z\"]')");assert.deepEqual(await maps(),{x:'x',x2:'z',y:'y',group:''});
   assert.equal(Number(await lastVal('y')),439.25);assert.equal(await fs.readFile(input,'utf8'),payload);

   await click('#clearWorkspace');await waitFor('#workspaceConfirm');await click('#closeDialog');await until(isClosed);assert.equal((await currentData()).count,n);
   const beforeClear=await api('listBackups');await click('#clearWorkspace');await waitFor('#workspaceConfirm');await click('#workspaceConfirm');
   await until(isClosed+" && document.querySelector('#fieldList').children.length===0");
   assert.equal((await api('workspaceState')).dataset,null);
   // Reopen the renderer with the same saved application state, including its normal startup path.
   const loaded=new Promise(resolve=>win.webContents.once('did-finish-load',resolve));win.webContents.reload();await loaded;
   await until("document.querySelector('#previewStatus').textContent==='工作区为空' && document.querySelector('#table').disabled");
   assert.equal((await api('workspaceState')).dataset,null);
   const clearedBackup=(await api('listBackups')).find(b=>!beforeClear.some(o=>o.id===b.id));assert.ok(clearedBackup?.id,'clearing generated backup');
   await click('#restoreBackups');await waitFor('#restoreSelected');await setControl('#backupList',clearedBackup.id);await click('#restoreSelected');
   await until(isClosed+" && !!document.querySelector('#fieldList .field-open[data-column=\"z\"]')");await until(drawn);
   assert.deepEqual(await maps(),{x:'x',x2:'z',y:'y',group:''});assert.equal(Number(await lastVal('y')),439.25);

   const packed=Buffer.alloc(32);[0,2,1,4].forEach((v,i)=>packed.writeDoubleLE(v,8*i));openTo=path.join(dir,'raw.bin');await fs.writeFile(openTo,packed);
   const bin=await api('pickData',{binary:{names:['x','y'],dtype:'float64',byteOrder:'little',layout:'row',offset:0}});
   assert.deepEqual(bin.rows,[[0,2],[1,4]]);await api('editCells',bin.dataId,[{row:1,column:'y',value:'7.5'}],{kind:'line',x:'x',y:'y'});
   assert.deepEqual((await api('tablePage',bin.dataId,1,1)).rows,[[1,7.5]]);
   assert.equal(await fs.readFile(input,'utf8'),payload);assert.deepEqual(await fs.readFile(openTo),packed);
   assert.equal((await api('getSettings')).thresholdMB>0,true);if(warns.length)throw Error(warns.join('\n'));
 }finally{for(const f of files)await fs.unlink(path.join(dir,f)).catch(()=>{});await fs.rmdir(dir);}
};
