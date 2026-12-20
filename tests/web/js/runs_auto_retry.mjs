// RUN-AUTO-RETRY §4, §5: the card of a stopped run reads its readiness again while the memory carry runs
// (`carry_pending`), and a running run shows «Повтор після збою» while it waits for its automatic retry.
// Fake 3 s timers: the test fires them; every other timer runs as usual.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const mode=process.argv[2],root=process.argv[3];
const created=[],listeners=new Map(),elements=new Map();
class Element{
  value='';textContent='';disabled=false;hidden=false;dataset={storyId:'s'};children=[];handlers={};classList={toggle(){}};
  setAttribute(name,value){this[name]=value}
  addEventListener(name,handler){this.handlers[name]=handler}
  replaceChildren(){for(const child of this.children)child.parent=null;this.children=[]}
  append(...items){for(const item of items)item.parent=this;this.children.push(...items)}
  focus(){}
  get isConnected(){return !!this.parent}
  remove(){if(this.parent)this.parent.children.splice(this.parent.children.indexOf(this),1);this.parent=null}
  showModal(){}
  close(){this.handlers.close?.()}
  // The progress block looks up its own parts by class; the stub never reorders nodes.
  querySelector(selector){const find=node=>{for(const child of node.children){if(String(child.className).split(' ').includes(selector.slice(1)))return child;const found=find(child);if(found)return found}return null};return find(this)}
  after(){}
  before(item){item.parent=this.parent;this.parent.children.splice(this.parent.children.indexOf(this),0,item)}
}
function element(id){if(!elements.has(id))elements.set(id,new Element());return elements.get(id)}
globalThis.document={body:new Element(),activeElement:null,querySelector:element,querySelectorAll:()=>[],createElement:()=>{const e=new Element();created.push(e);return e},
  addEventListener(name,handler){if(!listeners.has(name))listeners.set(name,[]);listeners.get(name).push(handler)},
  dispatchEvent(event){dispatched.push(event.type);for(const handler of listeners.get(event.type)||[])handler(event)}};
const dispatched=[];
globalThis.CustomEvent=class {constructor(type,init){this.type=type;this.detail=init?.detail}};
globalThis.queueMicrotask=globalThis.queueMicrotask||(fn=>Promise.resolve().then(fn));
const fakeTimers=[],realTimeout=globalThis.setTimeout,realClear=globalThis.clearTimeout;
globalThis.setTimeout=(fn,ms,...args)=>{if(ms===3000){const timer={fn,fake:true,cleared:false,fired:false};fakeTimers.push(timer);return timer}const timer=realTimeout(fn,ms,...args);timer.unref();return timer};
globalThis.clearTimeout=timer=>{if(timer?.fake){timer.cleared=true;return}realClear(timer)};
globalThis.setInterval=()=>({unref(){}});
const store=new Map();
globalThis.sessionStorage={getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};

const CARRY={ready:false,reason:'Пам’ять переноситься',reason_code:'carry_pending',roles:{}};
const BLOCKED={ready:false,reason:'Перенос зупинився',reason_code:'carry_blocked',roles:{}};
const READY={ready:true,reason:null,roles:{planner:{provider:'p',model:'m'}},calls:2,auto_retries:1};
const scene={id:'c',story_id:'s',position:0,revision:3,title:'Сцена',beats:'План',target_words:400,heads:{brief:'v1'},character_ids:[]};
const server={state:'failed',pending:null,answer:null,gate:null,fail:false,posted:[],tasks:[{stage:'brief',scene_id:'c'}],attempts:1};
const reads=()=>log.filter(url=>url==='/api/runs/r/readiness').length;
const log=[];
const runOf=(id,state)=>({id,story_id:'s',request_id:'q-'+id,state,created_at:'2026-12-20T10:00:00+00:00',request:{story_id:'s',mode:'stage',stage:'brief',scene_id:'c'},
  tasks:server.tasks,cursor:0,error:null,warning:null,planned_telemetry:{roles:{planner:{provider:'p',model:'m'}},calls:2},auto_retried:[]});
const response=data=>({ok:true,json:async()=>structuredClone(data)});
globalThis.fetch=async(url,options)=>{
  log.push(url);
  if(options?.method==='POST'){server.posted.push(url);if(url.endsWith('/pause'))return response(runOf('r','pause_requested'));server.state='running';return response(runOf('r','running'))}
  if(url==='/api/runs/r/readiness'){if(server.gate)await server.gate;if(server.fail)return {ok:false,status:500,json:async()=>({detail:'Сервер недоступний'})};return response(server.answer)}
  if(url==='/api/runs/r')return response({run:runOf('r',server.state),attempts:Array.from({length:server.attempts},(_,i)=>({id:'a'+i,stage:'brief',scene_id:'c',state:server.state,result_version_id:'v1',created_at:'2026-12-20T10:00:01+00:00'})),partial:'',progress:null,auto_retry_pending:server.pending});
  if(url==='/api/runs/r2')return response({run:runOf('r2','running'),attempts:[],partial:'',progress:null,auto_retry_pending:null});
  if(url==='/api/scenes/c/versions')return response({scene,versions:[{id:'v1',complete:true,stale:false}],acceptances:[]});
  if(url.endsWith('/runs'))return response({runs:[runOf('r',server.state)]});
  if(url.includes('readiness'))return response({operations:{}});
  return response({story:{id:'s',revision:0,writing_mode:'obscura'},scenes:[scene],sources:[]});
};
globalThis.EventSource=class{constructor(){this.closed=false;globalThis.EventSource.last=this}close(){this.closed=true}};
element('#live-text').closest=()=>null;

const setups={
  unlock:()=>{server.answer=CARRY},
  keeps:()=>{server.answer=CARRY},
  tick_error:()=>{server.answer=CARRY},
  blocked:()=>{server.answer=BLOCKED},
  cap:()=>{server.answer=CARRY},
  elsewhere:()=>{server.answer=CARRY},
  run_change:()=>{server.answer=CARRY},
  stale:()=>{server.answer=CARRY},
  refresh_error:()=>{server.answer=CARRY},
  held_error:()=>{server.state='needs_review';server.answer=CARRY},
  dialog:()=>{server.state='needs_review';server.answer=CARRY},
  // The waiting scene is the run's second (the progress title says «Сцена 2 з 2»), though it is the book's first.
  wait:()=>{server.state='running';server.tasks=[{stage:'brief',scene_id:'b'},{stage:'brief',scene_id:'c'}];server.pending={scene_id:'c',stage:'brief'};server.answer=READY},
  wait_prepare:()=>{server.state='running';server.pending={scene_id:null,stage:'prepare'};server.answer=READY},
};
setups[mode]();
await import(pathToFileURL(root+'/src/storygen/web/static/runs.js'));
const {state}=await import(pathToFileURL(root+'/src/storygen/web/static/editor.js'));
const {t,setLocale}=await import(pathToFileURL(root+'/src/storygen/web/static/i18n.js'));
state.view={story:{id:'s',revision:0,writing_mode:'obscura'},scenes:[scene]};
const tick=async()=>{for(let i=0;i<12;i++)await new Promise(setImmediate)};
const armed=()=>fakeTimers.filter(timer=>!timer.cleared&&!timer.fired).length;
const fire=async()=>{for(const timer of fakeTimers.filter(timer=>!timer.cleared&&!timer.fired)){timer.fired=true;timer.fn()}await tick()};
const byLabel=key=>created.find(e=>e.onclick&&e.textContent===t(key));
const resume=()=>byLabel('m_7a9c5a57576c');
const hintOf=button=>created.find(e=>e.id===button['aria-describedby']);
const lines=()=>element('#run-status').children.map(e=>e.textContent).filter(text=>text.startsWith('Повтор після збою')||text.startsWith('Retry after a failure'));
await tick();
// Counted from here: the reads the poll makes, not those of opening the card.
log.length=0;dispatched.length=0;

if(mode==='unlock'){
  // The carry ends: the third second's read unlocks the button with no scene-selected.
  assert.deepEqual([reads(),armed(),resume().disabled],[0,1,true]);
  server.answer=READY;await fire();
  assert.deepEqual([reads(),armed(),resume().disabled,dispatched.includes('scene-selected')],[1,0,false,false]);
}else if(mode==='keeps'){
  // A tick in flight keeps the refusal shown until its answer comes: no «no preview» flash.
  let open;server.gate=new Promise(resolve=>{open=resolve});server.answer=READY;
  await fire();
  assert.deepEqual([reads(),resume().disabled,hintOf(resume()).textContent],[1,true,'Пам’ять переноситься']);
  open();await tick();
  assert.deepEqual([reads(),resume().disabled,hintOf(resume()).textContent],[1,false,'']);
}else if(mode==='tick_error'){
  // A failed tick keeps the shown refusal, counts and arms the next tick, which unlocks the button.
  server.fail=true;await fire();
  assert.deepEqual([reads(),armed(),resume().disabled,hintOf(resume()).textContent],[1,1,true,'Пам’ять переноситься']);
  server.fail=false;server.answer=READY;await fire();
  assert.deepEqual([reads(),armed(),resume().disabled],[2,0,false]);
}else if(mode==='blocked'){
  // A blocked carry does not end by itself: no timer.
  assert.deepEqual([reads(),armed(),resume().disabled],[0,0,true]);
}else if(mode==='cap'){
  // 40 quiet reads per stop of a run, then the poll stops.
  for(let i=0;i<45;i++)await fire();
  assert.deepEqual([reads(),armed()],[40,0]);
  // Another read of the same refusal (story refreshed) does not start the count again.
  document.dispatchEvent(new CustomEvent('story-refreshed'));await tick();
  assert.deepEqual([reads(),armed()],[41,0]);
}else if(mode==='elsewhere'){
  // M-7: the poll spends its 40 reads; the run is then resumed from the chat (this card reads nothing meanwhile: its stream
  // is closed) and stops on carry_pending again, with a new attempt. The new stop gets its own 40 reads.
  for(let i=0;i<45;i++)await fire();
  assert.deepEqual([reads(),armed()],[40,0]);
  server.attempts=2;document.dispatchEvent(new CustomEvent('story-refreshed'));await tick();
  assert.deepEqual([reads(),armed()],[41,1]);
  for(let i=0;i<45;i++)await fire();
  assert.deepEqual([reads(),armed()],[81,0]);
}else if(mode==='run_change'){
  // A new active run cancels the timer of the stopped one.
  assert.equal(armed(),1);
  // A short run from the list (no plan yet) is drawn by drawPending before its details come.
  const {planned_telemetry,...short}=runOf('r2','running');
  document.dispatchEvent(new CustomEvent('run-enqueued',{detail:short}));
  assert.deepEqual([armed(),state.workspaceRun.id,'planned_telemetry' in state.workspaceRun],[0,'r2',false]);
  await tick();await fire();
  assert.deepEqual([reads(),armed(),state.workspaceRun.id],[0,0,'r2']);
}else if(mode==='stale'){
  // A tick answered after another run became active is dropped: it neither writes the old run's preview nor arms a timer.
  let open;server.gate=new Promise(resolve=>{open=resolve});
  await fire();
  const {planned_telemetry,...short}=runOf('r2','running');
  document.dispatchEvent(new CustomEvent('run-enqueued',{detail:short}));await tick();
  assert.deepEqual([reads(),armed(),state.workspaceRun.id],[1,0,'r2']);
  open();await tick();
  assert.deepEqual([reads(),armed(),state.workspaceRun.id],[1,0,'r2']);
}else if(mode==='refresh_error'){
  // A failed loud read is neither another code nor another run: the count goes on from where it was.
  for(let i=0;i<39;i++)await fire();
  assert.deepEqual([reads(),armed()],[39,1]);
  server.fail=true;document.dispatchEvent(new CustomEvent('story-refreshed'));await tick();
  assert.deepEqual([reads(),armed(),hintOf(resume()).textContent],[40,0,'Сервер недоступний']);
  server.fail=false;document.dispatchEvent(new CustomEvent('story-refreshed'));await tick();
  assert.deepEqual([reads(),armed()],[41,1]);
  await fire();
  assert.deepEqual([reads(),armed()],[42,0]);
}else if(mode==='held_error'){
  // The same holds when the failed loud read is the first read of a consent flow: its end does not restart the count.
  for(let i=0;i<39;i++)await fire();
  assert.deepEqual([reads(),armed()],[39,1]);
  server.fail=true;await byLabel('m_387c0a3209b9').onclick();await tick();
  assert.deepEqual([reads(),armed(),server.posted],[40,0,[]]);
  server.fail=false;document.dispatchEvent(new CustomEvent('story-refreshed'));await tick();
  assert.deepEqual([reads(),armed()],[41,1]);
  await fire();
  assert.deepEqual([reads(),armed()],[42,0]);
}else if(mode==='dialog'){
  // «Продовжити після прийнятого етапу» holds the poll while its dialog is open and re-arms it when the dialog closes.
  const accepted=byLabel('m_387c0a3209b9');
  assert.deepEqual([reads(),armed(),accepted.disabled],[0,1,false]);
  const first=accepted.onclick();await tick();
  assert.deepEqual([reads(),armed()],[1,0]);
  await fire();
  assert.equal(reads(),1);
  created.filter(e=>e.onclick&&e.textContent===t('dialog.cancel')).at(-1).onclick();await first;await tick();
  assert.deepEqual([reads(),armed(),server.posted],[1,1,[]]);
  const second=accepted.onclick();await tick();
  assert.deepEqual([reads(),armed()],[2,0]);
  created.filter(e=>e.onclick&&e.textContent===t('dialog.confirm')).at(-1).onclick();await second;await tick();
  assert.deepEqual([reads(),server.posted],[3,['/api/runs/r/continue-after-acceptance']]);
}else if(mode==='wait'){
  // After a reload the server's auto_retry_pending shows the line; the events keep it in step.
  const source=globalThis.EventSource.last;
  const push=async(seq,type,data={})=>{await source.onmessage({data:JSON.stringify({seq,type,data})});await tick()};
  assert.deepEqual(lines(),['Повтор після збою: завдання, сцена 2']);
  // Not a detail: the collapsed card hides `.run-detail`, and the wait has to show there too (S10).
  assert.deepEqual(element('#run-status').children.filter(e=>String(e.className).includes('run-auto-retry')).map(e=>e.className),['run-auto-retry']);
  setLocale('en');assert.deepEqual(lines(),['Retry after a failure: brief, scene 2']);setLocale('uk');
  await push(1,'progress',{calls:{done:1,planned:2}});
  assert.deepEqual(lines(),['Повтор після збою: завдання, сцена 2']);
  await push(2,'auto_retry',{scene_id:'c',stage:'brief'});
  assert.deepEqual(lines(),[]);
  // The failed attempt's «no usage» line stays when the wait line comes: the line is placed, not the card redrawn.
  await push(3,'stage_finished',{attempt_id:'a2',state:'failed',usage:{},finish_reason:null});
  await push(4,'auto_retry_wait',{scene_id:'c',stage:'draft',attempt_id:'a2',wait_s:15});
  assert.deepEqual([lines(),element('#run-status').children.filter(e=>e.textContent===t('m_59303d743463')).length],[['Повтор після збою: чернетка, сцена 2'],1]);
  await push(5,'stage_started',{stage:'draft',scene_id:'c',model:'m',provider:'p'});
  assert.deepEqual(lines(),[]);
  await push(6,'auto_retry_wait',{scene_id:'c',stage:'edit',attempt_id:'a3',wait_s:15});
  assert.deepEqual(lines(),['Повтор після збою: редактура, сцена 2']);
  server.state='cancelled';await push(7,'state',{state:'cancelled'});
  assert.deepEqual(lines(),[]);
}else if(mode==='wait_prepare'){
  // `prepare` has no scene: the line names the stage only; a pause drawn from this tab hides it.
  assert.deepEqual(lines(),['Повтор після збою: підготовка структури']);
  await byLabel('m_03498e395a43').onclick();await tick();
  assert.deepEqual(lines(),[]);
}
console.log('run card auto retry passed ('+mode+')');
process.exit(0);
