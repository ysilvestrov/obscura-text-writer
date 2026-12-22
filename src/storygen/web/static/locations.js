// MEMORY-LOCATIONS-S07: rows of the «Locations» panel from GET /api/stories/{id}/locations (pure).
// Nested cards follow their parent; a merged card is shown under its final target and can only be split back.
// Parents and targets are followed through merges, so a chain А→Б→В or a parent merged into its own child keeps the tree.
import catalogs from './i18n.json' with {type:'json'};
const label=scene=>`${scene.position+1}. ${scene.title}`;
// LOCATION-ENTRIES: the closed list of aspects in the server's order (location_entries.ASPECTS); labels are the catalog's
// `locations.aspect.<aspect>`, word for word ASPECT_LABELS.
export const ASPECTS=['layout','floor','walls','ceiling','windows','doors','furniture','appliances','lighting','finish','smell_sound','general'];
export const aspectLabel=(aspect,language)=>(catalogs[language]||catalogs.uk)['locations.aspect.'+aspect]??aspect;

export function locationRows(data){
  const cards=data?.locations||[],byId=new Map(cards.map(c=>[c.id,c])),rows=[],seen=new Set();
  const canonical=id=>{const chain=new Set();while(id&&byId.get(id)?.merged_into&&!chain.has(id)){chain.add(id);id=byId.get(id).merged_into}return id};
  // Where a card hangs: a merged card under its final target, an unmerged one under its parent's final target.
  const home=card=>{
    const place=card.merged_into?canonical(card.id):card.parent_id?canonical(card.parent_id):null;
    return place&&place!==card.id&&byId.has(place)?place:null;
  };
  const under=id=>[
    ...cards.filter(c=>!c.merged_into&&home(c)===id),
    ...cards.filter(c=>c.merged_into&&home(c)===id),
  ];
  const visit=(card,depth)=>{
    if(seen.has(card.id))return;seen.add(card.id);
    const merged=!!card.merged_into;
    rows.push({id:card.id,path:card.path,depth,merged,targetPath:card.target_path||null,
      entries:card.entries||[],conflicts:card.conflicts||[],disagreements:card.disagreements||[],
      scenes:(card.scenes||[]).map(label).join(', '),
      nestedScenes:(card.nested_scenes||[]).map(s=>`${label(s)} (${s.path})`).join(', '),
      // R-51: places a model gave a scene can be removed here; a plan's place is changed in the plan.
      modelScenes:merged?[]:(card.scenes||[]).filter(s=>s.source==='model').map(s=>({id:s.id,label:label(s)})),
      canMerge:!merged,canSplit:merged,editable:!merged});
    for(const child of under(card.id))visit(child,depth+1);
  };
  for(const card of cards)if(!card.merged_into&&!home(card))visit(card,0);
  for(const card of cards)visit(card,0);  // anything a broken chain left out
  return rows;
}

export function mergeTargets(data,id){
  // In panel order: unmerged cards only (a merged card is split first), never the card itself.
  return locationRows(data).filter(r=>!r.merged&&r.id!==id).map(r=>({id:r.id,path:r.path}));
}

export function suggestionRows(data){
  return (data?.suggestions||[]).map(s=>({a:s.a,b:s.b,aPath:s.a_path,bPath:s.b_path}));
}

// MEMORY-LOCATIONS-S11: phrases a card can be glued into (candidates whose cards include it; 3–200 characters, the
// server's bounds) and the glues of the story.
export function glueOptions(data,id){
  return (data?.glue_candidates||[]).filter(c=>(c.card_ids||[]).includes(id)&&c.phrase.length>=3&&c.phrase.length<=200)
    .map(c=>({key:c.key,phrase:c.phrase,cardIds:c.card_ids,scenes:(c.scene_ids||[]).length}));
}

export function glueRows(data){
  return (data?.glues||[]).map(g=>({key:g.key,phrase:g.phrase}));
}

// MEMORY-LOCATIONS-S12: typed entries not saved yet keep the author on the page («beforeunload»).
export function hasDrafts(drafts){return !!drafts&&drafts.size>0}

// The «Story locations →» link of a scene's memory tab: the page returns to the same scene and material.
export function memoryLinkHref(storyId,sceneId,mode){
  const base=`/stories/${encodeURIComponent(storyId)}/locations`;
  return sceneId&&mode?base+'?'+new URLSearchParams({scene:sceneId,material:mode}):base;
}

// The line breaks of Python's str.splitlines(), which the server refuses in an entry.
const LINE_BREAK=/\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]/;
// LOCATION-ENTRIES: the values of an entry form — a new entry (entry null) or the saved entry it edits. An entry is one
// line; a description migrated into a `general` entry may still hold line breaks, which the one-line field would drop
// and so glue the words: each break, with the spaces around it, becomes one space. The page saves that form only after
// the author changes something (see the panel), so an untouched entry is never rewritten.
const oneLine=text=>LINE_BREAK.test(text)?text.split(LINE_BREAK).map(line=>line.trim()).filter(Boolean).join(' '):text;
export function entryDraft(cardId,entry){
  return entry?{card:cardId,entry:entry.id,aspect:entry.aspect,text:oneLine(entry.text),
    availability:entry.availability,scene:entry.available_from_scene_id||''}
    :{card:cardId,entry:null,aspect:'general',text:'',availability:'timeless',scene:''};
}
export const sameValues=(a,b)=>a.aspect===b.aspect&&a.text===b.text&&a.availability===b.availability
  &&(a.availability!=='from_scene'||a.scene===b.scene);

// «Accept both»: the existing text, also of an entry on another card of the merge group, and the new one, to edit.
export function bothText(data,conflict){
  const entry=(data?.locations||[]).flatMap(card=>card.entries||[]).find(e=>e.id===conflict.entry_id);
  return [entry?.text,conflict.text].filter(Boolean).join('; ');
}

// Typed entries still worth keeping after a change: a new entry with text on an unmerged card that exists (a merge or
// glue can take the card away), or an edit of an entry that still exists and differs from what the server holds; a
// stale draft would keep the page asking before leaving.
export function liveDrafts(drafts,data){
  if(!data?.locations)return new Map(drafts);
  const cards=new Map(data.locations.map(card=>[card.id,card]));
  return new Map([...drafts].filter(([,draft])=>{
    const card=cards.get(draft.card);if(!card)return false;
    if(draft.conflict){  // the text of «accept both», while the conflict still offers it
      const found=(card.conflicts||[]).find(c=>c.id===draft.conflict&&(c.actions||[]).includes('both'));
      return !!found&&draft.text!==bothText(data,found);
    }
    if(!draft.entry)return !card.merged_into&&draft.text!=='';
    const entry=(card.entries||[]).find(e=>e.id===draft.entry);
    return !!entry&&!sameValues(draft,entryDraft(card.id,entry));
  }));
}

// The entries of a card grouped by aspect in ASPECTS order; empty groups are left out.
export function entryGroups(row,language){
  const entries=row?.entries||[];
  return ASPECTS.map(aspect=>({aspect,label:aspectLabel(aspect,language),entries:entries.filter(e=>e.aspect===aspect)}))
    .filter(group=>group.entries.length);
}

// The body an entry form sends (the page adds expected_revision); the scene goes only with «from a scene».
export function entryBody(form){
  const body={aspect:form.aspect.value,text:form.text.value,availability:form.availability.value};
  if(body.availability==='from_scene')body.available_from_scene_id=form.scene.value;
  return body;
}

// Where an entry is available from: the beginning, an active scene of the story (label from the story's scene list),
// or a scene in the trash (the entry stays on the page, marked, and never silently disappears).
export function entryAnchor(entry,scenes){
  if(entry.availability!=='from_scene')return {kind:'timeless',label:''};
  if(entry.anchor_trashed)return {kind:'trashed',label:''};
  const scene=(scenes||[]).find(s=>s.id===entry.available_from_scene_id);
  return {kind:'from_scene',label:scene?label(scene):''};
}

// Open conflicts of a card: the existing entry (text and where it starts) next to the new text, its quote and the scene
// it was found in (title and link to its prose; none for a conflict from a file or a scene that is gone). The actions
// are the server's `actions` as given (design §6): the page never works out which of them the server would refuse.
export function conflictRows(row,language,scenes=[],storyId=''){
  const entries=new Map((row?.entries||[]).map(e=>[e.id,e]));
  return (row?.conflicts||[]).map(c=>{
    const entry=entries.get(c.entry_id),sceneId=c.scene_id||null,title=sceneId?(c.scene_title||''):'';
    // A scene the server no longer names (deleted or in the trash) gets no link and cannot give the new text.
    return {id:c.id,label:aspectLabel(c.aspect,language),existing:entry?.text??'',anchor:entry?entryAnchor(entry,scenes):null,
      text:c.text,quote:c.quote||'',sceneTitle:title,
      sceneHref:title?`/stories/${encodeURIComponent(storyId)}?${new URLSearchParams({scene:sceneId,material:'prose'})}`:'',
      waiting:c.waiting_scene_ids||[],actions:c.actions||[],sceneGone:!!sceneId&&!title};
  });
}

// Single aspects whose texts differ across the cards merged into this target.
export function disagreementLabels(row,language){return (row?.disagreements||[]).map(aspect=>aspectLabel(aspect,language))}

// LOCATION-ENTRIES (design §4.1): «Записати обстановку сцен (N)» — N, the scenes waiting for their setting, is the
// server's count; the request of the run carries the fingerprint of the preview the author saw.
export const waitingScenes=data=>data?.waiting_scenes||0;
export const settingRunRequest=(storyId,plan,sceneId=null)=>({story_id:storyId,mode:'place_setting',...(sceneId?{scene_id:sceneId}:{}),
  setting_plan_fingerprint:plan.plan_fingerprint});

// The scenes of a card to read again, each once and in book order: those the server names on its entries and conflicts.
export function rereadScenes(row,scenes){
  const waiting=new Set([...(row?.entries||[]),...(row?.conflicts||[])].flatMap(item=>item.waiting_scene_ids||[]));
  return (scenes||[]).filter(scene=>waiting.has(scene.id)).map(scene=>({id:scene.id,label:label(scene)}));
}
// The names of the waiting scenes of one entry or conflict.
export const waitingLabels=(ids,scenes)=>(scenes||[]).filter(scene=>(ids||[]).includes(scene.id)).map(label);
