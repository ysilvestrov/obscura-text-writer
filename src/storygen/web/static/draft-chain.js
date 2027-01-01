import {t,uiText,diagnostic} from './i18n.js';
import {operationReason,freeRun,materialLoadReason} from './run-readiness.js';
import {callsAndCostText} from './amounts.js';
import {showDiagnostic} from './role-settings-link.js';
import {noteList} from './literary-run.js';
import {invokeWorkspaceCommand} from './workspace-commands.js';
// DRAFT-CHAIN: «Чернетка з вичиткою» — four ordinary runs the server starts one after another. The dialog shows what the author
// agrees to (the steps left, the calls, the bound) and starts or continues the chain with the fingerprint shown. The run row
// (runs.js) follows the chain from run to run; what it says about the chain is decided here.

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const STEPS=['draft','edit','literary','rewrite'];
const running=state=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>ACTIVE.has(run?.state));

// Why the menu item cannot open the dialog now; an unsaved brief is no reason, it is saved first.
export function chainBlocked(state){
  return materialLoadReason(state)||(running(state)?t('m_9fafcde1c64a'):state?.saving?t('m_cbac60d6d919'):state?.pendingBrief?t('brief.accept_first'):'');
}

// «Чернетка з вичиткою: крок 2 із 4», or '' for a run of its own.
export function chainStepText(run){
  const step=STEPS.indexOf(run?.request?.draft_chain?.step)+1;
  return step?t('draft_chain.ui.step',{p0:step,p1:STEPS.length}):'';
}
// The run is over and the server has not yet said what follows: the page keeps following it.
export const chainPending=chain=>!!chain&&!chain.next_run_id&&!chain.stopped&&!chain.done;

// The lines of a preview, each a function of the current language.
export function chainPlanLines(plan){
  const lines=[],steps=plan.steps||[];
  for(const {step,provider,model} of steps)lines.push(()=>t('draft_chain.ui.step_'+step,{p0:STEPS.indexOf(step)+1,p1:`${provider} / ${model}`}));
  if(plan.retries_step)lines.push(()=>t('draft_chain.ui.retries',{p0:STEPS.indexOf(plan.retries_step)+1}));
  if(steps.some(({step})=>step==='literary'))lines.push(()=>t('draft_chain.ui.no_notes_step'));
  if(plan.replaces_prose)lines.push(()=>t('draft_chain.ui.replaces_prose'));
  for(const text of plan.warnings||[])lines.push(()=>diagnostic(text));
  lines.push(()=>callsAndCostText(plan.calls,plan.cost,freeRun(plan.cost,steps)));
  return lines;
}

// What the run row says about a chain that ended or stopped; null while it goes on. The error of the run itself has its own line.
export function chainMessage(run,chain){
  if(chain?.done)return ()=>chain.done.notes?t('draft_chain.ui.done',{p0:chain.done.notes}):t('draft_chain.ui.done_no_notes');
  const reason=chain?.stopped?.reason;
  return reason&&reason!==run.error?()=>t('draft_chain.ui.stopped',{p0:diagnostic(reason)}):null;
}
export function chainResult(run,chain,document=globalThis.document){
  const message=chainMessage(run,chain);
  if(!message)return null;
  const box=document.createElement('div'),line=document.createElement('p');box.className='run-chain';
  uiText(line,'textContent',message);box.append(line);
  if(!chain.done)return box;
  const link=document.createElement('a');link.href=`/stories/${encodeURIComponent(run.story_id)}?${new URLSearchParams({scene:run.request.scene_id,material:'draft'})}`;
  uiText(link,'textContent',()=>t('literary.ui.open_draft'));box.append(link);
  const left=chain.done.unplaced;
  if(left.length&&run.request.mode!=='literary'){  // the row of the review itself lists them
    const rest=document.createElement('div'),title=document.createElement('p');rest.className='run-detail literary-result';
    uiText(title,'textContent',()=>t('literary.ui.unplaced',{p0:left.length}));rest.append(title,noteList(left,document));box.append(rest);
  }
  return box;
}

export function installDraftChain({api,json,notice,document,state}){
  const dialog=document.querySelector('#draft-chain-dialog');
  if(!dialog||!state.storyId)return;
  const part=name=>document.querySelector('#draft-chain-'+name);
  const title=part('title'),subject=part('scene'),lines=part('lines'),reasonNode=part('reason'),status=part('status'),submit=part('submit'),cancel=part('cancel');
  // `run`: the stopped run whose chain goes on; null starts a new one. `requestId` stays for the repeat of a lost answer.
  let sceneId=null,run=null,plan=null,loading=false,busy=false,epoch=0,requestId=null;
  const base=()=>run?`/api/runs/${encodeURIComponent(run.id)}/draft-chain`:`/api/scenes/${encodeURIComponent(sceneId)}/draft-chain`;
  const say=render=>uiText(status,'textContent',render||(()=>''));
  const blocked=()=>!plan?'':running(state)?t('fact_run.ui.run_active'):operationReason(state,plan);
  function sync(){
    const reason=blocked();
    submit.disabled=busy||loading||!plan||!!reason;
    dialog.setAttribute('aria-busy',String(busy||loading));
    reasonNode.hidden=!reason;
    if(!reason)uiText(reasonNode,'textContent',()=>'');
    else if(plan.ready)uiText(reasonNode,'textContent',()=>blocked());
    else showDiagnostic(reasonNode,reason,state.storyId,document);
  }
  async function load(message=null){
    const ask=++epoch;
    plan=null;loading=true;lines.replaceChildren();say(message||(()=>t('fact_run.ui.loading')));sync();
    try{
      const result=await api(base()+'/preview');
      if(ask!==epoch)return;
      plan=result;
      for(const line of [...chainPlanLines(plan),...(run?[]:[()=>t('fact_run.ui.irreversible')])]){const row=document.createElement('p');uiText(row,'textContent',line);lines.append(row)}
      if(!message)say(null);
    }catch(error){if(ask===epoch)say(()=>diagnostic(error.message))}
    finally{if(ask===epoch){loading=false;sync()}}
  }
  function open(scene,stopped=null){
    if(dialog.open||busy)return;
    sceneId=scene;run=stopped;requestId=crypto.randomUUID();
    uiText(title,'textContent',()=>t(stopped?'draft_chain.ui.continue':'draft_chain.ui.title'));
    uiText(submit,'textContent',()=>t(stopped?'m_a50d268827d2':'draft_chain.ui.start'));
    uiText(subject,'textContent',()=>{const shown=(state.view?.scenes||[]).find(item=>item.id===scene);return shown?t('m_90d9f38d6edc',{p0:shown.position+1,p1:shown.title}):''});
    dialog.showModal();
    void load();
  }
  async function start(){
    if(!plan||submit.disabled)return;
    if(blocked()){sync();return}
    const body={plan_fingerprint:plan.plan_fingerprint,...(run?{}:{request_id:requestId})};busy=true;say(null);sync();
    try{
      const started=await api(base()+(run?'/continue':''),json('POST',body));
      dialog.close();
      document.dispatchEvent(new CustomEvent('draft-chain-started',{detail:started}));
    }catch(error){
      busy=false;
      // The plan changed after the preview: read it again; the author starts after checking it.
      if(error.status===409&&diagnostic(error.message)===t('draft_chain.server.plan_changed')){await load(()=>t('fact_run.ui.stale'));return}
      say(()=>diagnostic(error.message));
    }finally{busy=false;sync()}
  }
  document.addEventListener('draft-chain-open',async()=>{
    const scene=state.scene;if(!scene||chainBlocked(state))return;
    try{
      if(state.dirty)await invokeWorkspaceCommand('save');
      if(!state.dirty&&state.scene?.id===scene.id)open(scene.id);
    }catch(error){notice(error.message,'error')}
  });
  document.addEventListener('draft-chain-continue',event=>open(event.detail.request.scene_id,event.detail));
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  // Escape while the start is on its way would hide its refusal.
  dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault()});
  dialog.addEventListener('close',()=>{epoch++;plan=null;loading=false;lines.replaceChildren();say(null);sync()});
  for(const event of ['workspace-run-state','workspace-run-pending','workspace-readiness','editor-state-changed'])document.addEventListener(event,()=>{if(dialog.open)sync()});
}
