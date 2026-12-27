import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const base=new URL('../../../src/storygen/web/static/',import.meta.url);
class Element{
  hidden=false;disabled=false;value='';dataset={};classList={contains(){return false},toggle(){}};textContent='';children=[];attrs={};
  setAttribute(k,v){this.attrs[k]=v}getAttribute(k){return this.attrs[k]??null}querySelector(selector){return (this.found??=new Map()).get(selector)??this.found.set(selector,new Element()).get(selector)}querySelectorAll(){return []}append(...nodes){this.children.push(...nodes)}before(){}addEventListener(){}
}
const nodes=new Map(),handlers=new Map();
const element=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id)};
globalThis.CustomEvent=class{constructor(type,options={}){this.type=type;this.detail=options.detail}};
const tab=new Element();tab.dataset={mode:'draft',label:'Чернетка'};
globalThis.document={querySelector:element,querySelectorAll:()=>[tab],createElement:()=>new Element(),
  addEventListener(name,fn){if(!handlers.has(name))handlers.set(name,[]);handlers.get(name).push(fn)},
  dispatchEvent(e){for(const fn of handlers.get(e.type)||[])fn(e)}};
const state={storyId:'s',scene:{id:'c',heads:{draft:'d'}},view:{scenes:[{id:'c'},{id:'next'}]},mode:'draft',dirty:true,bufferEpoch:0,
  workspaceReadiness:{operations:{edit_loop:{ready:true}}}};
let releaseSave,hold=false,runs=0,saves=0,accepts=0,errors=[];
globalThis.fixture={state,textEditor:{visible(){}},selectScene:async()=>{},refresh:async()=>{},api:async()=>{},json:()=>{},notice:message=>errors.push(message),
  invokeWorkspaceCommand:async(name,payload)=>{
    if(name==='save'){saves++;if(hold)await new Promise(r=>releaseSave=r);state.dirty=false}
    if(name==='run'){runs++;assert.equal(payload.editor_source_version_id,'d');return {id:'run',state:'running'}}
    if(name==='accept-review')accepts++;
  }};
let code=readFileSync(new URL('workspace-route.js',base),'utf8').replace("'./dialogs.js'",JSON.stringify(new URL('dialogs.js',base).href)).replace("'./i18n.js'",JSON.stringify(new URL('i18n.js',base).href)).replace("'./workspace-links.js'",JSON.stringify(new URL('workspace-links.js',base).href));
code=code.replace(/^import .* from '\.\/editor.js';$/m,'const {state,textEditor,selectScene,refresh}=globalThis.fixture;')
  .replace(/^import .* from '\.\/api.js';$/m,'const {api,json,notice}=globalThis.fixture;')
  .replace(/^import .* from '\.\/workspace-commands.js';$/m,'const {invokeWorkspaceCommand}=globalThis.fixture;')
  .replace("'./workspace-state.js'",JSON.stringify(new URL('workspace-state.js',base).href))
  .replace("'./run-readiness.js'",JSON.stringify(new URL('run-readiness.js',base).href)).replace("'./run-jump.js'",JSON.stringify(new URL('run-jump.js',base).href)).replace("'./workspace-focus.js'",JSON.stringify(new URL('workspace-focus.js',base).href))
  .replace("'./workspace-status.js'",JSON.stringify(new URL('workspace-status.js',base).href))
  .replace("'./external-origin.js'",JSON.stringify(new URL('external-origin.js',base).href))
  .replace("'./memory-sends.js'",JSON.stringify(new URL('memory-sends.js',base).href))
  .replace("'./draft-variant.js'",JSON.stringify(new URL('draft-variant.js',base).href))
  .replace("'./stylist-mode.js'",JSON.stringify(new URL('stylist-mode.js',base).href))
  .replace("'./amounts.js'",JSON.stringify(new URL('amounts.js',base).href));
await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const primary=element('#workspace-primary');
assert.equal(primary.disabled,false);
// R-49 review: «Взяти як прозу» stays inactive while the draft has unsaved edits (normal mode keeps its guard).
assert.equal(element('#workspace-use-draft').hidden,false);assert.equal(element('#workspace-use-draft').disabled,true,'dirty draft disables use-draft');
state.workspaceRuns=[{state:'running',request:{mode:'stage',stage:'draft'}}];
assert.doesNotThrow(()=>document.dispatchEvent(new CustomEvent('workspace-readiness')));
assert.equal(primary.disabled,true);state.workspaceRuns=[];document.dispatchEvent(new CustomEvent('workspace-readiness'));
hold=true;const first=primary.onclick();await new Promise(setImmediate);await primary.onclick();
assert.equal(saves,1);releaseSave();await first;assert.equal(runs,0,'stop during save prevents dispatch');
state.dirty=true;const second=primary.onclick();await new Promise(setImmediate);state.mode='prose';releaseSave();await second;
assert.equal(runs,0,'typing or navigation while saving must prevent dispatch');assert.ok(errors.some(s=>s.includes('зміни')));
state.mode='review';state.dirty=false;state.reviewAvailability={ready:true,reason:'',hasChanges:true};document.dispatchEvent(new CustomEvent('workspace-review-state'));
assert.equal(primary.disabled,false,'ready review must allow primary acceptance');await primary.onclick();assert.equal(accepts,1);
state.mode='memory';document.dispatchEvent(new CustomEvent('editor-state-changed'));assert.equal(primary.disabled,true,'no memory cannot complete the scene');
state.mode='draft';state.bufferOrigin='history';document.dispatchEvent(new CustomEvent('editor-state-changed'));assert.equal(primary.disabled,true);
console.log('Workspace controller double-click, async-save, review, missing-memory guards passed');
