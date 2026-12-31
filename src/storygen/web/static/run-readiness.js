import {t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic} from './i18n.js';
import {needsKey} from './provider-key.js';
import {bothSums,callCount,moneyValue,callsNote,callsAndCostText} from './amounts.js';
// WORKSPACE-TRANSITION (spec §2 п. 6, §4): actions whose request carries the current scene's id.
export const SCENE_OPERATIONS=new Set(['brief','draft','memory','edit_loop','scene','remaining','audit','rebuild_memory','primary','evaluate']);
// While the material loads every action waits; after a failed load only the actions on the current scene do.
export function materialLoadReason(state,name){
  if(state?.loading)return t('workspace.loading_reason');
  return state?.loadFailed&&SCENE_OPERATIONS.has(name)?t('workspace.load_failed'):'';
}
export function operationReason(state,operation,name){
  const load=materialLoadReason(state,name);if(load)return load;
  if(state.assistedReview)return t("rewrite.resolve_first");
  if(state.saving)return t("m_cbac60d6d919");
  if(state.dirty)return t("m_a4c2e86ecc1a");
  if(state.characterDirty)return t("m_5c4ff1c13cbb");
  if(!operation)return t("m_a8900573fc3e");
  const chat=chatStepReason(state,operation);if(chat)return chat;
  return operation.ready||operation.can_confirm?'':operation.reason||t("m_1ff0aee46b1d");
}
// WRITING-MODE-S11: in a book the chat writes («chat») or the author writes («author»), a model step whose role is not set
// is no fault: the chat does it through MCP. The action stays unavailable; only the wording changes, and «obscura» keeps the refusal.
export function chatStepReason(state,operation){
  const mode=state?.view?.story?.writing_mode;
  return mode&&mode!=='obscura'&&operation&&!operation.ready&&!operation.can_confirm&&'missing_role' in operation?t('workspace.chat_step'):'';
}
// EDIT-LOOP: the server fills the pass limit from the editor settings and counts the calls with it.
export function editorLoopOperation(operation){
  return {...operation,warnings:[...(operation?.warnings||[]),msg("m_61c8ee57393c")]};
}
// VALID-LINKS §9, R-44: the consent text of an auditor run (scene check, book validation, resume). The sum is the server's
// rounded-up `total_usd` shown as is; without it the server's reason; a local auditor costs nothing (`costLine`). The scene check
// lists its links; the book names its scenes and says that edits during the run may change the work.
export function auditConfirmationText(operation){
  const book=Number.isInteger(operation.invalid_scenes)||!!operation.links?.some(item=>item.scene_id);
  const auditor=operation.roles?.auditor,model=auditor?`${auditor.provider} / ${auditor.model}`:'—';
  const warnings=[...new Set([...(operation.warnings||[]),operation.warning].filter(Boolean))];
  const note=callsNote(operation.calls),none=callCount(operation.calls)===0;
  const lines=[
    book?t('audit.confirm_scenes',{p0:operation.invalid_scenes??new Set(operation.links.map(item=>item.scene_id)).size})
      :operation.links?.length?t('audit.confirm_links',{p0:operation.links.map(item=>t('audit.link_'+item.link)).join(', ')}):'',
    note||t('audit.confirm_calls',{p0:operation.calls,p1:model}),
    none?'':costLine(operation.cost),
    note?'':book?t('audit.book_bound'):t('audit.confirm_bound'),
    warnings.length?t('m_82ee1cb44ed7')+warnings.join('\n'):'',
    t('audit.confirm_start')];
  return lines.filter(Boolean).join('\n');
}
// VALID-RUN-S16: a stopped audit run whose first link awaits the author stops again at once on resume, so resume is
// blocked with that link; with nothing left to check the run is finished (no call, so no consent dialog).
const isAudit=operation=>!!operation&&('plan_fingerprint' in operation||!!operation.roles?.auditor);
export function auditResumeReason(operation){
  const link=isAudit(operation)?operation.awaiting_decision?.link:null;
  return link?t('audit.resume_decide_first',{p0:t('run_progress.link_'+link)}):'';
}
export function auditFinishable(operation){
  return isAudit(operation)&&!!operation.ready&&Array.isArray(operation.links)&&operation.links.length===0;
}
// VALID-MEMORY-S10: the scenes a rebuild from the scene page covers, and the unwritten scene it stops before.
function memoryRangeLines(range){
  if(!range)return [];
  const stop=range.stops_before;
  return [range.first===range.last?t('memory_range.scene',{p0:range.first}):t('memory_range.scenes',{p0:range.first,p1:range.last}),
    stop?t('memory_range.stops_before',{p0:stop.number,p1:stop.title}):'',
    range.later_written?t('memory_range.later_written',{p0:range.later_written}):''];
}
// CHARACTER-EXTRACT, MEMORY-ENTITIES: a resume from the run row; the server counts the calls that are left and their bound.
function planConfirmationText(operation){
  const {calls,cost}=operation,retries=autoRetries(operation);
  const warnings=[...new Set([...(operation.warnings||[]),operation.warning].filter(Boolean))];
  const lines=[
    ...memoryRangeLines(operation.memory_range),
    callsAndCostText(calls,cost,freeRun(cost,Object.values(operation.roles))),
    retries&&callCount(calls)?t('run.confirm_retries',{p0:retries}):'',
    ...Object.entries(operation.roles).map(([role,c])=>`${t('role.'+role)}: ${c.provider} / ${c.model}`),
    warnings.length?t('m_82ee1cb44ed7')+warnings.map(item=>diagnostic(item)).join('\n'):'',
    t('fact_run.ui.continue')];
  return lines.filter(Boolean).join('\n');
}
// RUN-AUTO-RETRY: the automatic retries the server's `calls` bound already includes (a missing field means none). Only a
// preview the author can confirm names them: a refused one may count its cost with a retry it reports as 0.
export function autoRetries(operation){
  return (operation?.ready||operation?.can_confirm)&&callCount(operation.auto_retries)||0;
}
// R-48: the summary line of the memory build dialog; with automatic retries its call count is an upper bound.
export function memoryBuildSummary(count,number,preview){
  const retries=autoRetries(preview),note=callsNote(preview.calls);
  if(note)return t('memory_build.ui.summary_scenes',{p0:count,p1:number})+' · '+note.replace(/\.$/,'');
  return retries?t('memory_build.ui.summary_retries',{p0:count,p1:number,p2:preview.calls,p3:retries})
    :t('memory_build.ui.summary',{p0:count,p1:number,p2:preview.calls});
}
// BUDGET-001-S06: the server's rounded-up bound as is, with the usual price before it (TYPICAL-COST); else its reason; a run with no cloud call costs nothing. A preview
// refused before its calls are known has no `cost`, and then nothing is claimed about the price.
export function costLine(cost){
  if(!cost)return '';
  if(cost.total_usd!=null)return moneyValue(cost.total_usd)===null?t('amounts.cost_unknown'):bothSums(cost)??t('audit.cost_total',{p0:cost.total_usd});
  return cost.reason?t('audit.cost_unknown',{p0:diagnostic(cost.reason)}):t('run.cost_free');
}
// BUDGET-001-S06: a plan whose `cost` has neither a sum nor a reason calls no cloud model. The exception is a resume of a
// run started without a price (character_extract, memory_entities, memory_facts): the checkpoint has no price and the fresh
// plan has no reason, though the model is paid. So a cloud model among `models` keeps the price unknown.
export function freeRun(cost,models){
  return !!cost&&cost.total_usd==null&&!cost.reason&&!models.some(model=>needsKey(model?.provider));
}
// «Continue after the accepted stage»: the server previews the stages behind it (`after_acceptance` of the run's readiness).
// Without that preview, or with one that is refused, the question stands as it is and claims no price.
export function continuationText(operation){
  const next=operation?.after_acceptance;
  if(next?.finished)return t('run.continue_last');
  return [t('m_371741f40974'),next?.ready?(callCount(next.calls)===0?callsNote(0):costLine(next.cost)):''].filter(Boolean).join('\n');
}
// TYPICAL-COST: the usual price moves with every finished call of the model, so a consent text read again is compared
// without it; the bound, the calls and the models still have to be the ones the author agreed to.
export function withoutTypical(operation){
  const strip=item=>item?.cost?{...item,cost:{...item.cost,typical_usd:null}}:item;
  const next=operation?.after_acceptance;
  return next?{...strip(operation),after_acceptance:strip(next)}:strip(operation);
}
export function confirmationText(operation){
  if(operation.roles?.auditor)return auditConfirmationText(operation);
  if('plan_fingerprint' in operation)return planConfirmationText(operation);
  const roles=Object.entries(operation.roles).map(([role,c])=>`${role}: ${c.provider} / ${c.model}`);
  if(operation.evaluator)roles.push(t("m_9336bc87f2cb",{p0:(operation.evaluator.provider),p1:(operation.evaluator.model||t("m_a83642f7025e"))}));
  const warnings=[...new Set([...(operation.warnings||[]),operation.warning].filter(Boolean))];
  const review=operation.memory_review;
  // EDITOR-CARRY: only the editor's preview names the scene the carry stopped at; the memory stage keeps its own consent.
  const consent=review&&operation.carry_blocked_scene?t('memory.confirm_editor',{p0:operation.carry_blocked_scene,p1:review.memory_scene_number,p2:review.changed_version_count,p3:review.changed_text_count})+'\n'+t('memory.confirm_editor_order')+'\n\n'
    :review?t('memory.confirm',{p0:review.memory_scene_number,p1:review.changed_version_count,p2:review.changed_text_count})+'\n\n'+(review.risk?t('memory.confirm_risk'):t('memory.confirm_identical'))+'\n\n':'';
  const note=callsNote(operation.calls);
  // Information only (MEMORY-CONFIRM): the run never waits for the author's core confirmation.
  const lines=[
    note||(autoRetries(operation)?t('run.confirm_calls_retries',{p0:operation.calls,p1:autoRetries(operation)}):t('run.confirm_calls',{p0:operation.calls})),
    ...roles,
    warnings.length?t("m_82ee1cb44ed7")+warnings.map(diagnostic).join('\n'):'',
    operation.unconfirmed_core_scenes?t('memory.unconfirmed_core',{p0:operation.unconfirmed_core_scenes}):'',
    callCount(operation.calls)===0?'':costLine(operation.cost),
    operation.prose_approval?t('prose_approval.build'):'',  // VALID-LINKS-S16
    t('run.confirm_start')];
  return consent+lines.filter(Boolean).join('\n');
}
export function runKind(state){return state==='completed'?'success':state==='failed'?'error':['interrupted','needs_review','alternative','cancelled','paused'].includes(state)?'warning':'info'}
export function controlReason(action,run){
  if(!run)return t("m_35691ee7bea3");
  // DRAFT-CHAIN: a step goes on only with the rest of its chain, by «Продовжити вичитку».
  if(run.request?.draft_chain&&['resume','repeat'].includes(action))return t("m_aa885dcd2fb6");
  if(run.cancelled_before_enqueue&&['resume','repeat'].includes(action))return t("m_aa885dcd2fb6");
  const allowed={pause:['queued','running'],cancel:['queued','running','pause_requested','paused','interrupted','needs_review','alternative'],resume:['paused','needs_review','alternative'],repeat:['failed','interrupted','cancelled']};
  // MEMORY-CARRY: a failed carry keeps later scenes waiting, so it can be cancelled.
  if(action==='cancel'&&run.request?.mode==='memory_carry'&&run.state==='failed')return '';
  // CHARACTER-EXTRACT, MEMORY-ENTITIES, FACT-CHECK, MEMORY-FACTS, LITERARY-EDITOR: cancelling a failed run publishes what is done; a run with its summary is over.
  if(['character_extract','memory_entities','memory_facts','fact_check','literary'].includes(run.request?.mode)){
    const phase=run.checkpoint?.phase;
    if(phase==='done'&&['resume','repeat'].includes(action))return t("m_aa885dcd2fb6");
    if(action==='cancel'&&run.state==='failed'&&phase&&phase!=='done')return '';
  }
  return allowed[action]?.includes(run.state)?'':t("m_aa885dcd2fb6");
}
export function materialReason(action,state,runs){
  if(action==='latest')return runs?.length?'':t("m_974cb3942167");
  // WORKSPACE-TRANSITION: the proposal and its application open or change the material; «latest» above only shows a run.
  const load=materialLoadReason(state);if(load)return load;
  if(state.saving)return t("m_cbac60d6d919");
  if(action==='proposal'){
    if(state.dirty)return t("m_a4c2e86ecc1a");
    return runs?.some(run=>run.request.mode==='prepare'&&run.state==='completed')?'':t("m_17e4cda95563");
  }
  if(action==='apply')return state.mode==='blueprint'?'':t("m_70f9878478a2");
  return '';
}
