'use strict';

const $ = id => document.getElementById(id);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = String(text);
  return node;
};
function option(label, value) {
  const opt = el('option', '', label);
  opt.value = value;
  return opt;
}
const KINDS = {
  importedFig: ['FIG 原图布局', '按原坐标轴和图元绘制。点击左侧字段可查看或编辑数据，也可切换图型重新映射。', []],
  line: ['折线图', '按数据行的原始顺序连接点。', ['x', 'y', 'group']],
  curve: ['曲线图', '通过 X、Y 坐标绘制参数曲线，不额外平滑。', ['x', 'y', 'group']],
  log: ['对数曲线', '使用对数坐标。请为对数轴选择正值数据；轴设置见「样式与版面」。', ['x', 'y', 'group']],
  scatter: ['散点图', '每一行对应一个点；分组列可区分颜色。', ['x', 'y', 'group']],
  hist: ['直方图', '比较一个数值字段的频数分布，组距由箱数控制。', ['x', 'group']],
  box: ['箱线图', '查看数值字段的中位数、四分位区间和离群点。', ['y', 'group']],
  cdf: ['经验累积分布', '以阶梯曲线显示样本的累积分布。', ['x', 'group']],
  radar: ['雷达图', 'X 列指定维度，Y 列指定半径；用分组列区分系列。', ['x', 'y', 'group']],
  heatmap: ['热力图', '长表输入：X 和 Y 表示网格位置，Z 表示颜色值。', ['x', 'y', 'z']],
  multi: ['双纵轴图', '左右纵轴各使用一个数值字段，共用 X 坐标。', ['x', 'y', 'y2', 'group']],
  multiX: ['双横轴图', '两条曲线共用 Y 轴，分别按下方和上方的 X 轴读数。两条 X 轴可独立设置范围、刻度和对数尺度。', ['x', 'x2', 'y', 'group']],
  scatter3d: ['三维散点图', '把三个数值字段映射到空间坐标。', ['x', 'y', 'z', 'group']],
  line3d: ['三维曲线图', '在三维坐标中按原始记录顺序连接点。', ['x', 'y', 'z', 'group']],
  surface3d: ['三维曲面图', '长表输入：每行给出一个网格位置 X、Y 以及高度 Z。', ['x', 'y', 'z']]
};
const is3d = k => ['scatter3d', 'line3d', 'surface3d'].includes(k);
const PAL = ['#E07A5F', '#3D405B', '#81B29A', '#F2CC8F', '#587985', '#AC7976', '#84924F', '#557CBC'];
const defaults = {title:'',xlabel:'',ylabel:'',zlabel:'',y2label:'',width:12,height:8,dpi:600,font:'Arial',fontSize:9,lineWidth:1.45,markerSize:4.2,grid:true,minorGrid:false,legend:true,transparent:false,palette:PAL,xMin:'',xMax:'',xStep:'',yMin:'',yMax:'',yStep:'',xLog:false,yLog:false,reverseY:false,azimuth:-60,elevation:30,bins:20,colormap:'viridis',marker:'none',lineStyle:'-',tickDirection:'out',axesWidth:0.8};
let ds = null, spec = {kind:'line',style:{...defaults,palette:[...PAL]}}, revision = 0, timer = 0, rendering = false, queued = false, dirty = false, sourceBusy = false;
const sipc = () => window.studio;
const roles = kind => KINDS[kind][2];
const supportsOverlay = kind => ['line','curve','log','scatter'].includes(kind);
Object.assign(defaults,{lockAspect:false,colorbar:true,colorLabel:'',colorMin:'',colorMax:'',missingColor:'#e6e6e6',radarMode:'polygon',showFliers:true,showXLabel:true,showYLabel:true,showZLabel:true,showY2Label:true,showX2Label:true,x2Log:false,textInterpreter:'plain'});
const cleanError = e => String(e?.message ?? e).replace(/^Error invoking remote method '[^']+': (?:Error: )?/,'');
function status(msg, error = false) {
  $('status').textContent = msg; $('status').title = msg; $('status').classList.toggle('error', error);
}
function pending() {
  $('previewStatus').textContent = '预览待更新…'; $('previewStatus').classList.remove('error');
}
let viewTimer=0, pendingView=null;
function flushView(){
  clearTimeout(viewTimer);const job=pendingView;pendingView=null;
  if(!job||ds?.dataId!==job.id)return Promise.resolve();
  return sipc().autosaveView(job.id,job.view).catch(e=>{if(ds?.dataId===job.id)status('工作区自动备份失败：'+cleanError(e),true);});
}
function autosaveView(){
  clearTimeout(viewTimer);if(!ds)return;
  pendingView={id:ds.dataId,view:makeSpec()};viewTimer=setTimeout(flushView,300);
}
window.addEventListener('beforeunload',flushView);
function changed() { dirty = true; requestPreview(); autosaveView(); }
function makeSpec() {
  const result = {kind:spec.kind, style:{...spec.style, palette:[...spec.style.palette]}};
  if(spec.kind==='importedFig'&&spec.scene)result.scene=spec.scene;
  for (const r of roles(spec.kind)) if (spec[r]) result[r] = spec[r];
  if (supportsOverlay(spec.kind) && Array.isArray(spec.ys))
    result.ys = [...new Set([spec.y,...spec.ys].filter(n=>n && ds?.columns.includes(n)))];
  for (const key of ['xMin','xMax','xStep','x2Min','x2Max','x2Step','yMin','yMax','yStep','zMin','zMax','zStep','y2Min','y2Max','y2Step','colorMin','colorMax']) if (result.style[key] === '' || result.style[key] == null) delete result.style[key];
  for(const a of ['x','y','z','y2','x2']){
    const key=a+'label';if(result.style['show'+a.toUpperCase()+'Label']===false) result.style[key]='';
    else if(!result.style[key]) delete result.style[key];
  }
  return result;
}
function requestPreview() {
  ++revision; clearTimeout(timer); pending();
  timer = setTimeout(() => { queued = true; runPreview(); }, 180);
  $('figSize').textContent = spec.style.width + ' × ' + spec.style.height + ' cm  ·  位图导出 ' + spec.style.dpi + ' dpi';
}
async function runPreview() {
  if (!ds || !queued || rendering || sourceBusy) return;
  queued = false; rendering = true;
  const rev = revision;
  try {
    $('previewStatus').textContent = '正在绘制…';
    const view=makeSpec(), stage=$('stage'), w=Number(view.style.width), h=Number(view.style.height);
    const fit=Math.min((stage.clientWidth-24)/w,(stage.clientHeight-24)/h);
    if(fit>0)view.style._previewLongEdge=Math.ceil(Math.max(w,h)*fit*(window.devicePixelRatio||1));
    const url = await sipc().preview(view);
    if (rev !== revision) return;
    if (typeof url !== 'string' || !url.startsWith('data:image/png')) throw new Error('预览返回格式无效。');
    $('preview').src = url; $('preview').hidden = false; $('previewEmpty').hidden = true;
    $('previewStatus').textContent = '预览已更新'; $('previewStatus').classList.remove('error');
    window.dispatchEvent(new CustomEvent('sciplot-legend-ready',{detail:ds.dataId}));
  } catch (e) {
    if (rev !== revision) return;
    $('preview').hidden = true; $('previewEmpty').hidden = false;
    $('previewEmpty').textContent = cleanError(e); $('previewStatus').textContent = '请检查列映射或参数'; $('previewStatus').classList.add('error');
  } finally { rendering = false; if (queued) runPreview(); }
}
function addOptions(sel, pairs) { for (const [label,value] of pairs) sel.append(option(label,value)); }
function firstValue(i){
  for(const row of ds?.rows||[]){const v=row[i];if(v!=null&&String(v).trim()!=='')return v;}
}
function sampleCell(col){return firstValue(ds.columns.indexOf(col));}
function defaultMappings(kind) {
  const cols = ds?.columns || [];
  const num = cols.filter((_,i) => {const v=firstValue(i);return v!==undefined&&Number.isFinite(Number(v));});
  const numericFields=new Set(num),cat=cols.filter(c=>!numericFields.has(c));
  const preferred = (name, fallback) => cols.find(c => c.toLowerCase() === name) || fallback || '';
  const mapped = {x:preferred('x',num[0]||cols[0]), y:preferred('y',num[1]||num[0]||cols[1]), z:preferred('z',num[2]), y2:preferred('y2',num[2]), group:''};
  if(kind==='multiX') mapped.x2=preferred('x2',num.find(c=>c!==mapped.x&&c!==mapped.y));
  if (kind === 'radar') mapped.x = cat[0] || mapped.x;
  if (kind === 'hist' || kind === 'cdf') mapped.x = num[0] || mapped.x;
  return mapped;
}
function resetSpec(nextKind='line') {
  spec = {kind:nextKind, ...defaultMappings(nextKind),style:{...defaults,palette:[...PAL]}};
  if (nextKind === 'log') spec.style.yLog = true;
}
function setSource(data, restored=null, kind='line') {
  if (!data || !Array.isArray(data.columns) || !Array.isArray(data.rows)) throw new Error('未取得可预览的数据表。');
  ds=data;
  if(restored?.kind==='importedFig' && !ds.importedSpec)ds.importedSpec=restored;
  if (restored) {
    if (!KINDS[restored.kind]) throw new Error('不支持该工程的图型。');
    spec = {...defaultMappings(restored.kind),...restored,style:{...defaults,...restored.style}};
    if (!Array.isArray(spec.style.palette) || spec.style.palette.length===0) spec.style.palette=[...PAL];
  } else resetSpec(kind);
  $('preview').hidden=true; $('previewEmpty').hidden=false; $('previewEmpty').textContent='正在读取新图形…';
  $('sourceName').textContent=ds.name||'数据表'; $('sourceName').title=ds.name||'数据表';
  $('sourceSize').textContent=(ds.count??ds.rows.length).toLocaleString('zh-CN')+' 行 · '+ds.columns.length+' 列';
  for(const id of ['table','clearWorkspace','export','saveProject','kind'])$(id).disabled=false;
  const list=$('fieldList'); list.replaceChildren();
  ds.columns.forEach((name,col)=>{
    const li=el('li'), v=firstValue(col);
    const open=el('button','field-open');open.type='button';open.dataset.column=name;open.title='查看或编辑「'+name+'」列';
    open.append(el('span','field-type',v!==undefined&&Number.isFinite(Number(v))?'123':'Aa'),el('span','field-name',name));
    const remove=el('button','field-remove','×');remove.type='button';remove.dataset.column=name;remove.title='移除字段「'+name+'」';remove.setAttribute('aria-label',remove.title);
    open.onclick=()=>safe(()=>showTable(name));remove.onclick=()=>confirmWorkspaceClear(name);li.append(open,remove);list.append(li);
  });
  dirty=false;updateControls();requestPreview();autosaveView();status(ds.notice||'已载入：'+(ds.name||'数据表'));
}
function updateControls() {
  const original=$('kind').querySelector('[value="importedFig"]');
  if(original){original.hidden=!ds?.importedSpec?.scene;original.disabled=original.hidden;}
  const current=KINDS[spec.kind]; $('kind').value=spec.kind; $('kindHelp').textContent=current[1]; $('canvasTitle').textContent=current[0];
  $('stage').classList.toggle('orbit',is3d(spec.kind));$('cameraHelp').hidden=!is3d(spec.kind);
  if(is3d(spec.kind)) $('cameraHelp').textContent='拖动旋转视角，松开更新';
  const box=$('mappingFields'); box.replaceChildren();
  if(spec.kind==='importedFig'){
    box.append(el('p','hint','工作表 x、y 列保存各图元的坐标。坐标轴与系列分别保留；已画好的 CDF 按原阶梯显示，不重新计算分布。'));
    const warnings=spec.scene.warnings||[];
    if(warnings.length)box.append(el('p','hint','未完整还原：'+warnings.join('；')));
    buildStyle();return;
  }
  const labels={x:'X 轴',x2:'上方 X 轴',y:'Y 轴',z:spec.kind==='heatmap'?'颜色值 Z':'Z 轴',y2:'右侧 Y 轴',group:'系列分组（可选）'};
  if(spec.kind==='multiX'){labels.x='下方 X 轴';labels.y='共用 Y 轴';}
  if (['hist','cdf'].includes(spec.kind)) labels.x='数值列';
  if (spec.kind==='box') labels.y='数值列';
  if (spec.kind==='radar') { labels.x='维度列'; labels.y='半径值'; }
  for (const r of roles(spec.kind)) {
    const label=el('label','stack'), sel=el('select'); sel.dataset.role=r;
    sel.append(option(r==='group'?'不分组':'请选择字段',''));
    for (const c of ds?.columns||[]) sel.append(option(c,c));
    sel.value=spec[r]||''; sel.addEventListener('change',()=>{
      const old=spec[r];spec[r]=sel.value;
      if(r==='y'&&supportsOverlay(spec.kind)){spec.ys=(spec.ys||[]).filter(y=>y!==old&&y!==spec.y);updateControls();}
      updateMappingHint();
      changed();
    });
    label.append(el('span','',labels[r]),sel); box.append(label);
  }
  const hint=el('p','hint');hint.id='mappingHint';hint.setAttribute('role','status');box.append(hint);updateMappingHint();
  if(supportsOverlay(spec.kind) && ds?.columns.length>1){
    const det=el('details'),summ=el('summary','','同轴叠加其他 Y 列'),opts=el('div','overlay-options');det.append(summ,opts);
    for(const c of ds.columns.filter(c=>c!==spec.y)){const lb=el('label','check'),ch=el('input');ch.type='checkbox';ch.checked=(spec.ys||[]).includes(c);
      ch.onchange=()=>{const extras=new Set(spec.ys||[]);if(ch.checked)extras.add(c);else extras.delete(c);spec.ys=[...extras];changed();};
      lb.append(ch,el('span','',c));opts.append(lb);}
    box.append(det);
  }
  buildStyle();
}
function updateMappingHint() {
  const hint=$('mappingHint');if(!hint)return;
  const same=!!spec.group && (spec.group===spec.x || (spec.kind==='multiX'&&spec.group===spec.x2));
  const line=['line','curve','log','multi','multiX'].includes(spec.kind);
  hint.hidden=!(line&&same);
  if(!hint.hidden)hint.textContent='X 列同时用作分组，每组的横坐标相同。如果组内 Y 也不变，该组就只对应一个点。若要查看连续曲线，可改选随记录变化的 X 列。'+(spec.style.xLog||spec.style.yLog||spec.kind==='log'||(spec.kind==='multiX'&&spec.style.x2Log)?'对数轴只显示正值。':'');
}
function tab(which) {
  for (const [name,panel] of [['mapping','mappingPanel'],['style','stylePanel']]) {
    $(name+'Tab').setAttribute('aria-selected',String(name===which)); $(panel).hidden=name!==which;
  }
}
function initKinds() {
  const k=$('kind');
  for (const [id,v] of Object.entries(KINDS)) k.append(option(v[0],id));
  k.addEventListener('change',()=>{
    const before=spec.kind, next=k.value, nextMapping=defaultMappings(next), prevRoles=roles(before);
    if(next==='importedFig'){
      if(ds?.importedSpec?.scene){spec={...ds.importedSpec,style:{...defaults,...ds.importedSpec.style}};updateControls();changed();}
      return;
    }
    if(before==='importedFig'){
      ds.importedSpec=makeSpec();
      resetSpec(next);
      if(roles(next).includes('group')&&ds.columns.includes('series'))spec.group='series';
      updateControls();changed();return;
    }
    for (const r of roles(next)) {
      if(r==='x2' && ds?.columns.includes(spec.x2))continue;
      if ((!prevRoles.includes(r) || !spec[r]) && nextMapping[r])spec[r]=nextMapping[r];
      if(r==='x2' && [spec.x,spec.y].includes(spec.x2)){
        const candidate=ds?.columns.find(c=>c!==spec.x&&c!==spec.y&&Number.isFinite(Number(sampleCell(c))));
        if(candidate)spec.x2=candidate;
      }
    }
    if(next==='log' && !spec.style.xLog && !spec.style.yLog) spec.style.yLog=true;
    else if(before==='log' && next!=='log') {spec.style.xLog=false;spec.style.yLog=false;}
    spec.kind=next; updateControls(); changed();
  });
}
function dialog(title, wide=false) {
  const d=$('dialog');if(d.open)d.close();
  d.classList.toggle('wide-dialog',wide);$('dialogTitle').textContent=title;const body=$('dialogBody');body.replaceChildren();d.showModal();return body;
}
function dialogInput(parent,label,type,value) {
  const w=el('label','stack'), field=el(type==='textarea'?'textarea':'input');
  if (field.tagName==='INPUT')field.type=type;
  field.value=value??''; w.append(el('span','',label),field);parent.append(w);return field;
}
function dialogSelect(parent,label,pairs,value) {
  const w=el('label','stack'), field=el('select');addOptions(field,pairs);field.value=value;w.append(el('span','',label),field);parent.append(w);return field;
}
function actions(body,label,fn) {
  const err=el('p','dialog-error'),row=el('div','dialog-actions'),cancel=el('button','','取消'),go=el('button','primary',label);
  err.setAttribute('role','alert');row.append(cancel,go);body.append(err,row);
  cancel.onclick=()=>{if(!go.disabled)$('dialog').close();};
  go.onclick=async()=>{
    go.disabled=true;cancel.disabled=true;$('closeDialog').disabled=true;err.textContent='';
    try{await fn();}catch(e){err.textContent=cleanError(e);status(err.textContent,true);}finally{go.disabled=false;cancel.disabled=false;$('closeDialog').disabled=false;}
  };
}
function configureText(parent) {
  const grid=el('div','form-grid');parent.append(grid);
  const delim=dialogSelect(grid,'列分隔符',[['自动识别','auto'],['逗号','comma'],['制表符','tab'],['连续空白','space'],['分号','semicolon']],'auto');
  const enc=dialogSelect(grid,'文本编码',[['UTF-8','utf-8-sig'],['GB18030 / GBK','gb18030']],'utf-8-sig');
  const w=el('label','check'), hd=el('input');hd.type='checkbox';hd.checked=true;w.append(hd,el('span','','第一行为列名'));parent.append(w);
  return ()=>({delimiter:delim.value,header:hd.checked,encoding:enc.value});
}
async function withSource(action){
  if(sourceBusy)throw Error('正在读取工作区，请稍后重试。');
  sourceBusy=true;++revision;clearTimeout(timer);
  try {await flushView();return await action();}finally{sourceBusy=false;if(queued)runPreview();else if(ds)requestPreview();}
}
function canKeep(data){
  if(spec.kind==='importedFig')return false;
  const cols=new Set(data.columns);
  const current=makeSpec();
  return roles(current.kind).filter(r=>r!=='group'||current[r]).every(r=>current[r]&&cols.has(current[r])) && (current.ys||[]).every(c=>cols.has(c));
}
function replaceData(data){
  if(!data)return;
  const previous=ds?makeSpec():null, keep=previous&&canKeep(data), last=ds;
  setSource(data,keep?previous:null);
  if(last){dirty=true;status((keep?'已替换数据并保留图样：':'已载入数据并重新映射字段：')+data.name+(data.notice?'。'+data.notice:''));}
}
function showImport(paste){
  const body=dialog(paste?'粘贴数据表':'导入只读数据');
  body.append(el('p','hint',paste?'从 Excel 或文本编辑器复制表格，再粘贴到下面。':'源文件不会被改写。文本使用分隔符和列名，原始二进制文件需指定字段格式。'));
  const mode=paste?null:dialogSelect(body,'文件类型',[['分隔文本（CSV / TSV / TXT）','text'],['原始二进制数组','binary']],'text');
  let area;if(paste){area=dialogInput(body,'表格文本','textarea','');area.rows=7;area.placeholder='x,series_1,series_2';}
  const textBox=el('div'),binBox=el('div');body.append(textBox,binBox);const txt=configureText(textBox);
  let readBin;
  if(!paste){
    const names=dialogInput(binBox,'列名（逗号分隔，无表头字节）','text','x,y');
    const grid=el('div','form-grid');binBox.append(grid);
    const dtype=dialogSelect(grid,'每个数值的类型',['float64','float32','int16','int32','uint16','uint32','int8','uint8'].map(x=>[x,x]),'float64');
    const byteOrder=dialogSelect(grid,'字节序',[['小端','little'],['大端','big']],'little');
    const layout=dialogSelect(grid,'排列方式',[['行内交错','row'],['整列连续','column']],'row');
    const offset=dialogInput(grid,'跳过开头字节数','number',0);offset.min='0';offset.step='1';
    readBin=()=>{const a=names.value.split(/[,，]/).map(s=>s.trim());
      if(a.some(n=>!n)||new Set(a).size!==a.length)throw new Error('列名不能为空或重复。');
      const skip=Number(offset.value);if(!Number.isSafeInteger(skip)||skip<0)throw new Error('字节偏移量必须是非负整数。');
      return {names:a,dtype:dtype.value,byteOrder:byteOrder.value,layout:layout.value,offset:skip};};
    binBox.hidden=true;mode.onchange=()=>{textBox.hidden=mode.value==='binary';binBox.hidden=mode.value!=='binary';};
  }
  actions(body,paste?'读取表格':'选择文件…',async()=>{
    if(paste && !area.value.trim())throw new Error('请先粘贴表格。');
    const opts=mode?.value==='binary'?{binary:readBin()}:txt();
    const data=await withSource(async()=>{const d=paste?await sipc().pasteData(area.value,opts):await sipc().pickData(opts);replaceData(d);return d;});
    if(data)$('dialog').close();
  });
}

function showExport(){
  if(!ds){status('请先导入数据。',true);return;}
  const body=dialog('导出图形');
  const formats=[['PNG · 位图','png'],['TIFF · 无损位图','tiff'],['SVG · 矢量','svg'],['PDF · 矢量','pdf']];
  if(spec.kind!=='importedFig')formats.push(['FIG · MATLAB 原生图形','fig']);
  const fmt=dialogSelect(body,'导出格式',formats,'png');fmt.id='exportFormat';
  const dpi=dialogInput(body,'位图分辨率 (dpi)','number',spec.style.dpi??600);
  dpi.id='exportDpi';dpi.min='36';dpi.max='1200';dpi.step='1';dpi.required=true;
  const info=el('p','hint');info.id='exportInfo';info.setAttribute('aria-live','polite');body.append(info);
  const bitmap=()=>fmt.value==='png'||fmt.value==='tiff';
  const infoText=()=>{
    const s=spec.style, d=Number(dpi.value);dpi.parentElement.hidden=!bitmap();dpi.disabled=!bitmap();
    info.textContent=s.width+' × '+s.height+' cm。'+(bitmap()?(dpi.checkValidity()?
      '约 '+Math.floor(Number(s.width)*d/2.54)+' × '+Math.floor(Number(s.height)*d/2.54)+' 像素；按设定 DPI 保存，不使用屏幕截图。':'请输入 36–1200 之间的整数。'):
      fmt.value==='fig'?'可在 MATLAB 编辑的原生图形。':'文字和曲线按矢量输出，无须设置 DPI；原图中已有的位图仍为位图。');
  };
  fmt.onchange=infoText;dpi.oninput=infoText;infoText();
  actions(body,'选择保存位置…',async()=>{
    const s=makeSpec();
    if(bitmap()){if(!dpi.checkValidity())throw Error('位图分辨率须为 36–1200 的整数。');s.style.dpi=Number(dpi.value);}
    const out=await sipc().exportPlot(s,fmt.value);
    if(out){if(bitmap()&&spec.style.dpi!==s.style.dpi){spec.style.dpi=s.style.dpi;buildStyle();changed();}
      $('dialog').close();status('已导出：'+out);}
  });
}
function showAbout(){
  const body=dialog('关于 SciPlot Studio');
  const identity=el('div','about-identity'),logo=el('img');
  logo.src='./assets/sciplot.png';logo.alt='';logo.width=56;logo.height=56;
  const name=el('div');name.append(el('h3','','SciPlot Studio'),el('p','hint','通用科研绘图工作台'));
  identity.append(logo,name);
  const info=el('dl','about-details');
  info.append(el('dt','','版权所有'),el('dd','','© 2026 刘恒祯'),el('dt','','联系邮箱'),el('dd','','lewis5499@outlook.com'));
  body.append(identity,info);
}
async function showSettings(){
  const prefs=await sipc().getSettings(),body=dialog('性能设置');
  const n=dialogInput(body,'大文件提示阈值 (MB)','number',prefs.thresholdMB);n.min='1';n.max='8192';n.step='1';
  body.append(el('p','hint','这是读取前的提示阈值，不是硬性文件大小上限。实际可打开的大小还取决于可用内存。'));
  actions(body,'保存设置',async()=>{const val=Number(n.value);if(!Number.isInteger(val)||val<1||val>8192)throw new Error('请输入 1 到 8192 的整数。');
    const v=await sipc().setSettings({thresholdMB:val});$('dialog').close();status('大文件提示阈值已设为 '+v.thresholdMB+' MB。');});
}
function confirmWorkspaceSwitch(action){
  // A separate modal keeps the FIG options dialog underneath intact on cancel.
  const modal=el('dialog','confirm-dialog'), top=el('div','dialog-top'), heading=el('h2','','切换工作区？');
  heading.id='confirmWorkspaceHeading';modal.setAttribute('aria-labelledby',heading.id);top.append(heading);
  const body=el('div','confirm-body'),message=el('p','hint','当前工程有未保存的修改。'+action+'将替换当前画布。');
  const row=el('div','dialog-actions'),cancel=el('button','','取消'),go=el('button','primary',action);
  cancel.type=go.type='button';cancel.autofocus=true;row.append(cancel,go);body.append(message,row);modal.append(top,body);
  document.body.append(modal);
  return new Promise(resolve=>{modal.addEventListener('close',()=>{const confirmed=modal.returnValue==='continue';modal.remove();resolve(confirmed);},{once:true});
    cancel.onclick=()=>modal.close('cancel');go.onclick=()=>modal.close('continue');modal.showModal();});
}
function openFig(){
  const body=dialog('打开 MATLAB FIG');
  const mode=dialogSelect(body,'处理方式',[['导入工作台：读取原图布局与数据（本机 MATLAB）','import'],['仅读取普通二维点列（不启动 MATLAB）','data'],['只在 MATLAB 中查看副本','native']],'import');
  const help=el('p','hint');body.append(help);
  const messages={import:'对现代 MATLAB FIG，读取坐标轴、曲线及支持的样式，载入可编辑工作表。首次启动 MATLAB 可能需要一点时间；仅对可信文件使用。',
    data:'不执行 FIG 回调，只读支持的数据结构；不复制布局。现代 MATLAB 图请使用第一项。',native:'保留所有 MATLAB 原生对象；此方式不会更改 SciPlot 画布。'};
  mode.onchange=()=>{help.textContent=messages[mode.value];};mode.onchange();
  actions(body,'选择可信 FIG…',async()=>{
    if(mode.value==='native'){const p=await sipc().openFig();if(p){$('dialog').close();status('已发送给 MATLAB：'+p);}return;}
    if(dirty&&!await confirmWorkspaceSwitch('载入 FIG 数据'))return;
    help.textContent='等待选择文件并读取图形…';
    const obj=await withSource(async()=>{const out=await sipc().importFigData(mode.value==='import'?'native':'points');if(out)setSource(out.dataset,out.spec);return out;});
    mode.onchange();
    if(obj)$('dialog').close();
  });
}
async function saveProject(){
  if(!ds)throw new Error('请先导入数据。');
  const out=await sipc().saveProject(makeSpec());if(out){dirty=false;status('已保存工程：'+out);}
}
async function openProject(){
  if(dirty&&!await confirmWorkspaceSwitch('打开其他工程'))return;
  await withSource(async()=>{const obj=await sipc().openProject();if(obj)setSource(obj.dataset,obj.spec);});
}
async function safe(fn){try{await fn();}catch(e){status(cleanError(e),true);}}
function bind(id,fn){$(id).addEventListener('click',()=>safe(fn));}
function initOrbit() {
  const stage=$('stage');let drag=null;
  function angles(ev){
    const azi=drag.az + (ev.clientX-drag.x)*0.45, elev=drag.el - (ev.clientY-drag.y)*0.4;
    return [Math.round((((azi+180)%360+360)%360-180)*10)/10,Math.round(Math.max(-90,Math.min(90,elev))*10)/10];
  }
  stage.addEventListener('pointerdown',ev=>{
    if(!is3d(spec.kind)||$('preview').hidden||drag||ev.button!==0)return;
    ev.preventDefault();drag={id:ev.pointerId,x:ev.clientX,y:ev.clientY,az:Number(spec.style.azimuth),el:Number(spec.style.elevation)};
    stage.setPointerCapture(ev.pointerId);stage.classList.add('rotating');
  });
  stage.addEventListener('pointermove',ev=>{
    if(!drag||ev.pointerId!==drag.id)return;
    const [az,elv]=angles(ev);$('cameraHelp').textContent='方位 '+az+'° · 仰角 '+elv+'°';
  });
  function finish(ev,apply){
    if(!drag||ev.pointerId!==drag.id)return;
    const [az,elv]=angles(ev),moved=Math.abs(ev.clientX-drag.x)+Math.abs(ev.clientY-drag.y)>1;
    drag=null;stage.classList.remove('rotating');if(stage.hasPointerCapture(ev.pointerId))stage.releasePointerCapture(ev.pointerId);
    $('cameraHelp').textContent='拖动旋转视角，松开更新';
    if(apply && moved && is3d(spec.kind)){
      spec.style.azimuth=az;spec.style.elevation=elv;
      for(const key of ['azimuth','elevation']){const field=$('stylePanel').querySelector('[data-style="'+key+'"]');if(field)field.value=spec.style[key];}
      changed();
    }
  }
  stage.addEventListener('pointerup',e=>finish(e,true));stage.addEventListener('pointercancel',e=>finish(e,false));
  stage.addEventListener('lostpointercapture',e=>finish(e,false));
  $('preview').addEventListener('dragstart',e=>e.preventDefault());
}
async function initialize(){
  initKinds();initOrbit();
  bind('mappingTab',()=>tab('mapping'));bind('styleTab',()=>tab('style'));
  bind('about',showAbout);bind('settings',showSettings);bind('openProject',openProject);bind('saveProject',saveProject);bind('openFig',openFig);
  bind('paste',()=>showImport(true));bind('import',()=>showImport(false));bind('table',()=>showTable());bind('export',showExport);
  bind('clearWorkspace',()=>confirmWorkspaceClear());bind('restoreBackups',showWorkspaceBackups);
  $('closeDialog').onclick=()=>$('dialog').close();
  $('dialog').addEventListener('cancel',e=>{if($('closeDialog').disabled)e.preventDefault();});
  $('zoom').onchange=()=>$('stage').classList.toggle('real',$('zoom').value==='real');
  // Redraw, rather than stretch the previous bitmap, when the available screen pixels change.
  let lastBox='';
  const refreshSize=()=>{const stage=$('stage'),key=[stage.clientWidth,stage.clientHeight,window.devicePixelRatio].join(':');
    if(lastBox&&lastBox!==key&&ds)requestPreview();lastBox=key;};
  new ResizeObserver(refreshSize).observe($('stage'));
  window.addEventListener('resize',refreshSize);
  document.addEventListener('keydown',e=>{if($('dialog').open)return;if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='s'){e.preventDefault();safe(saveProject);}});
  if(!sipc())throw new Error('桌面接口未就绪，请通过 SciPlot Studio 应用启动。');
  await withSource(async()=>{
    const saved=await sipc().workspaceState();
    if(saved.available){
      if(saved.dataset)setSource(saved.dataset,saved.spec);
      else emptyWorkspace();
      status(saved.notice||(saved.dataset?'已恢复上次工作区。':'工作区为空。'));
    }else{
      const d=await sipc().sample();setSource(d,{kind:'line',x:'x',y:'z',group:'group',style:{...defaults,palette:[...PAL]}});
    }
  });
}
function styleInput(parent,key,label,type='text',opts={}) {
  const wrap=el('label',type==='check'?'check':'stack'+(opts.wide?' wide':''));
  let field;
  if(Array.isArray(type)){
    field=el('select'); addOptions(field,type.map(v=>Array.isArray(v)?v:[v,v])); field.value=spec.style[key];
  }else{
    field=el('input'); field.type=type==='check'?'checkbox':type;
    if(type==='check')field.checked=Boolean(spec.style[key]);else field.value=spec.style[key]??'';
    if(opts.placeholder)field.placeholder=opts.placeholder;
    for(const attr of ['min','max','step']) if(opts[attr]!=null) field[attr]=opts[attr];
  }
  field.dataset.style=key;
  const save=()=>{
    if(type==='number' && !field.checkValidity()) {field.reportValidity();return;}
    if(type==='number' && field.value==='' && opts.min!=null && !opts.allowEmpty){field.value=spec.style[key]??'';return;}
    const val=type==='check'?field.checked:(type==='number'&&field.value!==''?Number(field.value):field.value);
    if(spec.style.lockAspect && (key==='width'||key==='height')){
      const other=key==='width'?'height':'width', amount=Number((spec.style[other]*Number(val)/spec.style[key]).toFixed(3));
      if(amount<2||amount>100){status('保持当前宽高比会使另一边超出 2–100 cm。',true);field.value=spec.style[key];return;}
      spec.style[other]=amount;const linked=$('stylePanel').querySelector('[data-style="'+other+'"]');if(linked)linked.value=amount;
    }
    spec.style[key]=val;
    if(['xLog','x2Log','yLog'].includes(key))updateMappingHint();
    changed();
  };
  field.addEventListener(type==='text'?'input':'change',save);
  if(type==='check')wrap.append(field,el('span','',label));else wrap.append(el('span','',label),field);parent.append(wrap);
  return field;
}
function axisColorControl(parent,key,title){
  const row=el('div','axis-color-control wide'), caption=el('span','axis-color-label',title);
  const swatch=el('input'), hex=el('input'), reset=el('button','axis-color-reset','自动');
  swatch.type='color';swatch.dataset.style=key;swatch.setAttribute('aria-label',title+'：选择颜色');
  hex.type='text';hex.dataset.axisHex=key;hex.maxLength=7;hex.placeholder='自动';hex.spellcheck=false;hex.setAttribute('aria-label',title+'：十六进制色值');
  reset.type='button';reset.dataset.axisReset=key;reset.setAttribute('aria-label',title+'：恢复自动');
  function sync(){
    const color=spec.style[key]||'';
    swatch.value=color||'#000000';hex.value=color.toUpperCase();reset.disabled=!color;
  }
  function apply(value){
    if(value)spec.style[key]=value.toLowerCase();else delete spec.style[key];
    hex.setCustomValidity('');sync();changed();
  }
  swatch.addEventListener('change',()=>apply(swatch.value));
  hex.addEventListener('input',()=>hex.setCustomValidity(''));
  hex.addEventListener('change',()=>{
    const val=hex.value.trim();
    if(!val){apply('');return;}
    if(!/^#?[0-9a-fA-F]{6}$/.test(val)){hex.setCustomValidity('请输入六位十六进制颜色，例如 #2878A6。');hex.reportValidity();return;}
    apply(val[0]==='#'?val:'#'+val);
  });
  hex.addEventListener('keydown',event=>{if(event.key==='Enter')hex.blur();});
  reset.onclick=()=>apply('');sync();row.append(caption,swatch,hex,reset);parent.append(row);
}
const openedSections=new Set(['版面与文字','坐标轴']);
function section(label) {
  const details=el('details'), summary=el('summary','',label), grid=el('div','form-grid');
  details.open=openedSections.has(label);
  details.addEventListener('toggle',()=>{if(!details.isConnected)return;if(details.open)openedSections.add(label);else openedSections.delete(label);});
  details.append(summary,grid); $('stylePanel').append(details); return grid;
}
function cleanPalette(value) {
  const colors=value.split(/[\s,，;；]+/).filter(Boolean);
  if(!colors.length || colors.length>64 || colors.some(c=>!/^#[0-9a-f]{6}$/i.test(c)))throw new Error('请输入 1 至 64 个 #RRGGBB 颜色，以空格或逗号分隔。');
  return colors;
}
function readSavedPalettes() {
  try {const v=JSON.parse(localStorage.getItem('studio.palettes.v1')||'{}');return v&&typeof v==='object'&&!Array.isArray(v)?v:{};} catch {return {};}
}
function buildStyle() {
  const p=$('stylePanel'); p.replaceChildren(); let g=section('版面与文字');
  if(spec.kind==='importedFig'){
    styleInput(g,'width','图宽 (cm)','number',{min:2,max:100,step:'any'});
    styleInput(g,'height','图高 (cm)','number',{min:2,max:100,step:'any'});
    styleInput(g,'lockAspect','锁定宽高比','check');
    styleInput(g,'dpi','PNG / TIFF 分辨率 (dpi)','number',{min:36,max:1200});
    styleInput(g,'transparent','导出透明背景','check');
    styleInput(g,'legend','显示图例','check');
    window.addLegendEditor?.(g,spec,changed);
    const controls=section('原图坐标轴与系列'),axes=spec.scene.axes;
    const choose=(label,items)=>{
      const row=el('label','stack wide'),sel=el('select');
      items.forEach((name,i)=>sel.append(option(name,String(i))));
      row.append(el('span','',label),sel);controls.append(row);return sel;
    };
    const axesMenu=choose('坐标轴',axes.map((a,i)=>(i+1)+' · '+(a.title||a.kind||'坐标轴')));
    const axisFields=el('div','form-grid wide');controls.append(axisFields);
    function field(parent,obj,key,text,type='text'){
      const input=dialogInput(parent,text,type,obj[key]??'');
      if(type==='number'){input.min='0';input.max='30';input.step='any';}
      input.addEventListener('change',()=>{
        if(!input.checkValidity()){input.reportValidity();return;}
        if(type==='number'&&!input.value.trim())return;
        obj[key]=type==='number'?Number(input.value):input.value;changed();
      });
    }
    function selectAxis(){
      axisFields.replaceChildren();const a=axes[Number(axesMenu.value)];
      field(axisFields,a,'title','轴标题');field(axisFields,a,'xlabel','X 轴标');field(axisFields,a,'ylabel','Y 轴标');
      if(!a.series?.length)return;
      const row=el('label','stack wide'),seriesSelect=el('select');
      a.series.forEach((s,i)=>seriesSelect.append(option((i+1)+' · '+(s.name||s.kind||'图元'),String(i))));
      row.append(el('span','','系列'),seriesSelect);axisFields.append(row);
      const fields=el('div','form-grid wide');axisFields.append(fields);
      function selectSeries(){
        fields.replaceChildren();const s=a.series[Number(seriesSelect.value)];
        if(['line','stairs','stair','scatter','patch','area','polarline','polarscatter'].includes(s.kind)){
          if(typeof s.color==='string'&&/^#[\da-f]{6}$/i.test(s.color))field(fields,s,'color','系列颜色','color');
          if(typeof s.width==='number')field(fields,s,'width','线宽 (pt)','number');
        }
      }
      seriesSelect.onchange=selectSeries;selectSeries();
    }
    axesMenu.onchange=selectAxis;selectAxis();return;
  }
  const dualX=spec.kind==='multiX';
  styleInput(g,'title','图标题','text',{wide:true,placeholder:'不显示'});
  const interpreter=styleInput(g,'textInterpreter','自定义标题与轴标',[['普通文本','plain'],['数学公式（MathText）','mathtext']],{wide:true});
  const mathHelp=el('p','hint wide','用 $...$ 标记公式，如 $\\Delta x$ (mm)。支持常用数学符号，无需安装 LaTeX。');
  mathHelp.hidden=interpreter.value!=='mathtext';g.append(mathHelp);
  interpreter.addEventListener('change',()=>{mathHelp.hidden=interpreter.value!=='mathtext';});
  styleInput(g,'xlabel',dualX?'下方 X 轴标':'X 轴标','text',{placeholder:'跟随列名'});styleInput(g,'ylabel','Y 轴标','text',{placeholder:'跟随列名'});
  styleInput(g,'showXLabel',dualX?'显示下方 X 轴标':'显示 X 轴标','check');styleInput(g,'showYLabel','显示 Y 轴标','check');
  if(dualX){styleInput(g,'x2label','上方 X 轴标','text',{placeholder:'跟随列名'});styleInput(g,'showX2Label','显示上方 X 轴标','check');}
  if(is3d(spec.kind)){styleInput(g,'zlabel','Z 轴标','text',{placeholder:'跟随列名'});styleInput(g,'showZLabel','显示 Z 轴标','check');}
  if(spec.kind==='multi'){styleInput(g,'y2label','右轴标','text',{placeholder:'跟随列名'});styleInput(g,'showY2Label','显示右轴标','check');}
  styleInput(g,'width','图宽 (cm)','number',{min:2,max:100,step:'any'});styleInput(g,'height','图高 (cm)','number',{min:2,max:100,step:'any'});
  styleInput(g,'lockAspect','锁定宽高比','check');
  styleInput(g,'font','字体','text');styleInput(g,'fontSize','字号 (pt)','number',{min:3,max:72,step:0.5});
  styleInput(g,'dpi','PNG / TIFF 分辨率 (dpi)','number',{min:36,max:1200});styleInput(g,'transparent','透明背景','check');
  g=section('坐标轴');
  const axisColors=dualX?[['xColor','下方 X 轴颜色'],['x2Color','上方 X 轴颜色'],['yColor','共用 Y 轴颜色']]:
    spec.kind==='multi'?[['xColor','共用 X 轴颜色'],['yColor','左 Y 轴颜色'],['y2Color','右 Y 轴颜色']]:
    spec.kind==='radar'?[['xColor','角向轴颜色'],['yColor','径向轴颜色']]:[['xColor','X 轴颜色'],['yColor','Y 轴颜色']];
  for(const [key,title] of axisColors)axisColorControl(g,key,title);
  for(const axis of (dualX?['x','x2','y']:['x','y'])){
    const name=dualX?{x:'下方 X',x2:'上方 X',y:'共用 Y'}[axis]:axis.toUpperCase();
    styleInput(g,axis+'Min',name+' 最小值','number',{step:'any',placeholder:'自动'});
    styleInput(g,axis+'Max',name+' 最大值','number',{step:'any',placeholder:'自动'});
    styleInput(g,axis+'Step',name+' 主刻度步长','number',{step:'any',placeholder:'自动'});
    styleInput(g,axis+'Log',name+' 对数轴','check');
  }
  for(const axis of (is3d(spec.kind)?['z']:spec.kind==='multi'?['y2']:[])){
    const name=axis==='z'?'Z':'右 Y';
    for(const [suffix,desc] of [['Min','最小值'],['Max','最大值'],['Step','主刻度步长']])styleInput(g,axis+suffix,name+' '+desc,'number',{step:'any',placeholder:'自动'});
  }
  styleInput(g,'reverseY','Y 轴反向','check');styleInput(g,'grid','主网格','check');styleInput(g,'minorGrid','次网格','check');
  styleInput(g,'tickDirection','刻度方向',[['向外','out'],['向内','in'],['向内外','inout']]);
  styleInput(g,'axesWidth','轴线宽 (pt)','number',{min:0.1,max:12,step:'any'});
  g=section('曲线与图例');
  styleInput(g,'lineWidth','线宽 (pt)','number',{min:0.1,max:25,step:'any'});styleInput(g,'markerSize','点大小 (pt)','number',{min:0.1,max:60,step:'any'});
  styleInput(g,'lineStyle','线型',[['实线','-'],['虚线','--'],['点线',':'],['点划线','-.']]);
  styleInput(g,'marker','标记',[['无','none'],['圆','o'],['方形','s'],['三角','^'],['菱形','D'],['十字','+'],['交叉','x']]);
  styleInput(g,'legend','显示图例','check');
  if(ds)window.addLegendEditor?.(g,spec,()=>{changed();});
  if(['heatmap','surface3d'].includes(spec.kind)){
    g=section('色标与缺测');styleInput(g,'colormap','连续色图',['viridis','plasma','cividis','coolwarm','turbo','gray']);styleInput(g,'colorbar','显示色标','check');
    styleInput(g,'colorMin','颜色最小值','number',{step:'any',placeholder:'自动'});styleInput(g,'colorMax','颜色最大值','number',{step:'any',placeholder:'自动'});
    styleInput(g,'colorLabel','色标名称','text',{placeholder:'跟随列名'});if(spec.kind==='heatmap')styleInput(g,'missingColor','缺测颜色','color');
  }
  if(spec.kind==='box')styleInput(g,'showFliers','显示离群点','check');
  if(spec.kind==='radar')styleInput(g,'radarMode','绘制方式',[['连接为多边形','polygon'],['独立径向散点','points']]);
  if(spec.kind==='hist')styleInput(g,'bins','直方箱数','number',{min:1,max:1000});
  if(is3d(spec.kind)){g=section('三维视角');styleInput(g,'azimuth','方位角 (°)','number',{min:-360,max:360,step:'any'});styleInput(g,'elevation','仰角 (°)','number',{min:-90,max:90,step:'any'});}
  g=section('系列配色');
  const saved=readSavedPalettes(), preset=el('select');
  preset.append(option('选择配色…',''),option('科研柔色','default'),option('高对比','contrast')); for(const key of Object.keys(saved))preset.append(option(key,'saved:'+key));
  const pl=el('label','stack wide');pl.append(el('span','','色板'),preset);g.append(pl);
  const entry=el('textarea');entry.rows=3;entry.value=spec.style.palette.join(' ');
  const lab=el('label','stack wide');lab.append(el('span','','颜色列表（#RRGGBB）'),entry);g.append(lab);
  const btn=el('button','','应用颜色'), save=el('button','','另存色板…'), row=el('div','inline-actions wide');row.append(btn,save);g.append(row);
  const msg=el('p','dialog-error wide');g.append(msg);
  preset.addEventListener('change',()=>{const name=preset.value;if(!name)return;const val=name==='default'?PAL:name==='contrast'?['#0072B2','#D55E00','#009E73','#CC79A7','#E69F00','#56B4E9']:saved[name.slice(6)];
    if(!Array.isArray(val))return;entry.value=val.join(' ');btn.click();});
  btn.addEventListener('click',()=>{try {spec.style.palette=cleanPalette(entry.value);msg.textContent='';changed();}catch(e){msg.textContent=cleanError(e);}});
  save.addEventListener('click',()=>{
    let colors;try{colors=cleanPalette(entry.value);}catch(e){msg.textContent=cleanError(e);return;}
    const body=dialog('另存色板');const name=dialogInput(body,'名称','text','');actions(body,'保存',()=>{
      const n=name.value.trim();if(!n || ['__proto__','constructor','prototype'].includes(n))throw new Error('请输入有效名称。');
      if(Object.hasOwn(saved,n))throw new Error('已存在同名色板，请换一个名称。');
      saved[n]=colors;localStorage.setItem('studio.palettes.v1',JSON.stringify(saved));spec.style.palette=colors;
      $('dialog').close();buildStyle();changed();});
  });
}
safe(initialize);
