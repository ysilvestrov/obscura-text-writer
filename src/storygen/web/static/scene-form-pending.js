// UI-002-S03: what the author changed in a scene form but has not saved survives a story refresh of the same scene.
// A unit is what the server takes as one value: a plain field, the narrator ({person, character_id} or null) or the
// scene rating (three axes or null). Only recorded units are carried over a redraw and sent on save.
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);

export function createPending(){return {sceneId:null,units:new Map()}}

// A different scene (or none) discards what was typed for the previous one; the same scene keeps it.
export function forScene(pending,sceneId){
  if(pending.sceneId!==sceneId){pending.sceneId=sceneId;pending.units.clear()}
  return pending;
}

// The author changed a unit. The entry stays even if the value returns to the drawn one: only a successful save of
// that value or another scene removes it, so a value typed during a save request is never lost.
export function record(pending,sceneId,unit,value){forScene(pending,sceneId).units.set(unit,value)}

// After a redraw: the units to put back into the form. A unit the plan now sets (locked) or whose value the redrawn
// form cannot show (unavailable) takes the drawn value and leaves the record.
export function restorable(pending,sceneId,{locked=[],available=()=>true}={}){
  forScene(pending,sceneId);
  const result=[];
  for(const [unit,value] of [...pending.units]){
    if(locked.includes(unit)||!available(unit,value)){pending.units.delete(unit);continue}
    result.push([unit,value]);
  }
  return result;
}

// The recorded units as request fields, in recording order.
export function changedFields(pending){return Object.fromEntries(pending.units)}

// A successful save removes the entries it sent, if the record still belongs to the saved scene and the author has
// not typed something else meanwhile.
export function settle(pending,sceneId,sent){
  if(pending.sceneId!==sceneId)return;
  for(const [unit,value] of Object.entries(sent))if(pending.units.has(unit)&&same(pending.units.get(unit),value))pending.units.delete(unit);
}
