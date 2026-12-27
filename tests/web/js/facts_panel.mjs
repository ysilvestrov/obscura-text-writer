import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['details','facts-section',[['summary','facts-summary'],['div','facts-panel']]],['details','facts-overview',[['div','facts-overview-list']]]]);
const $=id=>doc.querySelector('#'+id);
const {installFactsPanel,stateText,reasonText}=await at('facts-panel.js');
const {setLocale,t}=await at('i18n.js');
const NOT_PROOF='Порожній список не доводить, що суперечностей немає: на вимірі знайдено близько половини помилок.';

const clear={state:'complete',reasons:[],findings:[],dismissed:[],threshold:80,warning:{scenes:4,scenes_without_facts:0,stale_facts:0,series_start:false}};
const found=(key,extra={})=>({key,own:{text:`Свій ${key}`,quote:'<img src=x onerror=1> рудий'},source:'s1',book:{text:'Книжковий',quote:'Том був білявий',state:'quoted'},
  confidence:70,explanation:'Колір різний',pending:false,judge:{decision:'keep',reason:'справді різний'},dismissed_at:null,...extra});

// Every state and reason in both languages; the «none found» line belongs to a complete check only.
assert.equal(stateText({...clear}),'Суперечностей не знайдено');
assert.equal(stateText({...clear,state:'unchecked'}),'Не перевірено');
assert.equal(stateText({...clear,state:'stale'}),'Сцену змінено після перевірки');
assert.equal(stateText({...clear,state:'partial',reasons:['no_memory','untagged']}),'Перевірено частково: немає чинної пам’яті; частину записів не розмічено');
assert.equal(stateText({...clear,findings:[found('a')]}),'Можливих суперечностей: 1');
for(const [code,uk,en] of [['no_memory','немає чинної пам’яті','no valid memory'],['quote_lost','цитати записів зникли з прози','record quotes are gone from the prose'],
  ['untagged','частину записів не розмічено','some records are not labelled'],['names_not_merged','імена не зведено','names are not merged'],
  ['arbiter_failed','модель не дала відповіді','the model gave no answer'],
  ['arbiter_output_limit','вичерпано ліміт відповіді (міркування моделі теж його витрачають)','the answer limit ran out (the model\'s reasoning spends it too)'],['arbiter_too_large','запит завеликий','the request is too large'],
  ['judge_too_large','запит завеликий','the request is too large'],['too_many_facts','забагато фактів для однієї сцени','too many facts for one scene']]){
  assert.equal(reasonText(code),uk);setLocale('en');assert.equal(reasonText(code),en);setLocale('uk');
}
const tail='запит перевірки фактів більший за 38400 байтів; збільшення лімітів ролі не допоможе';
assert.equal(reasonText('arbiter_too_large: '+tail),'запит завеликий: '+tail);
setLocale('en');
assert.equal(reasonText('judge_too_large: '+tail),'the request is too large: the fact check request is larger than 38400 bytes; raising the role limits will not help');
assert.equal(stateText({...clear}),'No contradictions found');assert.equal(stateText({...clear,state:'partial',reasons:['untagged']}),'Partly checked: some records are not labelled');
assert.equal(stateText({...clear,state:'stale'}),'The scene changed after the check');assert.equal(stateText({...clear,state:'unchecked'}),'Not checked');
setLocale('uk');

let answers={s2:clear},asked=[],puts=[],putError=null,hold=null,opened=[],shown=[],notices=[];
const state={storyId:'st',scene:{id:'s2',position:1,title:'Друга'},view:{scenes:[{id:'s1',position:0,title:'Перша <b>'},{id:'s2',position:1,title:'Друга'}]}};
const bookState={scenes:[{scene_id:'s1',state:'unchecked',findings:0},{scene_id:'s2',state:'partial',findings:3}],warning:clear.warning,threshold:80};
const api=async(url,options)=>{
  if(options?.method==='PUT'){puts.push([url,options.body]);if(putError)throw putError;return {}}
  asked.push(url);if(hold)await hold;
  if(url==='/api/stories/st/fact-check')return bookState;
  const id=url.match(/scenes\/(\w+)\//)[1];if(answers[id] instanceof Error)throw answers[id];return structuredClone(answers[id]);
};
installFactsPanel({api,json:(method,body)=>({method,body}),notice:(text,kind)=>notices.push([String(text),kind]),document:doc,state,
  showQuote:async quote=>{shown.push(quote);return quote==='скасовано'?null:quote!=='зникла'},openRun:(...args)=>opened.push(args)});
const panel=$('facts-panel'),section=$('facts-section');
const open=async()=>{section.open=true;section.fire('toggle');await tick()};
const reload=async()=>{section.open=false;section.fire('toggle');await open()};
doc.dispatchEvent(new CustomEvent('story-refreshed'));doc.dispatchEvent(new CustomEvent('scene-selected'));await tick();
assert.deepEqual(asked,[],'a closed panel reads nothing');
assert.equal(section.hidden,false);state.view.story={series_bible:true};doc.dispatchEvent(new CustomEvent('story-refreshed'));
assert.equal(section.hidden,true,'a book of the world has no scenes to check');state.view.story={};doc.dispatchEvent(new CustomEvent('story-refreshed'));assert.equal(section.hidden,false);
await open();
assert.deepEqual(asked,['/api/scenes/s2/fact-check']);
doc.dispatchEvent(new CustomEvent('story-refreshed'));await tick();assert.equal(asked.length,1,'a workspace refresh reads nothing');
assert.ok(panel.textContent.includes('Суперечностей не знайдено')&&panel.textContent.includes(NOT_PROOF));
panel.buttons('Перевірити знову')[0].click();assert.deepEqual(opened.pop(),['fact_check','s2',true]);
for(const other of ['partial','stale','unchecked']){
  answers.s2={...clear,state:other,reasons:other==='unchecked'?[]:['untagged']};await reload();
  assert.ok(!panel.textContent.includes('Суперечностей не знайдено'),other);
  panel.buttons('Перевірити факти')[0].click();assert.deepEqual(opened.pop(),['fact_check','s2',false],other);
}
answers.s2={...clear,warning:{scenes:4,scenes_without_facts:2,stale_facts:1,series_start:true}};await reload();
for(const line of ['Результат може бути неповним: 2 із 4 сцен без доповнення пам’яті.','Доповнення старіші за прозу в сценах: 1.','З попередніх книг серії видно лише звичайну пам’ять.'])assert.ok(panel.textContent.includes(line),line);

// Findings: both facts, both quotes, the source, the score, the explanation and the judge; HTML stays text.
answers.s2={...clear,findings:[found('a'),found('b',{source:'gone',pending:true,judge:null,book:{text:'Книжковий',quote:null,state:'author'}}),
  found('c',{source:'series_start',book:{text:'Книжковий',quote:'x',state:'series'}}),found('d',{book:{text:'Книжковий',quote:null,state:'quote_lost'}})],
  dismissed:[found('e',{dismissed_at:'2026-12-03'})]};
await reload();
const rows=()=>panel.byClass('fact-finding').filter(row=>!row.className.includes('dismissed'));
assert.equal(rows().length,4);
const first=rows()[0].textContent;
for(const word of ['Свій a','<img src=x onerror=1> рудий','Книжковий','Том був білявий','1. Перша <b>','70','Колір різний','справді різний'])assert.ok(first.includes(word),word);
assert.equal(rows()[0].all(n=>n.tag==='a')[0].href,'/stories/st?scene=s1&material=prose');
assert.equal(rows()[1].all(n=>n.tag==='a').length,0,'a scene in the trash has no link');
assert.ok(rows()[1].textContent.includes('ще не розібрано')&&rows()[1].textContent.includes('запис автора'));
assert.ok(rows()[2].textContent.includes('попередня книга серії')&&rows()[3].textContent.includes('цитати вже немає в тексті'));
assert.ok(panel.textContent.includes('Можливих суперечностей: 4'));
rows()[0].buttons('Показати в тексті')[0].click();await tick();assert.deepEqual(shown,['<img src=x onerror=1> рудий']);

// FACT-CHECK-S13: a constant field shows whose it is, in the language of the interface.
const labelled=structuredClone(answers.s2);
Object.assign(labelled.findings[0].own,{text:'Халат',slot_name:'clothing',slot_owner:'Анна'});
Object.assign(labelled.findings[0].book,{text:'Маяк',slot_name:'location',slot_owner:null});
Object.assign(labelled.findings[1].own,{slot_name:null,slot_owner:null});
const unlabelled=answers.s2;answers.s2=labelled;await reload();
assert.ok(rows()[0].textContent.includes('Анна · одяг: Халат')&&rows()[0].textContent.includes('місце: Маяк'));
assert.ok(rows()[1].textContent.includes('Свій b')&&!rows()[1].textContent.includes('null'));
setLocale('en');assert.ok(rows()[0].textContent.includes('Анна · clothing: Халат')&&rows()[0].textContent.includes('location: Маяк'));setLocale('uk');
answers.s2=unlabelled;await reload();

// Dismissing starts no run; the list is read again and the focus goes to the next finding.
answers.s2={...answers.s2,findings:answers.s2.findings.slice(1),dismissed:[found('a',{dismissed_at:'x'}),...answers.s2.dismissed]};
let before=asked.length;rows()[0].buttons('Відхилити')[0].click();await tick();await tick();
assert.deepEqual(puts,[['/api/stories/st/fact-findings/a',{dismissed:true}]]);assert.equal(asked.length,before+1);assert.deepEqual(opened,[]);
assert.equal(rows().length,3);assert.equal(doc.activeElement,rows()[0].buttons('Відхилити')[0]);
// Returning one from the collapsed section.
const gone=panel.byClass('fact-finding').filter(row=>row.className.includes('dismissed'));assert.equal(gone.length,2);
assert.equal(gone[0].parent.tag,'details');assert.equal(gone[0].parent.open,false);
answers.s2={...answers.s2,dismissed:answers.s2.dismissed.slice(1)};gone[0].buttons('Повернути')[0].click();await tick();await tick();
assert.deepEqual(puts.at(-1),['/api/stories/st/fact-findings/a',{dismissed:false}]);
// A refusal is shown and the finding stays.
putError=Error('Знахідки немає');rows()[0].buttons('Відхилити')[0].click();await tick();await tick();
assert.deepEqual(notices.at(-1),['Знахідки немає','error']);assert.equal(rows().length,3);assert.equal(rows()[0].buttons('Відхилити')[0].disabled,false);putError=null;
// A quote that cannot be shown is said.
answers.s2={...clear,findings:[found('z',{own:{text:'т',quote:'зникла'}})]};await reload();
rows()[0].buttons('Показати в тексті')[0].click();await tick();assert.equal(notices.at(-1)[0],t('facts.ui.quote_not_found'));

// The author kept the unsaved text of another tab: nothing was searched, so nothing is said about the quote.
answers.s2={...clear,findings:[found('y',{own:{text:'т',quote:'скасовано'}})]};await reload();before=notices.length;
rows()[0].buttons('Показати в тексті')[0].click();await tick();assert.equal(notices.length,before);
answers.s2={...clear,findings:[found('z',{own:{text:'т',quote:'зникла'}})]};await reload();

// Switching the scene while a request runs draws nothing foreign.
answers.s1={...clear,findings:[found('s1-only',{own:{text:'Перша сцена',quote:'q'}})]};
let release;hold=new Promise(resolve=>release=resolve);
state.scene=state.view.scenes[0];doc.dispatchEvent(new CustomEvent('scene-selected'));
state.scene=state.view.scenes[1];doc.dispatchEvent(new CustomEvent('scene-selected'));
release();hold=null;await tick();await tick();
assert.ok(!panel.textContent.includes('Перша сцена')&&panel.textContent.includes('зникла'));
// A failed read is visible, with no state claimed.
answers.s2=Error('Мережі немає');await reload();assert.ok(panel.textContent.includes('Мережі немає')&&!panel.textContent.includes('не знайдено'));
// A finished fact run reads the open panel again; a closed one does not.
answers.s2=clear;before=asked.length;
doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:{id:'r',state:'running',request:{mode:'fact_check'}}}));
doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:{id:'r',state:'completed',request:{mode:'fact_check'}}}));await tick();
assert.equal(asked.length,before+1);
doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:{id:'r',state:'completed',request:{mode:'fact_check'}}}));await tick();
assert.equal(asked.length,before+1,'once for each run');
// A changed book makes the shown state untrue: the open panel reads again, once, and drops «Перевірити знову».
answers.s2={...clear,state:'stale'};before=asked.length;state.view.scenes=[{...state.view.scenes[0],heads:{prose:'p9'}},state.view.scenes[1]];
doc.dispatchEvent(new CustomEvent('story-refreshed'));await tick();assert.equal(asked.length,before+1);
assert.ok(!panel.textContent.includes('не знайдено'));assert.equal(panel.buttons('Перевірити знову').length,0);
doc.dispatchEvent(new CustomEvent('story-refreshed'));await tick();assert.equal(asked.length,before+1);
// A decision about the memory link moves no version, but it changes what is valid.
before=asked.length;state.view.material_status={s2:{links:{memory:{status:'valid'}}}};
doc.dispatchEvent(new CustomEvent('story-refreshed'));await tick();assert.equal(asked.length,before+1);
doc.dispatchEvent(new CustomEvent('story-refreshed'));await tick();assert.equal(asked.length,before+1);before=asked.length-1;
// A run of another tab: the panel reads again when the author comes back to this one.
answers.s2=clear;doc.visibilityState='visible';doc.dispatchEvent(new CustomEvent('visibilitychange'));await tick();assert.equal(asked.length,before+2);
// The overview of the book.
const overview=$('facts-overview');overview.open=true;overview.fire('toggle');await tick();
const list=$('facts-overview-list').all(n=>n.tag==='li').map(n=>n.textContent);
assert.deepEqual(list,['1. Перша <b> — Не перевірено','2. Друга — Перевірено частково · знахідок: 3']);
assert.equal($('facts-overview-list').all(n=>n.tag==='a')[1].href,'/stories/st?scene=s2&material=prose');
// The overview of a closed panel reads nothing and is read again when the panel opens.
const book=()=>asked.filter(url=>url==='/api/stories/st/fact-check').length;let seen=book();
section.open=false;section.fire('toggle');doc.dispatchEvent(new CustomEvent('visibilitychange'));await tick();assert.equal(book(),seen);
before=asked.length;
for(const runState of ['running','completed'])doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:{id:'r2',state:runState,request:{mode:'memory_facts'}}}));
await tick();assert.equal(asked.length,before,'a finished run reads no closed panel');
await open();assert.equal(book(),seen+1);
// The language changes the shown text.
setLocale('en');assert.ok(panel.textContent.includes('No contradictions found')&&panel.textContent.includes('about half of the errors'));
