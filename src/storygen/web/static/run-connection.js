// R20-WORKSPACE-S12: follows one run until it ends. EventSource gives the same `error` for a normal end, a drop and an
// error answer, so an `error` only means «this stream is over»: the state GET says why. No DOM here; runs.js draws.
export const RETRY_MS=2000,LOST_MS=5000,READ_MS=10000;

// read(signal): GET of the run. settle(answer): draws it, true once the run has ended. handle(event): one stream event.
// lost(on): the stream has been away for LOST_MS / is back. gone(error): the server no longer has the run.
export function trackRun(runId,{read,settle,handle,lost,gone}){
  let source=null,last=0,turn=0,stopped=false,failedAt=0,retryTimer=null,lostTimer=null,limit=null,request=null,shown=false;
  const base=`/api/runs/${runId}/events`;
  function connected(){clearTimeout(lostTimer);lostTimer=null;if(shown){shown=false;lost(false)}}
  function stop(){if(stopped)return;stopped=true;source?.close();source=null;clearTimeout(retryTimer);dropRequest();connected()}
  function dropRequest(){clearTimeout(limit);request?.abort();request=null}
  function open(){
    const own=source=new EventSource(last?`${base}?after=${last}`:base);
    own.onopen=()=>{if(source===own)connected()};
    own.onmessage=message=>{if(source!==own)return;const event=JSON.parse(message.data);last=event.seq;return handle(event)};
    own.onerror=()=>{
      if(source!==own)return;
      own.close();source=null;failedAt=Date.now();
      lostTimer??=setTimeout(()=>{shown=true;lost(true)},LOST_MS);
      return check();
    };
  }
  // The newest call wins: the older request is aborted, its answer is ignored and never retried.
  async function check(){
    if(stopped)return;
    dropRequest();clearTimeout(retryTimer);
    const own=++turn,controller=request=new AbortController();
    limit=setTimeout(()=>controller.abort(),READ_MS);
    let answer=null,failure=null;
    try{answer=await read(controller.signal);if(!answer?.run)failure=new Error('no run in the answer')}
    catch(error){failure=error}
    if(stopped||own!==turn)return;
    clearTimeout(limit);request=null;
    if(failure?.status===404){stop();gone(failure);return}
    if(failure){retryTimer=setTimeout(check,RETRY_MS);return}
    if(settle(answer)){stop();return}
    if(!source)retryTimer=setTimeout(open,Math.max(0,RETRY_MS-(Date.now()-failedAt)));
  }
  open();
  return {check,stop};
}
