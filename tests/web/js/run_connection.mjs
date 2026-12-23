// R20-WORKSPACE-S12: run-connection.js with a fake clock, a fake EventSource and a scripted state GET.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {trackRun}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/run-connection.js'));
let now=1000,timers=[],sources=[];
Date.now=()=>now;
globalThis.setTimeout=(fn,ms)=>{const timer={fn,at:now+ms};timers.push(timer);return timer};
globalThis.clearTimeout=timer=>{timers=timers.filter(item=>item!==timer)};
globalThis.EventSource=class{constructor(url){this.url=url;this.closed=false;sources.push(this)}close(){this.closed=true}};
const flush=async()=>{for(let i=0;i<8;i++)await new Promise(setImmediate)};
async function pass(ms){
  await flush();  // answers already on their way arrive before the clock moves
  const end=now+ms;
  for(;;){const next=timers.filter(timer=>timer.at<=end).sort((a,b)=>a.at-b.at)[0];if(!next)break;timers=timers.filter(timer=>timer!==next);now=next.at;next.fn();await flush()}
  now=end;await flush();
}
const RUNNING={run:{state:'running'}},DONE={run:{state:'completed'}};
const fail=status=>Object.assign(new Error('HTTP '+status),{status});
// answers: one per GET, the last one repeats; an Error is thrown, a function is called with the abort signal.
function start(...answers){
  timers=[];sources=[];
  const log=[],events=[];let reads=0;
  const tracker=trackRun('r',{
    read:async signal=>{const answer=answers[Math.min(reads++,answers.length-1)];if(answer instanceof Error)throw answer;return typeof answer==='function'?answer(signal):answer},
    settle:answer=>{log.push(answer.run.state);return answer.run.state!=='running'},
    handle:event=>{events.push(event.seq);return event.type==='state'?tracker.check():undefined},
    lost:on=>log.push(on?'lost':'back'),gone:error=>log.push('gone '+error.message)});
  return {tracker,log,events,reads:()=>reads,push:(seq,type='delta')=>sources.at(-1).onmessage({data:JSON.stringify({seq,type})})};
}
const urls=()=>sources.map(source=>source.url);

// 1. A normal end: the state event reads the end, nothing is said about the connection, nothing runs afterwards.
{
  const t=start(DONE);sources[0].onopen();await t.push(1,'state');sources[0].onerror();await pass(60000);
  assert.deepEqual([t.log,t.reads(),sources.length,sources[0].closed,timers.length],[['completed'],1,1,true,0]);
}
// 2. The stream ended before it delivered the state event: the end comes from the state GET.
{
  const t=start(DONE);sources[0].onopen();t.push(1);sources[0].onerror();await pass(60000);
  assert.deepEqual([t.log,t.reads(),sources.length,timers.length],[['completed'],1,1,0]);
}
// 3. An outage: the warning comes after 5 s, once; the stream resumes after the last event and the warning goes.
{
  const t=start(new TypeError('offline'),new TypeError('offline'),new TypeError('offline'),RUNNING);
  sources[0].onopen();t.push(1);t.push(7);sources[0].onerror();assert.equal(sources[0].closed,true);
  await pass(4999);assert.deepEqual(t.log,[]);
  await pass(1);assert.deepEqual(t.log,['lost']);
  await pass(3000);assert.deepEqual([t.log,urls()],[['lost','running'],['/api/runs/r/events','/api/runs/r/events?after=7']]);
  sources[1].onopen();t.push(8);
  assert.deepEqual([t.log,t.events],[['lost','running','back'],[1,7,8]]);
  await pass(60000);assert.deepEqual([t.log.length,sources.length],[3,2]);
}
// 4. A drop shorter than 5 s says nothing. A second drop counts from its own start.
{
  const t=start(RUNNING);sources[0].onopen();sources[0].onerror();await pass(2000);sources[1].onopen();
  await pass(1000);sources[1].onerror();await pass(2000);sources[2].onopen();await pass(60000);
  assert.deepEqual([t.log,sources.length],[['running','running'],3]);
}
// The stream keeps failing while the state GET answers: the wait is counted from the first failure.
{
  const t=start(RUNNING);sources[0].onopen();sources[0].onerror();
  await pass(2000);sources[1].onerror();await pass(2000);sources[2].onerror();await pass(999);
  assert.equal(t.log.includes('lost'),false);await pass(1);assert.equal(t.log.at(-1),'lost');
}
// 5. The very first opening is refused: no event yet, so the stream reopens from the beginning.
{
  const t=start(RUNNING);sources[0].onerror();await pass(2000);
  assert.deepEqual([t.log,urls()],[['running'],['/api/runs/r/events','/api/runs/r/events']]);
}
// 6. The state GET after the state event fails once (500 or 429, an answer without a run): it is repeated.
for(const broken of [fail(500),fail(429),{detail:'not JSON'}]){
  const t=start(broken,DONE);sources[0].onopen();await t.push(1,'state');
  assert.deepEqual(t.log,[]);await pass(2000);
  assert.deepEqual([t.log,t.reads(),sources[0].closed,timers.length],[['completed'],2,true,0]);
}
// While the stream is open a failing state GET is not a lost connection.
{
  const t=start(fail(500));sources[0].onopen();await t.push(1,'state');await pass(20000);
  assert.deepEqual([t.log,t.reads()],[[],11]);
}
// 7. The run is gone: the warning goes, the server's error is handed over once, every request stops.
{
  const t=start(new TypeError('offline'),new TypeError('offline'),new TypeError('offline'),fail(404));
  sources[0].onopen();sources[0].onerror();await pass(60000);
  assert.deepEqual([t.log,t.reads(),sources.length,timers.length],[['lost','back','gone HTTP 404'],4,1,0]);
}
// 9. Stopping during an outage: the warning goes, a late answer and late events change nothing.
{
  let answer,signal;const t=start(new TypeError('offline'),given=>new Promise(resolve=>{answer=resolve;signal=given}));
  sources[0].onopen();sources[0].onerror();await pass(5000);assert.deepEqual(t.log,['lost']);
  assert.equal(signal.aborted,false);t.tracker.stop();assert.deepEqual([signal.aborted,timers.length],[true,0]);answer(DONE);await pass(60000);sources[0].onerror();t.push(9);await t.tracker.check();
  assert.deepEqual([t.log,t.events,t.reads(),sources.length,timers.length],[['lost','back'],[],2,1,0]);
}
// A hung state GET is cut after 10 s and repeated.
{
  const hung=signal=>new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(signal.reason)));
  const t=start(hung,DONE);sources[0].onopen();t.push(1,'state');
  await pass(9999);assert.equal(t.reads(),1);await pass(2001);
  assert.deepEqual([t.log,t.reads()],[['completed'],2]);
}
// The newest state GET wins; the older one neither draws nor repeats.
{
  let older,signal;const t=start(given=>new Promise((_,reject)=>{older=reject;signal=given}),DONE);
  sources[0].onopen();t.push(1,'state');await t.push(2,'state');assert.equal(signal.aborted,true);older(fail(500));await pass(60000);
  assert.deepEqual([t.log,t.reads()],[['completed'],2]);
}
console.log('run connection passed');
