import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const {revisionsChanged,newerScene,externalNotice,cleanBuffer,adoptsScene,droppableBuffer,createSceneSync,storyChanged}=await import(pathToFileURL(root+'/src/storygen/web/static/scene-sync.js'));

// revisionsChanged: the set of scenes and each revision against the loaded view; the current scene against the buffer.
const view=[{id:'a',revision:2},{id:'b',revision:1}];
assert.deepEqual(revisionsChanged(view,{a:2,b:1},{id:'a',revision:2}),{changed:false,currentChanged:false,currentGone:false});
assert.deepEqual(revisionsChanged(view,{a:3,b:1},{id:'a',revision:2}),{changed:true,currentChanged:true,currentGone:false});
assert.deepEqual(revisionsChanged(view,{a:2,b:4},{id:'a',revision:2}),{changed:true,currentChanged:false,currentGone:false});
assert.deepEqual(revisionsChanged(view,{a:2,b:1,c:1},{id:'a',revision:2}),{changed:true,currentChanged:false,currentGone:false});
assert.deepEqual(revisionsChanged(view,{b:1},{id:'a',revision:2}),{changed:true,currentChanged:false,currentGone:true});
assert.deepEqual(revisionsChanged(view,{a:2,b:1},null),{changed:false,currentChanged:false,currentGone:false});
// A buffer kept stale by the author's own unsaved edits still counts as the current scene being behind.
assert.deepEqual(revisionsChanged([{id:'a',revision:3}],{a:3},{id:'a',revision:2}),{changed:false,currentChanged:true,currentGone:false});

// newerScene: the scene with the higher revision; either side may be missing.
const older={id:'a',revision:1,heads:{}},newer={id:'a',revision:2,heads:{draft:'v'}};
assert.equal(newerScene(older,newer),newer);
assert.equal(newerScene(newer,older),newer);
assert.equal(newerScene(undefined,older),older);
assert.equal(newerScene(newer,null),newer);
assert.equal(newerScene(older,{...older}).revision,1);

// externalNotice: only after a change made elsewhere was detected, and only while the buffer is behind.
const base={externalChange:true,scene:{id:'a',revision:1},view:{scenes:[{id:'a',revision:2}]}};
assert.equal(externalNotice(base),'changed');
assert.equal(externalNotice({...base,externalChange:false}),null);
assert.equal(externalNotice({...base,scene:{id:'a',revision:2}}),null);
assert.equal(externalNotice({...base,view:{scenes:[]}}),'gone');
assert.equal(externalNotice({...base,scene:null}),null);
assert.equal(externalNotice({...base,view:null}),null);

// cleanBuffer: nothing unsaved, no save running, no rewrite-from-memory open, the current material in the buffer.
const clean={dirty:false,saving:false,bufferOrigin:'current'};
assert.equal(cleanBuffer(clean,false),true);
assert.equal(cleanBuffer({...clean,dirty:true},false),false);
assert.equal(cleanBuffer({...clean,saving:true},false),false);
assert.equal(cleanBuffer({...clean,bufferOrigin:'history'},false),false);
assert.equal(cleanBuffer(clean,true),false);
// WORKSPACE-TRANSITION: an empty buffer that is loading or failed to load is not a material to reload quietly.
assert.equal(cleanBuffer({...clean,bufferOrigin:'loading'},false),false);
assert.equal(cleanBuffer({...clean,bufferOrigin:'failed'},false),false);
// droppableBuffer (the scene was removed elsewhere): a clean, loading or failed buffer may go; the author's work may not.
{
  const loading={...clean,bufferOrigin:'loading',loading:{token:1}},failed={...clean,bufferOrigin:'failed',loadFailed:{reason:'404'}};
  assert.deepEqual([droppableBuffer(clean,false),droppableBuffer(loading,false),droppableBuffer(failed,false)],[true,true,true]);
  assert.deepEqual([droppableBuffer({...clean,dirty:true},false),droppableBuffer({...failed,saving:true},false),droppableBuffer(loading,true),droppableBuffer({...clean,bufferOrigin:'history'},false)],[false,false,false,false]);
}

// createSceneSync: throttled to 2 s; a trigger while busy is kept and run once the operation settles.
let time=10_000,busy=false,calls=0,fail=false;
const sync=createSceneSync({check:async()=>{calls++;if(fail)throw new Error('offline')},busy:()=>busy,now:()=>time});
await sync.trigger();assert.equal(calls,1);
time+=1999;await sync.trigger();assert.equal(calls,1);
time+=1;await sync.trigger();assert.equal(calls,2);
time+=5000;busy=true;await sync.trigger();assert.equal(calls,2);
await sync.settle();assert.equal(calls,2,'still busy: the deferred check waits');
busy=false;await sync.settle();assert.equal(calls,3,'the deferred check runs once the operation ends');
await sync.settle();assert.equal(calls,3,'a deferred check runs once');
time+=5000;fail=true;await sync.trigger();assert.equal(calls,4);
time+=5000;fail=false;await sync.trigger();assert.equal(calls,5,'a failed check does not block later ones');
// A trigger during a running check is deferred until that check ends.
let release;const slow=createSceneSync({check:()=>{calls++;return new Promise(r=>release=r)},busy:()=>false,now:()=>time});
calls=0;const first=slow.trigger();time+=5000;await slow.trigger();assert.equal(calls,1);
release();await new Promise(r=>setTimeout(r,0));assert.equal(calls,2);release();await first;
console.log('ok');
// Review fixes: a blueprint proposal is never treated as a clean, replaceable buffer.
assert.equal(cleanBuffer({...clean,mode:'blueprint'},false),false);
// focus and visibilitychange arrive together: the second one during a running check is not a second request.
let release2;const twin=createSceneSync({check:()=>{calls++;return new Promise(r=>release2=r)},busy:()=>false,now:()=>time});
calls=0;time+=10_000;const one=twin.trigger();await twin.trigger();release2();await one;await new Promise(r=>setTimeout(r,0));assert.equal(calls,1);
console.log('ok2');
// Cross-review: status labels never fall back to an older view entry than the scene already in the buffer.
const {liveScene}=await import(pathToFileURL(root+'/src/storygen/web/static/workspace-status.js'));
const inBuffer={id:'a',revision:2,heads:{draft:'v2'}},inView={id:'a',revision:1,heads:{}};
assert.equal(liveScene(inBuffer,[inView]),inBuffer);
assert.equal(liveScene(inView,[inBuffer]),inBuffer);
assert.equal(liveScene(inBuffer,[]),inBuffer);
console.log('ok3');

// MEMORY-LOCATIONS-S12: a story revision moved elsewhere (the locations page) reloads the workspace; an old server
// without the field changes nothing.
assert.equal(storyChanged({story:{revision:3}},{story_revision:3}),false);
assert.equal(storyChanged({story:{revision:3}},{story_revision:4}),true);
assert.equal(storyChanged({story:{revision:3}},{}),false);
assert.equal(storyChanged(null,{story_revision:4}),false);
console.log('story ok');

// UI-002-S04/S05: the buffer takes the new scene copy only when nothing it rests on has moved.
{
  const heads={plan:'p1',brief:'b1',draft:'d1',prose:'t1',memory:'m1'},scene={id:'a',revision:2,beats:'План',heads};
  const buffer=(mode,over={})=>({mode,scene,dirty:false,saving:false,externalChange:false,bufferOrigin:'current',...over});
  const moved=(head,over={})=>({...scene,revision:3,heads:{...heads,[head]:'new'},...over});
  const modes=['plan','brief','draft','review','prose','memory'],materials=['plan','brief','draft','prose','memory'];
  const table=dirty=>Object.fromEntries(modes.map(mode=>[mode,materials.filter(head=>adoptsScene(buffer(mode,{dirty}),moved(head),false))]));
  assert.deepEqual(table(false),{plan:['brief','draft','prose','memory'],brief:['plan','draft','prose','memory'],draft:['plan','brief','prose','memory'],
    review:['plan','brief','draft','prose','memory'],prose:['plan','brief','draft','memory'],memory:['plan','brief','draft','prose']});
  assert.deepEqual(table(true),{plan:['brief','draft','prose','memory'],brief:['draft','prose','memory'],draft:['prose','memory'],
    review:[],prose:['memory'],memory:[]});
  const plan=buffer('plan'),next=moved('memory');
  // A plan without a version has no head: its text is compared too, for the edits written over it as well.
  assert.equal(adoptsScene(plan,{...next,beats:'Інший план'},false),false);
  assert.equal(adoptsScene(buffer('draft',{dirty:true}),{...next,beats:'Інший план'},false),false);
  // A first version of the material is a change of it; a missing head on both sides is not.
  const bare={...scene,heads:{}};
  assert.equal(adoptsScene(buffer('prose',{scene:bare}),{...bare,revision:3,heads:{prose:'t1'}},false),false);
  assert.equal(adoptsScene(buffer('prose',{scene:bare}),{...bare,revision:3},false),true);
  // The same or an older copy, another scene, no scene.
  assert.deepEqual([{...next,revision:2},{...next,revision:1},{...next,id:'b'},undefined].map(latest=>adoptsScene(plan,latest,false)),[false,false,false,false]);
  assert.equal(adoptsScene(buffer('plan',{scene:null}),next,false),false);
  // A save in flight has sent its own revision: the refresh that ends it may already bring the run's next stage.
  assert.equal(adoptsScene(buffer('plan',{saving:true}),next,false),true);
  // A change made elsewhere, a rewrite from memory and any buffer that is not current keep their own rules.
  assert.equal(adoptsScene(buffer('plan',{externalChange:true}),next,false),false);
  assert.equal(adoptsScene(buffer('draft'),next,true),false);
  assert.deepEqual(['history','loading','failed'].map(bufferOrigin=>adoptsScene(buffer('plan',{bufferOrigin}),next,false)),[false,false,false]);
  assert.equal(adoptsScene(buffer('blueprint'),next,false),false);
}
console.log('adopts ok');
