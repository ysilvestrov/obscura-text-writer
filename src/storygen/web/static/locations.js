// MEMORY-LOCATIONS-S07: rows of the «Locations» panel from GET /api/stories/{id}/locations (pure).
// Nested cards follow their parent; a merged card is shown under its final target and can only be split back.
// Parents and targets are followed through merges, so a chain А→Б→В or a parent merged into its own child keeps the tree.
import catalogs from './i18n.json' with {type:'json'};
const label=scene=>`${scene.position+1}. ${scene.title}`;
// LOCATION-ENTRIES: the closed list of aspects in the server's order (location_entries.ASPECTS); labels are the catalog's
// `locations.aspect.<aspect>`, word for word ASPECT_LABELS.
export const ASPECTS=['layout','floor','walls','ceiling','windows','doors','furniture','appliances','lighting','finish','smell_sound','general'];
export const aspectLabel=(aspect,language)=>(catalogs[language]||catalogs.uk)['locations.aspect.'+aspect]??aspect;

const nameOf=path=>path.split(' / ').pop();
const sceneHref=(storyId,scene,material)=>`/stories/${encodeURIComponent(storyId)}?${new URLSearchParams({scene,material})}`;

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
    rows.push({id:card.id,path:card.path,name:nameOf(card.path),depth,parent:home(card),merged,targetPath:card.target_path||null,
      outsidePlan:!!card.outside_plan,
      // The text of a scene that names the place: its plan, or its prose for a place a model found there.
      sceneLinks:(card.scenes||[]).map(s=>({id:s.id,label:label(s),material:s.source==='model'?'prose':'plan'})),
      entries:card.entries||[],conflicts:card.conflicts||[],disagreements:card.disagreements||[],settled:card.settled||[],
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

// The unmerged card with the cards merged into it: they share one place on the page.
export const placeGroup=(rows,id)=>[...rows.filter(r=>r.id===id),...rows.filter(r=>r.merged&&r.parent===id)];

// The place the page opens for an address: the card, the target of a merged one, else the first place of the book.
export function resolvePlace(data,id){
  const rows=locationRows(data),found=rows.find(r=>r.id===id);
  const row=found?.merged?rows.find(r=>r.id===found.parent):found;
  if(row&&!row.merged)return row.id;
  const live=rows.filter(r=>!r.merged);
  return (live.find(r=>!r.outsidePlan)??live[0])?.id??null;
}

// What waits for the author on a place: open conflicts and merge disagreements of its group, and pairs where this is the
// card whose description reaches no scene (`lost`).
export function decisions(data,id,rows=locationRows(data)){
  const group=placeGroup(rows,id),conflicts=group.reduce((sum,row)=>sum+row.conflicts.length,0);
  const lost=suggestionRows(data).filter(s=>s.lost&&s[s.lost]===id).map(s=>s.lost==='a'?{id:s.b,path:s.bPath}:{id:s.a,path:s.aPath});
  const differing=group.length?group[0].disagreements.length:0;
  return {conflicts,disagreements:differing,lost,count:conflicts+differing+lost.length};
}

// The tree of places. A search looks at every place, also a hidden one; otherwise a place outside the plan is shown only
// on request or while it is open. The ancestors of a shown place are shown too, as `context` when they do not match. A
// place outside the plan stands in its own group, under its full path when its parent is not there.
export function placeTree(data,{query='',waiting=false,outside=false,current=null}={}){
  const rows=locationRows(data),live=rows.filter(r=>!r.merged),byId=new Map(live.map(r=>[r.id,r]));
  const counts=new Map(live.map(r=>[r.id,decisions(data,r.id,rows).count])),wanted=query.trim().toLowerCase();
  const says=row=>placeGroup(rows,row.id).flatMap(r=>[r.path,...r.entries.map(e=>e.text)]).join('\n').toLowerCase().includes(wanted);
  const hits=new Set(live.filter(r=>(wanted?says(r):outside||!r.outsidePlan||r.id===current)&&(!waiting||counts.get(r.id)))
    .map(r=>r.id));
  // Two merges across two places («А» into «Б / Г», «Б» into «А / В») make the cards each other's parents: the first one of
  // such a circle stands at the top, so no place leaves the tree.
  const above=new Map(live.map(r=>[r.id,byId.has(r.parent)?r.parent:null]));
  for(const row of live){
    const seen=new Set();let at=above.get(row.id);
    while(at&&at!==row.id&&!seen.has(at)){seen.add(at);at=above.get(at)}
    if(at===row.id)above.set(row.id,null);
  }
  const book=new Set(),apart=new Set();
  for(const row of live)if(hits.has(row.id)&&!row.outsidePlan)
    for(let at=row;at&&!book.has(at.id);at=byId.get(above.get(at.id)))book.add(at.id);
  for(const id of hits)if(!book.has(id))apart.add(id);
  const build=shown=>{
    const nodes=parent=>live.filter(r=>shown.has(r.id)&&(shown.has(above.get(r.id))?above.get(r.id):null)===parent)
      .map(r=>({id:r.id,path:r.path,label:parent?r.name:r.path,count:counts.get(r.id),context:!hits.has(r.id),children:nodes(r.id)}));
    return nodes(null);
  };
  return {book:build(book),outside:build(apart),waitingCount:[...counts.values()].filter(Boolean).length,
    outsideCount:live.filter(r=>r.outsidePlan).length};
}

export function mergeTargets(data,id){
  // In panel order: unmerged cards only (a merged card is split first), never the card itself.
  return locationRows(data).filter(r=>!r.merged&&r.id!==id).map(r=>({id:r.id,path:r.path}));
}

export function suggestionRows(data){
  return (data?.suggestions||[]).map(s=>({a:s.a,b:s.b,aPath:s.a_path,bPath:s.b_path,lost:s.lost||null,nested:s.nested||[]}));
}

// The names of the places that merge together with `id` into `into`: inside both, one with the same name on each side, not
// called different by the author, and so on inside them — the server's `nested_pairs`, for the author to see beforehand.
export function nestedNames(data,id,into){
  const cards=data?.locations||[],byId=new Map(cards.map(c=>[c.id,c]));
  const canonical=at=>{const chain=new Set();while(byId.get(at)?.merged_into&&!chain.has(at)){chain.add(at);at=byId.get(at).merged_into}return at};
  const dismissed=new Set((data?.dismissed||[]).map(pair=>pair.join('/'))),inside=new Map();
  for(const card of cards)if(!card.merged_into&&card.parent_id){
    const above=canonical(card.parent_id),last=nameOf(card.key);
    if(!inside.has(above))inside.set(above,new Map());
    const names=inside.get(above);names.set(last,[...(names.get(last)||[]),card]);
  }
  const target=canonical(into),used=new Set([id,target]),queue=[[id,target]],found=[];
  for(const [left,right] of queue)for(const [last,ours] of inside.get(left)||[]){
    const theirs=inside.get(right)?.get(last)||[];
    if(ours.length!==1||theirs.length!==1)continue;
    const pair=[ours[0].id,theirs[0].id];
    if(used.has(pair[0])||used.has(pair[1])||pair[0]===pair[1]||dismissed.has([...pair].sort().join('/')))continue;
    used.add(pair[0]);used.add(pair[1]);found.push(nameOf(ours[0].path));queue.push(pair);
  }
  return found;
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
    if(draft.settle){  // the common text of merged cards, while they still disagree
      const found=(card.disagreements||[]).find(d=>d.aspect===draft.settle);
      return !!found&&draft.text!==found.options.map(o=>o.text).join('; ');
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

// Where an entry or the new text of a conflict came from, the scenes first: `kind` prose | plan | file | book |
// earlier_book (a book nobody can name) | author | import (unknown) | gone (its scenes are deleted). `author`: the text is
// the author's and only rests on that source. `likely`: worked out from an equal text, not recorded.
export function entrySources(item,storyId=''){
  const author=item.origin==='author',source=(kind,more={})=>({kind,author,likely:false,name:'',label:'',href:'',quote:'',...more});
  const scenes=(item.sources||[]).map(s=>source(s.kind==='plan'?'plan':'prose',{label:label({position:s.position,title:s.scene_title}),
    href:sceneHref(storyId,s.scene_id,s.kind==='plan'?'plan':'prose'),quote:s.quote||''}));
  const given=(item.given||[]).map(g=>source(g.kind==='book'&&!g.title?'earlier_book':g.kind,{name:g.title||g.name||'',likely:!!g.likely}));
  if(scenes.length||given.length)return [...scenes,...given];
  return [author?source('author'):item.origin==='imported'?source('import'):source('gone',{quote:item.quote||''})];
}

// Open conflicts of a card: the existing entry (on this card or another one of its merge group, `group`) next to the new
// text, each with its sources. The actions are the server's `actions` as given (design §6): the page never works out
// which of them the server would refuse.
export function conflictRows(row,language,scenes=[],storyId='',group=[row]){
  const entries=new Map(group.flatMap(r=>r?.entries||[]).map(e=>[e.id,e]));
  return (row?.conflicts||[]).map(c=>{
    const entry=entries.get(c.entry_id);
    return {id:c.id,label:aspectLabel(c.aspect,language),existing:entry?.text??'',anchor:entry?entryAnchor(entry,scenes):null,
      existingSources:entry?entrySources(entry,storyId):[],text:c.text,sources:entrySources(c,storyId),
      waiting:c.waiting_scene_ids||[],actions:c.actions||[]};
  });
}

// Aspects whose texts differ across the cards merged into this target: each text with its card and sources, and the one
// the last scene of the book gets (null: none of them).
export function disagreementRows(group,language,storyId='',scenes=[]){
  const start=id=>id==null?'':label(scenes.find(s=>s.id===id)??{position:-1,title:''});  // '': from the beginning
  const entries=new Map(group.flatMap(row=>row.entries.map(entry=>[entry.id,{entry,row}])));
  return (group[0]?.disagreements||[]).map(d=>({aspect:d.aspect,label:aspectLabel(d.aspect,language),
    current:entries.get(d.current_entry_id)?.entry.text??null,
    options:d.options.map(o=>{const {entry,row}=entries.get(o.entry_id);
      return {text:o.text,card:row.merged?row.path:'',sources:entrySources(entry,storyId),start:start(o.start_scene_id)}}),
    bothText:d.options.map(o=>o.text).join('; '),bothStart:start(d.both_start_scene_id)}));
}

// A text of a merged card the writer does not get, because the author settled the disagreement with another one.
export function unusedText(group,row,entry){
  const [target]=group;
  return row.merged&&target.settled.includes(entry.aspect)&&!target.entries.some(own=>own.aspect===entry.aspect&&own.text===entry.text);
}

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
