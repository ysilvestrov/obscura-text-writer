import {externalOriginLabel} from './external-origin.js';
import {confirmDialog} from './dialogs.js';
import {live,t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic,formatDate} from './i18n.js';
import {isStoreEdition} from './app-info.js';
import {acceptanceReason,openAcceptance,closeAcceptancePreview} from './acceptance.js';
import {api,json,notice} from './api.js';
import {state,textEditor,refresh,saveBuffer,loadBuffer} from './editor.js';
import {renderLanguageWarnings} from './copyedits.js';
import {installMemoryTable} from './memory-table.js';
import {installBriefEditor} from './brief-editor.js';
import {briefForSave} from './brief-form.js';
import {confirmUnsaved,discardCoreDraft} from './core-review.js';
import {captureState,choseOther,countChoice,newEdits,refusalReason} from './action-refusal.js';
import {registerWorkspaceCommand} from './workspace-commands.js';
import {loadBriefMaterial} from './brief-material.js';
import {openMaterial,materialLabels,fetchMaterial,labelMaterial,markSaveState} from './workspace-transition.js';
import {activateStageTab,revealStageTab,setStageTabStops} from './workspace-tabs.js';
import {ghostStatsText} from './ghost-session.js';
import {newerScene,ghostOpen,cleanBuffer,externalNotice,sameMaterial} from './scene-sync.js';
import {liveScene} from './workspace-status.js';
import {setMaterialLabel} from './material-label.js';
import {materialLoadReason} from './run-readiness.js';
const memoryTable=installMemoryTable({state,api,json,notice,refresh,loadBuffer});
const briefEditor=installBriefEditor({state,textEditor});
const editor=document.querySelector('#editor');
const labels=materialLabels;
let versions=[],updateHistoryControls=()=>{};
// STORE-FOOTER-S02: every refresh of the book draws the history again; the version the author picked stays picked.
let picked=null,drawing=0;
const storeEdition=isStoreEdition();
// STORE-FOOTER: Store history lists only text versions; restoring makes a new author version of the same material.
const textKinds=['draft','edited','manual'],materialOf=ref=>ref.kind==='draft'?'draft':'prose';
// SCENE-OUTLINE-S08: an outline version carries the badge; «Це вже мій текст» is offered on the outline draft head only.
const outlineMark=ref=>ref.draft_form==='outline'?' · '+t('outline.badge'):'';
const unmarkable=ref=>ref?.draft_form==='outline'&&ref.id===liveScene(state.scene,state.view?.scenes)?.heads?.draft;
// UI-APP-DIALOGS-S02: an answer opens its material only where the author still is: they have chosen no other scene, tab or
// version since. Checked again after every wait.
const stillHere=(sceneId,captured)=>state.scene?.id===sceneId&&!choseOther(state,captured);
const activeRun=()=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>['queued','running','pause_requested','cancellation_requested'].includes(run?.state));
document.addEventListener('editor-state-changed',()=>updateHistoryControls());
for(const event of ['workspace-run-state','workspace-run-pending'])document.addEventListener(event,()=>updateHistoryControls());
function updateTabs(){
  const buttons=[...document.querySelectorAll('#mode-tabs button')];
  for(const button of buttons){
    const active=button.dataset.mode===state.mode&&state.bufferOrigin!=='history';
    button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));activateStageTab(button,active);
  }
  setStageTabStops(buttons,state.mode);
  // WORKSPACE-TRANSITION: the focus on the tab list follows the chosen tab as soon as its load starts, so the next arrow
  // key goes on from it and not from the tab of the previous material.
  const chosen=buttons.find(button=>button.getAttribute?.('aria-selected')==='true');
  if(chosen&&chosen!==document.activeElement&&buttons.includes(document.activeElement))chosen.focus();
}
document.addEventListener('editor-state-changed',updateTabs);
globalThis.addEventListener?.('resize',()=>{const active=document.querySelector('#mode-tabs [aria-selected="true"]');if(active)revealStageTab(active)});
// UI-APP-DIALOGS-S02: an action refused after the author's intent says why.
const refuse=reason=>notice(msg(reason),'warning');
// `chosen`: the author picked the tab; a programmatic show is no choice that would silence an earlier action.
// `by`: {opener} when the choice also asks for the caret in the draft (WORKSPACE-TRANSITION-S06).
async function show(mode,onlyIfChanged=false,chosen=false,by=null){
  if(state.saving)throw new Error(t("m_cbac60d6d919"));
  const before=captureState(state),asked=state.dirty||!!state.coreReview?.dirty();
  if(!await confirmUnsaved(state,confirmDialog,t("m_768dad0572f4"),{refuse:()=>refusalReason(state,before,{unsaved:'agreed'}),notice}))return;
  if(chosen)countChoice(state);
  // WORKSPACE-TRANSITION: a reload of the material already in a current buffer (story-refreshed, UI-002-S02) stays
  // quiet: no «Завантаження…», and typing during the read wins. Any other choice goes through the transition, which
  // loads the material and sets the label and the save state on success.
  if(mode!==state.mode||state.bufferOrigin!=='current'){discardCoreDraft(state);return void await openMaterial(state.scene,mode,by)}
  // #105: the brief loader may already have put a newer scene into the buffer than the loaded view holds.
  let scene=newerScene(state.view.scenes.find(s=>s.id===state.scene.id),state.scene);
  const captured=captureState(state);
  const material=await fetchMaterial(api,loadBriefMaterial,scene,mode);scene=material.scene;
  if(state.bufferEpoch!==captured.epoch||newEdits(state,captured)){
    // Silent unless the author agreed to discard edits for this reload and has chosen nothing else since.
    if(asked&&!choseOther(state,captured))refuse(refusalReason(state,captured,{unsaved:'agreed'}));
    return;
  }
  if(onlyIfChanged&&textEditor.identity().version_id===(material.ref?.id??null))return;
  discardCoreDraft(state);
  loadBuffer(scene,mode,material.text,'current',material.ref);
  labelMaterial(mode);markSaveState(scene,mode);
}
registerWorkspaceCommand('show',show);
document.querySelector('#mode-tabs').addEventListener('keydown',async event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  const buttons=[...document.querySelectorAll('#mode-tabs button')],index=buttons.indexOf(event.target);
  if(index<0)return;event.preventDefault();
  const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
  // The author may have gone to another field while the material loaded: the tab takes the focus only from the tabs.
  const onTabs=()=>{const node=document.activeElement;return !node||node===document.body||!!node.closest?.('#mode-tabs')};
  try{await show(buttons[next].dataset.mode,false,true);if(state.mode===buttons[next].dataset.mode&&onTabs())document.querySelector(`#mode-tabs [data-mode="${state.mode}"]`)?.focus?.()}
  catch(error){notice(error.message,'error')}
});
registerWorkspaceCommand('save-material',async()=>{
  if(externalNotice(state)==='gone')throw new Error(t('sync.trashed'));
  if(memoryTable.active()){await memoryTable.save();if(state.dirty)throw new Error(t("m_e4eb188e3a6b"));return;}
  if(!['draft','prose','memory','brief'].includes(state.mode))throw new Error(t("m_9910fb588c99"));
  if(state.mode==='brief')briefEditor.beforeSave();
  return saveBuffer(snapshot=>api(`/api/scenes/${snapshot.scene.id}/${snapshot.mode}`,json('POST',{text:snapshot.mode==='brief'?briefForSave(snapshot.text):snapshot.text,expected_revision:snapshot.scene.revision,...(snapshot.mode==='brief'?{source_brief_id:snapshot.source_version_id||null}:{}),...(['draft','prose'].includes(snapshot.mode)&&snapshot.content_format==='markdown'?{content_format:snapshot.content_format}:{}),...(snapshot.authoringFields||{})})));
});
async function render(){
  const turn=++drawing;
  if(!state.scene)return;
  closeAcceptancePreview();
  const tabs=document.querySelector('#mode-tabs');tabs.replaceChildren();
  for(const [mode,label] of labelEntries(labels)){const button=document.createElement('button');button.className='secondary';button.dataset.mode=mode;button.dataset.label=label;uiText(button,"textContent",()=>(label));button.setAttribute('role','tab');button.onclick=()=>show(mode,false,true,{opener:button}).catch(e=>notice(e.message,'error'));tabs.append(button)}
  updateTabs();
  const store=await storeEdition;
  const sceneId=state.scene.id,data=await api('/api/scenes/'+sceneId+'/versions');
  if(turn!==drawing)return;  // a newer drawing is on its way, maybe of another scene
  versions=data.versions;
  state.workspaceMaterials=Object.fromEntries(['plan','brief','draft','prose','memory'].map(kind=>[kind,versions.find(v=>v.id===liveScene(state.scene,state.view?.scenes).heads[kind])]));
  document.dispatchEvent(new CustomEvent('workspace-statistics'));
  const panel=document.querySelector('#version-panel');panel.replaceChildren();
  const title=document.createElement('h3');uiText(title,"textContent",()=>(t("m_ffb1638b3e7d")));panel.append(title);
  const list=document.createElement('select');list.id='history-version';uiAttr(list,'aria-label',()=>(t("m_f96dd4fff344")));
  const autoMark=ref=>data.auto_accepted?.includes(ref.id)?' · '+t('draft_chain.ui.auto_accepted'):'';  // DRAFT-CHAIN
  for(const ref of [...versions].reverse()){if(store&&!textKinds.includes(ref.kind))continue;const opt=document.createElement('option');opt.value=ref.id;if(store){uiText(opt,'textContent',()=>`${t('history.kind.'+ref.kind)}${outlineMark(ref)} · ${formatDate(ref.created_at)}${ref.stale?t("m_e9ed25b34a92"):''}${autoMark(ref)}`);list.append(opt);continue}uiText(opt,"textContent",()=>(`${ref.kind}${outlineMark(ref)} · ${ref.created_at.slice(0,19)}${ref.stale?t("m_e9ed25b34a92"):''}${data.acceptances?.some(a=>a.version_id===ref.id)?t("m_96a5e12eeb4f"):''}${externalOriginLabel(ref)?' · '+externalOriginLabel(ref):''}${autoMark(ref)}`));list.append(opt)}
  if(picked?.sceneId===sceneId&&[...list.options].some(option=>option.value===picked.id))list.value=picked.id;
  const ghostStats=document.createElement('p');ghostStats.className='muted history-ghost-stats';
  panel.append(list,ghostStats);
  const historyActions=[];
  function updateHistory(){const ref=versions.find(v=>v.id===list.value);ghostStats.hidden=!ref?.ghost_rewrite;uiText(ghostStats,'textContent',()=>ghostStatsText(ref?.ghost_rewrite,t));for(const [b,kind]of historyActions){if(kind==='unmark')b.hidden=!unmarkable(ref);/* WORKSPACE-TRANSITION §4: history waits while the material loads */let reason=materialLoadReason(state)||(kind==='unmark'?(state.saving?t("m_1322882bbef7"):state.dirty?t("m_185b792f5bf8"):activeRun()?t("m_9fafcde1c64a"):''):kind==='review-acceptance'?acceptanceReason(state,ref):!ref?t("m_718d25e12548"):state.saving?t("m_1322882bbef7"):kind==='select'&&(ref.stale||!ref.complete||!['edited','manual'].includes(ref.kind))?t("m_63721412ce4c"):kind==='accept'&&(ref.stale||!ref.complete||ref.kind!=='brief')?t("m_90486d14b4ce"):kind==='accept-draft'&&(ref.stale||!ref.complete||ref.kind!=='draft')?t("m_38422659d255"):kind==='language'&&(!['draft','edited','manual'].includes(ref.kind)||state.dirty)?t("m_a2fd74d27993"):kind==='compare'&&!state.scene?.heads.draft?t("m_446a5894c84d"):kind==='compare-current'&&!state.scene?.heads[materialOf(ref)]?t('history.no_head'):kind==='restore'&&state.dirty?t("m_185b792f5bf8"):kind==='restore'&&activeRun()?t("m_9fafcde1c64a"):kind==='restore'&&!ref.complete?t("m_718d25e12548"):kind==='restore'&&state.scene?.heads[materialOf(ref)]===ref.id?t('history.is_current'):(['select','accept','accept-draft'].includes(kind)&&state.dirty)?t("m_185b792f5bf8"):'');b.disabled=!!reason;uiText(b,"title",()=>(diagnostic(reason)))}}
  list.onchange=()=>{picked={sceneId,id:list.value};updateHistory()};updateHistoryControls=updateHistory;
  function action(label,handler,kind='view'){const b=document.createElement('button');b.className='secondary';uiText(b,"textContent",()=>(label));b.onclick=()=>handler().catch(e=>notice(e.message,'error'));historyActions.push([b,kind]);panel.append(b)}
  const viewVersion=async()=>{
    if(state.saving)throw new Error(t("m_1322882bbef7"));
    const before=captureState(state);
    if(!await confirmUnsaved(state,confirmDialog,t("m_1ab822828660"),{refuse:()=>refusalReason(state,before,{unsaved:'agreed'}),notice}))return;
    countChoice(state);
    const captured=captureState(state),v=await api('/api/versions/'+list.value);
    // The author has picked another version, tab or scene since: the late answer is dropped in silence.
    if(choseOther(state,captured))return;
    const reason=refusalReason(state,captured,{unsaved:'agreed'});if(reason)return refuse(reason);
    const mode=v.version.kind==='memory'?'memory':v.version.kind==='brief'?'brief':v.version.kind==='scene_plan'?'plan':v.version.kind==='draft'?'draft':['edited','manual'].includes(v.version.kind)?'prose':'history';
    discardCoreDraft(state);loadBuffer(state.scene,mode,v.text,'history',v.version);setMaterialLabel(()=>t("m_19f94fbf1144")+v.version.kind);
  };
  action(live(()=>(t("m_08ba5037418f"))),viewVersion);
  action(live(()=>t('outline.unmark')),async()=>{
    const ref=versions.find(v=>v.id===list.value),sceneId=state.scene.id,epoch=state.bufferEpoch,captured=captureState(state);
    if(!unmarkable(ref))throw new Error(t("m_718d25e12548"));
    if(!await confirmDialog(t('outline.unmark_confirm')))return;
    // SCENE-OUTLINE-S08: a newer draft may already be the head while its text still loads into the editor.
    const reason=refusalReason(state,captured,{fields:['sceneId','epoch'],running:activeRun(),changed:!unmarkable(ref)});if(reason)return refuse(reason);
    const result=await api(`/api/scenes/${sceneId}/draft/unmark-outline`,json('POST',{version_id:ref.id,expected_revision:liveScene(state.scene,state.view?.scenes).revision}));
    const same=state.scene?.id===sceneId&&state.bufferEpoch===epoch&&!state.dirty;
    if(same)state.scene=result.scene;await refresh();if(same&&stillHere(sceneId,captured)&&state.mode==='draft')await show('draft');
  },'unmark');
  if(store){
    action(live(()=>t('history.compare_current')),async()=>{const ref=versions.find(v=>v.id===list.value),head=ref&&state.scene.heads[materialOf(ref)];if(!head)throw new Error(t('history.no_head'));const sceneId=state.scene.id,captured=captureState(state),pair=await api(`/api/versions/compare?left=${head}&right=${ref.id}`);if(!stillHere(sceneId,captured))return;panel.querySelector('.comparison')?.remove();const container=document.createElement('div');container.className='comparison';for(const text of [pair.left,pair.right,pair.diff]){const pre=document.createElement('pre');uiText(pre,"textContent",()=>(text));container.append(pre)}panel.append(container)},'compare-current');
    action(live(()=>t('history.restore')),async()=>{
      const ref=versions.find(v=>v.id===list.value);if(!ref)throw new Error(t("m_718d25e12548"));
      const material=materialOf(ref),sceneId=state.scene.id,epoch=state.bufferEpoch,captured=captureState(state);
      const refusal=()=>refusalReason(state,captured,{fields:['sceneId','epoch'],running:activeRun()});
      if(!await confirmDialog(t('history.restore_confirm')))return;
      let reason=refusal();if(reason)return refuse(reason);
      const v=await api('/api/versions/'+ref.id);
      // The author may switch scenes or start typing while the version loads: send nothing then, and say so.
      reason=refusal();if(reason)return refuse(reason);
      const before=state.scene.heads[material];
      const result=await api(`/api/scenes/${sceneId}/${material}`,json('POST',{text:v.text,expected_revision:state.scene.revision,content_format:v.version.content_format||'plain',...(material==='draft'?{restored_from_version_id:ref.id}:{})}));
      if(result.version.id===before){notice(t('history.already_same'));return}
      const same=state.scene?.id===sceneId&&state.bufferEpoch===epoch&&!state.dirty;
      if(same)state.scene=result.scene;await refresh();if(same&&stillHere(sceneId,captured))await show(material);notice(t('history.restored'));
    },'restore');
    updateHistory();return;
  }
  const languageResult=document.createElement('section');languageResult.className='language-warnings';
  action(live(()=>(t("m_1ccbf3066eb3"))),async()=>{const ref=versions.find(v=>v.id===list.value);if(!ref||!['draft','edited','manual'].includes(ref.kind))throw new Error(t("m_83a9f717472d"));const id=ref.id;const result=await api(`/api/versions/${id}/language-warnings`);if(list.value!==id||!panel.contains(languageResult))return;renderLanguageWarnings(languageResult,result)},'language');
  panel.append(languageResult);
  // #575: the answer belongs to the scene it was asked for. Set over another scene's buffer, it would make the next save
  // write that text into this scene.
  const applyVersion=async(path,material)=>{
    const sceneId=state.scene.id,captured=captureState(state);
    const saved=await api(`/api/scenes/${sceneId}/${path}`,json('POST',{version_id:list.value,expected_revision:state.scene.revision}));
    if(state.scene?.id===sceneId)state.scene=saved;
    await refresh();if(stillHere(sceneId,captured))await show(material);
  };
  action(live(()=>(t("m_72466c583aa4"))),()=>applyVersion('select-version','prose'),'select');
  action(live(()=>(t("m_26986720d655"))),()=>applyVersion('accept-brief','brief'),'accept');
  action(live(()=>(t("m_7d977f912681"))),async()=>{await applyVersion('accept-draft','draft');notice(msg("m_ad04877c6fbd"))},'accept-draft');
  action(live(()=>(t("m_afa512a5ae9c"))),async()=>{
    const ref=versions.find(v=>v.id===list.value);
    await openAcceptance({state,ref,api,json,panel,notice,onAccepted:async(result,captured)=>{
      const chosen=captureState(state);
      if(state.scene?.id===captured.sceneId&&!state.dirty&&!state.saving&&state.bufferEpoch===captured.epoch){state.scene=result.scene;await refresh();if(stillHere(captured.sceneId,chosen))await show(ref.kind==='draft'?'draft':'prose')}
      else await refresh();
    }});
  },'review-acceptance');
  action(live(()=>(t("m_906d72c0ae4f"))),async()=>{if(!state.scene.heads.draft)throw new Error(t("m_446a5894c84d"));const sceneId=state.scene.id,captured=captureState(state),pair=await api(`/api/versions/compare?left=${state.scene.heads.draft}&right=${list.value}`);if(!stillHere(sceneId,captured))return;const container=document.createElement('div');container.className='comparison';for(const text of [pair.left,pair.right,pair.diff]){const pre=document.createElement('pre');uiText(pre,"textContent",()=>(text));container.append(pre)}panel.append(container)},'compare');
  updateHistory();
}
document.addEventListener('scene-selected',()=>render().catch(e=>notice(e.message,'error')));
document.addEventListener('story-refreshed',async()=>{
  try{
    const latest=state.view.scenes.find(s=>s.id===state.scene?.id);
    // An open rewrite from memory works over the loaded draft; replacing it underneath would break that session.
    // WORKSPACE-TRANSITION: only a current buffer is reloaded here; a loading one gets its material from the transition,
    // and a failed one waits for «Спробувати ще» (cleanBuffer is false for both).
    const clean=cleanBuffer(state,ghostOpen());
    if(state.mode==='brief'&&clean)await show('brief',true);
    else if(['draft','prose','memory'].includes(state.mode)&&clean&&latest?.heads[state.mode]&&latest.heads[state.mode]!==state.scene?.heads[state.mode])await show(state.mode);
    else if(state.mode==='plan'&&clean&&latest&&!sameMaterial(state.scene,latest,'plan'))await show('plan');
    // #105: after a change made elsewhere a clean buffer is reloaded in every material, even when only another material moved.
    if(state.externalChange&&cleanBuffer(state,ghostOpen())&&['plan','brief','draft','review','prose','memory'].includes(state.mode)&&latest&&latest.revision!==state.scene?.revision)await show(state.mode);
    await render();
  }catch(e){notice(e.message,'error')}
});
document.addEventListener('save-prose',async()=>{try{
  if(externalNotice(state)==='gone')throw new Error(t('sync.trashed'));
  if(memoryTable.active()){await memoryTable.save();return;}
  if(!['draft','prose','memory','brief'].includes(state.mode))throw new Error(t("m_f89ef6f89e8a"));
  if(state.mode==='brief')briefEditor.beforeSave();
  const result=await saveBuffer(snapshot=>api(`/api/scenes/${snapshot.scene.id}/${snapshot.mode==='prose'?'prose':snapshot.mode}`,json('POST',{text:snapshot.mode==='brief'?briefForSave(snapshot.text):snapshot.text,expected_revision:snapshot.scene.revision,...(snapshot.mode==='brief'?{source_brief_id:snapshot.source_version_id||null}:{}),...(['draft','prose'].includes(snapshot.mode)&&snapshot.content_format==='markdown'?{content_format:snapshot.content_format}:{}),...(snapshot.authoringFields||{})})));
  if(result)notice(result.needs_review?t("m_bb5c7d2fc991"):t("m_47d7dedd8913"));
}catch(e){notice(e.message,'error')}});
