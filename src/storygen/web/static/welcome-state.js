// ONBOARDING-WIZARD (steps 1–7): pure functions of the /welcome page; no imports, so node tests load the module directly.

// The i18n key of the answer of POST /api/onboarding/openrouter/key (KeyCheck: ok, reason, is_free_tier, source).
export function keyMessage(check){
  if(check?.ok)return check.is_free_tier===true?'welcome.key.ok_free':'welcome.key.ok';
  return {invalid:'welcome.key.invalid',key_limit:'welcome.key.limit',env_set:'welcome.key.env_set'}[check?.reason]||'welcome.key.network';
}

// The same amount form as the core's route limits: up to 10 digits, up to 9 decimals, greater than zero.
const USD=/^[0-9]{1,10}(\.[0-9]{1,9})?$/;
export const validUsd=text=>typeof text==='string'&&USD.test(text)&&Number(text)>0;

// null when the story and run limits can be saved; otherwise the i18n key of the explanation.
export function budgetProblem(budget,run){
  if(!validUsd(budget)||!validUsd(run))return 'welcome.budget.invalid';
  return Number(run)>Number(budget)?'welcome.budget.run_over':null;
}

// GET /api/onboarding/bundles → the cards of step 3, in the page's language.
export function bundleCards(options,locale){
  const pick=value=>value?.[locale]??value?.uk??null;
  return options.map(option=>({id:option.id,name:pick(option.name)??option.id,description:pick(option.description)??'',
    price:option.price_10k_words_usd??null,available:option.available===true,reason:option.reason??null}));
}

// The body of PUT /api/onboarding/route (RouteUpdate); `revision` is null for the first save, else the saved route's.
export function budgetBody(bundleId,budget,run,mode,revision){
  return {bundle_id:bundleId,budget_limit_usd:budget,run_limit_usd:run,writing_mode:mode,expected_revision:revision??null};
}

// Step 6: the one action of `first.next` (wizard_state) with its prices — the expected one from the state; the upper bound
// comes from the run preview the page reads for that action.
export function firstAction(first){
  const expected=first.next==='extract'?first.expected_usd?.extract:first.next==='build'?first.expected_usd?.memory:null;
  return {kind:first.next,label:'welcome.first.'+first.next,cost:{upper:null,expected:expected??null}};
}

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const STOPPED=new Set(['paused','failed','interrupted','needs_review','alternative']);
function runKey(run){
  if(!run)return 'welcome.run.none';
  if(ACTIVE.has(run.state))return 'welcome.run.active';
  if(STOPPED.has(run.state))return run.quota?'welcome.run.quota':'welcome.run.stopped';
  return run.state==='completed'?'welcome.run.done':'welcome.run.none';
}
// One progress line for the character search (p0) and the memory build (p1), as i18n keys.
export function progressLine(first){
  return {key:'welcome.progress',p0:runKey(first.extract),p1:runKey(first.memory)};
}

// Wizard polish #32: step 7's memory rows by the scene they came from (the server lists them by claim), open rows only.
export function memoryRows(rows,limit=12){
  return rows.map((row,at)=>({row,at})).filter(({row})=>!row.closed)
    .sort((a,b)=>(a.row.source_scene??Infinity)-(b.row.source_scene??Infinity)||a.at-b.at).slice(0,limit).map(({row})=>row);
}

// Wizard polish #30: the steps a step button may open — the server's step and those before it; steps 6–7 need the book.
const STEP_ORDER=['way','claude','codex','key','bundle','mode','manuscript','first','result'];
// `reached`: the furthest step shown on this page; steps 1–4 move on before the facts do (the route is saved only after step 4).
export function navAllowed(step,state,reached='way'){
  if((step==='first'||step==='result')&&!state?.story)return false;
  return STEP_ORDER.indexOf(step)<=Math.max(STEP_ORDER.indexOf(state?.step??'way'),STEP_ORDER.indexOf(reached));
}

// ONBOARDING-WIZARD-S16: the way being taken — the one chosen on step 1 before the route is saved, else the saved route's.
export const routeKind=state=>state?.record?.route_kind??state?.kind??null;

// The steps of the top navigation for a way: the Claude way has no key and no bundle, OpenRouter no Claude Desktop step.
export function visibleSteps(kind){
  if(kind==='codex_chat')return ['way','codex','mode','manuscript','first','result'];
  return STEP_ORDER.filter(step=>step!=='codex'&&(kind==='claude_chat'?step!=='key'&&step!=='bundle':step!=='claude'));
}

// The body of PUT /api/onboarding/route for the Claude way (RouteUpdate with kind 'claude_chat').
export function chatRouteBody(kind,mode,revision){
  return {kind,writing_mode:mode,expected_revision:revision??null};
}

export const claudeRouteBody=(mode,revision)=>chatRouteBody('claude_chat',mode,revision);

// Step 5: a soft warning only — Claude may refuse tasks of an adult book; nothing is blocked.
export function adultWarning(state){
  return routeKind(state)==='claude_chat'&&(state?.story?.content_rating?.sexual??0)>=1;
}

// Step 4: the card to check — the saved mode when the saved route is of this kind and the kind allows it, else the default.
const MODES={claude_chat:['chat','author'],codex_chat:['chat','author'],openrouter:['obscura','author']};
export function modeChoice(kind,savedRoute){
  const type=Object.hasOwn(MODES,kind)?kind:'openrouter';
  const modes=MODES[type];
  return savedRoute?.kind===type&&modes.includes(savedRoute.writing_mode)?savedRoute.writing_mode:modes[0];
}

// ONBOARDING-WIZARD-S17, step 6 of the Claude way: the progress line of `first.chat` (or `rest.chat`) — the group Claude is on
// while the search is unfinished, else the scenes whose memory is current.
const unfinished=extract=>!!extract&&extract.done<extract.total;
export function chatProgress(chat){
  if(unfinished(chat?.extract))return {key:'welcome.claude.progress_extract',params:{p0:Math.min(chat.extract.done+1,chat.extract.total),p1:chat.extract.total}};
  return {key:'welcome.claude.progress_memory',params:{p0:chat?.memory?.done??0,p1:chat?.memory?.total??0}};
}
// What «Відкрити Claude ще раз» opens while Claude works (`first.next === 'chat'`).
export const chatAction=first=>unfinished(first?.chat?.extract)?'extract':'memory';
// Rejected answers in a row after which the page explains the refusals and offers the OpenRouter way.
export const REJECTED_LIMIT=3;

// LOCATION-ENTRIES §5: the book's one proposal is of the pass over places — the wizard does not review it (no
// `proposal_pending`) and links to «Локації», where it is reviewed; null otherwise.
export function placesProposalHref(state){
  return state?.first?.proposal_scope==='places'&&state?.story?.id?`/stories/${encodeURIComponent(state.story.id)}/locations`:null;
}

// Step 7 of the Claude way: the rest of the book in Claude, by the same order as step 6 (search, review, ages, memory).
export function restChatAction(state){
  const chat=state?.rest?.chat;
  if(!chat)return {kind:'rest_none'};
  if(!chat.extract||chat.extract.stale)return {kind:'rest_extract',stale:!!chat.extract?.stale};
  if(unfinished(chat.extract))return {kind:'rest_wait'};
  if(state.first?.proposal_pending)return {kind:'rest_review'};
  const ages=state.rest.ages;
  if(ages&&(ages.missing?.length||ages.minors?.length||ages.empty_cast?.length||ages.dangling?.length))return {kind:'rest_ages'};
  if(chat.memory_writable===false)return {kind:'rest_mode'};
  return {kind:(chat.memory?.done??0)<(chat.memory?.total??0)?'rest_memory':'rest_done'};
}

// The request kept after a 409 claude_missing ({action, story_id, query}) is shown only beside the action and the book it
// was made for; a state without a Claude action shows none.
export const queryFor=(last,action,storyId)=>last&&action&&last.action===action&&last.story_id===storyId?last.query:null;
