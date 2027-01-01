import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['button','fix-button'],['dialog','link-fix-dialog',[['p','link-fix-intro'],['ul','link-fix-items'],
  ['div','link-fix-lost',[['ul','link-fix-lost-list'],['input','link-fix-consent']]],['div','link-fix-lines'],['p','link-fix-reason'],['p','link-fix-status'],
  ['button','link-fix-submit'],['button','link-fix-cancel']]]]);
const $=id=>doc.querySelector('#link-fix-'+id);
const {fixLines,installLinkFix}=await at('link-fix.js');
const {setLocale,t}=await at('i18n.js');

const paid={per_call_usd:'0.0900',total_usd:'0.0900',reason:null},none={per_call_usd:null,total_usd:null,reason:null};
const items=[{index:0,text:'<b>Лампи</b> немає',quote:'Лампа горіла',place:'comment'},{index:1,text:'Олена не прийшла',quote:null,place:'general'}];
const prose={ready:true,reason:null,plan_fingerprint:'a'.repeat(64),items,model:{provider:'openrouter',model:'z/glm'},cost:paid,calls:1,warnings:[],
  copies_prose:true,draft_newer:false,kept_comments:0,kept_general:'',lost_comments:[]};
const brief={ready:true,reason:null,plan_fingerprint:'b'.repeat(64),items:items.map(item=>({...item,place:null})),model:{provider:'local',model:'m'},cost:none,calls:2,warnings:[]};
const texts=(plan,link,options)=>fixLines(plan,link,options).map(line=>line());

assert.deepEqual(texts(prose,'prose'),['Модель ролі «Белетрист»: openrouter / z/glm',
  'Прозу буде скопійовано в чернетку.',
  'Нова чернетка чекатиме на ваш перегляд. Проза зміниться лише після Стиліста.',
  'Викликів не більше 1, верхня межа ціни $0.0900.',t('fact_run.ui.irreversible')]);
assert.equal(texts({...prose,cost:{...paid,typical_usd:'0.04'}},'prose')[3],'Викликів не більше 1. Орієнтовно $0.04, не більше $0.0900.');
assert.deepEqual(texts({...prose,copies_prose:false,kept_comments:2},'prose').slice(1,3),
  ['Чернетка вже має текст прози; зауваження додадуться до її коментарів.','Белетрист отримає й коментарі, які вже є в чернетці: 2.']);
assert.equal(texts(prose,'prose',{hasDraft:true})[2],'Теперішня чернетка лишиться в історії версій.');
assert.ok(!texts({...prose,copies_prose:false},'prose',{hasDraft:true}).includes('Теперішня чернетка лишиться в історії версій.'));
assert.equal(texts({...prose,draft_newer:true},'prose')[2],
  'Чернетка новіша за прозу, і копія прози стане на її місце. Якщо правки в чернетці вже прийнято, спершу запустіть Стиліста, а не це виправлення.');
assert.deepEqual(texts(brief,'brief').slice(0,2),['Модель ролі «Драматург»: local / m','Виправлене завдання чекатиме на ваше рішення. Проза не зміниться.']);
assert.ok(texts(brief,'brief')[2].includes('Без оплати провайдеру'));
// The Plotter may be asked a second time after a failure: the dialog promises no fewer calls than the run can make.
assert.ok(texts(brief,'brief')[2].includes(t('run.confirm_calls',{p0:2})));
assert.ok(texts({...brief,cost:paid},'brief').includes('Викликів не більше 2, верхня межа ціни $0.0900.'));
assert.ok(texts({...brief,cost:{...none,reason:'Ціну моделі не задано'}},'brief').includes('Викликів не більше 2. Вартість невідома: Ціну моделі не задано'));
assert.ok(texts({...prose,cost:{...none,reason:'Ціну моделі не задано'}},'prose').includes('Викликів не більше 1. Вартість невідома: Ціну моделі не задано'));
assert.ok(texts({...prose,kept_general:'Менше <b>слів</b>'},'prose').includes('Белетрист отримає й загальну вказівку чернетки: Менше <b>слів</b>'));
// A fix that cannot start promises nothing.
assert.deepEqual(texts({...prose,ready:false,reason:'x'},'prose'),['Модель ролі «Белетрист»: openrouter / z/glm']);
assert.deepEqual(texts({...prose,ready:false,reason:'x',model:null},'prose'),[]);
setLocale('en');assert.equal(texts(brief,'brief')[1],'The fixed brief will wait for your decision. The prose will not change.');setLocale('uk');

const calls=[],notices=[];let next=prose,refusal=null,previewError=null,refreshed=0,returned=0,hold=null;
const take=error=>{if(error)throw error};
const api=async(path,options)=>{
  calls.push([path,options.body]);if(hold)await hold;
  if(path.endsWith('/preview')){const error=previewError;previewError=null;take(error);return next}
  const error=refusal;refusal=null;take(error);return {id:'run1',state:'queued'};
};
const state={storyId:'st',scene:{id:'s2'},dirty:false,saving:false,workspaceRun:null,workspaceRuns:[]};
const fire=name=>doc.dispatchEvent(new CustomEvent(name));
const sent=type=>doc.sent.filter(event=>event.type===type).length;
const {open}=installLinkFix({api,json:(method,body)=>({method,body}),notice:text=>notices.push(text),refresh:async()=>{refreshed++},document:doc,state,
  restoreFocus:()=>{returned++}});
const dialog=doc.querySelector('#link-fix-dialog'),submit=$('submit'),starts=()=>calls.filter(([path])=>path.endsWith('/fix')).map(([,body])=>body);
const boxes=()=>$('items').all(node=>node.tag==='input');
const tickOff=box=>{box.checked=false;box.fire('change')};

// The preview names the state of the link the button was pressed on; the model's words stay text.
open({link:'prose',fingerprint:'f1'});
assert.equal(dialog.open,true);assert.equal(submit.disabled,true,'disabled while the preview loads');await tick();
assert.deepEqual(calls,[['/api/scenes/s2/links/prose/fix/preview',{fingerprint:'f1'}]]);
assert.ok($('items').textContent.includes('<b>Лампи</b> немає')&&$('items').textContent.includes('Лампа горіла'));
assert.equal($('items').textContent.split(t('link_fix.ui.general')).length,2,'one finding without a place');
assert.deepEqual(boxes().map(box=>box.checked),[true,true]);
assert.deepEqual([submit.disabled,$('lost').hidden],[false,true]);
// Nothing chosen, unsaved text and a running run each block the start with a reason.
boxes().forEach(tickOff);
assert.deepEqual([submit.disabled,$('reason').textContent],[true,'Оберіть хоча б одне зауваження']);
boxes()[1].checked=true;boxes()[1].fire('change');assert.equal(submit.disabled,false);
state.dirty=true;fire('editor-state-changed');assert.equal(submit.disabled,true);state.dirty=false;
state.workspaceRuns=[{id:'x',state:'running'}];fire('workspace-run-state');
assert.deepEqual([submit.disabled,$('reason').textContent],[true,t('fact_run.ui.run_active')]);
state.workspaceRuns=[];fire('workspace-run-state');assert.equal(submit.disabled,false);

// A changed plan is read again and waits for the author; what they unticked stays unticked.
refusal=Object.assign(Error('План виправлення змінився; перегляньте його знову'),{status:409});
submit.click();await tick();await tick();await tick();
assert.deepEqual([starts().length,dialog.open,$('status').textContent],[1,true,t('fact_run.ui.stale')]);
assert.deepEqual(boxes().map(box=>box.checked),[false,true]);
// A refused queue left the draft with the comments: the reason stays, the page and the preview are read again.
const saved='Чернетку з коментарями збережено, але переписування не почалося; натисніть «Виправити автоматично» ще раз. Причина: Ліміт';
refusal=Object.assign(Error(saved),{status:409});const before=refreshed;
submit.click();await tick();await tick();await tick();
assert.deepEqual([$('status').textContent,refreshed,submit.disabled],[saved,before+1,false]);
// Another refusal is shown as is and keeps the preview with its request id: the same start may be repeated.
refusal=Object.assign(Error('Немає з’єднання'),{status:0});const previews=calls.length;
submit.click();await tick();
assert.deepEqual([$('status').textContent,calls.length],['Немає з’єднання',previews+1]);
// Two presses are one start.
let release;hold=new Promise(resolve=>{release=resolve});
submit.click();submit.click();release();hold=null;await tick();await tick();
assert.equal(starts().length,4);
assert.equal(starts()[3].request_id,starts()[2].request_id);assert.notEqual(starts()[2].request_id,starts()[1].request_id);
assert.deepEqual({...starts()[3],request_id:null},{request_id:null,plan_fingerprint:'a'.repeat(64),selected:[1],drop_lost_comments:false});
assert.deepEqual([dialog.open,returned,sent('run-reveal')],[false,1,1]);
assert.equal(sent('draft-comments-changed'),3,'the comments of the open draft are read again');

// Comments without a place are shown in full and need an agreement of their own.
next={...prose,lost_comments:[{instruction:'Додати дощ',quote:'Тиша'}]};
open({link:'prose',fingerprint:'f1'});await tick();
assert.deepEqual(boxes().map(box=>box.checked),[true,true],'a new dialog starts with all findings');
assert.deepEqual([$('lost').hidden,$('lost-list').textContent,submit.disabled,$('reason').textContent],
  [false,'Додати дощТиша',true,'Погодьтеся прибрати коментарі без місця або скасуйте виправлення']);
$('consent').checked=true;$('consent').fire('change');assert.equal(submit.disabled,false);
submit.click();await tick();await tick();
assert.equal(starts().at(-1).drop_lost_comments,true);

// The brief; a plan that is not ready names its reason.
next={...brief,ready:false,reason:'Прийміть або відхиліть виправлене завдання',plan_fingerprint:null};
const comments=sent('draft-comments-changed');
open({link:'brief',fingerprint:'f2'});await tick();
assert.equal($('consent').checked,false);
assert.deepEqual([submit.disabled,$('reason').textContent],[true,'Прийміть або відхиліть виправлене завдання']);
$('cancel').click();assert.equal(dialog.open,false);
next=brief;open({link:'brief',fingerprint:'f2'});await tick();submit.click();await tick();await tick();
assert.equal(calls.at(-1)[0],'/api/scenes/s2/links/brief/fix');assert.equal(sent('draft-comments-changed'),comments);
// A preview that failed says why and starts nothing.
previewError=Object.assign(Error('Сцену не знайдено'),{status:404});
open({link:'brief',fingerprint:'f2'});await tick();
assert.deepEqual([submit.disabled,$('status').textContent],[true,'Сцену не знайдено']);
assert.deepEqual(notices,[]);
