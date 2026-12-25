import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {outsideCards,namesakes,fieldValue}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/characters-state.js'));
const inherited={story_id:'b1',number:1},card=(id,name,...entries)=>({id,name,entries});
const loaded=[card('A','Анна',{text:'x',inherited}),card('B','Богдан',{text:'x',inherited}),card('C','Віра',{text:'x',inherited},{text:'моє'}),card('D','Гнат',{text:'x',inherited})];
const ids=(cards,outside)=>[...outsideCards(cards,loaded,outside)].map(item=>item.id);
assert.deepEqual(ids(structuredClone(loaded),['A','B','C']),['A','B']);
assert.deepEqual(ids(structuredClone(loaded),[]),[]);
const renamed=structuredClone(loaded);renamed[0].name='Анна К';
assert.deepEqual(ids(renamed,['A','B']),['B']);
renamed[0].name='Анна';
assert.deepEqual(ids(renamed,['A','B']),['A','B']);
const own=structuredClone(loaded);own[1].entries.push({id:null,text:''});
assert.deepEqual(ids(own,['A','B']),['A']);
assert.deepEqual(ids([...loaded,card(null,'')],['A']),['A']);
const names=[card('1','Анна'),card('2',' анна. '),card('3','Борис'),card(null,''),card(null,'')];
assert.deepEqual([...namesakes(names)],[names[0],names[1]]);
assert.equal(namesakes([]).size,0);
// The server compares names with Unicode casefold: these pairs are one name there.
const folded=[card('1','Straße'),card('2','STRASSE'),card('3','ΟΔΟΣ'),card('4','οδος')];
assert.deepEqual([...namesakes(folded)],folded);
assert.equal(fieldValue('- **Вік:** 30 '),'30');
assert.equal(fieldValue('Час: 12:30\nі пізніше'),'12:30\nі пізніше');
assert.equal(fieldValue('Вік:'),'');
// A bare protagonist marker has no colon of its own: the whole text is the value.
assert.equal(fieldValue('Протагоніст\nНародився о 12:30'),'Протагоніст\nНародився о 12:30');
