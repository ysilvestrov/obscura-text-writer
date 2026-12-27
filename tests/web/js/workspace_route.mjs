import assert from 'node:assert/strict';
import {stages, primaryAction, performPrimary,assertReadyDispatch,authorMode,rewriteToAccept} from '../../../src/storygen/web/static/workspace-state.js';
import {createTextEditor} from '../../../src/storygen/web/static/text-editor.js';

assert.deepEqual(stages.map(s=>s.mode),['plan','brief','draft','review','prose','memory']);
const state={scene:{id:'c',heads:{}},mode:'draft',dirty:true,saving:false,bufferEpoch:1};
const calls=[];
const deps={state,save:async()=>{calls.push('save');state.dirty=false;state.scene.heads.draft='d'},run:async spec=>calls.push(spec),show:async mode=>calls.push(mode),accept:async()=>{},next:async()=>calls.push('next')};
await performPrimary(deps);
assert.equal(calls[0],'save');assert.equal(calls[1].editor_source_head,'draft');assert.equal(calls[1].editor_source_version_id,'d');
state.mode='prose';state.scene.heads.memory='m';
assert.match(primaryAction(state).label,/новий варіант пам/);
// R20-WORKSPACE: the repeat action on the draft tab is a short «Редагувати».
{const repeat={scene:{id:'c',heads:{draft:'d',prose:'p'}},mode:'draft',dirty:false};
assert.equal(primaryAction(repeat).label,'Редагувати');
// R20-WORKSPACE-S09: the review tab's primary action is «Прийняти правки».
assert.equal(primaryAction({scene:{id:'c',heads:{}},mode:'review',dirty:false}).label,'Прийняти правки');
assert.equal(primaryAction({...repeat,dirty:true}).label,'Зберегти й редагувати');
assert.equal(primaryAction({...repeat,scene:{id:'c',heads:{draft:'d'}}}).label,'Зберегти й редагувати');}
state.mode='draft';state.dirty=true;calls.length=0;
await assert.rejects(performPrimary({...deps,save:async()=>{throw Error('CAS')}}),/CAS/);assert.deepEqual(calls,[]);
await assert.rejects(performPrimary({...deps,save:async()=>{state.bufferEpoch++;state.dirty=false}}),/зміни/);assert.deepEqual(calls,[]);
state.dirty=false;state.mode='review';state.bufferOrigin='history';
await assert.rejects(performPrimary(deps),/історич/);
state.bufferOrigin='current';state.mode='memory';await performPrimary(deps);assert.equal(calls.at(-1),'next');
const field={value:'',readOnly:false,hidden:false,addEventListener(){},focus(){}};
const editor=createTextEditor(field);const markdown='**Жирний** і *курсив*\r\n\r\nОлена — 👩🏽‍💻';editor.write(markdown);assert.equal(editor.read(),markdown);
editor.readOnly(true);assert.equal(field.readOnly,true);
state.mode='draft';state.bufferOrigin='current';state.workspaceRuns=[{state:'queued'}];
assert.throws(()=>assertReadyDispatch(state,{sceneId:'c',epoch:state.bufferEpoch,mode:'draft'}),/запуск/);
state.workspaceRuns=[];assert.doesNotThrow(()=>assertReadyDispatch(state,{sceneId:'c',epoch:state.bufferEpoch,mode:'draft'}));
console.log('Workspace route and Markdown boundary regressions passed');
// R-49 (WRITING-MODE-S09): in a «Пишу сам» story the primary action never launches a prose run.
{const author={view:{story:{writing_mode:'author'}},scene:{id:'c',heads:{draft:'d'}},dirty:false,saving:false,bufferEpoch:1,bufferOrigin:'current'};
for(const mode of ['plan','brief'])assert.equal(primaryAction({...author,mode}).action,'write',mode);
assert.equal(primaryAction({...author,mode:'plan'}).label,'Писати прозу');
assert.equal(primaryAction({...author,mode:'draft'}).action,'use_draft');
assert.equal(primaryAction({...author,mode:'draft',scene:{id:'c',heads:{}}}).action,'write');
assert.equal(primaryAction({...author,mode:'prose'}).stage,'memory');
for(const mode of ['plan','brief','draft'])assert.equal(primaryAction({...author,mode}).mode,undefined,mode);
const seen=[];
await performPrimary({state:{...author,mode:'plan'},save:async()=>{},run:async spec=>seen.push(['run',spec]),show:async mode=>seen.push(['show',mode]),useDraft:async()=>seen.push(['use']),accept:async()=>{},next:async()=>{}});
await performPrimary({state:{...author,mode:'draft'},save:async()=>{},run:async spec=>seen.push(['run',spec]),show:async mode=>seen.push(['show',mode]),useDraft:async()=>seen.push(['use']),accept:async()=>{},next:async()=>{}});
assert.deepEqual(seen,[['show','prose'],['use']]);
assert.equal(authorMode(author),true);assert.equal(authorMode({view:{story:{writing_mode:'obscura'}}}),false);assert.equal(authorMode({}),false);}
// R20-WORKSPACE-ICONS: one short word for all three forms of a label; ↻ only for a new version; the dot follows dirty.
{const {setDraftVariant}=await import('../../../src/storygen/web/static/draft-variant.js');
const pick=a=>[a.short,a.icon,a.saves];
const plan=heads=>({scene:{id:'p',heads},mode:'plan',dirty:false});
assert.deepEqual(pick(primaryAction(plan({}))),['Завдання','clipboard-list',false]);
assert.deepEqual(pick(primaryAction({...plan({}),dirty:true})),['Завдання','clipboard-list',true]);
assert.deepEqual(pick(primaryAction(plan({brief:'b'}))),['Завдання','refresh-cw',false]);
assert.deepEqual(pick(primaryAction({...plan({brief:'b'}),dirty:true})),['Завдання','refresh-cw',true]);
assert.equal(primaryAction({...plan({brief:'b'}),dirty:true}).label,'Зберегти й створити новий варіант завдання');
assert.deepEqual(pick(primaryAction({scene:{id:'b1',heads:{}},mode:'brief',dirty:false})),['Чернетка','sparkles',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'b1',heads:{draft:'d'}},mode:'brief',dirty:false})),['Чернетка','refresh-cw',false]);
setDraftVariant('b2','outline');
assert.deepEqual(pick(primaryAction({scene:{id:'b2',heads:{}},mode:'brief',dirty:true})),['Конспект','sparkles',true]);
assert.deepEqual(pick(primaryAction({scene:{id:'b2',heads:{draft:'d'}},mode:'brief',dirty:false})),['Конспект','refresh-cw',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{draft:'d'}},mode:'draft',dirty:true})),['Редагувати','file-pen-line',true]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{draft:'d',prose:'p'}},mode:'draft',dirty:false})),['Редагувати','file-pen-line',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'o',heads:{draft:'d'}},mode:'draft',dirty:false,workspaceMaterials:{draft:{id:'d',draft_form:'outline'}}})),['Ghost Mode','ghost',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{}},mode:'review',dirty:false})),['Прийняти','check-check',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{}},mode:'prose',dirty:false})),['Пам’ять','brain',false]);
assert.deepEqual(pick(primaryAction({scene:{id:'c',heads:{memory:'m'}},mode:'prose',dirty:false})),['Пам’ять','refresh-cw',false]);
const memory=last=>({scene:{id:'c',heads:{memory:'m'}},mode:'memory',dirty:true,view:{scenes:last?[{id:'a'},{id:'c'}]:[{id:'c'},{id:'z'}]}});
assert.deepEqual([primaryAction(memory(false)).label,...pick(primaryAction(memory(false)))],['Зберегти вибір і перейти до наступної сцени','Далі','arrow-right',true]);
assert.deepEqual([primaryAction(memory(true)).label,...pick(primaryAction(memory(true)))],['Зберегти вибір і перейти до публікації','Публікація','book-up-2',true]);
const author={view:{story:{writing_mode:'author'}},dirty:false};
assert.deepEqual(pick(primaryAction({...author,mode:'plan',scene:{id:'c',heads:{}}})),['Писати','pencil',false]);
assert.deepEqual(pick(primaryAction({...author,mode:'draft',scene:{id:'c',heads:{draft:'d'}}})),['Взяти','file-check-2',false]);}
// R20-WORKSPACE-S13: «Редагувати» accepts the shown rewrite, then starts the Stylist on exactly that version.
{const review={sceneId:'c',open:true,ready:true,reason:''};
const make=(extra={})=>({scene:{id:'c',heads:{draft:'old',prose:'p'}},mode:'draft',dirty:false,saving:false,bufferEpoch:1,bufferOrigin:'current',assistedReview:true,rewriteReview:review,...extra});
const name=s=>[primaryAction(s).label,primaryAction(s).short,!!primaryAction(s).accepts];
assert.deepEqual(name(make()),['Прийняти й редагувати','Редагувати',true]);
assert.deepEqual(name(make({rewriteReview:{...review,open:false}})),['Редагувати','Редагувати',false]);
assert.equal(rewriteToAccept(make({mode:'prose'})),null);
assert.equal(rewriteToAccept(make({dirty:true})),null);
assert.equal(rewriteToAccept(make({bufferOrigin:'history'})),null);
assert.equal(rewriteToAccept(make({rewriteReview:{...review,sceneId:'other'}})),null);
assert.equal(rewriteToAccept(make()),review);
const press=async(s,accept,buffer=()=>s.scene.heads.draft)=>{
  const seen=[];
  const error=await performPrimary({state:s,save:async()=>seen.push('save'),acceptRewrite:async()=>{seen.push('accept');return accept(s)},bufferVersion:()=>buffer(s),
    run:async spec=>seen.push([spec.mode,spec.editor_source_head,spec.editor_source_version_id])}).then(()=>'',e=>e.message);
  return [seen,error];
};
const accepted=s=>{s.scene={...s.scene,heads:{...s.scene.heads,draft:'new'}};s.bufferEpoch++;s.assistedReview=false;s.rewriteReview={...review,open:false};return 'new'};
assert.deepEqual(await press(make(),accepted),[['accept',['edit_loop','draft','new']],'']);
// Another selection of a decided rewrite is accepted first as well, though nothing else is blocked by it.
assert.deepEqual(await press(make({assistedReview:false}),accepted),[['accept',['edit_loop','draft','new']],'']);
// Nothing starts when the acceptance failed (its error is already shown) or the page moved on.
assert.deepEqual(await press(make(),()=>null),[['accept'],'']);
const moved='Чернетку змінено після прийняття; перевірте її й натисніть «Редагувати» ще раз';
assert.deepEqual(await press(make(),s=>{accepted(s);s.scene.heads.draft='foreign';return 'new'}),[['accept'],moved]);
assert.deepEqual(await press(make(),accepted,()=>'foreign'),[['accept'],moved]);
for(const change of [{scene:{id:'z',heads:{draft:'new'}}},{mode:'prose'},{dirty:true},{saving:true}]){
  const [seen,error]=await press(make(),s=>{accepted(s);Object.assign(s,change);return 'new'},()=>'new');
  assert.deepEqual([seen,error],[['accept'],'Під час збереження з’явилися нові зміни; перевірте текст перед запуском']);
}
// Not previewed: the reason is the panel's; other primary actions still ask for the decision first.
assert.deepEqual(await press(make({rewriteReview:{...review,ready:false,reason:'Перегляньте'}}),accepted),[[],'Перегляньте']);
assert.deepEqual(await press(make({mode:'plan'}),accepted),[[],'Спершу прийміть або відхиліть зміни Белетриста']);
}
