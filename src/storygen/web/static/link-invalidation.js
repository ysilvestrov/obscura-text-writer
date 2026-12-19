// VALID-LINKS rule (г): after a character card or location change the author decides whether the dependent scenes lose
// the validity of their brief and prose links. Only «Так» writes anything; saving alone changes no link.
import {t,msg,diagnostic} from './i18n.js';
import {api,json,notice} from './api.js';
import {confirmDialog} from './dialogs.js';

export async function offerInvalidation(storyId,kind,ids,names,sceneIds){
  if(!ids?.length||!sceneIds?.length)return false;
  const key=kind==='character'?'link.cards_invalidate':'link.locations_invalidate';
  const accepted=await confirmDialog(t(key,{p0:names.filter(Boolean).join(', '),p1:sceneIds.length}),
    {accept:t('link.invalidate_yes'),cancel:t('link.invalidate_no')});
  if(!accepted)return false;
  try{
    await api(`/api/stories/${storyId}/links/invalidate`,json('POST',{scene_ids:sceneIds,reason:{kind,ids}}));
    notice(msg('link.invalidated'));
    return true;
  }catch(error){notice(diagnostic(error.message),'error');return false}
}

// VALID-CARDS (import), spec 2026-12-19 §3: one dialog for the imported `locations.md` files of a batch — the union of
// their dependent scenes and changed cards; at most five paths are named, the reason carries at most 1000 card ids.
export const IMPORT_NAMED_PATHS=5,REASON_IDS=1000;
export function importSubject(files){
  const scenes=[],cards=new Map();
  for(const file of files||[])if(file.status==='imported'){
    for(const id of file.dependent_scene_ids||[])if(!scenes.includes(id))scenes.push(id);
    for(const card of file.changed_locations||[])if(!cards.has(card.id))cards.set(card.id,card.path);
  }
  const paths=[...cards.values()],names=paths.slice(0,IMPORT_NAMED_PATHS);
  if(paths.length>IMPORT_NAMED_PATHS)names.push(t('link.locations_more',{p0:paths.length-IMPORT_NAMED_PATHS}));
  return {ids:[...cards.keys()].slice(0,REASON_IDS),names,sceneIds:scenes};
}
export function offerImportInvalidation(storyId,files){
  const {ids,names,sceneIds}=importSubject(files);
  return offerInvalidation(storyId,'location',ids,names,sceneIds);
}
