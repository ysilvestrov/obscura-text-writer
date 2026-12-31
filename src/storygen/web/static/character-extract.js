import {bothSums,callCount,moneyValue,extractSummary} from './amounts.js';
import {t,uiText,uiAttr,diagnostic,getLocale} from './i18n.js';
import {showDiagnostic} from './role-settings-link.js';
import {choiceBody,drawPlaceProposal,startingChoices} from './place-proposal.js';
// CHARACTER-EXTRACT (R-51, spec §6; places — spec 2 §5): the characters page searches the book's prose for characters and
// the places of scenes without a plan place. The dialog reads the
// read-only plan (scenes, groups, calls bound, upper bound on cost, skipped scenes) and nothing runs without «Запустити»;
// the run is started with the plan fingerprint of the preview shown, and a 409 for a changed plan reads the preview again.
// The run row follows the book's latest character search (pause, resume and stop are the run's own actions). A finished
// search leaves a proposal: every item has a checkbox, the memory that would go stale is asked from the server with a dry
// run, and only «Прийняти вибране» writes. The server decides every skip; the page shows its reasons as given.

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const RESUMABLE=new Set(['paused','failed','interrupted']);
const POLL_MS=2000;

// The server's rounded-up total is shown as is (as the memory build); a per-call price is never multiplied out.
export function costText(cost){
  if(moneyValue(cost?.total_usd)!==null)return bothSums(cost)??t('character_extract.ui.cost_total',{p0:cost.total_usd});
  return cost?.reason?t('character_extract.ui.cost_unknown_reason',{p0:diagnostic(cost.reason)}):t('character_extract.ui.cost_unknown');
}

export const summaryText=plan=>extractSummary(plan.scenes_count,plan.groups.length,plan.calls_bound);

// The body of the accept request from the selection; names are sent in the proposal's order.
export function acceptBody(proposal,selection,runId,dryRun){
  const cards=proposal.cards.filter(card=>selection.cards.has(card.key)).map(card=>({key:card.key,
    names:card.other_names.map(item=>item.name).filter(name=>selection.names.has(`n:${card.key}:${name}`))}));
  const name_updates=proposal.name_updates.map(update=>({card_id:update.card_id,
    names:update.names.map(item=>item.name).filter(name=>selection.names.has(`u:${update.card_id}:${name}`))})).filter(update=>update.names.length);
  const casts=proposal.casts.map(cast=>cast.scene_id).filter(id=>selection.casts.has(id));
  // A proposal from before places has none; a scene with no chosen place is not sent (it would come back as nothing to add).
  const locations=(proposal.locations||[]).map(item=>({scene_id:item.scene_id,
    places:item.places.map(place=>place.path).filter(path=>selection.places.has(placeKey(item.scene_id,path)))})).filter(item=>item.places.length);
  // LOCATION-ENTRIES §5: the chosen entries (`pe<N>`) and conflicts (`pc<N>`) in the proposal's order; a proposal of
  // `scope='all'` has none and sends two empty lists.
  const entries=(proposal.entries||[]).map(row=>row.id).filter(id=>selection.entries.has(id));
  const conflicts=(proposal.conflicts||[]).map(row=>row.id).filter(id=>selection.conflicts.has(id));
  return {run_id:runId,fingerprint:proposal.fingerprint,cards,name_updates,protagonist:!!proposal.protagonist&&selection.protagonist,casts,locations,
    entries,conflicts,dry_run:dryRun,
    // The dialog of the «Locations» page decides on conflicts and refuses entries; the wizard and the characters page do not.
    ...(selection.choices?choiceBody(settingRows(proposal,new Map()),selection):{})};
}

const placeKey=(sceneId,path)=>`${sceneId}\n${path}`;

// Everything is chosen except the names the server marks as not suggested (descriptions written in lower case) and the
// places the scene's prose does not name. Entries and conflicts start as the server's `selected` says (LOCATION-ENTRIES
// §5: a row is chosen when any of its sources is prose); the page never works it out again.
export function defaultSelection(proposal){
  const names=new Set();
  for(const card of proposal.cards)for(const item of card.other_names)if(item.suggested)names.add(`n:${card.key}:${item.name}`);
  for(const update of proposal.name_updates)for(const item of update.names)if(item.suggested)names.add(`u:${update.card_id}:${item.name}`);
  const places=new Set();
  for(const item of proposal.locations||[])for(const place of item.places)if(place.suggested)places.add(placeKey(item.scene_id,place.path));
  const chosen=rows=>new Set((rows||[]).filter(row=>row.selected).map(row=>row.id));
  return {cards:new Set(proposal.cards.map(card=>card.key)),names,protagonist:!!proposal.protagonist,casts:new Set(proposal.casts.map(cast=>cast.scene_id)),places,
    entries:chosen(proposal.entries),conflicts:chosen(proposal.conflicts)};
}

// LOCATION-ENTRIES §5: the rows of a places proposal as the page shows them. `positions` maps an active scene to its
// position. The sources of a row go in scene order (prose before plan within a scene; a scene no longer active last), so
// «зі сцени» is the earliest scene of its sources, not the `scene_id` of the row (its first prose source). A conflict
// carries no `sources`: its one source is its own scene, quote and kind. «Наявне» of a conflict with an entry of this
// proposal is that entry's text.
export function settingRows(proposal,positions){
  const at=id=>positions.has(id)?positions.get(id):Infinity;
  const ordered=sources=>sources.map(source=>({sceneId:source.scene_id,quote:source.quote,plan:source.kind==='plan'}))
    .sort((a,b)=>at(a.sceneId)-at(b.sceneId)||Number(a.plan)-Number(b.plan));
  const entries=(proposal.entries||[]).map(row=>{
    const sources=ordered(row.sources||[]);
    return {id:row.id,cardId:row.card_id,path:row.path,aspect:row.aspect,text:row.text,selected:!!row.selected,
      fromScene:sources[0]?.sceneId??row.scene_id,sources};
  });
  const texts=new Map((proposal.entries||[]).map(row=>[row.id,row.text]));
  const conflicts=(proposal.conflicts||[]).map(row=>{
    const sources=ordered(row.sources||[{scene_id:row.scene_id,quote:row.quote,kind:row.source}]);
    const against=row.against||{};
    return {id:row.id,cardId:row.card_id,path:row.path,aspect:row.aspect,text:row.text,
      existing:'proposal_entry' in against?texts.get(against.proposal_entry)??'':against.text??'',
      existingStart:row.existing_start_scene_id??null,againstEntry:against.proposal_entry??null,actions:row.actions||[],selected:!!row.selected,
      fromScene:sources[0]?.sceneId??row.scene_id,sources};
  });
  return {entries,conflicts};
}

// LOCATION-ENTRIES §5: one proposal per book for both scopes; a page shows only its own. The proposal of the other scope
// is named with a link to the page that shows it (null: the page's own).
const SCOPE_PAGES={all:{page:'characters',nav:'characters.nav'},places:{page:'locations',nav:'locations.nav'}};
export function otherScope(found,scope,storyId){
  const own=found?.scope??'all';
  if(!found||own===scope||!SCOPE_PAGES[own])return null;
  return {key:`character_extract.ui.proposal_other_scope_${own}`,linkKey:SCOPE_PAGES[own].nav,
    href:`/stories/${encodeURIComponent(storyId)}/${SCOPE_PAGES[own].page}`};
}

export function installCharacterExtract({storyId,api,json,notice,onAccepted,isDirty,scope='all',document=globalThis.document}){
  const section=document.querySelector('#character-extract'),dialog=document.querySelector('#character-extract-dialog');
  if(!section||!dialog||!storyId)return null;
  const $=id=>document.querySelector('#character-extract-'+id);
  const openButton=$('open'),words=$('words'),summary=$('summary'),cost=$('cost'),skipped=$('skipped'),pending=$('pending'),
    reasonNode=$('reason'),status=$('status'),submit=$('submit'),cancel=$('cancel');
  const runRow=$('run'),runStatus=$('run-status'),pauseButton=$('pause'),resumeButton=$('resume'),stopButton=$('stop');
  const proposalNode=document.querySelector('#character-proposal');
  // LOCATION-ENTRIES §5: the proposal of places opens in its own dialog; the page keeps one line about it.
  const placeDialog=scope==='places'?document.querySelector('#place-proposal'):null;
  const surface=placeDialog||proposalNode;
  const storyPath=`/api/stories/${encodeURIComponent(storyId)}`;
  const element=(tag,className='')=>{const node=document.createElement(tag);if(className)node.className=className;return node};
  const say=(node,render)=>{if(render)uiText(node,'textContent',render);else node.textContent=''};
  let scenes=new Map(),cards=new Map(),plan=null,previewEpoch=0,loading=false,starting=false,run=null,pollTimer=null,runEpoch=0;
  let pollFailed=false,proposal=null,selection=null,dryEpoch=0,dryReady=false,accepting=false,acceptedSummary=null,other=null,readable=false;
  let refreshPlaces=null,dryTimer=null;
  let pendingScope=scope;  // the scope of the book's current proposal, as loadProposal last read it
  const sceneLabel=id=>{const scene=scenes.get(id);return scene?`${scene.position+1}. ${scene.title}`:id};  // author text, never localized
  const runActive=()=>!!run&&ACTIVE.has(run.state);
  // LOCATION-ENTRIES §5: the run row and the dialog name what the run is — the run's own `extract_scope` (the row follows
  // the book's latest search of either scope), and the pending proposal's own scope for the preview's warning.
  const scoped=(name,ofScope)=>`character_extract.ui.${ofScope==='places'?'places_':''}${name}`;
  const runKey=name=>scoped(name,run?.request?.extract_scope);
  // LOCATION-ENTRIES §5: the scope goes with the preview and the run only for places, so the requests of `all` stay as
  // they were.
  const scopeField=name=>scope==='all'?{}:{[name]:scope};
  const positions=()=>new Map([...scenes.values()].map(scene=>[scene.id,scene.position]));

  async function readContext(){
    const [view,material]=await Promise.all([api(storyPath),api(`${storyPath}/characters`)]);
    scenes=new Map((view.scenes||[]).filter(scene=>!scene.trashed_at).map(scene=>[scene.id,scene]));
    cards=new Map((material.cards||[]).map(card=>[card.id,card.name]));
    // §6: the action is offered once some scene has finished prose (LOCATION-ENTRIES §5: the places pass reads plans
    // too); the preview says what it will read and skip.
    readable=[...scenes.values()].some(scene=>scene.heads?.prose||scope==='places'&&scene.heads?.plan);
    syncSection();
  }
  // A proposal (or the note of one of the other scope) is shown even when nothing is left to read.
  function syncSection(){section.hidden=!readable&&!proposal&&!other&&!acceptedSummary}

  // ---- the dialog ----
  function syncDialog(){
    const reason=plan&&!plan.ready?diagnostic(plan.reason||''):runActive()?t(runKey('run_active')):'';
    submit.disabled=loading||starting||!plan||!!reason;
    reasonNode.hidden=!reason;
    // ROLE-SETTINGS-LINK: «Налаштуйте Архіваріуса: …» links to the memory role's settings.
    if(reason&&plan&&!plan.ready)showDiagnostic(reasonNode,plan.reason||'',storyId,document);
    else if(reason){const key=runKey('run_active');uiText(reasonNode,'textContent',()=>t(key))}
    dialog.setAttribute('aria-busy',String(loading||starting));
  }
  function clearPreview(){
    say(summary,null);say(cost,null);skipped.hidden=true;skipped.querySelector('ul').replaceChildren();pending.hidden=true;
  }
  function renderPreview(){
    clearPreview();
    if(!plan)return;
    const current=plan;
    uiText(summary,'textContent',()=>summaryText(current));
    if(current.groups.length&&callCount(current.calls_bound)!==0)uiText(cost,'textContent',()=>costText(current.cost));
    const list=skipped.querySelector('ul');
    for(const item of current.skipped||[]){
      const row=element('li'),label=element('span'),why=element('span','muted');
      label.textContent=sceneLabel(item.scene_id);
      uiText(why,'textContent',()=>' — '+diagnostic(item.reason));
      row.append(label,why);list.append(row);
    }
    skipped.hidden=!list.children.length;
    pending.hidden=!current.pending_proposal;
    uiText(pending,'textContent',()=>t(scoped('pending',pendingScope)));
  }
  function groupWords(){
    const value=Number(words.value);
    return Number.isInteger(value)&&value>=1000&&value<=20000?value:null;
  }
  async function loadPreview(message=null){
    const ask=++previewEpoch,size=groupWords();
    plan=null;clearPreview();
    if(size===null){loading=false;say(status,()=>t('character_extract.ui.words_range'));syncDialog();return}
    loading=true;say(status,message||(()=>t('character_extract.ui.loading')));syncDialog();
    try{
      const result=await api(`${storyPath}/character-extract/preview`,json('POST',{group_words:size,...scopeField('scope')}));
      if(ask!==previewEpoch)return;
      plan={...result,group_words:size};renderPreview();
      if(!message)say(status,null);
    }catch(error){if(ask===previewEpoch)say(status,()=>diagnostic(error.message))}
    finally{if(ask===previewEpoch){loading=false;syncDialog()}}
  }
  let wordsTimer=null;
  words.addEventListener('input',()=>{
    clearTimeout(wordsTimer);previewEpoch++;plan=null;clearPreview();loading=true;syncDialog();
    wordsTimer=setTimeout(()=>void loadPreview(),300);
  });
  async function start(){
    if(!plan||submit.disabled)return;
    const current=plan;starting=true;say(status,null);syncDialog();
    try{
      const created=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:{story_id:storyId,
        mode:'character_extract',group_words:current.group_words,extract_plan_fingerprint:current.plan_fingerprint,...scopeField('extract_scope')}}));
      dialog.close();
      proposal=null;acceptedSummary=null;other=null;renderProposal();  // the new run supersedes any proposal
      track(created);
    }catch(error){
      if(error.status===409&&diagnostic(error.message)===t('character_extract.server.plan_changed')){
        // The plan changed after the preview: read it again; the author starts after checking it.
        starting=false;await loadPreview(()=>t('character_extract.ui.stale'));return;
      }
      say(status,()=>diagnostic(error.message));
    }finally{starting=false;syncDialog()}
  }
  function open(){
    if(dialog.open)return;
    say(status,null);dialog.showModal();openButton.setAttribute('aria-expanded','true');
    void loadPreview();
  }
  openButton.addEventListener('click',open);
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{previewEpoch++;plan=null;loading=false;clearPreview();syncDialog();openButton.setAttribute('aria-expanded','false');openButton.focus()});

  // ---- the run row ----
  function renderRun(){
    clearTimeout(pollTimer);
    if(!run){runRow.hidden=true;return}
    const checkpoint=run.checkpoint||{},reading=checkpoint.phase==='reading',resumable=RESUMABLE.has(run.state)&&checkpoint.phase!=='done';
    const calls=callCount((checkpoint.state||checkpoint.proposal||{}).calls??0)??'—',left=Array.isArray(checkpoint.pending)?checkpoint.pending.length:null;
    const current=run,key=runKey;
    let render=null;
    const failed=()=>t(key('failed'),{p0:current.error?diagnostic(current.error):t('character_extract.ui.no_reason')});
    if(current.state==='queued')render=()=>t(key('queued'));
    else if(current.state==='pause_requested')render=()=>t(key('pausing'));
    else if(current.state==='cancellation_requested')render=()=>t(key('cancelling'));
    else if(ACTIVE.has(current.state))render=()=>left===null?t(key('starting')):t(key('progress'),{p0:left,p1:calls});
    else if(resumable&&current.state!=='paused')render=failed;  // failed or interrupted: the reason, and «Продовжити»
    else if(resumable)render=()=>reading?t(key('paused'),{p0:left??0,p1:calls}):t(key('stopped_before_start'));
    else if(current.state==='failed')render=failed;
    runRow.hidden=!render;
    say(runStatus,render);
    pauseButton.hidden=!['queued','running'].includes(current.state);
    resumeButton.hidden=!resumable;
    stopButton.hidden=!(ACTIVE.has(current.state)&&current.state!=='cancellation_requested'||resumable);
    syncDialog();
    if(ACTIVE.has(current.state))pollTimer=setTimeout(()=>void poll(),POLL_MS);
  }
  async function poll(){
    if(!run)return;
    const ask=runEpoch,id=run.id;
    try{
      const data=await api(`/api/runs/${encodeURIComponent(id)}`,{fresh:true});
      if(ask!==runEpoch)return;
      const wasActive=runActive();pollFailed=false;
      run=data.run;renderRun();
      if(wasActive&&!runActive())await loadProposal();
    }catch(error){if(ask===runEpoch){if(!pollFailed)notice(error.message,'error');pollFailed=true;pollTimer=setTimeout(()=>void poll(),POLL_MS*3)}}
  }
  function track(created){runEpoch++;run=created;renderRun();void poll()}
  async function findRun(){
    const {runs}=await api(`${storyPath}/runs`);
    const latest=(runs||[]).filter(item=>item.request?.mode==='character_extract').sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)))[0];
    const ask=++runEpoch;run=null;renderRun();
    if(!latest)return;
    const data=await api(`/api/runs/${encodeURIComponent(latest.id)}`,{fresh:true});
    if(ask!==runEpoch)return;  // a search started meanwhile is the one to follow
    run=data.run;renderRun();
  }
  async function action(path,body){
    if(!run)return;
    for(const button of [pauseButton,resumeButton,stopButton])button.disabled=true;
    try{
      run=await api(`/api/runs/${encodeURIComponent(run.id)}/${path}`,json('POST',body||{}));runEpoch++;renderRun();
      if(runActive())void poll();else await loadProposal();
    }
    catch(error){notice(error.message,'error')}
    finally{for(const button of [pauseButton,resumeButton,stopButton])button.disabled=false}
  }
  pauseButton.addEventListener('click',()=>void action('pause'));
  resumeButton.addEventListener('click',()=>void action('resume',{repeat_interrupted:false}));
  stopButton.addEventListener('click',()=>void action('cancel'));

  // ---- the proposal ----
  const refName=(ref,from=proposal)=>(from?.cards||[]).find(card=>card.key===ref)?.name||cards.get(ref)||ref;
  function checkbox(checked,label,onchange){
    const wrap=element('label','character-proposal-check'),input=element('input');
    input.type='checkbox';input.checked=checked;input.addEventListener('change',()=>{onchange(input.checked);refreshPlaces?.();void dryRun()});
    wrap.append(input,label);return wrap;
  }
  function text(value,className=''){const node=element('span',className);node.textContent=value;return node}  // author text
  function group(titleKey,items,setAll,count=items.length){
    const box=element('section','character-proposal-group'),head=element('div','character-proposal-head'),title=element('h3');
    uiText(title,'textContent',()=>t(titleKey,{p0:count}));
    const all=element('button','link-button'),none=element('button','link-button');all.type=none.type='button';
    const name=titleKey.split('.').pop();all.id=`character-proposal-all-${name}`;none.id=`character-proposal-none-${name}`;
    uiText(all,'textContent',()=>t('character_extract.ui.select_all'));uiText(none,'textContent',()=>t('character_extract.ui.select_none'));
    uiAttr(all,'aria-label',()=>t('character_extract.ui.select_all_in',{p0:t(titleKey,{p0:count})}));
    uiAttr(none,'aria-label',()=>t('character_extract.ui.select_none_in',{p0:t(titleKey,{p0:count})}));
    const choose=(on,id)=>{setAll(on);renderProposal();document.getElementById(id)?.focus();void dryRun()};
    all.onclick=()=>choose(true,all.id);none.onclick=()=>choose(false,none.id);
    head.append(title,all,none);box.append(head);
    const list=element('ul');for(const item of items){const row=element('li');row.append(item);list.append(row)}box.append(list);
    return box;
  }
  function namesRow(prefix,owner,names){
    const row=element('div','character-proposal-names');
    for(const item of names){
      const key=`${prefix}:${owner}:${item.name}`;
      row.append(checkbox(selection.names.has(key),text(item.name),on=>{if(on)selection.names.add(key);else selection.names.delete(key)}));
    }
    return row;
  }
  // LOCATION-ENTRIES §5: the scene of a source, linked to its prose or plan; author text, never localized.
  function sceneLink(sceneId,plan){
    if(!scenes.has(sceneId))return text(sceneLabel(sceneId));
    const link=element('a');link.textContent=sceneLabel(sceneId);
    link.href=`/stories/${encodeURIComponent(storyId)}?${new URLSearchParams({scene:sceneId,material:plan?'plan':'prose'})}`;
    return link;
  }
  const quoted=value=>getLocale()==='en'?`“${value}”`:`«${value}»`;
  // «зі сцени N» and every source: its quote, its scene and «з плану» for a plan's text.
  function sourcesBlock(row){
    const box=element('div','character-proposal-sources'),from=element('small','muted'),label=element('span');
    uiText(label,'textContent',()=>t('character_extract.ui.entry_from')+' ');
    from.append(label,sceneLink(row.fromScene,row.sources[0]?.plan));box.append(from);
    const list=element('ul','character-proposal-quotes');
    for(const source of row.sources){
      const item=element('li'),words=element('span'),where=element('small','muted');
      uiText(words,'textContent',()=>quoted(source.quote));
      where.append(' — ',sceneLink(source.sceneId,source.plan));
      item.append(words,where);
      if(source.plan){const badge=element('small','character-proposal-badge');uiText(badge,'textContent',()=>t('character_extract.ui.from_plan'));item.append(' ',badge)}
      list.append(item);
    }
    box.append(list);return box;
  }
  function renderOther(){
    const line=element('p'),words=element('span'),link=element('a');line.id='character-proposal-other';
    const current=other;
    uiText(words,'textContent',()=>t(current.key)+' ');
    uiText(link,'textContent',()=>t(current.linkKey));link.href=current.href;
    line.append(words,link);proposalNode.append(line);
  }
  // The dialog of the places proposal and the line on the page that opens it.
  function renderPlaces(){
    const placeItems=proposal.locations||[],setting=settingRows(proposal,positions()),notOffered=proposal.not_offered||[];
    const heading=element('h3'),empty=!placeItems.length&&!setting.entries.length&&!setting.conflicts.length;
    uiText(heading,'textContent',()=>proposal.partial?t('character_extract.ui.proposal_partial'):t('character_extract.ui.proposal'));
    const line=element('p'),open=element('button','secondary'),row=element('div','actions');line.id='place-proposal-line';
    open.type='button';open.id='place-proposal-open';open.setAttribute('aria-haspopup','dialog');
    uiText(open,'textContent',()=>t('character_extract.ui.view'));
    uiText(line,'textContent',()=>empty?t('character_extract.ui.nothing_found')
      :t('character_extract.ui.found',{p0:setting.entries.length,p1:setting.conflicts.length,p2:placeItems.length}));
    open.onclick=()=>{placeDialog.showModal();open.setAttribute('aria-expanded','true')};
    row.append(open);proposalNode.append(heading,line);
    if(!empty||notOffered.length||(proposal.skipped_scenes||[]).length)proposalNode.append(row);
    const list=placeDialog.querySelector('#place-proposal-list');list.replaceChildren();
    unreadBlock(list);if(placeItems.length)list.append(placesGroup(placeItems));
    refreshPlaces=drawPlaceProposal({list,summary:placeDialog.querySelector('#place-proposal-summary'),setting,selection,notOffered,
      positions:positions(),tools:{element,text,checkbox,group,sourcesBlock,sceneLabel},
      changed:typing=>{refreshPlaces();if(typing)drySoon();else void dryRun()}});
    placeDialog.querySelector('#character-proposal-accept').hidden=empty;
    syncAccept();
  }
  // A text being typed is checked once the author pauses; until then it cannot be accepted.
  function drySoon(){dryEpoch++;dryReady=false;syncAccept();clearTimeout(dryTimer);dryTimer=setTimeout(()=>void dryRun(),400)}
  function unreadBlock(target){
    const unread=proposal.skipped_scenes||[];
    if(!unread.length)return;
    const box=element('div','character-proposal-unread'),label=element('p'),list=element('ul');box.id='character-proposal-unread';
    uiText(label,'textContent',()=>t('character_extract.ui.unread'));
    for(const item of unread){const row=element('li'),why=element('span','muted');row.append(text(sceneLabel(item.scene_id)));uiText(why,'textContent',()=>' — '+diagnostic(item.reason));row.append(why);list.append(row)}
    box.append(label,list);target.append(box);
  }
  function placesGroup(placeItems){
    return group('character_extract.ui.places',placeItems.map(item=>{
      const body=element('div','character-proposal-card'),row=element('div','character-proposal-names');
      body.append(text(sceneLabel(item.scene_id),'character-proposal-name'));
      for(const place of item.places){
        const key=placeKey(item.scene_id,place.path),label=element('span');label.append(text(place.path));
        if(place.new){
          const badge=element('small','character-proposal-badge');uiText(badge,'textContent',()=>t('character_extract.ui.place_new'));
          uiAttr(badge,'title',()=>t('character_extract.ui.place_new_label'));label.append(' ',badge);
        }
        row.append(checkbox(selection.places.has(key),label,on=>{if(on)selection.places.add(key);else selection.places.delete(key)}));
      }
      body.append(row);
      return body;
    }),on=>{selection.places=new Set(on?placeItems.flatMap(item=>item.places.map(place=>placeKey(item.scene_id,place.path))):[])});
  }
  function renderProposal(){
    proposalNode.replaceChildren();refreshPlaces=null;
    if(acceptedSummary)proposalNode.append(acceptedSummary);
    if(other)renderOther();
    syncSection();
    if(!proposal){proposalNode.hidden=!acceptedSummary&&!other;return}
    proposalNode.hidden=false;
    if(placeDialog){renderPlaces();return}
    const heading=element('h3');
    uiText(heading,'textContent',()=>proposal.partial?t('character_extract.ui.proposal_partial'):t('character_extract.ui.proposal'));
    proposalNode.append(heading);
    const placeItems=proposal.locations||[];
    const empty=!proposal.cards.length&&!proposal.name_updates.length&&!proposal.protagonist&&!proposal.casts.length&&!placeItems.length;
    unreadBlock(proposalNode);
    if(empty){const line=element('p');uiText(line,'textContent',()=>t('character_extract.ui.nothing_found'));proposalNode.append(line);return}
    if(proposal.cards.length)proposalNode.append(group('character_extract.ui.new_cards',proposal.cards.map(card=>{
      const body=element('div','character-proposal-card'),title=checkbox(selection.cards.has(card.key),text(card.name,'character-proposal-name'),
        on=>{if(on)selection.cards.add(card.key);else selection.cards.delete(card.key)});
      body.append(title);
      if(card.other_names.length){const label=element('small','muted');uiText(label,'textContent',()=>t('character_extract.ui.other_names'));body.append(label,namesRow('n',card.key,card.other_names))}
      const quotes=element('ul','character-proposal-quotes');
      for(const quote of card.quotes){const row=element('li'),where=element('small','muted');const words=element('span');uiText(words,'textContent',()=>getLocale()==='en'?`“${quote.quote}”`:`«${quote.quote}»`);row.append(words);where.textContent=' — '+sceneLabel(quote.scene_id);row.append(where);quotes.append(row)}
      body.append(quotes);
      return body;
    }),on=>{selection.cards=new Set(on?proposal.cards.map(card=>card.key):[])}));
    if(proposal.name_updates.length)proposalNode.append(group('character_extract.ui.new_names',proposal.name_updates.map(update=>{
      const body=element('div','character-proposal-card');body.append(text(cards.get(update.card_id)||update.card_id,'character-proposal-name'),namesRow('u',update.card_id,update.names));
      return body;
    }),on=>{for(const update of proposal.name_updates)for(const item of update.names){const key=`u:${update.card_id}:${item.name}`;if(on)selection.names.add(key);else selection.names.delete(key)}}));
    if(proposal.protagonist){
      const label=element('span'),name=refName(proposal.protagonist.ref);
      uiText(label,'textContent',()=>t('character_extract.ui.protagonist_item',{p0:name}));
      proposalNode.append(group('character_extract.ui.protagonist',[checkbox(selection.protagonist,label,on=>{selection.protagonist=on})],on=>{selection.protagonist=on}));
    }
    if(proposal.casts.length)proposalNode.append(group('character_extract.ui.casts',proposal.casts.map(cast=>{
      const label=element('span'),scene=text(sceneLabel(cast.scene_id),'character-proposal-name'),who=cast.participants.map(ref=>refName(ref)).join(', ');
      const mode=element('small','muted');uiText(mode,'textContent',()=>' '+t(cast.mode==='set'?'character_extract.ui.cast_set':'character_extract.ui.cast_add',{p0:who}));
      label.append(scene,mode);
      return checkbox(selection.casts.has(cast.scene_id),label,on=>{if(on)selection.casts.add(cast.scene_id);else selection.casts.delete(cast.scene_id)});
    }),on=>{selection.casts=new Set(on?proposal.casts.map(cast=>cast.scene_id):[])}));
    if(placeItems.length)proposalNode.append(placesGroup(placeItems));
    const stale=element('p','character-proposal-stale');stale.id='character-proposal-stale';stale.setAttribute('role','status');
    const actions=element('div','actions'),accept=element('button');accept.type='button';accept.id='character-proposal-accept';
    uiText(accept,'textContent',()=>t('character_extract.ui.accept'));
    const blocked=element('small','muted');blocked.id='character-proposal-blocked';
    accept.onclick=()=>void acceptSelected();
    actions.append(accept,blocked);proposalNode.append(stale,actions);
    syncAccept();
  }
  function syncAccept(){
    const accept=document.querySelector('#character-proposal-accept'),blocked=document.querySelector('#character-proposal-blocked');
    if(!accept)return;
    const dirty=isDirty();
    accept.disabled=accepting||dirty||!dryReady;
    say(blocked,dirty?()=>t('character_extract.ui.unsaved_cards'):null);
    for(const control of surface.querySelectorAll('input[type=checkbox],.character-proposal-head button'))control.disabled=accepting;
  }
  async function dryRun(){
    if(!proposal)return;
    clearTimeout(dryTimer);
    const ask=++dryEpoch,stale=document.querySelector('#character-proposal-stale');
    if(!stale)return;
    say(stale,()=>t('character_extract.ui.checking'));dryReady=false;syncAccept();
    try{
      const result=await api(`${storyPath}/character-proposal/accept`,json('POST',acceptBody(proposal,selection,proposal.run_id,true)));
      const line=document.querySelector('#character-proposal-stale');
      if(ask!==dryEpoch||!line)return;
      const count=result.stale_memory_scenes.length;
      // The dialog names the stale memory only when there is some, and says under a row why its choice would not work.
      say(line,count?()=>t('character_extract.ui.stale_memory',{p0:count}):placeDialog?null:()=>t('character_extract.ui.no_stale_memory'));
      refreshPlaces?.(new Map(result.skipped.filter(entry=>entry.item.id).map(entry=>[entry.item.id,{reason:entry.reason,open:!!entry.item.open}])));
      dryReady=true;syncAccept();
    }catch(error){
      const line=document.querySelector('#character-proposal-stale');
      if(ask!==dryEpoch||!line)return;
      if(error.status===409){placeDialog?.close();notice(error.message,'warning');await loadProposal();return}
      say(line,()=>diagnostic(error.message));
    }
  }
  function itemLabel(item,from){
    if(item.kind==='card'||item.kind==='quote')return refName(item.key,from)+(item.scene_id?` (${sceneLabel(item.scene_id)})`:'');
    if(item.kind==='name')return `${item.key?refName(item.key,from):cards.get(item.card_id)||item.card_id}: ${item.name}`;
    if(item.kind==='name_update')return cards.get(item.card_id)||item.card_id;
    if(item.kind==='protagonist')return refName(item.ref,from);
    if(item.kind==='cast'||item.kind==='location')return sceneLabel(item.scene_id);
    if(item.kind==='entry'||item.kind==='conflict'){  // LOCATION-ENTRIES §5: the place, aspect and text of the row
      const row=(item.kind==='entry'?from?.entries:from?.conflicts)?.find(found=>found.id===item.id);
      return row?t('character_extract.ui.entry_item',{p0:row.path,p1:t('locations.aspect.'+row.aspect),p2:row.text}):item.id;
    }
    return item.kind;
  }
  async function acceptSelected(){
    if(!proposal||accepting||isDirty())return;
    accepting=true;dryEpoch++;syncAccept();
    const current=proposal;
    try{
      const result=await api(`${storyPath}/character-proposal/accept`,json('POST',acceptBody(current,selection,current.run_id,false)));
      // Names of the accepted cards are read from the proposal before it is dropped.
      const labels=result.skipped.map(entry=>({label:itemLabel(entry.item,current),reason:entry.reason,open:!!entry.item.open}));
      const box=element('div','character-proposal-result'),line=element('p');box.id='character-proposal-result';box.setAttribute('role','status');
      const applied=result.applied.length,skippedCount=labels.length;
      uiText(line,'textContent',()=>t('character_extract.ui.accepted',{p0:applied,p1:skippedCount}));box.append(line);
      if(labels.length){const list=element('ul');for(const entry of labels){const row=element('li'),why=element('span','muted');row.append(text(entry.label));uiText(why,'textContent',()=>' — '+(entry.open?t('character_extract.ui.effect_refused_open',{p0:diagnostic(entry.reason)}):diagnostic(entry.reason)));row.append(why);list.append(row)}box.append(list)}
      const count=result.stale_memory_scenes.length;
      if(count){const stale=element('p','warning');uiText(stale,'textContent',()=>t('character_extract.ui.stale_memory_done',{p0:count}));box.append(stale)}
      acceptedSummary=box;proposal=null;selection=null;other=null;renderProposal();
      if(placeDialog?.open)placeDialog.close();
      await onAccepted?.();
      await readContext().catch(()=>{});
    }catch(error){
      if(error.status===409)placeDialog?.close();
      const line=placeDialog?.open?document.querySelector('#character-proposal-stale'):null;  // the page's notice is behind the dialog
      if(line)say(line,()=>diagnostic(error.message));
      notice(error.message,'error');
      if(error.status===409)await loadProposal();
    }finally{accepting=false;syncAccept()}
  }
  async function loadProposal(){
    let found=null;
    try{found=await api(`${storyPath}/character-proposal`,{fresh:true})}
    catch(error){if(error.status!==404)notice(error.message,'error')}
    try{await readContext()}catch{/* names fall back to IDs */}
    // LOCATION-ENTRIES §5: a proposal of the other scope is only named, with a link to its page.
    other=otherScope(found,scope,storyId);pendingScope=found?(found.scope??'all'):scope;
    dryEpoch++;proposal=found&&!other?{...found.proposal,run_id:found.run_id}:null;
    selection=proposal?defaultSelection(proposal):null;
    if(selection&&placeDialog)selection.choices=startingChoices(settingRows(proposal,positions()));
    renderProposal();
    if(proposal)void dryRun();
  }

  if(placeDialog){
    placeDialog.querySelector('#character-proposal-accept').addEventListener('click',()=>void acceptSelected());
    placeDialog.querySelector('#place-proposal-close').addEventListener('click',()=>placeDialog.close());
    placeDialog.addEventListener('close',()=>{
      const open=document.querySelector('#place-proposal-open');open?.setAttribute('aria-expanded','false');
      const back=open||document.querySelector('#character-proposal-result')||openButton;
      if(back.id==='character-proposal-result')back.tabIndex=-1;
      back.focus();
    });
  }

  // ?extract=1 (the memory build's link) opens the dialog once; the parameter is removed at once.
  let openOnLoad=false;
  try{
    const url=new URL(globalThis.location.href);
    if(url.searchParams.has('extract')){openOnLoad=true;url.searchParams.delete('extract');globalThis.history.replaceState(globalThis.history.state,'',url.href)}
  }catch{/* a restricted browser keeps the address; the dialog still opens */}

  async function init(){
    try{await readContext()}catch(error){notice(error.message,'error')}
    try{await findRun()}catch(error){notice(error.message,'error')}
    await loadProposal();
    if(openOnLoad&&!section.hidden)open();
  }
  void init();
  return {syncAccept};
}
