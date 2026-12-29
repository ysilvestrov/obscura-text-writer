// DRAFT-CHAIN on the run row (runs.js): it goes on from run to run, waits between them, opens «Чернетка» at the end and offers
// one way to continue. The page elements are those of runs_auto_retry.mjs.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const created=[],listeners=new Map(),elements=new Map();
class Element{
  value='';textContent='';disabled=false;hidden=false;dataset={storyId:'s'};children=[];handlers={};classList={toggle(){},contains(){return false}};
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

const scene={id:'c',story_id:'s',position:0,revision:3,title:'Сцена',beats:'План',target_words:400,heads:{brief:'v1',draft:'v2'},character_ids:[]};
const MODES={draft:{mode:'stage',stage:'draft'},edit:{mode:'edit_loop'},literary:{mode:'literary'},rewrite:{mode:'rewrite'}};
const runOf=(id,step,state,error=null)=>({id,story_id:'s',request_id:'q-'+id,state,created_at:'2026-12-20T10:00:00+00:00',request:{story_id:'s',scene_id:'c',...MODES[step],draft_chain:{id:'k',step}},
  tasks:[],cursor:0,error,warning:null,planned_telemetry:{roles:{writer:{provider:'p',model:'m'}},calls:2},checkpoint:null});
const chain=(step,extra={})=>({step,total:4,next_run_id:null,stopped:null,can_continue:false,done:null,...extra});
const server={runs:{one:[runOf('one','draft','running'),chain(1)]},list:['one'],posted:[]};
const response=data=>({ok:true,json:async()=>structuredClone(data)});
const log=[];
globalThis.fetch=async(url,options)=>{
  log.push(url);
  if(options?.method==='POST'){server.posted.push(url);return response(server.runs.four[0])}
  const id=url.match(/^\/api\/runs\/([a-z]+)$/)?.[1];
  if(id){const [run,block]=server.runs[id];return response({run,attempts:[],partial:'',progress:null,auto_retry_pending:null,chain:block})}
  if(url.endsWith('/runs'))return response({runs:server.list.map(key=>server.runs[key][0])});
  if(url.includes('readiness'))return response({operations:{},ready:true,roles:{},calls:1});
  return response({story:{id:'s',revision:0,writing_mode:'obscura'},scenes:[scene],sources:[]});
};
globalThis.EventSource=class{constructor(url){this.url=url;this.closed=false;globalThis.EventSource.last=this}close(){this.closed=true}};
element('#live-text').closest=()=>null;
await import(pathToFileURL(root+'/src/storygen/web/static/runs.js'));
const {state}=await import(pathToFileURL(root+'/src/storygen/web/static/editor.js'));
const {t}=await import(pathToFileURL(root+'/src/storygen/web/static/i18n.js'));
const {registerWorkspaceCommand}=await import(pathToFileURL(root+'/src/storygen/web/static/workspace-commands.js'));
const shown=[];registerWorkspaceCommand('show',async mode=>{shown.push(mode)});
const tick=async()=>{for(let i=0;i<20;i++)await new Promise(setImmediate)};
const push=async()=>{globalThis.EventSource.last.onmessage({data:JSON.stringify({seq:++push.seq,type:'state',data:{}})});await tick()};push.seq=0;
const texts=node=>[node.textContent,...node.children.flatMap(texts)].filter(Boolean);
const row=()=>texts(element('#run-status'));
const button=key=>created.find(e=>e.onclick&&e.textContent===t(key));
const offered=key=>!created.find(e=>e.children.includes(button(key))).hidden;
await tick();
Object.assign(state,{scene,mode:'brief',dirty:false,saving:false,bufferOrigin:'current',view:{story:{id:'s',revision:0,writing_mode:'obscura'},scenes:[scene]}});
assert.equal(state.workspaceRun.id,'one');
assert.ok(row().includes('Чернетка з вичиткою: крок 1 із 4 · '+t('m_b4232dd37ccb')+' · p / m'));

// Between two steps: the run is over, the next one is not queued. The row stays «running», the stream open.
server.runs.one=[runOf('one','draft','completed'),chain(1)];
const first=globalThis.EventSource.last;await push();
assert.deepEqual([state.workspaceRun.state,first.closed],['running',false]);
// The next run: the row follows it, no material opens.
server.runs.one[1]=chain(1,{next_run_id:'two'});server.runs.two=[runOf('two','edit','running'),chain(2)];server.list=['one','two'];
await push();
assert.deepEqual([state.workspaceRun.id,first.closed,globalThis.EventSource.last.url,shown],['two',true,'/api/runs/two/events',[]]);

// A stop between steps names its reason and offers one way on.
server.runs.two=[runOf('two','edit','completed'),chain(2,{stopped:{step:'edit',reason:'Модель, ліміт або ціну змінено після вашої згоди',final:false},can_continue:true})];
await push();
assert.ok(row().includes('Чернетка з вичиткою зупинилася: Модель, ліміт або ціну змінено після вашої згоди'));
assert.deepEqual(['draft_chain.ui.continue','m_7a9c5a57576c','m_a50d268827d2'].map(offered),[true,false,false]);
const asked=[];document.addEventListener('draft-chain-continue',event=>asked.push(event.detail.id));
await button('draft_chain.ui.continue').onclick();assert.deepEqual(asked,['two']);

// A failed step: its own error, the same way on.
server.runs.three=[runOf('three','literary','running'),chain(3)];server.list.push('three');
document.dispatchEvent(new CustomEvent('draft-chain-started',{detail:server.runs.three[0]}));await tick();
assert.equal(offered('draft_chain.ui.continue'),false);
server.runs.three=[runOf('three','literary','failed','Збій'),chain(3,{stopped:{step:'literary',reason:'Збій',final:false},can_continue:true})];
await push();
assert.deepEqual([row().filter(text=>text.includes('Збій')),offered('draft_chain.ui.continue'),offered('m_7a9c5a57576c')],[['Збій'],true,false]);

// «Стоп» pressed on a run the chain has left: the row goes to the run that was stopped.
server.runs.four=[runOf('four','rewrite','cancellation_requested'),chain(4)];server.list.push('four');
state.workspaceRun=server.runs.three[0];
await button('m_8b4c2025378a').onclick();await tick();
assert.deepEqual([server.posted,state.workspaceRun.id],[['/api/runs/three/cancel'],'four']);

// The end opens «Чернетка», once; over unsaved text or in another scene only the row says so.
const end=async(id,setup)=>{
  server.runs[id]=[runOf(id,'rewrite','running'),chain(4)];server.list.push(id);
  document.dispatchEvent(new CustomEvent('draft-chain-started',{detail:server.runs[id][0]}));await tick();
  server.runs[id]=[runOf(id,'rewrite','completed'),chain(4,{done:{version_id:'v2',notes:2,unplaced:[]}})];
  shown.length=0;setup();await push();return [...shown];
};
assert.deepEqual(await end('five',()=>{}),['draft']);
assert.ok(row().includes('Чернетка з вичиткою готова. Зауваг, переданих на переписування: 2.'));
assert.equal(offered('draft_chain.ui.continue'),false);
assert.deepEqual(await end('six',()=>{state.dirty=true}),[]);
state.dirty=false;
assert.deepEqual(await end('seven',()=>{state.scene={...scene,id:'other'}}),[]);
console.log('draft chain row passed');
