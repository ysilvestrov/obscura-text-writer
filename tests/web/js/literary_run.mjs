import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['button','story-menu-toggle'],['nav','story-menu',[['button','story-menu-literary']]],['input','run-budget'],
  ['dialog','literary-run-dialog',[['p','literary-run-scene'],['fieldset','literary-run-source',[['input','literary-run-draft'],['input','literary-run-prose']]],
    ['div','literary-run-lines'],['p','literary-run-reason'],['p','literary-run-status'],['button','literary-run-submit'],['button','literary-run-cancel']]]]);
const $=id=>doc.querySelector('#'+id);
const {installLiteraryRun,previewLines,resultLines,literaryResult}=await at('literary-run.js');
const {setLocale,t}=await at('i18n.js');
const {controlReason,confirmationText}=await at('run-readiness.js');
const {runModeKey}=await at('run-summary.js');

const plan={ready:true,reason:null,skipped:[],calls:1,model:{provider:'openrouter',model:'z/glm'},plan_fingerprint:'a'.repeat(64),
  cost:{per_call_usd:'0.0900',total_usd:'0.0900',typical_usd:'0.0600',reason:null},
  scenes:[{scene_id:'s2',source:'prose',dropped:2,texts:[['s0',3,'v0'],['s1',4,'v1'],['s2',5,'v2']]}]};
const draftPlan={...plan,scenes:[{scene_id:'s2',source:'draft',dropped:0,texts:[['s2',1,'v2']]}]};
const texts=(value,hasDraft=false)=>previewLines(value,hasDraft).map(line=>line());
const WAIT='Не редагуйте цю сцену, доки триває перевірка: якщо зберегти правки раніше, зауваги не запишуться, а після неї незбережений текст доведеться скопіювати й відкрити чернетку знову.';

// The preview: the model, what is read, what does not fit, what is written and the price.
assert.deepEqual(texts(plan),['Модель ролі «Літературний редактор»: openrouter / z/glm','Буде прочитано прозу сцени.',
  'Для порівняння модель прочитає попередніх сцен: 2.','Найдавніших сцен, які не вміщуються в ліміти ролі: 2. Замість них модель отримає пам’ять, якщо вона є.',
  'Зауваги стануть коментарями чернетки. Для них буде створено чернетку з тексту прози; сама проза не зміниться.',
  'Зауваги попередньої перевірки цієї сцени, яких ви не змінювали, буде замінено.',WAIT,
  'Викликів не більше 1, верхня межа ціни $0.0900, орієнтовно $0.0600.',t('fact_run.ui.irreversible')]);
assert.deepEqual(texts(draftPlan).slice(1,4),['Буде прочитано чернетку сцени.','Зауваги стануть коментарями чернетки. Її текст не зміниться.',
  'Зауваги попередньої перевірки цієї сцени, яких ви не змінювали, буде замінено.']);
assert.equal(texts(plan,true)[5],'Теперішня чернетка лишиться в історії версій.');
assert.ok(!texts(draftPlan,true).includes('Теперішня чернетка лишиться в історії версій.'));
const noSum={per_call_usd:null,total_usd:null,typical_usd:null,reason:null};
assert.ok(texts({...plan,cost:{...noSum,reason:'Ціну моделі не задано'}}).includes('Викликів не більше 1. Вартість невідома: Ціну моделі не задано'));
assert.ok(texts({...plan,cost:noSum,model:{provider:'local',model:'m'}}).some(line=>line.includes('Без оплати провайдеру')));
// A scene that is not read promises neither a price nor comments.
assert.deepEqual(texts({...plan,ready:false,reason:'Сцена не має тексту',scenes:[],calls:0,cost:noSum}),['Модель ролі «Літературний редактор»: openrouter / z/glm']);
assert.deepEqual(texts({...plan,model:null,scenes:[],calls:0,cost:noSum}),[]);

// The summary of a finished run.
const note=(reason,scene=null)=>({title:'<b>Зайве</b>',comment:'Навіщо?',quotes:[{scene:2,text:'Кіт спав'}],reason,scene});
const done=results=>({phase:'done',pending:[],results});
const written={scene_id:'s2',skipped:null,placed:3,dropped:1,earlier_dropped:2,created_draft:true,version_id:'v',unplaced:[]};
const summary=results=>resultLines(done(results)).map(item=>({scene_id:item.scene_id,link:item.link,lines:item.lines.map(line=>line()),notes:item.notes.map(entry=>({...entry,reason:entry.reason()}))}));
assert.deepEqual(summary([written]),[{scene_id:'s2',link:true,notes:[],lines:['Зауваг у чернетці: 3.','Чернетку створено з тексту прози.',
  'Не вмістилися в ліміти коментарів: 1.','Перевірено без найдавніших сцен: 2.']}]);
assert.deepEqual(summary([{...written,placed:0,dropped:0,earlier_dropped:0,created_draft:false,version_id:null}]),[{scene_id:'s2',link:false,notes:[],lines:['Зауваг немає.']}]);
assert.deepEqual(summary([{scene_id:'s2',skipped:'Сцену змінено під час перевірки'}]),
  [{scene_id:'s2',link:false,notes:[],lines:['Сцену не перевірено: Сцену змінено під час перевірки']}]);
const unplaced=summary([{...written,placed:0,dropped:0,earlier_dropped:0,created_draft:false,version_id:null,
  unplaced:[note('not_found'),note('occupied'),note('dismissed'),note('source_changed',5)]}])[0];
assert.deepEqual(unplaced.lines,['Зауваг, які не стали коментарями: 4.']);
assert.deepEqual(unplaced.notes.map(entry=>entry.reason),['Цитати немає в тексті','На цьому місці вже стоїть ваш коментар',
  'Місце, де ви вже відхилили заувагу','Сцену 5 змінено під час перевірки']);
assert.deepEqual(unplaced.notes[0],{title:'<b>Зайве</b>',comment:'Навіщо?',quotes:['Кіт спав'],reason:'Цитати немає в тексті'});
assert.deepEqual(resultLines(null),[]);assert.deepEqual(resultLines({phase:'reading',pending:['s2'],results:[]}),[]);
setLocale('en');
assert.equal(summary([written])[0].lines[0],'Notes in the draft: 3.');
assert.equal(summary([{scene_id:'s2',skipped:'Сцену змінено під час перевірки'}])[0].lines[0],'The scene was not reviewed: The scene changed during the review');
assert.equal(texts(plan)[1],'The prose of the scene will be read.');
setLocale('uk');

// The summary in the run row: the model's text stays text; the link leads to the draft that holds the comments.
const run={id:'r',story_id:'st',state:'completed',request:{mode:'literary',scene_id:'s2'},checkpoint:done([{...written,unplaced:[note('not_found')]}])};
const box=literaryResult(run,doc);
assert.equal(box.all(n=>n.tag==='a')[0].href,'/stories/st?scene=s2&material=draft');
assert.ok(box.textContent.includes('<b>Зайве</b>')&&box.textContent.includes('Кіт спав'));
assert.equal(literaryResult({...run,request:{mode:'fact_check'}},doc),null);
assert.equal(literaryResult({...run,checkpoint:{phase:'reading',pending:['s2'],results:[]}},doc),null);

// The run row: its name, the consent of a resume and the cancel of a failed run.
assert.equal(t(runModeKey(run)),'Літературний редактор');
const failed={state:'failed',request:{mode:'literary'},checkpoint:{phase:'reading'}};
assert.equal(controlReason('cancel',failed),'');assert.equal(controlReason('repeat',failed),'');
assert.notEqual(controlReason('repeat',{...failed,state:'cancelled',checkpoint:{phase:'done'}}),'');
const consent=confirmationText({...plan,roles:{literary:plan.model},evaluator:null,warnings:[]});
assert.equal(consent,'Викликів не більше 1, верхня межа ціни $0.0900.\nЛітературний редактор: openrouter / z/glm\nПродовжити запуск?');

// The dialog.
const previews=[],runs=[];let next=plan,previewError=null,runError=null,hold=null,refreshed=0;
const json=(method,body)=>({method,body});
const api=async(path,options)=>{
  if(path==='/api/runs'){runs.push(options.body);if(runError){const error=runError;runError=null;throw error}return {id:'run1',state:'queued',request:options.body.request}}
  previews.push(path);if(hold)await hold;if(previewError){const error=previewError;previewError=null;throw error}return next;
};
const scenes=[{id:'s1',title:'<i>Перша</i>',position:0,heads:{prose:'p'}},{id:'s2',title:'Друга',position:1,heads:{prose:'p',draft:'d'}}];
const state={storyId:'st',scene:null,view:{scenes,story:{series_id:null,series_bible:false},book_structure:{kind:'flat'}},dirty:false,saving:false,workspaceRun:null,workspaceRuns:[]};
const fire=(name,detail)=>doc.dispatchEvent(new CustomEvent(name,{detail}));
installLiteraryRun({api,json,notice:()=>{},refresh:async()=>{refreshed++},document:doc,state});
const item=$('story-menu-literary'),dialog=$('literary-run-dialog'),submit=$('literary-run-submit');
assert.equal(item.hidden,true,'no open scene');
state.scene=scenes[1];fire('scene-selected');assert.equal(item.hidden,false);
state.view.story.series_bible=true;fire('story-refreshed');assert.equal(item.hidden,true,'the world book is not reviewed');
state.view.story.series_bible=false;fire('story-refreshed');
state.scene={id:'s3',title:'Без тексту',position:2,heads:{}};fire('scene-selected');assert.equal(item.hidden,true,'nothing to read');
state.scene=scenes[1];fire('scene-selected');

item.click();
assert.equal(dialog.open,true);assert.equal(submit.disabled,true,'disabled while the preview loads');await tick();
assert.deepEqual(previews,['/api/stories/st/literary-review/preview?scene_id=s2']);assert.deepEqual(runs,[]);
assert.equal($('literary-run-scene').textContent,'2. Друга');assert.equal(submit.disabled,false);
assert.equal($('literary-run-source').hidden,false);
assert.deepEqual([$('literary-run-draft').checked,$('literary-run-prose').checked],[false,true]);
// The other text is another preview.
next=draftPlan;$('literary-run-prose').checked=false;$('literary-run-draft').checked=true;$('literary-run-draft').fire('change');await tick();
assert.equal(previews.at(-1),'/api/stories/st/literary-review/preview?scene_id=s2&source=draft');
// Unsaved text or a running run blocks the start with a visible reason.
state.dirty=true;fire('editor-state-changed');assert.equal(submit.disabled,true);assert.equal($('literary-run-reason').hidden,false);
assert.notEqual($('literary-run-reason').textContent,'');
state.dirty=false;state.workspaceRuns=[{id:'x',state:'running'}];fire('workspace-run-state',{id:'x',state:'running'});assert.equal(submit.disabled,true);
assert.equal($('literary-run-reason').textContent,t('fact_run.ui.run_active'));
state.workspaceRuns=[];fire('workspace-run-state',{id:'x',state:'completed'});assert.equal(submit.disabled,false);
// A changed plan is shown again and waits for the author.
runError=Object.assign(Error('План літературного редагування змінився; перегляньте знову'),{status:409});let before=previews.length;
submit.click();await tick();await tick();
assert.equal(runs.length,1);assert.equal(previews.length,before+1);assert.equal(dialog.open,true);
assert.equal($('literary-run-status').textContent,t('fact_run.ui.stale'));
// Another refusal is shown as is.
runError=Object.assign(Error('Літературне редагування вже виконується'),{status:409});before=previews.length;
submit.click();await tick();assert.equal(previews.length,before);assert.equal($('literary-run-status').textContent,'Літературне редагування вже виконується');
// The start.
$('run-budget').value='2';submit.click();await tick();await tick();
assert.deepEqual(runs.at(-1).request,{story_id:'st',mode:'literary',scene_id:'s2',literary_source:'draft',literary_plan_fingerprint:'a'.repeat(64),budget_limit_usd:'2'});
assert.equal(dialog.open,false);assert.ok(doc.sent.some(event=>event.type==='run-reveal'&&event.detail.id==='run1'));assert.equal(refreshed,1);
assert.equal(doc.activeElement.id,'story-menu-toggle');

// A finished review the page saw running asks the comments of the open draft to be read again, once.
const reloads=()=>doc.sent.filter(event=>event.type==='draft-comments-changed').length;
fire('workspace-run-state',{id:'old',state:'completed',request:{mode:'literary'}});assert.equal(reloads(),0,'an old run changes nothing');
fire('workspace-run-state',{id:'run1',state:'running',request:{mode:'literary'}});
fire('workspace-run-state',{id:'run1',state:'completed',request:{mode:'literary'}});
fire('workspace-run-state',{id:'run1',state:'completed',request:{mode:'literary'}});assert.equal(reloads(),1);
fire('workspace-run-state',{id:'other',state:'running',request:{mode:'stage'}});fire('workspace-run-state',{id:'other',state:'completed',request:{mode:'stage'}});
assert.equal(reloads(),1);

// A scene with one text has no choice, and its preview sends no source even after another scene was read with one.
state.scene=scenes[0];fire('scene-selected');next=plan;item.click();await tick();
assert.equal($('literary-run-source').hidden,true);assert.equal(previews.at(-1),'/api/stories/st/literary-review/preview?scene_id=s1');
assert.equal($('literary-run-scene').textContent,'1. <i>Перша</i>');
submit.click();await tick();await tick();assert.equal('literary_source' in runs.at(-1).request,false);
// Not ready: the reason of the server; without the role — a link to its form.
next={...plan,ready:false,reason:'Чинна чернетка — конспект',scenes:[],calls:0,cost:noSum};item.click();await tick();
assert.equal(submit.disabled,true);assert.equal($('literary-run-reason').textContent,'Чинна чернетка — конспект');
setLocale('en');assert.equal($('literary-run-reason').textContent,'The current draft is an outline');setLocale('uk');$('literary-run-cancel').click();
next={...next,reason:'Роль не налаштовано: Літературний редактор',model:null};item.click();await tick();
assert.equal($('literary-run-reason').querySelector('a').href,'/stories/st/settings?role=literary');$('literary-run-cancel').click();
// A failed preview is said aloud; an answer that comes after the dialog closed is dropped.
previewError=Error('Мережі немає');item.click();await tick();assert.equal($('literary-run-status').textContent,'Мережі немає');assert.equal(submit.disabled,true);$('literary-run-cancel').click();
let release;hold=new Promise(resolve=>release=resolve);next=plan;item.click();$('literary-run-cancel').click();release();hold=null;await tick();
assert.deepEqual($('literary-run-lines').children,[]);assert.equal(dialog.open,false);
