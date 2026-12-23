'use strict';

// The worker owns the data. Only the current row page and unsaved changes live in the dialog.
function showTable(focusColumn=null){
  if(!ds||sourceBusy)return;
  const source=ds, columns=source.columns, colSize=12;
  // Keep each IPC response bounded even when the source has thousands of fields.
  const rowSize=Math.min(100,Math.max(1,Math.floor(16384/columns.length)));
  const count=source.count, drafts=new Map();
  let offset=0, startCol=Math.max(0,Math.floor(columns.indexOf(focusColumn)/colSize)*colSize);
  let request=0, page=null, saving=false, editingEnabled=false;
  const body=dialog('数据预览与编辑',true);
  const live=()=>body.contains(toolbar)&&$('dialog').open&&ds===source;
  const toolbar=el('div','table-tools'), columnTools=el('div','table-tools');
  const overview=el('p','hint',source.name+' · 共 '+count.toLocaleString('zh-CN')+' 行、'+columns.length+' 列。直接编辑单元格，点「应用修改」后更新图形并自动备份；取消不保留草稿。');
  const wrap=el('div','table-wrap editor-wrap'), summary=el('span','table-range'), colSummary=el('span','table-range');
  const error=el('p','dialog-error'), draftCount=el('span','draft-count'), footer=el('div','editor-footer'), actions=el('div','dialog-actions');
  summary.id='tableRange'; summary.setAttribute('aria-live','polite');error.setAttribute('role','alert');
  function button(area,id,title,fn,cls=''){const b=el('button',cls,title);b.id=id;b.type='button';b.onclick=fn;area.append(b);return b;}
  const maxOffset=Math.floor((count-1)/rowSize)*rowSize;
  const first=button(toolbar,'tableFirst','首页',()=>loadPage(0)), previous=button(toolbar,'tablePrev','上一页',()=>loadPage(offset-rowSize));
  toolbar.append(summary);
  const next=button(toolbar,'tableNext','下一页',()=>loadPage(offset+rowSize)), last=button(toolbar,'tableLast','末页',()=>loadPage(maxOffset));
  const jumpLabel=el('label','table-jump','跳至行 '), jump=el('input');jump.type='number';jump.id='tableJumpRow';jump.min=1;jump.max=count;jump.step=1;jump.value=1;
  jumpLabel.append(jump);toolbar.append(jumpLabel);
  function jumpTo(){const row=Number(jump.value);if(!Number.isSafeInteger(row)||row<1||row>count){jump.reportValidity();return;}
    loadPage(Math.floor((row-1)/rowSize)*rowSize,row-1,focusColumn);}
  button(toolbar,'tableJump','跳转',jumpTo);jump.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();jumpTo();}});
  const backCol=button(columnTools,'tablePrevColumns','前一组列',()=>{startCol=Math.max(0,startCol-colSize);paint();});
  columnTools.append(colSummary);
  const moreCol=button(columnTools,'tableNextColumns','后一组列',()=>{startCol=Math.min(Math.floor((columns.length-1)/colSize)*colSize,startCol+colSize);paint();});
  columnTools.hidden=columns.length<=colSize;
  const cancel=button(actions,'tableCancel','取消',()=>{if(!saving)$('dialog').close();});
  const commit=button(actions,'tableApply','应用修改',apply,'primary');
  footer.append(draftCount,actions);body.append(overview,toolbar,columnTools,wrap,error,footer);
  function updateBar(){
    first.disabled=previous.disabled=saving||offset===0;next.disabled=last.disabled=saving||offset>=maxOffset;
    backCol.disabled=saving||startCol===0;moreCol.disabled=saving||startCol+colSize>=columns.length;
    commit.disabled=saving||!drafts.size;cancel.disabled=saving;
    draftCount.textContent=drafts.size?'待应用：'+drafts.size+' 个单元格':'未修改';
    colSummary.textContent='第 '+(startCol+1)+'–'+Math.min(startCol+colSize,columns.length)+' 列 / '+columns.length;
  }
  function paint(targetRow,targetColumn){
    if(!live()||!page)return;
    const table=el('table','edit-grid'), head=el('thead'), hdr=el('tr'), bodyRows=el('tbody');
    const shown=columns.slice(startCol,startCol+colSize);
    hdr.append(el('th','','行'));for(const name of shown){const h=el('th','',name);h.scope='col';hdr.append(h);}head.append(hdr);table.append(head,bodyRows);
    let target=null;
    page.rows.forEach((row,inx)=>{
      const i=page.offset+inx,tr=el('tr'),number=el('th','row-index',i+1);number.scope='row';tr.append(number);
      shown.forEach((name,n)=>{
        const key=i+':'+(startCol+n),td=el('td'),input=el('textarea','table-cell');
        const original=row[startCol+n]==null?'':String(row[startCol+n]);const draft=drafts.get(key);
        input.value=draft?draft.value:original;input.dataset.row=String(i);input.dataset.column=name;
        input.rows=1;input.spellcheck=false;input.setAttribute('aria-label','第 '+(i+1)+' 行，'+name);input.classList.toggle('modified',!!draft);
        input.addEventListener('input',()=>{
          if(!editingEnabled||saving)return;
          if(input.value===original)drafts.delete(key);else drafts.set(key,{row:i,column:name,value:input.value});
          input.classList.toggle('modified',drafts.has(key));updateBar();
        });
        input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){
          e.preventDefault();if(i+1<count)loadPage(Math.floor((i+1)/rowSize)*rowSize,i+1,name);
        }});
        if(i===targetRow&&(targetColumn?name===targetColumn:n===0))target=input;
        td.append(input);tr.append(td);
      });bodyRows.append(tr);
    });
    editingEnabled=true;wrap.replaceChildren(table);wrap.scrollTop=0;wrap.scrollLeft=0;
    if(target){target.focus({preventScroll:true});target.scrollIntoView({block:'nearest',inline:'nearest'});}
    updateBar();
  }
  async function loadPage(wanted,targetRow,targetColumn){
    if(saving||!live())return;
    wanted=Math.max(0,Math.min(maxOffset,wanted));
    const mine=++request;error.textContent='';
    if(page&&wanted===page.offset){paint(targetRow,targetColumn);return;}
    editingEnabled=false;page=null;offset=wanted;
    wrap.replaceChildren(el('p','hint','正在读取…'));summary.textContent='正在读取…';jump.value=(targetRow??offset)+1;updateBar();
    try{
      const result=await sipc().tablePage(source.dataId,wanted,rowSize);
      if(!live()||request!==mine)return;
      if(result.offset!==wanted||result.count!==count||!Array.isArray(result.rows))throw Error('数据表已变化，请重新打开。');
      page=result;summary.textContent='第 '+(offset+1)+'–'+(offset+page.rows.length)+' 行 / '+count;
      paint(targetRow,targetColumn);
    }catch(e){if(live()&&request===mine){error.textContent=cleanError(e);summary.textContent='读取失败';wrap.replaceChildren();}}
  }
  async function apply(){
    if(saving||!live()||!drafts.size)return;
    saving=true;editingEnabled=false;wrap.inert=toolbar.inert=columnTools.inert=true;$('closeDialog').disabled=true;updateBar();
    try{
      const view=makeSpec();
      const updated=await sipc().editCells(source.dataId,[...drafts.values()],view);
      if(!live())return;
      setSource(updated,view);dirty=true;$('dialog').close();
      status(updated.notice||('已应用 '+drafts.size+' 个单元格的修改。'));
    }catch(e){error.textContent=cleanError(e);status(error.textContent,true);}
    finally{saving=false;editingEnabled=true;wrap.inert=toolbar.inert=columnTools.inert=false;$('closeDialog').disabled=false;updateBar();}
  }
  updateBar();return loadPage(0,focusColumn?0:undefined,focusColumn);
}

function workspaceResult(result){
  if(!result)throw Error('未取得工作区状态。');
  if(result.dataset){setSource(result.dataset,result.spec);dirty=true;}
  else emptyWorkspace();
}
function emptyWorkspace(){
  ds=null;resetSpec();dirty=false;clearTimeout(timer);revision++;queued=false;
  $('fieldList').replaceChildren();$('sourceName').textContent='尚未载入';$('sourceName').title='';$('sourceSize').textContent='—';
  $('preview').hidden=true;$('preview').removeAttribute('src');$('previewEmpty').hidden=false;$('previewEmpty').textContent='导入文件、粘贴表格，或从备份恢复数据。';
  $('previewStatus').textContent='工作区为空';$('previewStatus').classList.remove('error');$('figSize').textContent='—';
  for(const id of ['table','clearWorkspace','export','saveProject','kind'])$(id).disabled=true;
  updateControls();$('mappingFields').replaceChildren();$('stylePanel').replaceChildren();
}
function confirmWorkspaceClear(name=null){
  if(!ds||sourceBusy)return;
  const original=ds,all=name==null||ds.columns.length===1;
  const body=dialog(all?'清空工作区':'移除字段');
  body.append(el('p','hint',all?'这会移除当前工作区的所有字段和图形，不会删除原文件。清空前的状态可从「恢复备份」找回。':'从当前工作副本移除字段「'+name+'」？关联的绘图映射将更新，原文件不会被修改。'));
  actions(body,all?'清空工作区':'移除字段',async()=>{
    if(ds!==original)throw Error('工作区已切换，请重试。');
    const view=makeSpec();
    await withSource(async()=>{const r=all?await sipc().clearWorkspace(original.dataId,view):await sipc().removeColumns(original.dataId,[name],view);
      workspaceResult(r);});
    $('dialog').close();status(all?'已清空工作区。原文件未修改。':'已移除字段「'+name+'」。');
  });
  body.querySelector('.dialog-actions .primary').id='workspaceConfirm';
}
async function showWorkspaceBackups(){
  const body=dialog('恢复工作区备份'),loading=el('p','hint','正在读取本机备份…');body.append(loading);
  let list;
  try{list=await sipc().listBackups();}catch(e){if(loading.isConnected){loading.className='dialog-error';loading.textContent='无法读取备份：'+cleanError(e);}return;}
  if(!loading.isConnected||!$('dialog').open)return;
  if(!list.length){loading.textContent='尚无可恢复的备份。';return;}
  loading.textContent='选择要恢复的版本。恢复会替换当前工作区，不会修改原始文件。';
  const selector=dialogSelect(body,'备份版本',list.map(b=>[new Date(b.createdAt).toLocaleString('zh-CN',{hour12:false})+' · '+(b.name||'空工作区')+' · '+b.count+' 行'+(b.reason?' · '+b.reason:''),b.id]),list[0].id);
  selector.id='backupList';
  actions(body,'恢复所选版本',async()=>{
    await withSource(async()=>{workspaceResult(await sipc().restoreBackup(selector.value,ds?makeSpec():null));});
    $('dialog').close();status('已恢复所选工作区。');
  });
  body.querySelector('.dialog-actions .primary').id='restoreSelected';
}

