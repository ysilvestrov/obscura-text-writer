import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([['form','fact-threshold-form',[['output','fact-threshold-value'],['input','fact-threshold']]]]);
const {installFactThreshold}=await at('fact-threshold.js');
const {setLocale}=await at('i18n.js');
let story={revision:4},calls=[],fail=null,notices=[];
const api=async(url,options)=>{
  calls.push([options?.method||'GET',url,options?.body]);
  if(options){if(fail)throw fail;story={...story,fact_threshold:options.body.value,revision:story.revision+1};return {threshold:options.body.value,revision:story.revision}}
  return {story:{...story}};
};
const input=doc.querySelector('#fact-threshold'),value=doc.querySelector('#fact-threshold-value');
input.disabled=true;
installFactThreshold({api,json:(method,body)=>({method,body}),notice:(text,kind)=>notices.push([String(text),kind]),document:doc,storyId:'st',delay:0});
await tick();
assert.equal(input.value,'80','the standard threshold is absent from the story');assert.equal(value.textContent,'Поріг довіри: 80');assert.equal(input.disabled,false);
input.value='55';input.fire('input');assert.equal(value.textContent,'Поріг довіри: 55');assert.equal(calls.filter(c=>c[0]==='PUT').length,0,'dragging saves nothing');
// Keyboard steps in a row are one save; the slider stays usable and takes no focus.
input.value='54';input.fire('change');input.value='56';input.fire('change');assert.equal(input.disabled,false);doc.activeElement=doc.body;
input.value='55';input.fire('change');await tick();await tick();await tick();
assert.equal(calls.filter(c=>c[0]==='PUT').length,1);assert.equal(doc.activeElement,doc.body);
assert.deepEqual(calls.find(c=>c[0]==='PUT'),['PUT','/api/stories/st/fact-threshold',{value:55,expected_revision:4}]);
assert.equal(calls.some(c=>/runs|preview/.test(c[1])),false);
assert.ok(doc.sent.some(e=>e.type==='fact-threshold-changed'),'the page takes its own save as known');
// Other settings moved the revision: the current one is sent while the threshold is the one shown.
story.revision=9;input.value='60';input.fire('change');await tick();await tick();await tick();
assert.deepEqual(calls.filter(c=>c[0]==='PUT').at(-1)[2],{value:60,expected_revision:9});
// Another window changed the threshold: nothing is overwritten, the new value is shown.
story={...story,fact_threshold:30};let puts=calls.filter(c=>c[0]==='PUT').length;input.value='70';input.fire('change');await tick();await tick();await tick();
assert.equal(calls.filter(c=>c[0]==='PUT').length,puts);assert.equal(input.value,'30');assert.equal(notices.at(-1)[1],'error');
// A refused save reads the value again.
fail=Object.assign(Error('Твір змінено'),{status:409});input.value='40';input.fire('change');await tick();await tick();await tick();
assert.equal(input.value,'30');assert.deepEqual(notices.at(-1),['Твір змінено','error']);assert.equal(input.disabled,false);
setLocale('en');assert.equal(value.textContent,'Confidence threshold: 30');
