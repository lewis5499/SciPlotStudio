'use strict';
window.addLegendEditor=function(parent,spec,onChange){
 const elem=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt)n.textContent=txt;return n;};
 const box=elem('details','legend-editor wide');box.id='legendAliasEditor';
 box.append(elem('summary','','图例名称与显示'));
 const rows=elem('div','legend-rows');box.append(rows);parent.append(box);
 let keys=[],seq=0;
 const aliases=()=>new Map(Object.entries(spec.style.legendAliases||{}));
 const hidden=()=>new Set(spec.style.legendHidden||[]);
 const draw=names=>{
   rows.replaceChildren();keys=names;
   if(!names.length){rows.append(elem('p','hint','当前图形没有图例系列。'));return;}
   rows.append(elem('p','hint','取消勾选只隐藏图例，曲线仍保留。'));
   const labels=aliases(),off=hidden();
   for(const name of names){
     const row=elem('div','legend-series'), choice=elem('label','legend-choice'), tick=elem('input'), caption=elem('span','legend-key',name);
     tick.type='checkbox';tick.checked=!off.has(name);tick.dataset.legendVisible=name;tick.setAttribute('aria-label','在图例中显示 '+name);
     choice.append(tick,caption);caption.title=name;
     tick.onchange=()=>{const h=hidden();if(tick.checked)h.delete(name);else h.add(name);
       spec.style.legendHidden=[...h];row.classList.toggle('legend-hidden',!tick.checked);onChange();};
     const input=elem('input','legend-alias');input.type='text';input.dataset.legendName=name;input.placeholder=name;input.maxLength=512;input.value=labels.get(name)||'';
     input.setAttribute('aria-label',name+' 的图例显示名');
     input.onchange=()=>{const m=aliases(),v=input.value.trim();if(v && v!==name)m.set(name,v);else m.delete(name);
       spec.style.legendAliases=Object.fromEntries(m);onChange();};
     row.classList.toggle('legend-hidden',!tick.checked);row.append(choice,input);rows.append(row);
   }
   const actions=elem('div','inline-actions legend-actions');
   const show=elem('button','','显示全部'),reset=elem('button','','恢复默认名称');show.type=reset.type='button';
   show.onclick=()=>{const h=hidden();for(const key of keys)h.delete(key);spec.style.legendHidden=[...h];draw(keys);onChange();};
   reset.onclick=()=>{spec.style.legendAliases={};draw(keys);onChange();};
   actions.append(show,reset);rows.append(actions);
 };
 async function sync(force){if(!box.open||!box.isConnected)return;const id=++seq;
   try{const names=[...new Set(await window.studio.legendNames())];if(id===seq && box.isConnected && (force||JSON.stringify(keys)!==JSON.stringify(names)))draw(names);}
   catch{if(id===seq)draw([]);}
 }
 box.ontoggle=()=>{if(box.open)sync(true);};
 window.sciplotLegendUpdate=()=>sync(false);
};
window.addEventListener('sciplot-legend-ready',()=>window.sciplotLegendUpdate?.());
