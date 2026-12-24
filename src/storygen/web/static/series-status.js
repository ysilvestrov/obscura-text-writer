// SERIES: the snapshot state of a series book in words, and «Оновити з попередньої книги» with its warning.
import {t,diagnostic} from './i18n.js';
import {api,json,notice} from './api.js';
import {confirmDialog} from './dialogs.js';
import {offerInvalidation} from './link-invalidation.js';

const LOST={trashed:'series.lost.trashed',outside:'series.lost.outside',later:'series.lost.later',deleted:'series.lost.deleted'};
export const lostReason=reason=>t(LOST[reason]);
const lostBook=item=>item.title===null?lostReason(item.reason):`«${item.title}» (${lostReason(item.reason)})`;
const bookList=numbers=>numbers.length?numbers.map(n=>t('series.from.book',{p0:n})).join(', '):t('series.from.no_book');

// SERIES-S15: the snapshot was taken from other books than a refresh would take; the same books by another rule or with
// another world bible have nothing to compare in words.
function sourcesChanged(status){
  const taken=bookList(status.taken_numbers),now=bookList(status.current_numbers);
  return taken===now?t('series.status.sources_differ'):t('series.status.sources_differ_books',{p0:taken,p1:now});
}

export function statusText(status){
  if(!status)return '';
  const number=status.source_number??'';
  const changed=status.changed_cards?.length?' '+t('series.status.cards',{p0:status.changed_cards.length}):'';
  const unmarked=status.unmarked_cards?.length?'. '+t('series.status.unmarked_cards',{p0:status.unmarked_cards.length}):'';
  const prequel=status.prequel?' '+t('series.status.prequel'):'';
  return ({
    fresh:t('series.status.fresh')+(status.calendar_missing?'. '+t('series.status.calendar_missing'):'')+unmarked,
    first:t('series.status.first'),
    no_summary:t('series.status.no_summary'),
    source_finished:t('series.status.source_finished'),
    source_changed:(status.sources_differ?sourcesChanged(status):status.calendar_differs?t('series.status.calendar_differs'):t('series.status.source_changed',{p0:number}))+changed,
    sources_unavailable:t('series.status.sources_unavailable',{p0:(status.unavailable||[]).map(lostBook).join(', ')}),
    independent:t('series.status.independent'),
    prequel_review:t('series.status.prequel_review'),
    bible:status.summary?t('series.status.bible_draft'):t('series.status.bible'),
  }[status.state]||'')+prequel;
}

// A fresh snapshot can be refreshed too: its state says nothing about the places (SERIES-S13).
export const canRefresh=status=>['source_changed','source_finished','fresh'].includes(status.state);

// What the refresh will do, in words: it removes the snapshot of a book that became independent (SERIES-S16), takes the
// chosen books or, without a choice, the previous one.
function refreshWarning(series){
  if(series.status.clears)return t('series.clear_confirm');
  if(!series.sources)return t('series.refresh_confirm');
  const from=series.sources.length?series.source_numbers.map(n=>t('series.from.book',{p0:n})).join(', '):t('series.from.bible');
  return t('series.refresh_confirm_chosen',{p0:from});
}

// The refresh stales the memory of the book's first scenes, so it asks first, about the book as it is now: the revision it
// asked about is the one it sends. Returns whether the snapshot changed.
export async function refreshBook(storyId){
  try{
    const {story,series}=await api(`/api/stories/${storyId}`);
    if(!await confirmDialog(refreshWarning(series),{accept:t('series.refresh'),cancel:t('series.cancel')}))return false;
    const result=await api(`/api/stories/${storyId}/series/refresh`,json('POST',{expected_revision:story.revision,confirm:true}));
    const {cards,entries,conflicts,scenes}=result.locations,warnings=result.warnings.map(warning=>diagnostic(warning)+'.');
    // One notice for all of it: a second one would replace the first.
    const places=cards||entries||conflicts?[t('series.refreshed_locations',{p0:cards,p1:entries,p2:conflicts,p3:scenes})]:[];
    notice([t(series.status.clears?'series.cleared':'series.refreshed')+'.',...places,...warnings].join(' '),warnings.length?'error':'success');
    // The inherited part of the cards changed: the same question as after saving the cards (SERIES-S19).
    await offerInvalidation(storyId,'character',result.cards.changed_ids,result.cards.names,result.cards.dependent_scene_ids);
    return true;
  }catch(error){notice(error.message,'error');return false}
}
