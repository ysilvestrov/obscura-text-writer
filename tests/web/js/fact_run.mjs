import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['button','story-menu-toggle'],['nav','story-menu',[['button','story-menu-memory-facts'],['button','story-menu-fact-check']]],['input','run-budget'],
  ['dialog','fact-run-dialog',[['h2','fact-run-title'],['fieldset','fact-run-scope',[['input','fact-run-book'],['input','fact-run-scene'],['span','fact-run-scene-label']]],
    ['div','fact-run-lines'],['div','fact-run-skipped',[['ul','fact-run-skipped-list']]],['p','fact-run-reason'],['p','fact-run-status'],['button','fact-run-submit'],['button','fact-run-cancel']]],
  ['button','elsewhere']]);
const $=id=>doc.querySelector('#'+id);
const {installFactRun,openFactRun,previewLines,factConfirmationText}=await at('fact-run.js');
const {setLocale,t}=await at('i18n.js');
const {controlReason}=await at('run-readiness.js');

const facts={ready:true,reason:null,scenes:['s1','s2'],skipped:[{scene_id:'s3',reason:'сцена не має завершеної прози'}],calls_bound:4,
  cost:{total_usd:'0.9000',typical_usd:'0.2000',reason:null},model:{provider:'venice',model:'m1',effort:null},
  measured:{provider:'anthropic',model:'claude-sonnet-5-5',effort:'medium'},experimental:true,plan_fingerprint:'f'.repeat(64)};
const check={ready:true,reason:null,scenes:['s1'],skipped:[],untagged:7,calls_bound:22,cost:{total_usd:'1.5000',typical_usd:null,reason:null},
  models:{tags:{provider:'p',model:'mem'},canon:{provider:'p',model:'mem'},arbiter:{provider:'p',model:'mem'},judge:{provider:'q',model:'aud'}},
  measured:{memory:{provider:'anthropic',model:'claude-haiku-5-5'},auditor:{provider:'anthropic',model:'claude-sonnet-5-5',effort:'low'}},
  experimental:false,prompt_json:true,warning:{scenes:5,scenes_without_facts:2,stale_facts:1,series_start:true},
  limits_hint:[{role:'memory',kind:'output',need:11000,have:2048}],plan_fingerprint:'c'.repeat(64)};
const texts=(mode,plan)=>previewLines(mode,plan).map(line=>line());

let uk=texts('memory_facts',facts);
assert.ok(uk.includes('Викликів не більше 4, верхня межа ціни $0.9000, орієнтовно $0.2000.'),uk.join('\n'));
assert.ok(uk.includes('Міряли на claude-sonnet-5-5 (зусилля medium) і англійській прозі; інша модель може дати інше.'));
assert.ok(uk.includes('Експериментально: для мови цього твору не міряли.'));
assert.ok(uk.some(line=>line.startsWith('Після запуску старіша Obscura не відкриє цієї теки даних')));
assert.ok(uk.some(line=>line.includes('venice / m1')));
uk=texts('fact_check',check);
for(const line of ['Викликів не більше 22, верхня межа ціни $1.5000.','Спершу буде розмічено записів: 7.','Роль без режиму JSON-схеми: такий шлях не міряли.',
  'Результат може бути неповним: 2 із 5 сцен без доповнення пам’яті.','Доповнення старіші за прозу в сценах: 1.','З попередніх книг серії видно лише звичайну пам’ять.',
  'Міряли на claude-haiku-5-5, claude-sonnet-5-5 (low) і англійській прозі; інша модель може дати інше.'])assert.ok(uk.includes(line),line+'\n'+uk.join('\n'));
assert.ok(uk.some(line=>line.includes('Архіваріус')&&line.includes('11000')&&line.includes('2048')));
assert.ok(uk.some(line=>line.includes('p / mem'))&&uk.some(line=>line.includes('q / aud')));
assert.ok(!uk.includes('Експериментально: для мови цього твору не міряли.'));
const noSum={total_usd:null,typical_usd:null,reason:null},local={provider:'local',model:'m'},priced=list=>list.filter(line=>/викликів/i.test(line));
assert.deepEqual(priced(texts('fact_check',{...check,models:{tags:local,canon:local,arbiter:local,judge:local},cost:noSum})),['Заплановано до 22 модельних викликів. Без оплати провайдеру за виклики.']);
assert.deepEqual(priced(texts('memory_facts',{...facts,model:local,cost:noSum})),['Заплановано до 4 модельних викликів. Без оплати провайдеру за виклики.']);
// A resume of a supplement started without a price has no sum and no reason, though its model is paid: never called free.
assert.deepEqual(priced(texts('memory_facts',{...facts,cost:noSum})),['Викликів не більше 4. Вартість невідома.']);
// A preview without `cost` claims nothing about a free run.
assert.deepEqual(priced(texts('memory_facts',{...facts,model:local,cost:undefined})),['Викликів не більше 4. Вартість невідома.']);
assert.ok(texts('fact_check',{...check,cost:{total_usd:null,reason:'ціну не задано'}}).includes('Викликів не більше 22. Вартість невідома: ціну не задано'));
assert.deepEqual(texts('fact_check',{...check,models:null,warning:null,limits_hint:[],calls_bound:0}).filter(line=>line.includes('undefined')),[]);
setLocale('en');
const en=texts('memory_facts',facts);
assert.ok(en.includes('At most 4 calls, upper price bound $0.9000, roughly $0.2000.'));
assert.ok(en.includes('Experimental: not measured for the language of this story.'));
assert.ok(texts('fact_check',check).includes('The result may be incomplete: 2 of 5 scenes have no memory supplement.'));
setLocale('uk');

// Resuming from the run row: the left calls and the same texts, for both modes (the readiness of the queue adds roles and calls).
const resume=(plan,calls)=>factConfirmationText({...plan,roles:{memory:{provider:'p',model:'mem'},auditor:{provider:'q',model:'aud'}},calls,evaluator:null,warnings:[]});
const again=resume(check,5);
for(const line of ['Викликів не більше 5, верхня межа ціни $1.5000.','Результат може бути неповним: 2 із 5 сцен без доповнення пам’яті.','p / mem','q / aud','Продовжити запуск?'])assert.ok(again.includes(line),line+'\n'+again);
assert.ok(!again.includes('object')&&!again.includes('undefined'));
assert.ok(resume(facts,3).includes('Викликів не більше 3')&&resume(facts,3).includes('venice / m1'));
assert.equal(factConfirmationText({ready:true,calls:1,roles:{},plan_fingerprint:'f'}),null,'other runs keep their own text');
setLocale('en');assert.ok(resume(check,5).endsWith('Continue the run?'));setLocale('uk');
// A failed fact run can be cancelled (it publishes what is done); a published one can be neither repeated nor cancelled.
for(const [mode,phase] of [['memory_facts','reading'],['fact_check','judge']]){
  const run=(state,checkpoint)=>({state,request:{mode},checkpoint});
  assert.equal(controlReason('cancel',run('failed',{phase})),'',mode);
  assert.notEqual(controlReason('cancel',run('failed',{phase:'done'})),'');assert.notEqual(controlReason('cancel',run('failed',null)),'');
  assert.equal(controlReason('repeat',run('failed',{phase})),'');
  assert.notEqual(controlReason('repeat',run('cancelled',{phase:'done'})),'');
}
assert.equal(controlReason('repeat',{state:'cancelled',request:{mode:'stage'},checkpoint:null}),'');

let plan=facts,previews=[],runs=[],runError=null,previewError=null,refreshed=0,notices=[],hold=null;
const state={storyId:'st',scene:{id:'s2',position:1,title:'Друга'},view:{scenes:[{id:'s1',position:0,title:'Перша',heads:{prose:'p'}},{id:'s2',position:1,title:'Друга',heads:{}},{id:'s3',position:2,title:'<b>Третя</b>',heads:{}}],story:{}},workspaceRun:null,workspaceRuns:[]};
const api=async(url,options)=>{
  if(url.endsWith('/preview')){previews.push([url,options.body]);if(hold)await hold;if(previewError)throw previewError;return plan}
  if(url==='/api/runs'){runs.push(options.body);if(runError){const e=runError;runError=null;throw e}return {id:'r1',state:'queued',request:options.body.request}}
  throw Error(url);
};
installFactRun({api,json:(method,body)=>({method,body}),notice:text=>notices.push(text),refresh:async()=>{refreshed++},document:doc,state});
doc.dispatchEvent(new CustomEvent('story-refreshed'));
assert.equal($('story-menu-memory-facts').hidden,false);
assert.deepEqual(previews,[],'nothing is read before the author opens the dialog');
// A story with no finished prose has neither item.
const scenes=state.view.scenes;state.view={...state.view,scenes:[]};doc.dispatchEvent(new CustomEvent('story-refreshed'));
assert.equal($('story-menu-fact-check').hidden,true);state.view={...state.view,scenes};doc.dispatchEvent(new CustomEvent('story-refreshed'));

// Open from the menu: the whole book, a read-only preview, nothing starts by itself.
$('story-menu-memory-facts').focus();$('story-menu-memory-facts').click();
assert.equal($('fact-run-dialog').open,true);assert.equal($('fact-run-submit').disabled,true,'disabled while the preview loads');
await tick();
assert.deepEqual(previews,[['/api/stories/st/memory-facts/preview',{scene_id:null}]]);assert.deepEqual(runs,[]);
assert.equal($('fact-run-title').textContent,'Доповнити пам’ять');
assert.equal($('fact-run-submit').disabled,false);
assert.equal($('fact-run-skipped-list').textContent,'3. <b>Третя</b> — сцена не має завершеної прози');
// The open scene alone.
$('fact-run-scene').checked=true;$('fact-run-book').checked=false;$('fact-run-scene').fire('change');await tick();
assert.deepEqual(previews.at(-1)[1],{scene_id:'s2'});
// An active run of any kind blocks the button with the reason.
state.workspaceRun={id:'x',state:'running',request:{mode:'stage'}};doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:state.workspaceRun}));
assert.equal($('fact-run-submit').disabled,true);assert.equal($('fact-run-reason').hidden,false);
state.workspaceRun=null;state.workspaceRuns=[{id:'x',state:'running'}];doc.dispatchEvent(new CustomEvent('workspace-run-state',{detail:{}}));
assert.equal($('fact-run-submit').disabled,true);
state.workspaceRuns=[];doc.dispatchEvent(new CustomEvent('workspace-readiness'));assert.equal($('fact-run-submit').disabled,false);
// Unsaved edits block it too.
state.dirty=true;doc.dispatchEvent(new CustomEvent('workspace-readiness'));assert.equal($('fact-run-submit').disabled,true);
state.dirty=false;doc.dispatchEvent(new CustomEvent('workspace-readiness'));assert.equal($('fact-run-submit').disabled,false);
// A changed plan: a new preview and a request to check it; nothing starts by itself.
runError=Object.assign(Error('План доповнення пам’яті змінився; перегляньте знову'),{status:409});
let before=previews.length;$('fact-run-submit').click();await tick();await tick();
assert.equal(runs.length,1);assert.equal(previews.length,before+1);assert.equal($('fact-run-dialog').open,true);
assert.equal($('fact-run-status').textContent,t('fact_run.ui.stale'));assert.equal($('fact-run-submit').disabled,false);
// Another refusal is shown as is and the preview stays.
runError=Object.assign(Error('Доповнення пам’яті вже виконується'),{status:409});before=previews.length;
$('fact-run-submit').click();await tick();
assert.equal(previews.length,before);assert.equal($('fact-run-status').textContent,'Доповнення пам’яті вже виконується');
// The start: mode, scene, fingerprint and the limit of the run; the run goes to the run row and the focus to the menu.
$('run-budget').value='2';$('fact-run-submit').click();await tick();await tick();
assert.deepEqual(runs.at(-1).request,{story_id:'st',mode:'memory_facts',scene_id:'s2',memory_facts_plan_fingerprint:'f'.repeat(64),budget_limit_usd:'2'});
assert.equal($('fact-run-dialog').open,false);assert.equal(doc.sent.at(-1).type==='run-reveal'||doc.sent.some(e=>e.type==='run-reveal'),true);
assert.equal(refreshed,1);assert.equal(doc.activeElement.id,'story-menu-toggle');

// The fact check from the panel: one scene, again; the focus returns to the button that opened it.
plan=check;$('elsewhere').focus();openFactRun('fact_check','s2',true);await tick();
assert.equal($('fact-run-title').textContent,'Перевірити знову');
assert.deepEqual(previews.at(-1),['/api/stories/st/fact-check/preview',{scene_id:'s2',again:true}]);
$('fact-run-submit').click();await tick();await tick();
assert.deepEqual(runs.at(-1).request,{story_id:'st',mode:'fact_check',scene_id:'s2',fact_check_plan_fingerprint:'c'.repeat(64),fact_check_again:true,budget_limit_usd:'2'});
assert.equal(doc.activeElement.id,'elsewhere');
// The whole book is never bought again silently: the choice of the book drops «again».
openFactRun('fact_check','s2',true);await tick();$('fact-run-book').checked=true;$('fact-run-scene').checked=false;$('fact-run-book').fire('change');await tick();
assert.deepEqual(previews.at(-1)[1],{scene_id:null,again:false});assert.equal($('fact-run-title').textContent,'Перевірити факти');
$('fact-run-submit').click();await tick();await tick();assert.equal('fact_check_again' in runs.at(-1).request,false);
// Not again: the field is absent.
openFactRun('fact_check');await tick();$('fact-run-submit').click();await tick();await tick();
assert.equal('fact_check_again' in runs.at(-1).request,false);assert.equal(runs.at(-1).request.scene_id,null);
// Not ready: the reason and an inactive button, also after the language changes.
plan={...check,ready:false,reason:'Немає сцен із завершеною прозою для перевірки фактів'};openFactRun('fact_check');await tick();
assert.equal($('fact-run-submit').disabled,true);assert.equal($('fact-run-reason').textContent,'Немає сцен із завершеною прозою для перевірки фактів');
setLocale('en');assert.equal($('fact-run-reason').textContent,'There are no scenes with finished prose to check facts in');setLocale('uk');
$('fact-run-cancel').click();
// A role that is not set up: the reason leads to the form of that role, in both languages.
for(const [mode,key,role] of [['fact_check','fact_check.server.no_memory_role','memory'],['memory_facts','memory_facts.server.no_auditor','auditor']]){
  plan={...(mode==='fact_check'?check:facts),ready:false,reason:t(key)};openFactRun(mode);await tick();
  for(const locale of ['en','uk']){
    setLocale(locale);const link=$('fact-run-reason').all(n=>n.tag==='a')[0];
    assert.equal(link.href,'/stories/st/settings?role='+role);assert.equal(link.textContent,t(key));
  }
  $('fact-run-cancel').click();
}
// A failed preview is visible.
previewError=Error('Мережі немає');openFactRun('fact_check');await tick();
assert.equal($('fact-run-status').textContent,'Мережі немає');assert.equal($('fact-run-submit').disabled,true);$('fact-run-cancel').click();previewError=null;
// A late preview of a closed dialog draws nothing.
let release;hold=new Promise(resolve=>release=resolve);plan=check;openFactRun('fact_check');$('fact-run-cancel').click();release();hold=null;await tick();
assert.equal($('fact-run-lines').textContent,'');
