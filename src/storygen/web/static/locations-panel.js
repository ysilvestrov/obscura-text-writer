// MEMORY-LOCATIONS-S07, S12: the «Locations» page of a story (/stories/{id}/locations, like the characters page; the
// scene's memory tab only links here). Cards come from «Локація:» lines of scene plans;
// the author merges look-alikes, splits them back, hides a suggestion, adds, edits and deletes the setting entries of a
// card for the planner and the writer (LOCATION-ENTRIES), removes a place a model gave a scene (R-51) and glues a name the
// parse cut into one (MEMORY-LOCATIONS-S11). Every change is CAS on the story revision; a refused save keeps the typed entry.
import {t,msg,uiText,uiAttr,diagnostic,getLocale} from './i18n.js';
import {api,json,notice} from './api.js';
import {confirmDialog} from './dialogs.js';
import {showDiagnostic} from './role-settings-link.js';
import {offerInvalidation} from './link-invalidation.js';
import {returnLink} from './workspace-links.js';
import {installCharacterExtract} from './character-extract.js';
import {ASPECTS,aspectLabel,bothText,conflictRows,disagreementLabels,entryAnchor,entryBody,entryDraft,entryGroups,glueOptions,glueRows,hasDrafts,
  liveDrafts,locationRows,mergeTargets,rereadScenes,sameValues,settingRunRequest,suggestionRows,waitingLabels,waitingScenes} from './locations.js';

const page=document.querySelector('#locations-page');
const storyId=page?.dataset.storyId||null;
let data=null,choosing=null,gluing=null,busy=false;
let epoch=0;  // bumped by every change: a list read before it is stale and dropped
const drafts=new Map();  // '<card>/<entry>' or '<card>/new' -> typed entry values not saved yet (entryDraft shape)
const joining=new Set();  // '<card>/conflict/<conflict>': conflicts whose «accept both» form is open
const editing=new Set();  // '<card>/<entry>': entries whose edit form is open
const adding=new Set();  // card ids whose «Add an entry» form the author opened
let scenes=[];  // active scenes of the story, for «from scene N» and the scene picker

const node=(tag,render,className)=>{const n=document.createElement(tag);if(className)n.className=className;if(render)uiText(n,'textContent',render);return n};
function button(render,onclick,primary=false){const b=node('button',render,primary?'':'secondary');b.type='button';b.disabled=busy;b.onclick=onclick;return b}
function box(){
  return page?.querySelector('#story-locations')||null;
}

function field(render,control){const label=node('label',null,'location-entry-field');label.append(node('span',render),control);return label}

// LOCATION-ENTRIES: the form of a new entry (entry null) or of an edit. Typed values live in `drafts`, so a redraw, a
// refused save or a 409 reload keeps them.
function entryForm(row,entry){
  const key=`${row.id}/${entry?entry.id:'new'}`,values=drafts.get(key)??entryDraft(row.id,entry);
  const form=node('form',null,'location-entry-form');form.dataset.key=key;
  const aspect=document.createElement('select');
  for(const value of ASPECTS){const o=node('option',()=>aspectLabel(value,getLocale()));o.value=value;aspect.append(o)}
  aspect.value=values.aspect;
  const text=document.createElement('input');text.type='text';text.value=values.text;
  const availability=document.createElement('select');
  for(const value of ['timeless','from_scene']){const o=node('option',()=>t('locations.entry.'+value));o.value=value;availability.append(o)}
  availability.value=values.availability;
  const scene=document.createElement('select');
  const none=node('option',()=>t('locations.entry.scene_none'));none.value='';scene.append(none);
  for(const item of scenes){const o=node('option',()=>`${item.position+1}. ${item.title}`);o.value=item.id;scene.append(o)}
  scene.value=scenes.some(item=>item.id===values.scene)?values.scene:'';  // a scene in the trash is not offered: the author picks again
  const sceneField=field(()=>t('locations.entry.scene'),scene);
  // An edit is saved only after the author changes the form as it was shown (a scene in the trash already shows as none):
  // a migrated multi-line entry is shown on one line, and an untouched one is never rewritten.
  const shown=entry?{...entryDraft(row.id,entry)}:null;
  if(shown)shown.scene=scenes.some(item=>item.id===shown.scene)?shown.scene:'';
  const typedValues=()=>({card:row.id,entry:entry?entry.id:null,aspect:aspect.value,text:text.value,availability:availability.value,scene:scene.value});
  const submit=node('button',()=>t(entry?'locations.entry.save':'locations.entry.add_do'));submit.type='submit';
  const showState=()=>{
    text.maxLength=aspect.value==='general'?2000:300;sceneField.hidden=availability.value!=='from_scene';
    submit.disabled=busy||!!shown&&sameValues(typedValues(),shown);
  };
  const sync=()=>{
    const typed=typedValues();
    if(liveDrafts(new Map([[key,typed]]),data).size)drafts.set(key,typed);else drafts.delete(key);
    showState();
  };
  showState();
  aspect.onchange=sync;text.oninput=sync;availability.onchange=sync;scene.onchange=sync;
  const actions=node('div',null,'actions');actions.append(submit);
  if(entry)actions.append(button(()=>t('locations.cancel'),()=>{editing.delete(key);drafts.delete(key);draw()}));
  form.onsubmit=event=>{event.preventDefault();void saveEntry(row,entry,key,entryBody({aspect,text,availability,scene}))};
  form.append(field(()=>t('locations.entry.aspect'),aspect),field(()=>t('locations.entry.text')+' — '+row.path,text),
    field(()=>t('locations.entry.availability'),availability),sceneField,actions);
  return form;
}

// «Accept both»: one line the author may edit before it becomes the text of the existing entry.
function bothForm(row,conflict,label){
  const key=`${row.id}/conflict/${conflict.id}`;
  const form=node('form',null,'location-entry-form location-both-form');
  const text=document.createElement('input');text.type='text';text.maxLength=300;
  text.value=drafts.get(key)?.text??bothText(data,conflict);
  const submit=node('button',()=>t('locations.entry.save'));submit.type='submit';
  const showState=()=>{submit.disabled=busy||!text.value.trim()||text.value.trim().length>300};
  text.oninput=()=>{
    const typed={card:row.id,conflict:conflict.id,text:text.value};
    if(liveDrafts(new Map([[key,typed]]),data).size)drafts.set(key,typed);else drafts.delete(key);
    showState();
  };
  showState();
  const close=()=>{joining.delete(key);drafts.delete(key)};
  const actions=node('div',null,'actions');actions.append(submit,button(()=>t('locations.cancel'),()=>{close();draw()}));
  form.onsubmit=event=>{event.preventDefault();void resolveConflict(row,conflict,'both',{text:text.value},close)};
  form.append(field(()=>t('locations.conflict.both_text',{p0:label()}),text),actions);
  return form;
}

function anchorText(entry){
  const anchor=entryAnchor(entry,scenes);
  if(anchor.kind==='from_scene')return anchor.label?t('locations.entry.from_scene_n',{p0:anchor.label}):t('locations.entry.from_scene');
  return t(anchor.kind==='trashed'?'locations.entry.trashed':'locations.entry.timeless');
}

// Where the existing entry of a conflict starts.
function conflictAnchorText(anchor){
  if(anchor.kind==='from_scene')return anchor.label?t('locations.conflict.existing_scene',{p0:anchor.label}):t('locations.entry.from_scene');
  return t(anchor.kind==='trashed'?'locations.entry.trashed':'locations.conflict.existing_start');
}

// What a scene gave before its prose or places changed is marked until the scene is read again.
function waitingMark(line,ids){
  for(const name of waitingLabels(ids,scenes))
    line.append(document.createTextNode(' · '),node('span',()=>t('locations.waiting',{p0:name}),'hint location-waiting'));
}

// LOCATION-ENTRIES: the entries of a card by aspect, the merge disagreement of a target and the open conflicts with their
// actions. Entry text comes as text, never as HTML.
function entriesBlock(row){
  const wrap=node('div',null,'location-entries');
  if(row.disagreements.length)wrap.append(node('p',()=>t('locations.disagreement',{p0:disagreementLabels(row,getLocale()).join(', ')}),'location-disagreement'));
  const again=rereadScenes(row,scenes);
  if(again.length){
    const reread=node('div',null,'actions location-reread');
    for(const scene of again)reread.append(button(()=>t('locations.reread',{p0:scene.label}),event=>openSetting(scene.id,event.currentTarget)));
    wrap.append(reread);
  }
  if(row.conflicts.length){
    const box=node('div',null,'location-conflicts');box.append(node('h3',()=>t('locations.conflict.title')));
    row.conflicts.forEach((conflict,index)=>{
      const rowOf=()=>conflictRows(row,getLocale(),scenes,storyId)[index];
      const key=`${row.id}/conflict/${conflict.id}`;
      const item=node('div',null,'location-conflict-item');item.dataset.conflict=conflict.id;
      const line=node('p',()=>{const c=rowOf();
        const existing=c.anchor?`${c.existing} (${conflictAnchorText(c.anchor)})`:c.existing;
        return t(c.quote?'locations.conflict.row':'locations.conflict.row_plain',{p0:c.label,p1:existing,p2:c.text,p3:c.quote})},'location-conflict');
      const found=rowOf();
      if(found.sceneGone)line.append(document.createTextNode(' · '),node('span',()=>t('locations.conflict.scene_gone')));
      else if(found.sceneHref){
        const link=node('a',()=>rowOf().sceneTitle);link.href=found.sceneHref;
        line.append(document.createTextNode(' · '),node('span',()=>t('locations.conflict.new_scene')),document.createTextNode(' '),link);
      }
      waitingMark(line,found.waiting);
      // Every button names the conflict it settles, as the buttons of an entry do.
      const actions=node('div',null,'actions');
      // Only the actions the server offers for this conflict (design §6): a refused one never shows as a button.
      for(const action of found.actions){
        const act=button(()=>t('locations.conflict.'+action),()=>{
          if(action!=='both'){void resolveConflict(row,conflict,action);return}
          joining.add(key);draw();
          page.querySelector(`[data-conflict="${CSS.escape(conflict.id)}"] .location-both-form input`)?.focus();
        });
        uiAttr(act,'aria-label',()=>{const c=rowOf();return t(`locations.conflict.${action}_named`,{p0:c.label,p1:c.text})});
        actions.append(act);
      }
      item.append(line,joining.has(key)&&found.actions.includes('both')?bothForm(row,conflict,()=>rowOf().label):actions);box.append(item);
    });
    wrap.append(box);
  }
  const groups=entryGroups(row,getLocale());
  if(!groups.length)wrap.append(node('p',()=>t('locations.entries_none'),'hint'));
  for(const group of groups){
    const box=node('div',null,'location-entry-group');box.dataset.aspect=group.aspect;
    box.append(node('h3',()=>aspectLabel(group.aspect,getLocale())));
    for(const entry of group.entries){
      const key=`${row.id}/${entry.id}`;
      if(editing.has(key)){box.append(entryForm(row,entry));continue}
      const item=node('div',null,'location-entry');item.dataset.entry=entry.id;
      if(entry.anchor_trashed)item.dataset.trashed='true';
      const line=node('p');
      line.append(node('span',()=>entry.text,'location-entry-text'),document.createTextNode(' · '),
        node('span',()=>anchorText(entry)+' · '+t('locations.entry.origin.'+entry.origin),'hint location-entry-meta'));
      waitingMark(line,entry.waiting_scene_ids);
      // Every entry has the same two buttons: their names say which entry they act on.
      const edit=button(()=>t('locations.entry.edit'),()=>{editing.add(key);draw()});
      uiAttr(edit,'aria-label',()=>t('locations.entry.edit_named',{p0:entry.text}));
      const remove=button(()=>t('locations.entry.delete'),()=>deleteEntry(row,entry));
      uiAttr(remove,'aria-label',()=>t('locations.entry.delete_named',{p0:entry.text}));
      const actions=node('div',null,'actions');actions.append(edit,remove);
      item.append(line,actions);box.append(item);
    }
    wrap.append(box);
  }
  if(row.editable){
    // The form (with a picker of every scene) is built only while open: a long book has many cards.
    const add=node('details',null,'location-entry-add');add.open=adding.has(row.id)||drafts.has(`${row.id}/new`);
    add.append(node('summary',()=>t('locations.entry.add')));if(add.open)add.append(entryForm(row,null));
    // The toggle event also follows our own `open` above: only a change from the state it was drawn in is the author's.
    let known=add.open;
    add.addEventListener('toggle',()=>{
      if(add.open===known)return;known=add.open;
      if(known){adding.add(row.id);if(!add.querySelector('form'))add.append(entryForm(row,null))}else adding.delete(row.id);
    });
    wrap.append(add);
  }
  return wrap;
}

function chooser(row){
  const wrap=node('div',null,'actions location-merge');
  const select=document.createElement('select');uiAttr(select,'aria-label',()=>t('locations.merge_target',{p0:row.path}));
  for(const target of mergeTargets(data,row.id)){const o=node('option',()=>target.path);o.value=target.id;select.append(o)}
  wrap.append(select,button(()=>t('locations.merge_do'),()=>merge(row.id,row.path,select.value,select.selectedOptions?.[0]?.textContent),true),
    button(()=>t('locations.cancel'),()=>{choosing=null;draw()}));
  return wrap;
}

function glueChooser(row){
  const wrap=node('div',null,'actions location-glue');
  const select=document.createElement('select');uiAttr(select,'aria-label',()=>t('locations.glue_target',{p0:row.path}));
  const options=glueOptions(data,row.id);
  for(const option of options){const o=node('option',()=>option.phrase);o.value=option.key;select.append(o)}
  wrap.append(select,button(()=>t('locations.glue_do'),()=>glue(options.find(o=>o.key===select.value)),true),
    button(()=>t('locations.cancel'),()=>{gluing=null;draw()}));
  return wrap;
}

function glues(){
  const list=node('div',null,'location-glues');list.append(node('h2',()=>t('locations.glues')));
  for(const item of glueRows(data)){
    const entry=node('div',null,'location-glued');entry.dataset.key=item.key;
    const actions=node('div',null,'actions');actions.append(button(()=>t('locations.unglue'),()=>unglue(item)));
    entry.append(node('p',()=>item.phrase),actions);list.append(entry);
  }
  return list;
}

function draw(){
  drawRows();syncSetting();
}
function drawRows(){
  const section=box();if(!section)return;
  section.replaceChildren(node('p',()=>t('locations.hint'),'hint'));
  if(!data)return;
  const rows=locationRows(data);
  if(!rows.length){
    const empty=node('p',()=>t('locations.page_empty'),'locations-empty');
    const link=node('a',()=>t('characters.nav'));link.href=`/stories/${encodeURIComponent(storyId)}/characters`;
    section.append(empty,node('p',null,'locations-empty-link'));section.lastChild.append(link);return;
  }
  const hints=suggestionRows(data);
  if(hints.length){
    const list=node('div',null,'location-suggestions');list.append(node('h2',()=>t('locations.suggestions')));
    for(const hint of hints){
      const item=node('div',null,'location-suggestion');item.dataset.a=hint.a;item.dataset.b=hint.b;
      item.append(node('p',()=>t('locations.suggestion',{p0:hint.bPath,p1:hint.aPath})));
      const actions=node('div',null,'actions');
      // The later card goes into the one that appeared first.
      actions.append(button(()=>t('locations.merge_do'),()=>merge(hint.b,hint.bPath,hint.a,hint.aPath),true),
        button(()=>t('locations.dismiss'),()=>change(`/dismiss`,'POST',{a:hint.a,b:hint.b},'locations.dismissed')));
      item.append(actions);list.append(item);
    }
    section.append(list);
  }
  for(const row of rows){
    const item=node('div',null,'location-row');item.dataset.id=row.id;item.style.marginInlineStart=`${row.depth}rem`;
    const head=node('p');head.append(node('strong',()=>row.path));
    if(row.merged)head.append(document.createTextNode(' '),node('span',()=>t('locations.merged',{p0:row.targetPath}),'hint'));
    item.append(head,node('p',()=>row.scenes?t('locations.scenes',{p0:row.scenes}):t('locations.no_scenes'),'hint'));
    if(row.nestedScenes)item.append(node('p',()=>t('locations.nested_scenes',{p0:row.nestedScenes}),'hint location-nested'));
    if(row.modelScenes.length){
      const places=node('div',null,'actions location-model-scenes');
      for(const scene of row.modelScenes)places.append(button(()=>t('locations.remove_from_scene',{p0:scene.label}),()=>removeFromScene(row,scene)));
      item.append(places);
    }
    item.append(entriesBlock(row));
    if(choosing===row.id)item.append(chooser(row));
    else if(gluing===row.id)item.append(glueChooser(row));
    else{
      const actions=node('div',null,'actions');
      if(row.canMerge&&mergeTargets(data,row.id).length)actions.append(button(()=>t('locations.merge'),()=>{choosing=row.id;draw()}));
      if(!row.merged&&glueOptions(data,row.id).length)actions.append(button(()=>t('locations.glue'),()=>{gluing=row.id;draw()}));
      if(row.canSplit)actions.append(button(()=>t('locations.split'),()=>change(`/${row.id}/split`,'POST',{},'locations.split_notice',{ids:[row.id],names:[row.path]})));
      if(actions.children.length)item.append(actions);
    }
    section.append(item);
  }
  if(glueRows(data).length)section.append(glues());
}

function keepLiveDrafts(){const keep=liveDrafts(drafts,data);drafts.clear();for(const [key,draft] of keep)drafts.set(key,draft)}

async function load(){
  if(!storyId)return;
  const at=epoch;
  let fresh;
  let view;
  // The story's active scenes (as the workspace reads them) name an entry's anchor and fill the scene picker; a card
  // lists only the scenes of its own place, while an anchor may be any active scene of the story.
  try{[fresh,view]=await Promise.all([api(`/api/stories/${storyId}/locations`),api(`/api/stories/${storyId}`)])}
  catch(e){if(at===epoch){data=null;notice(diagnostic(e.message),'error');draw()}return}
  if(at!==epoch)return;  // a change answered meanwhile holds a newer list
  scenes=(view?.scenes||[]).map(s=>({id:s.id,position:s.position,title:s.title})).sort((a,b)=>a.position-b.position);
  data=fresh;keepLiveDrafts();  // a card merged elsewhere takes its draft away
  draw();
}

// subject {ids, names} (or a function of the new data giving it): the cards a change touches; the author then decides
// on the dependent scenes. saved(): what the page forgets once the server took the change (before the redraw).
async function change(path,method,body,done,subject=null,saved=null){
  if(busy||!data)return false;
  const before=data.story_revision,story=storyId;busy=true;epoch++;draw();
  let dependent=[];
  try{
    data=await api(`/api/stories/${story}/locations${path}`,json(method,{...body,expected_revision:before}));
    dependent=data.dependent_scene_ids||[];
    if(saved)saved();
    keepLiveDrafts();
    notice(msg(done));
  }catch(e){notice(diagnostic(e.message),'error');await load();return false}  // drafts survive the reload
  finally{busy=false;draw();if(reloadAfterChange){reloadAfterChange=false;void load()}}
  if(typeof subject==='function')subject=subject(data);
  // The workspace notices the moved story revision when the author returns to it (MCP-BRIDGE).
  if(subject)await offerInvalidation(story,'location',subject.ids,subject.names,dependent);
  return true;
}

async function merge(id,path,into,intoPath){
  if(!into||!await confirmDialog(t('locations.merge_confirm',{p0:path,p1:intoPath||''}),{accept:t('locations.merge_do')}))return;
  choosing=null;
  await change(`/${id}/merge`,'POST',{into},'locations.merged_notice',{ids:[id,into],names:[path,intoPath||'']});
}

// R-51: a place a model gave the scene goes after a confirmation; then, as for any card change, the author decides on
// the dependent scenes.
async function removeFromScene(row,scene){
  if(!await confirmDialog(t('locations.remove_confirm',{p0:row.path,p1:scene.label}),{accept:t('locations.remove_do')}))return;
  await change(`/${row.id}/remove-from-scene`,'POST',{scene_id:scene.id},'locations.removed',{ids:[row.id],names:[row.path]});
}

// MEMORY-LOCATIONS-S11: the phrase becomes a glue of the story; plan scenes get the glued card at once.
async function glue(option){
  if(!option||!await confirmDialog(t('locations.glue_confirm',{p0:option.phrase,p1:option.scenes}),{accept:t('locations.glue_do')}))return;
  gluing=null;
  await change('/glue','POST',{phrase:option.phrase},'locations.glued',{ids:option.cardIds,names:[option.phrase]});
}

async function unglue(item){
  if(!await confirmDialog(t('locations.unglue_confirm',{p0:item.phrase}),{accept:t('locations.unglue')}))return;
  await change('/unglue','POST',{key:item.key},'locations.unglued',
    fresh=>({ids:(fresh?.glue_candidates||[]).find(c=>c.key===item.key)?.card_ids||['glue:'+item.key],names:[item.phrase]}));
}

// LOCATION-ENTRIES: an entry is saved through change(), so the dependent scenes are offered as for any card change.
async function saveEntry(row,entry,key,body){
  const path=entry?`/${row.id}/entries/${entry.id}`:`/${row.id}/entries`;
  await change(path,entry?'PUT':'POST',body,entry?'locations.entry.saved':'locations.entry.added',{ids:[row.id],names:[row.path]},
    ()=>{drafts.delete(key);editing.delete(key);if(!entry)adding.delete(row.id)});
}

// LOCATION-ENTRIES: the author settles an open conflict (keep, replace, both, from the scene); same CAS change and offer of the
// dependent scenes as for an entry.
async function resolveConflict(row,conflict,action,more={},saved=null){
  await change(`/${row.id}/conflicts/${conflict.id}/resolve`,'POST',{action,...more},`locations.conflict.${action}_done`,{ids:[row.id],names:[row.path]},saved);
}

async function deleteEntry(row,entry){
  if(!await confirmDialog(t('locations.entry.delete_confirm',{p0:entry.text}),{accept:t('locations.entry.delete')}))return;
  const key=`${row.id}/${entry.id}`;
  await change(`/${row.id}/entries/${entry.id}`,'DELETE',{},'locations.entry.deleted',{ids:[row.id],names:[row.path]},
    ()=>{drafts.delete(key);editing.delete(key)});
}

// LOCATION-ENTRIES (design §4.1, «Окрема дія»): «Записати обстановку сцен (N)» while N > 0. The dialog reads the
// read-only preview (scenes, calls, cost, why it cannot start) and nothing runs without «Запустити»; the run starts with
// the fingerprint of the preview shown, and a 409 for a changed plan reads the preview again. The run's progress is the
// story's run row in the workspace; this page only says that a run is going and reloads the list when it ends.
const SETTING_ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const setting={section:document.querySelector('#place-setting'),open:document.querySelector('#place-setting-open'),
  run:document.querySelector('#place-setting-run'),dialog:document.querySelector('#place-setting-dialog'),
  summary:document.querySelector('#place-setting-summary'),scenes:document.querySelector('#place-setting-scenes'),
  cost:document.querySelector('#place-setting-cost'),reason:document.querySelector('#place-setting-reason'),
  status:document.querySelector('#place-setting-status'),submit:document.querySelector('#place-setting-submit'),
  cancel:document.querySelector('#place-setting-cancel')};
let settingScene=null,settingOpener=null;  // the one scene the dialog is open for (null: every waiting one) and its button
let plan=null,planEpoch=0,planLoading=false,starting=false,settingRun=null,settingTimer=null;
let pollFailed=false;  // a failing poll says so once, until a poll succeeds again
let reloadAfterChange=false;  // a run that ended during a change reloads the list once the change is done
const say=(target,render)=>{if(render)uiText(target,'textContent',render);else target.textContent=''};

function syncSetting(){
  if(!setting.section)return;
  const count=waitingScenes(data);
  setting.section.hidden=!count&&!settingRun;
  setting.open.hidden=!count||!!settingRun;  // one run at a time: the button comes back when it ends
  uiText(setting.open,'textContent',()=>t('locations.setting.open',{p0:count}));
  for(const again of page.querySelectorAll('.location-reread button'))again.disabled=busy||!!settingRun;
}
function settingCost(cost){
  if(cost?.total_usd!=null)return t('locations.setting.cost_total',{p0:cost.total_usd});
  return cost?.reason?t('locations.setting.cost_unknown_reason',{p0:diagnostic(cost.reason)}):t('locations.setting.cost_unknown');
}
function syncSettingDialog(){
  setting.submit.disabled=planLoading||starting||!plan||!plan.ready;
  setting.reason.hidden=!plan||plan.ready;
  setting.reason.replaceChildren();
  // ROLE-SETTINGS-LINK: «Налаштуйте Архіваріуса: …» links to the memory role's settings.
  if(plan&&!plan.ready)showDiagnostic(setting.reason,plan.reason||'',storyId,document);
  setting.dialog.setAttribute('aria-busy',String(planLoading||starting));
}
function clearSettingPreview(){say(setting.summary,null);say(setting.cost,null);setting.scenes.replaceChildren()}
async function loadSettingPreview(message=null){
  const ask=++planEpoch;plan=null;clearSettingPreview();planLoading=true;
  say(setting.status,message||(()=>t('locations.setting.loading')));syncSettingDialog();
  try{
    const result=await api(`/api/stories/${encodeURIComponent(storyId)}/place-setting/preview`,json('POST',settingScene?{scene_id:settingScene}:{}));
    if(ask!==planEpoch)return;
    plan=result;
    uiText(setting.summary,'textContent',()=>t('locations.setting.summary',{p0:result.scene_ids.length,p1:result.calls}));
    for(const id of result.scene_ids){
      const scene=scenes.find(item=>item.id===id);  // author text, never localized
      const item=document.createElement('li');item.textContent=scene?`${scene.position+1}. ${scene.title}`:id;setting.scenes.append(item);
    }
    if(result.calls)uiText(setting.cost,'textContent',()=>settingCost(result.cost));
    if(!message)say(setting.status,null);
  }catch(error){if(ask===planEpoch)say(setting.status,()=>diagnostic(error.message))}
  finally{if(ask===planEpoch){planLoading=false;syncSettingDialog()}}
}
async function startSetting(){
  if(!plan||setting.submit.disabled)return;
  starting=true;say(setting.status,null);syncSettingDialog();
  try{
    const created=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:settingRunRequest(storyId,plan,settingScene)}));
    followSetting(created);  // first: the button hides, so closing the dialog moves focus to the run's status line
    setting.dialog.close();
    notice(t('locations.setting.started'));
  }catch(error){
    if(error.status===409&&diagnostic(error.message)===t('place_setting.server.plan_changed')){
      // The plan changed after the preview: read it again; the author starts after checking it.
      starting=false;await loadSettingPreview(()=>t('locations.setting.stale'));return;
    }
    say(setting.status,()=>diagnostic(error.message));
  }finally{starting=false;syncSettingDialog()}
}
function showSettingRun(){
  const active=!!settingRun&&SETTING_ACTIVE.has(settingRun.state);
  setting.run.hidden=!active;
  say(setting.run,active?()=>t('locations.setting.running'):null);
  syncSetting();
}
async function settingEnded(run){
  settingRun=null;showSettingRun();
  if(run.state==='completed')notice(t('locations.setting.done'));
  else if(run.state==='cancelled')notice(t('locations.setting.cancelled'));
  else notice(t('locations.setting.failed',{p0:run.error?diagnostic(run.error):t('locations.setting.no_reason')}),'error');
  // The scenes it wrote no longer wait; their entries and conflicts are new.
  if(busy)reloadAfterChange=true;else await load();
}
function followSetting(run){
  clearTimeout(settingTimer);
  if(!SETTING_ACTIVE.has(run.state)){void settingEnded(run);return}
  settingRun=run;showSettingRun();
  settingTimer=setTimeout(async()=>{
    let fresh;
    try{fresh=(await api(`/api/runs/${encodeURIComponent(run.id)}`,{fresh:true})).run}
    catch(error){
      if(!pollFailed)notice(diagnostic(error.message),'error');
      pollFailed=true;settingTimer=setTimeout(()=>followSetting(run),6000);return;
    }
    pollFailed=false;followSetting(fresh);
  },2000);
}
async function findSettingRun(){
  const {runs}=await api(`/api/stories/${encodeURIComponent(storyId)}/runs`);
  const latest=(runs||[]).filter(item=>item.request?.mode==='place_setting'&&SETTING_ACTIVE.has(item.state))
    .sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)))[0];
  if(latest)followSetting(latest);
}
function openSetting(sceneId,opener){
  if(setting.dialog.open)return;
  settingScene=sceneId;settingOpener=opener;
  say(setting.status,null);setting.dialog.showModal();setting.open.setAttribute('aria-expanded',String(!sceneId));
  void loadSettingPreview();
}
if(page&&setting.section&&setting.dialog){
  setting.open.addEventListener('click',()=>openSetting(null,setting.open));
  setting.submit.addEventListener('click',()=>void startSetting());
  setting.cancel.addEventListener('click',()=>setting.dialog.close());
  setting.dialog.addEventListener('close',()=>{planEpoch++;plan=null;planLoading=false;clearSettingPreview();syncSettingDialog();
    setting.open.setAttribute('aria-expanded','false');
    // The button of one scene is gone after a redraw: the focus then goes where the whole-book one would.
    (settingRun?setting.run:settingOpener?.isConnected?settingOpener:setting.open).focus();settingScene=settingOpener=null});
  findSettingRun().catch(error=>notice(diagnostic(error.message),'error'));
}

if(page){
  const back=document.querySelector('#locations-return');
  if(back)back.href=returnLink(storyId,location.search);
  globalThis.addEventListener('beforeunload',event=>{if(hasDrafts(drafts)){event.preventDefault();event.returnValue=''}});
  // «Back» can restore this page from the browser cache with an old story revision: reload the list (drafts stay).
  globalThis.addEventListener('pageshow',event=>{if(event.persisted&&!busy)void load()});
  void load();
  // LOCATION-ENTRIES §5: «Шукати обстановку місць» — the same preview, run and proposal as the characters page, with
  // `scope='places'`; an accepted proposal moves the story revision, so the list is read again. Typed entries do not
  // hold the acceptance back: they stay drafts and a refused save keeps them.
  installCharacterExtract({storyId,api,json,notice,scope:'places',onAccepted:()=>load(),isDirty:()=>false});
}
