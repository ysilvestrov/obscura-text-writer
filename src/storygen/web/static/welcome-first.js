// ONBOARDING-WIZARD step 6: the characters, ages and memory of the first chapters. The server names the one next action
// (`first.next`, from facts); the page renders it with the run preview's upper bound beside the expected price, starts
// the run over the first chapters and follows it until the state changes. Proposal accept reuses the characters page's
// request body (acceptBody, defaultSelection), so both pages send the same thing. On the Claude way (ONBOARDING-WIZARD-S17)
// the actions open Claude through the server instead of starting runs, and the page follows Claude's answers in the facts.
import {moneyValue} from './amounts.js';
import {t,uiText,diagnostic,getLocale} from "/static/i18n.js";
import {entryText} from "/static/memory-slot-label.js";
import {acceptBody,defaultSelection} from "/static/character-extract.js";
import {firstAction,progressLine,memoryRows,chatProgress,chatAction,REJECTED_LIMIT,restChatAction,queryFor,routeKind,placesProposalHref} from "/static/welcome-state.js";

const POLL_MS=2000;  // as run-progress.js
const CHAT_POLL_MS=3000,REST_POLL_MS=5000;  // ONBOARDING-WIZARD-S17: Claude saves its answers through the bridge
const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);

export function installFirst({document,api,json,state,refresh,putState,show,failed,codex}){
  const $=id=>document.getElementById(id);
  const say=(element,render)=>uiText(element,'textContent',render);
  const box=$('welcome-first-action');
  let epoch=0,timer=null;
  const el=(tag,className,render)=>{const node=document.createElement(tag);if(className)node.className=className;if(render)say(node,render);return node};
  const storyPath=()=>`/api/stories/${encodeURIComponent(state().story.id)}`;
  const title=sceneId=>{const first=state().first;const at=first.scene_ids.indexOf(sceneId);return at>=0?first.titles[at]:sceneId};
  // Wizard polish #2: a sum below a cent reads «< $0.01», never every small run as ~$0.01.
  const expectedText=expected=>moneyValue(expected)===null?t('welcome.cost.expected_unknown'):Number(expected)<0.01?t('welcome.cost.expected_small'):t('welcome.cost.expected',{p0:expected});
  function costLine(upper,expected){
    return el('p','welcome-cost',()=>[moneyValue(upper)!==null?t('welcome.cost.upper',{p0:upper}):t('welcome.cost.upper_unknown'),
      expectedText(expected)].join(' · '));
  }
  function go(label,onClick){
    const button=el('button',null,()=>t(label));button.type='button';button.id='welcome-first-go';
    button.addEventListener('click',async()=>{button.disabled=true;try{await onClick()}catch(error){failed(error)}finally{button.disabled=false}});
    return button;
  }
  const actions=(...nodes)=>{const row=el('p','actions');row.append(...nodes);return row};
  // Wizard polish #24: a preview that is not ready says why instead of a price and a button that would be refused.
  const unavailable=reason=>el('p','welcome-unavailable',()=>reason?diagnostic(reason):t('welcome.first.unknown_reason'));
  async function again(ask=epoch){await refresh();if(ask===epoch)draw()}  // stop() during the read leaves the page where it is

  // ONBOARDING-WIZARD-S17: on the Claude way the server prepares the work and opens Claude with its own request. Without
  // Claude Desktop (409 claude_missing) the request stays on the page to copy — the work is prepared all the same.
  const chatWay=()=>state().first?.executor==='chat';
  const codexWay=()=>routeKind(state())==='codex_chat';
  const settings=(section,label)=>{
    const link=el('a','button secondary',()=>t(label));
    link.href='/stories/'+encodeURIComponent(state().story.id)+'/settings?section='+section;
    return link;
  };
  function modelSetup(){
    const check=el('button',null,()=>t('welcome.codex.check_again'));
    check.type='button';
    check.onclick=()=>again().catch(failed);
    return [el('p','welcome-unavailable',()=>t('welcome.codex.model_setup')),actions(
      settings('models&role=memory','welcome.codex.models'),
      settings('budget','welcome.codex.budget'),settings('writing','welcome.codex.writing'),check)];
  }
  function codexProgressText(progress){
    const search=progress?.extract;
    return search&&search.done<search.total?
      t('welcome.codex.groups',{p0:search.done,p1:search.total}):
      t('welcome.codex.progress_memory',{p0:progress?.memory?.done??0,p1:progress?.memory?.total??0});
  }
  function modeHint(){
    return [el('p','welcome-unavailable',()=>t('welcome.codex.memory_mode')),
      actions(settings('writing','welcome.codex.writing'))];
  }
  let lastQuery=null;  // {action, story_id, query} of the last 409 claude_missing
  function drawMissing(id,action){
    const block=$(id),query=queryFor(lastQuery,action,state().story?.id);
    block.hidden=!query;
    if(!query)return false;
    block.querySelector('textarea').value=query;
    const copied=block.querySelector('.welcome-claude-copied');say(copied,()=>'');
    block.querySelector('.welcome-claude-copy').onclick=async()=>{
      try{await navigator.clipboard.writeText(block.querySelector('textarea').value);say(copied,()=>t('welcome.claude.copied'))}
      catch(error){say(copied,()=>diagnostic(error.message))}
    };
    return true;
  }
  async function openClaude(action,missingId){
    try{await api('/api/onboarding/claude/open',json('POST',{action,story_id:state().story.id}));lastQuery=null}
    catch(error){
      if(error.status!==409||error.data?.reason!=='claude_missing')throw error;
      lastQuery={action,story_id:state().story.id,query:error.data.query};
    }
    drawMissing(missingId,action);
  }
  const chatKey=first=>JSON.stringify([first?.next,first?.chat]);

  // LOCATION-ENTRIES §5: a pending proposal of the pass over places is reviewed on «Локації»; steps 6 and 7 link there.
  function placesNote(id){
    const href=placesProposalHref(state()),note=$(id);
    note.hidden=!href;
    if(href)$(`${id}-link`).href=href;
  }

  function draw(){
    clearTimeout(timer);
    const ask=++epoch,first=state().first;
    if(!first)return;
    placesNote('welcome-first-places');
    say($('welcome-first-range'),()=>t('welcome.first.range',{p0:first.words}));
    $('welcome-first-scenes').replaceChildren(...first.titles.map(name=>{const row=document.createElement('li');row.textContent=name;return row}));
    if(codexWay()&&chatWay())say($('welcome-first-progress'),()=>codexProgressText(first.chat));
    else if(chatWay()){const line=chatProgress(first.chat);say($('welcome-first-progress'),()=>t(line.key,line.params))}
    else{const line=progressLine(first);say($('welcome-first-progress'),()=>t(line.key,{p0:t(line.p0),p1:t(line.p1)}))}
    const action=firstAction(first);
    box.dataset.kind=action.kind;box.replaceChildren();
    $('welcome-claude-missing').hidden=true;  // each Claude action shows its own request (claudeMissing)
    if(codexWay()&&chatWay()&&['extract','build','chat'].includes(action.kind)){
      renderCodex(action,first,ask);
      return;
    }
    codex.clear();
    if(state().model_setup_required&&['consent','extract','build','resume','topup'].includes(action.kind)){
      box.append(...modelSetup());
      return;
    }
    const render=chatWay()&&{extract:claudeExtract,build:claudeBuild,chat}[action.kind]||{extract,review,ages,build,wait,resume,topup}[action.kind];
    if(action.kind==='consent'){show('manuscript');return}
    if(action.kind==='done'){show('result');return}
    if(render)render(action,first,ask).catch(error=>{if(ask===epoch)failed(error)});
  }

  function renderCodex(action,first,ask){
    const working=action.kind==='chat';
    const stage=working?chatAction(first):action.kind==='extract'?'extract':'memory';
    if(stage==='memory'&&first.chat?.memory_writable===false){
      codex.clear();box.append(...modeHint());return;
    }
    const stale=stage==='extract'&&first.chat?.extract?.stale;
    box.append(el('p',null,()=>t('welcome.codex.use')));
    if(stale)box.append(el('p','welcome-unavailable',()=>t('welcome.claude.stale')));
    codex.actionControls(box,{action:stage,label:working?'welcome.codex.again':'welcome.codex.'+stage,
      working,rejected:first.chat?.rejected,restart:stage==='extract'&&(working||stale)});
    if(working)pollChat(ask,()=>chatKey(state().first),draw,CHAT_POLL_MS);
  }

  function pollChat(ask,facts,render,interval){
    const seen=facts();
    const poll=async()=>{
      if(ask!==epoch)return;
      try{await refresh()}catch{if(ask===epoch)timer=setTimeout(poll,interval*3);return}
      if(ask!==epoch)return;
      if(facts()!==seen){render();return}
      timer=setTimeout(poll,interval);
    };
    timer=setTimeout(poll,interval);
  }

  async function extract(action,first,ask){
    // Wizard polish #23: a failed search that cannot be resumed is started anew, with the same price.
    const restart=first.extract?.resumable===false;
    box.append(el('p',null,()=>t(restart?'welcome.first.restart_about':'welcome.first.extract_about')));
    const plan=await api(`${storyPath()}/character-extract/preview`,json('POST',{group_words:5000,
      from_scene_id:first.scene_ids[0],until_scene_id:first.until_scene_id}));
    if(ask!==epoch)return;
    if(!plan.ready){box.append(unavailable(plan.reason));return}
    box.append(costLine(plan.cost?.total_usd??null,action.cost.expected),actions(go(restart?'welcome.first.restart':action.label,async()=>{
      const run=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:{story_id:state().story.id,
        mode:'character_extract',group_words:plan.group_words??5000,extract_plan_fingerprint:plan.plan_fingerprint,
        extract_from_scene_id:first.scene_ids[0],extract_until_scene_id:first.until_scene_id}}));
      await putState({extract_run_id:run.id});await again();
    })));
  }

  // The epoch is taken at the click: leaving step 6 during the request never redraws it (wizard polish #27).
  const openThen=action=>async()=>{const ask=epoch;await openClaude(action,'welcome-claude-missing');await again(ask)};
  async function claudeExtract(action,first){
    box.append(el('p',null,()=>t('welcome.claude.extract_about')));
    if(first.chat?.extract?.stale)box.append(el('p','welcome-unavailable',()=>t('welcome.claude.stale')));
    drawMissing('welcome-claude-missing','extract');
    box.append(actions(go('welcome.first.claude_extract',openThen('extract'))));
  }
  async function claudeBuild(action,first){
    box.append(el('p',null,()=>t('welcome.claude.build_about')));
    if(first.chat?.memory_writable===false){box.append(el('p','welcome-unavailable',()=>t('welcome.claude.memory_obscura')));return}
    drawMissing('welcome-claude-missing','memory');
    box.append(actions(go('welcome.first.claude_build',openThen('memory'))));
  }
  // Claude works: the request is in Claude; the page reads the facts again and redraws only when they change.
  async function chat(action,first,ask){
    const copying=drawMissing('welcome-claude-missing',chatAction(first));  // no Claude Desktop: the request is pasted by hand
    box.append(el('p',null,()=>t('welcome.claude.working')),el('p',null,()=>t(copying?'welcome.claude.paste_hint':'welcome.claude.send_hint')));
    if((first.chat?.rejected??0)>=REJECTED_LIMIT)box.append(el('p','welcome-unavailable',()=>t('welcome.claude.rejected',{p0:first.chat.rejected})));
    const way=el('button','secondary',()=>t('welcome.claude.to_openrouter'));way.type='button';way.addEventListener('click',()=>show('way'));
    box.append(actions(go('welcome.claude.again',openThen(chatAction(first)))),
      el('p','muted',()=>t('welcome.claude.refused_hint')),actions(way));
    const seen=chatKey(first);
    const poll=async()=>{
      if(ask!==epoch)return;
      try{await refresh()}catch{if(ask===epoch)timer=setTimeout(poll,CHAT_POLL_MS*3);return}
      if(ask!==epoch)return;
      if(chatKey(state().first)!==seen){draw();return}
      timer=setTimeout(poll,CHAT_POLL_MS);
    };
    timer=setTimeout(poll,CHAT_POLL_MS);
  }

  async function review(action,first,ask){
    const [found,material]=await Promise.all([api(`${storyPath()}/character-proposal`,{fresh:true}),api(`${storyPath()}/characters`)]);
    if(ask!==epoch)return;
    const proposal={...found.proposal,run_id:found.run_id};  // as the characters page's loadProposal
    const names=new Map([...(material.cards||[]).map(card=>[card.id,card.name]),...proposal.cards.map(card=>[card.key,card.name])]);
    // LOCATION-ENTRIES §5: the wizard shows no setting entries or conflicts, so it sends none.
    const selection={...defaultSelection(proposal),entries:new Set(),conflicts:new Set()};
    const tick=(on,label,toggle,data={})=>{
      const wrap=el('label','checkbox'),input=document.createElement('input');input.type='checkbox';input.checked=on;
      for(const [key,value] of Object.entries(data))input.dataset[key]=value;
      input.addEventListener('change',()=>toggle(input.checked));
      const text=el('span',null,label);wrap.append(input,text);return wrap;
    };
    const group=(heading,items)=>{if(!items.length)return;const section=el('div','welcome-review');section.append(el('h3',null,()=>t(heading)));
      const list=document.createElement('ul');for(const item of items){const row=document.createElement('li');row.append(...[item].flat());list.append(row)}
      section.append(list);box.append(section)};
    box.append(el('p',null,()=>t('welcome.first.review_about')));
    const quoted=text=>getLocale()==='en'?`“${text}”`:`«${text}»`;
    group('welcome.review.cards',proposal.cards.map(card=>{
      const items=[tick(selection.cards.has(card.key),()=>card.name,on=>on?selection.cards.add(card.key):selection.cards.delete(card.key),{card:card.key})];
      if(card.quotes?.[0])items.push(el('small','muted welcome-review-quote',()=>quoted(card.quotes[0].quote)));
      if(card.other_names.length){const others=el('div','welcome-review-names');
        for(const item of card.other_names){const key=`n:${card.key}:${item.name}`;
          others.append(tick(selection.names.has(key),()=>item.name,on=>on?selection.names.add(key):selection.names.delete(key)))}
        items.push(others)}
      return items;
    }));
    // Live run 06.12.2026: the protagonist's tick lives in a .welcome-review block too, or the global checkbox style stretches it.
    if(proposal.protagonist){const hero=el('div','welcome-review');
      hero.append(tick(selection.protagonist,()=>t('welcome.review.protagonist',{p0:names.get(proposal.protagonist.ref)||proposal.protagonist.ref}),
        on=>{selection.protagonist=on}));box.append(hero)}
    // Wizard polish #28: the other names of existing cards are shown, since acceptBody sends them.
    group('welcome.review.names',(proposal.name_updates||[]).flatMap(update=>update.names.map(item=>{const key=`u:${update.card_id}:${item.name}`;
      return tick(selection.names.has(key),()=>t('welcome.review.name_update',{p0:names.get(update.card_id)||update.card_id,p1:item.name}),
        on=>on?selection.names.add(key):selection.names.delete(key))})));
    group('welcome.review.casts',proposal.casts.map(cast=>tick(selection.casts.has(cast.scene_id),
      ()=>t('welcome.review.cast',{p0:title(cast.scene_id),p1:cast.participants.map(ref=>names.get(ref)||ref).join(', ')}),
      on=>on?selection.casts.add(cast.scene_id):selection.casts.delete(cast.scene_id),{cast:cast.scene_id})));
    group('welcome.review.places',(proposal.locations||[]).flatMap(item=>item.places.map(place=>{const key=`${item.scene_id}\n${place.path}`;
      return tick(selection.places.has(key),()=>t('welcome.review.cast',{p0:title(item.scene_id),p1:place.path}),
        on=>on?selection.places.add(key):selection.places.delete(key))})));
    if(!proposal.cards.length&&!(proposal.name_updates||[]).length&&!proposal.casts.length&&!proposal.protagonist)box.append(el('p',null,()=>t('welcome.review.nothing')));
    box.append(actions(go(action.label,async()=>{
      await api(`${storyPath()}/character-proposal/accept`,json('POST',acceptBody(proposal,selection,proposal.run_id,false)));
      await again();
    })));
  }

  async function ages(action,first){
    const facts=first.ages;
    box.append(el('p',null,()=>t('welcome.first.ages_about')));
    const fields=new Map();
    for(const person of facts.missing){
      const label=el('label','welcome-field'),input=document.createElement('input');
      input.dataset.card=person.card_id;input.maxLength=40;input.autocomplete='off';
      label.append(el('span',null,()=>`${person.name} — ${t('welcome.first.age_field')}`),input);fields.set(person.card_id,input);box.append(label);
    }
    const sceneLink=sceneId=>{const link=el('a',null,()=>t('welcome.first.open_scene',{p0:title(sceneId)}));
      link.href=`/stories/${encodeURIComponent(state().story.id)}?scene=${encodeURIComponent(sceneId)}&material=plan`;return link};  // the plan holds the cast; a URL position needs a material
    for(const person of facts.minors){const row=el('div','welcome-review');row.append(el('p',null,()=>t('welcome.first.minor',{p0:person.name})));
      for(const sceneId of person.scene_ids)row.append(actions(sceneLink(sceneId)));box.append(row)}
    for(const sceneId of facts.empty_cast){const row=el('div','welcome-review');row.append(el('p',null,()=>t('welcome.first.empty_cast')),actions(sceneLink(sceneId)));box.append(row)}
    // Wizard polish #7: a cast id without a card is fixed in the scene's plan, never asked as an age.
    for(const item of facts.dangling??[]){const row=el('div','welcome-review');row.append(el('p',null,()=>t('welcome.first.dangling',{p0:title(item.scene_ids[0])})));
      for(const sceneId of item.scene_ids)row.append(actions(sceneLink(sceneId)));box.append(row)}
    // Wizard polish #26: what is fixed in the workspace is read again here, with or without fields to send.
    const recheck=el('button','secondary',()=>t('welcome.first.recheck'));recheck.type='button';recheck.id='welcome-first-recheck';
    recheck.addEventListener('click',async()=>{recheck.disabled=true;try{await again()}catch(error){failed(error)}finally{recheck.disabled=false}});
    if(!fields.size){box.append(actions(recheck));return}
    box.append(actions(go(action.label,async()=>{
      const revision=(await api(storyPath(),{fresh:true})).story.revision;
      const values=Object.fromEntries([...fields].map(([id,input])=>[id,input.value]));
      await api(`${storyPath()}/onboarding/ages`,json('POST',{expected_revision:revision,ages:values}));
      await again();
    }),recheck));
  }

  async function build(action,first,ask){
    box.append(el('p',null,()=>t('welcome.first.build_about')));
    const until=encodeURIComponent(first.until_scene_id);
    const target=await api(`${storyPath()}/memory-build?until=${until}`,{fresh:true});
    if(ask!==epoch||!target.scene_id)return;
    const preview=(await api(`${storyPath()}/readiness?scene_id=${encodeURIComponent(target.scene_id)}&operation=rebuild_memory&memory_until_scene_id=${until}`,{fresh:true})).operations.rebuild_memory;
    if(ask!==epoch)return;
    if(!preview.ready){box.append(unavailable(preview.reason));return}
    box.append(costLine(preview.cost?.total_usd??null,action.cost.expected),actions(go(action.label,async()=>{
      // As the memory-build dialog: the casts of scenes without a participants line are filled first (no model call).
      const revision=(await api(storyPath(),{fresh:true})).story.revision;
      await api(`${storyPath()}/scene-cast/infer`,json('POST',{expected_revision:revision}));
      const run=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:{story_id:state().story.id,
        scene_id:target.scene_id,mode:'rebuild_memory',stage:null,pause_after:[],memory_plan_fingerprint:preview.plan_fingerprint,
        memory_until_scene_id:first.until_scene_id}}));
      await putState({memory_run_id:run.id});await again();
    })));
  }

  async function wait(action,first,ask){
    const run=[first.extract,first.memory].find(item=>item&&ACTIVE.has(item.state));
    box.append(el('p','muted',()=>t(action.label)));
    if(!run)return;
    const poll=async()=>{
      if(ask!==epoch)return;
      try{const data=await api(`/api/runs/${encodeURIComponent(run.run_id)}`,{fresh:true});
        if(ask!==epoch)return;
        if(ACTIVE.has(data.run.state)){timer=setTimeout(poll,POLL_MS);return}
        await again();
      }catch{if(ask===epoch)timer=setTimeout(poll,POLL_MS*3)}
    };
    timer=setTimeout(poll,POLL_MS);
  }

  const stopped=first=>[first.memory,first.extract].find(run=>run&&!ACTIVE.has(run.state)&&run.state!=='completed');
  async function resumeRun(run){await api(`/api/runs/${encodeURIComponent(run.run_id)}/resume`,json('POST',{repeat_interrupted:true}));await again()}  // the button is the person's decision to repeat the stopped stage
  async function resume(action,first,ask){
    const run=first.memory&&['paused','failed','interrupted','needs_review','alternative'].includes(first.memory.state)?first.memory:stopped(first);
    if(!run)return;
    const data=await api(`/api/runs/${encodeURIComponent(run.run_id)}`,{fresh:true});
    if(ask!==epoch)return;
    box.append(el('p',null,()=>t('welcome.first.resume_about',{p0:data.run.error?diagnostic(data.run.error):t('welcome.first.unknown_reason')})),
      actions(go(action.label,()=>resumeRun(run))));
  }
  async function topup(action,first){
    const run=[first.memory,first.extract].find(item=>item?.quota);
    if(!run)return;
    const link=el('a',null,()=>t('welcome.first.topup_link'));
    link.href='https://openrouter.ai/settings/credits';link.target='_blank';link.rel='noopener noreferrer';
    box.append(el('p',null,()=>t('welcome.first.topup_about')),actions(link),actions(go(action.label,()=>resumeRun(run))));
  }

  // Step 7: the cards with the quote of the first mention, the memory records of the range and the rest of the book. The
  // rest's character search starts here with the preview's price; its review and the rest's memory build go on in the
  // book's own pages (the characters page and the memory-build dialog), where both runs are seen as now.
  async function result(){
    clearTimeout(timer);
    const ask=++epoch,current=state(),first=current.first,rest=current.rest;
    if(!current.story||!first)return;
    placesNote('welcome-result-places');
    const open=$('welcome-result-open'),restButton=$('welcome-result-rest');
    // Live run 06.12.2026: the prose of the first scene — an imported book has no plan to open on.
    open.href=first.scene_ids[0]?`/stories/${encodeURIComponent(current.story.id)}?scene=${encodeURIComponent(first.scene_ids[0])}&material=prose`
      :`/stories/${encodeURIComponent(current.story.id)}`;
    const note=$('welcome-result-rest-note'),reasonNote=$('welcome-result-rest-reason'),askNote=$('welcome-result-rest-asks');
    restButton.hidden=true;note.hidden=true;reasonNote.hidden=true;askNote.hidden=true;
    const list=(id,rows,empty)=>$(id).replaceChildren(...(rows.length?rows:[el('li','muted',()=>t(empty))]));
    const last=first.scene_ids.at(-1);
    const [material,memory]=await Promise.all([api(`${storyPath()}/characters`,{fresh:true}),
      last?api(`/api/scenes/${encodeURIComponent(last)}/memory-view`,{fresh:true}):{rows:[]}]);
    if(ask!==epoch)return;
    const quoted=text=>getLocale()==='en'?`“${text}”`:`«${text}»`;
    list('welcome-result-cards',(material.cards||[]).map(card=>{
      const row=document.createElement('li'),name=document.createElement('strong');name.textContent=card.name;row.append(name);
      const quote=(card.entries||[]).flatMap(entry=>entry.sources||[])[0]?.quote;
      if(quote)row.append(' ',el('span','muted',()=>quoted(quote)));
      return row;
    }),'welcome.result.no_cards');
    list('welcome-result-memory',memoryRows(memory.rows||[]).map(row=>
      el('li',null,()=>t('welcome.result.memory_row',{p0:row.source_title,p1:entryText(row)}))),'welcome.result.no_memory');
    if(chatWay()){restInChat(ask);return}
    $('welcome-result-claude').hidden=true;$('welcome-result-claude-missing').hidden=true;
    if(!rest)return;
    if(current.model_setup_required){
      const host=$('welcome-result-claude');
      host.hidden=false;host.replaceChildren(...modelSetup());
      return;
    }
    const scenes=(await api(storyPath(),{fresh:true})).scenes.filter(scene=>!scene.trashed_at).sort((a,b)=>a.position-b.position);
    const lastScene=scenes.at(-1)?.id;
    const plan=await api(`${storyPath()}/character-extract/preview`,json('POST',{group_words:5000,from_scene_id:rest.from_scene_id,until_scene_id:lastScene}));
    if(ask!==epoch)return;
    const upper=plan.cost?.total_usd??null,expected=rest.expected_usd?.extract??null;
    say(restButton,()=>t('welcome.result.rest',{p0:[moneyValue(upper)!==null?t('welcome.cost.upper',{p0:upper}):t('welcome.cost.upper_unknown'),
      expectedText(expected)].join(', ')}));
    // Wizard polish #25, #17: a rest that cannot start says why; what its runs will still ask is said before they stop on it.
    restButton.hidden=!plan.ready;note.hidden=false;
    $('welcome-result-rest-how').hidden=!plan.ready;reasonNote.hidden=plan.ready;say(reasonNote,()=>plan.ready?'':(plan.reason?diagnostic(plan.reason):t('welcome.first.unknown_reason')));
    const restAges=rest.ages,asks=[...(rest.consent_missing?.length?['welcome.result.rest_consent']:[]),
      ...(restAges&&(restAges.missing?.length||restAges.minors?.length)?['welcome.result.rest_ages']:[])];
    askNote.hidden=!asks.length;say(askNote,()=>asks.map(key=>t(key)).join(' '));
    restButton.onclick=async()=>{
      restButton.disabled=true;
      try{
        await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:{story_id:current.story.id,mode:'character_extract',
          group_words:plan.group_words??5000,extract_plan_fingerprint:plan.plan_fingerprint,extract_from_scene_id:rest.from_scene_id,
          extract_until_scene_id:lastScene}}));
        globalThis.location.assign(`/stories/${encodeURIComponent(current.story.id)}/characters`);
      }catch(error){failed(error)}finally{restButton.disabled=false}
    };
  }

  // ONBOARDING-WIZARD-S17, step 7 of the Claude way: the rest of the book in Claude, by restChatAction; the page polls while
  // Claude searches, and after «Побудувати пам'ять решти» until that memory is current.
  let restMemoryAsked=false;
  function restInChat(ask){
    const current=state(),rest=current.rest,next=restChatAction(current),block=$('welcome-result-claude');
    block.hidden=next.kind==='rest_none';block.dataset.kind=next.kind;block.replaceChildren();
    const isCodex=codexWay();
    if(isCodex)$('welcome-result-claude-missing').hidden=true;
    else drawMissing('welcome-result-claude-missing',{rest_extract:'rest_extract',rest_wait:'rest_extract',rest_memory:'rest_memory'}[next.kind]);
    if(isCodex&&!['rest_extract','rest_wait','rest_memory'].includes(next.kind))codex.clear();
    if(next.kind==='rest_none')return;
    const progress=()=>{
      if(isCodex)return el('p',null,()=>codexProgressText(rest.chat));
      const line=chatProgress(rest.chat);
      return el('p',null,()=>t(line.key,line.params));
    };
    const charactersLink=()=>{const link=el('a','button',()=>t('welcome.result.characters_link'));
      link.href=`/stories/${encodeURIComponent(current.story.id)}/characters`;return actions(link)};
    const opener=(label,action)=>{
      if(isCodex){
        const group=el('div','welcome-action');
        const working=next.kind==='rest_wait'||(action==='rest_memory'&&rest.memory_open);
        codex.actionControls(group,{action,label:working?'welcome.codex.again':'welcome.codex.'+action,
          working,rejected:rest.chat.rejected,restart:action==='rest_extract'&&(working||next.stale)});
        return group;
      }
      const button=el('button',null,()=>t(label));button.type='button';
      button.addEventListener('click',async()=>{button.disabled=true;
        try{if(action==='rest_memory')restMemoryAsked=true;await openClaude(action,'welcome-result-claude-missing');await refresh();if(ask===epoch)result().catch(failed)}
        catch(error){failed(error)}finally{button.disabled=false}});
      return actions(button)};
    if(next.kind==='rest_extract'){
      block.append(el('p',null,()=>t(isCodex?'welcome.codex.use':'welcome.result.claude_rest_about')));
      if(next.stale)block.append(el('p','welcome-unavailable',()=>t('welcome.claude.stale')));
      block.append(opener('welcome.result.claude_rest_extract','rest_extract'));
    }
    if(next.kind==='rest_wait'){
      block.append(progress());
      if(!isCodex)block.append(el('p',null,()=>t('welcome.claude.send_hint')));
      block.append(opener('welcome.claude.again','rest_extract'));
    }
    if(next.kind==='rest_review')block.append(el('p',null,()=>t(isCodex?'welcome.codex.rest_review':'welcome.result.claude_rest_review')),charactersLink());
    if(next.kind==='rest_ages')block.append(el('p','welcome-unavailable',()=>t(isCodex?'welcome.codex.rest_ages':'welcome.result.claude_rest_ages')),charactersLink());
    if(next.kind==='rest_mode')block.append(...(isCodex?modeHint():[el('p','welcome-unavailable',()=>t('welcome.claude.memory_obscura'))]));
    if(next.kind==='rest_memory')block.append(progress(),opener(restMemoryAsked?'welcome.claude.again':'welcome.result.claude_rest_memory','rest_memory'));
    if(next.kind==='rest_done')block.append(el('p',null,()=>t('welcome.result.claude_rest_done')));
    if(next.kind!=='rest_wait'&&!(next.kind==='rest_memory'&&(isCodex?rest.memory_open:restMemoryAsked)))return;
    if(isCodex){
      pollChat(ask,()=>JSON.stringify([restChatAction(state()),state().rest?.chat]),()=>result().catch(failed),REST_POLL_MS);
      return;
    }
    const seen=JSON.stringify([next,rest.chat]);
    const poll=async()=>{
      if(ask!==epoch)return;
      try{await refresh()}catch{if(ask===epoch)timer=setTimeout(poll,REST_POLL_MS*3);return}
      if(ask!==epoch)return;
      if(JSON.stringify([restChatAction(state()),state().rest?.chat])!==seen){result().catch(failed);return}
      timer=setTimeout(poll,REST_POLL_MS);
    };
    timer=setTimeout(poll,REST_POLL_MS);
  }

  // Wizard polish #27: leaving step 6 stops its polling, so a run finishing elsewhere never moves the person.
  return {draw,result:()=>result().catch(failed),stop(){clearTimeout(timer);epoch++}};
}
