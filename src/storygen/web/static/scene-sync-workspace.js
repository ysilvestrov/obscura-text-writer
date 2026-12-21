// MCP-BRIDGE (#105): on return to the page, notice scene changes made elsewhere (a chat client, another window).
// A clean buffer is replaced by the story-refreshed handler in versions.js; otherwise the author gets a notice.
import {t,uiText,uiAttr} from './i18n.js';
import {api,notice} from './api.js';
import {state,refresh,clearSceneBuffer} from './editor.js';
import {invokeWorkspaceCommand} from './workspace-commands.js';
import {revisionsChanged,externalNotice,cleanBuffer,droppableBuffer,createSceneSync,ghostOpen,storyChanged} from './scene-sync.js';

const box=document.querySelector('#external-change'),text=box?.querySelector('span'),button=box?.querySelector('button');
const saveButton=document.querySelector('#save-text');
const MATERIALS=['plan','brief','draft','review','prose','memory'];
let lastKind=null;

async function check(){
  if(!state.view||!state.storyId)return;
  const payload=await api(`/api/stories/${encodeURIComponent(state.storyId)}/scene-revisions`,{fresh:true});
  const {scenes,writing_mode}=payload;
  // MEMORY-LOCATIONS-S12: a story-level change made elsewhere (the locations page) reloads the view too; a dirty buffer
  // is never overwritten by refresh.
  const storyMoved=storyChanged(state.view,payload);
  // R-49: a mode switch changes only the story revision; the workspace redraws its actions for the new mode.
  // Scene changes made in the same absence are still handled below (deletion notice, buffer protection).
  const modeChanged=!!writing_mode&&writing_mode!==state.view.story?.writing_mode;
  const result=revisionsChanged(state.view.scenes,scenes,state.scene);
  // A view refreshed by the author's own action can be current while the buffer is still behind: notice that once.
  if(!modeChanged&&!storyMoved&&!result.changed&&(state.externalChange||!(result.currentChanged||result.currentGone)))return;
  if(result.currentChanged||result.currentGone)state.externalChange=true;
  if(result.currentGone&&droppableBuffer(state,ghostOpen()))clearSceneBuffer();
  await refresh({fresh:true});
}

const sync=createSceneSync({check,busy:()=>state.saving||(state.refreshing||0)>0});
const trigger=()=>{void sync.trigger()};
const settle=()=>{void sync.settle()};
document.addEventListener('visibilitychange',()=>{if(!document.hidden)trigger()});
globalThis.addEventListener?.('focus',trigger);
// A page restored from the back/forward cache shows its old state: check it as on any return.
globalThis.addEventListener?.('pageshow',event=>{if(event.persisted)trigger()});
document.addEventListener('workspace-sync-settle',settle);
document.addEventListener('editor-state-changed',settle);

// A buffer that becomes clean while behind (the author undid the edits) is reloaded, not just relieved of its notice.
let reloading=false;
const reloadable=()=>externalNotice(state)==='changed'&&cleanBuffer(state,ghostOpen())&&MATERIALS.includes(state.mode);
function reloadIfClean(){
  if(reloading||!reloadable())return;
  reloading=true;
  // One keystroke emits several buffer events (input, then the comment layer bumps the epoch); show() would abort
  // on that epoch change, so the reload waits until the keystroke has settled and checks again.
  setTimeout(async()=>{
    try{if(reloadable())await invokeWorkspaceCommand('show',state.mode)}catch(error){notice(error.message,'error')}finally{reloading=false}
  },0);
}
document.addEventListener('editor-state-changed',reloadIfClean);

function render(){
  if(!box)return;
  let kind=externalNotice(state);
  // A clean buffer is being reloaded by the story-refreshed handler; announcing the change first would only flash.
  if(kind==='changed'&&cleanBuffer(state,ghostOpen())&&MATERIALS.includes(state.mode))kind=null;
  box.hidden=!kind;box.dataset.kind=kind||'';
  uiText(text,'textContent',()=>kind==='gone'?t('sync.trashed'):kind?t('sync.changed'):'');
  button.hidden=kind!=='changed';
  uiText(button,'textContent',()=>t('sync.open_newer'));
  // R20-WORKSPACE-ICONS: Save is an icon; its title keeps the name and adds why it is off.
  // One attr:title binding with the template and brief-editor (uiAttr), so a language switch keeps the last writer;
  // a brief form that blocks Save owns the title (brief-editor.js) and is not overwritten here.
  if(kind==='gone'){saveButton.disabled=true;uiAttr(saveButton,'title',()=>`${t('m_bf610d493cb4')}\n${t('sync.trashed')}`)}
  else{if(!saveButton.dataset.briefBlocked)uiAttr(saveButton,'title',()=>t('m_bf610d493cb4'));if(lastKind==='gone')saveButton.disabled=state.saving||!!state.loading||!!state.loadFailed||['history','blueprint','review'].includes(state.mode)}
  lastKind=kind;
}
// Blueprint and history buffers are not materials of their own: the newer version opens in the plan.
button?.addEventListener('click',()=>{invokeWorkspaceCommand('show',MATERIALS.includes(state.mode)?state.mode:'plan').catch(error=>notice(error.message,'error'))});
for(const event of ['editor-state-changed','story-refreshed','scene-selected'])document.addEventListener(event,render);
render();
