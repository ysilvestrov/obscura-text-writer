import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {setImmediate as tick} from 'node:timers/promises';
class Element{
  constructor(tag=''){this.tag=tag;this.children=[];this.dataset={};this.value='';this.hidden=false;this.disabled=false;this.listeners={};}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  setAttribute(k,v){this[k]=v;}
  addEventListener(name,fn){this.listeners[name]=fn}
  showModal(){queueMicrotask(()=>this.children.at(-1).children[0].onclick())}
  close(){this.listeners.close?.()}
  remove(){}
  focus(){globalThis.focusedNode=this}
  set innerHTML(_){throw Error('Untrusted text may not become HTML');}
}
const nodes=Object.fromEntries(['memory-view','editor','save-text','save-state'].map(id=>['#'+id,new Element()]));
const events={};
globalThis.CustomEvent=class{constructor(type){this.type=type;}};
globalThis.document={body:new Element('body'),querySelector:id=>nodes[id],createElement:tag=>new Element(tag),createElementNS:(_,tag)=>new Element(tag),addEventListener:(type,fn)=>(events[type]??=[]).push(fn),dispatchEvent:event=>{for(const fn of events[event.type]||[])fn();}};
globalThis.confirm=()=>false;
const state={scene:{id:'s',story_id:'st',position:0,heads:{memory:'m'},revision:0},view:{scenes:[{id:'s',position:0,title:'Початок'},{id:'s2',position:1,title:'Друга'}]},mode:'memory',bufferOrigin:'current',bufferEpoch:1,dirty:false,saving:false};
let release,hold=false,fail=false,sent;
const response={scene:state.scene,expected_revision:0,fingerprint:'hash',memory_id:'m',can_save:true,
  rows:[{claim_id:'HIDDEN_ID',text:'Факт <img>',quote:'Доказ',supporting_quotes:['Ще один','Третій'],category:'facts',category_label:'Факт',forward:true,source_scene:1,source_title:'Початок'},
  {claim_id:'NO_SUPPORT',text:'Другий',quote:'Без додаткових',locations:['Дім / кухня','Двір'],participants:['Оля','Іван'],category:'facts',category_label:'Факт',forward:true,source_scene:1,source_title:'Початок'},
  {claim_id:'OTHER',text:'Інша сцена',quote:'Цитата',category:'timeline',category_label:'Хронологія',forward:true,source_scene:2,source_title:'Друга'},
  {claim_id:'UNKNOWN',text:'Невідоме джерело',quote:'Цитата',category:'facts',category_label:'Факт',forward:true,source_scene:null,source_title:'Попереднє джерело'}]};
const puts=[],factPuts=[],notices=[];let factGate=null,factFail=false;
const api=async(url,options)=>{
  if(options&&url.includes('/memory-facts/')){factPuts.push({url,body:options.body});if(factGate)await factGate;if(factFail)throw Error('Конфлікт фактів');return {revision:options.body.expected_revision+1};}
  if(options&&url.includes('/location-details/')){puts.push({url,body:options.body});return {story_revision:options.body.expected_revision+1,claim_id:'DET',mark:{mode:options.body.mode,hidden_at:[]}};}
  if(options){sent=options.body;if(hold)await new Promise(resolve=>release=resolve);if(fail)throw Error('Конфлікт');return {...response,rows:[{...response.rows[0],forward:false}]};}
  return {...response,scene:state.scene};
};
const {installMemoryTable,placeDetailAction}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/memory-table.js'));
let refreshed=0;
const memory=installMemoryTable({state,api,json:(method,body)=>({method,body}),notice:text=>notices.push(String(text)),refresh:async()=>{refreshed++;},loadBuffer:()=>{}});
document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();
const panel=nodes['#memory-view'],body=panel.children[6].children[0].children[2];
assert.equal(nodes['#editor'].hidden,true);assert.equal(memory.active(),true);
const sceneFilter=panel.children[4].children[2];
assert.equal(sceneFilter.value,'s','Current scene is selected by default');
assert.deepEqual(body.children.map(row=>row.children[1].children[0].textContent),['Факт <img>','Другий']);
sceneFilter.value='s2';sceneFilter.onchange();assert.equal(body.children.length,1);assert.equal(body.children[0].children[1].children[0].textContent,'Інша сцена');
sceneFilter.value='';sceneFilter.onchange();assert.equal(body.children.length,4,'All includes entries with unknown sources');
const search=panel.children[4].children[0],category=panel.children[4].children[1];
category.value='timeline';category.onchange();assert.equal(body.children.length,1);assert.equal(body.children[0].children[1].children[0].textContent,'Інша сцена');
search.value='Немає';search.oninput();assert.equal(body.children.length,1);assert.equal(body.children[0].children.length,1,'Filters combine and show empty state');
search.value='';category.value='';sceneFilter.value='s';sceneFilter.onchange();
const proofOf=row=>row.children[1].children[1];
const paragraphs=proofOf(body.children[0]).children.filter(c=>c.tag==='p').map(c=>String(c.textContent));
assert.deepEqual(paragraphs,['Доказ','Ще один','Третій'],'Supporting quotes follow the main quote');
assert.deepEqual(proofOf(body.children[1]).children.filter(c=>c.tag==='p').map(c=>String(c.textContent)),['Без додаткових'],'A row without supporting_quotes renders exactly the main quote');
// MEMORY-LOCATIONS-S07: a row names its locations under the proof; a row without them has no such line; search finds a path.
assert.equal(String(body.children[1].children[1].children[3].textContent),'Локації: Дім / кухня; Двір');
// MEMORY-ENTITIES-S04: participants go between the proof and the locations; none → no line; search finds a participant name.
assert.equal(String(body.children[1].children[1].children[2].textContent),'Учасники: Оля; Іван');
assert.equal(body.children[1].children[1].children[2].className,'hint memory-participants');
assert.equal(body.children[0].children[1].children.some(c=>c.className==='hint memory-participants'),false);
search.value='оля';search.oninput();assert.deepEqual(body.children.map(row=>row.children[1].children[0].textContent),['Другий']);
search.value='';search.oninput();
assert.equal(body.children[0].children[1].children.length,2);
search.value='кухня';search.oninput();assert.deepEqual(body.children.map(row=>row.children[1].children[0].textContent),['Другий']);
search.value='';search.oninput();

assert.equal(JSON.stringify(panel).includes('HIDDEN_ID'),false,'Internal claim IDs are not visible DOM text');
const check=body.children[0].children[0].children[0];
check.checked=false;check.onchange();sceneFilter.value='s2';sceneFilter.onchange();sceneFilter.value='s';sceneFilter.onchange();assert.equal(body.children[0].children[0].children[0].checked,false,'Filtering preserves unsaved choices');assert.equal(state.dirty,true);assert.equal(nodes['#save-text'].disabled,false);
await panel.children[1].children[0].onclick();assert.equal(memory.active(),true,'Dirty switch requires explicit discard');
fail=true;await memory.save();assert.equal(state.dirty,true,'Conflict preserves the selection');
fail=false;sceneFilter.value='s2';sceneFilter.onchange();hold=true;const saving=memory.save();await tick();assert.equal(state.saving,true);
assert.equal(body.children[0].children[0].children[0].disabled,true);release();await saving;
assert.deepEqual(sent.choices,{HIDDEN_ID:false},'Saving includes a choice hidden by the scene filter');assert.equal(state.dirty,false);
sceneFilter.value='';sceneFilter.onchange();state.bufferEpoch++;document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();assert.equal(sceneFilter.value,'','Reloading the same scene preserves All');
sceneFilter.value='s2';sceneFilter.onchange();state.view.scenes=[{id:'s',position:1,title:'Початок'},{id:'s2',position:0,title:'Нова назва'}];document.dispatchEvent(new CustomEvent('story-refreshed'));assert.equal(sceneFilter.value,'s2','Reordering preserves selected scene identity');assert.equal(body.children[0].children[1].children[0].textContent,'Інша сцена');assert.equal(sceneFilter.children[2].textContent,'1. Нова назва');
state.view.scenes=[{id:'s',position:0,title:'Початок'}];document.dispatchEvent(new CustomEvent('story-refreshed'));assert.equal(sceneFilter.value,'s','Deleted selected scene falls back to current');
state.view.scenes=[{id:'s',position:0,title:'Початок'},{id:'s2',position:1,title:'Друга'}];
await panel.children[1].children[0].onclick();assert.equal(memory.active(),false);
assert.equal(nodes['#save-text'].disabled,false,'Advanced JSON restores the ordinary Save button');
nodes['#editor'].value='{"author_edit":true}';state.bufferEpoch++;state.dirty=true;
document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();
assert.equal(memory.active(),false,'Typing JSON must not reload the table');
assert.equal(nodes['#editor'].hidden,false);assert.equal(nodes['#editor'].value,'{"author_edit":true}');
assert.equal(state.dirty,true);
state.dirty=false;state.mode='memory';state.bufferOrigin='current';state.scene={id:'s2',story_id:'st',position:1,heads:{memory:'m'},revision:0};state.bufferEpoch++;document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();assert.equal(sceneFilter.value,'s2','Changing scene resets the filter to the current scene');
// LOCATION-DETAILS-S04: place-detail mark of a row (Р24); two clicks in a row use the revision of the first answer.
assert.deepEqual(placeDetailAction({place_detail:'auto',place_detail_rule:true,place_detail_markable:true}),{label:'location_details.hide',mode:'hidden',disabled:false,detail:true});
assert.deepEqual(placeDetailAction({place_detail:'shown',place_detail_rule:false,place_detail_markable:true}),{label:'location_details.hide',mode:'auto',disabled:false,detail:true});
assert.deepEqual(placeDetailAction({place_detail:'hidden',place_detail_rule:false,place_detail_markable:true}),{label:'location_details.restore',mode:'shown',disabled:false,detail:false});
assert.deepEqual(placeDetailAction({place_detail:'hidden',place_detail_rule:true,place_detail_markable:true}),{label:'location_details.restore',mode:'auto',disabled:false,detail:false});
assert.deepEqual(placeDetailAction({place_detail:'auto',place_detail_rule:false,place_detail_markable:false}),{label:'location_details.mark',mode:'shown',disabled:true,detail:false});
assert.equal(placeDetailAction({place_detail:'hidden',place_detail_rule:true,place_detail_markable:false}).disabled,false,'Back to auto needs no markable record (Р10)');
assert.deepEqual(placeDetailAction({place_detail:'hidden',place_detail_rule:false,place_detail_markable:false}),{label:'location_details.restore',mode:'auto',disabled:false,detail:false},'Restore of a non-markable hidden record sends auto, not shown');
assert.equal(placeDetailAction({place_detail:null}),null);
response.story_revision=7;
response.rows=[{claim_id:'DET',text:'Напис <img> на дверях',quote:'Цитата',category:'facts',category_label:'Факт',forward:true,source_scene:2,source_title:'Друга',
  place_detail:'auto',place_detail_rule:true,place_detail_markable:true,place_detail_hidden_at:['Дім / кухня']},
 {claim_id:'CLOSED',text:'Закритий',quote:'Цитата',category:'open_threads',category_label:'Лінія',forward:true,source_scene:2,source_title:'Друга',
  place_detail:'auto',place_detail_rule:false,place_detail_markable:false,place_detail_hidden_at:[]},
 {claim_id:'PLAIN',text:'Без місця',quote:'Цитата',category:'facts',category_label:'Факт',forward:true,source_scene:2,source_title:'Друга',place_detail:null}];
state.bufferEpoch++;document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();
const detailRows=body.children;assert.equal(detailRows.length,3);
const buttonsOf=row=>row.children[1].children.filter(c=>c.tag==='button');
const marks=row=>row.children[1].children.filter(c=>/memory-place-detail/.test(c.className||''));
assert.equal(buttonsOf(detailRows[2]).length,0,'A record without a place has no mark button');
assert.equal(buttonsOf(detailRows[1])[0].disabled,true,'A record closed later has a disabled button');
assert.equal(JSON.stringify(panel).includes('CLOSED'),false);
assert.equal(String(detailRows[0].children[1].children[0].textContent),'Напис <img> на дверях','Record text stays text');
assert.deepEqual(marks(detailRows[0]).map(c=>String(c.textContent)),['Деталь місця','Прибрано на сторінці «Локації»: Дім / кухня']);
assert.equal(String(buttonsOf(detailRows[0])[0].textContent),'Прибрати з вказівок');
const before=refreshed;
await buttonsOf(body.children[0])[0].onclick();await tick();
assert.equal(String(buttonsOf(body.children[0])[0].textContent),'Повернути у вказівки');
await buttonsOf(body.children[0])[0].onclick();await tick();
assert.deepEqual(puts.map(p=>[p.url,p.body]),[['/api/stories/st/location-details/DET',{mode:'hidden',expected_revision:7}],['/api/stories/st/location-details/DET',{mode:'auto',expected_revision:8}]]);
assert.equal(refreshed-before,2,'Each saved mark refreshes the story');
// MEMORY-FACTS-S07: records of the stable-facts layer follow the journal rows; removal is saved at once with CAS.
response.story_revision=20;
response.rows=[{claim_id:'ROW',text:'Запис журналу',quote:'Цитата',category:'timeline',category_label:'Хронологія',forward:true,source_scene:2,source_title:'Друга'}];
response.fact_rows=[{claim_id:'FACT1',scene_id:'s2',text:'Том — брат <b>',quote:'Том — брат',supporting_quotes:['Ще'],source_scene:2,source_title:'Друга',removed:false},
 {claim_id:'FACT2',scene_id:'s',text:'Млин',quote:'Млин',supporting_quotes:[],source_scene:1,source_title:'Початок',removed:true}];
state.bufferEpoch++;document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();
const factTexts=()=>body.children.map(row=>String(row.children[1]?.children[0]?.textContent??''));
assert.deepEqual(factTexts(),['Запис журналу','Том — брат <b>'],'The scene filter covers the layer');
const infoText=String(panel.children[2].textContent);
assert.ok(infoText.includes('1 із 1')&&infoText.includes('1.'),'The forwarding counter counts journal rows only');
sceneFilter.value='';sceneFilter.onchange();assert.deepEqual(factTexts(),['Запис журналу','Том — брат <b>','Млин']);
category.value='timeline';category.onchange();assert.deepEqual(factTexts(),['Запис журналу']);
category.value='facts';category.onchange();assert.deepEqual(factTexts(),['Том — брат <b>','Млин']);
search.value='млин';search.oninput();assert.deepEqual(factTexts(),['Млин']);
search.value='';category.value='';search.oninput();
const factRow=n=>body.children[n],factButton=n=>factRow(n).children[1].children.find(c=>c.tag==='button');
assert.equal(String(factRow(1).children[0].children[0].textContent),'доповнення');
assert.equal(factRow(1).children[0].children.some(c=>c.tag==='input'),false,'A layer record has no forwarding choice');
assert.equal(String(factRow(1).children[2].textContent),'Факт');
assert.equal(factRow(1).children[4].children.length,0,'A layer record has no type');
assert.equal(factRow(1).className,'memory-fact');assert.equal(factRow(2).className,'memory-fact memory-fact-removed');
assert.deepEqual([String(factButton(1).textContent),String(factButton(2).textContent)],['Прибрати','Повернути']);
assert.equal(String(factButton(1)['aria-label']),'Прибрати: Том — брат <b>');
assert.equal(JSON.stringify(panel).includes('FACT1'),false,'Internal claim IDs are not visible DOM text');
const choice=factRow(0).children[0].children[0];choice.checked=false;choice.onchange();assert.equal(state.dirty,true);
let openGate;factGate=new Promise(resolve=>openGate=resolve);
const removing=factButton(1).onclick();await tick();
assert.equal(factButton(1).disabled&&factButton(2).disabled,true,'Buttons are off while a removal is being saved');
await factButton(2).onclick();openGate();await removing;factGate=null;await tick();
assert.deepEqual(factPuts.map(p=>[p.url,p.body]),[['/api/stories/st/memory-facts/FACT1',{scene_id:'s2',removed:true,expected_revision:20}]]);
assert.equal(String(factButton(1).textContent),'Повернути');assert.equal(state.dirty,true);
assert.equal(factRow(0).children[0].children[0].checked,false,'Unsaved choices survive a removal');
await factButton(1).onclick();await tick();
assert.deepEqual(factPuts[1].body,{scene_id:'s2',removed:false,expected_revision:21});
// Only the record itself changes, even when another record of the scene has the same quote.
response.fact_rows[1].scene_id='s2';response.fact_rows[1].quote='Том — брат';response.fact_rows[1].removed=false;
await factButton(1).onclick();await tick();
assert.deepEqual([String(factButton(1).textContent),String(factButton(2).textContent)],['Повернути','Прибрати']);
assert.equal(notices.at(-1),'Запис доповнення прибрано. Його можна повернути тут.');
await factButton(2).onclick();await tick();await factButton(1).onclick();await tick();
assert.deepEqual([String(factButton(1).textContent),String(factButton(2).textContent)],['Прибрати','Повернути']);
assert.equal(notices.at(-1),'Запис доповнення повернуто.');
factFail=true;await factButton(1).onclick();await tick();factFail=false;
assert.ok(notices.includes('Конфлікт фактів'));assert.equal(String(factButton(1).textContent),'Прибрати');assert.equal(factButton(1).disabled,false);
assert.equal(factRow(0).children[0].children[0].checked,false,'A conflict keeps unsaved choices');
state.dirty=false;
// The keyboard focus comes back to the button of the same record after the table redraws, after a refusal too.
for(const [n,failing] of [[1,false],[2,false],[2,true]]){
  const name=String(factRow(n).children[1].children[0].textContent);globalThis.focusedNode=null;factFail=failing;
  await factButton(n).onclick();await tick();await tick();factFail=false;
  assert.equal(globalThis.focusedNode,factButton(n),name);
}
// The table may know a scene only from its supplement records.
const saved=state.view,savedScene=state.scene;state.view=null;state.scene={...state.scene,id:'s',position:0,title:'Початок'};state.bufferEpoch++;state.dirty=false;document.dispatchEvent(new CustomEvent('editor-state-changed'));await tick();
assert.ok(sceneFilter.children.some(o=>o.value==='s2'&&String(o.textContent)==='2. Друга'),'A scene known only by its records is in the filter');
sceneFilter.value='s2';sceneFilter.onchange();assert.ok(factTexts().includes('Млин'));state.view=saved;state.scene=savedScene;sceneFilter.value='';sceneFilter.onchange();
const {setLocale:locale,diagnostic:shown}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/i18n.js').href);
locale('en');assert.equal(shown('Факт'),'Fact');assert.equal(shown('Стан персонажа'),'Character state');assert.equal(shown('Сюжетна лінія'),'Plot thread');
state.mode='plan';document.dispatchEvent(new CustomEvent('editor-state-changed'));
assert.equal(panel.hidden,true);assert.equal(nodes['#editor'].hidden,false);
console.log('memory table selection, dirty switch, async save, conflict and hidden IDs passed');
