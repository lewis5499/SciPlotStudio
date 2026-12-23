'use strict';
// Diagnostic output for explicitly enabled, isolated smoke tests ONLY.
const fs=require('node:fs'), os=require('node:os'), path=require('node:path');
const {format}=require('node:util');

function createSmokeLog({userData,filename,stdout=process.stdout,stderr=process.stderr}={}){
  if(filename && !path.isAbsolute(filename))throw Error('SCIPLOT_SMOKE_LOG 必须是绝对路径。');
  // No test userData switch? Never write a log to the normal Electron profile.
  const location=filename||path.join(userData||fs.mkdtempSync(path.join(os.tmpdir(),'sciplot-smoke-log-')),'sciplot-smoke.log');
  fs.mkdirSync(path.dirname(location),{recursive:true});
  const disconnected=new Set();
  function record(stream,args){
    const line=Buffer.from(format(...args)+'\n','utf8');
    fs.appendFileSync(location,line); // Always durable before attempting the optional console.
    if(!stream||!Number.isInteger(stream.fd)||disconnected.has(stream))return false;
    try {
      // Stream.write()/console.log() can emit an asynchronous error after the
      // try block and trigger Electron's uncaught-exception dialog. Direct fd
      // writes deliver the OS result here, with no process-wide error handler.
      for(let i=0;i<line.length;)i+=fs.writeSync(stream.fd,line,i,line.length-i);
      return true;
    } catch(e) {
      if(e.code!=='EPIPE')throw e;
      disconnected.add(stream);
      return false;
    }
  }
  return {location,log:(...args)=>record(stdout,args),error:(...args)=>record(stderr,args)};
}
module.exports={createSmokeLog};
