// SERIES: the series of a book on its settings page — series (existing or new), number and «Початок», saved with the
// story revision; the snapshot state with «Оновити з попередньої книги». Long prose only.
import {t,msg,uiText} from './i18n.js';
import {api,json,notice} from './api.js';
import {appInfo} from './app-info.js';
import {statusText,refreshBook,canRefresh,lostReason} from './series-status.js';
import {confirmDialog} from './dialogs.js';
import {trialState} from './long-prose-trial.js';

const NEW='__new__';
const form=document.querySelector('#story-series-form');
const storyId=document.querySelector('.settings-page')?.dataset.storyId;
// LONG-PROSE-TRIAL-S07: without long prose the form keeps to the trial series: «Без серії» and that series only.
let trialSeries=null,currentSeries=null;
// SERIES-S15: the books of the series the form shows (`shownSeries`), the stored choice of this book in it (null is
// automatic) and the ticks. `saved` is the block of the last load.
let saved=null,shownSeries=null,books=[],stored=null,ticks=new Set(),asked=0;
const sourceBox=form?.querySelector('[data-series-sources]');

async function loadBooks(){
  const id=form.elements.series_id.value,turn=++asked;
  shownSeries=null;showSources();
  if(!id||id===NEW)return;
  const view=await api(`/api/series/${id}`);
  if(turn!==asked)return;  // another series was selected meanwhile
  books=view.books.filter(book=>book.id!==storyId);
  stored=id===currentSeries?saved.sources:null;ticks=new Set(stored||[]);
  form.elements.source_mode.value=stored?'pick':'auto';
  shownSeries=id;showSources();
}

// The earlier books, and every stored book that cannot be taken now, with the reason: that one can only be removed.
function sourceRows(number){
  const rows=books.filter(book=>!book.bible&&!book.trashed&&book.number<number).map(book=>({id:book.id,number:book.number,title:book.title}));
  for(const id of stored||[]){
    if(rows.some(row=>row.id===id))continue;
    const book=books.find(item=>item.id===id),gone=saved.status.unavailable.find(item=>item.id===id);
    rows.push({id,number:book?.number??null,title:book?.title??gone?.title??null,
      reason:!book?gone?.reason??'deleted':book.bible?'outside':book.trashed?'trashed':'later'});
  }
  return rows.sort((a,b)=>(a.number??Infinity)-(b.number??Infinity));
}

function sourceHint(){
  const none=form.elements.source_mode.value==='pick'&&!ticks.size;
  uiText(sourceBox.querySelector('[data-source-hint]'),'textContent',()=>none?t('series.from.independent'):'');
}

function sourceRow(row){
  const label=document.createElement('label'),box=document.createElement('input'),text=document.createElement('span');
  box.type='checkbox';box.value=row.id;box.checked=ticks.has(row.id);box.disabled=Boolean(row.reason)&&!box.checked;
  box.onchange=()=>{if(box.checked)ticks.add(row.id);else ticks.delete(row.id);if(row.reason)box.disabled=true;sourceHint()};
  uiText(text,'textContent',()=>row.title===null?t('series.from.unknown'):row.number===null?row.title:`${row.number}. ${row.title}`);
  label.append(box,text);
  if(row.reason){const note=document.createElement('span');note.className='series-source-lost';uiText(note,'textContent',()=>lostReason(row.reason));label.append(note)}
  return label;
}

function showSources(){
  const id=form.elements.series_id.value,number=Number(form.elements.number.value)||0;
  const ready=Boolean(id)&&id===shownSeries&&!form.elements.bible.checked,rows=ready?sourceRows(number):[];
  sourceBox.hidden=!ready||!rows.length&&!stored;
  if(sourceBox.hidden)return;
  for(const tick of ticks)if(!rows.some(row=>row.id===tick))ticks.delete(tick);  // a new tick whose book is no longer earlier
  // The automatic books are the server's answer for the saved series and number only.
  const known=id===currentSeries&&number===saved.number?books.filter(book=>saved.automatic.includes(book.id)).map(book=>book.number):[];
  uiText(sourceBox.querySelector('[data-source-auto]'),'textContent',()=>known.length
    ?t('series.from.auto_books',{p0:known.map(n=>t('series.from.book',{p0:n})).join(', ')}):t('series.from.auto'));
  sourceBox.querySelector('[data-source-list]').replaceChildren(...(form.elements.source_mode.value==='pick'?rows.map(sourceRow):[]));
  sourceHint();
}

// A hidden group sends nothing, so the stored choice stays as it is.
const sourceChoice=()=>sourceBox.hidden?{}:{sources:form.elements.source_mode.value==='pick'?[...ticks]:null};

async function load(){
  const [view,items]=await Promise.all([api(`/api/stories/${storyId}`),api('/api/series')]);
  const select=form.elements.series_id;
  select.replaceChildren();
  const none=document.createElement('option');none.value='';uiText(none,'textContent',()=>t('series.none'));select.append(none);
  for(const item of items.filter(item=>!trialSeries||item.id===trialSeries)){const option=document.createElement('option');option.value=item.id;option.textContent=item.title;select.append(option)}
  if(!trialSeries){const fresh=document.createElement('option');fresh.value=NEW;uiText(fresh,'textContent',()=>t('series.new_series'));select.append(fresh)}
  const series=view.series;currentSeries=series?.id||null;saved=series||null;
  select.value=series?series.id:'';form.elements.number.value=series?series.number:'';
  form.elements.start.value=series?.start?`${series.start.offset}, ${series.start.anchor}`:'';
  form.elements.bible.checked=Boolean(series?.bible);showBible();
  form.elements.new_title.closest('label').hidden=true;
  form.dataset.revision=view.story.revision;
  const status=form.querySelector('[data-series-status]');uiText(status,'textContent',()=>series?statusText(series.status):'');
  const refresh=form.querySelector('[data-series-refresh]');
  refresh.hidden=!series||!canRefresh(series.status);  // never for the bible
  // SERIES-S11: a prequel with a snapshot reviews the facts of later books (series-facts.js).
  form.querySelector('[data-series-facts]').hidden=!series?.status?.prequel||!['fresh','prequel_review'].includes(series.status.state);
  const link=form.querySelector('[data-series-link]');link.hidden=!series;if(series)link.href=`/series/${series.id}`;
  await loadBooks();
}

// SERIES-BIBLE: the world bible has a series but no number and no «Початок», so both fields hide.
function showBible(){
  const bible=form.elements.bible.checked;
  form.elements.number.closest('label').hidden=bible;form.elements.start.closest('label').hidden=bible;
  form.querySelector('#story-series-help').hidden=bible;
  showSources();
}

function install(){
  form.hidden=false;
  form.elements.bible.onchange=showBible;
  form.elements.series_id.onchange=()=>{
    form.elements.new_title.closest('label').hidden=form.elements.series_id.value!==NEW;
    loadBooks().catch(error=>notice(error.message,'error'));
  };
  form.elements.number.oninput=showSources;
  for(const mode of form.elements.source_mode)mode.onchange=showSources;
  form.onsubmit=async event=>{
    event.preventDefault();
    const choice=sourceChoice();
    try{
      let seriesId=form.elements.series_id.value||null;
      // Leaving the trial series keeps the book's parts but never frees its place.
      if(trialSeries&&currentSeries===trialSeries&&seriesId!==trialSeries&&!await confirmDialog(t('trial.leave_warning')))return;
      if(seriesId===NEW)seriesId=(await api('/api/series',json('POST',{title:form.elements.new_title.value}))).id;
      const bible=Boolean(seriesId)&&form.elements.bible.checked;
      const number=form.elements.number.value&&!bible?Number(form.elements.number.value):null;
      await api(`/api/stories/${storyId}/series`,json('PATCH',{series_id:seriesId,number:seriesId?number:null,bible,
        start_text:seriesId&&!bible?form.elements.start.value:null,...choice,expected_revision:Number(form.dataset.revision)}));
      notice(msg('series.saved'));
    }catch(error){notice(error.message,'error')}
    await load().catch(error=>notice(error.message,'error'));
  };
  form.querySelector('[data-series-refresh]').onclick=async()=>{if(await refreshBook(storyId))await load()};
  document.addEventListener('series-changed',()=>load().catch(error=>notice(error.message,'error')));
  load().catch(error=>notice(error.message,'error'));
}

// A book outside any series or inside the trial series gets the form; the trial book (one book) never joins a series.
async function start(){
  const [info,view]=await Promise.all([appInfo(),api(`/api/stories/${storyId}`)]);
  if(info.long_prose!==false){install();return}
  const trial=trialState(info);
  if(trial.state!=='used'||trial.kind!=='series')return;
  const own=view.story.series_id;
  if(own&&own!==trial.id)return;
  trialSeries=trial.id;install();
}
if(form&&storyId)start().catch(()=>{});
