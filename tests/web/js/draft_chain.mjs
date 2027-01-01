// DRAFT-CHAIN: the menu item, the dialog that starts or continues a chain, and what the run row says about it.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['dialog','draft-chain-dialog',[['h2','draft-chain-title'],['p','draft-chain-scene'],['div','draft-chain-lines'],['p','draft-chain-reason'],
  ['p','draft-chain-status'],['button','draft-chain-submit'],['button','draft-chain-cancel']]]]);
const $=name=>doc.querySelector('#draft-chain-'+name);
const {chainBlocked,chainPending,chainPlanLines,chainMessage,chainResult,chainStepText,installDraftChain}=await at('draft-chain.js');
const {registerWorkspaceCommand}=await at('workspace-commands.js');
const {controlReason}=await at('run-readiness.js');
const {setLocale,t}=await at('i18n.js');

const model={provider:'openrouter',model:'z/glm'};
const plan={ready:true,reason:null,warnings:[],replaces_prose:false,calls:12,plan_fingerprint:'a'.repeat(64),scene_id:'s2',
  steps:[{step:'draft',role:'writer',...model,calls:2},{step:'edit',role:'editor',...model,calls:7},{step:'literary',role:'literary',...model,calls:2},{step:'rewrite',role:'writer',...model,calls:1}],
  cost:{per_call_usd:null,total_usd:'1.2000',typical_usd:null,reason:null}};
const rest={...plan,scene_id:undefined,run_id:'r3',retries_step:'literary',calls:3,plan_fingerprint:'b'.repeat(64),steps:plan.steps.slice(2)};

// The lines of the dialog.
const texts=value=>chainPlanLines(value).map(line=>line());
const PRICE='Викликів не більше 12, верхня межа ціни $1.2000.';
const NO_NOTES='Якщо зауваг не буде, останній крок не потрібен: у чернетку скопіюється текст після Стиліста.';
assert.deepEqual(texts(plan),['1. Белетрист пише чернетку: openrouter / z/glm','2. Стиліст редагує, усі правки приймаються в прозу: openrouter / z/glm',
  '3. Літературний редактор лишає зауваги: openrouter / z/glm','4. Белетрист переписує за зауваженнями, усі зміни приймаються в чернетку: openrouter / z/glm',NO_NOTES,PRICE]);
const UNFINISHED='У цій сцені є незакінчена вичитка. Після нового запуску продовжити її не можна буде.';
assert.deepEqual(texts({...plan,replaces_prose:true,warnings:[UNFINISHED]}).slice(4),[NO_NOTES,
  'Прозу сцени замінить версія після Стиліста. Стара лишиться в історії, а пам’ять, створена з неї, застаріє.',UNFINISHED,PRICE]);
assert.deepEqual(texts(rest).slice(0,3),['3. Літературний редактор лишає зауваги: openrouter / z/glm',
  '4. Белетрист переписує за зауваженнями, усі зміни приймаються в чернетку: openrouter / z/glm','Крок 3 буде виконано й оплачено ще раз.']);
assert.deepEqual(texts({...rest,steps:[],calls:0,retries_step:null}),[t('amounts.no_calls')]);
setLocale('en');
assert.equal(texts(plan)[0],'1. The Scribe drafts the scene: openrouter / z/glm');
assert.equal(texts({...plan,warnings:[UNFINISHED]})[5],'This scene has an unfinished polish. After a new start it cannot be continued.');
setLocale('uk');

// The run row.
const run=(step,mode,extra={})=>({id:'r',story_id:'st',state:'completed',error:null,request:{mode,scene_id:'s2',draft_chain:{id:'c',step}},...extra});
const chain=extra=>({step:2,total:4,next_run_id:null,stopped:null,can_continue:false,done:null,...extra});
assert.equal(chainStepText(run('edit','edit_loop')),'Чернетка з вичиткою: крок 2 із 4');
assert.equal(chainStepText({request:{mode:'stage'}}),'');
assert.deepEqual([undefined,chain(),chain({next_run_id:'n'}),chain({stopped:{}}),chain({done:{}})].map(chainPending),[false,true,false,false,false]);
assert.equal(chainMessage(run('edit','edit_loop'),chain()),null);
const stopped=reason=>chain({stopped:{step:'edit',reason,final:false},can_continue:true});
assert.equal(chainMessage(run('edit','edit_loop'),stopped('Модель, ліміт або ціну змінено після вашої згоди'))(),'Чернетка з вичиткою зупинилася: Модель, ліміт або ціну змінено після вашої згоди');
assert.equal(chainMessage(run('edit','edit_loop',{state:'failed',error:'Збій'}),stopped('Збій')),null,'the error has its own line');
assert.equal(chainMessage(run('edit','edit_loop',{state:'paused'}),stopped(null)),null);
const unplaced=[{title:'<b>Зайве</b>',comment:'Навіщо?',quotes:[{scene:2,text:'Кіт спав'}],reason:'not_found',scene:null}];
const done=notes=>chain({done:{version_id:'v',notes,unplaced}});
const box=chainResult(run('rewrite','rewrite'),done(3),doc);
assert.equal(box.children[0].textContent,'Чернетка з вичиткою готова. Зауваг, переданих на переписування: 3.');
assert.equal(box.all(n=>n.tag==='a')[0].href,'/stories/st?scene=s2&material=draft');
assert.equal(box.children[2].textContent,'Зауваг, які не стали коментарями: 1.<b>Зайве</b>Цитати немає в текстіКіт спавНавіщо?');
const bare=chainResult(run('literary','literary'),done(0),doc);
assert.equal(bare.children[0].textContent,'Чернетка з вичиткою готова. Зауваг не було, тож у чернетці текст після Стиліста.');
assert.equal(bare.children.length,2,'the row of the review lists its own notes');
assert.equal(chainResult({request:{mode:'stage'}},null,doc),null);
// One way to go on: the usual repeat and resume are not offered for a step of a chain.
assert.notEqual(controlReason('repeat',run('edit','edit_loop',{state:'failed'})),'');
assert.notEqual(controlReason('resume',run('edit','edit_loop',{state:'paused'})),'');
assert.equal(controlReason('cancel',run('edit','edit_loop',{state:'paused'})),'');

// The menu item.
const scenes=[{id:'s1',title:'Перша',position:0,heads:{}},{id:'s2',title:'<i>Друга</i>',position:1,heads:{prose:'p'}}];
const state={storyId:'st',scene:scenes[1],view:{scenes,story:{writing_mode:'obscura'}},dirty:false,saving:false,workspaceRun:null,workspaceRuns:[]};
assert.equal(chainBlocked(state),'');
assert.equal(chainBlocked({...state,dirty:true}),'','an unsaved brief is saved first');
assert.equal(chainBlocked({...state,workspaceRun:{state:'running'}}),t('m_9fafcde1c64a'));
assert.equal(chainBlocked({...state,pendingBrief:{}}),t('brief.accept_first'));

// The dialog.
const calls=[],notices=[],started=[];let next=plan,failure=null,saves=0;
const json=(method,body)=>({method,body});
const api=async(path,options)=>{calls.push(options?[path,options.body]:[path]);if(failure){const error=failure;failure=null;throw error}return options?{id:'r1',request:{}}:next};
registerWorkspaceCommand('save',async()=>{saves++;state.dirty=false});
installDraftChain({api,json,notice:(...message)=>notices.push(message),document:doc,state});
doc.addEventListener('draft-chain-started',event=>started.push(event.detail.id));
const fire=(name,detail)=>doc.dispatchEvent(new CustomEvent(name,{detail}));
const dialog=$('dialog'),submit=$('submit');
state.dirty=true;fire('draft-chain-open');await tick();
assert.deepEqual([saves,dialog.open,calls],[1,true,[['/api/scenes/s2/draft-chain/preview']]]);
assert.deepEqual([$('title').textContent,$('scene').textContent,submit.textContent,submit.disabled],['Чернетка з вичиткою','Сцена 2: <i>Друга</i>','Почати',false]);
assert.equal($('lines').children.at(-1).textContent,t('fact_run.ui.irreversible'));
// A plan that changed is shown again, and only the plan shown is agreed to.
calls.length=0;next={...plan,plan_fingerprint:'c'.repeat(64)};
failure=Object.assign(new Error('Моделі, ціна або стан сцени змінилися після перегляду; перегляньте план знову'),{status:409});
submit.click();await tick();
assert.deepEqual([dialog.open,$('status').textContent,started],[true,t('fact_run.ui.stale'),[]]);
submit.click();await tick();
const sent=calls.filter(([path])=>path==='/api/scenes/s2/draft-chain').map(([,body])=>body);
assert.deepEqual(sent.map(body=>body.plan_fingerprint),['a'.repeat(64),'c'.repeat(64)]);
assert.equal(sent[0].request_id,sent[1].request_id,'the repeat of a lost answer finds the same run');
assert.deepEqual([dialog.open,started],[false,['r1']]);
// A refusal: its reason is shown and nothing can be started.
next={...plan,ready:false,reason:'У книзі світу чернетка з вичиткою недоступна',steps:[],calls:0};
fire('draft-chain-open');await tick();
assert.deepEqual([submit.disabled,$('reason').hidden,$('reason').textContent],[true,false,'У книзі світу чернетка з вичиткою недоступна']);
$('cancel').click();assert.equal(dialog.open,false);
// Another run that starts meanwhile closes the way.
next=plan;fire('draft-chain-open');await tick();assert.equal(submit.disabled,false);
state.workspaceRun={state:'running'};fire('workspace-run-state');
assert.deepEqual([submit.disabled,$('reason').textContent],[true,t('fact_run.ui.run_active')]);
state.workspaceRun=null;$('cancel').click();
// The rest of a stopped chain, of a scene that need not be open.
calls.length=0;next=rest;state.scene=scenes[0];
fire('draft-chain-continue',{id:'r3',request:{scene_id:'s2'}});await tick();
assert.deepEqual([$('title').textContent,$('scene').textContent,submit.textContent],['Продовжити вичитку','Сцена 2: <i>Друга</i>','Продовжити']);
submit.click();await tick();
assert.deepEqual(calls,[['/api/runs/r3/draft-chain/preview'],['/api/runs/r3/draft-chain/continue',{plan_fingerprint:'b'.repeat(64)}]]);
assert.deepEqual([started,notices],[['r1','r1'],[]]);
console.log('draft chain passed');
