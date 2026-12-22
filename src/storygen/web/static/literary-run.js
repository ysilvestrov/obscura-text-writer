import {t,uiText,diagnostic} from './i18n.js';
import {operationReason,freeRun,freeCallsText} from './run-readiness.js';
import {showDiagnostic} from './role-settings-link.js';
// LITERARY-EDITOR: the dialog previews and starts the review of the open scene. The preview calls no model; nothing starts
// without «Запустити», which sends the fingerprint of the preview shown. A 409 for a changed plan reads the preview again
// and asks the author to check it. The run lives in the run row, which also shows what the review left (`literaryResult`).

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);

// The lines of the preview (`hasDraft`: the scene has a draft the copy of the prose would replace), each a function of the current language.
export function previewLines(plan,hasDraft=false){
  const lines=[],say=(key,params={})=>lines.push(()=>t(key,params)),cost=plan.cost||{},scene=plan.scenes?.[0];
  if(plan.model)lines.push(()=>t('fact_run.ui.model',{p0:t('role.literary'),p1:`${plan.model.provider} / ${plan.model.model}`}));
  if(!scene)return lines;
  say('literary.ui.reads_'+scene.source);
  if(scene.texts.length>1)say('literary.ui.earlier',{p0:scene.texts.length-1});
  if(scene.dropped)say('literary.ui.dropped_scenes',{p0:scene.dropped});
  say('literary.ui.writes_'+scene.source);
  if(scene.source==='prose'&&hasDraft)say('literary.ui.keeps_draft');
  say('literary.ui.replaces');
  say('literary.ui.wait');
  if(freeRun(plan.cost,[plan.model]))lines.push(()=>freeCallsText(plan.calls));
  else if(cost.total_usd==null)lines.push(()=>cost.reason?t('fact_run.ui.cost_unknown_reason',{p0:plan.calls,p1:diagnostic(cost.reason)}):t('fact_run.ui.cost_unknown',{p0:plan.calls}));
  else say('fact_run.ui.cost',{p0:plan.calls,p1:cost.total_usd,p2:cost.typical_usd});
  say('fact_run.ui.irreversible');
  return lines;
}

// What a run left, scene by scene: lines and reasons are functions of the current language, notes are the model's text.
export function resultLines(checkpoint){
  return (checkpoint?.results||[]).map(result=>{
    const lines=[],say=(key,p0)=>lines.push(()=>t(key,{p0}));
    if(result.skipped){lines.push(()=>t('literary.ui.not_reviewed',{p0:diagnostic(result.skipped)}));return {scene_id:result.scene_id,link:false,lines,notes:[]}}
    if(result.placed)say('literary.ui.placed',result.placed);
    if(result.created_draft)say('literary.ui.created_draft');
    if(result.dropped)say('literary.ui.over_limits',result.dropped);
    if(result.unplaced.length)say('literary.ui.unplaced',result.unplaced.length);
    if(!lines.length)say('literary.ui.no_notes');
    if(result.earlier_dropped)say('literary.ui.reviewed_without',result.earlier_dropped);
    const notes=result.unplaced.map(({title,comment,quotes,reason,scene})=>({title,comment,quotes:quotes.map(quote=>quote.text),reason:()=>t('literary.ui.unplaced_'+reason,{p0:scene})}));
    return {scene_id:result.scene_id,link:!!result.version_id,lines,notes};
  });
}

// The summary in the run row, or null for another run or one without results yet.
export function literaryResult(run,document=globalThis.document){
  const results=run?.request?.mode==='literary'?resultLines(run.checkpoint):[];
  if(!results.length)return null;
  const box=document.createElement('div');box.className='run-detail literary-result';
  const add=(parent,tag,render,className='')=>{const node=document.createElement(tag);if(className)node.className=className;if(typeof render==='function')uiText(node,'textContent',render);else node.textContent=render;parent.append(node);return node};
  for(const result of results){
    for(const line of result.lines)add(box,'p',line);
    if(result.link){
      const link=add(box,'a',()=>t('literary.ui.open_draft'));
      link.href=`/stories/${encodeURIComponent(run.story_id)}?${new URLSearchParams({scene:result.scene_id,material:'draft'})}`;
    }
    if(!result.notes.length)continue;
    const list=document.createElement('ul');
    for(const note of result.notes){
      const row=document.createElement('li');
      add(row,'strong',note.title);add(row,'p',note.reason,'muted');
      for(const quote of note.quotes)add(row,'blockquote',quote);
      add(row,'p',note.comment);list.append(row);
    }
    box.append(list);
  }
  return box;
}

export function installLiteraryRun({api,json,notice,refresh,document,state}){
  const dialog=document.querySelector('#literary-run-dialog');
  if(!dialog||!state.storyId)return;
  const part=name=>document.querySelector('#literary-run-'+name),item=document.querySelector('#story-menu-literary'),toggle=document.querySelector('#story-menu-toggle');
  const sceneName=part('scene'),choice=part('source'),radios={draft:part('draft'),prose:part('prose')},lines=part('lines'),
    reasonNode=part('reason'),status=part('status'),submit=part('submit'),cancel=part('cancel');
  const storyPath=`/api/stories/${encodeURIComponent(state.storyId)}`,seen=new Set();
  let scene=null,source=null,plan=null,loading=false,busy=false,epoch=0;
  const say=render=>uiText(status,'textContent',render||(()=>''));
  const running=()=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>ACTIVE.has(run?.state));
  const blocked=()=>!plan?'':running()?t('fact_run.ui.run_active'):operationReason(state,plan);

  function renderMenu(){
    const view=state.view,readOnly=view?.long_prose===false&&(view?.book_structure?.kind==='structured'||!!view?.story?.series_id);
    if(item)item.hidden=readOnly||!!view?.story?.series_bible||!(state.scene?.heads?.draft||state.scene?.heads?.prose);
  }
  function sync(){
    const reason=blocked();
    submit.disabled=busy||loading||!plan||!!reason;
    radios.draft.disabled=radios.prose.disabled=busy;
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
      const result=await api(`${storyPath}/literary-review/preview?${new URLSearchParams({scene_id:scene.id,...(source?{source}:{})})}`);
      if(ask!==epoch)return;
      plan=result;
      const read=source||plan.scenes[0]?.source;
      for(const [head,radio] of Object.entries(radios))radio.checked=head===read;
      for(const line of previewLines(plan,!!scene.heads?.draft)){const row=document.createElement('p');uiText(row,'textContent',line);lines.append(row)}
      if(!message)say(null);
    }catch(error){if(ask===epoch)say(()=>diagnostic(error.message))}
    finally{if(ask===epoch){loading=false;sync()}}
  }
  function open(){
    if(dialog.open||busy||!state.scene)return;
    scene=state.scene;source=null;
    sceneName.textContent=`${scene.position+1}. ${scene.title}`;  // author text, never localized
    choice.hidden=!(scene.heads?.draft&&scene.heads?.prose);
    radios.draft.checked=radios.prose.checked=false;
    dialog.showModal();item?.setAttribute('aria-expanded','true');
    void load();
  }
  async function start(){
    if(!plan||submit.disabled)return;
    if(blocked()){sync();return}
    const fingerprint=plan.plan_fingerprint;busy=true;say(null);sync();
    try{
      const request={story_id:state.storyId,mode:'literary',scene_id:scene.id,...(source?{literary_source:source}:{}),
        literary_plan_fingerprint:fingerprint,budget_limit_usd:document.querySelector('#run-budget')?.value||null};
      const run=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request}));
      dialog.close();
      document.dispatchEvent(new CustomEvent('run-reveal',{detail:run}));
      try{await refresh()}catch(error){notice(error.message,'error')}
    }catch(error){
      busy=false;
      // The plan changed after the preview: read it again; the author starts after checking it.
      if(error.status===409&&diagnostic(error.message)===t('literary.server.plan_changed')){if(dialog.open)await load(()=>t('fact_run.ui.stale'));return}
      if(dialog.open)say(()=>diagnostic(error.message));else notice(error.message,'error');
    }finally{busy=false;sync()}
  }
  item?.addEventListener('click',open);
  for(const [head,radio] of Object.entries(radios))radio.addEventListener('change',()=>{source=head;void load()});
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{epoch++;plan=null;loading=false;lines.replaceChildren();say(null);sync();item?.setAttribute('aria-expanded','false');toggle?.focus()});
  for(const event of ['story-refreshed','scene-selected'])document.addEventListener(event,renderMenu);
  for(const event of ['workspace-run-state','workspace-run-pending','workspace-readiness','editor-state-changed'])document.addEventListener(event,()=>{if(dialog.open)sync()});
  // Notes on an unchanged draft are a new revision of its comments only: no version tells the open draft to read them again.
  document.addEventListener('workspace-run-state',event=>{
    const run=event.detail;if(run?.request?.mode!=='literary')return;
    if(ACTIVE.has(run.state))seen.add(run.id);
    else if(seen.delete(run.id))document.dispatchEvent(new CustomEvent('draft-comments-changed'));
  });
  if(state.view)renderMenu();
}
