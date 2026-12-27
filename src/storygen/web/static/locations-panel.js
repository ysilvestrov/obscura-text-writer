// MEMORY-LOCATIONS-S07, S12: the «Locations» page of a story (/stories/{id}/locations, like the characters page; the
// scene's memory tab only links here): a tree of places and the card of one of them, named by `?place=` in the address.
// Cards come from «Локація:» lines of scene plans;
// the author merges look-alikes, splits them back, hides a suggestion, adds, edits and deletes the setting entries of a
// card for the planner and the writer (LOCATION-ENTRIES), removes a place a model gave a scene (R-51) and glues a name the
// parse cut into one (MEMORY-LOCATIONS-S11). Every change is CAS on the story revision; a refused save keeps the typed entry.
import {callCount,moneyValue,settingSummary} from './amounts.js';
import {t,msg,uiText,uiAttr,diagnostic,formatDay,getLocale} from './i18n.js';
import {api,json,notice} from './api.js';
import {confirmDialog} from './dialogs.js';
import {showDiagnostic} from './role-settings-link.js';
import {offerInvalidation} from './link-invalidation.js';
import {returnLink} from './workspace-links.js';
import {installCharacterExtract} from './character-extract.js';
import {ASPECTS,CONFLICT_ACTIONS,aspectLabel,carriedRecords,clashRows,comparingScenes,decisions,disagreementRows,entryBody,entryDraft,entryForce,entryGroups,
  entrySources,glueOptions,glueRows,hasDrafts,liveDrafts,locationRows,mergeTargets,nestedNames,placeGroup,placeTree,rereadScenes,resolvePlace,
  rivals,sameValues,settingRunRequest,suggestionRows,unusedText,waitingLabels,waitingScenes} from './locations.js';

const page=document.querySelector('#locations-page');
const storyId=page?.dataset.storyId||null;
let data=null,choosing=null,gluing=null,marking=null,busy=false;
let epoch=0;  // bumped by every change: a list read before it is stale and dropped
const drafts=new Map();  // '<card>/<entry>' or '<card>/new' -> typed entry values not saved yet (entryDraft shape)
const joining=new Set();  // '<card>/clash/<conflict or record>' and '<card>/settle/<aspect>': the open forms of a joined text
const editing=new Set();  // '<card>/<entry>': entries whose edit form is open
const adding=new Set();  // card ids whose «Add an entry» form the author opened
let scenes=[];  // active scenes of the story, for «from scene N» and the scene picker

const JOINED_LIMIT=300;  // location_entries.ENTRY_TEXT_LIMIT
const node=(tag,render,className)=>{const n=document.createElement(tag);if(className)n.className=className;if(render)uiText(n,'textContent',render);return n};
function button(render,onclick,primary=false){const b=node('button',render,primary?'':'secondary');b.type='button';b.disabled=busy;b.onclick=onclick;return b}
const $=id=>document.querySelector('#'+id);
const ui={bar:$('locations-bar'),find:$('locations-find'),waiting:$('locations-waiting'),outside:$('locations-outside'),
  open:$('locations-duplicates-open'),split:$('locations-split'),tree:$('locations-tree'),glues:$('locations-glues'),
  card:$('location-card'),empty:$('locations-page-empty'),dialog:$('locations-duplicates'),list:$('locations-duplicates-list'),
  status:$('locations-duplicates-status'),close:$('locations-duplicates-close')};
let place=new URLSearchParams(location.search).get('place');  // the card of the address; resolvePlace() says which one is shown
const keeping=new Map();  // '<a>/<b>' of a suggested pair -> the card whose name the author wants to keep

// A redraw replaces the nodes: the focus goes back to the node with the same `data-focus`, or to the one an action asked
// for (`nextFocus`); when it is gone, to the heading of the card (in the dialog, to its close button).
let nextFocus=null,focusWanted=null;
const keyed=(control,key)=>{control.dataset.focus=key;return control};
function keepFocus(){
  const at=document.activeElement,region=[ui.tree,ui.card,ui.dialog].find(part=>part.contains(at));
  if(nextFocus){focusWanted={key:nextFocus,region:region||ui.card};nextFocus=null}
  else if(region)focusWanted={key:at.dataset.focus||'',region,start:at.selectionStart,end:at.selectionEnd};
  else if(at&&at!==document.body)focusWanted=null;
}
function giveFocus(){
  if(!focusWanted||busy)return;  // a disabled button takes no focus: the draw after the change gives it
  const {key,region,start,end}=focusWanted;focusWanted=null;
  const target=(key&&region.querySelector(`[data-focus="${CSS.escape(key)}"]:not(:disabled)`))
    ||(region===ui.dialog?ui.close:ui.card.querySelector('h2'));
  target?.focus({preventScroll:true});
  if(start!=null&&target?.dataset.focus===key&&target.setSelectionRange)target.setSelectionRange(start,end);
}

function setPlace(id,push=true){
  place=id;
  const url=new URL(location.href);url.searchParams.set('place',id);
  history[push?'pushState':'replaceState'](null,'',url);
}
function openPlace(id,heading=false){if(resolvePlace(data,place)!==id||!place)setPlace(id);if(heading)nextFocus='heading';draw()}

function field(render,control){const label=node('label',null,'location-entry-field');label.append(node('span',render),control);return label}

// A typed value is a draft while it differs from what the server holds; the tree marks the place it belongs to.
function setDraft(key,typed){
  if(liveDrafts(new Map([[key,typed]]),data).size)drafts.set(key,typed);else drafts.delete(key);
  if([...unsavedPlaces()].join()!==markedPlaces)drawTree();
}
const unsavedPlaces=()=>new Set([...drafts.values()].map(draft=>resolvePlace(data,draft.card)));
let markedPlaces='';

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
  for(const [name,control] of Object.entries({aspect,text,availability,scene,submit}))keyed(control,`${key}/${name}`);
  const showState=()=>{
    text.maxLength=aspect.value==='general'?2000:300;sceneField.hidden=availability.value!=='from_scene';
    submit.disabled=busy||!!shown&&sameValues(typedValues(),shown);
  };
  const sync=()=>{
    const typed=typedValues();
    setDraft(key,typed);
    showState();
  };
  showState();
  aspect.onchange=sync;text.oninput=sync;availability.onchange=sync;scene.onchange=sync;
  const actions=node('div',null,'actions');actions.append(submit);
  if(entry)actions.append(button(()=>t('locations.cancel'),()=>{editing.delete(key);drafts.delete(key);nextFocus='edit/'+key;draw()}));
  form.onsubmit=event=>{event.preventDefault();void saveEntry(row,entry,key,entryBody({aspect,text,availability,scene}))};
  form.append(field(()=>t('locations.entry.aspect'),aspect),field(()=>t('locations.entry.text')+' — '+row.path,text),
    field(()=>t('locations.entry.availability'),availability),sceneField,actions);
  return form;
}

// The one text of two or more, prefilled with them joined. `about` names the draft, `note` tells what the text will do.
function joinedForm(key,about,joined,label,note,save){
  const form=node('form',null,'location-entry-form location-both-form');
  const text=document.createElement('input');text.type='text';
  text.value=drafts.get(key)?.text??joined;
  const submit=node('button',()=>t('locations.entry.save'));submit.type='submit';
  keyed(text,`${key}/text`);keyed(submit,`${key}/submit`);
  // Two long texts may not fit: the form says by how much, and the server refuses to save them.
  const long=node('p',null,'location-too-long');long.setAttribute('role','status');
  const showState=()=>{
    const count=text.value.trim().length;submit.disabled=busy||!count;
    if(count>JOINED_LIMIT)uiText(long,'textContent',()=>t('locations.settle.too_long',{p0:count,p1:JOINED_LIMIT}));else long.textContent='';
  };
  text.oninput=()=>{
    const typed={...about,text:text.value};
    setDraft(key,typed);
    showState();
  };
  showState();
  const close=()=>{joining.delete(key);drafts.delete(key)};
  const actions=node('div',null,'actions');actions.append(submit,button(()=>t('locations.cancel'),()=>{close();draw()}));
  form.onsubmit=event=>{event.preventDefault();void save(text.value,close)};
  form.append(field(()=>t('locations.conflict.both_text',{p0:label()}),text));if(note)form.append(node('p',note,'hint'));form.append(long,actions);
  return form;
}

const forceText=force=>t(force.key,{p0:force.p0,p1:force.p1});
const bookOf=()=>({title:data.story_title,dates:data.prose_dates||{}});

// One source in words: a scene is a link to its prose or plan, with the quote after it.
function sourceNode(source){
  const line=node('span',null,'location-source');line.dataset.kind=source.kind;
  const key='locations.source.'+(source.kind==='author'?'':source.author?'author_':source.likely?'likely_':'')+source.kind;
  const named=source.kind==='prose'&&source.name&&!source.author;  // the author's own text names only the scene it rests on
  line.append(node('span',()=>t(named?'locations.source.prose_book':key,{p0:source.name})));
  if(source.href){const link=node('a',()=>source.label);link.href=source.href;line.append(document.createTextNode(' '),link)}
  if(source.day)line.append(node('span',()=>t(source.kind==='file'?'locations.source.imported':'locations.source.written',{p0:formatDay(source.day)})));
  if(source.quote){const quote=node('q',()=>source.quote);line.append(document.createTextNode(' · '),quote)}
  return line;
}
// The first scene is named, the others open under «ще N»; a book and a file are always both named.
function sourcesNode(sources){
  const wrap=node('div',null,'location-sources hint'),scenes=sources.filter(s=>s.href),others=sources.filter(s=>!s.href);
  const first=node('p');
  for(const source of [...scenes.slice(0,1),...others]){if(first.children.length)first.append(document.createTextNode(' · '));first.append(sourceNode(source))}
  wrap.append(first);
  if(scenes.length>1){
    const more=node('details'),list=node('ul');more.append(node('summary',()=>t('locations.source.more',{p0:scenes.length-1})),list);
    for(const source of scenes.slice(1)){const item=node('li');item.append(sourceNode(source));list.append(item)}
    wrap.append(more);
  }
  return wrap;
}

// What a scene gave before its prose or places changed is marked until the scene is read again.
function waitingMark(line,ids){
  for(const name of waitingLabels(ids,scenes))
    line.append(document.createTextNode(' · '),node('span',()=>t('locations.waiting',{p0:name}),'hint location-waiting'));
}

// A decision the page asks for: what differs, which text the writer gets until then, and the two texts side by side.
function decisionBox(className,title,writer,sides){
  const wrap=node('section',null,'location-decision '+className);
  wrap.append(node('h3',title),node('p',writer,'location-writer'));
  const pair=node('div',null,'location-pair');
  for(const side of sides){
    const part=node('div',null,'location-side');part.append(node('b',()=>side.text),sourcesNode(side.sources));
    if(side.note)part.append(node('span',side.note,'hint location-side-note'));
    if(side.after)part.append(side.after);
    pair.append(part);
  }
  wrap.append(pair);return wrap;
}
const writerGets=text=>()=>text==null?t('locations.writer_none'):t('locations.writer_gets',{p0:text});

// Two texts of one aspect that contradict each other: where each came from and applies now, «Choose» by each, then the
// other decisions the server offers. Every button names the text or the aspect it is about.
function clashBox(found,group){
  const key=`${found.card}/clash/${found.id}`,owner=group.find(row=>row.id===found.card);
  const label=()=>aspectLabel(found.aspect,getLocale());
  const box=node('section',null,'location-clash');box.dataset.clash=found.id;box.append(node('h4',()=>t('locations.clash.title')));
  const act=(name,render,named,onclick,primary=false)=>{
    const control=keyed(button(render,onclick,primary),`${key}/${name}`);uiAttr(control,'aria-label',named);return control;
  };
  found.sides.forEach((side,index)=>{
    const part=node('div',null,'location-clash-side'),body=node('div');
    body.append(node('b',()=>side.text),sourcesNode(side.sources));
    const force=node('p',null,'hint location-side-note');force.append(node('span',()=>forceText(side.force)));
    if(side.card)force.append(document.createTextNode(' · '),node('span',()=>t('locations.from_merged',{p0:side.card})));
    body.append(force);part.append(body);
    // A text that stands in a block is not listed below: what it was chosen against before can be asked again here.
    const holder=group.find(row=>row.entries.some(entry=>entry.id===side.id)),again=holder?openAgain(holder,{id:side.id,text:side.text},group):[];
    if(again.length){const line=node('div',null,'actions location-side-actions');line.append(...again);body.append(line)}
    if(side.pick)part.append(act('choose/'+index,()=>t('locations.clash.choose'),()=>t('locations.clash.choose_named',{p0:side.text}),
      ()=>decide(owner,found,'choose',{side}),true));
    box.append(part);
  });
  if(found.waiting.length){const line=node('p');waitingMark(line,found.waiting);line.firstChild.remove();box.append(line)}
  if(joining.has(key)&&found.actions.includes('merge')){
    box.append(joinedForm(key,{card:found.card,clash:found.id},found.joined,label,null,(text,close)=>decide(owner,found,'merge',{text},close)));
    return box;
  }
  const actions=node('div',null,'actions');
  for(const action of found.actions){
    const text=()=>t('locations.clash.'+action,{p0:found.since});
    actions.append(act(action,text,()=>`${text()}: ${label()} — ${found.sides.map(side=>side.text).join(' / ')}`,()=>{
      if(action!=='merge'){void decide(owner,found,action);return}
      joining.add(key);nextFocus=`${key}/text`;draw();
    }));
  }
  if(actions.children.length)box.append(actions);
  return box;
}

// Merged cards that say different things of one aspect: the author gives the writer one text for all of them — one of the
// texts, or a joined one. Every choice says where its text will start.
function disagreementBox(group,found){
  const [row]=group,key=`${row.id}/settle/${found.aspect}`,label=()=>aspectLabel(found.aspect,getLocale()),many=found.options.length>2;
  const starts=start=>start?t('locations.settle.starts_scene',{p0:start}):t('locations.settle.starts');
  const act=(name,render,named,onclick,primary=false)=>{
    const control=keyed(button(render,onclick,primary),`${key}/${name}`);uiAttr(control,'aria-label',named);return control;
  };
  const keep=(option,index,render)=>act(index,render,()=>t('locations.settle.keep_named',{p0:label(),p1:option.text}),()=>settle(row,found.aspect,option.text));
  const item=decisionBox('location-disagreement',()=>t('locations.disagreement',{p0:label()}),writerGets(found.current),
    found.options.map((option,index)=>{
      const note=()=>option.card?t('locations.settle.from_merged',{p0:option.card,p1:starts(option.start)}):starts(option.start);
      return {...option,note,after:many?keep(option,index,()=>t('locations.settle.keep')):null};
    }));
  item.dataset.aspect=found.aspect;
  if(joining.has(key)){
    item.append(joinedForm(key,{card:row.id,settle:found.aspect},found.bothText,label,()=>starts(found.bothStart),
      (text,close)=>settle(row,found.aspect,text,close)));
    return item;
  }
  const actions=node('div',null,'actions');
  actions.append(act('both',()=>t(many?'locations.settle.all':'locations.settle.both'),()=>t(many?'locations.settle.all_named':'locations.settle.both_named',{p0:label()}),
    ()=>{joining.add(key);nextFocus=`${key}/text`;draw()},true));
  if(!many)actions.append(keep(found.options[0],0,()=>t('locations.settle.first')),keep(found.options[1],1,()=>t('locations.settle.second')));
  if(group.length===2)actions.append(act('split',()=>t('locations.settle.split'),()=>t('locations.split_named',{p0:group[1].path}),()=>split(group[1])));
  item.append(actions);
  if(group.length>2)item.append(node('p',()=>t('locations.settle.split_hint'),'hint'));
  return item;
}

function decisionsBlock(group){
  const wrap=node('div',null,'location-conflicts'),[row]=group;
  for(const found of disagreementRows(group,getLocale(),storyId,scenes))wrap.append(disagreementBox(group,found));
  for(const other of decisions(data,row.id).lost){
    const item=node('section',null,'location-decision location-lost');
    const actions=node('div',null,'actions');
    actions.append(keyed(button(()=>t('locations.lost_merge',{p0:other.path}),()=>merge(row.id,row.path,other.id,other.path),true),'lost/merge/'+other.id),
      keyed(button(()=>t('locations.different'),()=>dismiss(row.id,other.id)),'lost/different/'+other.id));
    item.append(node('h3',()=>t('locations.lost')),node('p',()=>t('locations.lost_text',{p0:other.path})),actions);wrap.append(item);
  }
  return wrap;
}

// «Change the choice» of every decision an entry carries.
const openAgain=(owner,entry,group)=>carriedRecords(group,entry).map(record=>{
  const again=keyed(button(()=>t('locations.clash.open'),()=>change(`/${record.card}/contradictions/${record.id}/resolve`,'POST',{action:'open'},
    'locations.clash.open_done',{ids:[owner.id],names:[owner.path]},()=>{nextFocus=`${record.card}/clash/${record.id}/choose/0`})),`open/${record.id}`);
  uiAttr(again,'aria-label',()=>t('locations.clash.open_named',{p0:entry.text,p1:record.other}));again.className='quiet';
  return again;
});

// LOCATION-ENTRIES: one entry with its source, where it applies from and its two buttons. Entry text comes as text, never
// as HTML. An entry of a card merged here says so and is changed on its own card.
function entryItem(owner,entry,group,unused=false){
  const key=`${owner.id}/${entry.id}`;
  if(editing.has(key))return entryForm(owner,entry);
  const item=node('div',null,'location-entry');item.dataset.entry=entry.id;
  if(entry.anchor_trashed)item.dataset.trashed='true';
  const body=node('div',null,'location-entry-body'),since=node('p',null,'hint location-entry-since');
  since.append(node('span',()=>forceText(entryForce(entry,scenes))));
  if(entry.state?.gone)item.classList.add('is-unused');
  if(owner.merged)since.append(document.createTextNode(' · '),node('span',()=>t('locations.from_merged',{p0:owner.path})));
  if(unused){item.classList.add('is-unused');since.append(document.createTextNode(' · '),node('span',()=>t('locations.settle.unused')))}
  waitingMark(since,entry.waiting_scene_ids);
  body.append(node('p',()=>entry.text,'location-entry-text'),sourcesNode(entrySources(entry,storyId,bookOf())),since);
  // Every entry has the same two buttons: their names say which entry they act on.
  const edit=keyed(button(()=>t('locations.entry.edit'),()=>{editing.add(key);nextFocus=`${key}/text`;draw()}),'edit/'+key);
  uiAttr(edit,'aria-label',()=>t('locations.entry.edit_named',{p0:entry.text}));
  const remove=keyed(button(()=>t('locations.entry.delete'),()=>deleteEntry(owner,entry)),'delete/'+key);
  uiAttr(remove,'aria-label',()=>t('locations.entry.delete_named',{p0:entry.text}));
  edit.className='quiet';remove.className='quiet location-dim';
  const actions=node('div',null,'actions'),others=rivals(group,entry);
  actions.append(...openAgain(owner,entry,group));
  if(others.length&&marking!==key){
    const mark=keyed(button(()=>t('locations.clash.mark'),()=>{marking=key;nextFocus='mark-target';draw()}),'mark/'+key);
    uiAttr(mark,'aria-label',()=>t('locations.clash.mark_named',{p0:entry.text}));mark.className='quiet';actions.append(mark);
  }
  actions.append(edit,remove);item.append(body,actions);
  if(others.length&&marking===key)item.append(markChooser(owner,entry,others,key));
  return item;
}

// «Contradicts another…»: the other entry of the aspect; the pair then stands in its own block.
function markChooser(owner,entry,others,key){
  const wrap=node('div',null,'actions location-mark'),select=keyed(document.createElement('select'),'mark-target');
  uiAttr(select,'aria-label',()=>t('locations.clash.mark_target',{p0:entry.text}));
  for(const other of others){const o=node('option',()=>other.text);o.value=other.id;select.append(o)}
  wrap.append(select,button(()=>t('locations.clash.mark_do'),()=>change(`/${owner.id}/contradictions`,'POST',{entry_ids:[entry.id,select.value]},
    'locations.clash.mark_done',{ids:[owner.id],names:[owner.path]},()=>{marking=null;nextFocus='heading'}),true),
    button(()=>t('locations.cancel'),()=>{marking=null;nextFocus='mark/'+key;draw()}));
  return wrap;
}

// The entries of a place by aspect: those of its card and of the cards merged into it.
function entriesBlock(group){
  const wrap=node('div',null,'location-entries');
  const owners=new Map(group.flatMap(row=>row.entries.map(entry=>[entry.id,row])));
  const clashes=clashRows(group,getLocale(),scenes,storyId,bookOf()),inBlock=new Set(clashes.flatMap(found=>found.sides.map(side=>side.id)));
  const groups=entryGroups({entries:group.flatMap(row=>row.entries)},getLocale(),clashes.map(found=>found.aspect));
  if(!groups.length){
    const none=node('div',null,'location-entries-none');
    none.append(node('p',()=>t('locations.entries_none')),node('p',()=>t('locations.entries_none_hint')));wrap.append(none);
  }
  for(const {aspect,entries} of groups){
    const part=node('div',null,'location-entry-group');part.dataset.aspect=aspect;
    const list=node('div'),show=entry=>list.append(entryItem(owners.get(entry.id),entry,group,unusedText(group,owners.get(entry.id),entry)));
    for(const found of clashes)if(found.aspect===aspect)list.append(clashBox(found,group));
    // An entry in a block is not listed again, unless its edit form is open; the ones a decision took out stand last.
    const rest=entries.filter(entry=>!inBlock.has(entry.id)||editing.has(`${owners.get(entry.id).id}/${entry.id}`));
    for(const entry of rest)if(!entry.state?.gone)show(entry);
    for(const entry of rest)if(entry.state?.gone)show(entry);
    part.append(node('h3',()=>aspectLabel(aspect,getLocale())),list);wrap.append(part);
  }
  return wrap;
}

function addBlock(row){
  // The form is built only while open.
  const add=node('details',null,'location-entry-add');add.open=adding.has(row.id)||drafts.has(`${row.id}/new`);
  add.append(keyed(node('summary',()=>t('locations.entry.add')),'add/'+row.id));if(add.open)add.append(entryForm(row,null));
  // The toggle event also follows our own `open` above: only a change from the state it was drawn in is the author's.
  let known=add.open;
  add.addEventListener('toggle',()=>{
    if(add.open===known)return;known=add.open;
    if(known){adding.add(row.id);if(!add.querySelector('form'))add.append(entryForm(row,null))}else adding.delete(row.id);
  });
  return add;
}

function chooser(row){
  const wrap=node('div',null,'actions location-merge');
  const select=keyed(document.createElement('select'),'merge-target');uiAttr(select,'aria-label',()=>t('locations.merge_target',{p0:row.path}));
  for(const target of mergeTargets(data,row.id)){const o=node('option',()=>target.path);o.value=target.id;select.append(o)}
  wrap.append(select,button(()=>t('locations.merge_do'),()=>merge(row.id,row.path,select.value,select.selectedOptions?.[0]?.textContent),true),
    button(()=>t('locations.cancel'),()=>{choosing=null;nextFocus='merge/'+row.id;draw()}));
  return wrap;
}

function glueChooser(row){
  const wrap=node('div',null,'actions location-glue');
  const select=keyed(document.createElement('select'),'glue-target');uiAttr(select,'aria-label',()=>t('locations.glue_target',{p0:row.path}));
  const options=glueOptions(data,row.id);
  for(const option of options){const o=node('option',()=>option.phrase);o.value=option.key;select.append(o)}
  wrap.append(select,button(()=>t('locations.glue_do'),()=>glue(options.find(o=>o.key===select.value)),true),
    button(()=>t('locations.cancel'),()=>{gluing=null;nextFocus='glue/'+row.id;draw()}));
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
  if(!ui.card)return;
  keepFocus();
  const rows=data?locationRows(data):[];
  ui.bar.hidden=ui.split.hidden=!rows.length;ui.empty.hidden=!data||!!rows.length;
  if(rows.length){drawTree();drawCard(rows)}else{ui.tree.replaceChildren();ui.card.replaceChildren()}
  ui.glues.replaceChildren(...(glueRows(data).length?[glues()]:[]));
  drawDuplicates(rows);giveFocus();syncSetting();
}

function drawTree(){
  const current=resolvePlace(data,place),scrolled=ui.tree.scrollTop,unsaved=unsavedPlaces();markedPlaces=[...unsaved].join();
  const tree=placeTree(data,{query:ui.find.value,waiting:ui.waiting.checked,outside:ui.outside.checked,current});
  const list=nodes=>{
    const items=node('ul');
    for(const item of nodes){
      const line=node('li'),open=button(null,()=>openPlace(item.id));
      open.className='location-node'+(item.context?' is-context':'');open.disabled=false;
      open.dataset.id=item.id;open.dataset.path=item.path;keyed(open,'node/'+item.id);if(item.id===current)open.setAttribute('aria-current','true');
      open.append(node('span',()=>item.label,'location-node-name'));
      if(unsaved.has(item.id))open.append(node('span',()=>t('locations.unsaved'),'location-node-unsaved'));
      if(item.count)open.append(node('span',()=>t('locations.need',{p0:item.count}),'location-node-need'));
      line.append(open);if(item.children.length)line.append(list(item.children));items.append(line);
    }
    return items;
  };
  const parts=[];
  for(const group of ['book','outside'])if(tree[group].length)parts.push(node('h2',()=>t('locations.tree_'+group)),list(tree[group]));
  ui.tree.replaceChildren(...(parts.length?parts:[node('p',()=>t('locations.tree_none'),'hint')]));
  ui.tree.scrollTop=scrolled;
  if(drawTree.shown!==current){  // the open place is in sight, also when the address or a merge chose it
    drawTree.shown=current;
    const open=ui.tree.querySelector('[aria-current]');
    if(open){
      const at=open.getBoundingClientRect(),view=ui.tree.getBoundingClientRect();
      if(at.top<view.top||at.bottom>view.bottom)ui.tree.scrollTop+=at.top-view.top-view.height/3;
    }
  }
  const check=(input,key,count)=>{
    input.closest('label').hidden=!count&&!input.checked;uiText(input.nextElementSibling,'textContent',()=>t(key,{p0:count}));
  };
  check(ui.waiting,'locations.only_waiting',tree.waitingCount);check(ui.outside,'locations.show_outside',tree.outsideCount);
  const pairs=suggestionRows(data).length;
  ui.open.disabled=!pairs;uiText(ui.open,'textContent',()=>t('locations.duplicates_open',{p0:pairs}));
}

const placeLink=(row,name)=>{const go=button(()=>name,()=>openPlace(row.id,true));go.className='location-link';return go};

function drawCard(rows){
  const group=placeGroup(rows,resolvePlace(data,place)),[row]=group;
  const card=node('article',null,'location-row');card.dataset.id=row.id;card.dataset.path=row.path;
  const above=[];for(let at=rows.find(r=>r.id===row.parent);at&&at!==row&&!above.includes(at);at=rows.find(r=>r.id===at.parent))above.unshift(at);
  if(above.length){
    const crumbs=node('div',null,'location-crumbs');
    for(const up of above)crumbs.append(placeLink(up,up.name),node('span',()=>'/'));
    card.append(crumbs);
  }
  const head=node('header'),title=keyed(node('h2',()=>row.name),'heading');title.tabIndex=-1;head.append(title);
  if(row.outsidePlan)head.append(node('span',()=>t('locations.outside_badge'),'badge'));
  const facts=node('div',null,'location-facts');
  const named=node('p');
  if(row.sceneLinks.length){
    named.append(node('span',()=>t('locations.scenes')),document.createTextNode(' '));
    row.sceneLinks.forEach((scene,index)=>{
      const link=node('a',()=>scene.label);
      link.href=`/stories/${encodeURIComponent(storyId)}?${new URLSearchParams({scene:scene.id,material:scene.material})}`;
      if(index)named.append(document.createTextNode(', '));named.append(link);
    });
  }else named.append(node('span',()=>t('locations.no_scenes')));
  facts.append(named);
  const inside=rows.filter(r=>!r.merged&&r.parent===row.id);
  if(inside.length){
    const line=node('p',null,'location-inside');line.append(node('span',()=>t('locations.inside')));
    for(const child of inside)line.append(document.createTextNode(' '),placeLink(child,child.name));
    facts.append(line);
  }
  if(row.nestedScenes)facts.append(node('p',()=>t('locations.nested_scenes',{p0:row.nestedScenes}),'location-nested'));
  for(const from of group.slice(1)){
    const line=node('p',null,'location-merged');line.dataset.id=from.id;
    const apart=keyed(button(()=>t('locations.split'),()=>split(from)),'split/'+from.id);
    apart.className='quiet';uiAttr(apart,'aria-label',()=>t('locations.split_named',{p0:from.path}));
    line.append(node('span',()=>t('locations.merged_here',{p0:from.path})),apart);facts.append(line);
  }
  card.append(head,facts);
  const again=[...new Map(group.flatMap(r=>rereadScenes(r,scenes)).map(scene=>[scene.id,scene])).values()];
  if(row.modelScenes.length||again.length){
    const places=node('div',null,'actions location-scene-actions');
    if(again.length){
      const reread=node('div',null,'actions location-reread');
      for(const scene of again)reread.append(keyed(button(()=>t('locations.reread',{p0:scene.label}),event=>openSetting(scene.id,event.currentTarget)),'reread/'+scene.id));
      places.append(reread);
    }
    for(const scene of row.modelScenes)
      places.append(keyed(button(()=>t('locations.remove_from_scene',{p0:scene.label}),()=>removeFromScene(row,scene)),'remove/'+scene.id));
    card.append(places);
  }
  const waiting=decisionsBlock(group);if(waiting.children.length)card.append(waiting);
  card.append(entriesBlock(group));
  const actions=node('div',null,'actions location-card-actions');actions.append(addBlock(row));
  if(choosing===row.id)actions.append(chooser(row));
  else if(gluing===row.id)actions.append(glueChooser(row));
  else{
    if(mergeTargets(data,row.id).length)
      actions.append(keyed(button(()=>t('locations.merge'),()=>{choosing=row.id;nextFocus='merge-target';draw()}),'merge/'+row.id));
    if(glueOptions(data,row.id).length)
      actions.append(keyed(button(()=>t('locations.glue'),()=>{gluing=row.id;nextFocus='glue-target';draw()}),'glue/'+row.id));
  }
  card.append(actions);ui.card.replaceChildren(card);
}

// The suggested pairs, one whose entries no scene gets first. The kept name is the direction of the merge: the other card
// goes into it.
function drawDuplicates(rows){
  const pairs=suggestionRows(data),items=[];
  for(const pair of pairs){
    const key=`${pair.a}/${pair.b}`,sides=[pair.a,pair.b].map(id=>placeGroup(rows,id));
    const item=node('section',null,'location-suggestion');item.dataset.a=pair.a;item.dataset.b=pair.b;
    item.append(node('h3',()=>t(pair.lost?'locations.pair_lost':'locations.pair_similar')));
    const both=node('div',null,'location-pair');
    for(const group of sides){
      const [row]=group,part=node('div',null,'location-side'),texts=node('ul',null,'hint');
      part.append(node('b',()=>row.path),node('span',()=>row.scenes?`${t('locations.scenes')} ${row.scenes}`:t('locations.no_scenes'),'hint'));
      for(const entry of group.flatMap(r=>r.entries))texts.append(node('li',()=>`${aspectLabel(entry.aspect,getLocale())}: ${entry.text}`));
      if(texts.children.length)part.append(texts);both.append(part);
    }
    const keep=keyed(document.createElement('select'),`keep/${key}`);
    for(const [row] of sides){const o=node('option',()=>row.path);o.value=row.id;keep.append(o)}
    keep.value=keeping.get(key)??(pair.lost==='a'?pair.b:pair.a);keep.onchange=()=>keeping.set(key,keep.value);
    const actions=node('div',null,'actions');
    actions.append(field(()=>t('locations.keep_name'),keep),keyed(button(()=>t('locations.merge_do'),()=>{
      const [from,into]=keep.value===pair.a?[sides[1][0],sides[0][0]]:[sides[0][0],sides[1][0]];
      return merge(from.id,from.path,into.id,into.path);
    },true),`merge/${key}`),keyed(button(()=>t('locations.different'),()=>dismiss(pair.a,pair.b)),`different/${key}`));
    item.append(both);
    if(pair.nested.length)item.append(node('p',()=>t('locations.nested_merge',{p0:pair.nested.join(', ')}),'hint'));
    item.append(actions);items.push(item);
  }
  ui.list.replaceChildren(...(items.length?items:[node('p',()=>t('locations.duplicates_none'),'location-entries-none')]));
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

// The page's notice stands behind an open dialog, so the dialog says it too.
function tell(text,kind){notice(text,kind);if(ui.dialog.open)uiText(ui.status,'textContent',()=>diagnostic(text))}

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
    tell(msg(done));
  }catch(e){tell(diagnostic(e.message),'error');await load();return false}  // drafts survive the reload
  finally{busy=false;draw();if(reloadAfterChange){reloadAfterChange=false;void load()}}
  if(typeof subject==='function')subject=subject(data);
  // The workspace notices the moved story revision when the author returns to it (MCP-BRIDGE).
  if(subject)await offerInvalidation(story,'location',subject.ids,subject.names,dependent);
  return true;
}

async function merge(id,path,into,intoPath){
  if(!into)return;
  const nested=nestedNames(data,id,into),values={p0:path,p1:intoPath||'',p2:nested.join(', ')};
  if(!await confirmDialog(t(nested.length?'locations.merge_confirm_nested':'locations.merge_confirm',values),{accept:t('locations.merge_do')}))return;
  choosing=null;
  await change(`/${id}/merge`,'POST',{into,nested:true},'locations.merged_notice',{ids:[id,into],names:[path,intoPath||'']},
    ()=>setPlace(into,false));  // the merged place stays open
}

const split=from=>change(`/${from.id}/split`,'POST',{},'locations.split_notice',{ids:[from.id],names:[from.path]});

// LOCATION-ENTRIES: one text for all the merged cards; the texts of the merged ones stay for a later split.
const settle=(row,aspect,text,saved=null)=>change(`/${row.id}/disagreements/${aspect}/settle`,'POST',{text},'locations.settle.done',
  {ids:[row.id],names:[row.path]},saved);

// The author says a suggested pair is two places: it is not suggested again.
const dismiss=(a,b)=>change('/dismiss','POST',{a,b},'locations.dismissed');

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
    ()=>{drafts.delete(key);editing.delete(key);if(!entry)adding.delete(row.id);nextFocus=entry?'edit/'+key:'add/'+row.id});
}

// LOCATION-ENTRIES: the author decides on a contradiction, or on a conflict in the words of its own API; the same CAS change
// and offer of the dependent scenes as for an entry.
async function decide(row,found,action,{side=null,text}={},saved=null){
  const conflict=found.kind==='conflict',body={action:conflict?(side?side.pick:CONFLICT_ACTIONS[action]):action};
  if(text!==undefined)body.text=text;
  if(!conflict&&side)body.entry_id=side.id;
  await change(`/${row.id}/${conflict?'conflicts':'contradictions'}/${found.id}/resolve`,'POST',body,`locations.clash.${action}_done`,
    {ids:[row.id],names:[row.path]},saved);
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
// LOCATION-ENTRIES-S16: «Звірити обстановку (N)» is the same dialog and the same following for the `place_compare` run;
// a book has one run of the two at a time, so both buttons hide while it goes.
const SETTING_ACTIVE=new Set(['queued','running','pause_requested','cancellation_requested']);
const JOBS={
  place_setting:{texts:'locations.setting',server:'place_setting',path:'place-setting',count:waitingScenes,open:document.querySelector('#place-setting-open')},
  place_compare:{texts:'locations.compare',server:'place_compare',path:'place-compare',count:comparingScenes,open:document.querySelector('#place-compare-open')},
};
const jobs=Object.values(JOBS),jobOf=run=>JOBS[run.request?.mode]||JOBS.place_setting;
let job=JOBS.place_setting;  // what the open dialog previews and starts
const setting={section:document.querySelector('#place-setting'),
  title:document.querySelector('#place-setting-title'),intro:document.querySelector('#place-setting-intro'),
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
  for(const each of jobs){
    const count=each.count(data);
    each.open.hidden=!count||!!settingRun;  // one run at a time: the button comes back when it ends
    uiText(each.open,'textContent',()=>t(`${each.texts}.open`,{p0:count}));
  }
  setting.section.hidden=!settingRun&&jobs.every(each=>each.open.hidden);
  for(const again of page.querySelectorAll('.location-reread button'))again.disabled=busy||!!settingRun;
}
function settingCost(cost){
  if(moneyValue(cost?.total_usd)!==null)return t('locations.setting.cost_total',{p0:cost.total_usd});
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
  const loading=job.texts;say(setting.status,message||(()=>t(`${loading}.loading`)));syncSettingDialog();
  try{
    const result=await api(`/api/stories/${encodeURIComponent(storyId)}/${job.path}/preview`,json('POST',settingScene?{scene_id:settingScene}:{}));
    if(ask!==planEpoch)return;
    plan=result;
    uiText(setting.summary,'textContent',()=>settingSummary(result.scene_ids.length,result.calls));
    for(const id of result.scene_ids){
      const scene=scenes.find(item=>item.id===id);  // author text, never localized
      const item=document.createElement('li');item.textContent=scene?`${scene.position+1}. ${scene.title}`:id;setting.scenes.append(item);
    }
    if(callCount(result.calls)!==0)uiText(setting.cost,'textContent',()=>settingCost(result.cost));
    if(!message)say(setting.status,null);
  }catch(error){if(ask===planEpoch)say(setting.status,()=>diagnostic(error.message))}
  finally{if(ask===planEpoch){planLoading=false;syncSettingDialog()}}
}
async function startSetting(){
  if(!plan||setting.submit.disabled)return;
  starting=true;say(setting.status,null);syncSettingDialog();
  try{
    const created=await api('/api/runs',json('POST',{request_id:crypto.randomUUID(),request:settingRunRequest(storyId,plan,settingScene,job.server)}));
    followSetting(created);  // first: the button hides, so closing the dialog moves focus to the run's status line
    setting.dialog.close();
    notice(t(`${job.texts}.started`));
  }catch(error){
    if(error.status===409&&diagnostic(error.message)===t(`${job.server}.server.plan_changed`)){
      // The plan changed after the preview: read it again; the author starts after checking it.
      starting=false;await loadSettingPreview(()=>t('locations.setting.stale'));return;
    }
    say(setting.status,()=>diagnostic(error.message));
  }finally{starting=false;syncSettingDialog()}
}
function showSettingRun(){
  const active=!!settingRun&&SETTING_ACTIVE.has(settingRun.state);
  setting.run.hidden=!active;
  say(setting.run,active?()=>t(`${jobOf(settingRun).texts}.running`):null);
  syncSetting();
}
async function settingEnded(run){
  const {texts}=jobOf(run);
  settingRun=null;showSettingRun();
  if(run.state==='completed')notice(t(`${texts}.done`));
  else if(run.state==='cancelled')notice(t('locations.setting.cancelled'));
  else notice(t(`${texts}.failed`,{p0:run.error?diagnostic(run.error):t('locations.setting.no_reason')}),'error');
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
  const latest=(runs||[]).filter(item=>JOBS[item.request?.mode]&&SETTING_ACTIVE.has(item.state))
    .sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)))[0];
  if(latest)followSetting(latest);
}
function openSetting(sceneId,opener,each=JOBS.place_setting){
  if(setting.dialog.open)return;
  job=each;settingScene=sceneId;settingOpener=opener;
  uiText(setting.title,'textContent',()=>t(`${each.texts}.title`));uiText(setting.intro,'textContent',()=>t(`${each.texts}.intro`));
  say(setting.status,null);setting.dialog.showModal();each.open.setAttribute('aria-expanded',String(!sceneId));
  void loadSettingPreview();
}
if(page&&setting.section&&setting.dialog){
  for(const each of jobs)each.open.addEventListener('click',()=>openSetting(null,each.open,each));
  setting.submit.addEventListener('click',()=>void startSetting());
  setting.cancel.addEventListener('click',()=>setting.dialog.close());
  setting.dialog.addEventListener('close',()=>{planEpoch++;plan=null;planLoading=false;clearSettingPreview();syncSettingDialog();
    job.open.setAttribute('aria-expanded','false');
    // The button of one scene is gone after a redraw: the focus then goes where the whole-book one would.
    (settingRun?setting.run:settingOpener?.isConnected?settingOpener:job.open).focus();settingScene=settingOpener=null});
  findSettingRun().catch(error=>notice(diagnostic(error.message),'error'));
}

if(page){
  ui.find.oninput=ui.waiting.onchange=ui.outside.onchange=()=>drawTree();
  ui.open.onclick=()=>{uiText(ui.status,'textContent',()=>'');ui.dialog.showModal()};
  ui.close.onclick=()=>ui.dialog.close();
  globalThis.addEventListener('popstate',()=>{place=new URLSearchParams(location.search).get('place');if(data)draw()});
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
