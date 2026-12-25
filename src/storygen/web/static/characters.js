import {confirmDialog} from './dialogs.js';
import {live,t,msg,labelEntries,getLocale,uiText,uiAttr,uiHTML,diagnostic} from './i18n.js';
import {api,json,notice} from './api.js';
import {returnLink} from './workspace-links.js';
import {CharacterBuffer,cardMatches,findTarget,outsideCards,namesakes,fieldValue} from './characters-state.js';
import {offerInvalidation} from './link-invalidation.js';
import {installCharacterExtract} from './character-extract.js';
import {installUnmarkedHint} from './characters-unmarked.js';

const host=document.querySelector('#characters-page');
if(host){
  const buffer=new CharacterBuffer(),panel=document.querySelector('#characters-editor');
  const storyId=host.dataset.storyId,initialScene=new URLSearchParams(location.search).get('scene');
  document.querySelector('#characters-return').href=returnLink(storyId,location.search);
  const help=document.createElement('p');uiText(help,"textContent",()=>(t("m_e80514b7871e")));panel.append(help);
  const unmarked=installUnmarkedHint({storyId,onRefresh:refreshSnapshot});panel.append(unmarked.top);
  const form=document.createElement('form'),list=document.createElement('div'),status=document.createElement('p');status.setAttribute('role','status');status.id='characters-status';status.tabIndex=-1;
  const tools=document.createElement('div');tools.className='actions characters-tools';
  const button=(text,fn,look='secondary')=>{const b=document.createElement('button');b.type='button';b.className=look;uiText(b,"textContent",()=>(text));b.onclick=fn;return b};
  const save=document.createElement('button');save.type='submit';save.id='characters-save';uiText(save,"textContent",()=>(t("m_62a3e0c3c375")));
  const add=button(live(()=>(t("m_02e19be588cb"))),()=>{find.value='';buffer.cards.push({id:null,schema_version:2,name:'',entries:[]});changed();render();jumpTo(buffer.cards.length-1)});
  const reload=button(live(()=>(t("m_ca97d079f3b6"))),()=>load(true));add.id='characters-add';
  // CHARACTER-TIME-S04 (#75): one field filters the cards by name or other name and jumps to a card; cards are only hidden.
  const find=document.createElement('input');find.type='search';find.id='characters-find';find.setAttribute('list','characters-find-names');find.autocomplete='off';
  uiAttr(find,'placeholder',()=>t('characters.find_label'));uiAttr(find,'aria-label',()=>t('characters.find_label'));
  const findNames=document.createElement('datalist');findNames.id='characters-find-names';
  const findCount=document.createElement('span');findCount.id='characters-find-count';findCount.setAttribute('role','status');
  // CHARACTER-TIME-S05: inherited cards outside the plan are hidden until this is checked; the choice lives as long as the page.
  const outsideLabel=document.createElement('label'),outsideBox=document.createElement('input'),outsideText=document.createElement('span');
  outsideLabel.className='characters-outside';outsideLabel.hidden=true;outsideBox.type='checkbox';outsideBox.id='characters-outside';outsideLabel.append(outsideBox,outsideText);
  const view=document.createElement('div');view.className='characters-view';view.append(outsideLabel,findCount,find,findNames);
  const warning=document.createElement('div');warning.id='characters-warning';warning.setAttribute('role','status');
  tools.append(save,add,reload,status,view);form.noValidate=true;form.append(tools,warning,list);panel.append(form);
  const source=document.createElement('details'),sourceTitle=document.createElement('summary'),sourceText=document.createElement('pre');uiText(sourceTitle,"textContent",()=>(t("m_f617494aaf91")));sourceText.className='character-preview';source.append(sourceTitle,sourceText);panel.append(source);
  const previewLabel=document.createElement('label');uiText(previewLabel,"textContent",()=>(t("m_8f752c2d0363")));
  const previewScene=document.createElement('select');previewLabel.append(previewScene);
  const preview=button(live(()=>(t("m_9476f44d3175"))),showPreview),previewInfo=document.createElement('p'),previewText=document.createElement('pre');preview.id='characters-preview';previewText.id='characters-preview-text';previewText.className='character-preview';previewInfo.setAttribute('role','status');panel.append(previewLabel,preview,previewInfo,unmarked.near,previewText);
  let metadata=null,previewBusy=false,refreshing=false;
  const url=()=>`/api/stories/${storyId}/characters`;
  function update(){
    const locked=buffer.saving||refreshing;
    save.disabled=locked||!buffer.dirty||buffer.revision===null;add.disabled=locked||buffer.revision===null;
    reload.disabled=locked;preview.disabled=locked||previewBusy||!previewScene.value||buffer.revision===null;
    list.querySelectorAll('fieldset').forEach(field=>field.disabled=locked);
    unmarked.sync(locked||previewBusy,buffer.dirty);
    extract?.syncAccept();
  }
  const cardGroups=()=>[...list.querySelectorAll(':scope > fieldset')];
  function applyFilter(){
    const groups=cardGroups(),query=find.value.trim(),same=namesakes(buffer.cards);let shown=0;
    const outside=outsideCards(buffer.cards,metadata?.cards||[],metadata?.outside_plan||[]);
    groups.forEach((group,index)=>{
      const card=buffer.cards[index],wanted=!card||(query?cardMatches(card,query):outsideBox.checked||!outside.has(card));
      const visible=wanted||group.contains(document.activeElement);group.hidden=!visible;if(visible)shown++;
      const id=group.querySelector('.character-id');if(id)id.hidden=!same.has(card);
    });
    outsideLabel.hidden=!outside.size;uiText(outsideText,"textContent",()=>t('characters.outside_show',{p0:outside.size}));
    findNames.replaceChildren(...buffer.cards.filter(card=>card.name?.trim()).map(card=>{const option=document.createElement('option');option.value=card.name;return option}));
    if(!query)uiText(findCount,"textContent",()=>(''));
    else if(shown)uiText(findCount,"textContent",()=>(t("characters.find_count",{p0:shown,p1:groups.length})));
    else uiText(findCount,"textContent",()=>(t("characters.find_none")));
  }
  outsideBox.onchange=applyFilter;
  function jumpTo(index){
    const group=cardGroups()[index];if(!group)return;
    group.scrollIntoView({block:'start'});group.querySelector('input')?.focus({preventScroll:true});
  }
  function validate(){
    // A required field inside a hidden card cannot show its message: clear the filter first.
    const buried=()=>cardGroups().some(group=>group.hidden&&group.querySelector(':invalid'));
    if(buried()){find.value='';applyFilter()}
    if(buried()){outsideBox.checked=true;applyFilter()}
    return form.reportValidity();
  }
  // The last loaded or saved warnings stay while the author edits. The names of the unmarked cards lead to the cards.
  function showCard(id){
    const index=buffer.cards.findIndex(card=>card.id===id);if(index<0)return;
    find.value='';applyFilter();
    if(cardGroups()[index].hidden){outsideBox.checked=true;applyFilter()}
    jumpTo(index);
  }
  function unmarkedLine(ids){
    // Mirrors projection.unmarked_warning: at most ten names of at most 100 characters, then «(+N)».
    const line=document.createElement('p'),part=index=>{const text=document.createElement('span');uiText(text,"textContent",()=>t('characters.unmarked').split('{p0}')[index]);return text};
    const names=ids.slice(0,10).flatMap((id,index)=>{
      const full=metadata.cards.find(card=>card.id===id).name,name=full.length>100?full.slice(0,100)+'…':full;
      const link=document.createElement(buffer.cards.some(card=>card.id===id)?'button':'span');link.textContent=name;
      if(link.type==='submit'){link.type='button';link.className='character-link';link.onclick=()=>showCard(id)}
      return index?[', ',link]:[link];
    });
    line.append(part(0),...names,ids.length>10?` (+${ids.length-10})`:'',part(1));return line;
  }
  function renderWarnings(){
    const unmarked=metadata?.unmarked||[],warnings=metadata?.warnings||[];
    // The server puts the warning about unmarked cards first.
    const lines=warnings.map((text,index)=>{if(!index&&unmarked.length)return unmarkedLine(unmarked);const line=document.createElement('p');uiText(line,"textContent",()=>diagnostic(text));return line});
    warning.replaceChildren(...lines);warning.className=lines.length?'characters-warning':'';
  }
  find.oninput=event=>{applyFilter();if(find.value.trim()&&(event.inputType==='insertReplacementText'||event.inputType===undefined))jumpTo(findTarget(buffer.cards,find.value))};
  find.onkeydown=event=>{if(event.key!=='Enter')return;event.preventDefault();if(find.value.trim())jumpTo(findTarget(buffer.cards,find.value))};
  list.addEventListener('focusout',()=>setTimeout(applyFilter,0));
  function changed(){buffer.changed();applyFilter();uiText(status,"textContent",()=>(t("m_525315c068da")));uiText(previewInfo,"textContent",()=>(t("m_e2ea033c762a")));uiText(previewText,"textContent",()=>(''));update()}
  function field(label,value,oninput,tag='input'){
    const wrapper=document.createElement('label');uiText(wrapper,"textContent",()=>(label));
    const input=document.createElement(tag);input.value=value||'';input.required=true;
    if(tag==='textarea')input.rows=12;
    input.oninput=()=>{oninput(input.value);changed()};wrapper.append(input);return wrapper;
  }
  function layerTitle({number,revealed,later,world}){
    if(world)return t('characters.layer_world');
    if(number===null)return t('characters.layer_unknown');
    if(revealed!==null)return t(later?'characters.layer_future':'characters.layer_revealed',{p0:number,p1:revealed});
    return t(later?'characters.layer_later':'characters.layer_start',{p0:number});
  }
  // SERIES-S22: the fields of the inherited part — which of them an own entry replaces, as of the last load or save.
  function inheritedBlocks(card,cardIndex,entry){
    const blocks=metadata.layers?.[card.id]?.[entry.id]||[{text:entry.text}];
    return blocks.filter(block=>block.text.trim()).map(block=>{
      const line=document.createElement('div'),labelled=Boolean(block.label);line.className=labelled?'character-inherited':'character-inherited is-free';
      const body=document.createElement(block.replaced?'s':'span');body.className='character-value';
      const text=block.text.replace(/^\n+|\n+$/g,'');body.textContent=labelled?fieldValue(text)||text:text;
      if(labelled){const name=document.createElement('span');name.className='character-label';name.textContent=block.label;line.append(name)}
      const action=document.createElement('div');action.className='character-action';line.append(body);
      const note=block.replaced?()=>t('characters.replaced'):block.replaced_from?()=>t('characters.replaced_from',{p0:block.replaced_from}):null;
      if(note){const mark=document.createElement('small');mark.className='character-badge';uiText(mark,"textContent",note);action.append(mark)}
      if(block.replaceable){
        const replace=button(live(()=>t('characters.replace')),()=>replaceField(card,cardIndex,block),'quiet');
        uiAttr(replace,'aria-label',()=>t('characters.replace_field',{p0:block.label}));action.append(replace);
      }
      if(action.childNodes.length)line.append(action);
      return line;
    });
  }
  // Where the line «label: …» of a text ends, whatever its list or bold marks; -1 without one.
  function fieldEnd(text,label){
    let end=-1;
    for(const line of text.split('\n')){
      end+=line.length+1;
      if(line.replace(/[*_`]/g,'').replace(/^[\s•+>#\-—–]+/,'').toLocaleLowerCase().startsWith(`${label.toLocaleLowerCase()}:`))return end;
    }
    return -1;
  }
  function replaceField(card,cardIndex,{label,text}){
    let index=card.entries.findIndex(entry=>!entry.inherited&&fieldEnd(entry.text,label)>=0);
    const added=index<0;
    if(added){
      index=card.entries.push({id:null,text:`${label}: ${fieldValue(text)}`,availability:'unclassified',available_from_scene_id:null,origin:'author',sources:[]})-1;
      changed();render();
    }
    const input=cardGroups()[cardIndex].querySelectorAll('.character-entry')[index].querySelector('textarea'),end=added?input.value.length:fieldEnd(input.value,label);
    input.focus();input.setSelectionRange(end,end);
  }
  // SERIES-S22: the records of the earlier books about the hero; shown only, never a part of the card.
  function sinceRecords(records){
    const details=document.createElement('details'),summary=document.createElement('summary'),items=document.createElement('ul');details.className='character-since';
    const title=document.createElement('span'),count=document.createElement('small');count.className='character-badge';count.textContent=records.length;
    uiText(title,"textContent",()=>t('characters.since'));summary.append(title,' ',count);
    for(const {text,mark} of records){const item=document.createElement('li');const when=document.createElement('span'),what=document.createElement('span');when.className='character-when';what.textContent=text;
      uiText(when,"textContent",()=>(mark[getLocale()]||mark.uk).replace(/^\[|\]$/g,''));item.append(when,' ',what);items.append(item)}
    details.append(summary,items);return details;
  }
  function render(){
    list.replaceChildren();
    if(!buffer.cards.length){const p=document.createElement('p');uiText(p,"textContent",()=>(t("m_4827b478b0a5")));list.append(p)}
    buffer.cards.forEach((card,cardIndex)=>{
      const group=document.createElement('fieldset'),legend=document.createElement('legend'),title=document.createElement('span');uiText(title,"textContent",()=>(card.name||t("m_8e41ae9d25b5")));legend.append(title);
      if(metadata?.outside_plan?.includes(card.id)){const badge=document.createElement('small');badge.className='character-badge';uiText(badge,"textContent",()=>t('characters.outside_badge'));legend.append(' ',badge)}
      const remove=button(live(()=>(t("m_1c58214eee32"))),()=>{buffer.cards.splice(cardIndex,1);changed();render()},'quiet character-remove');group.append(legend,remove);
      group.append(field(msg("m_889b99ca3698"),card.name,value=>{card.name=value;uiText(title,"textContent",()=>(value||t("m_8e41ae9d25b5")))}));
      if(card.id){const id=document.createElement('small');id.className='character-id';id.hidden=true;uiText(id,"textContent",()=>(t("m_acfcb2b6cf7c")+card.id));group.append(id)}
      card.entries.forEach((entry,index)=>{
        const row=document.createElement('div');row.className='character-entry';
        if(entry.inherited){
          const layer=document.createElement('p');layer.className='character-layer';uiText(layer,"textContent",()=>layerTitle(entry.inherited));row.append(layer);
          if(entry.inherited.world||entry.inherited.revealed===null){const hint=document.createElement('p');hint.className='character-layer-hint';uiText(hint,"textContent",()=>t('characters.layer_hint'));row.append(hint)}
          // SERIES-S21: the inherited part is edited only in a book without a start snapshot.
          if(metadata?.layers_locked){
            row.append(...inheritedBlocks(card,cardIndex,entry));group.append(row);return;
          }
        }
        const side=document.createElement('div'),paragraphs=()=>entry.text.split(/\n\s*\n/).filter(s=>s.trim()).length;side.className='character-side';
        row.append(field(msg("m_4c3c54c0c1d0"),entry.text,value=>{entry.text=value;split.hidden=paragraphs()<2},'textarea'));
        const availability=document.createElement('label');uiText(availability,"textContent",()=>(t("m_954be4c83b36")));const mode=document.createElement('select');
        for(const [value,text]of labelEntries({get unclassified(){return t("m_311580500a99")},get timeless(){return t("m_ecd363f9ec0c")},get from_scene(){return t("m_6a2b794f389a")}})){const opt=document.createElement('option');opt.value=value;uiText(opt,"textContent",()=>(text));mode.append(opt)}
        mode.value=entry.availability;availability.append(mode);side.append(availability);
        const sceneLabel=document.createElement('label');uiText(sceneLabel,"textContent",()=>(t("m_45d0c9504e2b")));const sceneSelect=document.createElement('select');
        const empty=document.createElement('option');empty.value='';uiText(empty,"textContent",()=>(t("m_f0f1417db6de")));sceneSelect.append(empty);
        for(const scene of metadata?.scenes||[]){const opt=document.createElement('option');opt.value=scene.id;uiText(opt,"textContent",()=>(`${scene.position+1}. ${scene.title}`));sceneSelect.append(opt)}
        sceneSelect.value=entry.available_from_scene_id||'';sceneLabel.append(sceneSelect);side.append(sceneLabel);
        const scopeVisibility=()=>{sceneLabel.hidden=mode.value!=='from_scene';sceneSelect.disabled=sceneLabel.hidden;sceneSelect.required=!sceneLabel.hidden};scopeVisibility();
        mode.onchange=()=>{entry.availability=mode.value;entry.available_from_scene_id=mode.value==='from_scene'?(sceneSelect.value||null):null;scopeVisibility();changed()};
        sceneSelect.onchange=()=>{entry.available_from_scene_id=sceneSelect.value||null;changed()};
        const originLabel=document.createElement('label');uiText(originLabel,"textContent",()=>(t("m_ad3ce05697e9")));const origin=document.createElement('select');
        for(const [value,text]of labelEntries({get author(){return t("m_7ac9375dd3a8")},get imported(){return t("m_444226b67869")},get model(){return t("characters.origin_model")}})){const opt=document.createElement('option');opt.value=value;uiText(opt,"textContent",()=>(text));opt.disabled=value==='imported'&&!entry.sources?.length||value==='model'&&entry.origin!=='model';origin.append(opt)}
        origin.value=entry.origin;origin.onchange=()=>{entry.origin=origin.value;changed()};originLabel.append(origin);side.append(originLabel);
        const evidence=document.createElement('small');uiText(evidence,"textContent",()=>(entry.sources?.length?t("m_5ad645c41ab8",{p0:(entry.sources.length)}):t("m_d79944f68a86")));side.append(evidence);
        const actions=document.createElement('div');actions.className='actions';
        const split=button(live(()=>(t("m_71b6d4a1ed6a"))),()=>{const parts=entry.text.split(/\n\s*\n/).map(s=>s.trim()).filter(Boolean);if(parts.length<2)return;card.entries.splice(index,1,...parts.map((text,i)=>({...structuredClone(entry),id:i===0?entry.id:null,text})));changed();render()});
        split.hidden=paragraphs()<2;
        actions.append(split,button(live(()=>(t("m_17a658079b91"))),()=>{card.entries.splice(index,1);changed();render()},'quiet'));side.append(actions);row.append(side);group.append(row);
      });
      const since=metadata?.since?.[card.id],own=group.querySelector('.character-entry:has(textarea)');
      if(since){const records=sinceRecords(since);if(own)own.before(records);else group.append(records)}
      const actions=document.createElement('div');actions.className='actions';
      actions.append(button(live(()=>(t("m_7102b4a4f32a"))),()=>{card.entries.push({id:null,text:'',availability:'unclassified',available_from_scene_id:null,origin:'author',sources:[]});changed();render()}));group.append(actions);list.append(group);
    });renderWarnings();update();applyFilter();
  }
  async function load(force=false){
    if(buffer.saving)return;
    if(buffer.dirty&&!force)return;
    const before=buffer.epoch;
    if(buffer.dirty&&force&&!await confirmDialog(t("m_283c542f3d8f")))return;
    // UI-APP-DIALOGS-S02: the cards changed behind the question; only a forced reload asks one.
    const refused=buffer.saving?'m_cbac60d6d919':buffer.epoch!==before?'action.material_changed':null;
    if(refused){notice(msg(refused),'warning');return}
    const epoch=buffer.epoch,token=buffer.beginLoad();
    try{
      const data=await api(url());
      if(force&&epoch===buffer.epoch)buffer.dirty=false;
      if(!buffer.loaded(data,token)){
        // Edited while the forced reload was reading; an answer replaced by a newer load or a save stays silent.
        if(force&&buffer.dirty&&!buffer.saving)notice(msg("m_185b792f5bf8"),'warning');
        return;
      }
      metadata=data;uiText(status,"textContent",()=>(t("m_32af7a849848")));source.hidden=!data.source;uiText(sourceText,"textContent",()=>(data.source?.text||''));
      const selected=previewScene.value;previewScene.replaceChildren();
      for(const scene of data.scenes){const opt=document.createElement('option');opt.value=scene.id;uiText(opt,"textContent",()=>(`${scene.position+1}. ${scene.title}`));previewScene.append(opt)}
      if(data.scenes.some(s=>s.id===selected))previewScene.value=selected;else if(data.scenes.some(s=>s.id===initialScene))previewScene.value=initialScene;
      render();
      await unmarked.read();
    }catch(error){uiText(status,"textContent",()=>(diagnostic(error.message)));notice(error.message,'error');update()}
  }
  // SERIES-S23: a refresh changes these very cards, so the page is locked until they are read again — after a failure too,
  // since the server may have refreshed and only its answer was lost.
  async function refreshSnapshot(run){
    const revision=buffer.revision;refreshing=true;update();
    try{
      await run();await load();
      if(buffer.revision!==revision){uiText(previewText,"textContent",()=>(''));uiText(previewInfo,"textContent",()=>(t("m_733e7d9098f5")))}
    }finally{refreshing=false;update()}
    if(document.activeElement===document.body)(unmarked.refresh.offsetParent?unmarked.refresh:status).focus();
  }
  form.onsubmit=async event=>{
    event.preventDefault();if(!validate()||buffer.saving||refreshing)return;
    const snapshot=buffer.beginSave(),previous=metadata?.cards||[];update();
    try{
      const data=await api(url(),json('PUT',{cards:snapshot.cards,expected_revision:snapshot.expected_revision}));
      if(buffer.saved(data,snapshot)){metadata=data;source.hidden=!data.source;uiText(sourceText,"textContent",()=>(data.source?.text||''));uiText(status,"textContent",()=>(t("m_962885cd6c4c")));render();void unmarked.read();notice(msg("m_e83504ed5d8a"))}
      else{uiText(status,"textContent",()=>(t("m_8542f3691e5d")));notice(status.textContent,'warning')}
      // VALID-LINKS rule (г): a removed card keeps the name it had before the save.
      const changedIds=data.changed_character_ids||[];
      const names=changedIds.map(id=>(data.cards.find(card=>card.id===id)||previous.find(card=>card.id===id))?.name||id);
      void offerInvalidation(storyId,'character',changedIds,names,data.dependent_scene_ids);

    }catch(error){buffer.failed();uiText(status,"textContent",()=>(diagnostic(error.message)));notice(error.message,'error')}
    finally{update()}
  };
  async function showPreview(){
    if(!validate())return;
    const request=buffer.previewRequest(previewScene.value);previewBusy=true;uiText(previewInfo,"textContent",()=>(t("m_f1623b0f5ef2")));update();
    try{
      const result=await api(url()+'/preview',json('POST',{cards:structuredClone(buffer.cards),scene_id:request.scene_id}));
      if(!buffer.previewCurrent(request,previewScene.value))return;
      uiText(previewText,"textContent",()=>(result.text||t("m_9eac07c93f30")));
      uiText(previewInfo,"textContent",()=>(t("m_e2b07cc2445c",{p0:(result.excluded_count)})+result.warnings.map(diagnostic).join(' ')));
    }catch(error){if(buffer.previewCurrent(request,previewScene.value)){uiText(previewInfo,"textContent",()=>(diagnostic(error.message)));notice(error.message,'error')}}
    finally{previewBusy=false;update()}
  }
  previewScene.onchange=()=>{buffer.previewToken++;uiText(previewText,"textContent",()=>(''));uiText(previewInfo,"textContent",()=>(t("m_733e7d9098f5")))};
  // CHARACTER-EXTRACT (R-51): accepting a proposal writes the cards, so it waits for unsaved edits and reloads the cards after.
  const extract=installCharacterExtract({storyId,api,json,notice,onAccepted:()=>load(true),isDirty:()=>buffer.dirty||buffer.saving||refreshing});
  globalThis.addEventListener('beforeunload',event=>{if(buffer.dirty||buffer.saving){event.preventDefault();event.returnValue=''}});
  load();
}
