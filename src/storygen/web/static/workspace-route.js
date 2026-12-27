import {workspaceModelTexts} from './amounts.js';
import {sceneStatus,liveScene} from './workspace-status.js';
import {sceneOriginLabel} from './external-origin.js';
import {confirmDialog} from './dialogs.js';
import {t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic} from './i18n.js';
import {state,textEditor,selectScene,refresh,planNumbering} from './editor.js';
import {api,json,notice} from './api.js';
import {invokeWorkspaceCommand} from './workspace-commands.js';
import {performPrimary,primaryAction,authorMode,rewriteToAccept} from './workspace-state.js';
import {sendsText} from './memory-sends.js';
import {compactBudgetText} from './workspace-links.js';
import {editorLoopOperation,chatStepReason,materialLoadReason} from './run-readiness.js';
import {installRunJump} from './run-jump.js';
import {installWorkspaceFocus} from './workspace-focus.js';
import {installDraftVariantMenu,outlineHead} from './draft-variant.js';
import {installStylistModeMenu} from './stylist-mode.js';

const primary=document.querySelector('#workspace-primary'),primaryIcon=primary.querySelector('.primary-icon'),primaryShort=primary.querySelector('.primary-short'),hint=document.querySelector('#workspace-hint'),hintInfo=document.querySelector('#workspace-hint-info');
const primaryWrap=document.createElement('span');primaryWrap.className='workspace-primary-wrap';
primary.before(primaryWrap);primaryWrap.append(primary);
const telemetry=document.createElement('small');telemetry.id='workspace-telemetry';
telemetry.tabIndex=0;
const detailsCard=document.createElement('div');detailsCard.id='workspace-telemetry-details';detailsCard.className='workspace-telemetry-details';detailsCard.setAttribute('role','tooltip');
primaryWrap.append(telemetry,detailsCard);
// R20-WORKSPACE-S03: the model line hangs from the primary button's right edge and is cut to the panel. Actions after
// the button (draft variant, Stylist mode, run jump) leave less room on its left, so the line gets only the width from
// the panel's left edge to the button's right edge. Sizes of the toolbar's children change whenever one of them shows.
const toolbar=primaryWrap.closest?.('.editor-toolbar');
const fitTelemetry=()=>{const room=primaryWrap.getBoundingClientRect().right-toolbar.getBoundingClientRect().left;telemetry.style.setProperty('--telemetry-room',`${Math.max(0,Math.floor(room))}px`)};
if(toolbar&&typeof ResizeObserver==='function'){const observer=new ResizeObserver(fitTelemetry);observer.observe(toolbar);for(const child of toolbar.children)observer.observe(child)}primary.setAttribute('aria-describedby','workspace-hint workspace-hint-info workspace-telemetry workspace-telemetry-details');
const activeKey=()=>`storygen.primary.active.${state.storyId}`;
function activeId(){try{return sessionStorage.getItem(activeKey())}catch{return null}}
function setActiveId(id){try{if(id)sessionStorage.setItem(activeKey(),id);else sessionStorage.removeItem(activeKey())}catch{}}
const updateRunJump=installRunJump(document,()=>state.workspaceRun?.state);
installWorkspaceFocus(document,textEditor);
const syncDraftVariant=installDraftVariantMenu(document,state);
const syncStylistMode=installStylistModeMenu(document,state,{api,json,notice,refresh});
let busy=false,pending=null,primaryRun=activeId(),primaryController=null,cancelRequested=false;
const activeStates=new Set(['queued','running','pause_requested','cancellation_requested']);
const isActive=()=>activeStates.has(state.workspaceRun?.state)||(state.workspaceRuns||[]).some(run=>activeStates.has(run.state));
function render(){
  const meta=document.querySelector('#workspace-scene-meta');if(meta&&state.scene)uiText(meta,"textContent",()=>(t("m_2424d27e2118",{p0:(state.scene.position+1),p1:(state.view?.scenes.length||'—'),p2:(state.scene.target_words)})));
  const sceneStatusNode=document.querySelector('#workspace-scene-status');if(sceneStatusNode){sceneStatusNode.hidden=!state.scene;if(state.scene)uiText(sceneStatusNode,'textContent',()=>sceneStatus(liveScene(state.scene,state.view?.scenes),state.view?.material_status).label)}
  // R-48 (spec §4.4): next to the status, an imported scene names its manuscript; without a plan, the plan is optional.
  const originNode=document.querySelector('#workspace-scene-origin');if(originNode){const scene=state.scene?liveScene(state.scene,state.view?.scenes):null;originNode.hidden=!sceneOriginLabel(scene);uiText(originNode,'textContent',()=>sceneOriginLabel(scene))}
  const compact=document.querySelector('#workspace-compact-status');if(compact){const labels={get queued(){return t("m_eb3c78969040")},get running(){return t("m_b4232dd37ccb")},get needs_review(){return t("m_66d1a05343f7")},get completed(){return t("m_016bc923f7ff")},get failed(){return t("m_57467fc4b91f")},get paused(){return t("m_03498e395a43")},get cancelled(){return t("m_84b388351ede")},get alternative(){return t("m_e6d278323734")},get interrupted(){return t("m_54e9f1dc0cc0")}};uiText(compact,"textContent",()=>((labels[state.workspaceRun?.state]||t("m_a6150ea8a568"))+' · '+(compactBudgetText(state.workspaceBudgetData||document.querySelector('.budget-panel')?.budgetData))));}
  const activeRun=activeStates.has(state.workspaceRun?.state)?state.workspaceRun:(state.workspaceRuns||[]).find(run=>activeStates.has(run.state));
  const review=state.mode==='review';
  // WORKSPACE-TRANSITION: while the material loads or failed to load, the empty editor with its «Завантаження…» or
  // failure shows instead of the material's panels and actions; what depends on the tab alone is drawn at once.
  const materialPending=!!state.loading||!!state.loadFailed;
  textEditor.visible(!review&&(materialPending||!state.memoryTableActive&&!state.briefFormActive));
  const panel=document.querySelector('#copyedit-panel');panel.hidden=!review;
  const details=panel.querySelector('details');if(review&&details)details.open=true;
  const action=primaryAction(state);
  let reason=!state.scene?t("m_f0f1417db6de"):materialLoadReason(state,'primary')||(state.saving?t("m_51204171ac66"):busy?t("m_4f6a901d08c4"):isActive()?t("m_9fafcde1c64a"):state.characterDirty?t("m_c2fa0cfd122f"):state.bufferOrigin==='history'?t("m_33cea90c8873"):'');
  if(state.pendingBrief)reason=reason||t('brief.accept_first');
  const proposal=action.accepts?rewriteToAccept(state):null;
  if(proposal&&!proposal.ready)reason=reason||proposal.reason;
  if(review)reason=reason||(state.reviewAvailability?.ready?'':state.reviewAvailability?.reason||t("m_0dcb6302f894"));
  if(state.mode==='memory')reason=reason||(!state.scene?.heads.memory?t("m_4c7c76c265f9"):state.workspaceMaterials?.memory?.stale?t("m_a304be958559"):'');
  const operation=state.workspaceReadiness?.operations[action.stage||action.mode];
  const modelAction=['plan','brief','draft','prose'].includes(state.mode)&&!!action.mode;
  // WRITING-MODE-S11: outside «obscura» the model line shows only a model it can name: no «unknown» for a step the chat
  // does, for another refusal without roles, or while the readiness loads. A book with the role set keeps the line.
  const chatStep=modelAction?chatStepReason(state,operation):'';
  const nonObscura=!!state.view?.story&&state.view.story.writing_mode!=='obscura';
  let quiet=false;
  if(modelAction){
    let info=operation;
    if(info&&action.mode==='edit_loop')info=editorLoopOperation(info);
    const roles=Object.entries(info?.roles||{}),warnings=[...new Set([...(operation?.warnings||[]),operation?.warning].filter(value=>value&&!['Джерело: чернетка.','Джерело: поточна проза.'].includes(value)))];
    const models=roles.map(([role,value])=>`${role}: ${value.provider} / ${value.model}`).join(', ');
    const summary=roles.map(([,value])=>`${value.provider} / ${value.model}`).join(', ');
    quiet=nonObscura&&!summary;
    // R24-LOCALE-S02: a language switch redraws the hidden card too, so it keeps the material it was drawn for.
    const mode=state.mode;
    const cardTexts=()=>workspaceModelTexts(summary,info?.calls,t(({plan:'m_3146141c9367',brief:'m_5a2ec5eaf0a1',draft:'m_e9d875d4120b',prose:'m_9c685577453c'})[mode]));
    uiText(telemetry,'textContent',()=>summary?cardTexts()[0]+(warnings.length?' ⚠':''):t('workspace.telemetry_unknown'));
    uiText(detailsCard,'textContent',()=>[t('workspace.model',{p0:models||t('workspace.unknown')}),cardTexts()[1],...(warnings.length?[t('workspace.warnings',{p0:warnings.map(diagnostic).join('; ')})]:[]),...(mode==='draft'?[t('workspace.copy_note')]:[]),...(mode==='prose'&&info?.sends&&summary?[sendsText(info.sends,summary)]:[])].join('\n'));
  }
  telemetry.hidden=detailsCard.hidden=!modelAction||quiet;
  if(!reason&&!state.dirty&&action.mode)reason=operation?.ready||operation?.can_confirm?'':chatStep||operation?.reason||t("m_a8900573fc3e");
  const canStop=!!primaryController||!!state.workspacePending||(primaryRun&&activeStates.has(state.workspaceRun?.state)&&state.workspaceRun?.id===primaryRun);
  primary.disabled=canStop?cancelRequested:!!reason;
  // R20-WORKSPACE-ICONS: the button shows an icon and one short word; the full name is its aria-label and the title's first line.
  const iconName=canStop?'x':action.label?action.icon:'';
  primaryIcon.hidden=!iconName;primaryIcon.className=`icon primary-icon${iconName?` icon-${iconName}`:''}`;
  const fullName=()=>canStop?t('toolbar.short.stop'):(primaryAction(state).label||t("m_b31265827ca7"));
  uiText(primaryShort,"textContent",()=>canStop?t('toolbar.short.stop'):(primaryAction(state).label?primaryAction(state).short:t("m_b31265827ca7")));
  uiAttr(primary,'aria-label',fullName);
  primary.classList.toggle('has-unsaved',!canStop&&!!action.label&&!!action.saves);
  // The blocked-action reason stays pinned above the editor; the general consequence note scrolls under the material.
  hint.hidden=!diagnostic(reason);uiText(hint,"textContent",()=>(diagnostic(reason)));
  uiText(hintInfo,"textContent",()=>(action.target&&state.scene?.heads[action.target]?t("m_44df09bb6ff6"):state.mode==='review'?t("m_34c3cc998162"):state.mode==='memory'?t("m_e310e34e8865"):t("m_93abd76dba4c")));
  // WRITING-MODE-S11: the pinned hint stays one short line; how to run the step here goes to the note under the material.
  const chatHint=!!chatStep&&reason===chatStep;
  if(chatHint)uiText(hintInfo,"textContent",()=>t('workspace.chat_step_role'));
  uiText(primary,"title",()=>[fullName(),chatHint?`${t("workspace.chat_step")} ${t("workspace.chat_step_role")}`:diagnostic(reason)].filter(Boolean).join('\n'));
  const author=authorMode(state);
  if(author&&state.mode==='review')uiText(hintInfo,"textContent",()=>t('workspace.author_proposal'));
  const repeat=document.querySelector('#workspace-edit-prose');repeat.hidden=state.mode!=='prose'||author;repeat.disabled=busy||isActive()||state.saving||!!materialLoadReason(state,'edit_loop');
  const renumberPlan=document.querySelector('#plan-renumber');if(renumberPlan){renumberPlan.hidden=state.mode!=='plan'||!state.scene;renumberPlan.disabled=state.saving||state.bufferOrigin==='history'||!!textEditor.isReadOnly?.();}
  // SCENE-OUTLINE-S01/S11: the variant menu belongs to the brief step's draft run; an outline head is marked and never taken as prose.
  syncDraftVariant(state.mode==='brief'&&!!state.scene&&!author&&!canStop&&state.bufferOrigin!=='history');
  const outline=outlineHead(state),badge=document.querySelector('#workspace-outline-badge');if(badge)badge.hidden=!(state.mode==='draft'&&outline&&state.bufferOrigin!=='history');
  // STYLIST-MODE-S01/S04: next to the edit action of the draft and prose steps; an outline head has no edit (SCENE-OUTLINE-S11).
  syncStylistMode(['draft','prose'].includes(state.mode)&&!!state.scene?.heads?.[state.mode]&&!author&&!canStop&&state.bufferOrigin!=='history'&&!(state.mode==='draft'&&outline));
  const take=document.querySelector('#workspace-use-draft');take.hidden=state.mode!=='draft'||!state.scene?.heads.draft||state.bufferOrigin==='history'||author||outline;take.disabled=busy||isActive()||state.saving||state.dirty||!!materialLoadReason(state,'primary');  // R-49: in author mode the primary action itself
  // #105: tab statuses follow the refreshed view even while the buffer keeps the author's text and revision.
  const live=liveScene(state.scene,state.view?.scenes);
  for(const b of document.querySelectorAll('#mode-tabs button')){
    const mode=b.dataset.mode,head=mode==='review'?'prose':mode;
    const material=state.workspaceMaterials?.[mode];
    let status=mode==='brief'&&state.pendingBrief?t('m_66d1a05343f7'):mode==='review'?(state.reviewAvailability?.pending?t("m_66d1a05343f7"):state.reviewAvailability?.hasChanges?t("m_a8cf00058976"):t("m_421a83bf60b6")):!live?.heads?.[head]&&!(mode==='plan'&&live?.beats)?t("m_8680be0998f5"):material?.stale?t("m_ac780daa8d8e"):t("m_3ee8deffed11");
    if(activeRun&&mode===(activeRun.request.mode==='edit_loop'?'review':{brief:'brief',draft:'draft',edit:'review',memory:'memory'}[activeRun.request.stage]))status=t("m_af4dd928935c");
    b.setAttribute('aria-selected',String(mode===state.mode&&state.bufferOrigin!=='history'));
    uiAttr(b,'aria-label',()=>(`${({plan:t('m_3146141c9367'),brief:t('m_5a2ec5eaf0a1'),draft:t('m_e9d875d4120b'),review:t('m_c2320838b6df'),prose:t('m_9c685577453c'),memory:t('m_aa1cfb48cc30')})[mode]||b.dataset.label}: ${diagnostic(status)}`));
    let small=b.querySelector('small');if(!small){small=document.createElement('small');b.append(small)}uiText(small,"textContent",()=>(diagnostic(status)));
  }
  updateRunJump();
}
async function nextScene(){
  const scenes=state.view.scenes,index=scenes.findIndex(s=>s.id===state.scene.id);
  if(index<0)throw new Error(t("m_bfe9af0fc8e1"));
  if(index===scenes.length-1){location.assign(`/stories/${encodeURIComponent(state.storyId)}/publication`);return}
  await selectScene(scenes[index+1]);
}
async function launch(options,primaryAction=false){
  const capture={sceneId:state.scene.id,epoch:state.bufferEpoch,mode:state.mode};
  const run=await invokeWorkspaceCommand('run',{...options,primary:primaryAction,signal:primaryAction?primaryController?.signal:undefined,onCreated:primaryAction?async run=>{primaryRun=run.id;setActiveId(run.id);if(cancelRequested)await invokeWorkspaceCommand('cancel-run',run.id)}:undefined});
  if(run){pending={...capture,id:run.id,target:options.mode==='edit_loop'?'review':options.stage};await complete(run)}
  return run;
}
// WORKSPACE-PRIMARY-SCROLL: the new material opens from its top, under the sticky tabs and toolbar.
// The page keeps the scroll offset of the previous, often longer material otherwise and lands below the new text.
function revealMaterial(){
  const material=document.querySelector('#workspace-material'),sticky=document.querySelector('#workspace .workspace-sticky');
  if(!material||document.querySelector('#workspace')?.classList.contains('focus-mode'))return;
  const covered=sticky&&getComputedStyle(sticky).position==='sticky'?sticky.getBoundingClientRect().bottom:0;
  const top=material.getBoundingClientRect().top-Math.max(0,covered);
  if(top<0)scrollBy({top});
}
async function complete(run){
  if(!pending||pending.id!==run.id||!['completed','needs_review','alternative'].includes(run.state))return;
  const captured=pending;pending=null;
  if(run.editor_loop?.no_change_prose_version_id)captured.target='prose';
  await refresh();
  if(state.scene?.id===captured.sceneId&&state.mode===captured.mode&&!state.dirty&&!state.saving&&state.bufferOrigin!=='history'){
    // The material loader may have refreshed the same completed head; never replace newer typing.
    if(state.bufferEpoch===captured.epoch||state.mode===captured.target){await invokeWorkspaceCommand('show',captured.target);revealMaterial()}
  }
}
primary.onclick=async()=>{
  if(primaryController||state.workspacePending||primaryRun&&activeStates.has(state.workspaceRun?.state)&&state.workspaceRun?.id===primaryRun){
    cancelRequested=true;primaryController?.abort();render();
    if(state.workspacePending)try{await invokeWorkspaceCommand('cancel-pending')}catch(error){notice(error.message,'error');cancelRequested=false;render()}
    else if(primaryRun)try{await invokeWorkspaceCommand('cancel-run',primaryRun)}catch(error){notice(error.message,'error');cancelRequested=false;render()}
    return;
  }
  if(busy||primary.disabled)return;busy=true;render();
  primaryController=primaryAction(state).mode?new AbortController():null;cancelRequested=false;render();
  try{await performPrimary({state,save:async()=>{await invokeWorkspaceCommand('save');if(primaryController?.signal.aborted)throw new DOMException('Cancelled','AbortError')},run:options=>launch(options,true),
    show:mode=>invokeWorkspaceCommand('show',mode),accept:()=>invokeWorkspaceCommand('accept-review'),bufferVersion:()=>textEditor.identity()?.version_id,
    acceptRewrite:async()=>{const id=await invokeWorkspaceCommand('accept-rewrite');if(primaryController?.signal.aborted)throw new DOMException('Cancelled','AbortError');return id},next:nextScene,useDraft:takeDraft,ghost:()=>invokeWorkspaceCommand('open-ghost')})}
  catch(error){if(error.name!=='AbortError')notice(error.message,'error')}finally{busy=false;primaryController=null;if(!primaryRun)cancelRequested=false;render()}
};
document.querySelector('#workspace-edit-prose').onclick=async()=>{
  if(busy)return;busy=true;render();
  const capture={id:state.scene?.id,epoch:state.bufferEpoch,mode:state.mode};
  try{
    if(state.dirty)await invokeWorkspaceCommand('save');
    if(state.dirty||state.saving||state.mode!=='prose'||state.scene?.id!==capture.id||state.bufferEpoch!==capture.epoch)throw new Error(t("m_6bb9c3d53d83"));
    await launch({mode:'edit_loop',editor_source_head:'prose',editor_source_version_id:state.scene.heads.prose});
  }catch(error){notice(error.message,'error')}finally{busy=false;render()}
};
document.querySelector('#plan-renumber')?.addEventListener('click',()=>{textEditor.focus();planNumbering.renumberAll();});
// R20-WORKSPACE-ICONS: an icon button's title is its name, then its own hint.
{const renumber=document.querySelector('#plan-renumber');if(renumber)uiAttr(renumber,'title',()=>`${t('plan.renumber')}\n${t('plan.renumber_hint')}`)}
async function takeDraft(){
  if(state.dirty||state.saving||isActive())return;
  const scene=state.scene,id=scene?.heads.draft,epoch=state.bufferEpoch;
  if(!id){notice(msg("m_a5921f6925b0"),'warning');return}
  if(!await confirmDialog(t("m_05e4fd1b757f")))return;
  busy=true;render();
  try{const source=await api('/api/versions/'+id);
    if(state.scene?.id!==scene.id||state.bufferEpoch!==epoch||state.dirty)throw new Error(t("m_7d8d43f3fed7"));
    await api(`/api/scenes/${scene.id}/prose`,json('POST',{text:source.text,source_version_id:id,expected_revision:scene.revision,content_format:source.version.content_format||'plain'}));await refresh();await invokeWorkspaceCommand('show','prose');
  }catch(error){notice(error.message,'error')}finally{busy=false;render()}
}
document.querySelector('#workspace-use-draft').onclick=()=>{if(!busy)void takeDraft()};
for(const event of ['editor-state-changed','scene-selected','story-refreshed','workspace-readiness','workspace-review-state','workspace-statistics','brief-review-state','workspace-pending-state','draft-variant-changed','stylist-mode-changed'])document.addEventListener(event,render);
document.addEventListener('workspace-run-pending',()=>render());
document.addEventListener('workspace-run-state',event=>{if(event.detail.id===primaryRun&&!activeStates.has(event.detail.state)){primaryRun=null;setActiveId(null);cancelRequested=false}render();void complete(event.detail).catch(e=>notice(e.message,'error'))});
document.addEventListener('workspace-primary-recovered',event=>{if(activeStates.has(event.detail.state)){primaryRun=event.detail.id;setActiveId(primaryRun)}render()});
document.addEventListener('workspace-budget-updated',event=>{state.workspaceBudgetData=event.detail;render()});
render();
