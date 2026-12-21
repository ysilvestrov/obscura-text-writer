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
