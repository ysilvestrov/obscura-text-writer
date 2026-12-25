// SERIES-S23: the copies of cards made before the layers, named above the cards and by the preview, with «Оновити з
// попередньої книги». Shown only while the state of the series says so: without an answer both hints are hidden.
import {t,uiText} from './i18n.js';
import {api} from './api.js';
import {canRefresh,refreshBook} from './series-status.js';
import {shortNames} from './characters-state.js';

export function installUnmarkedHint({storyId,onRefresh}){
  const element=(tag,id)=>{const node=document.createElement(tag);node.id=id;return node};
  const top=element('section','characters-unmarked'),text=document.createElement('p'),actions=document.createElement('div');
  const refresh=document.createElement('button'),reason=element('span','characters-unmarked-reason'),link=document.createElement('a');
  const near=element('p','characters-unmarked-preview');
  top.hidden=near.hidden=true;text.setAttribute('role','status');actions.className='actions';
  refresh.type='button';refresh.className='secondary';refresh.setAttribute('aria-describedby',reason.id);reason.hidden=true;
  uiText(refresh,'textContent',()=>t('series.refresh'));uiText(reason,'textContent',()=>t('characters.old_copies_save_first'));
  link.href=`/stories/${encodeURIComponent(storyId)}/settings?section=writing`;uiText(link,'textContent',()=>t('characters.old_copies_settings'));
  actions.append(refresh,reason,link);top.append(text,actions);
  refresh.onclick=()=>onRefresh(()=>refreshBook(storyId));
  let token=0;
  function show(names,refreshable){
    top.hidden=near.hidden=!names.length;refresh.hidden=!refreshable;link.hidden=refreshable;
    uiText(text,'textContent',()=>t('characters.old_copies',{p0:names.length,p1:shortNames(names)}));
    uiText(near,'textContent',()=>t(refreshable?'characters.old_copies_preview':'characters.old_copies_preview_blocked'));
  }
  // Read after every load and save of the cards; an answer overtaken by a newer reading is dropped.
  async function read(){
    const mine=++token;
    const view=await api(`/api/stories/${storyId}`).catch(()=>null);
    if(mine!==token)return;
    const status=view?.long_prose===false?null:view?.series?.status;
    show(status?.unmarked_cards||[],Boolean(status)&&canRefresh(status));
  }
  return {top,near,refresh,read,sync:(blocked,dirty)=>{refresh.disabled=blocked||dirty;reason.hidden=!dirty}};
}
