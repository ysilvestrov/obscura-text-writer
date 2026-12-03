import {confirmDialog} from './dialogs.js';
import {createTextEditor} from './text-editor.js';
import {installCoreReview,confirmUnsaved} from './core-review.js';
import {kindMenu,kindLegend} from './memory-kind-menu.js';
import {live,t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic} from './i18n.js';
// LOCATION-DETAILS-S04 (Р24): the one button of a row for the place-detail mark; null when the record has no place detail.
export function placeDetailAction(row){
  if(row.place_detail==null)return null;
  const mode=row.place_detail,rule=!!row.place_detail_rule;
  let label,next,detail;
  if(mode==='hidden'){label='location_details.restore';next=rule||!row.place_detail_markable?'auto':'shown';detail=false;}
  else if(mode==='shown'||rule){label='location_details.hide';next=rule?'hidden':'auto';detail=true;}
  else{label='location_details.mark';next='shown';detail=false;}
  return {label,mode:next,disabled:!row.place_detail_markable&&next!=='auto',detail};
}
export function installMemoryTable({state,api,json,notice,refresh,loadBuffer}){
  const panel=document.querySelector('#memory-view');
  if(!panel)return {active:()=>false,save:async()=>{}};
  const editor=createTextEditor(document.querySelector('#editor')),saveButton=document.querySelector('#save-text');
  const node=(tag,text)=>{const n=document.createElement(tag);if(text)uiText(n,"textContent",()=>(text));return n;};
  const help=node('p',msg("m_0f4d928f4083"));
  const actions=node('div');actions.className='actions';
  const toggle=node('button',msg("m_41ebabe287dc"));toggle.type='button';toggle.className='secondary';
  const reload=node('button',msg("m_75a060c1564b"));reload.type='button';reload.className='secondary';actions.append(toggle,reload);
  const info=node('p');info.setAttribute('role','status');
  const tools=node('div');tools.className='memory-filters';
  const search=node('input');search.type='search';uiText(search,"placeholder",()=>(t("m_7d6c01cf20e1")));uiAttr(search,'aria-label',()=>(t("m_7d6c01cf20e1")));
  const filter=node('select');uiAttr(filter,'aria-label',()=>(t("m_ed9073f821ed")));
  for(const [value,label] of [['',msg("m_2471988b961a")],['facts',msg("m_d7faf80a1479")],['character_states',msg("m_eda54a73a727")],['open_threads',msg("m_2d082c022b82")],['timeline',msg("m_208c38963ff5")]]){const o=node('option',live(()=>(label)));o.value=value;filter.append(o);}
  const sceneFilter=node('select');uiAttr(sceneFilter,'aria-label',()=>t('memory.scene_filter'));
  let filterSceneId=null,sceneListKey='';
  const scenes=()=>state.view?.scenes||[state.scene];
  function sceneOptions(){
    // A scene the workspace list does not name may still have records of the supplement here.
    const named=scenes(),known=new Set(named.map(scene=>scene.id)),list=[...named];
    for(const row of data?.fact_rows||[])if(!known.has(row.scene_id)){known.add(row.scene_id);list.push({id:row.scene_id,position:row.source_scene-1,title:row.source_title});}
    const previous=sceneFilter.value,same=filterSceneId===state.scene.id;
    sceneFilter.replaceChildren();
    const all=node('option',msg('memory.all_scenes'));all.value='';sceneFilter.append(all);
    for(const scene of list){
      const option=node('option',live(()=>`${scene.position+1}. ${scene.title}`));option.value=scene.id;sceneFilter.append(option);
    }
    sceneFilter.value=same&&(previous===''||list.some(scene=>scene.id===previous))?previous:state.scene.id;
    filterSceneId=state.scene.id;
    sceneListKey=JSON.stringify(named.map(scene=>[scene.id,scene.position,scene.title]));
  }
  function addSceneIds(result,list){
    const byPosition=new Map(list.map(scene=>[scene.position+1,scene.id]));
    return {...result,rows:result.rows.map(row=>({...row,source_scene_id:byPosition.get(row.source_scene)||null}))};
  }
  tools.append(search,filter,sceneFilter);
  const wrap=node('div');wrap.className='memory-table-wrap';
  const table=node('table');table.className='memory-table';
  const caption=node('caption',msg("m_80a7d9ba02de"));const head=node('thead'),header=node('tr');
  for(const title of [msg("m_6cf9b3a4b307"),msg("m_461437b0662b"),msg("m_7f3e53d4d224"),msg("m_aca3cc594690"),msg("memory.kind")]){const th=node('th',live(()=>(title)));th.scope='col';header.append(th);}
  head.append(header);const body=node('tbody');table.append(caption,head,body);wrap.append(table);
  const reviewBox=node('section');
  const legend=kindLegend();
  panel.append(help,actions,info,reviewBox,tools,legend,wrap);
  async function reloadAfterReview(){
    // A confirmation with edits publishes a new memory head; reload the clean table buffer to show it.
    const sceneId=state.scene?.id;
    await refresh();
    if(state.scene?.id!==sceneId||state.mode!=='memory'||state.dirty||state.saving)return;
    const latest=state.view?.scenes?.find(scene=>scene.id===sceneId);
    if(!latest||(latest.heads.memory===state.scene.heads.memory&&latest.revision===state.scene.revision))return;
    const text=latest.heads.memory?(await api(`/api/versions/${latest.heads.memory}`)).text:'';
    if(state.scene?.id===sceneId&&!state.dirty)loadBuffer(latest,'memory',text);
  }
  const coreReview=installCoreReview({container:reviewBox,api,json,notice,refresh:reloadAfterReview});
  state.coreReview={dirty:coreReview.dirty,discard:coreReview.discard};
  let key=null,data=null,pending={},advanced=false,loading=false,rawText='',loadedSceneId=null,loadedMemoryId=null;
  const currentKey=()=>`${state.scene?.id}:${state.scene?.heads.memory||''}:${state.bufferEpoch}`;
  const emit=()=>document.dispatchEvent(new CustomEvent('editor-state-changed'));
  const active=()=>state.mode==='memory'&&state.bufferOrigin!=='history'&&!advanced;
  function counts(shown){
    const enabled=data.rows.filter(row=>pending[row.claim_id]??row.forward).length;
    uiText(info,"textContent",()=>[diagnostic(data.reason)||t("m_8305b929daa9",{p0:(enabled),p1:(data.rows.length),p2:(shown)}),...(data.warnings||[]).map(diagnostic)].join(' '));
    if(!data.rows.length&&!data.reason)uiText(info,"textContent",()=>(t("m_48cdfb12cbf3")));
  }
  function controls(){
    const visible=state.mode==='memory'&&state.bufferOrigin!=='history';panel.hidden=!visible;
    state.memoryTableActive=visible&&!advanced;editor.visible(!(visible&&!advanced));
    tools.hidden=advanced;wrap.hidden=advanced;reviewBox.hidden=advanced;legend.hidden=advanced;
    uiText(toggle,"textContent",()=>(advanced?t("m_7a516601ed73"):t("m_41ebabe287dc")));
    toggle.disabled=state.saving||loading;reload.disabled=state.saving||loading;
    if(visible&&!advanced)saveButton.disabled=loading||state.saving||!data?.can_save||!state.dirty;
    else if(visible&&advanced)saveButton.disabled=loading||state.saving;
  }
  let kindBusy=false,detailBusy=false,factBusy=false,refocusClaim=null,refocusFact=null;
  function placeDetailControls(row,content){
    // LOCATION-DETAILS-S04: the mark is saved at once with CAS on the story revision, like the type mark (not via Save).
    const action=placeDetailAction(row);if(!action)return;
    if(action.detail){const flag=node('p',live(()=>t('location_details.detail')));flag.className='hint memory-place-detail';content.append(flag);}
    if(row.place_detail_hidden_at?.length){const gone=node('p',live(()=>t('memory.place_detail_hidden_at',{p0:row.place_detail_hidden_at.join('; ')})));gone.className='hint memory-place-detail-hidden';content.append(gone);}
    const button=node('button',live(()=>t(action.label)));button.type='button';button.className='secondary';
    button.disabled=action.disabled||state.saving||detailBusy||kindBusy||factBusy||data?.story_revision==null;
    if(action.disabled)uiAttr(button,'title',()=>t('memory.place_detail_closed'));
    button.onclick=async()=>{
      if(detailBusy||kindBusy||factBusy||state.saving||action.disabled)return;
      const snapshot=data,captured=currentKey();detailBusy=true;draw();
      try{
        const res=await api(`/api/stories/${snapshot.scene.story_id}/location-details/${row.claim_id}`,json('PUT',{mode:action.mode,expected_revision:snapshot.story_revision}));
        snapshot.story_revision=res.story_revision;row.place_detail=res.mark?.mode??'auto';notice(t('location_details.saved'));void refresh();
      }catch(error){
        notice(diagnostic(error.message),'error');
        if(currentKey()===captured&&!state.dirty){detailBusy=false;void load();return;}
      }finally{detailBusy=false;if(data===snapshot)draw();}
    };
    content.append(button);
  }
  function kindControl(row){
    // MEMORY-SELECT-S08: the author's selection mark, saved at once with CAS on the story revision (not via Save).
    const cell=node('td');
    if(row.slot){cell.append(node('span',msg('memory.kind_slot')));return cell;}
    const control=kindMenu({value:row.kind||'',text:row.text,disabled:state.saving||kindBusy||detailBusy||factBusy||data?.story_revision==null,onPick:async picked=>{
      if(kindBusy||detailBusy||factBusy||state.saving)return;
      const snapshot=data,captured=currentKey(),kind=picked||null;kindBusy=true;refocusClaim=row.claim_id;draw();
      try{
        const story=await api(`/api/stories/${snapshot.scene.story_id}/memory-kind`,json('PUT',{claim_id:row.claim_id,kind,expected_revision:snapshot.story_revision,scene_id:snapshot.scene.id}));
        snapshot.story_revision=story.revision;row.kind=kind;notice(t('memory.kind_saved'));void refresh();
      }catch(error){
        notice(error.message,'error');
        if(currentKey()===captured&&!state.dirty){kindBusy=false;void load();return;}
      }finally{kindBusy=false;if(data===snapshot)draw();}
    }});
    // Keyboard focus comes back to the same entry's button after the table redraws,
    // unless the author has moved on (for example into the search field) while the type was saving.
    if(refocusClaim===row.claim_id&&!control.button.disabled){refocusClaim=null;queueMicrotask(()=>{const active=document.activeElement;if(!active||active===document.body||!active.isConnected)control.button.focus();});}
    cell.append(control.box);return cell;
  }
  const proofOf=row=>{
    const proof=node('details');proof.append(node('summary',msg("m_a09205d5a71e")),node('p',live(()=>(row.quote||t("m_d657ca4e0613")))));for(const extra of Array.isArray(row.supporting_quotes)?row.supporting_quotes:[])proof.append(node('p',live(()=>(extra))));return proof;
  };
  function factRow(row){
    // MEMORY-FACTS-S07: a record of the stable-facts layer — no forwarding, type or place detail; removed and brought back at
    // once with CAS on the story revision (not via Save), so unsaved forwarding choices stay as they are.
    const tr=node('tr'),mark=node('td'),content=node('td'),category=node('td',msg('memory.fact_category')),source=node('td',live(()=>t("m_90d9f38d6edc",{p0:row.source_scene,p1:row.source_title}))),kind=node('td');
    tr.className=row.removed?'memory-fact memory-fact-removed':'memory-fact';
    mark.append(node('span',msg('memory.fact_mark')));
    if(row.removed)mark.append(node('p',msg('memory.fact_removed')));
    const label=()=>t(row.removed?'memory.fact_restore':'memory.fact_remove');
    const button=node('button',live(label));button.type='button';button.className='secondary';
    uiAttr(button,'aria-label',()=>`${label()}: ${row.text}`);
    button.disabled=state.saving||kindBusy||detailBusy||factBusy||data?.story_revision==null;
    button.onclick=async()=>{
      if(factBusy||kindBusy||detailBusy||state.saving)return;
      const snapshot=data,captured=currentKey(),removed=!row.removed;factBusy=true;refocusFact=row.claim_id;draw();
      try{
        const story=await api(`/api/stories/${snapshot.scene.story_id}/memory-facts/${row.claim_id}`,json('PUT',{scene_id:row.scene_id,removed,expected_revision:snapshot.story_revision}));
        snapshot.story_revision=story.revision;row.removed=removed;notice(t(removed?'memory.fact_removed_notice':'memory.fact_restored_notice'));void refresh();
      }catch(error){
        notice(diagnostic(error.message),'error');
        if(currentKey()===captured&&!state.dirty){factBusy=false;void load();return;}
      }finally{factBusy=false;if(data===snapshot)draw();}
    };
    // As for the type marks: the keyboard focus comes back to the same record, unless the author has moved on.
    if(refocusFact===row.claim_id&&!button.disabled){refocusFact=null;queueMicrotask(()=>{const active=document.activeElement;if(!active||active===document.body||!active.isConnected)button.focus();});}
    content.append(node('p',live(()=>(row.text))),proofOf(row),button);
    [mark,content,category,source,kind].forEach((td,i)=>uiAttr(td,'data-label',()=>[msg("m_6cf9b3a4b307"),msg("m_461437b0662b"),msg("m_7f3e53d4d224"),msg("m_aca3cc594690"),msg("memory.kind")][i]));
    tr.append(mark,content,category,source,kind);return tr;
  }
  function draw(){
    body.replaceChildren();if(!data){controls();return;}
    const rows=data.rows.filter(row=>(!filter.value||row.category===filter.value)&&(!sceneFilter.value||row.source_scene_id===sceneFilter.value)&&`${row.text} ${row.source_title} ${(row.locations||[]).join(' ')} ${(row.participants||[]).join(' ')}`.toLocaleLowerCase('uk').includes(search.value.toLocaleLowerCase('uk')));
    const query=search.value.toLocaleLowerCase('uk');
    const facts=(data.fact_rows||[]).filter(row=>(!filter.value||filter.value==='facts')&&(!sceneFilter.value||row.scene_id===sceneFilter.value)&&`${row.text} ${row.source_title}`.toLocaleLowerCase('uk').includes(query));
    counts(rows.length);
    if(!rows.length&&!facts.length&&(data.rows.length||data.fact_rows?.length)){const tr=node('tr'),td=node('td',msg("m_2d74a1418749"));td.colSpan=5;tr.append(td);body.append(tr);}
    for(const row of rows){
      const tr=node('tr'),choice=node('td'),content=node('td'),category=node('td',live(()=>(diagnostic(row.category_label)+(row.closed?t("m_d5c9ae2ce4bc"):'')))),source=node('td',live(()=>(row.source_scene?t("m_90d9f38d6edc",{p0:(row.source_scene),p1:(row.source_title)}):row.source_title)));
      const check=node('input');check.type='checkbox';check.checked=pending[row.claim_id]??row.forward;
      uiAttr(check,'aria-label',()=>(t("m_069fcf4281aa",{p0:(row.text)})));check.disabled=state.saving||!data.can_save;
      check.onchange=()=>{
        if(state.saving||!data.can_save)return;
        if(check.checked===row.forward)delete pending[row.claim_id];else pending[row.claim_id]=check.checked;
        state.dirty=Object.keys(pending).length>0;
        uiText(document.querySelector('#save-state'),"textContent",()=>(state.dirty?t("m_9279ff773392"):t("m_6a25073b2b9f")));
        emit();counts(rows.length);controls();
      };
      choice.append(check);content.append(node('p',live(()=>(row.text))));
      content.append(proofOf(row));
      // MEMORY-ENTITIES-S04: the record's participants, shown only.
      if(row.participants?.length){const who=node('p',live(()=>t('memory.participants',{p0:row.participants.join('; ')})));who.className='hint memory-participants';content.append(who);}
      // MEMORY-LOCATIONS-S07: the record's locations, shown only.
      if(row.locations?.length){const where=node('p',live(()=>t('memory.locations',{p0:row.locations.join('; ')})));where.className='hint memory-locations';content.append(where);}
      placeDetailControls(row,content);
      const kindCell=kindControl(row);
      [choice,content,category,source,kindCell].forEach((td,i)=>uiAttr(td,'data-label',()=>[msg("m_6cf9b3a4b307"),msg("m_461437b0662b"),msg("m_7f3e53d4d224"),msg("m_aca3cc594690"),msg("memory.kind")][i]));
      tr.append(choice,content,category,source,kindCell);body.append(tr);
    }
    for(const row of facts)body.append(factRow(row));
    controls();
  }
  async function load(){
    sceneOptions();
    const sceneSnapshot=scenes().map(scene=>({...scene}));
    const captured=currentKey();key=captured;loadedSceneId=state.scene.id;loadedMemoryId=state.scene.heads.memory;data=null;pending={};advanced=false;rawText=editor.read();loading=true;uiText(info,"textContent",()=>(t("m_1f3975528ccd")));draw();
    void coreReview.load(state.scene.id);
    try{
      const result=await api(`/api/scenes/${state.scene.id}/memory-view`);
      if(currentKey()!==captured||state.mode!=='memory')return;
      data=addSceneIds(result,sceneSnapshot);
      if(result.memory_id!==(state.scene.heads.memory||null))data={...data,can_save:false,reason:t("m_df25fc889f42")};
      else if(!state.dirty)state.scene=result.scene;
      sceneOptions();draw();
    }catch(error){if(currentKey()===captured)uiText(info,"textContent",()=>(diagnostic(error.message)));}
    finally{if(currentKey()===captured){loading=false;controls();}}
  }
  function update(){
    if(state.mode!=='memory'||state.bufferOrigin==='history'){advanced=false;key=null;controls();return;}
    if(JSON.stringify(scenes().map(scene=>[scene.id,scene.position,scene.title]))!==sceneListKey){sceneOptions();draw();}
    controls();
    const editingSameJson=advanced&&state.scene.id===loadedSceneId&&state.scene.heads.memory===loadedMemoryId;
    // MEMORY-LOCATIONS-S07: a story-level change (locations, summaries, settings) moved the story revision; reload the
    // clean table so its locations, freshness and the revision for type marks are current.
    const storyMoved=data&&!advanced&&!state.dirty&&!loading&&!kindBusy&&!detailBusy&&!factBusy&&state.view?.story?.revision!=null
      &&data.story_revision!=null&&state.view.story.revision!==data.story_revision;
    if((currentKey()!==key&&!editingSameJson)||storyMoved)void load();
  }
  toggle.onclick=async()=>{
    if(state.saving||loading)return;
    const before=currentKey();
    if(state.dirty&&!await confirmDialog(t("m_d02463e81890")))return;
    if(state.saving||loading||currentKey()!==before||state.mode!=='memory')return;
    if(state.dirty){pending={};editor.write(rawText,{material:'memory'});state.dirty=false;}
    advanced=!advanced;emit();draw();
  };
  reload.onclick=async()=>{
    if(state.saving||loading)return;
    const before=currentKey();
    if(!await confirmUnsaved(state,confirmDialog,t("m_4a84469cb5d2")))return;
    if(state.saving||loading||currentKey()!==before||state.mode!=='memory')return;
    const captured=currentKey();loading=true;controls();
    try{
      const latest=await api(`/api/scenes/${state.scene.id}/memory-view`);
      const text=latest.memory_id?(await api(`/api/versions/${latest.memory_id}`)).text:'';
      if(currentKey()===captured){loading=false;loadBuffer(latest.scene,'memory',text);}
    }catch(error){notice(error.message,'error');}
    finally{loading=false;controls();}
  };
  search.oninput=filter.onchange=sceneFilter.onchange=draw;
  document.addEventListener('editor-state-changed',update);document.addEventListener('story-refreshed',update);
  return {active,save:async()=>{
    if(state.saving||loading||!state.dirty||!data?.can_save)return;
    const captured=currentKey(),snapshot=data,choices={...pending};state.saving=true;emit();draw();
    try{
      const result=await api(`/api/scenes/${snapshot.scene.id}/memory-view`,json('PUT',{expected_revision:snapshot.expected_revision,fingerprint:snapshot.fingerprint,choices}));
      if(currentKey()===captured){data=addSceneIds(result,scenes());state.scene=result.scene;pending={};state.dirty=false;uiText(document.querySelector('#save-state'),"textContent",()=>(t("m_922c2ebbfd84")));}
      await refresh();notice(msg("m_3fae998ee80e"));
    }catch(error){notice(error.message,'error');}
    finally{state.saving=false;emit();draw();}
  }};
}
