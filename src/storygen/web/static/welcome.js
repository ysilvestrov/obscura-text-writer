// ONBOARDING-WIZARD (spec 2026-12-05 §6): the /welcome page. The server decides the step and the next action
// (GET /api/onboarding/state); the page renders one step and lets the author go back to the steps already passed.
// Steps 1–4: the way, the OpenRouter key, the bundle with its budget (kept on the page) and the writing mode, which
// saves the route in one PUT and offers it to the books the library already has. The Claude way (ONBOARDING-WIZARD-S16)
// replaces the key and the bundle with the Claude Desktop step and saves a route of kind claude_chat.
import {moneyValue} from './amounts.js';
import {api,json} from "/static/api.js";
import {t,uiText,getLocale,diagnostic} from "/static/i18n.js";
import {confirmDialog} from "/static/dialogs.js";
import {keyMessage,bundleCards,budgetBody,budgetProblem,navAllowed,routeKind,visibleSteps,chatRouteBody,adultWarning,modeChoice}
  from "/static/welcome-state.js";
import {installFirst} from "/static/welcome-first.js";
import {installClaudeStep} from "/static/welcome-claude.js";
import {installCodex} from "/static/welcome-codex.js";

export function installWelcome({document}){
  const main=document.querySelector('#welcome');
  if(!main)return;
  const $=id=>document.getElementById(id);
  const sections=[...main.querySelectorAll('.welcome-step')];
  const say=(element,render)=>uiText(element,'textContent',render);
  const status=$('welcome-status');
  let state=null,bundle=null,replacing=false,preview=null,budgetFilled=false,bundleAsk=0,reached='way';
  let initialRead;

  async function refresh(){state=await api('/api/onboarding/state',{fresh:true})}
  // Only the fields sent change; a 409 (another tab) re-reads the record once and sends again.
  async function putState(fields){
    if(!state)await initialRead;
    for(let attempt=0;;attempt++){
      try{state.record=await api('/api/onboarding/state',json('PUT',{expected_revision:state.record.revision,...fields}));return}
      catch(error){if(error.status!==409||attempt>0)throw error;await refresh()}
    }
  }
  const failed=error=>say(status,()=>diagnostic(error.message));

  function show(step){
    if(step==='first'&&!state?.model_setup_required&&state?.first?.consent_missing?.length)step='manuscript';  // no step 6 without consent (MODEL-003)
    if(step!==main.dataset.step){codex.clear();first.stop()}
    main.dataset.step=step;
    if(navAllowed(reached,{step,story:true}))reached=step;  // the later of the two
    if(step!=='first'&&step!=='result')first.stop();  // wizard polish #27: a run finishing elsewhere never moves the person
    for(const section of sections)section.hidden=section.dataset.step!==step;
    drawNav();
    say(status,()=>'');
    if(step==='claude')claude.draw();
    if(step==='codex')codex.drawConnection();
    if(step==='key'){replacing=false;say($('welcome-key-result'),()=>'');drawKey()}
    if(step==='bundle')loadBundles();
    if(step==='mode')drawMode();
    if(step==='manuscript')drawManuscript();
    if(step==='first')first.draw();
    if(step==='result')first.result();
  }
  // #528: a step asked for before the first read of the state waits for it; the read's own show() runs first, so the click
  // wins. The buttons of the top navigation come disabled in the page: only drawNav() knows which steps are reached.
  const go=step=>state?show(step):initialRead.then(()=>show(step)).catch(failed);
  main.querySelectorAll('[data-goto]').forEach(button=>button.addEventListener('click',()=>show(button.dataset.goto)));
  // Wizard polish #30: only the steps reached so far open; steps 6–7 need the wizard's book.
  // ONBOARDING-WIZARD-S16: only the steps of the way being taken, numbered without gaps.
  function drawNav(){
    const visible=visibleSteps(state.codex_available===false&&routeKind(state)==='codex_chat'?null:routeKind(state));
    for(const button of main.querySelectorAll('[data-goto]')){
      const at=visible.indexOf(button.dataset.goto);
      button.closest('li').hidden=at<0;
      button.querySelector('.welcome-step-number').textContent=`${at+1}.`;
      button.disabled=at<0||!navAllowed(button.dataset.goto,state,reached);
    }
  }

  // Step 1: choose the default provider or a local chat client.
  $('welcome-way-openrouter').addEventListener('click',async()=>{
    try{await putState({step:'key',route_kind:'openrouter'});show('key')}catch(error){failed(error)}
  });
  $('welcome-way-claude').addEventListener('click',async()=>{
    try{await putState({step:'claude',route_kind:'claude_chat'});show('claude')}catch(error){failed(error)}
  });

  $('welcome-way-chatgpt').addEventListener('click',async()=>{
    try{await putState({step:'codex',route_kind:'codex_chat'});show('codex')}catch(error){failed(error)}
  });
  const codex=installCodex({document,api,json,state:()=>state,show:go,refreshWork:async (action,valid)=>{
    const step=main.dataset.step;
    await refresh();
    if(!valid()||step!==main.dataset.step||routeKind(state)!=='codex_chat')return;
    if(step==='first')first.draw();
    if(step==='result'&&action.startsWith('rest_'))await first.result();
  }});
  document.addEventListener('ui-locale-changed',()=>{
    codex.clear();
    if(routeKind(state)!=='codex_chat')return;
    if(main.dataset.step==='first')first.draw();
    if(main.dataset.step==='result')first.result();
  });

  // Step 2 of the Claude way: write Obscura into Claude Desktop's settings; «Далі» always, as Obscura cannot see Claude read it.
  const claude=installClaudeStep({document,api});
  $('welcome-claude-next').addEventListener('click',()=>go('mode'));

  // Step 2: a new key is checked for free and stored only when OpenRouter accepts it; a key from .env is never replaced.
  function drawKey(){
    const {present,source}=state.key;
    $('welcome-key-saved').hidden=!(present&&source==='store')||replacing;
    $('welcome-key-env').hidden=source!=='env';
    $('welcome-key-new').hidden=present&&!replacing;
    $('welcome-key-replace').hidden=!present||source==='env'||replacing;
    $('welcome-key-next').hidden=!present;
  }
  $('welcome-key-replace').addEventListener('click',()=>{replacing=true;drawKey();$('welcome-key-input').focus()});
  $('welcome-key-check').addEventListener('click',async()=>{
    const button=$('welcome-key-check'),input=$('welcome-key-input'),result=$('welcome-key-result');
    const value=$('welcome-key-new').hidden?null:input.value;
    button.disabled=true;
    try{
      const check=await api('/api/onboarding/openrouter/key',json('POST',{value}));
      say(result,()=>t(keyMessage(check)));
      if(check.ok){input.value='';replacing=false;await refresh();drawKey()}
    }catch(error){
      // 409: the key comes from .env — the answer is the check itself, without a detail.
      if(error.status===409&&error.data?.reason)say(result,()=>t(keyMessage(error.data)));
      else say(result,()=>diagnostic(error.message));
    }finally{button.disabled=false}
  });
  $('welcome-key-next').addEventListener('click',async()=>{
    try{await putState({step:'bundle'});show('bundle')}catch(error){failed(error)}
  });

  // Step 3: the bundles against the live catalog; the choice and the budget stay on the page until step 4.
  async function loadBundles(){
    const box=$('welcome-bundles'),note=$('welcome-bundles-status'),retry=$('welcome-bundles-retry');
    const ask=++bundleAsk;  // wizard polish #9: only the newest load draws the cards
    retry.hidden=true;say(note,()=>t('welcome.bundle.loading'));
    if(state.route?.kind==='openrouter'&&!budgetFilled){  // a Claude route has no bundle and no budget
      $('welcome-budget-story').value=state.route.budget_limit_usd;$('welcome-budget-run').value=state.route.run_limit_usd;
      bundle=bundle??state.route.bundle_id;
    }
    budgetFilled=true;
    let options;
    try{options=await api('/api/onboarding/bundles',{fresh:true})}
    catch(error){if(ask!==bundleAsk)return;box.replaceChildren();say(note,()=>diagnostic(error.message));retry.hidden=false;validate();return}
    if(ask!==bundleAsk)return;
    box.replaceChildren();say(note,()=>'');
    for(const card of bundleCards(options,getLocale())){
      const label=document.createElement('label'),input=document.createElement('input');
      const name=document.createElement('strong'),about=document.createElement('small'),price=document.createElement('span');
      label.className='welcome-card';input.type='radio';input.name='welcome-bundle';input.value=card.id;
      input.disabled=!card.available;input.checked=card.available&&card.id===bundle;
      input.addEventListener('change',()=>{bundle=card.id;validate()});
      name.textContent=card.name;about.textContent=card.description;price.className='welcome-price';
      say(price,()=>moneyValue(card.price)!==null?t('welcome.bundle.price',{p0:card.price}):t('welcome.bundle.no_price'));
      label.append(input,name,about,price);
      if(!card.available){
        const reason=document.createElement('small');reason.className='welcome-unavailable';
        say(reason,()=>diagnostic(card.reason));label.append(reason);label.classList.add('is-unavailable');
      }
      box.append(label);
    }
    if(bundle&&!options.some(option=>option.id===bundle&&option.available))bundle=null;
    validate();
  }
  function validate(){
    const problem=bundle?budgetProblem($('welcome-budget-story').value.trim(),$('welcome-budget-run').value.trim()):'welcome.bundle.pick';
    $('welcome-bundle-next').disabled=problem!==null;
    say($('welcome-budget-hint'),()=>t(problem??'welcome.budget.hint'));
  }
  for(const id of ['welcome-budget-story','welcome-budget-run'])$(id).addEventListener('input',validate);
  $('welcome-bundles-retry').addEventListener('click',loadBundles);
  $('welcome-bundle-next').addEventListener('click',()=>show('mode'));

  // Step 4: one PUT /api/onboarding/route with the bundle, the budget and the mode; then the books already there.
  // On the Claude way the cards are «Пише Claude» and «Пишу сам», on OpenRouter «Пишу з ШІ» and «Пишу сам».
  const chatWay=()=>['claude_chat','codex_chat'].includes(routeKind(state));
  let modeKind=null;  // the way the mode cards were last drawn for
  function drawMode(){
    $('welcome-apply-all').hidden=true;$('welcome-mode-error').hidden=true;
    const kind=routeKind(state)||'openrouter',inputs=[...document.querySelectorAll('input[name="welcome-mode"]')];
    const fits=input=>{
      const cardKind=input.closest('label').dataset.kind;
      return !cardKind||(cardKind==='chat'?chatWay():cardKind===kind);
    };
    const modePrefix=kind==='codex_chat'?'welcome.codex.':'welcome.mode.chat.';
    say($('welcome-chat-mode-name'),()=>t(modePrefix+(kind==='codex_chat'?'writes':'name')));
    say($('welcome-chat-mode-about'),()=>t(modePrefix+(kind==='codex_chat'?'writes_about':'about')));
    // A choice made on this way stays until a route of this kind is saved; switching ways starts from the default.
    const kept=state.route?.kind===kind||modeKind!==kind?null:inputs.find(input=>input.checked&&fits(input))?.value;
    modeKind=kind;
    const choice=kept??modeChoice(kind,state.route);
    for(const input of inputs){input.closest('label').hidden=!fits(input);input.checked=fits(input)&&input.value===choice}
  }
  async function saveChatRoute(mode){
    const button=$('welcome-mode-next'),error=$('welcome-mode-error');
    button.disabled=true;error.hidden=true;
    try{state.route=await api('/api/onboarding/route',json('PUT',chatRouteBody(routeKind(state),mode,state.route?.revision)))}
    catch(failure){
      error.hidden=false;say(error,()=>diagnostic(failure.message));
      if(failure.status===409)await refresh().catch(()=>{});
      return;
    }finally{button.disabled=false}
    await finish();  // a Claude route sets no models, so there is nothing to apply to the books already there
  }
  async function finish(){
    try{await putState({step:'manuscript'});await refresh();show('manuscript')}catch(error){failed(error)}
  }
  $('welcome-mode-next').addEventListener('click',async()=>{
    const checked=[...document.querySelectorAll('input[name="welcome-mode"]')].find(input=>input.checked&&!input.closest('label').hidden);
    if(chatWay()){await saveChatRoute(checked?.value||'chat');return}
    if(!bundle||budgetProblem($('welcome-budget-story').value.trim(),$('welcome-budget-run').value.trim())){show('bundle');return}
    const button=$('welcome-mode-next'),error=$('welcome-mode-error');
    const mode=checked?.value||'obscura';
    const fromCodex=state.route?.kind==='codex_chat'&&state.story;
    button.disabled=true;error.hidden=true;
    try{
      state.route=await api('/api/onboarding/route',json('PUT',budgetBody(bundle,$('welcome-budget-story').value.trim(),
        $('welcome-budget-run').value.trim(),mode,state.route?.revision??null)));
      if(fromCodex){await finish();return}
      preview=await api('/api/onboarding/route/apply-all/preview',json('POST',{}));
    }catch(failure){
      // A catalog failure (no connection, a bad key) or a route changed elsewhere: the server's text; «Далі» tries again.
      error.hidden=false;say(error,()=>diagnostic(failure.message));
      if(failure.status===409)await refresh().catch(()=>{});
      return;
    }finally{button.disabled=false}
    if(preview.apply.length||preview.skipped.length)drawApply();else await finish();
  });
  function drawApply(){
    const block=$('welcome-apply-all'),list=$('welcome-apply-all-skipped');
    block.hidden=false;
    say($('welcome-apply-all-count'),()=>t('welcome.apply.count',{p0:preview.apply.length}));
    say($('welcome-apply-all-done'),()=>'');
    list.replaceChildren(...preview.skipped.map(item=>{
      const row=document.createElement('li');say(row,()=>`«${item.title}» — ${diagnostic(item.reason)}`);return row;
    }));
    block.querySelector('.welcome-apply-skipped').hidden=!preview.skipped.length;
    $('welcome-apply-all-do').disabled=!preview.apply.length;
  }
  $('welcome-apply-all-do').addEventListener('click',async()=>{
    const button=$('welcome-apply-all-do');
    if(!await confirmDialog(t('welcome.apply.confirm',{p0:preview.apply.length})))return;
    button.disabled=true;
    try{
      const done=await api('/api/onboarding/route/apply-all',json('POST',{revision_token:preview.revision_token}));
      say($('welcome-apply-all-done'),()=>t('welcome.apply.done',{p0:done.applied.length}));
    }catch(error){
      button.disabled=false;say($('welcome-apply-all-done'),()=>diagnostic(error.message));
      // Wizard polish #29: the books changed since the preview — read it again, so the next click carries a fresh token.
      if(error.status===409){try{preview=await api('/api/onboarding/route/apply-all/preview',json('POST',{}));drawApply();
        say($('welcome-apply-all-done'),()=>diagnostic(error.message))}catch(again){failed(again)}}
    }
  });
  $('welcome-apply-all-next').addEventListener('click',finish);

  // Step 5: the manuscript through the library's import dialog (wizard mode: rating required, a flat book) or the built-in
  // sample; then the consent for the bundle models when the book's rating needs it.
  const ROLE_KEYS={planner:'m_38c94c25c4af',writer:'m_75515c07207a',editor:'m_65d42cf1679c',memory:'role.memory'};  // roles.py
  function drawManuscript(){
    const current=$('welcome-manuscript-current'),missing=state.model_setup_required?[]:state.first?.consent_missing||[];
    current.hidden=!state.story;
    if(state.story)say(current,()=>t('welcome.manuscript.current',{p0:state.story.title}));
    const blocked=$('welcome-manuscript-blocked'),reason=state.story?.blocked;  // wizard polish #22
    blocked.hidden=!reason;say(blocked,()=>reason?diagnostic(reason):'');
    $('welcome-claude-adult').hidden=!adultWarning(state);  // a soft warning: the import is never blocked
    $('welcome-consent').hidden=!missing.length;
    $('welcome-consent-models').replaceChildren(...(state.first?.consent_models||[]).map(item=>{
      const row=document.createElement('li');say(row,()=>t('welcome.consent.role',{p0:t(ROLE_KEYS[item.role]||item.role),p1:item.model}));return row;
    }));
    $('welcome-manuscript-next').hidden=!state.story||missing.length>0||!!reason;
  }
  async function imported(storyId){
    try{await putState({story_id:storyId});await refresh();show(state.step)}catch(error){failed(error)}
  }
  $('welcome-sample').addEventListener('click',async()=>{
    const button=$('welcome-sample');button.disabled=true;
    try{const book=await api('/api/onboarding/sample',json('POST',{language:getLocale()==='en'?'en':'uk'}));await imported(book.story_id)}
    catch(error){failed(error)}finally{button.disabled=false}
  });
  $('welcome-consent-agree').addEventListener('click',async()=>{
    const button=$('welcome-consent-agree');button.disabled=true;
    try{await api('/api/onboarding/consent',json('POST',{}));await refresh();show(state.step)}
    catch(error){failed(error)}finally{button.disabled=false}
  });
  $('welcome-manuscript-next').addEventListener('click',()=>show('first'));

  // Step 6: one next action over the first chapters (welcome-first.js).
  const first=installFirst({document,api,json,state:()=>state,refresh,putState,show,failed,codex});

  // «Пропустити»: the wizard is closed for good (as the library invite's «Закрити»), so the library no longer sends here.
  $('welcome-skip').addEventListener('click',async event=>{
    event.preventDefault();
    try{await putState({dismissed:true})}catch(error){failed(error);return}
    globalThis.location.assign('/');
  });

  initialRead=refresh();
  initialRead.then(()=>show(state.step)).catch(failed);
  // Wizard polish #26: a page restored by «Назад» from the workspace reads the facts again.
  globalThis.addEventListener('pageshow',event=>{if(event.persisted)refresh().then(()=>show(state.step)).catch(failed)});
  return {main,show,imported};
}
