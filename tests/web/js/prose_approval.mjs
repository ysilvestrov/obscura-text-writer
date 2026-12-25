// VALID-LINKS-S16/S17 on the page: the agreement on the prose in the memory dialog (runs.js, run-readiness.js) and with
// «Залишити попередню пам'ять» (link-decision.js). `node prose_approval.mjs <scenario>`; tests/web/test_prose_approval_ui.py.
import {installDialogFixture} from './dialog-fixture.mjs';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const base=new URL('../../../src/storygen/web/static/',import.meta.url);
const scenario=process.argv[2];
class Element{
  constructor(){this.children=[];this.dataset={};this.disabled=false;this.value='';this.checked=false;this.textContent=''}
  append(...items){this.children.push(...items)}
  setAttribute(){} addEventListener(){} replaceChildren(...items){this.children=items} focus(){}
  closest(){return null} querySelector(){return null} querySelectorAll(){return []}
}
const elements=new Map();
globalThis.document={querySelector:key=>{if(!elements.has(key))elements.set(key,new Element());return elements.get(key)},querySelectorAll:()=>[],createElement:()=>new Element(),addEventListener(){},dispatchEvent(){}};
globalThis.setInterval=()=>0;
globalThis.CustomEvent=class{constructor(type,options){this.type=type;this.detail=options?.detail}};
const storage=()=>{const items=new Map();return {getItem:key=>items.get(key)??null,setItem:(key,value)=>items.set(key,value),removeItem:key=>items.delete(key)}};
globalThis.localStorage=storage();globalThis.sessionStorage=storage();
const prompts=[];let answer=true;
globalThis.confirm=text=>{prompts.push(text);return answer};
installDialogFixture(globalThis.document);

const SEEN='a'.repeat(64),LATER='b'.repeat(64),MEMORY='c'.repeat(64),REVIEW='d'.repeat(64);
const AGREED={fingerprint:SEEN,invalidation_marker:7};
const operation=(extra={})=>({ready:true,calls:1,roles:{memory:{provider:'local',model:'fake'}},warnings:[],...extra});
const asked={fingerprint:SEEN,prose_version_id:'p'};
const server={operation:operation({prose_approval:asked}),refusal:null};
const posts=[],notices=[],log=[];
const scene={id:'c',title:'Сцена',heads:{prose:'p',memory:'m'}};
const links={prose:{status:'unchecked',fingerprint:SEEN,invalidation_marker:7},memory:{status:'unchecked',fingerprint:MEMORY}};
const state={storyId:'s',scene,view:{scenes:[scene,{id:'z',title:'Перша',heads:{prose:'pz'}}],material_status:{c:{links}}},mode:'prose',bufferEpoch:1,dirty:false,saving:false,workspaceRuns:[]};
globalThis.fixture={state,refresh:async()=>{log.push('refresh')},selectScene:async target=>{state.scene=target},loadBuffer(){},textEditor:{onInput(){}},
  notice:text=>notices.push(text),json:(method,body)=>({method,body}),api:async(url,options)=>{
    if(url.includes('/readiness'))return {operations:{memory:server.operation}};
    if(url.endsWith('/runs')&&url!=='/api/runs')return {runs:[]};
    if(url.endsWith('/audit/preview'))return {ready:false};
    posts.push([url,options.body]);log.push('post');
    return server.refusal?Promise.reject(server.refusal):{id:'r',state:'queued'};
  }};
const load=async(name,...replacements)=>{
  let source=readFileSync(new URL(name,base),'utf8').replaceAll('\r\n','\n');
  for(const [from,to] of replacements){assert.ok(source.includes(from),from);source=source.replace(from,to)}
  source=source.replace(/from '(\.\/[^']+)'/g,(_,path)=>'from '+JSON.stringify(new URL(path,base).href));
  return import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
};
const API="import {api,json,notice} from './api.js';",API_FIXTURE='const {api,json,notice}=globalThis.fixture;';
await load('runs.js',
  ["import {state,refresh,loadBuffer,textEditor} from './editor.js';",'const {state,refresh,loadBuffer,textEditor}=globalThis.fixture;'],
  [API,API_FIXTURE],["import {acceptedContinuation} from './acceptance.js';",'const acceptedContinuation=()=>null;'],
  ['await follow(run,{reveal:true,scroll:!options.primary});return active;','return run;']);
const {invokeWorkspaceCommand}=await import(new URL('workspace-commands.js',base));
const {setLocale,t}=await import(new URL('i18n.js',base));
const {seenProse}=await import(new URL('prose-approval.js',base));
const memory=options=>invokeWorkspaceCommand('run',{mode:'stage',stage:'memory',...options});
const primary=()=>memory({primary:true});
// The panel's handlers are private to the module: the two under test are exported for this file only.
const panel=()=>load('link-decision.js',["import {state,refresh,selectScene} from './editor.js';",'const {state,refresh,selectScene}=globalThis.fixture;'],
  ["const host=document.querySelector('#scene-consistency');",'const host=null;'],[API,API_FIXTURE],['async function decide(action){','export async function decide(action){'],['async function createMemory(','export async function createMemory(']);
const kept={type:'approve',link:'memory',fingerprint:MEMORY,marker:'m1'};
const UK='Погоджуючись, ви підтверджуєте, що проза відповідає завданню сцени.',EN='By agreeing, you confirm that the prose matches the scene brief.';
const agreements=()=>posts.map(([,body])=>body.prose_approval);

const scenarios={
  async primary_asks(){
    await primary();
    assert.deepEqual(prompts,['Заплановано до 1 модельних викликів.\nmemory: local / fake\n'+UK+'\nЗапустити?']);
    assert.deepEqual(agreements(),[AGREED]);
    assert.equal('prose_approval' in posts[0][1].request,false);
    assert.deepEqual(log,['post','refresh']);
  },
  async english(){
    setLocale('en');await primary();
    assert.deepEqual(prompts,['Up to 1 model calls planned.\nmemory: local / fake\n'+EN+'\nStart?']);
  },
  async primary_silent(){
    server.operation=operation();await primary();
    assert.deepEqual([prompts,agreements(),log],[[],[undefined],['post']]);
  },
  async decline(){
    answer=false;await primary();
    assert.deepEqual([prompts.length,posts],[1,[]]);
  },
  async both_consents(){
    server.operation=operation({prose_approval:asked,memory_review:{fingerprint:REVIEW,memory_scene_number:2,changed_version_count:1,changed_text_count:0,risk:false}});
    await primary();
    assert.deepEqual(prompts,["Використати пам’ять сцени 2?\nВерсії джерел відрізняються: 1. Тексти справді змінено: 0.\n\nІсторичні джерела й цитати залишаться незмінними. Тексти попередніх сцен дослівно збігаються; актуальність залежностей не підтверджена. Продовжити з цією пам’яттю?\n\nЗаплановано до 1 модельних викликів.\nmemory: local / fake\n"
      +UK+'\nЗапустити?']);
    assert.deepEqual([posts[0][1].request.memory_approval,agreements()],[REVIEW,[AGREED]]);
  },
  async other_prose_on_the_server(){
    server.operation=operation({prose_approval:{...asked,prose_version_id:'p2'}});
    await assert.rejects(primary(),{message:t('prose_approval.changed')});
    assert.deepEqual([prompts,log],[[],['refresh']]);
  },
  async other_brief_on_the_server(){
    server.operation=operation({prose_approval:{...asked,fingerprint:LATER}});
    await assert.rejects(primary(),{message:t('prose_approval.changed')});
    assert.deepEqual([prompts,log],[[],['refresh']]);
  },
  async view_newer_than_the_text(){
    // The view was refreshed under the editor, which still shows the older prose.
    state.view.scenes=[{...scene,heads:{...scene.heads,prose:'p2'}}];links.prose.fingerprint=LATER;
    server.operation=operation({prose_approval:{fingerprint:LATER,prose_version_id:'p2'}});
    await assert.rejects(primary(),{message:t('prose_approval.changed')});
    await (await panel()).decide(kept);
    assert.deepEqual([prompts,posts,notices],[[],[],[t('prose_approval.changed')]]);
  },
  async refused(){
    server.refusal=Object.assign(new Error('Зв’язок сцени змінився; оновіть сторінку'),{status:409});
    await assert.rejects(primary(),{message:server.refusal.message});
    assert.deepEqual(log,['post','refresh']);
  },
  async another_scene(){
    // «Створити пам'ять» of the previous scene opens it: the usual dialog, no agreement on a prose nobody has read.
    await (await panel()).createMemory('z',{mode:'stage',stage:'memory'});
    assert.deepEqual(prompts,['Заплановано до 1 модельних викликів.\nmemory: local / fake\nЗапустити?']);
    assert.deepEqual([posts[0][1].request.scene_id,agreements()],['z',[undefined]]);
  },
  async open_scene(){
    await (await panel()).createMemory('c',{mode:'stage',stage:'memory'});
    assert.deepEqual([prompts.length,agreements()],[1,[AGREED]]);
  },
  async keep_asks(){
    await (await panel()).decide(kept);
    assert.deepEqual(prompts,['Погоджуючись, ви підтверджуєте, що проза відповідає завданню сцени, а попередня пам’ять — прозі.']);
    assert.deepEqual(posts,[['/api/scenes/c/links/memory/decision',{action:'approve',fingerprint:MEMORY,decision_marker:'m1',prose_approval:AGREED}]]);
  },
  async keep_english(){
    setLocale('en');await (await panel()).decide(kept);
    assert.deepEqual(prompts,['By agreeing, you confirm that the prose matches the scene brief and the previous memory matches the prose.']);
  },
  async keep_decline(){
    answer=false;await (await panel()).decide(kept);
    assert.deepEqual([prompts.length,posts,notices],[1,[],[]]);
  },
  async keep_unsaved_text(){
    // The author reads the unsaved text; the server would confirm the saved one.
    const {decide}=await panel();
    state.dirty=true;await decide(kept);
    state.dirty=false;state.saving=true;await decide(kept);
    assert.deepEqual([prompts,posts,notices],[[],[],[t('m_a4c2e86ecc1a'),t('m_cbac60d6d919')]]);
  },
  async keep_decided_prose(){
    links.prose={status:'discrepancy',fingerprint:SEEN};await (await panel()).decide(kept);
    assert.deepEqual([prompts,posts[0][1]],[[],{action:'approve',fingerprint:MEMORY,decision_marker:'m1'}]);
  },
  async approve_prose_itself(){
    await (await panel()).decide({type:'approve',link:'prose',fingerprint:SEEN,marker:'p1'});
    assert.deepEqual([prompts,posts[0][1]],[[],{action:'approve',fingerprint:SEEN,decision_marker:'p1'}]);
  },
  async nothing_seen(){
    assert.equal(seenProse({scene:null,view:null}),null);
    assert.equal(seenProse({scene,view:{scenes:[],material_status:{c:{links}}}}),null);
  },
};
await scenarios[scenario]();
console.log(`prose approval passed (${scenario})`);
