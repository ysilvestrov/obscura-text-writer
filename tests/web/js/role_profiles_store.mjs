// BUILD-EDITION-001-S11: in the Store build the preset preview says nothing about the evaluator and the capture form,
// which renders no evaluator checkbox, sends include_evaluator: false.
import {installDialogFixture} from './dialog-fixture.mjs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {setImmediate as tick} from 'node:timers/promises';
const root=process.argv[2];
class Element {
  constructor(){this.children=[];this.value='';this.checked=false;this.disabled=false;this.dataset={};this.files=[];this.elements={};this.isConnected=true;this.attributes={};this.hidden=false;
    const classes=new Set();this.classList={toggle:(name,on)=>{on?classes.add(name):classes.delete(name)},contains:name=>classes.has(name),add:name=>classes.add(name)}}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  setAttribute(key,value){this.attributes[key]=String(value)}
  removeAttribute(key){delete this.attributes[key]}
  getAttribute(key){return this.attributes[key]??null}
  addEventListener(){}
  dispatchEvent(){}
  contains(){return false}
}
const selectors={};
for(const id of ['role-profile-select','role-profile-preview','role-profile-apply','role-profile-export','role-profile-summary','role-profile-hint'])selectors['#'+id]=new Element();
selectors['#role-profile-summary'].dataset.evaluator='off';
const form=new Element(),save=new Element(),file=new Element(),panel=new Element(),notice=new Element();
form.querySelector=()=>save;
for(const key of ['name','new_version']){form.elements[key]=new Element();form.elements[key].name=key}
form.elements.name.value='Комплект';
form.elements[Symbol.iterator]=function*(){yield* Object.values(this)};
selectors.form=form;selectors['input[type=file]']=file;panel.querySelector=key=>selectors[key];
globalThis.document={querySelector:key=>key==='#role-profiles'?panel:key==='[data-story-id]'?{dataset:{storyId:'target'}}:key==='#notice'?notice:null,
  dispatchEvent:()=>{},createElement:()=>new Element(),addEventListener:()=>{}};
globalThis.setTimeout=()=>0;globalThis.clearTimeout=()=>{};
globalThis.CustomEvent=class extends Event{};
installDialogFixture(globalThis.document);
const captured=[];
globalThis.fetch=async(url,options={})=>{
  const body=options.body?JSON.parse(options.body):null;
  let data;
  if(url==='/api/role-profiles')data={profiles:[{id:'p',version:1,name:'Комплект',has_evaluator:false}]};
  else if(url.endsWith('/settings'))data={story:{revision:4}};
  else if(url.endsWith('/preview'))data={id:'p',version:1,name:'Комплект',expected_revision:4,
    roles:{writer:{provider:{provider:'local',model:'m'},context_tokens:8192,max_output_tokens:2048}},prompts:{writer:{prompt:{text:null}}},evaluator:null,warnings:[]};
  else if(url.endsWith('/capture')){captured.push(body);data={id:'p',version:1}}
  else throw new Error('Unexpected request '+url);
  return {ok:true,json:async()=>data};
};
await import(pathToFileURL(root+'/src/storygen/web/static/role-profiles.js'));
await tick();
const select=selectors['#role-profile-select'];
select.value='p:1';select.onchange();await selectors['#role-profile-preview'].onclick();
const texts=selectors['#role-profile-summary'].children.filter(node=>node.textContent!==undefined).map(node=>node.textContent);
assert.equal(texts.some(text=>/Evaluator|оцінювач/i.test(text)),false,texts.join(' | '));
form.onsubmit({preventDefault(){}});await tick();await tick();await tick();
assert.deepEqual(captured.map(body=>body.include_evaluator),[false]);
console.log('BUILD-EDITION-001-S11: Store preset preview and capture without the evaluator passed');
