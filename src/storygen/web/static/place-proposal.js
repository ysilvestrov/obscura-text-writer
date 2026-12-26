import {t,uiText,uiAttr,diagnostic} from './i18n.js';
// LOCATION-ENTRIES §5: the proposal of the search for place settings, shown in a dialog of the «Locations» page. The author
// ticks the new entries and decides on every conflict there and then; a line under each row says what the choice will do.
// The choices are pure functions; character-extract.js holds the proposal, checks it with a dry run and accepts it.

const TEXT_LIMIT=300;  // location_entries.ENTRY_TEXT_LIMIT
const ORDER=['later','from_scene','replace','both','keep','none'];  // as the list of a conflict shows them

// What the author starts from: a conflict the server selected goes to its card to be decided later, any other is left out.
export const startingChoices=setting=>new Map(setting.conflicts.map(row=>[row.id,
  {action:row.selected?'later':'none',text:[row.existing,row.text].filter(Boolean).join('; ')}]));

// The choices of a conflict: `none`, `later` and the server's `actions`. One against an entry of this very proposal that is
// not ticked can only be left out.
const locked=(row,selection)=>!!row.againstEntry&&!selection.entries.has(row.againstEntry);
export const choicesOf=(row,selection)=>ORDER.filter(action=>action==='none'||!locked(row,selection)&&(action==='later'||row.actions.includes(action)));
export function choiceOf(row,selection){
  const {action}=selection.choices.get(row.id);
  return choicesOf(row,selection).includes(action)?action:'none';
}

// The fields of the accept request the choices give. An entry the server selected and the author unticked is a refusal.
export function choiceBody(setting,selection){
  const recorded=setting.conflicts.filter(row=>choiceOf(row,selection)!=='none');
  return {conflicts:recorded.map(row=>row.id),
    resolutions:Object.fromEntries(recorded.filter(row=>choiceOf(row,selection)!=='later').map(row=>{
      const action=choiceOf(row,selection);
      return [row.id,action==='both'?{action,text:selection.choices.get(row.id).text}:{action}];
    })),
    declined:setting.entries.filter(row=>row.selected&&!selection.entries.has(row.id)).map(row=>row.id)};
}

// What the choice does, as a text key and its values. `positions` maps an active scene to its position, `label` names it.
export function entryEffect(row,selection,label){
  if(selection.entries.has(row.id))return ['effect_add',[label(row.fromScene)]];
  return [row.selected?'effect_declined':'effect_left',[]];
}
export function conflictEffect(row,selection,positions,label){
  const action=choiceOf(row,selection),at=id=>id==null?-1:positions.get(id)??Infinity;
  if(action==='none')return locked(row,selection)?['effect_locked',[row.existing]]:['effect_none',[]];
  if(action==='later')return ['effect_later',[row.existing]];
  const earlier=at(row.fromScene)<at(row.existingStart);
  if(action==='from_scene')return earlier?['effect_from_scene_earlier',[label(row.fromScene),row.text,label(row.existingStart),row.existing]]
    :['effect_from_scene',[label(row.fromScene),row.text,row.existing]];
  const start=earlier?row.fromScene:row.existingStart,from=start==null?[]:[label(start)];
  const joined=selection.choices.get(row.id).text.trim();
  if(action==='both'&&joined.length>TEXT_LIMIT)return ['effect_too_long',[joined.length,TEXT_LIMIT]];
  if(action==='both')return [start==null?'effect_both_start':'effect_both',[joined,...from]];
  if(action==='keep')return [start==null?'effect_keep_start':'effect_keep',[row.existing,...from]];
  return [start==null?'effect_replace_start':'effect_replace',[row.existing,row.text,...from]];
}

export function choiceCounts(setting,selection){
  const actions=setting.conflicts.map(row=>choiceOf(row,selection));
  return {added:setting.entries.filter(row=>selection.entries.has(row.id)).length,
    decided:actions.filter(action=>action!=='none'&&action!=='later').length,later:actions.filter(action=>action==='later').length};
}

const ui=(name,values=[])=>t('character_extract.ui.'+name,Object.fromEntries(values.map((value,n)=>['p'+n,value])));

// Draws the rows into `list`. `tools` are the page's own helpers; `changed(typing)` checks the new choice. Returns
// `refresh(refusals)`: it rewrites the choices, the lines under the rows and the summary without redrawing, so the focus
// and a typed text stay. `refusals` maps a row to what the last check said would not work.
export function drawPlaceProposal({list,summary,setting,selection,notOffered,positions,tools,changed}){
  const {element,text,checkbox,group,sourcesBlock,sceneLabel}=tools,updates=[];
  let refused=new Map();
  const aspect=row=>t('locations.aspect.'+row.aspect);
  const effectLine=(row,effect)=>{
    const line=element('p','place-proposal-effect');
    updates.push(()=>{
      const problem=refused.get(row.id),[key,values]=effect();
      line.dataset.effect=problem?'refused':key;
      uiText(line,'textContent',()=>problem?ui(problem.open?'effect_refused_open':'effect_refused',[diagnostic(problem.reason)]):ui(key,values));
    });
    return line;
  };
  if(setting.entries.length){
    const byPlace=new Map();
    for(const row of setting.entries){if(!byPlace.has(row.cardId))byPlace.set(row.cardId,[]);byPlace.get(row.cardId).push(row)}
    list.append(group('character_extract.ui.new_entries',[...byPlace.values()].map(rows=>{
      const body=element('div','character-proposal-card'),items=element('ul');
      body.append(text(rows[0].path,'character-proposal-name'));
      for(const row of rows){
        const item=element('li','character-proposal-entry'),label=element('span');item.dataset.row=row.id;
        uiText(label,'textContent',()=>ui('entry_line',[aspect(row),row.text]));
        const check=checkbox(selection.entries.has(row.id),label,on=>{if(on)selection.entries.add(row.id);else selection.entries.delete(row.id)});
        uiAttr(check.querySelector('input'),'aria-label',()=>ui('entry_item',[row.path,aspect(row),row.text]));
        item.append(check,sourcesBlock(row),effectLine(row,()=>entryEffect(row,selection,sceneLabel)));
        items.append(item);
      }
      body.append(items);return body;
    }),on=>{selection.entries=new Set(on?setting.entries.map(row=>row.id):[])},setting.entries.length));
  }
  if(setting.conflicts.length){
    const box=element('section','character-proposal-group'),title=element('h3');
    uiText(title,'textContent',()=>ui('differ',[setting.conflicts.length]));box.append(title);
    for(const row of setting.conflicts)box.append(conflictItem(row));
    list.append(box);
  }
  if(notOffered.length){
    const more=element('details','place-proposal-left'),head=element('summary'),items=element('ul');
    uiText(head,'textContent',()=>ui('not_offered',[notOffered.length]));
    for(const row of notOffered){
      const item=element('li');
      uiText(item,'textContent',()=>ui(row.reason==='part'?'not_offered_part':'not_offered_empty',[row.path,aspect(row),row.text,row.existing||'']));
      items.append(item);
    }
    more.append(head,items);list.append(more);
  }

  function conflictItem(row){
    const item=element('section','place-proposal-conflict'),name=element('p','character-proposal-name');item.dataset.row=row.id;
    uiText(name,'textContent',()=>ui('entry_place',[row.path,aspect(row)]));
    const pair=element('div','location-pair'),old=element('div','location-side'),fresh=element('div','location-side');
    const caption=(side,key)=>{const small=element('small','muted');uiText(small,'textContent',()=>ui(key));side.append(small)};
    const said=value=>{const bold=element('b');bold.textContent=value;return bold};
    caption(old,row.againstEntry?'side_proposal':'side_card');old.append(said(row.existing));
    caption(fresh,'side_new');fresh.append(said(row.text),sourcesBlock(row));pair.append(old,fresh);
    const choose=element('div','place-proposal-choose'),label=element('label'),select=element('select');
    select.id=`place-proposal-choice-${row.id}`;label.htmlFor=select.id;uiText(label,'textContent',()=>ui('choice'));
    uiAttr(select,'aria-label',()=>ui('choice_named',[row.path,aspect(row),row.text]));
    const bothLabel=element('label','location-entry-field'),bothCaption=element('span'),both=element('input');both.type='text';
    both.value=selection.choices.get(row.id).text;uiText(bothCaption,'textContent',()=>ui('both_text'));bothLabel.append(bothCaption,both);
    select.addEventListener('change',()=>{selection.choices.get(row.id).action=select.value;changed(false);if(select.value==='both')both.focus()});
    both.addEventListener('input',()=>{selection.choices.get(row.id).text=both.value;changed(true)});
    let offered='';
    updates.push(()=>{
      const actions=choicesOf(row,selection);
      if(actions.join()!==offered){
        offered=actions.join();
        select.replaceChildren(...actions.map(action=>{
          const option=element('option');option.value=action;
          uiText(option,'textContent',()=>ui('choice_'+action,action==='from_scene'?[sceneLabel(row.fromScene)]:[]));return option;
        }));
      }
      select.value=choiceOf(row,selection);select.disabled=actions.length===1;bothLabel.hidden=select.value!=='both';
    });
    choose.append(label,select);
    item.append(name,pair,choose,bothLabel,effectLine(row,()=>conflictEffect(row,selection,positions,sceneLabel)));
    return item;
  }
  const refresh=(refusals=new Map())=>{
    refused=refusals;for(const update of updates)update();
    uiText(summary,'textContent',()=>{const counts=choiceCounts(setting,selection);return ui('counts',[counts.added,counts.decided,counts.later])});
  };
  refresh();
  return refresh;
}
