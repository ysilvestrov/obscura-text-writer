import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {createPending,forScene,record,restorable,changedFields,settle}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/scene-form-pending.js'));

// Nothing typed: nothing to restore and nothing to send.
const empty=createPending();
assert.deepEqual(restorable(empty,'a'),[]);
assert.deepEqual(changedFields(empty),{});

// The owner's case: a typed word target survives a redraw of the same scene and is the only field sent.
const words=createPending();
record(words,'a','target_words',1500);
assert.deepEqual(restorable(words,'a'),[['target_words',1500]]);
assert.deepEqual(changedFields(words),{target_words:1500});

// Selecting the same scene keeps the record; another scene, or none, discards it.
forScene(words,'a');
assert.deepEqual(changedFields(words),{target_words:1500});
forScene(words,'b');
assert.deepEqual(changedFields(words),{});
record(words,'b','title','Нова');
forScene(words,null);
assert.deepEqual(changedFields(words),{});

// A unit the plan now sets takes the plan's value and leaves the record; the others stay.
const locked=createPending();
record(locked,'a','flashback',false);record(locked,'a','narrator',{person:'first',character_id:'c1'});record(locked,'a','title','Т');
assert.deepEqual(restorable(locked,'a',{locked:['flashback','narrator']}),[['title','Т']]);
assert.deepEqual(changedFields(locked),{title:'Т'});

// A value the redrawn form cannot show (a removed hero) drops the whole unit, not just the hero.
const hero=createPending();
record(hero,'a','narrator',{person:'first',character_id:'gone'});record(hero,'a','target_words',800);
assert.deepEqual(restorable(hero,'a',{available:(unit,value)=>unit!=='narrator'||value.character_id!=='gone'}),[['target_words',800]]);
assert.deepEqual(changedFields(hero),{target_words:800});

// The rating is one unit: all three axes come back together, untouched ones included.
const rating=createPending();
record(rating,'a','content_rating',{sexual:1,violence:2,themes:2});
assert.deepEqual(restorable(rating,'a'),[['content_rating',{sexual:1,violence:2,themes:2}]]);
settle(rating,'a',{content_rating:{sexual:1,violence:2,themes:2}});
assert.deepEqual(changedFields(rating),{});

// A value returned to the drawn one stays recorded; a save removes only what it sent.
const revert=createPending();
record(revert,'a','target_words',1500);record(revert,'a','title','Нова');
const sent={target_words:1500,title:'Нова'};
record(revert,'a','target_words',1000);
settle(revert,'a',sent);
assert.deepEqual(changedFields(revert),{target_words:1000});

// A save that ends after the author moved to another scene leaves that scene's record alone.
const slow=createPending();
record(slow,'a','title','Перейменована');
forScene(slow,'b');record(slow,'b','title','Друга');
settle(slow,'a',{title:'Друга'});
assert.deepEqual(changedFields(slow),{title:'Друга'});

// "Як у творі" is the value null and settles as such.
const inherit=createPending();
record(inherit,'a','content_rating',null);
settle(inherit,'a',{content_rating:{sexual:0,violence:0,themes:0}});
assert.deepEqual(changedFields(inherit),{content_rating:null});
settle(inherit,'a',{content_rating:null});
assert.deepEqual(changedFields(inherit),{});
