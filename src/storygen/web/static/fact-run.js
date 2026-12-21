import {t,uiText,diagnostic} from './i18n.js';
import {operationReason,freeRun,freeCallsText} from './run-readiness.js';
import {showDiagnostic} from './role-settings-link.js';
// FACT-CHECK-S09, MEMORY-FACTS-S09: one dialog previews and starts the memory supplement (`memory_facts`) and the fact check
// (`fact_check`), for the book or the open scene. The preview is read when the dialog opens and calls no model; nothing
// starts without «Запустити», which sends the fingerprint of the preview shown. A 409 for a changed plan reads the preview
// again and asks the author to check it. The run itself lives in the run row (pause, cancel, resume).

const MODES={
  memory_facts:{path:'memory-facts',title:'fact_run.ui.extend',fingerprint:'memory_facts_plan_fingerprint',changed:'memory_facts.server.plan_changed'},
  fact_check:{path:'fact-check',title:'fact_run.ui.check',fingerprint:'fact_check_plan_fingerprint',changed:'fact_check.server.plan_changed'},
};
const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const roleName=role=>role==='memory'?t('role.memory'):t('m_2a1a4e4b0a6f');
const modelName=model=>`${model.provider} / ${model.model}`+(model.effort?` (${model.effort})`:'');
let installed=null;

// The lines of the preview, each a function of the current language.
export function previewLines(mode,plan){
  const lines=[],say=(key,params={})=>lines.push(()=>t(key,params)),cost=plan.cost||{};
  if(plan.scenes?.length)say('fact_run.ui.scenes',{p0:plan.scenes.length});
  if(plan.calls_bound){
    if(freeRun(plan.cost,[plan.model,...Object.values(plan.models||{})]))lines.push(()=>freeCallsText(plan.calls_bound));
    else if(cost.total_usd==null)lines.push(()=>cost.reason?t('fact_run.ui.cost_unknown_reason',{p0:plan.calls_bound,p1:diagnostic(cost.reason)}):t('fact_run.ui.cost_unknown',{p0:plan.calls_bound}));
    else if(cost.typical_usd==null)say('fact_run.ui.cost_bound',{p0:plan.calls_bound,p1:cost.total_usd});
    else say('fact_run.ui.cost',{p0:plan.calls_bound,p1:cost.total_usd,p2:cost.typical_usd});
  }
  if(plan.untagged)say('fact_run.ui.untagged',{p0:plan.untagged});
  const models=mode==='memory_facts'?[['auditor',plan.model]]:[['memory',plan.models?.arbiter],['auditor',plan.models?.judge]];
  for(const [role,model] of models)if(model)lines.push(()=>t('fact_run.ui.model',{p0:roleName(role),p1:modelName(model)}));
  if(mode==='memory_facts')say('fact_run.ui.measured',{p0:plan.measured.model,p1:plan.measured.effort});
  else say('fact_run.ui.measured_models',{p0:`${plan.measured.memory.model}, ${plan.measured.auditor.model} (${plan.measured.auditor.effort})`});
  if(plan.experimental)say('fact_run.ui.experimental');
  if(plan.prompt_json)say('fact_run.ui.prompt_json');
  const warning=plan.warning;
  if(warning?.scenes_without_facts)say('fact_run.ui.incomplete',{p0:warning.scenes_without_facts,p1:warning.scenes});
  if(warning?.stale_facts)say('fact_run.ui.stale_facts',{p0:warning.stale_facts});
  if(warning?.series_start)say('fact_run.ui.series');
  for(const hint of plan.limits_hint||[])lines.push(()=>t('fact_run.ui.limit',{p0:roleName(hint.role),p1:t('fact_run.ui.limit_'+hint.kind),p2:hint.need,p3:hint.have}));
  say('fact_run.ui.irreversible');
  return lines;
}

// The consent text of a resume from the run row: the preview's own lines with the calls that are left; null for other runs.
export function factConfirmationText(operation){
  if(!operation?.measured)return null;
  const lines=previewLines('models' in operation?'fact_check':'memory_facts',{...operation,calls_bound:operation.calls});
  return [...lines.map(line=>line()),t('fact_run.ui.continue')].join('\n');
}

export function openFactRun(mode,sceneId=null,again=false){installed?.open(mode,sceneId,again)}

export function installFactRun({api,json,notice,refresh,document,state}){
  const dialog=document.querySelector('#fact-run-dialog');
  if(!dialog||!state.storyId)return;
  const part=name=>document.querySelector('#fact-run-'+name);
  const title=part('title'),scope=part('scope'),book=part('book'),one=part('scene'),sceneLabel=part('scene-label'),lines=part('lines'),
    skipped=part('skipped'),skippedList=part('skipped-list'),reasonNode=part('reason'),status=part('status'),submit=part('submit'),cancel=part('cancel');
  const items={memory_facts:document.querySelector('#story-menu-memory-facts'),fact_check:document.querySelector('#story-menu-fact-check')};
  const storyPath=()=>`/api/stories/${encodeURIComponent(state.storyId)}`;
  let mode='fact_check',sceneId=null,again=false,plan=null,loading=false,busy=false,epoch=0,opener=null;
  const name=scene=>`${scene.position+1}. ${scene.title}`;  // author text, never localized
  const say=(node,render)=>{if(render)uiText(node,'textContent',render);else uiText(node,'textContent',()=>'')};
  const running=()=>[state.workspaceRun,...(state.workspaceRuns||[])].some(run=>ACTIVE.has(run?.state));
  const blocked=()=>!plan?'':running()?t('fact_run.ui.run_active'):operationReason(state,plan);

  const repeats=()=>again&&!!sceneId;  // «again» is asked for one scene; the whole book is never bought again by it
  const drawTitle=()=>uiText(title,'textContent',()=>t(repeats()?'fact_run.ui.again':MODES[mode].title));
  function renderMenu(){
    const readOnly=state.view?.long_prose===false&&(state.view?.book_structure?.kind==='structured'||!!state.view?.story?.series_id);
    const offered=!readOnly&&!state.view?.story?.series_bible&&(state.view?.scenes||[]).some(scene=>scene.heads?.prose);
    for(const item of Object.values(items))if(item)item.hidden=!offered;
  }
  function sync(){
    const reason=blocked();
    submit.disabled=busy||loading||!plan||!!reason;
    book.disabled=one.disabled=busy;
    dialog.setAttribute('aria-busy',String(busy||loading));
    reasonNode.hidden=!reason;
    if(!reason)say(reasonNode,null);
    else if(plan.ready)say(reasonNode,()=>blocked());
    else showDiagnostic(reasonNode,reason,state.storyId,document);
  }
  function clear(){lines.replaceChildren();skippedList.replaceChildren();skipped.hidden=true}
  function render(){
    clear();
    for(const line of previewLines(mode,plan)){const row=document.createElement('p');uiText(row,'textContent',line);lines.append(row)}
    for(const entry of plan.skipped||[]){
      const row=document.createElement('li'),label=document.createElement('span'),why=document.createElement('span'),scene=state.view?.scenes?.find(item=>item.id===entry.scene_id);
      label.textContent=scene?name(scene):entry.scene_id;why.className='muted';
      uiText(why,'textContent',()=>' — '+diagnostic(entry.reason));
      row.append(label,why);skippedList.append(row);
    }
    skipped.hidden=!skippedList.children.length;
  }
  async function load(message=null){
    const ask=++epoch;
    plan=null;loading=true;clear();say(status,message||(()=>t('fact_run.ui.loading')));sync();
    try{
      const result=await api(`${storyPath()}/${MODES[mode].path}/preview`,json('POST',{scene_id:sceneId,...(mode==='fact_check'?{again:repeats()}:{})}));
      if(ask!==epoch)return;
      plan=result;render();
      if(!message)say(status,null);
    }catch(error){if(ask===epoch)say(status,()=>diagnostic(error.message))}
    finally{if(ask===epoch){loading=false;sync()}}
  }
  function open(nextMode,nextScene=null,nextAgain=false){
    if(dialog.open||busy)return;
    mode=nextMode;sceneId=nextScene;again=nextAgain;
    const active=document.activeElement;
    opener=active&&active!==document.body&&!active.closest?.('#story-menu')?active:document.querySelector('#story-menu-toggle');
    const scene=state.view?.scenes?.find(item=>item.id===(nextScene||state.scene?.id));
    scope.hidden=!scene;one.value=scene?.id||'';
    if(scene)uiText(sceneLabel,'textContent',()=>t('fact_run.ui.scope_scene',{p0:name(scene)}));
    book.checked=!sceneId;one.checked=!!sceneId;
    drawTitle();
    dialog.showModal();items[mode]?.setAttribute('aria-expanded','true');
    void load();
  }
  async function start(){
    if(!plan||submit.disabled)return;
    if(blocked()){sync();return}
    const current=plan,config=MODES[mode];busy=true;say(status,null);sync();
    try{
      const request={story_id:state.storyId,mode,scene_id:sceneId,[config.fingerprint]:current.plan_fingerprint,
        ...(repeats()?{fact_check_again:true}:{}),budget_limit_usd:document.querySelector('#run-budget')?.value||null};
      const run=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request}));
      dialog.close();
      document.dispatchEvent(new CustomEvent('run-reveal',{detail:run}));
      try{await refresh()}catch(error){notice(error.message,'error')}
    }catch(error){
      busy=false;
      // The plan changed after the preview: read it again; the author starts after checking it.
      if(error.status===409&&diagnostic(error.message)===t(config.changed)){if(dialog.open)await load(()=>t('fact_run.ui.stale'));return}
      if(dialog.open)say(status,()=>diagnostic(error.message));else notice(error.message,'error');
    }finally{busy=false;sync()}
  }
  for(const [key,item] of Object.entries(items))item?.addEventListener('click',()=>open(key));
  for(const choice of [book,one])choice.addEventListener('change',()=>{sceneId=one.checked?one.value:null;drawTitle();void load()});
  submit.addEventListener('click',()=>void start());
  cancel.addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{
    epoch++;plan=null;loading=false;clear();say(status,null);sync();items[mode]?.setAttribute('aria-expanded','false');
    const target=opener?.isConnected===false?document.querySelector('#story-menu-toggle'):opener;target?.focus();
  });
  document.addEventListener('story-refreshed',renderMenu);
  // WORKSPACE-TRANSITION §4: the dialog waits while the material loads and comes back when it has loaded.
  for(const event of ['workspace-run-state','workspace-run-pending','workspace-readiness','editor-state-changed'])document.addEventListener(event,()=>{if(dialog.open)sync()});
  installed={open};
  if(state.view)renderMenu();
}
