// MCP-BRIDGE (#105): rules for noticing scene changes made elsewhere while the workspace was in the background.
// Pure functions only, so the page wiring (scene-sync-workspace.js) stays thin and these stay testable in Node.

// The loaded view against fresh revisions; the current scene against the revision of the buffer it protects.
export function revisionsChanged(viewScenes,revisions,bufferScene){
  const loaded=new Map((viewScenes||[]).map(s=>[s.id,s.revision])),fresh=Object.entries(revisions||{});
  const changed=loaded.size!==fresh.length||fresh.some(([id,revision])=>loaded.get(id)!==revision);
  const present=!!bufferScene&&Object.hasOwn(revisions||{},bufferScene.id);
  return {changed,currentChanged:present&&revisions[bufferScene.id]!==bufferScene.revision,currentGone:!!bufferScene&&!present};
}

// One source of truth for the scene a material is loaded from: the newer of the view's copy and the buffer's.
// MEMORY-LOCATIONS-S12: the story revision moved since the view was loaded (a change on another page or window).
export function storyChanged(view,payload){
  const fresh=payload?.story_revision,loaded=view?.story?.revision;
  return Number.isInteger(fresh)&&Number.isInteger(loaded)&&fresh!==loaded;
}

export function newerScene(a,b){
  if(!a)return b||null;
  if(!b)return a;
  return (b.revision??0)>(a.revision??0)?b:a;
}

// What the page tells the author: only after a change made elsewhere was detected, and only while the buffer is behind.
export function externalNotice(state){
  if(!state?.externalChange||!state.scene||!state.view)return null;
  const latest=(state.view.scenes||[]).find(s=>s.id===state.scene.id);
  if(!latest)return 'gone';
  return latest.revision!==state.scene.revision?'changed':null;
}

// UI-002: the materials in the order they are made; each one is written from those before it.
const ORDER=['plan','brief','draft','prose','memory'];
// A plan may have no version and so no head (renumbering changes its text alone), so its text is compared as well.
export const sameMaterial=(a,b,mode)=>(a.heads?.[mode]??null)===(b.heads?.[mode]??null)&&(mode!=='plan'||a.beats===b.beats);

// UI-002-S04/S05: the scene moved on, but not in anything the open buffer rests on, so the buffer takes the new scene
// copy (its revision) and keeps the text. A clean buffer rests on its own material only (a reload would give the same
// text); unsaved text also rests on the materials before it, so a new brief still stops a draft written over the old one.
export function adoptsScene(state,latest,ghostOpen){
  if(!latest||!state.scene||latest.id!==state.scene.id||!(latest.revision>state.scene.revision))return false;
  // A save in flight does not matter: it has sent its own revision, and its answer replaces the scene copy anyway.
  if(state.externalChange||ghostOpen||state.bufferOrigin!=='current')return false;
  if(state.mode==='review')return !state.dirty;
  const own=ORDER.indexOf(state.mode);
  if(own<0)return false;
  return (state.dirty?ORDER.slice(0,own+1):[state.mode]).every(mode=>sameMaterial(state.scene,latest,mode));
}

// Rewrite from memory keeps its own session over the draft; the page marks it on <body> while it is open.
export function ghostOpen(){return !!globalThis.document?.body?.classList?.contains('ghost-open')}

// The buffer may be replaced only when nothing in it or around it belongs to the author's unfinished work.
export function cleanBuffer(state,ghostOpen){
  // A blueprint proposal is a run result under review, not a material the page may silently replace.
  return !state.dirty&&!state.saving&&!ghostOpen&&state.bufferOrigin==='current'&&state.mode!=='blueprint';
}

// The scene was removed elsewhere: may its buffer go? A loading or failed buffer holds no text of the author (WORKSPACE-TRANSITION),
// and leaving it would let the late answer put the removed scene back into the editor.
export function droppableBuffer(state,ghostOpen){
  return cleanBuffer(state,ghostOpen)||(!state.dirty&&!state.saving&&!ghostOpen&&(!!state.loading||!!state.loadFailed));
}

// Throttled check on return to the page. A trigger during a busy moment (own save or refresh, or a running check)
// is kept and run once that moment ends, so a request started before the external change cannot hide it.
export function createSceneSync({check,busy,now=()=>Date.now(),interval=2000}){
  let last=-Infinity,pending=false,running=false;
  async function run(){
    pending=false;running=true;last=now();
    try{await check()}catch{/* a failed check stays silent; the next return to the page tries again */}
    finally{running=false}
    if(pending)await settle();
  }
  async function trigger(){
    // focus and visibilitychange arrive together; the twin of a running check is not a second request.
    if(running){if(now()-last>=interval)pending=true;return}
    if(busy()){pending=true;return}
    if(now()-last<interval)return;
    await run();
  }
  async function settle(){
    if(!pending||running||busy())return;
    await run();
  }
  return {trigger,settle};
}
