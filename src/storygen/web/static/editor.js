// First import: captures a Ghost Mode link before the initial refresh rewrites the address (MCP-BRIDGE-S23).
import './ghost-link.js';
import {renderOriginInto} from './external-origin.js';
import {confirmDialog,promptDialog} from './dialogs.js';
import {live,t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML} from './i18n.js';
import {api,json,notice} from './api.js';
import {renderImportJournal} from './import-journal.js';
import {sceneStatus} from './workspace-status.js';
import {renderImportResults,showImportPending,showImportRefreshWarning} from './import-results.js';
import {installSceneTrash} from './trash.js';
import {createTextEditor} from './text-editor.js';
import {confirmUnsaved,discardCoreDraft} from './core-review.js';
import {captureState,countChoice,refusalReason} from './action-refusal.js';
import {offerImportInvalidation} from './link-invalidation.js';
import {readWorkspacePosition,rememberWorkspacePosition,resolveWorkspacePosition,updateWorkspaceUrl,sceneSwitchMaterial} from './workspace-position.js';
import {openMaterial,markSaveState} from './workspace-transition.js';
import {draftCaret} from './draft-caret.js';
import {registerWorkspaceCommand,invokeWorkspaceCommand} from './workspace-commands.js';
import {externalNotice,adoptsScene,ghostOpen} from './scene-sync.js';
import {groupScenes,sceneMarks} from './book-structure.js';
import {installPlanNumbering} from './plan-numbering-editor.js';

export const state={storyId:document.querySelector('#workspace')?.dataset.storyId,scene:null,view:null,mode:'plan',dirty:false,saving:false,bufferEpoch:0,loading:null,loadFailed:null};
export const initialWorkspacePosition=readWorkspacePosition(state.storyId,globalThis.location?.search||'');
let authorComments=null,positionRestored=false;
export function registerAuthorComments(controller){authorComments=controller;}
export const getAuthorComments=()=>authorComments;
const editor=document.querySelector('#editor');
export const textEditor=createTextEditor(editor);
// PLAN-NUMBERING: only the scene plan, in the plain textarea, for the current editable buffer.
export const planNumbering=installPlanNumbering({element:editor,active:()=>state.mode==='plan'&&state.bufferOrigin!=='history'&&!textEditor.isReadOnly()&&!state.saving});
const placeholders={
  get plan(){return t("m_af47cedafa12")},
  get brief(){return t("m_d5bd1ca9098e")},
  get draft(){return t("m_f7662a3cd77a")},
  get prose(){return t("m_e7390f027430")},
  get memory(){return t("m_b17c1fbe1061")}
};
const saveButton=document.querySelector('#save-text');
const changed=()=>document.dispatchEvent(new CustomEvent('editor-state-changed'));

// Presentation only: never rewrite the title in storage or the editor buffer.
export function displaySceneTitle(title){
  return title.replace(/^\s*#{1,6}\s+/, '').replace(/\*\*|__/g, '').trim();
}

// MCP-BRIDGE: the status row names the external client of the version in the buffer; an author save replaces the ref.
function renderOrigin(ref){renderOriginInto(document.querySelector('#workspace-origin'),ref)}
export function loadBuffer(scene,mode,text,origin='current',ref=null){
  // WORKSPACE-TRANSITION: any other write into the buffer cancels an unfinished transition.
  state.loading=null;state.loadFailed=null;
  if(textEditor.hasFocus())draftCaret.hold();  // the write builds the editor anew
  textEditor.write(text,{material:mode,content_format:ref?.content_format||'plain',version_id:ref?.id,source_ref:ref});
  state.scene=scene;state.mode=mode;state.dirty=false;state.externalChange=false;state.bufferEpoch++;
  if(origin==='current'&&['plan','brief','draft','review','prose','memory'].includes(mode)){
    const position={scene_id:scene.id,material:mode};rememberWorkspacePosition(state.storyId,position);updateWorkspaceUrl(position);
  }
    state.bufferOrigin=origin;
  renderOrigin(ref);
  textEditor.placeholder(live(()=>placeholders[mode]||''));
  textEditor.readOnly(origin==='history'||['review','blueprint'].includes(mode));
  uiText(document.querySelector('#save-state'),"textContent",()=>(t("m_4fc1598084c2")));
  saveButton.disabled=['history','blueprint','review'].includes(mode);changed();
  if(authorComments)draftCaret.settle();
}

export async function saveBuffer(send){
  if(state.saving)return null;
  if(!state.scene)throw new Error(t("m_f0f1417db6de"));
  // #105: the scene went to the trash in another window; the text stays on screen for copying, the save is refused.
  if(externalNotice(state)==='gone')throw new Error(t('sync.trashed'));
  // WORKSPACE-TRANSITION: an empty buffer that is loading or failed to load never replaces the stored material.
  if(state.bufferOrigin==='loading')throw new Error(t('workspace.loading_reason'));
  if(state.bufferOrigin==='failed')throw new Error(t('workspace.load_failed'));
  const material=textEditor.snapshot();
  const authoring=state.mode==='draft'&&state.bufferOrigin!=='history'?authorComments:null;
  const authoringFields=authoring?.capture();
  const snapshot={scene:state.scene,mode:state.mode,text:material.source,content_format:material.content_format,source_version_id:material.version_id,authoringFields};
  authoring?.lock(true);
  state.saving=true;saveButton.disabled=true;changed();
  try{
    const result=await send(snapshot);
    if(state.scene?.id===snapshot.scene.id&&state.mode===snapshot.mode){
      state.scene=result.scene||result;
      const current=textEditor.snapshot();
      state.dirty=current.source!==snapshot.text||current.content_format!==snapshot.content_format;
      const savedAcceptedBrief=snapshot.mode==='brief'&&!result.needs_review&&result.version?.id&&
        result.scene?.heads?.brief===result.version.id&&textEditor.identity().version_id===snapshot.source_version_id;
      if(!state.dirty||savedAcceptedBrief)textEditor.markSaved({...material,version_id:result.version?.id,source_ref:result.version});
      renderOrigin(result.version);
      authoring?.saved(result);
      state.dirty=state.dirty||!!authoring?.isDirty();
      uiText(document.querySelector('#save-state'),"textContent",()=>(state.dirty?t("m_5da9339e255c"):t("m_7f00ac2a170a")));
    }
    await refresh();
    return result;
  }finally{
    state.saving=false;authoring?.lock(false);saveButton.disabled=['history','blueprint','review'].includes(state.mode);changed();
  }
}

export async function refresh(options){
  // #105: the external change check waits for a refresh in progress and runs after it (workspace-sync-settle).
  state.refreshing=(state.refreshing||0)+1;
  try{await loadView(options)}
  finally{state.refreshing--;document.dispatchEvent(new CustomEvent('workspace-sync-settle'))}
}
document.addEventListener('scene-selected',()=>{positionRestored=true},{once:true});
async function loadView(options){
  state.view=await api('/api/stories/'+state.storyId,options?.fresh===true?{fresh:true}:undefined);
  // The loaded buffer keeps its own revision until text and revision are explicitly reloaded together, or until the
  // scene moved on in a material the buffer does not rest on (UI-002-S04).
  const latest=state.view.scenes.find(s=>s.id===state.scene?.id);
  if(adoptsScene(state,latest,ghostOpen())){
    state.scene=latest;
    // The notice of an earlier refresh (a rewrite from memory was open then) no longer holds.
    const status=document.querySelector('#save-state');
    if(!state.dirty&&status.textContent===t("m_51e65512078d"))markSaveState(latest,state.mode);
  }
  if(state.scene)uiText(document.querySelector('#scene-title'),"textContent",()=>(displaySceneTitle(state.scene.title)));
  if(latest&&latest.revision!==state.scene.revision&&!state.dirty)uiText(document.querySelector('#save-state'),"textContent",()=>(t("m_51e65512078d")));
  const list=document.querySelector('#scene-list');list.replaceChildren();
  uiText(document.querySelector('#scene-count'),"textContent",()=>(state.view.scenes.length));
  const picker=document.querySelector('#scene-select-mobile');
  // BOOK-STRUCTURE-S06: a structured book groups scenes under part and arc headings; numbering stays continuous.
  const rows=groupScenes(state.view.book_structure,state.view.scenes,(key,n)=>msg(key,{p0:n}));  // R24-LOCALE-S02: live names of untitled parts and arcs
  if(picker){picker.replaceChildren();let group=picker;for(const row of rows){if(row.type==='part'){group=document.createElement('optgroup');uiAttr(group,'label',()=>row.title);picker.append(group);continue}if(row.type!=='scene')continue;const scene=row.scene;const option=document.createElement('option');option.value=scene.id;uiText(option,"textContent",()=>((scene.position+1)+'. '+displaySceneTitle(scene.title)));group.append(option)}picker.value=state.scene?.id||'';picker.onchange=()=>{const scene=state.view.scenes.find(s=>s.id===picker.value);if(scene)void chooseScene(scene).catch(error=>notice(error.message,'error'))}}
  for(const row of rows){
    if(row.type!=='scene'){const heading=document.createElement('div');heading.className='scene-group scene-group-'+row.type;heading.setAttribute('role','heading');heading.setAttribute('aria-level',row.type==='part'?'3':'4');uiText(heading,'textContent',()=>row.title);list.append(heading);continue}
    const scene=row.scene;
    const button=document.createElement('button');button.className='scene-item'+(state.scene?.id===scene.id?' active':'');uiText(button,"textContent",()=>((scene.position+1)+'. '+displaySceneTitle(scene.title)));
    button.setAttribute('aria-current',state.scene?.id===scene.id?'true':'false');
    const small=document.createElement('small');uiText(small,"textContent",()=>[sceneStatus(scene,state.view.material_status).label,...sceneMarks(row).map(key=>t(key))].join(' · '));button.append(small);button.onclick=()=>chooseScene(scene,{opener:button}).catch(error=>notice(error.message,'error'));list.append(button);
  }
  // WORKSPACE-TRANSITION: the page opens the scene and material it remembers in one transition, never the plan first.
  // Only the first open restores the material; a later fallback (the open scene went to the trash) opens the plan.
  // The first open counts once its scene is set: until then a second refresh (a finished run) joins it (#592).
  if(!state.scene&&state.view.scenes.length){const position=resolveWorkspacePosition(state.view.scenes,initialWorkspacePosition);const material=positionRestored?'plan':position.material;await selectScene(position.scene,{material,by:positionRestored?null:{opener:null}})}
  renderImportJournal(document.querySelector('#import-journal')||document.querySelector('#context-content'),state.view.source_files||[],state.view.active_sources||{});
  const importer=document.querySelector('.importer');if(importer&&!importer.dataset.userOpened)importer.open=!(state.view.source_files?.length||state.view.sources?.length)&&state.view.scenes.length===0;
  document.dispatchEvent(new CustomEvent('story-refreshed'));
}

// WORKSPACE-TRANSITION: one unsaved-text question, then one transition to the scene and material. Programmatic
// callers open the plan; resolves true once the material is in the editor.
export async function selectScene(scene,{material='plan',by=null}={}){
  if(state.saving){notice(msg("m_cbac60d6d919"));return false}
  const captured=captureState(state);
  if(!await confirmUnsaved(state,confirmDialog,t("m_98091834913e"),{refuse:()=>refusalReason(state,captured,{unsaved:'agreed'}),notice}))return false;
  if(state.scene)countChoice(state);
  discardCoreDraft(state);
  uiText(document.querySelector('#scene-title'),"textContent",()=>(displaySceneTitle(scene.title)));
  const picker=document.querySelector('#scene-select-mobile');if(picker)picker.value=scene.id;
  // Before the transition announces scene-selected: listeners place row actions next to the active row (#104).
  for(const button of document.querySelectorAll('.scene-item')){const active=button.textContent.startsWith((scene.position+1)+'.');button.classList.toggle('active',active);button.setAttribute('aria-current',active?'true':'false')}
  return openMaterial(scene,material,by);
}
// The author's own choice in the scene list: the same tab when the scene has it, else the furthest filled one.
// A history buffer holds the material its version kind maps to (viewVersion), so state.mode names it there too.
export function chooseScene(scene,by=null){
  return selectScene(scene,{material:sceneSwitchMaterial(state.scene?state.mode:null,scene),by});
}

textEditor.onInput(()=>{state.dirty=textEditor.isDirty()||!!authorComments?.isDirty();state.bufferEpoch++;uiText(document.querySelector('#save-state'),"textContent",()=>(state.dirty?t("m_ee929a68273c"):t("m_4fc1598084c2")));changed()});
globalThis.addEventListener?.('beforeunload',event=>{if(state.dirty||state.saving||state.coreReview?.dirty()){event.preventDefault();event.returnValue=''}});
// #571: the page gives the editor read-only; it takes text only from here on, where the text is known to be unsaved.
textEditor.readOnly(false);

export async function saveCurrentMaterial(){
  if(state.bufferOrigin==='history'||['history','blueprint','review'].includes(state.mode))throw new Error(t("m_b51f0fcfbfe2"));
  if(state.mode!=='plan')return invokeWorkspaceCommand('save-material');
  return saveBuffer(snapshot=>api('/api/scenes/'+snapshot.scene.id,json('PATCH',{story_id:state.storyId,expected_revision:snapshot.scene.revision,beats:snapshot.text})));
}
registerWorkspaceCommand('save',saveCurrentMaterial);
saveButton.onclick=async()=>{
  if(state.saving)return;
  try{
    if(state.mode!=='plan'){document.dispatchEvent(new CustomEvent('save-prose'));return}
    const saved=await saveBuffer(snapshot=>api('/api/scenes/'+snapshot.scene.id,json('PATCH',{story_id:state.storyId,expected_revision:snapshot.scene.revision,beats:snapshot.text})));
    if(saved)notice(msg("m_2833156c05b9"));
  }catch(error){notice(error.message,'error')}
};

let importBusy=false;
document.querySelector('#import-sources').onsubmit=async event=>{
  event.preventDefault();if(importBusy)return;
  const formElement=event.target,host=document.querySelector('#import-results');
  const charactersHref=()=>document.querySelector('#workspace-characters')?.href||`/stories/${encodeURIComponent(state.storyId)}/characters`;
  let previous=[],sent=false;
  try{
    if(state.dirty||state.saving)throw new Error(t("m_a4c2e86ecc1a"));
    const form=new FormData(formElement);for(const[key,value]of[...form])if(!value.size)form.delete(key);
    importBusy=true;formElement.setAttribute('aria-busy','true');
    previous=[...formElement.elements].map(e=>[e,e.disabled]);previous.forEach(([e])=>e.disabled=true);
    const importer=formElement.closest('details');importer.dataset.userOpened='true';importer.open=true;
    showImportPending(host);
    sent=true;
    const result=await api('/api/stories/'+state.storyId+'/sources',{method:'POST',body:form});
    if(!Array.isArray(result.files))throw new Error(t('imports.unknown'));
    renderImportResults(host,result,{charactersHref:charactersHref()});
    for(const file of result.files||[])if(file.status==='imported'){
      const input=formElement.elements[{source_plan:'plan',source_characters:'characters',source_locations:'locations'}[file.kind]];if(input)input.value='';
    }
    await offerImportInvalidation(state.storyId,result.files);  // before the refresh, so «Так» shows on the scene list
    try{await refresh();}catch{showImportRefreshWarning(host,refresh);}
  }catch(error){
    const uncertain=sent&&!Array.isArray(error.data?.files)&&(!error.status||error.status>=500);
    if(uncertain)for(const name of ['plan','characters','locations'])formElement.elements[name].value='';
    renderImportResults(host,error.data||{},{failed:true,uncertain,onRefresh:refresh,error,charactersHref:charactersHref()});
    notice(error.message,'error');
  }finally{
    previous.forEach(([e,disabled])=>e.disabled=disabled);importBusy=false;formElement.setAttribute('aria-busy','false');importAvailability();
  }
};
document.querySelector('#add-scene').onclick=async()=>{const title=await promptDialog(t("m_dd7bf0189af8"));if(!title)return;try{const index=state.view?.scenes.findIndex(scene=>scene.id===state.scene?.id)??-1;/* SCENE-RENUMBER: a new scene goes right after the open one; without one, to the end. */await api('/api/stories/'+state.storyId+'/scenes',json('POST',index<0?{title}:{title,position:index+1}));await refresh()}catch(error){notice(error.message,'error')}};
// WORKSPACE-TRANSITION: a load or a failure of the removed scene goes with it, so its late answer is not the current one.
export function clearSceneBuffer(){state.scene=null;state.loading=null;state.loadFailed=null;state.bufferOrigin='current';state.dirty=false;state.externalChange=false;state.bufferEpoch++;textEditor.write('');renderOrigin(null);textEditor.placeholder(live(()=>placeholders.plan));document.querySelector('#mode-tabs').replaceChildren();document.querySelector('#version-panel').replaceChildren();document.querySelector('#scene-settings')?.remove?.();uiText(document.querySelector('#scene-title'),"textContent",()=>(t("m_f0f1417db6de")));uiText(document.querySelector('#save-state'),"textContent",()=>(''));saveButton.disabled=true;document.dispatchEvent(new CustomEvent('scene-selected'));changed()}
installSceneTrash(state,refresh,clearSceneBuffer);
refresh().catch(error=>notice(error.message,'error'));

const importForm=document.querySelector('#import-sources'),importButton=importForm.querySelector?.('button');
function importAvailability(){if(importButton){importButton.disabled=!(importForm.elements?.plan?.files?.length||importForm.elements?.characters?.files?.length||importForm.elements?.locations?.files?.length)||state.saving||state.dirty||importBusy;uiText(importButton,"title",()=>(importButton.disabled?t("m_4b050af78972"):''))}}
document.querySelector('.importer > summary')?.addEventListener('click',()=>{document.querySelector('.importer').dataset.userOpened='true'});
importForm.addEventListener('change',importAvailability);document.addEventListener('editor-state-changed',importAvailability);importAvailability();
