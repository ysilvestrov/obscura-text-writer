import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['button','story-menu-toggle'],['nav','story-menu',[['button','story-menu-literary'],['button','story-menu-literary-book']]],['input','run-budget'],
  ['dialog','literary-run-dialog',[['p','literary-run-scene'],['fieldset','literary-run-scope',[['input','literary-run-model'],['input','literary-run-repeats']]],
    ['fieldset','literary-run-reading',[['input','literary-run-scenes'],['input','literary-run-book']]],
    ['label','literary-run-overview-label',[['input','literary-run-overview']]],['fieldset','literary-run-source',[['input','literary-run-draft'],['input','literary-run-prose']]],
    ['div','literary-run-lines'],['p','literary-run-reason'],['p','literary-run-status'],['button','literary-run-submit'],['button','literary-run-cancel']]]]);
const $=id=>doc.querySelector('#'+id);
const {installLiteraryRun,previewLines,resultLines,literaryResult}=await at('literary-run.js');
const {setLocale,t,diagnostic}=await at('i18n.js');
const {controlReason,confirmationText}=await at('run-readiness.js');
const {runModeKey}=await at('run-summary.js');

const plan={ready:true,reason:null,skipped:[],calls:2,model:{provider:'openrouter',model:'z/glm'},plan_fingerprint:'a'.repeat(64),
  cost:{per_call_usd:'0.0900',total_usd:'0.1800',typical_usd:'0.0600',reason:null},
  scope:'all',reading:null,overview:{offered:false,included:false,reason:null},versions:{s0:'v0',s1:'v1',s2:'v2'},
  scenes:[{scene_id:'s2',source:'prose',dropped:2}]};
const draftPlan={...plan,versions:{s2:'v2'},scenes:[{scene_id:'s2',source:'draft',dropped:0}]};
const texts=(value,hasDraft=false,scenes=[])=>previewLines(value,{hasDraft,scenes}).map(line=>line());
const RETRY='Якщо відповідь моделі непридатна, запит буде надіслано ще раз; межа це враховує. Якщо ліміт відповіді з’їло міркування моделі, запуск зупиниться без повтору.';
const WAIT='Не редагуйте цю сцену, доки триває перевірка: якщо зберегти правки раніше, зауваги не запишуться, а після неї незбережений текст доведеться скопіювати й відкрити чернетку знову.';

// The preview: the model, what is read, what does not fit, what is written and the price.
assert.deepEqual(texts(plan),['Модель ролі «Літературний редактор»: openrouter / z/glm','Буде прочитано прозу сцени.',
  'Для порівняння модель прочитає попередніх сцен: 2.','Найдавніших сцен, які не вміщуються в ліміти ролі: 2. Замість них модель отримає пам’ять, якщо вона є.',
  'Зауваги стануть коментарями чернетки. Для них буде створено чернетку з тексту прози; сама проза не зміниться.',
  'Зауваги попередньої перевірки цієї сцени, яких ви не змінювали, буде замінено.',WAIT,
  'Викликів не більше 2, верхня межа ціни $0.1800, орієнтовно $0.0600.',RETRY,t('fact_run.ui.irreversible')]);
assert.deepEqual(texts(draftPlan).slice(1,4),['Буде прочитано чернетку сцени.','Зауваги стануть коментарями чернетки. Її текст не зміниться.',
  'Зауваги попередньої перевірки цієї сцени, яких ви не змінювали, буде замінено.']);
assert.equal(texts(plan,true)[5],'Теперішня чернетка лишиться в історії версій.');
assert.ok(!texts(draftPlan,true).includes('Теперішня чернетка лишиться в історії версій.'));
const noSum={per_call_usd:null,total_usd:null,typical_usd:null,reason:null};
assert.ok(texts({...plan,cost:{...noSum,reason:'Ціну моделі не задано'}}).includes('Викликів не більше 2. Вартість невідома: Ціну моделі не задано'));
assert.ok(texts({...plan,cost:noSum,model:{provider:'local',model:'m'}}).some(line=>line.includes('Без оплати провайдеру')));
// A scene that is not read promises neither a price nor comments.
assert.deepEqual(texts({...plan,ready:false,reason:'Сцена не має тексту',scenes:[],calls:0,cost:noSum}),['Модель ролі «Літературний редактор»: openrouter / z/glm']);
assert.deepEqual(texts({...plan,model:null,scenes:[],calls:0,cost:noSum}),[]);

// The earlier books of a series: read as a block or a memory, left out, or nothing to say.
const SERIES='Редактор читає також події попередніх книг серії.',LEFT='Події попередніх книг не вмістилися в запит.';
const oneScene=series=>texts({...plan,scenes:[{...plan.scenes[0],series}]});
assert.deepEqual(oneScene(null),texts(plan));
assert.deepEqual([oneScene('block')[4],oneScene('memory')[4],oneScene('left_out')[4]],[SERIES,SERIES,LEFT]);

// The summary of a finished run.
const note=(reason,scene=null)=>({title:'<b>Зайве</b>',comment:'Навіщо?',quotes:[{scene:2,text:'Кіт спав'}],reason,scene});
const done=results=>({phase:'done',pending:[],results});
const written={step:'scene',scene_id:'s2',skipped:null,placed:3,dropped:1,repeats:0,repeats_dropped:0,earlier_dropped:2,created_draft:true,version_id:'v',unplaced:[]};
const summary=results=>resultLines(done(results)).map(item=>({scene_id:item.scene_id,link:item.link,lines:item.lines.map(line=>line()),notes:item.notes.map(entry=>({...entry,reason:entry.reason()}))}));
assert.deepEqual(summary([written]),[{scene_id:'s2',link:true,notes:[],lines:['Зауваг у чернетці: 3.','Чернетку створено з тексту прози.',
  'Не вмістилися в ліміти коментарів: 1.','Перевірено без найдавніших сцен: 2.']}]);
assert.deepEqual(summary([{...written,placed:0,dropped:0,earlier_dropped:0,created_draft:false,version_id:null}]),[{scene_id:'s2',link:false,notes:[],lines:['Зауваг немає.']}]);
assert.deepEqual(summary([{scene_id:'s2',skipped:'Сцену змінено під час перевірки'}]),
  [{scene_id:'s2',link:false,notes:[],lines:['Сцену не перевірено: Сцену змінено під час перевірки']}]);
const RUNAWAY='Модель зациклилася на пробілах у структурованій відповіді (понад 1024 поспіль); потік зупинено, частковий текст збережено. Імовірно, промпт не описує обов’язкове поле JSON-схеми.';
const twice=[{step:'scene',scene_id:'s2',skipped:RUNAWAY,retried:true},{step:'book',scene_id:null,skipped:'Модель не дала відповіді',retried:true}];
assert.deepEqual(summary(twice).map(item=>item.lines),[['Сцену не перевірено, повтор теж не вдався: '+RUNAWAY],['Усю книгу не прочитано, повтор теж не вдався: Модель не дала відповіді']]);
const unplaced=summary([{...written,placed:0,dropped:0,earlier_dropped:0,created_draft:false,version_id:null,
  unplaced:[note('not_found'),note('occupied'),note('dismissed'),note('source_changed',5),note('blocked',6)]}])[0];
assert.deepEqual(unplaced.lines,['Зауваг, які не стали коментарями: 5.']);
assert.deepEqual(unplaced.notes.map(entry=>entry.reason),['Цитати немає в тексті','На цьому місці вже стоїть ваш коментар',
  'Місце, де ви вже відхилили заувагу','Сцену 5 змінено під час перевірки','Сцену 6 зараз не можна коментувати: вона чекає рішення про правки або не має придатного тексту']);
assert.deepEqual(unplaced.notes[0],{title:'<b>Зайве</b>',comment:'Навіщо?',quotes:['Кіт спав'],reason:'Цитати немає в тексті'});
assert.deepEqual(resultLines(null),[]);assert.deepEqual(resultLines({phase:'reading',pending:['s2'],results:[]}),[]);
setLocale('en');
assert.equal(summary([written])[0].lines[0],'Notes in the draft: 3.');
assert.equal(summary([{scene_id:'s2',skipped:'Сцену змінено під час перевірки'}])[0].lines[0],'The scene was not reviewed: The scene changed during the review');
assert.equal(texts(plan)[1],'The prose of the scene will be read.');
assert.equal(texts(plan).at(-2),"If the model's answer cannot be used, it is asked once more; the bound includes that. If the model's reasoning used up the answer limit, the run stops without a retry.");
assert.deepEqual(summary(twice).map(item=>item.lines),[['The scene was not reviewed, and the retry failed too: The model got stuck emitting whitespace in a structured response (more than 1024 in a row); the stream was stopped and partial text was saved. The prompt probably does not describe a required JSON schema field.'],
  ['The whole book was not read, and the retry failed too: '+diagnostic('Модель не дала відповіді')]]);
for(const text of ['Модель не дала відповіді','Відповідь Літературного редактора не відповідає схемі','Відповідь Літературного редактора обірвано: вичерпано ліміт виводу'])assert.doesNotMatch(diagnostic(text),/[а-яіїєґ]/i);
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
assert.equal(consent,'Викликів не більше 2, верхня межа ціни $0.1800.\nЛітературний редактор: openrouter / z/glm\nПродовжити запуск?');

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
assert.deepEqual(previews,['/api/stories/st/literary-review/preview?scene_id=s2&overview=true']);assert.deepEqual(runs,[]);
assert.equal($('literary-run-scene').textContent,'2. Друга');assert.equal(submit.disabled,false);
assert.equal($('literary-run-source').hidden,false);
assert.deepEqual([$('literary-run-draft').checked,$('literary-run-prose').checked],[false,true]);
// The other text is another preview.
next=draftPlan;$('literary-run-prose').checked=false;$('literary-run-draft').checked=true;$('literary-run-draft').fire('change');await tick();
assert.equal(previews.at(-1),'/api/stories/st/literary-review/preview?scene_id=s2&source=draft&overview=true');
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
assert.equal($('literary-run-source').hidden,true);assert.equal(previews.at(-1),'/api/stories/st/literary-review/preview?scene_id=s1&overview=true');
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

// --- the whole book
const BOOK=[{id:'s1',title:'Перша',position:0},{id:'s2',title:'<b>Друга</b>',position:1},{id:'s3',title:'Третя',position:2},{id:'s4',title:'Четверта',position:3}];
const bookPlan={...plan,calls:4,reading:'scenes',overview:{offered:true,included:false,reason:null},versions:{s1:'v1',s2:'v2'},
  scenes:[{scene_id:'s1',source:'prose',dropped:0},{scene_id:'s2',source:'draft',dropped:3}],
  skipped:[{scene_id:'s3',reason:'Сцена не має тексту'},{scene_id:'s4',reason:'Сцена не має тексту'}]};
assert.deepEqual(texts(bookPlan,false,BOOK),['Модель ролі «Літературний редактор»: openrouter / z/glm','Сцен буде перевірено: 2, кожну — окремим викликом разом із попередніми.',
  'Сцен, для яких не вміщуються найдавніші попередні: 1. Найбільше буде пропущено: 3.','Не буде перевірено сцени 3, 4: Сцена не має тексту',
  'Зауваги стануть коментарями чернеток. Де проза новіша за чернетку, буде створено чернетку з тексту прози; сама проза не зміниться.',
  'Зауваги попередніх перевірок цих сцен, яких ви не змінювали, буде замінено.',
  'Не редагуйте сцен, доки триває перевірка: змінену сцену буде пропущено, а незбережений текст сцени, яка тим часом отримала зауваги, доведеться скопіювати й відкрити чернетку знову.',
  'Викликів не більше 4, верхня межа ціни $0.1800, орієнтовно $0.0600.',RETRY,t('fact_run.ui.irreversible')]);
const once=texts({...bookPlan,calls:2,reading:'book',skipped:[],scenes:bookPlan.scenes.map(row=>({...row,dropped:0}))},false,BOOK);
assert.deepEqual([once[1],once[3]],['Сцен буде перевірено: 2, усі — одним викликом.','Зауваги попереднього прочитання всієї книги, яких ви не змінювали, буде замінено; зауваги «По сценах» лишаться.']);
// A book by scenes counts the scenes without the earlier books; one reading of the whole book has them or not.
const ofSeries=(value,...states)=>texts({...bookPlan,...value,scenes:bookPlan.scenes.map((row,index)=>({...row,series:states[index]??null}))},false,BOOK).filter(line=>/попередніх книг/.test(line));
const LEFT_IN_ONE='Сцен, у запит яких не вмістилися події попередніх книг: 1.';
assert.deepEqual(ofSeries({},'block','left_out'),[SERIES,LEFT_IN_ONE]);
assert.deepEqual(ofSeries({},'left_out'),[LEFT_IN_ONE]);
assert.deepEqual([ofSeries({reading:'book',series:'block'}),ofSeries({reading:'book',series:'left_out'}),ofSeries({reading:'book',series:null})],[[SERIES],[LEFT],[]]);
assert.deepEqual(ofSeries({overview:{offered:true,included:true,reason:null,series:'left_out'}},'block','block'),[SERIES,'В огляд події попередніх книг не вмістилися.']);
const repeatsPlan={...plan,scope:'repeats',model:null,calls:0,cost:noSum,versions:{s2:'v2'},scenes:[{scene_id:'s2',source:'draft',dropped:0}]};
assert.deepEqual(texts(repeatsPlan),['Obscura порівняє фрази з іншими сценами книги. Модель не викликається, оплати немає.','Повтори стануть коментарями чернетки. Її текст не зміниться.',
  'Попередні коментарі про повтори, яких ви не змінювали, буде замінено; зауваги лишаться.',t('fact_run.ui.irreversible')]);
assert.ok(texts({...repeatsPlan,scenes:[{scene_id:'s2',source:'prose',dropped:0}]}).includes('Повтори стануть коментарями чернетки. Якщо вони знайдуться, буде створено чернетку з тексту прози; сама проза не зміниться.'));
// The overview of a review of one scene writes into the whole book, and its price does not know the notes to come.
const looked=texts({...plan,overview:{offered:true,included:true,reason:null}});
assert.deepEqual(looked.filter(line=>line.startsWith('Огляд')),[t('literary.ui.overview_writes'),t('literary.ui.overview_cost')]);
assert.deepEqual(texts({...plan,cost:noSum,overview:{offered:true,included:true,reason:null}}).filter(line=>line.startsWith('Огляд')),[t('literary.ui.overview_writes')]);
assert.deepEqual(texts({...bookPlan,overview:{offered:true,included:true,reason:null}},false,BOOK).filter(line=>line.startsWith('Огляд')),[t('literary.ui.overview_replaces'),t('literary.ui.overview_cost')]);
const tooLong={...plan,overview:{offered:true,included:false,reason:'Відповідь моделі обірвано'}};
assert.ok(texts(tooLong).includes('Огляду всієї книги не буде: Відповідь моделі обірвано'));

// The summary of several steps names every scene; the book step has a row per scene it wrote into.
const names=results=>resultLines(done(results),{scenes:BOOK}).map(item=>({title:item.title?.()??null,scene_id:item.scene_id,link:item.link,lines:item.lines.map(line=>line())}));
const quiet={...written,placed:0,dropped:0,earlier_dropped:0,created_draft:false,version_id:null};
assert.deepEqual(names([{...quiet,scene_id:'s1',placed:2,repeats:1,repeats_dropped:4,version_id:'v'},{step:'scene',scene_id:'s2',skipped:'Сцену змінено під час перевірки'}]),[
  {title:'1. Перша',scene_id:'s1',link:true,lines:['Зауваг у чернетці: 2.','Повторів у чернетці: 1.','Повторів понад ліміт: 4.']},
  {title:'2. <b>Друга</b>',scene_id:'s2',link:false,lines:['Сцену не перевірено: Сцену змінено під час перевірки']}]);
assert.deepEqual(names([{...quiet,scene_id:'s1'},{...quiet,scene_id:'s2',scenes:{s1:{placed:1,repeats:0,version_id:'a',created_draft:true},s3:{placed:1,repeats:0,version_id:'b',created_draft:false}},placed:1}]),[
  {title:'1. Перша',scene_id:'s1',link:true,lines:['Зауваг немає.']},
  {title:'2. <b>Друга</b>',scene_id:'s2',link:false,lines:['Зауваги також у чернетках інших сцен: 1, 3.']}]);
const whole={step:'book',scene_id:null,skipped:null,placed:2,dropped:0,repeats:1,repeats_dropped:0,unplaced:[],
  scenes:{s1:{placed:1,repeats:0,version_id:'a',created_draft:true},s3:{placed:1,repeats:1,version_id:'b',created_draft:false}}};
assert.deepEqual(names([whole]),[{title:'Уся книга',scene_id:null,link:false,lines:['Зауваг у чернетках: 2.','Повторів у чернетках: 1.']},
  {title:'1. Перша',scene_id:'s1',link:true,lines:['Зауваг у чернетці: 1.','Чернетку створено з тексту прози.']},{title:'3. Третя',scene_id:'s3',link:true,lines:['Зауваг у чернетці: 1.','Повторів у чернетці: 1.']}]);
// The summary names only what was left out.
assert.deepEqual(names([{...quiet,series:'left_out'},{...quiet,scene_id:'s1',series:'block'}]).map(row=>row.lines),[['Зауваг немає.',LEFT],['Зауваг немає.']]);
assert.deepEqual(names([{step:'book',scene_id:null,skipped:'Модель не дала відповіді'}])[0].lines,['Усю книгу не прочитано: Модель не дала відповіді']);
assert.deepEqual(resultLines(done([quiet]),{scope:'repeats'})[0].lines.map(line=>line()),['Повторів немає.']);
assert.equal(names([{...quiet,scene_id:'gone'},quiet])[0].title,'Сцена в кошику');
const bookBox=literaryResult({...run,checkpoint:done([{...quiet,scene_id:'s1',version_id:'v',placed:1},{...quiet,scene_id:'s2'}])},doc,BOOK);
assert.deepEqual(bookBox.all(n=>n.tag==='a').map(n=>[n.href,n.textContent]),[['/stories/st?scene=s1&material=draft','1. Перша']]);
assert.ok(bookBox.textContent.includes('2. <b>Друга</b>'));

setLocale('en');
assert.equal(previewLines({...plan,overview:{offered:true,included:false,reason:'Сцена не має тексту'}}).map(line=>line()).at(-4),'There will be no overview of the whole book: The scene has no text');
assert.equal(diagnostic('Перевищено операційний ліміт входу: 5 символів, дозволено 4; приблизно 3 токенів, доступно 2. Текст не обрізано. Оберіть читання «По сценах» або збільште межі ролі.').match(/[А-яіїєґ]/),null);
setLocale('uk');

// The dialog of the book: the reading of the settings, the overview, only repeats.
const bookItem=$('story-menu-literary-book');const url=()=>previews.at(-1).split('?')[1]||'';
assert.equal(bookItem.hidden,false);
state.scene=null;fire('scene-selected');assert.equal(bookItem.hidden,false,'the book needs no open scene');
next={...bookPlan,reading:'book',overview:{offered:false,included:false,reason:null}};bookItem.click();await tick();
assert.equal(dialog.open,true);assert.equal(url(),'overview=true');assert.equal($('literary-run-scene').textContent,'Уся книга');
assert.deepEqual([$('literary-run-source').hidden,$('literary-run-reading').hidden,$('literary-run-overview-label').hidden],[true,false,true]);
assert.deepEqual([$('literary-run-scenes').checked,$('literary-run-book').checked,$('literary-run-model').checked],[false,true,true]);
next={...bookPlan,overview:{offered:true,included:true,reason:null}};$('literary-run-book').checked=false;$('literary-run-scenes').checked=true;$('literary-run-scenes').fire('change');await tick();
assert.equal(url(),'reading=scenes&overview=true');assert.deepEqual([$('literary-run-overview-label').hidden,$('literary-run-overview').checked],[false,true]);
submit.click();await tick();await tick();
assert.deepEqual(runs.at(-1).request,{story_id:'st',mode:'literary',literary_reading:'scenes',literary_overview:true,literary_plan_fingerprint:'a'.repeat(64),budget_limit_usd:'2'});
bookItem.click();await tick();assert.equal(url(),'overview=true','the choices do not stay for the next time');
next=bookPlan;$('literary-run-overview').checked=false;$('literary-run-overview').fire('change');await tick();assert.equal(url(),'');
assert.equal($('literary-run-overview-label').hidden,false,'the overview can be asked for again');
submit.click();await tick();await tick();assert.equal('literary_overview' in runs.at(-1).request,false);
next=repeatsPlan;bookItem.click();await tick();$('literary-run-model').checked=false;$('literary-run-repeats').checked=true;$('literary-run-repeats').fire('change');await tick();
assert.equal(url(),'scope=repeats');assert.deepEqual([$('literary-run-reading').hidden,$('literary-run-overview-label').hidden],[true,true]);
submit.click();await tick();await tick();
assert.deepEqual(runs.at(-1).request,{story_id:'st',mode:'literary',literary_scope:'repeats',literary_plan_fingerprint:'a'.repeat(64),budget_limit_usd:'2'});
// The world book and a book without a text have no item.
state.view.story.series_bible=true;fire('story-refreshed');assert.equal(bookItem.hidden,true);state.view.story.series_bible=false;
state.view.scenes=[{id:'x',title:'Порожня',position:0,heads:{}}];fire('story-refreshed');assert.equal(bookItem.hidden,true);
