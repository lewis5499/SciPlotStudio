'use strict';
const {app,BrowserWindow,ipcMain,dialog,nativeImage}=require('electron');
const fs=require('node:fs/promises'),path=require('node:path'),{pathToFileURL}=require('node:url'),{spawn}=require('node:child_process');
const WorkerClient=require('./worker-client.cjs');
const {normalizeThreshold,checkSpec,withExt,writeOutput,linkedSource,projectSource}=require('./file-io.cjs');
app.setName('SciPlot Studio');
const smokeEnabled=process.env.SCIPLOT_UI_SMOKE==='1';
let smokeLog;
function testLog(){
  return smokeLog||=require('./tests/smoke-log.cjs').createSmokeLog({
    userData:app.commandLine.getSwitchValue('user-data-dir')||undefined,
    filename:process.env.SCIPLOT_SMOKE_LOG||undefined
  });
}
if(process.platform==='win32')app.setAppUserModelId('SciPlot.Studio');
function windowIcon(){
  const assets=path.join(__dirname,'assets');
  const ico=nativeImage.createFromPath(path.join(assets,'sciplot.ico'));
  return ico.isEmpty()?nativeImage.createFromPath(path.join(assets,'sciplot.png')):ico;
}
const worker=new WorkerClient(), inputs=new Set();
const {WorkspaceStore}=require('./workspace-store.cjs'),{Session}=require('./workspace-session.cjs');
const session=new Session(worker,new WorkspaceStore(path.join(app.getPath('userData'),'workspace-backups')),s=>{if(s.path)inputs.add(s.path);});
let quitting=false;
app.on('will-quit',evt=>{if(!quitting){evt.preventDefault();quitting=true;session.tail.finally(()=>{worker.close();app.quit();});}});
let win, settings={thresholdMB:256};
// Two processes must not write competing histories for the same user profile.
if(!app.requestSingleInstanceLock())app.exit(0);
app.on('second-instance',()=>{if(win){if(win.isMinimized())win.restore();win.focus();}});
const settingsFile=()=>path.join(app.getPath('userData'),'sciplot-settings.json');
async function load(source,options={},notice='',spec=null,changes=null,trustedFig=false){
  const st=source.path?await fs.stat(source.path):null;
  const stamp=st?{bytes:st.size,mtime:Math.trunc(st.mtimeMs)}:null;
  return session.run(()=>session.load(source,options,notice,spec,changes,stamp,trustedFig));
}
async function approveNativeImport(p){
  if(typeof p!=='string'||path.extname(p).toLowerCase()!=='.fig')throw Error('原生导入需要 .fig 文件。');
  const r=await dialog.showMessageBox(win,{type:'warning',message:'信任此 FIG 并导入到工作台？',detail:p+'\n\n将使用本机 MATLAB 只读打开临时副本，提取图元和数据。MATLAB 载入图形时可能执行文件内的回调。',buttons:['取消','信任并导入'],defaultId:0,cancelId:0});
  return r.response===1;
}
async function approveSize(p){
  const stat=await fs.stat(p);if(!stat.isFile())throw new Error('请选择普通数据文件。');
  if(stat.size<=settings.thresholdMB*1048576)return true;
  const r=await dialog.showMessageBox(win,{type:'warning',buttons:['取消','继续只读导入'],defaultId:0,cancelId:0,message:'数据超过提醒阈值',detail:'文件大小 '+(stat.size/1048576).toFixed(1)+' MB；阈值 '+settings.thresholdMB+' MB。此版本将整表载入内存，所需内存可能是文件大小的数倍。你可以先取消，或在设置中调整阈值。'});return r.response===1;
}
async function pickPath(opts){const r=await dialog.showOpenDialog(win,{properties:['openFile'],...opts});return r.canceled?null:r.filePaths[0];}
async function savePath(name,ext,label){
  const r=await dialog.showSaveDialog(win,{defaultPath:name+'.'+ext,filters:[{name:label,extensions:[ext]}],properties:['showOverwriteConfirmation']});
  if(r.canceled||!r.filePath)return null;
  const p=withExt(r.filePath,ext);
  if(p!==r.filePath && await fs.stat(p).then(()=>true,()=>false)){
    const a=await dialog.showMessageBox(win,{type:'warning',message:'替换已有输出 '+path.basename(p)+'？',buttons:['取消','替换'],defaultId:0,cancelId:0});if(a.response!==1)return null;
  }
  return p;
}
const methods={
  sample:()=>load({sample:true}),
  pickData:async(opts={})=>{
    const p=await pickPath({title:'只读打开绘图数据',filters:[{name:'数据文件',extensions:['csv','tsv','txt','dat','bin']},{name:'所有文件',extensions:['*']}]});
    if(!p||!await approveSize(p))return null;return load({path:p},opts);
  },
  pasteData:async(text,opts={})=>{if(typeof text!=='string'||!text.trim())throw new Error('没有可读取的文本。');if(Buffer.byteLength(text,'utf8')>32*1048576)throw new Error('粘贴内容超过 32 MB，请使用文件导入。');return load({text},opts);},
  workspaceState:()=>session.run(async()=>{await session.init();return session.state();}),
  listBackups:()=>session.run(()=>session.list()),
  restoreBackup:(id,spec)=>session.run(()=>session.restore(id,spec)),
  clearWorkspace:(id,spec)=>session.run(()=>session.clear(id,spec)),
  removeColumns:(id,columns,spec)=>session.run(()=>session.change(id,spec,undefined,columns)),
  tablePage:(id,offset,limit)=>session.run(()=>{session.guard(id);return worker.call({op:'tablePage',offset,limit});}),
  editCells:(id,edits,spec)=>session.run(()=>session.change(id,spec,edits)),
  autosaveView:(id,spec)=>session.run(()=>session.view(id,spec)),
  legendNames:()=>session.names,
  preview:(spec)=>session.run(async()=>{session.names=[];const p=await worker.call({op:'preview',spec:checkSpec(spec),includeLegend:true});session.names=p.legendNames;return p.url;}),
  saveProject:async(spec)=>{
    checkSpec(spec);const current=session.active;if(!current)throw new Error('请先导入数据。');const snapshot={...current};
    const p=await savePath('绘图工程','sciplot','SciPlot 绘图工程');if(!p)return null;
    if(session.active?.entry!==snapshot.entry && (session.active?.dataset!==snapshot.dataset))throw Error('工作表已切换，请重新保存。');
    const changes=snapshot.entry.project,modified=changes.edits.length||changes.removedColumns.length;
    const doc={format:'sciplot-project',version:modified?2:1,source:linkedSource(snapshot.source,p),options:snapshot.options,spec};
    if(modified)doc.changes=changes;
    if(snapshot.stamp)Object.assign(doc.source,snapshot.stamp);
    await writeOutput(p,inputs,stage=>fs.writeFile(stage,JSON.stringify(doc,null,2),'utf8'));return p;
  },
  openProject:async()=>{
    const p=await pickPath({title:'打开绘图工程',filters:[{name:'SciPlot 工程',extensions:['sciplot']}]});if(!p)return null;
    if((await fs.stat(p)).size>256*1048576)throw new Error('工程文件过大，无法安全打开。');
    const doc=JSON.parse((await fs.readFile(p,'utf8')).replace(/^\uFEFF/,''));let source=projectSource(doc,p),notice='';
    if(source.path){
      const missing=!(await fs.stat(source.path).then(x=>x.isFile(),()=>false));
      const r=await dialog.showMessageBox(win,{type:'question',message:missing?'工程所链接的数据已移动，请重新定位。':'只读载入工程所链接的数据？',detail:source.path,buttons:missing?['取消','重新定位']:['取消','载入','重新定位'],defaultId:1,cancelId:0});if(r.response===0)return null;
      if(missing||r.response===2){const fresh=await pickPath({title:'重新定位数据文件'});if(!fresh)return null;source={path:fresh};}
      if(!await approveSize(source.path))return null;
      const st=await fs.stat(source.path);if(st.size!==doc.source.bytes||Math.trunc(st.mtimeMs)!==doc.source.mtime){
        notice='源文件大小或修改时间有变化，请核对行号和图形。';
        if(doc.version===2){const choice=await dialog.showMessageBox(win,{type:'warning',message:'源文件已变化，是否仍按原行号应用工程修改？',detail:notice+' 如需原工作表，可取消并选择“恢复备份”。',buttons:['取消','应用修改'],defaultId:0,cancelId:0});if(choice.response!==1)return null;}
      }
    }
    const native=doc.options?.nativeFig===true;
    if(native&&!await approveNativeImport(source.path))return null;
    return {dataset:await load(source,doc.options||{},notice,doc.spec,doc.version===2?doc.changes:null,native),spec:doc.spec};
  },
  exportPlot:async(spec,fmt)=>{
    checkSpec(spec);const active=session.active;if(!active)throw new Error('请先导入数据。');
    if(!['png','tiff','svg','pdf','fig'].includes(fmt))throw new Error('不支持的导出格式。');
    if(fmt==='fig'&&spec.kind==='importedFig')throw new Error('如需将导入的 FIG 另存为 FIG，请在 MATLAB 中使用“另存为”。');
    const snapshot=active.dataset, raw=String(spec.style?.title||spec.kind||'科研图').replace(/[<>:"/\\|?*\x00-\x1f]/g,'_').slice(0,70);
    const p=await savePath(raw||'科研图',fmt,fmt.toUpperCase());if(!p)return null;
    await session.run(async()=>{if(session.active?.dataset!==snapshot)throw new Error('导出期间数据发生切换，请重试。');
      await writeOutput(p,inputs,stage=>worker.call({op:'export',fmt,output:stage,spec}));});return p;
  },
  importFigData:async(mode='points')=>{
    if(!['native','points'].includes(mode))throw Error('未知 FIG 导入方式。');
    const p=await pickPath({title:mode==='native'?'选择要导入工作台的 FIG':'读入普通二维 FIG 的点列（不导入布局）',filters:[{name:'MATLAB Figure',extensions:['fig']}]});if(!p||!await approveSize(p))return null;
    if(mode==='native'){
      if(!await approveNativeImport(p))return null;
      const dataset=await load({path:p},{nativeFig:true},'',null,null,true);
      const scene=dataset.importedSpec.scene,notes=scene.warnings||[];
      const msg='已导入 '+scene.axes.length+' 个坐标轴、'+dataset.count.toLocaleString()+' 行图元数据。';
      dataset.notice=msg+(notes.length?' 未完整还原：'+notes.join('；'):'');
      return {dataset,spec:dataset.importedSpec};
    }
    const dataset=await load({path:p},{legacyFig:true},'仅提取二维点列；默认以散点展示，不复制原图样式。');
    return {dataset,spec:{kind:'scatter',x:'x',y:'y',group:'series',style:{width:14,height:9,dpi:300,font:'Arial',legend:true,grid:true}}};
  },
  openFig:async()=>{
    const p=await pickPath({title:'在 MATLAB 中打开原生图形副本',filters:[{name:'MATLAB Figure',extensions:['fig']}]});if(!p)return null;
    const result=await dialog.showMessageBox(win,{type:'warning',message:'仅打开你信任的 MATLAB FIG',detail:'MATLAB 载入 FIG 时可能执行文件中的回调。工作台会复制到临时目录后再用本机 MATLAB 打开，以保留原件。',buttons:['取消','打开可信文件的副本'],defaultId:0,cancelId:0});if(result.response!==1)return null;
    inputs.add(p);
    const dir=await fs.mkdtemp(path.join(app.getPath('temp'),'sciplot-fig-')),copy=path.join(dir,path.basename(p));await fs.copyFile(p,copy);
    await new Promise((resolve,reject)=>{const proc=spawn(process.env.SCIPLOT_MATLAB||'matlab',['-r',"openfig(getenv('SCIPLOT_LEGACY_FIG'),'new','visible');"],{detached:true,stdio:'ignore',env:{...process.env,SCIPLOT_LEGACY_FIG:copy}});proc.once('error',()=>reject(new Error('未能启动 MATLAB。请安装 MATLAB 或设置 SCIPLOT_MATLAB。')));proc.once('spawn',()=>{proc.unref();resolve();});});return p;
  },
  getSettings:async()=>({...settings}),
  setSettings:async(value)=>{const next={thresholdMB:normalizeThreshold(value.thresholdMB)};await writeOutput(settingsFile(),inputs,p=>fs.writeFile(p,JSON.stringify(next),'utf8'));settings=next;return {...settings};}
};
const entry=pathToFileURL(path.join(__dirname,'index.html')).href;
for(const [name,fn] of Object.entries(methods))ipcMain.handle('studio:'+name,(evt,...args)=>{
  if(!win||evt.sender!==win.webContents||evt.senderFrame!==win.webContents.mainFrame||evt.senderFrame.url!==entry)throw new Error('拒绝来自非工作台页面的请求。');
  return fn(...args);
});
app.whenReady().then(async()=>{
  try{const r=JSON.parse(await fs.readFile(settingsFile(),'utf8'));settings.thresholdMB=normalizeThreshold(r.thresholdMB);}catch{}
  const smoke=smokeEnabled;
  win=new BrowserWindow({icon:windowIcon(),width:1460,height:940,minWidth:940,minHeight:650,show:!smoke,backgroundColor:'#f5f6f8',autoHideMenuBar:true,title:'SciPlot Studio · 科研绘图',webPreferences:{preload:path.join(__dirname,'preload.cjs'),nodeIntegration:false,contextIsolation:true,sandbox:true}});
  win.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  win.webContents.on('will-navigate',(e,url)=>{if(url!==entry)e.preventDefault();});
  win.webContents.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));
  await win.loadURL(entry);
  if(smoke){
    try{await require('./tests/electron-smoke.cjs')(win,testLog());testLog().log('SCIPLOT_UI_OK');app.exit(0);}
    catch(e){testLog().error('SCIPLOT_UI_FAILED',e.stack||e.message);app.exit(2);}
  }
}).catch(e=>{if(smokeEnabled)testLog().error(e);else console.error(e);app.exit(1);});
app.on('window-all-closed',()=>app.quit());
