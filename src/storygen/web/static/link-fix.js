import {t,uiText,diagnostic} from './i18n.js';
import {operationReason,freeRun,freeCallsText} from './run-readiness.js';
import {showDiagnostic} from './role-settings-link.js';
// CONSISTENCY-FIX: the dialog «Виправити автоматично» of a link of the open scene. The preview writes nothing and calls no
// model; a start sends the fingerprint of the preview shown and the findings the author left ticked. After any 409 the
// preview is read again: a refused queue may have left the prepared draft behind.

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const STALE=['link_fix.server.plan_changed','link_fix.server.link_changed'];
const ROLE={brief:'m_38c94c25c4af',prose:'m_75515c07207a'};

// The lines of the preview, each a function of the current language. `hasDraft`: the scene has a draft the copy of the prose replaces.
export function fixLines(plan,link,{hasDraft=false}={}){
  const lines=[],say=(key,params={})=>lines.push(()=>t(key,params)),cost=plan.cost||{};
  if(plan.model)lines.push(()=>t('fact_run.ui.model',{p0:t(ROLE[link]),p1:`${plan.model.provider} / ${plan.model.model}`}));
  if(!plan.ready)return lines;
  if(link==='brief')say('link_fix.ui.brief_waits');
  else{
    say(plan.copies_prose?'link_fix.ui.copies_prose':'link_fix.ui.same_draft');
    if(plan.copies_prose&&hasDraft)say('literary.ui.keeps_draft');
    if(plan.draft_newer)say('link_fix.ui.draft_newer');
    if(plan.kept_comments)say('link_fix.ui.kept_comments',{p0:plan.kept_comments});
    if(plan.kept_general)say('link_fix.ui.kept_general',{p0:plan.kept_general});
    say('link_fix.ui.prose_waits');
  }
  for(const warning of plan.warnings||[])lines.push(()=>diagnostic(warning));
  if(freeRun(cost,[plan.model]))lines.push(()=>freeCallsText(plan.calls));
  else if(cost.total_usd==null)lines.push(()=>cost.reason?t('fact_run.ui.cost_unknown_reason',{p0:plan.calls,p1:diagnostic(cost.reason)}):t('fact_run.ui.cost_unknown',{p0:plan.calls}));
  else say('fact_run.ui.cost_bound',{p0:plan.calls,p1:cost.total_usd});
  say('fact_run.ui.irreversible');
  return lines;
}

export function installLinkFix({api,json,notice,refresh,document,state,restoreFocus=()=>{}}){
  const dialog=document.querySelector('#link-fix-dialog');
  if(!dialog)return {open(){}};
  const part=name=>document.querySelector('#link-fix-'+name),intro=part('intro'),items=part('items'),lostBox=part('lost'),lostList=part('lost-list'),
    consent=part('consent'),lines=part('lines'),reasonNode=part('reason'),status=part('status'),submit=part('submit'),cancel=part('cancel');
  let target=null,plan=null,boxes=[],requestId=null,loading=false,busy=false,epoch=0;
  const say=render=>uiText(status,'textContent',render||(()=>''));
  const add=(parent,tag,render,className='')=>{
    const node=document.createElement(tag);if(className)node.className=className;
    if(typeof render==='function')uiText(node,'textContent',render);else node.textContent=render;
    parent.append(node);return node;
  };
  const running=()=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>ACTIVE.has(run?.state));
  const selected=()=>boxes.filter(({box})=>box.checked).map(({index})=>index);
  const blocked=()=>!plan?'':running()?t('fact_run.ui.run_active'):operationReason(state,plan)||
    (selected().length?'':t('link_fix.ui.choose'))||(plan.lost_comments?.length&&!consent.checked?t('link_fix.ui.consent_first'):'');
  function sync(){
    const reason=blocked();
    submit.disabled=busy||loading||!plan||!!reason;
    for(const input of [consent,...boxes.map(({box})=>box)])input.disabled=busy;
    dialog.setAttribute('aria-busy',String(busy||loading));
    reasonNode.hidden=!reason;
    if(!reason)uiText(reasonNode,'textContent',()=>'');
    else if(plan.ready)uiText(reasonNode,'textContent',()=>blocked());
    else showDiagnostic(reasonNode,reason,state.storyId,document);
  }
  function clear(){plan=null;boxes=[];requestId=null;consent.checked=false;lostBox.hidden=true;for(const node of [items,lostList,lines])node.replaceChildren()}
  // The findings, quotes and instructions are the words of the model and the author: text, never localized.
  function draw(dropped){
    boxes=plan.items.map(item=>{
      const row=add(items,'li',''),label=add(row,'label','','checkbox'),box=document.createElement('input');
      box.type='checkbox';box.checked=!dropped.has(item.text);box.addEventListener('change',sync);
      label.append(box);add(label,'span',item.text);
      if(item.quote)add(row,'blockquote',item.quote);
      if(item.place==='general')add(row,'p',()=>t('link_fix.ui.general'),'muted');
      return {index:item.index,text:item.text,box};
    });
    for(const comment of plan.lost_comments||[]){const row=add(lostList,'li','');add(row,'span',comment.instruction);add(row,'blockquote',comment.quote)}
    lostBox.hidden=!plan.lost_comments?.length;
    for(const line of fixLines(plan,target.link,{hasDraft:!!state.scene?.heads?.draft}))add(lines,'p',line);
  }
  async function load(message=null){
    const ask=++epoch,dropped=new Set(boxes.filter(({box})=>!box.checked).map(({text})=>text));
    clear();loading=true;say(message||(()=>t('fact_run.ui.loading')));sync();
    try{
      const result=await api(`/api/scenes/${target.sceneId}/links/${target.link}/fix/preview`,json('POST',{fingerprint:target.fingerprint}));
      if(ask!==epoch)return;
      plan=result;requestId=crypto.randomUUID();draw(dropped);
      if(!message)say(null);
    }catch(error){if(ask===epoch)say(()=>diagnostic(error.message))}
    finally{if(ask===epoch){loading=false;sync()}}
  }
  async function start(){
    if(!plan||submit.disabled)return;
    if(blocked()){sync();return}
    const {sceneId,link}=target;
    busy=true;say(null);sync();
    try{
      const run=await api(`/api/scenes/${sceneId}/links/${link}/fix`,json('POST',{request_id:requestId,plan_fingerprint:plan.plan_fingerprint,
        selected:selected(),drop_lost_comments:consent.checked}));
      dialog.close();
      document.dispatchEvent(new CustomEvent('run-reveal',{detail:run}));
      await reread(link);
    }catch(error){
      busy=false;
      const text=diagnostic(error.message),changed=error.status===409&&STALE.some(key=>text===t(key));
      if(error.status===409)await reread(link);
      if(!dialog.open)notice(error.message,'error');
      else if(error.status===409)await load(()=>changed?t('fact_run.ui.stale'):diagnostic(error.message));
      else say(()=>diagnostic(error.message));
    }finally{busy=false;sync()}
  }
  // The start wrote the draft and its comments: the page reads both again, even when only the comments are new.
  async function reread(link){
    try{await refresh()}catch(error){notice(error.message,'error')}
    if(link==='prose')document.dispatchEvent(new CustomEvent('draft-comments-changed'));
  }
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  consent.addEventListener('change',sync);
  dialog.addEventListener('close',()=>{epoch++;loading=false;clear();say(null);sync();restoreFocus()});
  for(const event of ['workspace-run-state','workspace-run-pending','workspace-readiness','editor-state-changed'])document.addEventListener(event,()=>{if(dialog.open)sync()});
  return {open({link,fingerprint}){
    if(dialog.open||busy||!state.scene)return;
    target={sceneId:state.scene.id,link,fingerprint};boxes=[];
    uiText(intro,'textContent',()=>t('link_fix.ui.intro_'+link));
    dialog.showModal();void load();
  }};
}
