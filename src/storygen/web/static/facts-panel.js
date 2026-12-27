import {t,uiText,diagnostic} from './i18n.js';
import {entryText} from './memory-slot-label.js';
// FACT-CHECK-S10: the «Факти» panel of the open scene and the overview of the book. Reading, dismissing and returning start
// no run. The panel reads when it opens, when the open scene or the book changes, when the author comes back to the tab and once after
// a finished fact run; a workspace refresh with nothing changed does not read it. Author and model text goes through textContent only.

const ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const MODES=new Set(['fact_check','memory_facts']);
const REASONS=new Set(['no_memory','quote_lost','untagged','names_not_merged','arbiter_failed','arbiter_output_limit','arbiter_too_large','judge_too_large','too_many_facts']);

// A reason is a code, or a code with a diagnostic after «: » (the limit a request did not fit).
export function reasonText(reason){
  const cut=reason.indexOf(':'),code=cut<0?reason:reason.slice(0,cut),tail=cut<0?'':reason.slice(cut+1).trim();
  const text=REASONS.has(code)?t('facts.ui.reason_'+code):diagnostic(reason);
  return tail&&REASONS.has(code)?`${text}: ${diagnostic(tail)}`:text;
}
export function bareState(value,reasons=[]){
  if(value==='partial')return reasons.length?t('facts.ui.partial',{p0:[...new Set(reasons.map(reasonText))].join('; ')}):t('facts.ui.partial_bare');
  return t(value==='stale'?'facts.ui.stale':value==='unchecked'?'facts.ui.unchecked':'facts.ui.checked');
}
// «Not found» may be said of a complete check with nothing to show, and of nothing else.
export function stateText(view){
  const count=view.findings?.length||0,found=count?t('facts.ui.count',{p0:count}):'';
  if(view.state==='complete')return found||t('facts.ui.none');
  return [bareState(view.state,view.reasons),found].filter(Boolean).join('. ');
}

export function installFactsPanel({api,json,notice,document,state,showQuote,openRun}){
  const section=document.querySelector('#facts-section'),panel=document.querySelector('#facts-panel');
  const overview=document.querySelector('#facts-overview'),overviewList=document.querySelector('#facts-overview-list');
  if(!section||!panel||!state.storyId)return;
  const storyPath=`/api/stories/${encodeURIComponent(state.storyId)}`;
  let epoch=0,bookEpoch=0,shown=null,busy=false,decisions={open:[],dismissed:[]},stateButton=null,dismissedBox=null;
  const running=new Set();
  // What the shown state depends on: an edit anywhere in the book, the supplement or the threshold may make it untrue.
  const bookKey=()=>JSON.stringify([state.view?.story?.revision,(state.view?.scenes||[]).map(scene=>[scene.id,scene.heads?.prose,scene.heads?.memory,
    state.view.material_status?.[scene.id]?.links?.memory?.status])]);
  let loadedKey=null;
  const make=(tag,className='',text=null)=>{
    const node=document.createElement(tag);if(className)node.className=className;
    if(typeof text==='function')uiText(node,'textContent',text);else if(text!=null)node.textContent=text;
    return node;
  };
  const button=(render,act)=>{const node=make('button','secondary',render);node.type='button';node.addEventListener('click',()=>act(node));return node};
  const sceneOf=id=>state.view?.scenes?.find(scene=>scene.id===id);
  const name=scene=>`${scene.position+1}. ${scene.title}`;  // author text, never localized
  const link=scene=>{const node=make('a','',name(scene));node.href=`/stories/${encodeURIComponent(state.storyId)}?scene=${encodeURIComponent(scene.id)}&material=prose`;return node};

  function fact(label,record,where){
    const box=make('div','fact-side');
    box.append(make('p','muted',label),make('p','',record.slot_name?()=>entryText(record):record.text));  // FACT-CHECK-S13
    if(record.quote)box.append(make('blockquote','',record.quote));
    if(record.state==='author')box.append(make('p','muted',()=>t('facts.ui.author')));
    if(record.state==='quote_lost')box.append(make('p','muted',()=>t('facts.ui.quote_lost')));
    if(where)box.append(where);
    return box;
  }
  function source(finding){
    const line=make('p','muted');
    if(finding.source==='series_start')uiText(line,'textContent',()=>t('facts.ui.series'));
    else{
      const scene=sceneOf(finding.source);
      line.append(make('span','',()=>t('facts.ui.source')),' ',scene?link(scene):make('span','',()=>t('facts.ui.scene_gone')));
    }
    return line;
  }
  function card(finding,dismissed){
    const row=make('article','fact-finding'+(dismissed?' dismissed':''));
    row.append(fact(()=>t('facts.ui.own'),finding.own,null),fact(()=>t('facts.ui.book'),finding.book,source(finding)));
    row.append(make('p','muted',()=>t('facts.ui.confidence',{p0:finding.confidence})));
    if(finding.explanation)row.append(make('p','',finding.explanation));
    if(finding.pending)row.append(make('p','memory-build-reason',()=>t('facts.ui.pending')));
    if(finding.judge?.reason){const why=make('p','muted');why.append(make('span','',()=>t('facts.ui.judge')),' ',make('span','',finding.judge.reason));row.append(why)}
    const actions=make('div','actions');
    const choice=button(()=>t(dismissed?'facts.ui.return':'facts.ui.dismiss'),node=>void decide(finding,!dismissed,node));
    decisions[dismissed?'dismissed':'open'].push(choice);
    actions.append(button(()=>t('facts.ui.show'),()=>void show(finding)),choice);
    row.append(actions);
    return row;
  }
  function check(view){
    const again=view.state==='complete',sceneId=state.scene.id;
    return button(()=>t(again?'fact_run.ui.again':'fact_run.ui.check'),()=>openRun('fact_check',sceneId,again));
  }
  function render(view){
    decisions={open:[],dismissed:[]};dismissedBox=null;
    const nodes=[],status=make('p','',()=>stateText(view));
    status.setAttribute('role','status');nodes.push(status);
    const warning=view.warning||{},warn=(key,params={})=>nodes.push(make('p','memory-build-reason',()=>t(key,params)));
    if(warning.scenes_without_facts)warn('fact_run.ui.incomplete',{p0:warning.scenes_without_facts,p1:warning.scenes});
    if(warning.stale_facts)warn('fact_run.ui.stale_facts',{p0:warning.stale_facts});
    if(warning.series_start)warn('fact_run.ui.series');
    if(!view.findings.length&&view.state==='complete')nodes.push(make('p','muted',()=>t('facts.ui.not_proof')));
    nodes.push(...view.findings.map(finding=>card(finding,false)));
    stateButton=check(view);
    const actions=make('div','actions');actions.append(stateButton);nodes.push(actions);
    if(view.dismissed.length){
      dismissedBox=make('details','fact-dismissed');
      dismissedBox.append(make('summary','',()=>t('facts.ui.dismissed',{p0:view.dismissed.length})),...view.dismissed.map(finding=>card(finding,true)));
      dismissedBox.open=!!shown?.dismissedOpen;nodes.push(dismissedBox);
    }
    panel.replaceChildren(...nodes);
  }
  function message(render){const line=make('p','muted',render);line.setAttribute('role','status');panel.replaceChildren(line);decisions={open:[],dismissed:[]};stateButton=dismissedBox=null}
  async function load(){
    const ask=++epoch,scene=state.scene;
    if(!section.open)return false;
    loadedKey=bookKey();
    if(!scene){shown=null;message(()=>t('facts.ui.no_scene'));return false}
    if(shown?.scene!==scene.id){shown={scene:scene.id,dismissedOpen:false};message(()=>t('facts.ui.loading'))}
    try{
      const view=await api(`/api/scenes/${encodeURIComponent(scene.id)}/fact-check`);
      if(ask!==epoch||state.scene?.id!==scene.id)return false;
      if(dismissedBox)shown.dismissedOpen=dismissedBox.open;
      render(view);return view;
    }catch(error){
      if(ask===epoch&&state.scene?.id===scene.id)message(()=>diagnostic(error.message));
      return false;
    }
  }
  async function loadOverview(){
    if(!section.open||!overview?.open)return;
    const ask=++bookEpoch;
    if(!overviewList.children.length)overviewList.replaceChildren(make('p','muted',()=>t('facts.ui.loading')));
    try{
      const view=await api(`${storyPath}/fact-check`);
      if(ask!==bookEpoch)return;
      const list=make('ul');
      for(const entry of view.scenes){
        const scene=sceneOf(entry.scene_id);if(!scene)continue;
        const row=make('li');
        row.append(link(scene),' — ',make('span','',()=>bareState(entry.state)+(entry.findings?' · '+t('facts.ui.found',{p0:entry.findings}):'')));
        list.append(row);
      }
      overviewList.replaceChildren(list);
    }catch(error){if(ask===bookEpoch)overviewList.replaceChildren(make('p','muted',()=>diagnostic(error.message)))}
  }
  async function show(finding){
    try{if(await showQuote(finding.own.quote)===false)notice(t('facts.ui.quote_not_found'),'error')}
    catch(error){notice(error.message,'error')}
  }
  async function decide(finding,dismissed,node){
    if(busy)return;
    const list=dismissed?'open':'dismissed',index=decisions[list].indexOf(node),scene=state.scene?.id;
    busy=true;node.disabled=true;
    try{await api(`${storyPath}/fact-findings/${encodeURIComponent(finding.key)}`,json('PUT',{dismissed}))}
    catch(error){notice(error.message,'error');node.disabled=false;node.focus();return}
    finally{busy=false}
    if(state.scene?.id!==scene)return;
    // The next finding of the same list takes the focus, else the check button.
    if(await load()){const next=decisions[list];(next[Math.min(index,next.length-1)]||stateButton)?.focus()}
    void loadOverview();
  }
  section.addEventListener('toggle',()=>{if(section.open){void load();void loadOverview()}});
  overview?.addEventListener('toggle',()=>void loadOverview());
  document.addEventListener('scene-selected',()=>void load());
  document.addEventListener('workspace-run-state',event=>{
    const run=event.detail;
    if(!run||!MODES.has(run.request?.mode))return;
    if(ACTIVE.has(run.state)){running.add(run.id);return}
    if(!running.delete(run.id))return;
    void load();void loadOverview();
  });
  const offer=()=>{section.hidden=!!state.view?.story?.series_bible};
  document.addEventListener('story-refreshed',()=>{
    offer();
    if(section.open&&bookKey()!==loadedKey){void load();void loadOverview()}
  });
  document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'){void load();void loadOverview()}});  // a run of another tab or the chat
  offer();
  if(section.open)void load();
}
