// UI-APP-DIALOGS-S02: why an action the author asked for is not performed after the material changed behind its dialog
// or its read. Pure: no DOM; the caller shows the reason with notice(msg(key),'warning').

// What the author chose and edited so far. state.choice grows when the author picks a tab, a scene or a version;
// state.edits grows on edits outside the text editor (the core draft, the memory table), which do not move bufferEpoch.
export const captureState=state=>({sceneId:state.scene?.id,epoch:state.bufferEpoch,mode:state.mode,choice:state.choice||0,edits:state.edits||0});
export function countChoice(state){state.choice=(state.choice||0)+1}
export function countEdit(state){state.edits=(state.edits||0)+1}

// The author has since chosen something else: a late answer of an action that only opens things is dropped in silence.
// Comparing the scene and the tab is not enough: the author may have left and come back.
export const choseOther=(state,captured)=>(state.choice||0)!==captured.choice;

// Unsaved work that appeared after the capture: the author did not agree to discard it.
export const newEdits=(state,captured)=>(state.dirty&&state.bufferEpoch!==captured.epoch)||
  ((state.edits||0)!==captured.edits&&!!(state.dirty||state.coreReview?.dirty()));

// The first reason to refuse, or null. Another scene comes first: saving or edits there do not explain a refusal over
// the previous one. Unsaved text comes before the epoch, which typing moves too.
export function refusalReason(state,captured,{fields=['sceneId','epoch','mode'],unsaved,running=false,changed=false}={}){
  const differs={sceneId:state.scene?.id!==captured.sceneId,epoch:state.bufferEpoch!==captured.epoch,mode:state.mode!==captured.mode};
  if(fields.includes('sceneId')&&differs.sceneId)return 'action.material_changed';
  if(state.saving)return 'm_cbac60d6d919';
  if(running)return 'm_9fafcde1c64a';
  if(unsaved==='agreed'?newEdits(state,captured):state.dirty)return 'm_185b792f5bf8';
  return changed||fields.some(field=>differs[field])?'action.material_changed':null;
}
