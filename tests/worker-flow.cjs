'use strict';
const assert=require('node:assert/strict'),Worker=require('../worker-client.cjs');
(async()=>{const w=new Worker();try{
 const ds=await w.call({op:'load',source:{sample:true}});assert.ok(ds.count>=100);
 for(const kind of 'line curve log scatter hist box heatmap radar multi multiX scatter3d line3d surface3d cdf'.split(' ')){
 let spec={kind,x:'x',y:'z',style:{dpi:100,width:12,height:8,legend:false}};
 if(['heatmap','surface3d','line3d','scatter3d'].includes(kind))Object.assign(spec,{y:'y',z:'z'});
 if(kind==='multi')spec.y2='y2';
 if(kind==='multiX')Object.assign(spec,{x2:'y2',y:'y'});
 if(kind==='radar')Object.assign(spec,{x:'group',y:'x',style:{...spec.style,radarMode:'points'}});
 if(kind==='log'){spec.y='y2';spec.style.yLog=true;}
 const r=await w.call({op:'preview',spec});assert.ok(r.startsWith('data:image/png;base64,iVBORw0'));
 console.log(kind+' OK');
 }
 await assert.rejects(w.call({op:'load',source:{text:'x,y\n0,1,2'},options:{delimiter:'comma'}}));
 const after=await w.call({op:'preview',spec:{kind:'line',x:'x',y:'z'}});assert.ok(after.length>1000);
 }finally{w.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
