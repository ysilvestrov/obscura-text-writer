// UI-APP-DIALOGS-S02: the reason an action is refused after its dialog or its read, and the silent case.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2]+'/src/storygen/web/static/';
const {captureState,refusalReason,newEdits,choseOther,countChoice,countEdit}=await import(pathToFileURL(root+'action-refusal.js'));
const CHANGED='action.material_changed',SAVING='m_cbac60d6d919',RUNNING='m_9fafcde1c64a',UNSAVED='m_185b792f5bf8';
const make=(extra={})=>({scene:{id:'s1'},bufferEpoch:4,mode:'draft',dirty:false,saving:false,...extra});

assert.deepEqual(captureState(make()),{sceneId:'s1',epoch:4,mode:'draft',choice:0,edits:0});
assert.deepEqual(captureState({scene:null,bufferEpoch:0,mode:'plan'}),{sceneId:undefined,epoch:0,mode:'plan',choice:0,edits:0});

const captured=captureState(make());
assert.equal(refusalReason(make(),captured),null);
// Each reason on its own.
assert.equal(refusalReason(make({scene:{id:'s2'}}),captured),CHANGED);
assert.equal(refusalReason(make({scene:null}),captured),CHANGED);
assert.equal(refusalReason(make({saving:true}),captured),SAVING);
assert.equal(refusalReason(make(),captured,{running:true}),RUNNING);
assert.equal(refusalReason(make({dirty:true}),captured),UNSAVED);
assert.equal(refusalReason(make({bufferEpoch:5}),captured),CHANGED);
assert.equal(refusalReason(make({mode:'prose'}),captured),CHANGED);
assert.equal(refusalReason(make(),captured,{changed:true}),CHANGED);
// The order: another scene, saving, a run, unsaved text, any other change.
const all={dirty:true,saving:true,bufferEpoch:5};
assert.equal(refusalReason(make({...all,scene:{id:'s2'}}),captured,{running:true}),CHANGED);
assert.equal(refusalReason(make(all),captured,{running:true}),SAVING);
assert.equal(refusalReason(make({...all,saving:false}),captured,{running:true}),RUNNING);
assert.equal(refusalReason(make({...all,saving:false}),captured),UNSAVED);
// Only the named fields are compared.
assert.equal(refusalReason(make({bufferEpoch:5}),captured,{fields:['sceneId','mode']}),null);
assert.equal(refusalReason(make({mode:'prose'}),captured,{fields:['sceneId','epoch']}),null);
assert.equal(refusalReason(make({scene:{id:'s2'}}),captured,{fields:['epoch']}),null);

// Edits the author agreed to discard are no reason; edits made after that are.
const dirty=captureState(make({dirty:true}));
assert.equal(refusalReason(make({dirty:true}),dirty,{unsaved:'agreed'}),null);
assert.equal(refusalReason(make({dirty:true,bufferEpoch:5}),dirty,{unsaved:'agreed'}),UNSAVED);
assert.equal(refusalReason(make({bufferEpoch:5}),dirty,{unsaved:'agreed'}),CHANGED);
{ // A checkbox of the memory table or the core draft does not move the epoch.
  const state=make({dirty:true}),before=captureState(state);countEdit(state);
  assert.equal(state.bufferEpoch,before.epoch);assert.equal(newEdits(state,before),true);
  assert.equal(refusalReason(state,before,{unsaved:'agreed'}),UNSAVED);
  state.dirty=false;assert.equal(newEdits(state,before),false,'the edit was taken back: nothing to lose');
  state.coreReview={dirty:()=>true};assert.equal(newEdits(state,before),true);
}
{ // The author's own choice is counted, not compared: leaving and coming back counts, an automatic tab change does not.
  const state=make(),before=captureState(state);
  state.mode='prose';state.bufferEpoch++;assert.equal(choseOther(state,before),false);
  state.mode='draft';countChoice(state);assert.equal(choseOther(state,before),true);
}
