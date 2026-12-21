import {installDialogFixture} from './dialog-fixture.mjs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const elements=new Map(),listeners=new Map();
class Element {dataset={};after(...items){this.placed=items}remove(){this.removed=true}addEventListener(){}setAttribute(name,value){this[name]=value}children=[];textContent='';disabled=false;hidden=false;append(...items){this.children.push(...items)}replaceChildren(){this.children=[]}}
const element=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id)};
globalThis.document={querySelector:element,createElement:()=>new Element(),dispatchEvent:()=>{},addEventListener:(name,fn)=>listeners.set(name,fn)};
globalThis.confirm=()=>true;
installDialogFixture(globalThis.document);globalThis.CustomEvent=class{constructor(type){this.type=type}};
let calls=0,cleared=0,refreshed=0;
globalThis.fetch=async(url,options={})=>{if(options.method){assert.equal(state.saving,true,'trash blocks competing buffer operations');assert.equal(element('#editor').readOnly,true,'typing is blocked while trash is pending');calls++;return {ok:true,json:async()=>({})}}return {ok:true,json:async()=>({scenes:[]})}};
const {installSceneTrash}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/trash.js'));
const state={storyId:'s',scene:{id:'c',revision:3},dirty:true,saving:false};
installSceneTrash(state,async()=>{refreshed++},()=>{cleared++});
// STORE-FOOTER: the named button lives under the narrow-screen scene picker, not in the footer.
const button=element('#scene-select-mobile').placed[0];assert.match(button.className,/scene-delete-mobile/);assert.equal(element('#workspace-scene-actions').children.length,0);
await button.onclick();assert.equal(calls,0,'unsaved text blocks trash');
state.dirty=false;state.saving=true;await button.onclick();assert.equal(calls,0,'saving blocks trash');
state.saving=false;await button.onclick();assert.equal(calls,1);assert.equal(cleared,1);assert.equal(refreshed,1);
// #104: an icon button next to the selected scene in the list shares the same guards.
const activeRow=element('#scene-list .scene-item.active'),holder=activeRow.placed[0],listButton=holder.children[0];
assert.equal(listButton['aria-label'],'Видалити сцену');assert.equal(listButton.title,listButton['aria-label']);
assert.equal(button.textContent,listButton['aria-label'],'the toolbar button carries the same name');
assert.equal(listButton.children[0].className,'icon icon-trash');
state.scene={id:'d',revision:1};state.dirty=true;await listButton.onclick();assert.equal(calls,1,'unsaved text blocks the list button');assert.equal(listButton.disabled,false);
state.dirty=false;state.saving=true;await listButton.onclick();assert.equal(calls,1,'saving blocks the list button');
state.saving=false;await listButton.onclick();assert.equal(calls,2);assert.equal(cleared,2);
state.scene=null;holder.removed=false;listeners.get('scene-selected')();assert.equal(holder.removed,true,'no selected scene: the list button is taken out');
const {installLibraryTrash}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/trash.js'));
const storyButton=new Element();storyButton.dataset={trashStory:'story',revision:'8'};
document.querySelectorAll=()=>[storyButton];
let trashedScenes=[],requests=[],prompts=[],reloads=0,answer=true,runs=[],cancelResponse='cancelled',failCancel=false;
globalThis.location={reload(){reloads++}};
globalThis.confirm=text=>{prompts.push(text);return answer};
globalThis.fetch=async(url,options={})=>{
  if(!options.method)return {ok:true,json:async()=>url.endsWith('/runs')?{runs}:{stories:[],scenes:trashedScenes}};
  requests.push([url,options]);
  if(url.endsWith('/cancel'))return {ok:!failCancel,json:async()=>failCancel?{detail:'Cancellation failed'}:{state:cancelResponse}};
  return {ok:true,json:async()=>({})};
};
installLibraryTrash();
runs=[{id:'old',state:'alternative'},{id:'done',state:'completed'},{id:'paused',state:'paused'}];
await storyButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/runs/old/cancel','/api/runs/paused/cancel','/api/stories/story/trash']);
assert.match(prompts.at(-1),/2/);assert.match(prompts.at(-1),/скасувати/i);
assert.equal(JSON.parse(requests.at(-1)[1].body).expected_revision,8);assert.equal(reloads,1);
requests=[];answer=false;await storyButton.onclick();assert.equal(requests.length,0);assert.equal(storyButton.disabled,false);
answer=true;runs=[{id:'busy',state:'running'},{id:'old',state:'alternative'}];
await storyButton.onclick();assert.equal(requests.length,0,'active generation is never cancelled by trash');
runs=[{id:'old',state:'interrupted'}];failCancel=true;await storyButton.onclick();
assert.equal(requests.length,1);assert.ok(requests[0][0].endsWith('/cancel'));assert.equal(storyButton.disabled,false);
requests=[];failCancel=false;cancelResponse='cancellation_requested';await storyButton.onclick();
assert.equal(requests.length,1,'a resumed run must not be trashed before cancellation completes');
requests=[];cancelResponse='cancelled';runs=[{id:'done',state:'completed'}];await storyButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/stories/story/trash']);
// RUN-ACCEPT-CLOSE: deleting a scene offers to cancel stopped runs instead of a dead end; an active run still blocks it.
const sceneState={storyId:'s2',scene:{id:'x',revision:4},dirty:false,saving:false};
installSceneTrash(sceneState,async()=>{},()=>{});
const sceneButton=element('#scene-select-mobile').placed[0];
requests=[];prompts=[];answer=true;cancelResponse='cancelled';failCancel=false;runs=[{id:'wait',state:'needs_review'},{id:'done',state:'completed'}];
await sceneButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/runs/wait/cancel','/api/scenes/x/trash']);assert.match(prompts.at(-1),/1/);
requests=[];answer=false;await sceneButton.onclick();assert.equal(requests.length,0,'declining keeps runs and scene');
answer=true;runs=[{id:'busy',state:'running'}];prompts=[];await sceneButton.onclick();
assert.equal(requests.length,0,'an active run is never cancelled by scene trash');assert.equal(prompts.length,0);
runs=[{id:'wait',state:'paused'}];cancelResponse='cancellation_requested';await sceneButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/runs/wait/cancel'],'the scene stays until cancellation completes');
requests=[];cancelResponse='cancelled';runs=[];await sceneButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/scenes/x/trash']);assert.doesNotMatch(prompts.at(-1),/запуск/);
// The scene trash list offers the same choice when a scene is restored, under the same buffer lock.
trashedScenes=[{id:'y',title:'Стара',revision:2}];await listeners.get('story-refreshed')();
const panel=element('.scene-panel'),trashList=panel.children.at(-1).children[1],restoreButton=trashList.children[0].children[1];
requests=[];prompts=[];answer=true;cancelResponse='cancelled';runs=[{id:'wait',state:'alternative'}];
const realFetch=globalThis.fetch;let lockedDuringCancel=null;
globalThis.fetch=async(url,options={})=>{if(url.endsWith('/cancel'))lockedDuringCancel=sceneState.saving;return realFetch(url,options)};
await restoreButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/runs/wait/cancel','/api/scenes/y/restore']);assert.match(prompts.at(-1),/1/);
assert.equal(lockedDuringCancel,true,'restore locks the buffer while runs are cancelled');assert.equal(sceneState.saving,false);
requests=[];answer=false;await restoreButton.onclick();assert.equal(requests.length,0,'declining restores nothing');
answer=true;runs=[{id:'busy',state:'queued'}];prompts=[];await restoreButton.onclick();
assert.equal(requests.length,0,'an active run blocks restore');assert.equal(prompts.length,0);
runs=[{id:'wait',state:'interrupted'}];cancelResponse='cancellation_requested';await restoreButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/runs/wait/cancel'],'the scene stays in the trash until cancellation completes');
assert.equal(sceneState.saving,false);assert.equal(restoreButton.disabled,false);
requests=[];runs=[];prompts=[];await restoreButton.onclick();
assert.deepEqual(requests.map(([u])=>u),['/api/scenes/y/restore']);assert.equal(prompts.length,0,'no runs: restore without a question');
// WORKSPACE-TRANSITION: the lock of the trash request belongs to the buffer it was put on. A refused request gives the buffer
// its own state back; after a successful one the next scene's buffer keeps the state its loadBuffer gave it.
{
  const editor=element('#editor'),message=element('#notice');
  let trashOk=true,duringRuns=()=>{};requests=[];answer=true;
  globalThis.fetch=async(url,options={})=>{
    if(!options.method){if(url.endsWith('/runs'))duringRuns();return {ok:true,json:async()=>url.endsWith('/runs')?{runs:[]}:{scenes:[]}}}
    requests.push(url);return {ok:trashOk,json:async()=>trashOk?{}:{detail:'Сцену змінено'}};
  };
  const nextScene=buffer=>{buffer.scene={id:'two',revision:1};buffer.bufferEpoch++;setReadOnly(false)},noScene=()=>{};
  const setup=opens=>{
    const buffer={storyId:'s3',scene:{id:'one',revision:1},dirty:false,saving:false,bufferEpoch:5,loading:null,loadFailed:null};
    installSceneTrash(buffer,async()=>opens(buffer),()=>{buffer.scene=null;buffer.loadFailed=null;buffer.bufferEpoch++});
    return {buffer,remove:element('#scene-select-mobile').placed[0]};
  };
  const {createTextEditor}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/text-editor.js'));
  const setReadOnly=value=>createTextEditor(editor).readOnly(value);
  // A failed load or a history version (read-only) goes away: the next plan is editable.
  let {buffer,remove}=setup(nextScene);buffer.loadFailed={reason:'x'};setReadOnly(true);
  await remove.onclick();assert.deepEqual([requests,buffer.scene.id,editor.readOnly],[['/api/scenes/one/trash'],'two',false]);
  // The only scene: an empty, unlocked editor, as in a book without scenes.
  ({buffer,remove}=setup(noScene));setReadOnly(true);
  await remove.onclick();assert.deepEqual([buffer.scene,editor.readOnly],[null,false]);
  // A refused request: the same buffer stays and keeps its own state.
  for(const own of [true,false]){
    ({buffer,remove}=setup(noScene));trashOk=false;setReadOnly(own);
    await remove.onclick();assert.deepEqual([buffer.scene.id,editor.readOnly,buffer.saving],['one',own,false]);
  }
  // While the material loads nothing is sent, and the reason is said aloud, also when the load starts behind the question.
  trashOk=true;requests=[];prompts=[];({buffer,remove}=setup(noScene));
  buffer.loading={token:1};listeners.get('editor-state-changed')();
  assert.deepEqual([remove.disabled,remove.title],[true,'Матеріал завантажується']);
  message.textContent='';await remove.onclick();
  assert.deepEqual([requests,prompts,message.textContent],[[],[],'Матеріал завантажується']);
  buffer.loading=null;duringRuns=()=>{buffer.loading={token:2}};message.textContent='';await remove.onclick();
  assert.deepEqual([requests,prompts.length,message.textContent],[[],1,'Матеріал завантажується']);
  // After a failed load the scene can go to the trash.
  buffer.loading=null;buffer.loadFailed={reason:'x'};listeners.get('editor-state-changed')();
  assert.deepEqual([remove.disabled,remove.title],[false,'']);
}
console.log('trash buffer and stopped-run guards passed');process.exit(0);
