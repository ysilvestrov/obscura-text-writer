import {runPlanText} from './amounts.js';
import {factConfirmationText} from './fact-run.js';
import {literaryResult} from './literary-run.js';
import {chainMessage,chainPending,chainResult,chainStepText} from './draft-chain.js';
import {showDiagnostic} from './role-settings-link.js';
import {setMaterialLabel} from './material-label.js';
import {confirmDialog} from './dialogs.js';
import {seenProse} from './prose-approval.js';
import {live as liveLabel,t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic,diagnosticLines} from './i18n.js';
import {acceptedContinuation} from './acceptance.js';
import {violationDetails} from './memory-violations.js';
import {revealTakesFocus,runSummaryText,runModeKey,runNoticeMark,runExpanded,toggleRunExpansion,syncRunPrefs,addRunCost,addAttemptCosts,bookStopKeys,editorStopped,runCostText} from './run-summary.js';
import {trackRun,RETRY_MS} from './run-connection.js';
import {progressText,autoRetryText} from './run-progress.js';
import {revealBlocked,bookResumeInRow,finishKey} from './book-validation-state.js';
import {api,json,notice} from './api.js';
import {state,refresh,loadBuffer,textEditor} from './editor.js';
import {registerWorkspaceCommand,invokeWorkspaceCommand} from './workspace-commands.js';
import {authorMode} from './workspace-state.js';
// R-49 (WRITING-MODE-S09): runs that write prose are not offered in a «Пишу сам» story.
const PROSE_OPERATIONS=new Set(['draft','edit_loop','scene','remaining']);
import {assertReadyDispatch} from './workspace-state.js';
import {draftVariant} from './draft-variant.js';
import {operationReason,withoutTypical,confirmationText,continuationText,runKind,controlReason,materialReason,editorLoopOperation,auditResumeReason,auditFinishable} from './run-readiness.js';
// STORE-FOOTER: the Store page has no extra actions; their buttons then live in a detached node.
const controls=document.querySelector('#generation-controls')||document.createElement('div'),status=document.querySelector('#run-status'),live=document.querySelector('#live-text');
// R20-WORKSPACE: «Текст, що пише модель» opens while a stage runs and closes once its text is in.
const modelOutput=open=>{const block=live.closest?.('details');if(block)block.open=open};
const terminal=new Set(['completed','failed','cancelled','interrupted','needs_review','alternative','paused']);
const names={get queued(){return t("m_eb3c78969040")},get running(){return t("m_b4232dd37ccb")},get pause_requested(){return t("m_7b3ff291c3da")},get paused(){return t("m_914a1d354f3b")},get cancellation_requested(){return t("m_4037d1b317aa")},get cancelled(){return t("m_7c3f9efa92f8")},get completed(){return t("m_016bc923f7ff")},get failed(){return t("m_57467fc4b91f")},get interrupted(){return t("m_e8bcb6c8f22e")},get needs_review(){return t("m_f2898eb5c9bf")},get alternative(){return t("m_ea160912aa6f")}};
let active=null,tracker=null,started=Date.now(),followEpoch=0;
let readiness=null,readinessEpoch=0,historyRuns=null,pendingReadiness=null,pendingEpoch=0;
let continuation=null,primaryPosting=false;
// RUN-AUTO-RETRY: {runId, scene_id, stage} while the followed run waits for its automatic retry; the card shows it in draw().
let retryWait=null,retryNode=null;
// R20-WORKSPACE-S12: {runId, gone} while the followed run has no connection; `gone` is the server's error once it no longer has the run.
let connection=null,connectionNode=null;
// DRAFT-CHAIN: the `chain` block of the followed run; a run of its own has none.
let runChain={runId:null,data:null};
const setChain=(runId,data)=>{runChain={runId,data:data??null}};
const chainOf=run=>run&&runChain.runId===run.id?runChain.data:null;
let tabId;try{tabId=sessionStorage.getItem('storygen.tab')||crypto.randomUUID();sessionStorage.setItem('storygen.tab',tabId)}catch{tabId=null}
const pendingKey=()=>`storygen.primary.pending.${state.storyId}.${tabId}`;
function pendingPrimary(){try{return JSON.parse(sessionStorage.getItem(pendingKey())||'null')}catch{return null}}
function setPendingPrimary(value){try{if(value)sessionStorage.setItem(pendingKey(),JSON.stringify(value));else sessionStorage.removeItem(pendingKey());state.workspacePending=value;document.dispatchEvent(new CustomEvent('workspace-pending-state'));return true}catch{return false}}
let reconcilePromise=null;
async function reconcilePrimary(){
  if(reconcilePromise)return reconcilePromise;
  reconcilePromise=reconcilePrimaryOnce();
  try{return await reconcilePromise}finally{reconcilePromise=null}
}
async function reconcilePrimaryOnce(){
  const pending=pendingPrimary();if(!pending)return null;
  if(pending.cancelled){const run=await api('/api/runs/cancel-request',json('POST',{request_id:pending.requestId,request:pending.request}));if(pending.storageKey)sessionStorage.removeItem(pending.storageKey);setPendingPrimary(null);await follow(run);return run}
  const runs=(await api(`/api/stories/${state.storyId}/runs`,{fresh:true})).runs;
  const latest=pendingPrimary();
  if(!latest||latest.requestId!==pending.requestId)return null;
  if(latest.cancelled){const run=await api('/api/runs/cancel-request',json('POST',{request_id:latest.requestId,request:latest.request}));if(latest.storageKey)sessionStorage.removeItem(latest.storageKey);setPendingPrimary(null);await follow(run);return run}
  const run=runs.find(item=>item.request_id===pending.requestId);
  if(!run)return null;
  if(pending.storageKey)sessionStorage.removeItem(pending.storageKey);setPendingPrimary(null);document.dispatchEvent(new CustomEvent('workspace-primary-recovered',{detail:run}));await follow(run,{reveal:true});return run;
}
const actions=[];
function updateControls(){for(const item of actions){let reason=item.operation?operationReason(state,readiness?.operations[item.operation],item.operation):['latest','proposal','apply'].includes(item.action)?materialReason(item.action,state,historyRuns):item.action==='chain'?(chainOf(active)?.can_continue?'':t("m_aa885dcd2fb6")):item.action==='accepted'?operationReason(state,{ready:!!continuation,reason:t("m_7795d03d9c33")},'accepted'):item.action?controlReason(item.action,active):'';if(['resume','repeat'].includes(item.action))reason=reason||operationReason(state,pendingReadiness,'resume')||auditResumeReason(pendingReadiness);if(item.action==='resume')uiText(item.button,"textContent",()=>(auditFinishable(pendingReadiness)?t(finishKey(active)):t("m_a50d268827d2")));if(item.busy)reason=t("m_08ee1e43995d");item.button.disabled=!!reason;uiText(item.button,"title",()=>(diagnostic(reason)));uiText(item.hint,"textContent",()=>(diagnostic(reason)));item.button.setAttribute('aria-describedby',item.hint.id);if(['pause','cancel','resume','repeat','accepted','chain'].includes(item.action))item.wrapper.hidden=['resume','repeat'].includes(item.action)?!!controlReason(item.action,active):!!reason;if(item.action==='resume'&&!bookResumeInRow(active,state.view?.scenes,auditFinishable(pendingReadiness)))item.wrapper.hidden=true;if(PROSE_OPERATIONS.has(item.operation))item.wrapper.hidden=authorMode(state)}}
// VALID-UI-S08: the book validation's jump and panel follow the same «nothing left to check» as the row's resume.
function sharePending(runId){const finishable=runId!==null&&auditFinishable(pendingReadiness);if(state.workspaceFinishable?.runId===runId&&state.workspaceFinishable?.value===finishable)return;state.workspaceFinishable={runId,value:finishable};document.dispatchEvent(new CustomEvent('workspace-finishable'))}
// RUN-AUTO-RETRY §5: a stopped run refused only because the memory carry still runs (`carry_pending`) is read again
// quietly every 3 s, at most 40 times per stop of a run, so «Повторити перерваний етап» unlocks without a scene switch. Any other
// read, another run or another code stops the timer; while a consent dialog of this card is open (`pendingHold`) no
// tick runs, so the preview and the continuation it compares stay those it read.
const CARRY_POLL_MS=3000,CARRY_POLLS=40;
// `pendingFailed`: the shown readiness is a failed loud read, not an answer: it stops the poll but keeps the count.
// `pendingStop`: the stop the shown readiness was read for, as the number of the run's attempts. A run resumed elsewhere (the
// chat, another tab) that stops on `carry_pending` again has more attempts: its new stop gets its own 40 reads (M-7).
let carryTimer=null,carryPolls={runId:null,stop:null,count:0},pendingHold=0,pendingFailed=false,pendingStop=null;
function stopCarryPoll(){clearTimeout(carryTimer);carryTimer=null}
function armCarryPoll(){
  stopCarryPoll();
  const runId=active?.id??null;
  if(!runId||pendingReadiness?.reason_code!=='carry_pending'){if(!pendingFailed)carryPolls={runId:null,stop:null,count:0};return}
  if(carryPolls.runId!==runId||carryPolls.stop!==pendingStop)carryPolls={runId,stop:pendingStop,count:0};
  if(pendingHold||carryPolls.count>=CARRY_POLLS)return;
  carryTimer=setTimeout(()=>{carryTimer=null;if(pendingHold||active?.id!==runId||!terminal.has(active.state))return;carryPolls.count++;void loadPending({silent:true})},CARRY_POLL_MS);
}
// The consent flows of the card (resume, continue after the accepted stage) hold the poll and re-arm it when they end.
async function holdingPending(flow){pendingHold++;try{return await flow()}finally{pendingHold--;if(!pendingHold)armCarryPoll()}}
// A silent read keeps the previous preview and continuation until its answer comes; a failed one keeps them and counts.
// An answer for a run that is no longer active is dropped. A failed loud read shows its error and arms nothing, and the
// count stays: a transport error is neither another code nor another run.
async function loadPending({silent=false}={}){
  const epoch=++pendingEpoch;stopCarryPoll();
  if(!silent){pendingReadiness=null;continuation=null;sharePending(null);updateControls()}
  if(!active)return;
  const runId=active.id;
  try{
    const [result,details]=await Promise.all([api(`/api/runs/${runId}/readiness`),api(`/api/runs/${runId}`)]);
    const task=details.run.tasks[details.run.cursor];
    let candidate=null;
    if(['alternative','needs_review'].includes(details.run.state)&&task?.scene_id&&!details.run.request.draft_chain){
      const history=await api(`/api/scenes/${task.scene_id}/versions`);
      candidate=acceptedContinuation(details.run,details.attempts,history.scene,history.versions,history.acceptances||[]);
    }
    // VALID-RUN-S16: the author's decisions since the stop change what is left, so the progress is read again with the preview.
    if(epoch===pendingEpoch&&active?.id===runId){pendingFailed=false;pendingStop=details.attempts?.length??0;pendingReadiness=result;continuation=candidate;sharePending(runId);if(active?.id===runId&&'progress' in details){setProgress(runId,details.progress);if(progressNode?.isConnected)fillProgress(progressNode,active,details.progress)}updateControls();armCarryPoll()}
  }catch(error){if(epoch===pendingEpoch&&active?.id===runId){if(!silent){pendingFailed=true;pendingReadiness={ready:false,reason:error.message};updateControls()}else armCarryPoll()}}
}
function selectedSource(options={}){
  if(options.editor_source_head)return {editor_source_head:options.editor_source_head,editor_source_version_id:options.editor_source_version_id};
  const head=['draft','prose'].includes(state.mode)?state.mode:null;
  return head&&state.scene?.heads[head]?{editor_source_head:head,editor_source_version_id:state.scene.heads[head]}:{};
}
const extraControls=controls.closest?.('details');
function currentOperation(){return ({plan:'brief',brief:'draft',draft:'edit_loop',prose:'memory'})[state.mode]||'memory'}
let readinessQueue=Promise.resolve(),refreshTimer=null,refreshing=false,refreshRequested=false;
function scheduleReadiness(){
  ++readinessEpoch;readiness=null;state.workspaceReadiness=null;updateControls();document.dispatchEvent(new CustomEvent('workspace-readiness'));
  refreshRequested=true;
  clearTimeout(refreshTimer);
  if(refreshing)return;
  refreshTimer=setTimeout(async()=>{
    refreshTimer=null;refreshing=true;refreshRequested=false;
    try{await loadReadiness({background:true})}
    finally{refreshing=false;if(refreshRequested)scheduleReadiness()}
  },50);
}
async function loadReadiness(options={}){
  const previous=readinessQueue;
  let release;
  readinessQueue=new Promise(resolve=>{release=resolve});
  let entered=false;
  try{
    if(options.signal){
      if(options.signal.aborted)throw new DOMException('Cancelled','AbortError');
      await new Promise((resolve,reject)=>{
        const abort=()=>reject(new DOMException('Cancelled','AbortError'));
        options.signal.addEventListener('abort',abort,{once:true});
        previous.then(()=>{options.signal.removeEventListener('abort',abort);resolve()});
      });
    }else await previous;
    entered=true;
    if(options.signal?.aborted)throw new DOMException('Cancelled','AbortError');
    if(options.background)options={...options,operation:extraControls?.open?null:currentOperation()};
    // SCENE-OUTLINE-S01: the brief step previews the variant its primary action will run; the server applies it to `draft` only.
    // Only for the primary's own operation: with all operations listed, the extra-actions «Чернетка» stays a prose preview.
    if(options.background&&options.operation==='draft'&&state.mode==='brief'&&draftVariant(state.scene?.id)==='outline')options.draft_variant='outline';
    return await loadReadinessNow(options)
  }catch(error){if(error.name==='AbortError'&&!entered)scheduleReadiness();throw error}
  finally{if(entered)release();else previous.then(release)}
}
async function loadReadinessNow(options={}){
  const epoch=++readinessEpoch;readiness=null;state.workspaceReadiness=null;updateControls();document.dispatchEvent(new CustomEvent('workspace-readiness'));
  try{
    const query=new URLSearchParams(state.scene?{scene_id:state.scene.id,memory_written_range:'true',...selectedSource(options)}:{});
    if(options.operation)query.set('operation',options.operation);
    if(options.draft_variant==='outline')query.set('draft_variant','outline');
    const fetchOptions=options.signal?{signal:options.signal}:undefined;
    const [result,runs]=await Promise.all([api(`/api/stories/${state.storyId}/readiness?${query}`,fetchOptions),api(`/api/stories/${state.storyId}/runs`,fetchOptions)]);
    if(epoch===readinessEpoch){readiness=result;historyRuns=runs.runs;state.workspaceReadiness=result;state.workspaceRuns=historyRuns;updateControls();document.dispatchEvent(new CustomEvent('workspace-readiness'))}
  }catch(error){if(error.name==='AbortError'){if(epoch===readinessEpoch)scheduleReadiness();throw error}if(epoch===readinessEpoch){readiness={operations:Object.fromEntries(['prepare','brief','draft','edit','memory','scene','remaining','rebuild_memory','edit_loop'].map(key=>[key,{ready:false,reason:error.message}]))};state.workspaceReadiness=readiness;updateControls();notice(error.message,'error')}}
}
for(const event of ['story-refreshed','scene-selected','evaluation-policy-changed'])document.addEventListener(event,()=>{scheduleReadiness();if(active&&terminal.has(active.state))loadPending()});
document.addEventListener('draft-variant-changed',scheduleReadiness);
document.addEventListener('stylist-mode-changed',scheduleReadiness);  // STYLIST-MODE: the edit preview follows the mode
document.addEventListener('editor-state-changed',()=>{updateControls();if(state.mode!==state.workspaceReadinessMode){state.workspaceReadinessMode=state.mode;scheduleReadiness()}});
extraControls?.addEventListener('toggle',scheduleReadiness);
textEditor.onInput(updateControls);
const elapsed=document.createElement('p');elapsed.className='run-elapsed';
// R20-WORKSPACE: one summary line; the details open on click, and a failed run opens by itself.
let runPrefs={expandedRun:null,collapsedFailure:null},summaryNode=null,runCosts=null;
// Visible run progress: the server's run.progress of one run (GET /api/runs/{id}, the `progress` event). A bare Run from
// pause/cancel keeps the progress of the same run.
let runProgress={runId:null,data:null},progressNode=null;
function setProgress(runId,data){runProgress={runId,data:data??null}}
const progressOf=run=>run&&runProgress.runId===run.id?runProgress.data:null;
const planModels=plan=>[...Object.values(plan?.roles||{}),...(plan?.evaluator?[plan.evaluator]:[])].map(value=>`${value.provider} / ${value.model}`).join(', ');
// Fills the progress block in place: the title node stays, so its focus survives; the step and the bar exist only when known.
function fillProgress(box,run,progress){
  const view=()=>progressText(run,progress,state.view?.scenes)||{title:'',step:'',counts:'',fraction:null};
  const title=box.querySelector('.run-progress-title'),counts=box.querySelector('.run-progress-counts'),model=box.querySelector('.run-progress-model');
  uiText(title,'textContent',()=>view().title);
  const now=view();
  let step=box.querySelector('.run-progress-step');
  if(now.step){if(!step){step=document.createElement('p');step.className='run-progress-step';title.after(step)}uiText(step,'textContent',()=>view().step)}else step?.remove();
  let bar=box.querySelector('.run-progress-bar');
  if(now.fraction==null)bar?.remove();
  else{if(!bar){bar=document.createElement('progress');bar.className='run-progress-bar';bar.max=1;counts.before(bar)}bar.value=now.fraction}
  uiText(counts,'textContent',()=>view().counts);
  model.textContent=planModels(run.planned_telemetry);model.hidden=!model.textContent;
}
function progressBlock(run,progress){
  const box=document.createElement('div');box.className='run-progress run-detail';
  const title=document.createElement('p');title.className='run-progress-title';title.tabIndex=-1;
  const counts=document.createElement('p');counts.className='run-progress-counts';
  const model=document.createElement('p');model.className='run-progress-model muted';
  box.append(title,counts,model);fillProgress(box,run,progress);return box;
}
const bookReview=run=>run?.state==='needs_review'&&run.request?.mode==='audit'&&run.request.audit_scope==='story';
let cancelItem=null;
// A book validation stopped for review offers «Скасувати валідацію» as a link; other runs keep the usual button.
function cancelLook(run){if(!cancelItem)return;const book=bookReview(run);uiText(cancelItem.button,'textContent',()=>book?t('book_validation.cancel'):t("m_8b4c2025378a"));cancelItem.button.className=book?'link-button':'secondary'}
// A run started from this tab (Р2): open its row, bring it into view and focus its title. A primary start keeps the page
// where it is (WORKSPACE-PRIMARY-SCROLL: the new material opens from its top), so it expands and focuses without scrolling.
function revealRun({scroll=true}={}){
  if(!active)return;
  runPrefs={...runPrefs,expandedRun:active.id};applyExpanded(active);
  const reduce=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  if(scroll)document.querySelector('#workspace-status-row')?.scrollIntoView?.({block:'nearest',behavior:reduce?'auto':'smooth'});
  const title=progressNode?.isConnected?progressNode.querySelector('.run-progress-title'):null;
  if(revealTakesFocus(document.activeElement))(title||summaryNode)?.focus?.({preventScroll:true});
}
function applyExpanded(run){runPrefs=syncRunPrefs(run,runPrefs);const open=runExpanded(run,runPrefs);status.classList.toggle('expanded',open);summaryNode?.setAttribute('aria-expanded',String(open))}
function summaryButton(run){const b=document.createElement('button');b.type='button';b.className='run-summary';const text=document.createElement('span');text.className='run-summary-text';uiText(text,'textContent',()=>runSummaryText(run,names[run.state]||run.state,chainStepText(run)||(runModeKey(run)?t(runModeKey(run)):'')));b.append(text);const cost=runCostText(runCosts,run.id);if(cost){const c=document.createElement('span');c.className='run-summary-cost';c.textContent=cost;const usage=JSON.stringify(runCosts.lastUsage);uiAttr(c,'title',()=>t('workspace.run_cost_title',{p0:usage}));b.append(c)}const mark=runNoticeMark(run);if(mark){const m=document.createElement('span');m.className='run-summary-mark';m.textContent=mark;b.append(m)}uiAttr(b,'title',()=>t('workspace.run_details'));b.setAttribute('aria-controls','run-status');b.onclick=()=>{const current=active?.id===run.id?active:run;runPrefs=toggleRunExpansion(current,runPrefs);applyExpanded(current)};summaryNode=b;return b}
function draw(run){const focused=document.activeElement,refocus=!!focused?.classList?.contains?.('run-progress-title')&&!!status.contains?.(focused);if(active?.id!==run.id||!terminal.has(run.state))stopCarryPoll();active=run;state.workspaceRun=run;document.dispatchEvent(new CustomEvent('workspace-run-state',{detail:run}));status.dataset.kind=run.warning&&run.state!=='failed'?'warning':runKind(run.state);status.setAttribute('role',run.state==='failed'?'alert':'status');status.replaceChildren();progressNode=null;status.append(summaryButton(run));const plan=run.planned_telemetry,progress=progressOf(run);if(run.request?.mode==='memory_carry'){const carry=document.createElement('p');carry.className='muted run-detail';uiText(carry,'textContent',()=>t('run.memory_carry_plan'));status.append(carry)}else if(progress){/* an evaluate run (or a legacy one) has progress but no plan: the block without N or bound, then «План: невідомо» */progressNode=progressBlock(run,progress);status.append(progressNode);if(!plan){const missing=document.createElement('p');missing.className='muted run-detail';uiText(missing,'textContent',()=>t('workspace.run_plan_unknown'));status.append(missing)}}else if(!plan){const missing=document.createElement('p');missing.className='muted run-detail';uiText(missing,'textContent',()=>t('workspace.run_plan_unknown'));status.append(missing)}else{const summary=document.createElement('p');summary.className='muted run-detail';uiText(summary,'textContent',()=>{const models=[...Object.values(plan.roles||{}),...(plan.evaluator?[plan.evaluator]:[])].map(value=>`${value.provider} / ${value.model}`).join(', ')||t('workspace.unknown');/* VALID-RUN: a scene check reads the links of the scene, not one input material */return runPlanText(run.request.mode,models,plan.calls,t(({draft:'m_e9d875d4120b',prose:'m_9c685577453c',plan:'m_3146141c9367',brief:'m_5a2ec5eaf0a1'})[run.request.editor_source_head||({brief:'plan',draft:'brief',memory:'prose'})[run.request.stage]]||'workspace.unknown'))});status.append(summary)}for(const message of [...new Set([run.error,run.warning].filter(Boolean))]){const e=document.createElement('p');e.className='run-detail';/* ROLE-SETTINGS-LINK: an error that asks to change a role links to its settings */if(message===run.warning)uiText(e,"textContent",()=>diagnosticLines(message));else showDiagnostic(e,message,run.story_id,document);status.append(e)}const literary=literaryResult(run,document,state.view?.scenes||[]);if(literary)status.append(literary);const chain=chainResult(run,chainOf(run),document);if(chain)status.append(chain);showRetryWait(run);showConnection(run);uiText(elapsed,"textContent",()=>(terminal.has(run.state)?'':elapsed.textContent));status.append(elapsed);applyExpanded(run);cancelLook(run);updateControls();if(refocus)(progressNode?.querySelector?.('.run-progress-title')||summaryNode)?.focus?.({preventScroll:true});if(run.state==='failed')showViolations(run);if(terminal.has(run.state))loadPending()}
// RUN-AUTO-RETRY: the wait line of a running run, in place: other lines of the card (a model line, «no usage») and the
// focus stay. In draw() it goes before the elapsed time, which is not yet back in the card; later, right before it.
function showRetryWait(run){retryNode?.remove();retryNode=null;const wait=retryWait?.runId===run.id&&run.state==='running'?retryWait:null;if(!wait)return;const p=document.createElement('p');p.className='run-auto-retry';uiText(p,'textContent',()=>autoRetryText(wait,run));retryNode=p;if(elapsed.isConnected)elapsed.before(p);else status.append(p)}
// R20-WORKSPACE-S12: the connection line of the followed run, placed like the wait line: visible on the collapsed card too.
function showConnection(run){connectionNode?.remove();connectionNode=null;const now=connection?.runId===run.id?connection:null;if(!now)return;const p=document.createElement('p');p.className='run-connection';uiText(p,'textContent',()=>now.gone?diagnostic(now.gone):t('run.connection_lost'));connectionNode=p;if(elapsed.isConnected)elapsed.before(p);else status.append(p)}
function setConnection(value){connection=value;if(active)showConnection(active)}
// Короткий запуск зі списку: лише стан для кнопок зупинки/паузи; план, помилка й слухачі `workspace-run-state` чекають повного запуску.
function drawPending(run){if(active?.id!==run.id||!terminal.has(run.state))stopCarryPoll();active=run;state.workspaceRun=run;status.dataset.kind=runKind(run.state);status.setAttribute('role','status');status.replaceChildren();progressNode=null;status.append(summaryButton(run));applyExpanded(run);cancelLook(run);updateControls();document.dispatchEvent(new CustomEvent('workspace-run-pending',{detail:run}))}
async function showViolations(run){
  try{
    const details=await api('/api/runs/'+run.id),violations=details.attempts?.at(-1)?.memory_violations;
    if(active?.id!==run.id||active.state!=='failed')return;
    status.querySelector('.memory-violations')?.remove();
    const box=violationDetails(violations,{t,bind:(el,render)=>uiText(el,'textContent',render)});if(box)status.append(box);
  }catch{/* Діагностика необов’язкова: помилка запиту не заважає стану запуску. */}
}
setInterval(()=>{if(active&&!terminal.has(active.state)&&!connection?.gone)uiText(elapsed,"textContent",()=>(t("m_61cb5f9a3bb9",{p0:(Math.floor((Date.now()-started)/1000))})))},1000);
// DRAFT-CHAIN: the server has queued the next run of the chain; the row goes on with it, open if it was open.
async function followNext(from,id){
  const epoch=followEpoch;
  for(;;){
    try{
      const next=(await api('/api/runs/'+id,{fresh:true})).run;
      if(epoch!==followEpoch)return;
      if(runPrefs.expandedRun===from)runPrefs={...runPrefs,expandedRun:id};
      return await follow(next,{opensDraft:true});
    }catch(error){
      if(epoch!==followEpoch)return;
      if(error.status===404){notice(error.message,'error');return}
      await new Promise(resolve=>setTimeout(resolve,RETRY_MS));
      if(epoch!==followEpoch)return;
    }
  }
}
// The end of a chain opens «Чернетка» where the author still is; over unsaved text only the row says so.
async function openChainDraft(run){
  if(state.scene?.id!==run.request.scene_id||state.dirty||state.saving||state.characterDirty||state.pendingBrief||state.bufferOrigin==='history')return;
  await invokeWorkspaceCommand('show','draft');
}
async function follow(run,{reveal=false,scroll=true,opensDraft=false}={}){
  const epoch=++followEpoch;let waitingWhole=false;
  if(reveal)runPrefs={...runPrefs,expandedRun:run.id};
  tracker?.stop();tracker=null;connection=null;started=Date.parse(run.created_at);live.hidden=false;
  if('planned_telemetry' in run)draw(run);else drawPending(run);
  const saved=await api('/api/runs/'+run.id);if(epoch!==followEpoch)return;setProgress(run.id,saved.progress);setChain(run.id,saved.chain);
  if(saved.chain?.next_run_id)return followNext(run.id,saved.chain.next_run_id);
  const between=terminal.has(saved.run.state)&&chainPending(saved.chain);  // the next step is being queued
  if(between)saved.run={...saved.run,state:'running'};
  // RUN-AUTO-RETRY: a reloaded page learns of a running wait from the server; the event replay below keeps it in step.
  retryWait=saved.auto_retry_pending?{runId:run.id,scene_id:saved.auto_retry_pending.scene_id??null,stage:saved.auto_retry_pending.stage}:null;draw(saved.run);if(reveal)revealRun({scroll});uiText(live,"textContent",()=>(saved.partial));
  const attempt=saved.attempts?.at(-1);if(attempt?.created_at)started=Date.parse(attempt.created_at);
  if(terminal.has(saved.run.state)){await refresh();if(opensDraft&&saved.chain?.done)await openChainDraft(saved.run);return}
  // Replay from the beginning once; a stream opened again after a drop continues after the last event.
  uiText(live,"textContent",()=>(''));
  // The state GET alone says that the run has ended: a replayed `state` event may be an old stop of a resumed run.
  const settle=current=>{
    setProgress(run.id,current.progress);
    const ended=terminal.has(current.run.state),chain=current.chain;
    if(ended&&chainPending(chain))return false;
    setChain(run.id,chain);
    if(ended)runCosts=addAttemptCosts(runCosts,run.id,current.attempts);  // stage_finished events lost with the connection
    if(ended&&chain?.next_run_id){
      modelOutput(false);uiText(live,"textContent",()=>'');
      void followNext(run.id,chain.next_run_id);
      refresh({fresh:true}).catch(error=>notice(error.message,'error'));
      return true;
    }
    draw(current.run);
    if(!ended)return false;
    modelOutput(false);uiText(live,"textContent",()=>(current.partial));followEpoch++;
    const stop=bookStopKeys(current.run,state.view?.scenes,state.scene?.id),detail=current.run.error?diagnostic(current.run.error):current.run.warning?diagnosticLines(current.run.warning):'';
    const message=chainMessage(current.run,chain);
    if(message)notice(message(),chain.done?'success':'warning');
    else notice(stop?[...stop.map(key=>t(key)),detail].filter(Boolean).join(' '):detail&&editorStopped(current.run)?detail:names[current.run.state]+(detail?': '+detail:''),current.run.warning&&current.run.state!=='failed'?'warning':runKind(current.run.state));
    refresh({fresh:true}).then(()=>chain?.done?openChainDraft(current.run):null).catch(error=>notice(error.message,'error'));
    return true;
  };
  const handle=async event=>{try{if(epoch!==followEpoch)return;
    // RUN-AUTO-RETRY: set and cleared before any await, so a later GET of an older state cannot bring the line back.
    if(event.type==='auto_retry_wait'){retryWait={runId:run.id,scene_id:event.data.scene_id??null,stage:event.data.stage};if(active?.id===run.id)showRetryWait(active)}
    else if(['auto_retry','stage_started','state'].includes(event.type)&&retryWait?.runId===run.id){retryWait=null;if(active?.id===run.id)showRetryWait(active)}
    if(event.type==='stage_started'){modelOutput(true);if(event.created_at)started=Date.parse(event.created_at);uiText(live,"textContent",()=>(''));if(!progressOf(run)||!active?.planned_telemetry){/* without a plan this line is the only model line */const p=document.createElement('p');p.className='run-detail';uiText(p,"textContent",()=>((event.data.edit_loop_pass?t("m_9a029cc4638c",{p0:(event.data.edit_loop_pass),p1:(event.data.edit_loop_limit)}):'')+`${event.data.stage} · ${event.data.model} · ${event.data.provider}`));status.append(p)}waitingWhole=event.data.streaming===false;if(waitingWhole)uiText(live,"textContent",()=>t('run.waiting_whole_answer'))}
    // Visible run progress: the block updates in place, so the focus on its title stays.
    if(event.type==='progress'){setProgress(run.id,event.data);if(active?.id===run.id){if(progressNode?.isConnected)fillProgress(progressNode,active,event.data);else draw(active)}}
    if(event.type==='delta'){if(waitingWhole){waitingWhole=false;uiText(live,"textContent",()=>'')}live.textContent+=event.data.text}
    if(event.type==='stage_finished'){modelOutput(false);if(Object.keys(event.data.usage||{}).length){runCosts=addRunCost(runCosts,run.id,event.data.attempt_id,event.data.usage);if(active?.id===run.id&&summaryNode?.isConnected){summaryNode.replaceWith(summaryButton(active));applyExpanded(active)}}else{const p=document.createElement('p');p.className='run-detail';uiText(p,"textContent",()=>(t("m_59303d743463")));status.append(p)}await refresh({fresh:true})}
    if(event.type==='evaluation_warning'||event.type==='evaluation_skipped'){notice(event.data.failure?.message||event.data.reason||event.data.reasons?.join('; ')||t("m_8c627045acd1"),'warning');document.dispatchEvent(new CustomEvent('evaluation-policy-changed'))}
    if(event.type==='state'||event.type==='context_warning')await following.check();
    }catch(error){notice(error.message,'error')}
  };
  const following=tracker=trackRun(run.id,{
    read:signal=>api('/api/runs/'+run.id,{fresh:true,signal}),settle,handle,
    lost:on=>setConnection(on?{runId:run.id}:null),gone:error=>setConnection({runId:run.id,gone:error.message}),
  });
}
document.addEventListener('run-enqueued',event=>follow(event.detail).catch(error=>notice(error.message,'error')));
// A run the author started elsewhere on the page (book validation) or a stopped run the menu leads to: open, show and focus it.
// Final(core) ruling 2: a reveal never takes the row from a different active run (it would close that run's stream).
document.addEventListener('run-reveal',event=>{const run=event.detail;if(!run||revealBlocked(active,run))return;if(active?.id===run.id)revealRun();else follow(run,{reveal:true}).catch(error=>notice(error.message,'error'))});
document.addEventListener('draft-chain-started',event=>follow(event.detail,{reveal:true,opensDraft:true}).catch(error=>notice(error.message,'error')));
document.addEventListener('story-refreshed',()=>{if(active&&progressNode?.isConnected)fillProgress(progressNode,active,progressOf(active))});
async function start(mode,stage,options={}){
  const captured={sceneId:state.scene?.id,epoch:state.bufferEpoch,mode:state.mode};
  if(!state.scene&&mode!=='prepare')throw new Error(t("m_f0f1417db6de"));
  if(state.dirty)throw new Error(t("m_a4c2e86ecc1a"));
  // A refresh of the story during the read (a late state of the previous run) drops its answer: read it again, for the
  // page as it is now. A failed read is an answer with its reason, so only a dropped one repeats.
  for(let reads=0;!reads||!readiness&&reads<5;reads++){
    clearTimeout(refreshTimer);refreshTimer=null;refreshRequested=false;
    await loadReadiness({...options,operation:stage||mode});
    if(options.signal?.aborted)throw new DOMException('Cancelled','AbortError');
    assertReadyDispatch(state,captured);
  }
  let operation=readiness?.operations[stage||mode];
  // VALID-LINKS §9: the scene check is consented from the audit preview (calls, upper bound on cost); its plan
  // fingerprint goes with the run, so a plan that changed after the dialog is refused instead of paid for.
  if(mode==='audit'){
    operation=await api(`/api/stories/${state.storyId}/audit/preview`,{...json('POST',{scope:'scene',scene_id:state.scene.id}),...(options.signal?{signal:options.signal}:{})});
    if(options.signal?.aborted)throw new DOMException('Cancelled','AbortError');
    assertReadyDispatch(state,captured);
  }
  const usesEditorLoop=['edit_loop','scene','remaining'].includes(mode);
  if(usesEditorLoop)operation=editorLoopOperation(operation);
  const reason=operationReason(state,operation,stage||mode);
  if(reason)throw new Error(reason);
  // VALID-LINKS-S16: the memory of a scene with unchecked prose confirms that prose. `prose_unseen`: the action has just
  // opened another scene, so its author has not read the prose and confirms nothing.
  if(options.prose_unseen){const {prose_approval,...rest}=operation;operation=rest}
  const approval=operation.prose_approval?seenProse(state,operation.prose_approval):null;
  if(operation.prose_approval&&!approval){await refresh();throw new Error(t('prose_approval.changed'))}
  if((!options.primary||operation.memory_review||approval)&&!await confirmDialog(confirmationText(operation)))return;
  if(options.signal?.aborted)throw new DOMException('Cancelled','AbortError');
  assertReadyDispatch(state,captured);
  const request={story_id:state.storyId,scene_id:mode==='prepare'?null:state.scene.id,mode,stage:stage||null,pause_after:document.querySelector('#pause-each')?.checked?['brief','draft','edit','memory']:[]};
  // The consent is for the preview the dialog showed, never for a later one (`scene` and `remaining` have none).
  if((mode==='edit_loop'||mode==='stage'&&stage==='memory')&&operation.memory_review)request.memory_approval=operation.memory_review.fingerprint;
  if(mode==='stage'&&stage==='draft'&&options.draft_variant==='outline')request.draft_variant='outline';  // SCENE-OUTLINE-S01
  // VALID-MEMORY-S10: the run covers the scenes the dialog named, by the plan it showed.
  if(mode==='rebuild_memory'){if(operation.memory_range)request.memory_until_scene_id=operation.memory_range.until_scene_id;if(operation.plan_fingerprint)request.memory_plan_fingerprint=operation.plan_fingerprint}
  // VALID-LINKS: the scene check names its scope; it has no stages to pause after.
  if(mode==='audit'){request.audit_scope=options.audit_scope||'scene';request.pause_after=[];if(operation.plan_fingerprint)request.audit_plan_fingerprint=operation.plan_fingerprint}
  // EDIT-LOOP-REVIEW: the run takes the limit the author confirmed, not a later settings value.
  if(usesEditorLoop){request.edit_workflow='loop';if(Number.isInteger(operation.edit_pass_limit))request.edit_pass_limit=operation.edit_pass_limit}
  if(mode==='edit_loop')Object.assign(request,selectedSource(options));
  request.budget_limit_usd=document.querySelector('#run-budget')?.value||null;
  const key='storygen.pending.'+(options.primary?tabId+'.':'')+JSON.stringify(request),storage=options.primary?sessionStorage:localStorage;let requestId=storage.getItem(key)||crypto.randomUUID();storage.setItem(key,requestId);
  if(options.signal?.aborted)throw new DOMException('Cancelled','AbortError');
  if(options.primary&&pendingPrimary())throw new Error(t('workspace.pending_unknown'));
  if(options.primary){if(!tabId||!setPendingPrimary({requestId,request,storageKey:key,cancelled:false}))throw new Error(t('workspace.storage_required'));options.signal?.addEventListener('abort',()=>{const pending=pendingPrimary();if(pending?.requestId===requestId)setPendingPrimary({...pending,cancelled:true})},{once:true})}
  let run;
  try{primaryPosting=!!options.primary;run=await api('/api/runs',json('POST',{request_id:requestId,request,...(approval?{prose_approval:approval}:{})}))}
  catch(error){
    const refused=error.status>=400&&error.status<500;
    if(refused&&(request.memory_approval||mode==='rebuild_memory'))scheduleReadiness();  // a refused consent: the preview on the page is out of date
    if(refused&&approval)await refresh().catch(()=>{});  // the links on the page are out of date
    if(options.primary){if(refused&&error.status!==408){setPendingPrimary(null);storage.removeItem(key);throw error}const found=(state.workspaceRun?.request_id===requestId?state.workspaceRun:null)||await reconcilePrimary().catch(()=>null);if(found){storage.removeItem(key);return found}throw new Error(t('workspace.pending_unknown'))}
    throw error;
  }
  finally{primaryPosting=false}
  storage.removeItem(key);await options.onCreated?.(run);if(options.primary)setPendingPrimary(null);
  if(approval)await refresh().catch(()=>{});  // the panel shows the confirmed prose at once, not when the run ends
  await follow(run,{reveal:true,scroll:!options.primary});return active;
}
controls.hidden=false;
function button(label,fn,operation=null,action=null){const wrapper=document.createElement('span');wrapper.className='run-action';const b=document.createElement('button'),hint=document.createElement('small');hint.id='run-reason-'+actions.length;b.className='secondary';uiText(b,"textContent",()=>(label));const item={button:b,hint,wrapper,operation,action,busy:false};actions.push(item);b.onclick=async()=>{const hadFocus=document.activeElement===b;item.busy=true;updateControls();if(hadFocus){wrapper.tabIndex=-1;wrapper.focus()}try{await fn()}catch(e){notice(e.message,'error')}finally{item.busy=false;updateControls();if(operation)scheduleReadiness()}};wrapper.append(b,hint);(document.querySelector('#run-actions')&&['pause','cancel','resume','repeat','accepted','chain'].includes(action)?document.querySelector('#run-actions'):controls).append(wrapper);updateControls();return wrapper}
button(liveLabel(()=>(t("m_4c7f8d65f750"))),()=>start('prepare'),'prepare');
for(const [stage,label] of labelEntries({get brief(){return t("m_27e8e3278f1a")},get draft(){return t("m_a0503ed62ae7")},get edit(){return t("m_c542d0ba7da5")},get memory(){return t("m_05c4218abe15")}})){
  if(stage==='edit')button(label,()=>start('edit_loop'),'edit_loop');
  else button(label,()=>start('stage',stage),stage);
}
button(liveLabel(()=>(t("m_3f2da413a47a"))),()=>start('scene'),'scene');button(liveLabel(()=>(t("m_9d2918521914"))),()=>start('remaining'),'remaining');
const pauseLabel=document.createElement('label');uiHTML(pauseLabel,"<input id=\"pause-each\" type=\"checkbox\"> <span data-i18n=\"m_991c0d0700bb\">Пауза після кожного етапу</span>",{});controls.append(pauseLabel);
button(liveLabel(()=>(t("m_03498e395a43"))),async()=>{if(active)draw(await api(`/api/runs/${active.id}/pause`,json('POST',{})))},null,'pause');
button(liveLabel(()=>(t("m_8b4c2025378a"))),async()=>{if(!active)return;const run=await api(`/api/runs/${active.id}/cancel`,json('POST',{}));/* DRAFT-CHAIN: the server stops the run the chain is at, maybe a later one */if(run.request?.draft_chain)await follow(run);else draw(run)},null,'cancel');cancelItem=actions.at(-1);
const resumeRun=repeat=>holdingPending(()=>resumeRunHeld(repeat));
async function resumeRunHeld(repeat){if(!active)return;const runId=active.id;await loadPending();const reason=operationReason(state,pendingReadiness,'resume')||auditResumeReason(pendingReadiness);if(reason)throw new Error(reason);const consent=operation=>factConfirmationText(operation)??confirmationText(operation),shown=consent(pendingReadiness),agreed=consent(withoutTypical(pendingReadiness)),finish=!repeat&&auditFinishable(pendingReadiness);/* nothing left to check: no call and no cost, so no consent */if(!finish&&!await confirmDialog((repeat?t("m_f126caaa8d97"):'')+shown))return;/* WORKSPACE-TRANSITION §4: the run and its consent are what the author confirmed; the buffer may move behind the dialog (a change made elsewhere), and every refusal after «Підтвердити» is said aloud */if(active?.id!==runId){notice(msg('run.preview_changed'),'warning');return}await loadPending();if(active?.id!==runId){notice(msg('run.preview_changed'),'warning');return}const after=operationReason(state,pendingReadiness,'resume');if(after){notice(after,'warning');return}if(consent(withoutTypical(pendingReadiness))!==agreed){notice(msg('run.preview_changed'),'warning');return}await follow(await api(`/api/runs/${runId}/resume`,json('POST',{repeat_interrupted:repeat})),{reveal:true})}
button(liveLabel(()=>(t("m_387c0a3209b9"))),()=>holdingPending(async()=>{
  await loadPending();
  const reason=operationReason(state,{ready:!!continuation,reason:t("m_46e01b57161e")},'accepted');if(reason)throw new Error(reason);
  const runId=active.id,body=continuation;
  const agreed=continuationText(withoutTypical(pendingReadiness));
  if(!await confirmDialog(continuationText(pendingReadiness)))return;
  // WORKSPACE-TRANSITION §4: as in resumeRun, the buffer is not compared; every refusal after «Підтвердити» is said aloud.
  const changed=()=>active?.id!==runId||JSON.stringify(continuation)!==JSON.stringify(body);
  if(changed()){notice(msg('run.preview_changed'),'warning');return}
  await loadPending();
  if(changed()){notice(msg('run.preview_changed'),'warning');return}
  const after=operationReason(state,{ready:!!continuation},'accepted');if(after){notice(after,'warning');return}
  if(continuationText(withoutTypical(pendingReadiness))!==agreed){notice(msg('run.preview_changed'),'warning');return}
  await follow(await api(`/api/runs/${runId}/continue-after-acceptance`,json('POST',body)),{reveal:true});
}),null,'accepted');
button(liveLabel(()=>(t("m_a50d268827d2"))),()=>resumeRun(false),null,'resume');
button(liveLabel(()=>(t("m_7a9c5a57576c"))),()=>resumeRun(true),null,'repeat');
button(liveLabel(()=>t('draft_chain.ui.continue')),async()=>{if(active)document.dispatchEvent(new CustomEvent('draft-chain-continue',{detail:active}))},null,'chain');
button(liveLabel(()=>(t("m_06461e7a38ad"))),()=>start('rebuild_memory'),'rebuild_memory');
button(liveLabel(()=>(t("m_e3b0d35990c3"))),async()=>{const runs=(await api(`/api/stories/${state.storyId}/runs`)).runs;if(runs.length)await follow(runs.at(-1))},null,'latest');
button(liveLabel(()=>(t("m_e1cb5a4ec579"))),async()=>{const runs=(await api(`/api/stories/${state.storyId}/runs`)).runs;const run=[...runs].reverse().find(r=>r.request.mode==='prepare'&&r.state==='completed');if(!run)throw new Error(t("m_f23e2e25e089"));const details=await api('/api/runs/'+run.id);const ref=details.attempts.at(-1).result_version_id;const proposal=(await api('/api/versions/'+ref)).text;const editor=document.querySelector('#editor');if(state.dirty)throw new Error(t("m_185b792f5bf8"));loadBuffer(state.scene,'blueprint',proposal);state.dirty=false;setMaterialLabel(()=>t("m_01a4fc472a1d"));document.querySelector('#save-text').disabled=true;updateControls()},null,'proposal');
button(liveLabel(()=>(t("m_d2193b81e0c3"))),async()=>{if(state.mode!=='blueprint')throw new Error(t("m_01a5baeeaa81"));const proposal=JSON.parse(textEditor.read()),revision=state.view.story.revision,sceneId=state.scene?.id,epoch=state.bufferEpoch,mode=state.mode;if(!await confirmDialog(t("m_7f8d04e5c78c")))return;if(state.saving||state.dirty||state.view.story.revision!==revision||state.scene?.id!==sceneId||state.bufferEpoch!==epoch||state.mode!==mode){notice(msg('workspace.changed_behind_dialog'),'warning');return}await api(`/api/stories/${state.storyId}/blueprint/apply`,json('POST',{proposal,expected_revision:revision}));if(state.scene?.id===sceneId&&state.bufferEpoch===epoch&&state.mode===mode)state.dirty=false;await refresh();notice(msg("m_646d341468c4"))},null,'apply');
scheduleReadiness();
api(`/api/stories/${state.storyId}/runs`).then(result=>{if(result.runs.length)follow(result.runs.at(-1)).catch(e=>notice(e.message,'error'))}).catch(e=>notice(e.message,'error'));
let reconciling=false;
state.workspacePending=pendingPrimary();
setInterval(async()=>{if(!pendingPrimary()||reconciling||primaryPosting)return;reconciling=true;try{await reconcilePrimary()}catch{}finally{reconciling=false}},5000);
if(pendingPrimary())void reconcilePrimary().catch(()=>{});

registerWorkspaceCommand('run',async options=>{try{return await start(options.mode,options.stage,options)}catch(error){if(error.name!=='AbortError')document.dispatchEvent(new CustomEvent('workspace-operation-error',{detail:{stage:options.mode==='edit_loop'?'edit':options.stage||options.mode,message:error.message}}));throw error}finally{if(extraControls?.open)scheduleReadiness()}});
registerWorkspaceCommand('refresh-readiness',loadReadiness);
registerWorkspaceCommand('resume-run',async run=>{if(revealBlocked(active,run))throw new Error(t('book_validation.other_run_active'));if(active?.id!==run.id)await follow(run,{reveal:true});if(active?.id!==run.id)throw new Error(t('book_validation.other_run_active'));await resumeRun(false)});
registerWorkspaceCommand('cancel-run',async id=>{const run=await api(`/api/runs/${id}/cancel`,json('POST',{}));if(active?.id===id)draw(run);return run});
registerWorkspaceCommand('cancel-pending',async()=>{const pending=pendingPrimary();if(!pending)return;setPendingPrimary({...pending,cancelled:true});return reconcilePrimary()});
