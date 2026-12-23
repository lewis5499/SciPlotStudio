'use strict';
const {spawn}=require('node:child_process');
const path=require('node:path');
const readline=require('node:readline');
class WorkerClient {
  constructor(){this.next=0;this.pending=new Map();}
  start(){
    if(this.child)return;
    const child=spawn(process.env.SCIPLOT_PYTHON||'python',['-u',path.join(__dirname,'backend','worker.py')],{windowsHide:true,stdio:['pipe','pipe','pipe'],env:{...process.env,PYTHONUTF8:'1',PYTHONDONTWRITEBYTECODE:'1',MPLBACKEND:'Agg'}});
    this.child=child; let diagnostic='';
    const fail=(msg)=>{if(this.child!==child)return;this.child=null;for(const p of this.pending.values())p.reject(new Error(msg));this.pending.clear();};
    child.once('error',err=>fail('无法启动 Python 绘图进程：'+err.message));
    child.once('close',(code)=>fail('绘图进程已退出，请重新打开数据。请检查 Python、NumPy 与 Matplotlib。 '+diagnostic.slice(-1200)+' ('+code+')'));
    child.stderr.on('data',d=>{diagnostic=(diagnostic+d.toString()).slice(-3000);});
    child.stdin.on('error',()=>{});
    readline.createInterface({input:child.stdout}).on('line',line=>{
      let reply;try{reply=JSON.parse(line);}catch{return;}
      const p=this.pending.get(reply.id);if(!p)return;
      this.pending.delete(reply.id); if(reply.ok)p.resolve(reply.value);else p.reject(new Error(reply.error));
    });
  }
  call(body){
    this.start();const id=++this.next;
    return new Promise((resolve,reject)=>{this.pending.set(id,{resolve,reject});this.child.stdin.write(JSON.stringify({...body,id})+'\n','utf8',err=>{if(err&&this.pending.delete(id))reject(err);});});
  }
  close(){if(this.child)this.child.stdin.end();}
}
module.exports=WorkerClient;
