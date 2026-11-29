// REVIEW-BULK-SELECT-S01/S02: toggle-all and punctuation-only selection in the shared review panel.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
class Element{
  constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.value='';this.textContent='';this.disabled=false;this.checked=false;this.hidden=false}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  setAttribute(key,value){this[key]=value}
  set innerHTML(_){throw new Error('Untrusted editor content must never be HTML')}
}
globalThis.document={createElement:tag=>new Element(tag),createTextNode:text=>({textContent:text})};
const {mountChangeReview,typographicEdit}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));

// The predicate: letters, marks and digits of the sentence stay the same word for word.
const edit=(original,replacement,context_before='',context_after='')=>({original,replacement,context_before,context_after});
for(const [e,expected,why] of [
  [edit('-','—','Він ',' пішов.'),true,'hyphen to em dash'],
  [edit('–','—','1990',' 2000'),true,'en dash to em dash between digits'],
  [edit('"','«','Він сказав: ','Так».'),true,'opening quote'],
  [edit('"','»','«Так','.'),true,'closing quote'],
  [edit(',','','Так',' що'),true,'removed comma'],
  [edit(' ,',',','Так',' що'),true,'space before comma'],
  [edit('...','…','Ну',''),true,'ellipsis character'],
  [edit("'",'’','п','ять'),true,'apostrophe inside a word'],
  [edit('  ',' ','Він','пішов'),true,'double space'],
  [edit('так','Так','. ',' буде'),false,'case change touches a letter'],
  [edit('1990','1991','У ',' році'),false,'digit change'],
  [edit(' ','','на','пів'),false,'joining two words'],
  [edit('','-','будь','що'),false,'splitting one word with a hyphen'],
  [edit('йшов','йшла','Вона ',''),false,'letters change'],
  [edit('a','а','',''),false,'Latin a to Cyrillic а is a letter change'],
  [edit('x','x'),false,'no change at all'],
])assert.equal(typographicEdit(e),expected,why);
assert.equal(typographicEdit(undefined),false);

function descendants(node){return [node,...(node.children||[]).flatMap(descendants)]}
const preview={attempt_id:'a',protocol_version:2,has_changes:true,can_apply:true,reason:null,decisions:[],default_selected_indices:[],
  original:'Він - пішов. Вона йшов додому, "сказала".',preview:'Він — пішов. Вона йшла додому, «сказала».',proposal_fingerprint:'f',expected_revision:3,
  edits:[{original:'-',replacement:'—',context_before:'Він ',context_after:' пішов.',category:'unclassified'},
    {original:'йшов',replacement:'йшла',context_before:'Вона ',context_after:' додому, "сказала".',category:'unclassified'},
    {original:'"',replacement:'«',context_before:'Вона йшов додому, ',context_after:'сказала".',category:'unclassified'},
    {original:'"',replacement:'»',context_before:'Вона йшов додому, "сказала',context_after:'.',category:'unclassified'}],
  groups:[
    {indices:[0],category:'unclassified',before_parts:[{text:'Він ',changed:false},{text:'-',changed:true,index:0},{text:' пішов.',changed:false}],after_parts:[{text:'Він ',changed:false},{text:'—',changed:true,index:0},{text:' пішов.',changed:false}]},
    {indices:[1,2,3],units:[[1],[2],[3]],category:'unclassified',
      before_parts:[{text:'Вона ',changed:false},{text:'йшов',changed:true,index:1},{text:' додому, ',changed:false},{text:'"',changed:true,index:2},{text:'сказала',changed:false},{text:'"',changed:true,index:3},{text:'.',changed:false}],
      after_parts:[{text:'Вона ',changed:false},{text:'йшла',changed:true,index:1},{text:' додому, ',changed:false},{text:'«',changed:true,index:2},{text:'сказала',changed:false},{text:'»',changed:true,index:3},{text:'.',changed:false}]}]};
let posts=0;
const state={scene:{id:'s'},dirty:false,saving:false,bufferEpoch:0};
const api=async(url,options)=>{if(options)posts++;if(url.endsWith('/copyedits'))return {attempts:[{id:'a',created_at:'2026-11-29T10:00:00',state:'needs_review'}]};return structuredClone(preview)};
const host=new Element('div');
const panel=mountChangeReview({host,state,api,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{}});
await panel.reload();
const nodes=()=>descendants(host);
const toggle=()=>nodes().find(e=>e['data-review-select-all']==='');
const typo=()=>nodes().find(e=>e['data-review-select-typography']==='');
const boxes=()=>nodes().filter(e=>e.tagName==='input');
const checked=()=>boxes().map(b=>b.checked);
const selected=()=>nodes().find(e=>e.className==='copyedit-selected-text').textContent;
const splitResult=()=>nodes().find(e=>e['data-split-result']==='').textContent;

// The copyedit panel (not only rewrite) shows both buttons.
assert.equal(nodes().find(e=>e.className==='copyedit-bulk').hidden,false);
assert.equal(toggle().textContent,'Обрати всі зміни');
assert.deepEqual(checked(),[false,false]);
// The mixed sentence is one box and is not punctuation-only, so only the dash box is ticked.
assert.equal(typo().disabled,false);
typo().onclick();
assert.deepEqual(checked(),[true,false]);
assert.equal(typo().disabled,true,'nothing else qualifies');
assert.equal(selected(),'Вибір змінено. Натисніть «Переглянути виправлений текст».');
// Toggle: not everything is ticked → tick all; the label flips and the next click clears all.
toggle().onclick();
assert.deepEqual(checked(),[true,true]);
assert.equal(toggle().textContent,'Зняти всі позначки');
toggle().onclick();
assert.deepEqual(checked(),[false,false]);
assert.equal(toggle().textContent,'Обрати всі зміни');
assert.equal(posts,0,'bulk selection is local');

// Split sentence: both quote parts qualify, the letter part does not; existing ticks stay.
nodes().find(e=>e.className==='secondary copyedit-split-toggle').onclick({preventDefault(){},stopPropagation(){}});
assert.equal(boxes().length,4);
boxes()[1].checked=true;boxes()[1].onchange();
typo().onclick();
assert.deepEqual(checked(),[true,true,true,true]);
assert.equal(splitResult(),'Вийде так: Вона йшла додому, «сказала».');
assert.equal(toggle().textContent,'Зняти всі позначки');
boxes()[1].checked=false;boxes()[1].onchange();boxes()[0].checked=false;boxes()[0].onchange();
typo().onclick();
assert.deepEqual(checked(),[true,false,true,true]);
assert.equal(splitResult(),'Вийде так: Вона йшов додому, «сказала».');

// Guards: an unsaved buffer disables both buttons and a programmatic click does nothing.
state.dirty=true;panel.updateAvailability();
assert.equal(toggle().disabled,true);assert.equal(typo().disabled,true);
toggle().onclick();typo().onclick();assert.deepEqual(checked(),[true,false,true,true]);
state.dirty=false;panel.updateAvailability();
assert.equal(posts,0,'bulk selection is local');
