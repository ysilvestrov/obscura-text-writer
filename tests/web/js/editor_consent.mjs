// The editor behind a stopped memory carry: the consent dialog (run-readiness.js) and the start request (runs.js).
// `node editor_consent.mjs <scenario>`; tests/web/test_editor_consent_ui.py runs each scenario alone.
import {installDialogFixture} from './dialog-fixture.mjs';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const base=new URL('../../../src/storygen/web/static/',import.meta.url);
const scenario=process.argv[2];
class Element{
  constructor(){this.children=[];this.dataset={};this.disabled=false;this.value='';this.checked=false;this.textContent=''}
  append(...items){this.children.push(...items)}
  setAttribute(){} addEventListener(){} replaceChildren(...items){this.children=items}
  closest(){return null} querySelectorAll(){return []}
}
const elements=new Map();
globalThis.document={querySelector:key=>{if(!elements.has(key))elements.set(key,new Element());return elements.get(key)},querySelectorAll:()=>[],createElement:()=>new Element(),addEventListener(){},dispatchEvent(){}};
globalThis.setInterval=()=>0;
globalThis.CustomEvent=class{constructor(type,options){this.type=type;this.detail=options?.detail}};
const storage=()=>{const items=new Map();return {getItem:key=>items.get(key)??null,setItem:(key,value)=>items.set(key,value),removeItem:key=>items.delete(key)}};
globalThis.localStorage=storage();globalThis.sessionStorage=storage();
const prompts=[];let answer=()=>true;
globalThis.confirm=text=>{prompts.push(text);return answer()};
installDialogFixture(globalThis.document);

const SHOWN='a'.repeat(64),LATER='b'.repeat(64);
const review=fingerprint=>({fingerprint,memory_scene_number:12,changed_version_count:3,changed_text_count:1,risk:true});
// The server's preview of an edit loop behind the stop, with the warning it really sends.
const stopped=fingerprint=>({ready:false,can_confirm:true,reason:'Попередня пам’ять потребує авторського підтвердження',calls:2,edit_pass_limit:2,
  roles:{editor:{provider:'local',model:'fake'}},warnings:['Джерело: чернетка.'],cost:{per_call_usd:null,total_usd:null,reason:null},
  memory_review:review(fingerprint),carry_blocked_scene:'Ранок біля річки'});
const plain=()=>({ready:true,calls:2,edit_pass_limit:2,roles:{editor:{provider:'local',model:'fake'}},warnings:[]});
const server={operation:stopped(SHOWN),refusal:null};
const posts=[],previews=[];
const state={storyId:'s',scene:{id:'c',heads:{draft:'d'}},mode:'draft',bufferEpoch:1,dirty:false,saving:false,workspaceRuns:[]};
globalThis.fixture={state,refresh:async()=>{},loadBuffer(){},textEditor:{onInput(){}},notice(){},json:(method,body)=>({method,body}),api:async(url,options)=>{
  if(url.includes('/readiness'))previews.push(new URL(url,'http://obscura').searchParams);
  if(url.includes('/readiness'))return {operations:{edit_loop:server.operation,scene:server.operation,remaining:server.operation}};
  if(url.endsWith('/runs')&&url!=='/api/runs')return {runs:[]};
  assert.equal(url,'/api/runs');
  posts.push(options.body.request);
  return server.refusal?Promise.reject(server.refusal):{id:'r',state:'queued'};
}};
let source=readFileSync(new URL('runs.js',base),'utf8')
 .replace("import {state,refresh,loadBuffer,textEditor} from './editor.js';","const {state,refresh,loadBuffer,textEditor}=globalThis.fixture;")
 .replace("import {api,json,notice} from './api.js';","const {api,json,notice}=globalThis.fixture;")
 .replace("import {acceptedContinuation} from './acceptance.js';","const acceptedContinuation=()=>null;")
 .replace('await follow(run,{reveal:true,scroll:!options.primary});return active;','return run;');
source=source.replace(/from '(\.\/[^']+)'/g,(_,path)=>'from '+JSON.stringify(new URL(path,base).href));
await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const {invokeWorkspaceCommand}=await import(new URL('workspace-commands.js',base));
const {confirmationText,editorLoopOperation}=await import(new URL('run-readiness.js',base));
const {setLocale,diagnostic}=await import(new URL('i18n.js',base));
const run=options=>invokeWorkspaceCommand('run',options);

const UK='Перенос пам’яті зупинився на сцені «Ранок біля річки». Редактор візьме стару пам’ять сцени 12: зміни в ранніх сценах він може не врахувати. Версії джерел відрізняються: 3. Тексти справді змінено: 1.\n'
  +'Редагуйте від останньої сцени до першої: прийняті правки роблять чернетки пізніших сцен застарілими.\n\n'
  +'Заплановано до 2 модельних викликів.\neditor: local / fake\nПопередження:\nДжерело: чернетка.\n'
  +'Окрема робоча копія; один підсумковий перегляд для кожної сцени. Поточні тексти не зміняться до прийняття.\n'
  +'Без оплати провайдеру за виклики.\nЗапустити?';
const EN='The memory carry stopped at scene “Ранок біля річки”. The editor will use the old memory of scene 12: it may not take changes in earlier scenes into account. Different source versions: 3. Actually changed texts: 1.\n'
  +'Edit from the last scene to the first: accepted edits make the drafts of later scenes outdated.\n\n'
  +'Up to 2 model calls planned.\neditor: local / fake\nWarnings:\nSource: draft.\n'
  +'A separate working copy; one combined review per scene. Current texts remain unchanged until acceptance.\n'
  +'No provider charge for these calls.\nStart?';

const scenarios={
  text_uk(){assert.equal(confirmationText(editorLoopOperation(stopped(SHOWN))),UK)},
  text_en(){
    setLocale('en');
    assert.equal(confirmationText(editorLoopOperation(stopped(SHOWN))),EN);
    assert.equal(confirmationText({...plain(),warnings:['Джерело: поточна проза.']}),
      'Up to 2 model calls planned.\neditor: local / fake\nWarnings:\nSource: current prose.\nStart?');
  },
  text_memory(){
    // The memory stage has no stop scene: its consent is the one it had.
    const {carry_blocked_scene,...memory}=stopped(SHOWN);
    assert.equal(confirmationText({...memory,warnings:[],cost:undefined}),
      'Використати пам’ять сцени 12?\nВерсії джерел відрізняються: 3. Тексти справді змінено: 1.\n\n'
      +'Історичні джерела й цитати залишаться незмінними. Факти можуть не відповідати поточній прозі. Підтвердити їх використання для цього оновлення?\n\n'
      +'Заплановано до 2 модельних викликів.\neditor: local / fake\nЗапустити?');
  },
  async same_dialog(){
    // The main action and the runs panel ask the same question and send the same consent.
    await run({mode:'edit_loop',primary:true,editor_source_head:'draft',editor_source_version_id:'d'});
    await run({mode:'edit_loop'});
    assert.deepEqual(prompts,[UK,UK]);
    assert.deepEqual(posts.map(post=>[post.mode,post.memory_approval,post.editor_source_head]),[['edit_loop',SHOWN,'draft'],['edit_loop',SHOWN,'draft']]);
  },
  async prose_button(){
    // «Редагувати поточну прозу» (workspace-route.js, #workspace-edit-prose) starts the loop with these options, not as the
    // main action: the same question, and the current prose as the source of the preview and of the run.
    Object.assign(state,{mode:'prose',scene:{id:'c',heads:{draft:'d',prose:'p'}}});
    server.operation={...stopped(SHOWN),warnings:['Джерело: поточна проза.']};
    previews.length=0;
    await run({mode:'edit_loop',editor_source_head:'prose',editor_source_version_id:'p'});
    assert.deepEqual(prompts,[UK.replace('Джерело: чернетка.','Джерело: поточна проза.')]);
    assert.deepEqual(previews.map(query=>[query.get('operation'),query.get('editor_source_head'),query.get('editor_source_version_id')]),[['edit_loop','prose','p']]);
    assert.deepEqual(posts.map(post=>[post.mode,post.memory_approval,post.editor_source_head,post.editor_source_version_id]),[['edit_loop',SHOWN,'prose','p']]);
  },
  refusal_en(){
    // The notice translates the server's refusal of a consent for other data (api.js::notice).
    setLocale('en');
    assert.equal(diagnostic('Некоректні дані: Дані змінилися після підтвердження пам’яті; перегляньте їх заново'),
      'Invalid data: Data changed after memory approval; review it again');
  },
  async decline(){
    answer=()=>false;
    await run({mode:'edit_loop',primary:true});
    assert.deepEqual([prompts.length,posts.length],[1,0]);
  },
  async shown_fingerprint(){
    // The memory changes while the dialog is open: the refused request carries the consent the author gave, the page drops
    // the preview it had, and the next press asks again.
    answer=()=>{server.operation=stopped(LATER);return true};
    server.refusal=Object.assign(new Error('Некоректні дані: Дані змінилися'),{status:400});
    await assert.rejects(run({mode:'edit_loop',primary:true}),/Дані змінилися/);
    assert.deepEqual([posts.map(post=>post.memory_approval),state.workspaceReadiness],[[SHOWN],null]);
    server.refusal=null;
    await run({mode:'edit_loop',primary:true});
    assert.deepEqual([prompts.length,posts.map(post=>post.memory_approval)],[2,[SHOWN,LATER]]);
  },
  async no_review(){
    server.operation=plain();
    await run({mode:'edit_loop',primary:true});
    assert.deepEqual([prompts.length,posts.length,'memory_approval' in posts[0]],[0,1,false]);
  },
  async other_modes(){
    await run({mode:'scene'});
    await run({mode:'remaining'});
    assert.deepEqual(posts.map(post=>[post.mode,'memory_approval' in post]),[['scene',false],['remaining',false]]);
  },
};
await scenarios[scenario]();
console.log(`editor consent passed (${scenario})`);
