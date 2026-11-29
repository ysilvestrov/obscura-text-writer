import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.textContent='';}
  append(...items){this.children.push(...items);}
  set innerHTML(_){throw Error('Untrusted text may not become HTML');}
}
globalThis.document={createElement:tag=>new Element(tag)};
const {violationDetails,operationLabel}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/memory-violations.js'));
const uk={'memory.violation.path.response':'Відповідь','memory.violation.path.operation':'Операція {p0}','memory.violation.path.element':'{p0}, елемент {p1}','memory.violation.path.add':'Додавання {p0}','memory.violation.path.change':'Зміна {p0}','memory.violation.path.core':'Рішення ядра {p0}','memory.violation.path.threads':'Рішення лінії {p0}'};
const en={'memory.violation.path.response':'Response','memory.violation.path.operation':'Operation {p0}','memory.violation.path.element':'{p0}, element {p1}','memory.violation.path.add':'Addition {p0}','memory.violation.path.change':'Change {p0}','memory.violation.path.core':'Core decision {p0}','memory.violation.path.threads':'Thread decision {p0}'};
const dict={...uk,'memory.violations.title':'Порушення ({p0})','memory.violations.more':'ще {p0}','memory.violation.evidence_unknown':'невідомий доказ','memory.violation.add_limit':'забагато додавань'};
const t=(key,params={})=>(dict[key]??key).replace(/{(p\d+)}/g,(w,n)=>params[n]??w);
assert.equal(violationDetails(undefined,{t}),null);
assert.equal(violationDetails(null,{t}),null);
assert.equal(violationDetails({items:[],total:0},{t}),null);
const items=[{operation:'operations[1]',code:'evidence_unknown'},{operation:'$',code:'add_limit'},{operation:'facts.add[0]',code:'brand_new_code'}];
const box=violationDetails({items,total:3},{t});
assert.equal(box.tag,'details');
const list=box.children.find(c=>c.tag==='ul'),lis=list.children;
assert.equal(lis.length,3);
assert.deepEqual(lis.map(li=>li.textContent),['Операція 2 · невідомий доказ','Відповідь · забагато додавань','facts.add, елемент 1 · brand_new_code']);
const tEn=(key,params={})=>({...dict,...en}[key]??key).replace(/{(p\d+)}/g,(w,n)=>params[n]??w);
const enBox=violationDetails({items:[...items,{operation:'character_states.update[2]',code:'add_limit'},{operation:'weird path',code:'add_limit'}],total:5},{t:tEn});
assert.deepEqual(enBox.children.find(c=>c.tag==='ul').children.map(li=>li.textContent),['Operation 2 · невідомий доказ','Response · забагато додавань','facts.add, element 1 · brand_new_code','character_states.update, element 3 · забагато додавань','weird path · забагато додавань']);
assert.equal(box.children.find(c=>c.tag==='summary').textContent,'Порушення (3)');
const many=Array.from({length:50},(_,i)=>({operation:`operations[${i}]`,code:'add_limit'}));
const big=violationDetails({items:many,total:57},{t}),rows=big.children.find(c=>c.tag==='ul').children;
assert.equal(rows.length,51);assert.equal(rows.at(-1).textContent,'ще 7');
assert.equal(violationDetails({items:many,total:50},{t}).children.find(c=>c.tag==='ul').children.length,50);
console.log('memory violations details passed');
// Wire v5 paths get the same human labels as the server; v4 dotted paths and malformed ones stay raw.
{
  const tUk=(key,params={})=>(uk[key]??key).replace(/{(p\d+)}/g,(w,n)=>params[n]??w);
  const tEn2=(key,params={})=>(en[key]??key).replace(/{(p\d+)}/g,(w,n)=>params[n]??w);
  assert.deepEqual(['add[3]','change[0]','core[2]','threads[0]'].map(p=>operationLabel(p,tUk)),['Додавання 4','Зміна 1','Рішення ядра 3','Рішення лінії 1']);
  assert.deepEqual(['add[3]','change[0]','core[2]','threads[0]'].map(p=>operationLabel(p,tEn2)),['Addition 4','Change 1','Core decision 3','Thread decision 1']);
  for(const raw of ['core.marta.body','threads.c12','add[x]','adds[1]','add[1]x','add[]'])assert.equal(operationLabel(raw,tUk),raw);
}
// A UA/EN switch re-renders bound labels (runs.js binds them through uiText).
{
  let locale='uk';const renders=[];
  const tl=(key,params={})=>((locale==='uk'?dict:{...dict,...en,'memory.violations.title':'Violations ({p0})','memory.violations.more':'{p0} more','memory.violation.add_limit':'too many adds'})[key]??key).replace(/{(p\d+)}/g,(w,n)=>params[n]??w);
  const bind=(el,render)=>{renders.push([el,render]);el.textContent=render()};
  const live=violationDetails({items:[{operation:'operations[0]',code:'add_limit'}],total:2},{t:tl,bind});
  const texts=()=>[live.children.find(c=>c.tag==='summary').textContent,...live.children.find(c=>c.tag==='ul').children.map(li=>li.textContent)];
  assert.deepEqual(texts(),['Порушення (2)','Операція 1 · забагато додавань','ще 1']);
  locale='en';for(const [el,render] of renders)el.textContent=render();
  assert.deepEqual(texts(),['Violations (2)','Operation 1 · too many adds','1 more']);
}
