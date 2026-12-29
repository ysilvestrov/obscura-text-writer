import {t,uiText,diagnostic} from './i18n.js';
import {operationReason,freeRun} from './run-readiness.js';
import {callCount,moneyValue,callsAndCostText} from './amounts.js';
import {showDiagnostic} from './role-settings-link.js';
// LITERARY-EDITOR: the dialog previews and starts the review of the open scene or of the whole book. The preview calls no model; nothing starts
// without «Запустити», which sends the fingerprint of the preview shown. A 409 for a changed plan reads the preview again
// and asks the author to check it. The run lives in the run row, which also shows what the review left (`literaryResult`).

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);

const sceneName=scene=>`${scene.position+1}. ${scene.title}`;  // author text, never localized

// Scenes that are not read, by reason: a book may have dozens without a text.
function skippedLines(plan,scenes){
  const groups=new Map(),numbers=new Map(scenes.map(scene=>[scene.id,scene.position+1]));
  for(const {scene_id,reason} of plan.skipped||[])groups.set(reason,[...(groups.get(reason)||[]),numbers.get(scene_id)??'?']);
  return [...groups].map(([reason,list])=>()=>t('literary.ui.skipped',{p0:list.join(', '),p1:diagnostic(reason)}));
}

// The lines of the preview, each a function of the current language. `hasDraft`: the reviewed scene has a draft the copy of
// the prose would replace; `scenes`: the scenes of the book.
export function previewLines(plan,{hasDraft=false,scenes=[],book=plan.reading!=null}={}){
  const lines=[],say=(key,params={})=>lines.push(()=>t(key,params)),cost=plan.cost||{},scene=plan.scenes?.[0],repeats=plan.scope==='repeats';
  // What the requests have of the earlier books of the series; null — there is nothing to have.
  const series=state=>{if(state)say(state==='left_out'?'literary.ui.series_left_out':'literary.ui.series')};
  if(plan.model)lines.push(()=>t('fact_run.ui.model',{p0:t('role.literary'),p1:`${plan.model.provider} / ${plan.model.model}`}));
  if(!scene)return book?[...lines,...skippedLines(plan,scenes)]:lines;
  if(repeats)say('literary.ui.repeats_free');
  if(book){
    if(repeats)say('literary.ui.book_repeats',{p0:plan.scenes.length});
    else say('literary.ui.book_'+plan.reading,{p0:plan.scenes.length});
    const cut=plan.scenes.filter(row=>row.dropped);
    if(cut.length)say('literary.ui.book_dropped',{p0:cut.length,p1:Math.max(...cut.map(row=>row.dropped))});
    if(plan.reading==='book')series(plan.series);
    else{
      const left=plan.scenes.filter(row=>row.series==='left_out').length;
      if(plan.scenes.some(row=>row.series&&row.series!=='left_out'))series('block');
      if(left)say('literary.ui.series_left_out_book',{p0:left});
    }
    lines.push(...skippedLines(plan,scenes));
    say(repeats?'literary.ui.repeats_writes_book':'literary.ui.writes_book');
    say(repeats?'literary.ui.repeats_replaces':plan.reading==='book'?'literary.ui.replaces_whole':'literary.ui.replaces_book');
    if(!repeats)say('literary.ui.wait_book');
  }else{
    const earlier=Object.keys(plan.versions).length-1;
    if(!repeats)say('literary.ui.reads_'+scene.source);
    if(earlier)say('literary.ui.earlier',{p0:earlier});
    if(scene.dropped)say('literary.ui.dropped_scenes',{p0:scene.dropped});
    series(scene.series);
    say((repeats?'literary.ui.repeats_writes_':'literary.ui.writes_')+scene.source);
    if(scene.source==='prose'&&hasDraft)say('literary.ui.keeps_draft');
    say(repeats?'literary.ui.repeats_replaces':'literary.ui.replaces');
    if(!repeats)say('literary.ui.wait');
  }
  if(plan.overview.included){
    say(book?'literary.ui.overview_replaces':'literary.ui.overview_writes');
    if(plan.overview.series==='left_out')say('literary.ui.overview_series_left_out');
    if(callCount(plan.calls)&&moneyValue(cost.total_usd)!==null)say('literary.ui.overview_cost');
  }
  if(plan.overview.reason)lines.push(()=>t('literary.ui.overview_reason',{p0:diagnostic(plan.overview.reason)}));
  if(!repeats){
    lines.push(()=>callsAndCostText(plan.calls,plan.cost,freeRun(plan.cost,[plan.model])));
    say('literary.ui.retry');
  }
  say('fact_run.ui.irreversible');
  return lines;
}

const unplacedNote=({title,comment,quotes,reason,scene})=>({title,comment,quotes:quotes.map(quote=>quote.text),reason:()=>t('literary.ui.unplaced_'+reason,{p0:scene})});
function notesNode(notes,document){
  const list=document.createElement('ul');
  const add=(row,tag,value,className='')=>{const node=document.createElement(tag);if(className)node.className=className;if(typeof value==='function')uiText(node,'textContent',value);else node.textContent=value;row.append(node)};
  for(const note of notes){
    const row=document.createElement('li');
    add(row,'strong',note.title);add(row,'p',note.reason,'muted');
    for(const quote of note.quotes)add(row,'blockquote',quote);
    add(row,'p',note.comment);list.append(row);
  }
  return list;
}
// The full text of the notes that did not become comments, as the server recorded them.
export const noteList=(unplaced,document)=>notesNode(unplaced.map(unplacedNote),document);

// What a run left, step by step: titles, lines and reasons are functions of the current language, notes are the model's text.
// A run of one scene has no title; the step of the whole book is followed by the scenes it wrote into.
export function resultLines(checkpoint,{scenes=[],scope='all'}={}){
  const results=checkpoint?.results||[],named=results.length>1||results[0]?.step==='book',known=new Map(scenes.map(scene=>[scene.id,scene]));
  // A note of one scene may stand in the draft of another: that scene gets the link, too.
  const written=new Set(results.flatMap(result=>result.step==='book'?[]:Object.keys(result.scenes||{})));
  const title=id=>()=>known.has(id)?sceneName(known.get(id)):t('literary.ui.scene_gone');
  return results.flatMap(result=>{
    const lines=[],book=result.step==='book',say=(key,p0)=>lines.push(()=>t(key,{p0})),many=book?'_book':'';
    const row={scene_id:result.scene_id,title:book?()=>t('literary.ui.whole_book'):named?title(result.scene_id):null,link:!!result.version_id||written.has(result.scene_id),lines,notes:[]};
    if(result.skipped){lines.push(()=>t((result.retried?'literary.ui.retry_failed':'literary.ui.not_reviewed')+many,{p0:diagnostic(result.skipped)}));return [row]}
    const parts=result.scenes||{},others=book?[]:Object.keys(parts).filter(id=>id!==result.scene_id);
    const own=others.length?parts[result.scene_id]?.placed||0:result.placed;
    if(own)say('literary.ui.placed'+many,own);
    if(others.length)lines.push(()=>t('literary.ui.placed_elsewhere',{p0:others.map(id=>known.get(id)).filter(Boolean).map(scene=>scene.position+1).sort((a,b)=>a-b).join(', ')}));
    if(result.repeats)say('literary.ui.repeats'+many,result.repeats);
    if(result.created_draft)say('literary.ui.created_draft');
    if(result.dropped)say('literary.ui.over_limits',result.dropped);
    if(result.repeats_dropped)say('literary.ui.repeats_dropped',result.repeats_dropped);
    if(result.unplaced.length)say('literary.ui.unplaced',result.unplaced.length);
    if(!lines.length)say(scope==='repeats'?'literary.ui.no_repeats':'literary.ui.no_notes');
    if(result.earlier_dropped)say('literary.ui.reviewed_without',result.earlier_dropped);
    if(result.series==='left_out')say('literary.ui.series_left_out');
    row.notes=result.unplaced.map(unplacedNote);
    return [row,...Object.entries(book?parts:{}).map(([id,part])=>({scene_id:id,title:title(id),link:true,notes:[],lines:[
      ...(part.placed?[()=>t('literary.ui.placed',{p0:part.placed})]:[]),...(part.repeats?[()=>t('literary.ui.repeats',{p0:part.repeats})]:[]),
      ...(part.created_draft?[()=>t('literary.ui.created_draft')]:[])]}))];
  });
}

// The summary in the run row, or null for another run or one without results yet.
export function literaryResult(run,document=globalThis.document,scenes=[]){
  const results=run?.request?.mode==='literary'?resultLines(run.checkpoint,{scenes,scope:run.request.literary_scope}):[];
  if(!results.length)return null;
  const box=document.createElement('div');box.className='run-detail literary-result';
  const add=(parent,tag,render,className='')=>{const node=document.createElement(tag);if(className)node.className=className;if(typeof render==='function')uiText(node,'textContent',render);else node.textContent=render;parent.append(node);return node};
  const open=(parent,result,render)=>{const link=add(parent,'a',render);link.href=`/stories/${encodeURIComponent(run.story_id)}?${new URLSearchParams({scene:result.scene_id,material:'draft'})}`};
  for(const result of results){
    if(result.title){
      const head=document.createElement('p');head.className='literary-result-title';box.append(head);
      if(result.link)open(head,result,result.title);else add(head,'strong',result.title);
      const text=add(box,'p',()=>result.lines.map(line=>line()).join(' '));text.className='literary-result-line';
    }else{
      for(const line of result.lines)add(box,'p',line);
      if(result.link)open(box,result,()=>t('literary.ui.open_draft'));
    }
    if(!result.notes.length)continue;
    box.append(notesNode(result.notes,document));
  }
  return box;
}

export function installLiteraryRun({api,json,notice,refresh,document,state}){
  const dialog=document.querySelector('#literary-run-dialog');
  if(!dialog||!state.storyId)return;
  const part=name=>document.querySelector('#literary-run-'+name),item=document.querySelector('#story-menu-literary'),bookItem=document.querySelector('#story-menu-literary-book'),toggle=document.querySelector('#story-menu-toggle');
  const subject=part('scene'),choice=part('source'),radios={draft:part('draft'),prose:part('prose')},scopes={all:part('model'),repeats:part('repeats')},
    readings={scenes:part('scenes'),book:part('book')},readingBox=part('reading'),overview=part('overview'),overviewBox=part('overview-label'),lines=part('lines'),
    reasonNode=part('reason'),status=part('status'),submit=part('submit'),cancel=part('cancel');
  const storyPath=`/api/stories/${encodeURIComponent(state.storyId)}`,seen=new Set();
  // `scene` null is the whole book; `reading` null follows the settings of the role.
  let scene=null,source=null,scope='all',reading=null,wantsOverview=true,opener=null,plan=null,loading=false,busy=false,epoch=0;
  const say=render=>uiText(status,'textContent',render||(()=>''));
  const running=()=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>ACTIVE.has(run?.state));
  const blocked=()=>!plan?'':running()?t('fact_run.ui.run_active'):operationReason(state,plan);

  function renderMenu(){
    const view=state.view,readOnly=view?.long_prose===false&&(view?.book_structure?.kind==='structured'||!!view?.story?.series_id);
    const none=readOnly||!!view?.story?.series_bible,hasText=item=>!!(item?.heads?.draft||item?.heads?.prose);
    if(item)item.hidden=none||!hasText(state.scene);
    if(bookItem)bookItem.hidden=none||!(view?.scenes||[]).some(hasText);
  }
  function sync(){
    const reason=blocked();
    submit.disabled=busy||loading||!plan||!!reason;
    for(const input of [...Object.values(radios),...Object.values(scopes),...Object.values(readings),overview])input.disabled=busy;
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
      const params=new URLSearchParams({...(scene?{scene_id:scene.id}:{}),...(source?{source}:{}),...(scope==='repeats'?{scope}:{...(reading?{reading}:{}),...(wantsOverview?{overview:'true'}:{})})});
      const result=await api(`${storyPath}/literary-review/preview?${params}`);
      if(ask!==epoch)return;
      plan=result;
      const read=source||plan.scenes[0]?.source;
      for(const [head,radio] of Object.entries(radios))radio.checked=head===read;
      for(const [name,radio] of Object.entries(readings))radio.checked=name===plan.reading;
      overviewBox.hidden=!plan.overview.offered;overview.checked=wantsOverview;
      for(const line of previewLines(plan,{hasDraft:!!scene?.heads?.draft,scenes:state.view?.scenes||[],book:!scene})){const row=document.createElement('p');uiText(row,'textContent',line);lines.append(row)}
      if(!message)say(null);
    }catch(error){if(ask===epoch)say(()=>diagnostic(error.message))}
    finally{if(ask===epoch){loading=false;sync()}}
  }
  function open(target,button){
    if(dialog.open||busy)return;
    scene=target;opener=button;source=null;scope='all';reading=null;wantsOverview=true;
    uiText(subject,'textContent',()=>target?sceneName(target):t('literary.ui.whole_book'));
    choice.hidden=!(scene?.heads?.draft&&scene.heads.prose);
    readingBox.hidden=!!scene;overviewBox.hidden=true;
    radios.draft.checked=radios.prose.checked=readings.scenes.checked=readings.book.checked=scopes.repeats.checked=false;scopes.all.checked=true;
    dialog.showModal();opener.setAttribute('aria-expanded','true');
    void load();
  }
  async function start(){
    if(!plan||submit.disabled)return;
    if(blocked()){sync();return}
    const fingerprint=plan.plan_fingerprint;busy=true;say(null);sync();
    try{
      const request={story_id:state.storyId,mode:'literary',...(scene?{scene_id:scene.id}:{}),...(source?{literary_source:source}:{}),
        ...(scope==='repeats'?{literary_scope:scope}:{...(scene?{}:{literary_reading:plan.reading}),...(plan.overview.included?{literary_overview:true}:{})}),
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
  item?.addEventListener('click',()=>{if(state.scene)open(state.scene,item)});
  bookItem?.addEventListener('click',()=>open(null,bookItem));
  for(const [head,radio] of Object.entries(radios))radio.addEventListener('change',()=>{source=head;void load()});
  for(const [name,radio] of Object.entries(scopes))radio.addEventListener('change',()=>{scope=name;readingBox.hidden=!!scene||name==='repeats';overviewBox.hidden=true;void load()});
  for(const [name,radio] of Object.entries(readings))radio.addEventListener('change',()=>{reading=name;void load()});
  overview.addEventListener('change',()=>{wantsOverview=overview.checked;void load()});
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{epoch++;plan=null;loading=false;lines.replaceChildren();say(null);sync();opener?.setAttribute('aria-expanded','false');toggle?.focus()});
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
