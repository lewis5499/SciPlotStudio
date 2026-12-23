'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID}=require('node:crypto');
const plain=v=>v!==null && typeof v==='object' && !Array.isArray(v);
function normalizeThreshold(v){
  const n=Number(v);if(!Number.isInteger(n)||n<1||n>8192)throw new Error('大文件提醒阈值应为 1–8192 MB 的整数。');return n;
}
function checkSpec(spec){
  if(!plain(spec)||!['line','curve','log','scatter','hist','box','heatmap','radar','multi','multiX','scatter3d','line3d','surface3d','cdf','importedFig'].includes(spec.kind))throw new Error('工程没有有效的图型。');
  if(spec.kind==='importedFig'&&(!plain(spec.scene)||!Array.isArray(spec.scene.axes)||!spec.scene.axes.length))throw Error('工程缺少 FIG 坐标轴定义。');
  for(const key of ['x','x2','y','z','y2','group'])if(spec[key]!=null&&typeof spec[key]!=='string')throw new Error('列映射无效。');
  if(spec.kind==='multiX'&&(!spec.x||!spec.x2||!spec.y))throw new Error('双横轴图需要选择底部 X、顶部 X 和共同的 Y 列。');
  if(spec.ys!=null&&(!Array.isArray(spec.ys)||spec.ys.length>256||spec.ys.some(v=>typeof v!=='string')))throw new Error('同轴 Y 列须为最多 256 项的列名列表。');
  if(spec.style!=null&&!plain(spec.style))throw new Error('图形样式无效。');
  const aliases=spec.style?.legendAliases;
  if(aliases!=null&&(!plain(aliases)||Object.values(aliases).some(v=>typeof v!=='string'||v.length>512)))throw Error('图例显示名称无效。');
  const hidden=spec.style?.legendHidden;
  if(hidden!=null && (!Array.isArray(hidden)||hidden.some(k=>typeof k!=='string')))throw Error('要隐藏的图例必须是系列名称列表。');
  for(const key of ['xColor','x2Color','yColor','y2Color']){
    const value=spec.style?.[key];
    if(value!=null&&(typeof value!=='string'||!/^#[0-9a-f]{6}$/i.test(value)))throw Error('坐标轴颜色应为 #RRGGBB，或选择“自动”。');
  }
  if(JSON.stringify(spec).length>200000)throw new Error('图形定义过大。');
  return spec;
}
function withExt(dest,ext){return path.extname(dest).toLowerCase()==='.'+ext?dest:dest+'.'+ext;}
async function statOrNull(p){try{return await fs.stat(p,{bigint:true});}catch(e){if(e.code==='ENOENT')return null;throw e;}}
const pathKey=p=>process.platform==='win32'?path.resolve(p).toLowerCase():path.resolve(p);
async function protect(dest,inputs){
  const entry=await fs.lstat(dest).catch(e=>{if(e.code==='ENOENT')return null;throw e;});
  if(entry&&(entry.isSymbolicLink()||!entry.isFile()))throw new Error('不能覆盖符号链接、目录或特殊文件。');
  const s=await statOrNull(dest);
  for(const input of inputs){
    if(pathKey(input)===pathKey(dest))throw new Error('原始数据只读，不能作为输出文件。');
    if(!s)continue;
    const t=await statOrNull(input);
    if(t&&s.dev===t.dev&&s.ino!==0n&&s.ino===t.ino)throw new Error('输出文件与原始数据指向同一文件。');
  }
}
async function writeOutput(dest,inputs,writer){
  await protect(dest,inputs);const dir=path.dirname(dest), ext=path.extname(dest);
  const stage=path.join(dir,'.sciplot-'+randomUUID()+ext);
  try{
    await writer(stage);const st=await fs.stat(stage);
    if(!st.isFile()||!st.size)throw new Error('导出未产生有效文件。');
    await protect(dest,inputs);await fs.rename(stage,dest);
  }finally{await fs.unlink(stage).catch(e=>{if(e.code!=='ENOENT')throw e;});}
}
function linkedSource(source,project){
  if(source.path)return {path:path.relative(path.dirname(project),source.path),mode:'link'};
  if(typeof source.text==='string')return {text:source.text,mode:'embedded-text'};
  if(source.sample===true)return {sample:true,mode:'sample-v1'};
  throw new Error('无效数据来源。');
}
function projectSource(doc,project){
  if(!plain(doc)||doc.format!=='sciplot-project'||![1,2].includes(doc.version)||!plain(doc.source))throw new Error('不是支持的 SciPlot 工程。');
  if(doc.version===2&&(!plain(doc.changes)||!Array.isArray(doc.changes.edits)||!Array.isArray(doc.changes.removedColumns)))throw Error('工程中缺少工作表编辑记录。');
  checkSpec(doc.spec);
  if(doc.source.mode==='link'&&typeof doc.source.path==='string'&&doc.source.path.length>0)return {path:path.resolve(path.dirname(project),doc.source.path)};
  if(doc.source.mode==='embedded-text'&&typeof doc.source.text==='string')return {text:doc.source.text};
  if(doc.source.mode==='sample-v1'&&doc.source.sample===true)return {sample:true};
  throw new Error('工程数据引用无效。');
}
module.exports={normalizeThreshold,checkSpec,withExt,protect,writeOutput,linkedSource,projectSource};
