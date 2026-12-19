// MEMORY-LOCATIONS-S07, S12: the «Locations» page of a story (/stories/{id}/locations, like the characters page; the
// scene's memory tab only links here). Cards come from «Локація:» lines of scene plans;
// the author merges look-alikes, splits them back, hides a suggestion, adds, edits and deletes the setting entries of a
// card for the planner and the writer (LOCATION-ENTRIES), removes a place a model gave a scene (R-51) and glues a name the
// parse cut into one (MEMORY-LOCATIONS-S11). Every change is CAS on the story revision; a refused save keeps the typed entry.
import {t,msg,uiText,uiAttr,diagnostic,getLocale} from './i18n.js';
import {api,json,notice} from './api.js';
import {confirmDialog} from './dialogs.js';
import {offerInvalidation} from './link-invalidation.js';
import {returnLink} from './workspace-links.js';
import {ASPECTS,aspectLabel,conflictRows,disagreementLabels,entryAnchor,entryBody,entryDraft,entryGroups,glueOptions,glueRows,hasDrafts,
  liveDrafts,locationRows,mergeTargets,sameValues,suggestionRows} from './locations.js';

const page=document.querySelector('#locations-page');
const storyId=page?.dataset.storyId||null;
let data=null,choosing=null,gluing=null,busy=false;
let epoch=0;  // bumped by every change: a list read before it is stale and dropped
const drafts=new Map();  // '<card>/<entry>' or '<card>/new' -> typed entry values not saved yet (entryDraft shape)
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

// LOCATION-ENTRIES: the entries of a card by aspect, the merge disagreement of a target and the open conflicts with their
// three actions. Entry text comes as text, never as HTML.
function entriesBlock(row){
  const wrap=node('div',null,'location-entries');
  if(row.disagreements.length)wrap.append(node('p',()=>t('locations.disagreement',{p0:disagreementLabels(row,getLocale()).join(', ')}),'location-disagreement'));
  if(row.conflicts.length){
    const box=node('div',null,'location-conflicts');box.append(node('h3',()=>t('locations.conflict.title')));
    row.conflicts.forEach((conflict,index)=>{
      const rowOf=()=>conflictRows(row,getLocale(),scenes,storyId)[index];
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
      // Every button names the conflict it settles, as the buttons of an entry do.
      const actions=node('div',null,'actions');
      for(const action of ['keep','replace','from_scene']){
        if(action==='from_scene'&&!found.canFromScene)continue;
        const act=button(()=>t('locations.conflict.'+action),()=>resolveConflict(row,conflict,action));
        uiAttr(act,'aria-label',()=>{const c=rowOf();return t(`locations.conflict.${action}_named`,{p0:c.label,p1:c.text})});
        actions.append(act);
      }
      item.append(line,actions);box.append(item);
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
  finally{busy=false;draw()}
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

// LOCATION-ENTRIES: the author settles an open conflict (keep, replace, from the scene); same CAS change and offer of the
// dependent scenes as for an entry.
async function resolveConflict(row,conflict,action){
  await change(`/${row.id}/conflicts/${conflict.id}/resolve`,'POST',{action},`locations.conflict.${action}_done`,{ids:[row.id],names:[row.path]});
}

async function deleteEntry(row,entry){
  if(!await confirmDialog(t('locations.entry.delete_confirm',{p0:entry.text}),{accept:t('locations.entry.delete')}))return;
  const key=`${row.id}/${entry.id}`;
  await change(`/${row.id}/entries/${entry.id}`,'DELETE',{},'locations.entry.deleted',{ids:[row.id],names:[row.path]},
    ()=>{drafts.delete(key);editing.delete(key)});
}

if(page){
  const back=document.querySelector('#locations-return');
  if(back)back.href=returnLink(storyId,location.search);
  globalThis.addEventListener('beforeunload',event=>{if(hasDrafts(drafts)){event.preventDefault();event.returnValue=''}});
  // «Back» can restore this page from the browser cache with an old story revision: reload the list (drafts stay).
  globalThis.addEventListener('pageshow',event=>{if(event.persisted&&!busy)void load()});
  void load();
}
