'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {mkdtemp,writeFile,readFile,link,unlink,rmdir}=require('node:fs/promises'),{tmpdir}=require('node:os'),p=require('node:path');
const {writeOutput,projectSource,linkedSource,normalizeThreshold}=require('../file-io.cjs');
test('source and hard links protected; failed export leaves prior file intact',async()=>{
 const base=await mkdtemp(p.join(tmpdir(),'sciplot-guard-')),src=p.join(base,'input.csv'),alias=p.join(base,'alias.png'),out=p.join(base,'chart.svg');
 try{
 await writeFile(src,'a,b\n1,2');await link(src,alias);await writeFile(out,'previous');
 const writer=f=>writeFile(f,'updated');
 await assert.rejects(writeOutput(src,[src],writer),/只读/);
 await assert.rejects(writeOutput(alias,[src],writer),/同一文件/);
 await assert.rejects(writeOutput(out,[src],async f=>{await writeFile(f,'partial');throw Error('renderer failed');}));
 assert.equal(await readFile(out,'utf8'),'previous');assert.equal(await readFile(src,'utf8'),'a,b\n1,2');
 await writeOutput(out,[src],writer);assert.equal(await readFile(out,'utf8'),'updated');
 }finally{for(const f of [alias,src,out])await unlink(f).catch(()=>{});await rmdir(base);}
});
test('project round trip and settings bounds',()=>{
 const file=p.resolve('example','chart.sciplot'),source={path:p.resolve('data','table.tsv')};
 const doc={format:'sciplot-project',version:1,spec:{kind:'scatter'},source:linkedSource(source,file)};
 assert.deepEqual(projectSource(doc,file),source);
 assert.throws(()=>projectSource({...doc,version:99},file));
 assert.equal(normalizeThreshold('256'),256);assert.throws(()=>normalizeThreshold(0));
});
test('double X requires both independent coordinates and a shared Y; original projects remain valid',()=>{
 const doc={format:'sciplot-project',version:1,source:{mode:'sample-v1',sample:true}};
 const check=spec=>projectSource({...doc,spec},p.resolve('dual.sciplot'));
 assert.deepEqual(check({kind:'multiX',x:'temperature',x2:'pressure',y:'depth'}),{sample:true});
 assert.throws(()=>check({kind:'multiX',x:'temperature',y:'depth'}),/顶部 X/);
 assert.throws(()=>check({kind:'multiX',x:'temperature',x2:12,y:'depth'}),/映射/);
 assert.deepEqual(check({kind:'multi',x:'temperature',y:'depth',y2:'rate'}),{sample:true});
});
test('workspace files validate optional axis colors and per-series legend keys',()=>{
 const {checkSpec}=require('../file-io.cjs');
 const spec={kind:'multi',x:'time',y:'pressure',y2:'speed',style:{xColor:'#123ABB',yColor:'#CC8800',y2Color:'#168ACC',legendHidden:['pressure']}};
 assert.deepEqual(checkSpec(spec),spec);
 assert.throws(()=>checkSpec({...spec,style:{legendHidden:'pressure'}}),/图例/);
 assert.throws(()=>checkSpec({...spec,style:{x2Color:'#112233ff'}}),/坐标轴颜色/);
});
