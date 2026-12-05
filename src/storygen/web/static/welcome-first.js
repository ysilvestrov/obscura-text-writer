// ONBOARDING-WIZARD step 6: the characters, ages and memory of the first chapters. The server names the one next action
// (`first.next`, from facts); the page renders it with the run preview's upper bound beside the expected price, starts
// the run over the first chapters and follows it until the state changes. Proposal accept reuses the characters page's
// request body (acceptBody, defaultSelection), so both pages send the same thing.
import {t,uiText,diagnostic,getLocale} from "/static/i18n.js";
import {acceptBody,defaultSelection} from "/static/character-extract.js";
import {firstAction,progressLine,memoryRows} from "/static/welcome-state.js";

const POLL_MS=2000;  // as run-progress.js
const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);

export function installFirst({document,api,json,state,refresh,putState,show,failed}){
  const $=id=>document.getElementById(id);
  const say=(element,render)=>uiText(element,'textContent',render);
  const box=$('welcome-first-action');
  let epoch=0,timer=null;
  const el=(tag,className,render)=>{const node=document.createElement(tag);if(className)node.className=className;if(render)say(node,render);return node};
  const storyPath=()=>`/api/stories/${encodeURIComponent(state().story.id)}`;
  const title=sceneId=>{const first=state().first;const at=first.scene_ids.indexOf(sceneId);return at>=0?first.titles[at]:sceneId};
  // Wizard polish #2: a sum below a cent reads «< $0.01», never every small run as ~$0.01.
  const expectedText=expected=>expected==null?t('welcome.cost.expected_unknown'):Number(expected)<0.01?t('welcome.cost.expected_small'):t('welcome.cost.expected',{p0:expected});
  function costLine(upper,expected){
    return el('p','welcome-cost',()=>[upper!=null?t('welcome.cost.upper',{p0:upper}):t('welcome.cost.upper_unknown'),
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
  async function again(){const ask=epoch;await refresh();if(ask===epoch)draw()}  // stop() during the read leaves the page where it is

  function draw(){
    clearTimeout(timer);
    const ask=++epoch,first=state().first;
    if(!first)return;
    say($('welcome-first-range'),()=>t('welcome.first.range',{p0:first.words}));
    $('welcome-first-scenes').replaceChildren(...first.titles.map(name=>{const row=document.createElement('li');row.textContent=name;return row}));
    const line=progressLine(first);
    say($('welcome-first-progress'),()=>t(line.key,{p0:t(line.p0),p1:t(line.p1)}));
    const action=firstAction(first);
    box.dataset.kind=action.kind;box.replaceChildren();
    const render={extract,review,ages,build,wait,resume,topup}[action.kind];
    if(action.kind==='consent'){show('manuscript');return}
    if(action.kind==='done'){show('result');return}
    if(render)render(action,first,ask).catch(error=>{if(ask===epoch)failed(error)});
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

  async function review(action,first,ask){
    const [found,material]=await Promise.all([api(`${storyPath()}/character-proposal`,{fresh:true}),api(`${storyPath()}/characters`)]);
    if(ask!==epoch)return;
    const proposal={...found.proposal,run_id:found.run_id};  // as the characters page's loadProposal
    const names=new Map([...(material.cards||[]).map(card=>[card.id,card.name]),...proposal.cards.map(card=>[card.key,card.name])]);
    const selection=defaultSelection(proposal);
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
      for(const item of card.other_names){const key=`n:${card.key}:${item.name}`;
        items.push(tick(selection.names.has(key),()=>item.name,on=>on?selection.names.add(key):selection.names.delete(key)))}
      if(card.quotes?.[0])items.push(el('small','muted',()=>quoted(card.quotes[0].quote)));
      return items;
    }));
    if(proposal.protagonist)box.append(tick(selection.protagonist,()=>t('welcome.review.protagonist',{p0:names.get(proposal.protagonist.ref)||proposal.protagonist.ref}),
      on=>{selection.protagonist=on}));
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
    const open=$('welcome-result-open'),restButton=$('welcome-result-rest');
    open.href=`/stories/${encodeURIComponent(current.story.id)}`;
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
      el('li',null,()=>t('welcome.result.memory_row',{p0:row.source_title,p1:row.text}))),'welcome.result.no_memory');
    if(!rest)return;
    const scenes=(await api(storyPath(),{fresh:true})).scenes.filter(scene=>!scene.trashed_at).sort((a,b)=>a.position-b.position);
    const lastScene=scenes.at(-1)?.id;
    const plan=await api(`${storyPath()}/character-extract/preview`,json('POST',{group_words:5000,from_scene_id:rest.from_scene_id,until_scene_id:lastScene}));
    if(ask!==epoch)return;
    const upper=plan.cost?.total_usd??null,expected=rest.expected_usd?.extract??null;
    say(restButton,()=>t('welcome.result.rest',{p0:[upper!=null?t('welcome.cost.upper',{p0:upper}):t('welcome.cost.upper_unknown'),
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

  // Wizard polish #27: leaving step 6 stops its polling, so a run finishing elsewhere never moves the person.
  return {draw,result:()=>result().catch(failed),stop(){clearTimeout(timer);epoch++}};
}
