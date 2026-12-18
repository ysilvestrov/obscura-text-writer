import {t,msg,diagnostic,labelEntries,getLocale,uiText,uiAttr,uiHTML} from './i18n.js';
import {api,json,notice} from './api.js';
import {state,refresh} from './editor.js';
import {appInfo,allowedLevels,limited} from './app-info.js';
import {createPending,forScene,record,restorable,changedFields,settle} from './scene-form-pending.js';
const target=document.querySelector('#context-content');
// UI-002-S03: units the author changed in each form; a redraw of the same scene puts them back, another scene drops them.
const settingsPending=createPending(),ratingPending=createPending();
let drawnScene=null;
function draw(){
  // Without a selected scene (e.g. the last one was trashed) no scene form may stay actionable.
  // #516: the empty-state line stands in for the scene forms, so it shows only while no scene is selected.
  target.hidden=!!state.scene;
  if(!state.scene){forScene(settingsPending,null);forScene(ratingPending,null);drawnScene=null;document.querySelector('#scene-rating')?.remove();return}
  drawnScene={id:state.scene.id,revision:state.scene.revision};
  const old=document.querySelector('#scene-settings');old?.remove();
  const form=document.createElement('form');form.id='scene-settings';form.className='panel';
  uiHTML(form,"<h3><span data-i18n=\"m_760039854033\">Параметри сцени</span></h3><label><span data-i18n=\"m_382c87f95f48\">Назва</span><input name=\"title\" required></label><div class=\"field-head\" data-help=\"scene-target-help\"><label for=\"scene-target-words\"><span data-i18n=\"m_fd9c23636b93\">Орієнтир, слів</span></label></div><input id=\"scene-target-words\" name=\"target_words\" type=\"number\" min=\"1\" required aria-describedby=\"scene-target-help\"><div class=\"field-head\" data-help=\"scene-language-help\"><label for=\"scene-prose-language\"><span data-i18n=\"language.prose_label\">Мова прози</span></label></div><select id=\"scene-prose-language\" name=\"prose_language\" aria-describedby=\"scene-language-help\"><option value=\"story\"></option><option value=\"uk\" data-i18n=\"language.uk\">Українська</option><option value=\"en\" data-i18n=\"language.en\">Англійська</option></select><div class=\"field-head scene-flashback\" data-help=\"scene-flashback-help\"><input id=\"scene-flashback\" name=\"flashback\" type=\"checkbox\" aria-describedby=\"scene-flashback-help\"><label for=\"scene-flashback\"><span data-i18n=\"scene.flashback\">Спогад</span></label></div><div class=\"field-head\" data-help=\"scene-narrator-help\"><label for=\"scene-narrator-person\"><span data-i18n=\"scene.narrator\">Оповідач</span></label></div><select id=\"scene-narrator-person\" name=\"narrator_person\" aria-describedby=\"scene-narrator-help\"><option value=\"story\" data-i18n=\"scene.narrator_story\">Як у творі</option><option value=\"first\" data-i18n=\"scene.narrator_first\">Перша особа</option><option value=\"third_limited\" data-i18n=\"scene.narrator_third_limited\">Третя особа через героя</option><option value=\"third_omniscient\" data-i18n=\"scene.narrator_third_omniscient\">Третя особа, всезнаючий</option></select><label class=\"scene-narrator-hero\"><span data-i18n=\"scene.narrator_hero\">Герой</span><select id=\"scene-narrator-hero\" name=\"narrator_hero\"></select></label><p id=\"scene-narrator-notes\" class=\"scene-narrator-notes\" aria-live=\"polite\"></p><div class=\"field-head\" data-help=\"scene-cast-help\"><strong><span data-i18n=\"m_418e80220ec3\">Учасники сцени</span></strong></div><p id=\"scene-cast\" aria-live=\"polite\" aria-describedby=\"scene-cast-help\"></p><button><span data-i18n=\"m_4111b5e5d2dd\">Зберегти параметри</span></button>",{});
  // Field hints sit behind a "?" next to the field name, as on the rating axes; a hint shown under every field made
  // the panel twice as long. The button stays outside the <label> so it never becomes the labelled control.
  const hints={'scene-target-help':()=>t('word_target.recommendation'),'scene-language-help':()=>t('language.prose_help'),
    'scene-cast-help':()=>t("m_f778f01a5f94"),'scene-narrator-help':()=>t('scene.narrator_help')};
  for(const head of form.querySelectorAll('.field-head[data-help]')){
    const id=head.dataset.help,help=document.createElement('button'),tip=document.createElement('span');
    help.type='button';help.className='help-tip';help.textContent='?';help.setAttribute('aria-describedby',id);uiAttr(help,'aria-label',()=>t('scene.help_button'));
    tip.id=id;tip.className='help-tip-text';tip.setAttribute('role','tooltip');if(hints[id])uiText(tip,'textContent',hints[id]);
    head.append(help,tip);
  }
  for(const key of ['title','target_words'])form.elements[key].value=state.scene[key];
  const storyLanguage=state.view?.story?.language||'uk',inherit=form.elements.prose_language.options[0];
  uiText(inherit,'textContent',()=>t('language.prose_story',{p0:t('language.'+storyLanguage)}));
  form.elements.prose_language.value=state.scene.prose_language||'story';
  const cast=state.view?.scenes.find(scene=>scene.id===state.scene.id)||state.scene;
  // STORY-TIME: a «(спогад)» mark in «Початок:» makes the scene a flashback whatever the flag says.
  const flashback=form.elements.flashback,marked=!!cast.flashback_marked;
  flashback.checked=marked||!!state.scene.flashback;flashback.disabled=marked;
  uiText(form.querySelector('#scene-flashback-help'),'textContent',()=>t(marked?'scene.flashback_marked':'scene.flashback_help'));
  // SCENE-NARRATOR: a «Оповідач:» plan line wins over the field, which is then shown read-only with its value.
  const person=form.elements.narrator_person,hero=form.elements.narrator_hero,fromPlan=cast.narrator_source==='plan';
  const shownNarrator=(fromPlan?cast.narrator_effective:state.scene.narrator)||null;
  for(const [id,name] of Object.entries(state.view?.character_names||{})){const option=document.createElement('option');option.value=id;option.textContent=name;hero.append(option)}
  person.value=shownNarrator?.person||'story';hero.value=shownNarrator?.character_id||cast.character_ids[0]||hero.options[0]?.value||'';
  person.disabled=hero.disabled=fromPlan;
  const syncNarrator=()=>{form.querySelector('.scene-narrator-hero').hidden=!['first','third_limited'].includes(person.value)};
  syncNarrator();person.addEventListener('change',syncNarrator);
  uiText(form.querySelector('#scene-narrator-notes'),'textContent',()=>[fromPlan?t('scene.narrator_from_plan'):'',...(cast.narrator_problems||[]).map(text=>diagnostic(text))].filter(Boolean).join(' '));
  const narratorValue=()=>person.value==='story'?null:{person:person.value,character_id:person.value==='third_omniscient'?null:(hero.value||null)};
  const units={title:()=>form.elements.title.value,target_words:()=>form.elements.target_words.value,prose_language:()=>form.elements.prose_language.value,flashback:()=>flashback.checked,narrator:narratorValue};
  const unitOf={title:'title',target_words:'target_words',prose_language:'prose_language',flashback:'flashback',narrator_person:'narrator',narrator_hero:'narrator'};
  const put={title:value=>{form.elements.title.value=value},target_words:value=>{form.elements.target_words.value=value},prose_language:value=>{form.elements.prose_language.value=value},flashback:value=>{flashback.checked=value},
    narrator:value=>{person.value=value?.person||'story';syncNarrator();if(value?.person&&value.person!=='third_omniscient')hero.value=value.character_id||''}};
  const heroIds=[...hero.options].map(option=>option.value);
  for(const [unit,value] of restorable(settingsPending,state.scene.id,{locked:[...(marked?['flashback']:[]),...(fromPlan?['narrator']:[])],available:(unit,value)=>unit!=='narrator'||!value?.character_id||heroIds.includes(value.character_id)}))put[unit](value);
  const track=event=>{const unit=unitOf[event.target.name];if(unit)record(settingsPending,state.scene.id,unit,units[unit]())};
  form.addEventListener('input',track);form.addEventListener('change',track);
  const names=cast.character_ids.map(id=>state.view?.character_names?.[id]).filter(name=>typeof name==='string');
  const missing=cast.character_ids.length-names.length;
  uiText(form.querySelector('#scene-cast'),"textContent",()=>(cast.character_ids.length?[names.join(', '),missing?t("m_3da57d38ee30",{p0:(missing)}):''].filter(Boolean).join(' · '):t("m_c47bda0ce0de")));
  // Only the units the author changed are sent: an untouched field from an older copy of the scene must not overwrite a newer one.
  form.onsubmit=async event=>{event.preventDefault();try{if(state.dirty)throw new Error(t("m_7b803d601f5d"));const scene=state.scene;const sent=changedFields(forScene(settingsPending,scene.id));
    if(!Object.keys(sent).length){notice(msg("m_0117849a201e"));return}
    // The word target is kept as typed (an emptied field stays empty over a refresh) and becomes a number only here.
    const body={...sent,...('target_words' in sent?{target_words:Number(sent.target_words)}:{})};
    const saved=await api(`/api/scenes/${scene.id}`,json('PATCH',{story_id:state.storyId,expected_revision:scene.revision,...body}));settle(settingsPending,scene.id,sent);
    // A slow response must not switch the selection back if the author has moved to another scene meanwhile.
    if(state.scene?.id===scene.id)state.scene=saved;await refresh();notice(msg("m_3912c755e566"))}catch(e){notice(e.message,'error')}};
  for(const [offset,label]of[[-1,msg("m_fbece07fa4b9")],[1,msg("m_64e67f3cc069")]]){const b=document.createElement('button');b.type='button';b.className='secondary';uiText(b,"textContent",()=>(label));b.onclick=async()=>{try{if(state.dirty)throw new Error(t("m_7b803d601f5d"));const ids=state.view.scenes.map(s=>s.id),index=ids.indexOf(state.scene.id),next=index+offset;if(next<0||next>=ids.length)return;[ids[index],ids[next]]=[ids[next],ids[index]];await api(`/api/stories/${state.storyId}/scene-order`,json('PUT',{scene_ids:ids,expected_revision:state.view.story.revision}));await refresh();notice(msg("m_fdf76ffdf76d"))}catch(e){notice(e.message,'error')}};form.append(b)}
  target.after(form);
  drawRating(form);
}
const axes=['sexual','violence','themes'];
// BUILD-EDITION-001: until app info arrives every level is offered; the server enforces the limit either way.
let maxRating={sexual:2,violence:2,themes:2};
function drawRating(after){
  document.querySelector('#scene-rating')?.remove();
  const storyRating=state.view?.story?.content_rating||null,own=state.scene.content_rating||null;
  const shownRating=own||storyRating;
  const form=document.createElement('form');form.id='scene-rating';form.className='panel';
  const fieldset=document.createElement('fieldset'),legend=document.createElement('legend');
  uiText(legend,'textContent',()=>t('rating.scene.legend'));fieldset.append(legend);
  // Radio and its text on one row; the help button sits outside the <label> so it does not become the labelled control.
  const radio=(value,render)=>{
    const row=document.createElement('div'),label=document.createElement('label'),input=document.createElement('input'),span=document.createElement('span');
    row.className='rating-mode';input.type='radio';input.name='mode';input.value=value;uiText(span,'textContent',render);label.append(input,span);row.append(label);fieldset.append(row);return row;
  };
  const inheritRow=radio('inherit',()=>t('rating.scene.inherit'));
  const storyHelp=document.createElement('button'),storyTip=document.createElement('span');
  storyHelp.type='button';storyHelp.className='help-tip';storyHelp.textContent='i';storyHelp.setAttribute('aria-describedby','scene-rating-story');uiAttr(storyHelp,'aria-label',()=>t('rating.scene.story_help'));
  storyTip.id='scene-rating-story';storyTip.className='help-tip-text';storyTip.setAttribute('role','tooltip');
  uiText(storyTip,'textContent',()=>t('rating.scene.story',{p0:storyRating?t('rating.scene.summary',{p0:storyRating.sexual,p1:storyRating.violence,p2:storyRating.themes}):t('rating.level.unset')}));
  inheritRow.append(storyHelp,storyTip);
  radio('own',()=>t('rating.scene.own'));
  const axisWraps=[];
  for(const axis of axes){
    // The help button sits outside the <label>: a button inside it would become the labelled control instead of the select.
    const wrap=document.createElement('div'),head=document.createElement('div'),label=document.createElement('label'),select=document.createElement('select');
    const help=document.createElement('button'),tip=document.createElement('span'),tipId=`scene-rating-help-${axis}`;
    wrap.className='rating-axis';head.className='rating-axis-head';
    select.id=`scene-rating-${axis}`;select.name=axis;select.setAttribute('aria-describedby',tipId);label.htmlFor=select.id;
    uiText(label,'textContent',()=>t(`rating.axis.${axis}`));
    help.type='button';help.className='help-tip';help.textContent='?';help.setAttribute('aria-describedby',tipId);uiAttr(help,'aria-label',()=>t('rating.help.button'));
    tip.id=tipId;tip.className='help-tip-text';tip.setAttribute('role','tooltip');uiText(tip,'textContent',()=>t(`rating.help.${axis}`));
    for(const level of allowedLevels(maxRating[axis],shownRating?shownRating[axis]:null)){const option=document.createElement('option');option.value=String(level);uiText(option,'textContent',()=>t(`rating.level.${level}`));select.append(option)}
    head.append(label,help,tip);wrap.append(head,select);fieldset.append(wrap);axisWraps.push(wrap);
  }
  const hint=document.createElement('small');uiText(hint,'textContent',()=>t('rating.scene.hint'));fieldset.append(hint);
  if(limited(maxRating)){const limit=document.createElement('small');limit.className='rating-edition-hint';uiText(limit,'textContent',()=>t('rating.edition.hint',{p0:maxRating.sexual}));fieldset.append(limit)}
  const save=document.createElement('button');uiText(save,'textContent',()=>t('rating.scene.save'));
  form.append(fieldset,save);
  for(const axis of axes)form.elements[axis].value=String(shownRating?shownRating[axis]:0);
  form.elements.mode.value=own?'own':'inherit';
  // «Як у творі» hides the axis lists: the scene simply takes the story rating.
  const sync=()=>{const inherit=form.elements.mode.value==='inherit';for(const axis of axes)form.elements[axis].disabled=inherit;for(const wrap of axisWraps)wrap.hidden=inherit};
  sync();form.addEventListener('change',event=>{if(event.target.name==='mode')sync()});
  // UI-002-S03: the rating is one unit (mode and all three axes), put back in that order after a redraw.
  const ratingValue=()=>form.elements.mode.value==='inherit'?null:Object.fromEntries(axes.map(axis=>[axis,Number(form.elements[axis].value)]));
  const levelShown=(axis,level)=>[...form.elements[axis].options].some(option=>option.value===String(level));
  for(const [,value] of restorable(ratingPending,state.scene.id,{available:(unit,value)=>!value||axes.every(axis=>levelShown(axis,value[axis]))})){
    form.elements.mode.value=value?'own':'inherit';sync();if(value)for(const axis of axes)form.elements[axis].value=String(value[axis]);
  }
  form.addEventListener('change',()=>record(ratingPending,state.scene.id,'content_rating',ratingValue()));
  form.onsubmit=async event=>{
    event.preventDefault();
    try{
      if(state.dirty)throw new Error(t("m_7b803d601f5d"));
      const content_rating=ratingValue();
      const scene=state.scene;
      const saved=await api(`/api/scenes/${scene.id}/content-rating`,json('PUT',{story_id:state.storyId,content_rating,expected_revision:scene.revision}));
      settle(ratingPending,scene.id,{content_rating});
      // A slow response must not switch the selection back if the author has moved to another scene meanwhile.
      if(state.scene?.id===scene.id)state.scene=saved;
      await refresh();notice(msg('rating.scene.saved'));
    }catch(e){notice(e.message,'error')}
  };
  after.after(form);
}
document.addEventListener('scene-selected',draw);document.addEventListener('story-refreshed',draw);
// A clean buffer reloads the scene copy after story-refreshed has drawn the forms (versions.js → loadBuffer); a newer
// revision of the same scene redraws them so untouched fields show it.
document.addEventListener('editor-state-changed',()=>{if(state.scene&&drawnScene?.id===state.scene.id&&drawnScene.revision!==state.scene.revision)draw()});
// App info may arrive after the forms are drawn: only the rating panel is redrawn, with what the author already chose
// in it (UI-002-S03); the scene settings form is not rebuilt here.
appInfo().then(info=>{
  maxRating=info.max_rating;
  const settings=document.querySelector('#scene-settings');
  if(!limited(maxRating)||!state.scene||!settings||!document.querySelector('#scene-rating'))return;
  drawRating(settings);
});
