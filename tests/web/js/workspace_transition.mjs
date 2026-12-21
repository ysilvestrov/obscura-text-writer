// WORKSPACE-TRANSITION: one transition per scene+tab choice; the editor shows a loading state until the material
// arrives, a failure state with a retry when it does not, and only the latest transition puts its material in.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const {createTransition,createMaterialRender}=await import(pathToFileURL(root+'/src/storygen/web/static/workspace-transition.js'));

let focused=null;
function element(tag='div'){
  const node={tag,attributes:{},children:[],className:'',textContent:'',disabled:false,parent:null,
    setAttribute(key,value){this.attributes[key]=String(value)},getAttribute(key){return this.attributes[key]??null},
    append(...items){for(const item of items){item.parent=this;this.children.push(item)}},
    prepend(...items){for(const item of items.reverse()){item.parent=this;this.children.unshift(item)}},
    remove(){if(this.parent)this.parent.children=this.parent.children.filter(child=>child!==this);this.parent=null},
    querySelector(selector){return this.children.find(child=>'.'+child.className===selector)||null},
    contains(other){return other===this||this.children.some(child=>child.contains(other))},
    focus(){focused=this}};
  return node;
}
function fakeDocument(){
  const material=element('section'),save=element('button');
  return {material,save,get activeElement(){return focused},createElement:tag=>element(tag),querySelector:selector=>({'#workspace-material':material,'#save-text':save})[selector]||null};
}
function deferred(){let resolve,reject;const promise=new Promise((ok,fail)=>{resolve=ok;reject=fail});return {promise,resolve,reject}}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const version=(id,text)=>({text,version:{id,content_format:'plain'}});

function setup(scenes){
  const doc=fakeDocument(),requests=[],pending=new Map(),loads=[],busy=[],events=[],editor={writes:[],readOnly:[],placeholders:[]};
  const state={scene:scenes[0],view:{scenes},mode:'plan',dirty:false,saving:false,bufferEpoch:1,bufferOrigin:'current',loading:null,loadFailed:null};
  const api=url=>{requests.push(url);const d=deferred();pending.set(url,[...(pending.get(url)||[]),d]);return d.promise};
  const answer=(url,value)=>{const d=pending.get(url).shift();d.resolve(value)};
  const fail=(url,error)=>{const d=pending.get(url).shift();d.reject(error)};
  const loadBuffer=(scene,mode,text,origin,ref)=>{loads.push({scene,mode,text,origin,ref});state.scene=scene;state.mode=mode;state.dirty=false;state.bufferEpoch++;state.loading=null;state.loadFailed=null;state.bufferOrigin=origin};
  const textEditor={write:(text,options)=>editor.writes.push([text,options.material]),readOnly:value=>editor.readOnly.push(value),placeholder:text=>editor.placeholders.push(String(text))};
  const briefCalls=[];
  const loadBriefMaterial=async(_api,scene)=>{briefCalls.push(scene.id);return {scene:{...scene,revision:scene.revision+1},material:version('b9','бриф')}};
  const render=createMaterialRender(doc,{onRetry:()=>{}});
  const transition=createTransition({state,api,loadBuffer,textEditor,loadBriefMaterial,render:current=>{render(current);busy.push(doc.material.getAttribute('aria-busy'))},emit:name=>events.push(name)});
  return {state,doc,requests,answer,fail,loads,busy,events,editor,briefCalls,transition};
}
const s1={id:'s1',revision:1,beats:'план 1',heads:{prose:'p1'}};
const s2={id:'s2',revision:3,beats:'план 2',heads:{prose:'p2',draft:'d2',brief:'b2'}};
const s3={id:'s3',revision:1,beats:'план 3',heads:{prose:'q3'}};

// The loading state: scene and tab of the target, an empty read-only editor, busy; then exactly one loadBuffer.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s2,'prose');
  assert.deepEqual([t.state.scene.id,t.state.mode,t.state.bufferOrigin,t.state.dirty,t.state.bufferEpoch],['s2','prose','loading',false,2]);
  assert.deepEqual([t.state.loading.sceneId,t.state.loading.mode,t.state.loadFailed],['s2','prose',null]);
  assert.deepEqual(t.busy,['true']);
  assert.deepEqual(t.editor.writes,[['','prose']]);assert.deepEqual(t.editor.readOnly,[true]);assert.deepEqual(t.editor.placeholders,['Завантаження…']);
  assert.deepEqual(t.events,['scene-selected','editor-state-changed']);
  assert.equal(t.doc.save.disabled,true);
  assert.deepEqual(t.requests,['/api/versions/p2']);
  t.answer('/api/versions/p2',version('p2','текст'));
  assert.equal(await opened,true);
  assert.equal(t.loads.length,1);
  assert.deepEqual([t.loads[0].scene.id,t.loads[0].mode,t.loads[0].text,t.loads[0].origin,t.loads[0].ref.id],['s2','prose','текст','current','p2']);
  assert.equal(t.state.loading,null);
  assert.deepEqual(t.busy,['true','false']);
  assert.deepEqual(t.doc.material.children,[]);
}

// The same scene: only the tab changes, so no scene-selected.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s1,'prose');
  assert.deepEqual(t.events,['editor-state-changed']);
  t.answer('/api/versions/p1',version('p1','проза 1'));
  assert.equal(await opened,true);
}

// Two transitions in a row, the first answer arrives second: only the latest lands.
{
  const t=setup([s1,s2,s3]);
  const first=t.transition.open(s2,'prose'),second=t.transition.open(s3,'prose');
  t.answer('/api/versions/q3',version('q3','проза 3'));
  assert.equal(await second,true);
  t.answer('/api/versions/p2',version('p2','текст'));
  assert.equal(await first,false);
  assert.deepEqual(t.loads.map(load=>load.scene.id),['s3']);
  assert.equal(t.doc.material.getAttribute('aria-busy'),'false');
}

// A superseded transition that fails late writes no failure state.
{
  const t=setup([s1,s2,s3]);
  const first=t.transition.open(s2,'prose'),second=t.transition.open(s3,'prose');
  t.answer('/api/versions/q3',version('q3','проза 3'));
  assert.equal(await second,true);
  t.fail('/api/versions/p2',new Error('404'));
  assert.equal(await first,false);
  assert.deepEqual([t.state.loadFailed,t.state.bufferOrigin,t.state.scene.id],[null,'current','s3']);
  assert.deepEqual(t.doc.material.children,[]);
}

// A double click on the same target: one request, one loadBuffer, not busy afterwards.
{
  const t=setup([s1,s2,s3]);
  const first=t.transition.open(s2,'prose'),second=t.transition.open(s2,'prose');
  assert.equal(t.state.bufferEpoch,2);
  assert.deepEqual(t.requests,['/api/versions/p2']);
  t.answer('/api/versions/p2',version('p2','текст'));
  assert.deepEqual([await first,await second],[true,true]);
  assert.equal(t.loads.length,1);
  assert.equal(t.doc.material.getAttribute('aria-busy'),'false');
}

// A failed load: the failure state with the reason and a retry button; retry loads once and clears it.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s2,'prose');
  t.fail('/api/versions/p2',new Error('404'));
  assert.equal(await opened,false);
  assert.equal(t.loads.length,0);
  assert.deepEqual(t.state.loadFailed,{sceneId:'s2',mode:'prose',reason:'404'});
  assert.deepEqual([t.state.bufferOrigin,t.state.loading],['failed',null]);
  assert.deepEqual(t.busy,['true','false']);
  assert.deepEqual(t.editor.placeholders,['Завантаження…','404']);
  const failure=t.doc.material.querySelector('.material-load-failure');
  assert.deepEqual(failure.children.map(child=>child.textContent),['404','Спробувати ще']);
  assert.equal(t.doc.save.disabled,true);
  const retried=t.transition.retry();
  assert.equal(t.state.loading.mode,'prose');
  assert.equal(t.doc.material.querySelector('.material-load-failure'),null);
  t.answer('/api/versions/p2',version('p2','текст'));
  assert.equal(await retried,true);
  assert.equal(t.loads.length,1);
  assert.deepEqual([t.state.loadFailed,t.state.bufferOrigin],[null,'current']);
}

// Retry without a failure does nothing.
{
  const t=setup([s1,s2,s3]);
  assert.equal(await t.transition.retry(),false);
  assert.deepEqual([t.requests,t.state.bufferEpoch],[[],1]);
}

// Freshness: the head moved while the material was loading, so the newer version is loaded with the newer scene.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s2,'prose');
  t.state.view={scenes:[s1,{...s2,revision:4,heads:{...s2.heads,prose:'p3'}},s3]};
  t.answer('/api/versions/p2',version('p2','старий'));
  await tick();
  assert.deepEqual(t.requests,['/api/versions/p2','/api/versions/p3']);
  t.answer('/api/versions/p3',version('p3','новий'));
  assert.equal(await opened,true);
  assert.equal(t.loads.length,1);
  assert.deepEqual([t.loads[0].ref.id,t.loads[0].text,t.loads[0].scene.revision],['p3','новий',4]);
}

// Freshness gives up after three loads that all came back behind the head.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s2,'prose');
  for(const [head,answered] of [['p3','p2'],['p4','p3'],['p5','p4']]){
    t.state.view={scenes:[s1,{...s2,revision:Number(head.slice(1)),heads:{...s2.heads,prose:head}},s3]};
    t.answer('/api/versions/'+answered,version(answered,'текст'));
    await tick();
  }
  assert.equal(await opened,false);
  assert.deepEqual(t.requests,['/api/versions/p2','/api/versions/p3','/api/versions/p4']);
  assert.equal(t.loads.length,0);
  assert.deepEqual(t.state.loadFailed,{sceneId:'s2',mode:'prose',reason:'workspace.load_failed'});
  assert.equal(t.doc.material.querySelector('.material-load-failure').children[0].textContent,'Матеріал не завантажено');
}

// A material without a head loads as empty text without a request.
{
  const t=setup([s1,s2,s3]);
  assert.equal(await t.transition.open(s1,'draft'),true);
  assert.deepEqual([t.requests,t.loads[0].text,t.loads[0].ref],[[],'',null]);
}

// Plan and review: no request, the scene's beats or an empty text.
{
  const t=setup([s1,s2,s3]);
  assert.equal(await t.transition.open(s2,'plan'),true);
  assert.equal(await t.transition.open(s2,'review'),true);
  assert.deepEqual(t.requests,[]);
  assert.deepEqual(t.loads.map(load=>[load.mode,load.text,load.ref]),[['plan','план 2',null],['review','',null]]);
}

// Brief: through loadBriefMaterial, with the scene it returns; a proposal differing from the head is not "stale".
{
  const t=setup([s1,s2,s3]);
  assert.equal(await t.transition.open(s2,'brief'),true);
  assert.deepEqual(t.briefCalls,['s2']);
  assert.deepEqual([t.loads[0].scene.revision,t.loads[0].text,t.loads[0].ref.id],[4,'бриф','b9']);
}

// A foreign loadBuffer during the wait cancels the transition: its answer is dropped and the panel is not busy.
{
  const t=setup([s1,s2,s3]);
  const opened=t.transition.open(s2,'prose');
  t.state.loading=null;t.state.bufferOrigin='history';
  t.answer('/api/versions/p2',version('p2','текст'));
  assert.equal(await opened,false);
  assert.equal(t.loads.length,0);
  assert.equal(t.doc.material.getAttribute('aria-busy'),'false');
}

// The render alone, as the editor-state-changed listener calls it after a foreign loadBuffer: no busy, no failure.
{
  const doc=fakeDocument(),render=createMaterialRender(doc,{onRetry:()=>{}});
  render({loading:null,loadFailed:{sceneId:'s2',mode:'prose',reason:'404'}});
  assert.equal(doc.material.children.length,1);
  render({loading:null,loadFailed:null});
  assert.deepEqual([doc.material.getAttribute('aria-busy'),doc.material.children],['false',[]]);
}
// The failure block (role="alert") is rebuilt only for a new failure: a render over the same failure keeps the node,
// so a screen reader does not announce it again and a focused «Спробувати ще» keeps its focus.
{
  const doc=fakeDocument(),render=createMaterialRender(doc,{onRetry:()=>{}});
  const failed={sceneId:'s2',mode:'prose',reason:'404'};
  render({loading:null,loadFailed:failed});
  const first=doc.material.children[0];
  render({loading:null,loadFailed:failed});
  assert.deepEqual([doc.material.children.length,doc.material.children[0]===first],[1,true]);
  render({loading:null,loadFailed:{...failed}});
  assert.deepEqual([doc.material.children.length,doc.material.children[0]===first],[1,false]);
  const second=doc.material.children[0];
  render({loading:null,loadFailed:null});
  render({loading:null,loadFailed:failed});
  assert.deepEqual([doc.material.children.length,doc.material.children[0]===first,doc.material.children[0]===second],[1,false,false]);
}
// «Спробувати ще» is removed by its own click: the focus it held goes to the material panel; a focus elsewhere stays.
{
  const doc=fakeDocument(),render=createMaterialRender(doc,{onRetry:()=>{}}),elsewhere=element('button');
  const failed={sceneId:'s2',mode:'prose',reason:'404'};
  render({loading:null,loadFailed:failed});
  doc.material.children[0].children[1].focus();
  render({loading:{token:1},loadFailed:null});
  assert.equal(doc.activeElement===doc.material,true);
  render({loading:null,loadFailed:{...failed}});
  elsewhere.focus();
  render({loading:{token:2},loadFailed:null});
  assert.equal(doc.activeElement===elsewhere,true);
}
console.log('workspace transition: loading, failure, retry, freshness and latest-wins passed');
