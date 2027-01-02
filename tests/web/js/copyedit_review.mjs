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
const {mountCopyeditReview}=await import(pathToFileURL(root+'/src/storygen/web/static/copyedits.js'));
const host=new Element('div'),state={scene:{id:'s'},dirty:false,saving:false,bufferEpoch:0};
let body,applied=0,refreshed=0;const messages=[];
const preview={attempt_id:'a',original:'<script>old</script>',edits:[{original:'old',replacement:'new',category:'grammar',context_before:'<script>',context_after:'</script>'}],
  preview:'<script>new</script>',proposal_fingerprint:'hash',expected_revision:7,decisions:[],can_apply:true,reason:null};
const api=async(url,options)=>{
  if(options?.method==='POST'){body=JSON.parse(options.body);return {version:{id:'v'},scene:{id:'s',revision:8}}}
  if(url.endsWith('/copyedits'))return {attempts:[{id:'a',created_at:'2026-10-21',state:'needs_review'}]};
  return preview;
};
const component=mountCopyeditReview({host,state,api,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:(...m)=>messages.push(m),onApplied:async()=>{applied++}});
await component.reload();
const all=()=>{const result=[];function walk(e){result.push(e);for(const c of e.children||[])walk(c)}walk(host);return result};
const apply=()=>all().find(e=>e.tagName==='button'&&e.textContent==='Застосувати вибрані правки');
assert.equal(apply().disabled,false);
assert.ok(all().some(e=>e.textContent==='old'));
const sentenceRows=all().filter(e=>e.className==='copyedit-sentence');
assert.equal(sentenceRows.length,2);
assert.deepEqual(sentenceRows[0].children.map(e=>e.textContent),['Було: ','<script>','old','</script>']);
assert.deepEqual(sentenceRows[1].children.map(e=>e.textContent),['Стало: ','<script>','new','</script>']);
assert.equal(sentenceRows[0].children[2].tagName,'del');
assert.equal(sentenceRows[1].children[2].tagName,'ins');
all().find(e=>e.tagName==='input').checked=false;
await apply().onclick();
assert.deepEqual(body,{expected_revision:7,proposal_fingerprint:'hash',selected_indices:[]});
assert.equal(applied,1);
state.dirty=true;component.updateAvailability();assert.equal(apply().disabled,true);
await apply().onclick();assert.equal(applied,1,'Programmatic click may not bypass dirty guard');
state.dirty=false;state.characterDirty=true;component.updateAvailability();assert.equal(apply().disabled,true);
state.characterDirty=false;component.updateAvailability();
preview.can_apply=false;preview.reason='Джерела змінилися';await component.reload();
assert.equal(apply().disabled,true);
assert.ok(all().some(e=>e.textContent==='Джерела змінилися'));
state.scene=null;await component.reload();assert.equal(apply().disabled,true);

// Changing the proposal must disable publication immediately, before B arrives.
const secondHost=new Element('div'),secondState={scene:{id:'s'},dirty:false,saving:false,bufferEpoch:0};
let resolveB,postCount=0;
const pendingB=new Promise(resolve=>{resolveB=resolve});
const secondApi=async(url,options)=>{
  if(options){postCount++;return {version:{id:'v'},scene:{id:'s'}}}
  if(url.endsWith('/copyedits'))return {attempts:[{id:'b',created_at:'2026-10-20',state:'completed'},{id:'a',created_at:'2026-10-21',state:'completed'}]};
  if(url.endsWith('/b'))return pendingB;
  return {...preview,attempt_id:'a',can_apply:true};
};
const second=mountCopyeditReview({host:secondHost,state:secondState,api:secondApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{}});
await second.reload();
function descendants(node){return [node,...(node.children||[]).flatMap(descendants)]}
const secondSelect=descendants(secondHost).find(e=>e.tagName==='select');
const secondApply=descendants(secondHost).find(e=>e.tagName==='button'&&e.textContent==='Застосувати вибрані правки');
assert.equal(secondApply.disabled,false);
secondSelect.value='b';const loading=secondSelect.onchange();
assert.equal(secondApply.disabled,true,'Selection change must block old proposal publication before fetch resolves');
await secondApply.onclick();assert.equal(postCount,0);
resolveB({...preview,attempt_id:'b',can_apply:true,proposal_fingerprint:'hash-b'});
await loading;assert.equal(secondApply.disabled,false);

// Program-built diffs start with nothing selected; advice refresh cannot accept edits.
const diffHost=new Element('div');
const diffData={...preview,protocol_version:2,attempt_id:'d',can_apply:true,proposal_fingerprint:'diff',default_selected_indices:[],decisions:[],can_classify:true,classification_history:[],warnings:['full-warning']};
let selectedBody,delayPreview=false,resolvePreview;
const delayedPreview=new Promise(resolve=>{resolvePreview=resolve});
const diffApi=async(url,options)=>{
  if(url.includes('/new/')&&url.endsWith('/copyedits'))return {attempts:[]};
  if(url.endsWith('/selection-preview')){selectedBody=JSON.parse(options.body);return delayPreview?delayedPreview:{text:'assembled',warnings:['selected-warning']}}
  if(url.endsWith('/copyedits'))return {attempts:[{id:'d',created_at:'2026-10-21',state:'needs_review'}]};
  return diffData;
};
const diffState={scene:{id:'s'},dirty:false,saving:false};
let diffAvailability=null;
const diffPanel=mountCopyeditReview({host:diffHost,state:diffState,api:diffApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{},onAvailability:value=>{diffAvailability=value}});
await diffPanel.reload();
const diffNodes=()=>descendants(diffHost);
const diffCheck=()=>diffNodes().find(e=>e.tagName==='input');
const diffApply=()=>diffNodes().find(e=>e.tagName==='button'&&e.textContent==='Застосувати вибрані правки');
assert.equal(diffCheck().checked,false);
const diffShow=()=>diffNodes().find(e=>e.tagName==='button'&&e.textContent==='Переглянути виправлений текст');
diffCheck().checked=true;diffCheck().onchange();assert.equal(diffApply().disabled,true);
// R20-WORKSPACE-S09: until the assembled text is previewed, the preview is the highlighted step.
assert.equal(diffShow().className,'');assert.equal(diffAvailability.ready,false);
await diffShow().onclick();
assert.deepEqual(selectedBody.selected_indices,[0]);assert.equal(diffApply().disabled,false);
assert.equal(diffShow().className,'secondary');assert.equal(diffAvailability.ready,true);
diffCheck().checked=false;diffCheck().onchange();assert.equal(diffShow().className,'');
diffCheck().checked=true;diffCheck().onchange();await diffShow().onclick();assert.equal(diffShow().className,'secondary');
diffData.classification={changes:[{index:0,category:'meaning',assessment:'uncertain',explanation:'<script>advice</script>'}]};
await diffPanel.reload();assert.equal(diffCheck().checked,true);
assert.ok(diffNodes().some(e=>e.textContent.includes('<script>advice</script>')));
assert.ok(diffNodes().some(e=>e.textContent==='selected-warning'));
delayPreview=true;
const late=diffNodes().find(e=>e.tagName==='button'&&e.textContent==='Переглянути виправлений текст').onclick();
diffState.scene={id:'new'};await diffPanel.reload();
resolvePreview({text:'STALE TEXT FROM PREVIOUS SCENE',warnings:[]});await late;
assert.ok(!diffNodes().some(e=>e.textContent.includes('STALE TEXT FROM PREVIOUS SCENE')));
assert.ok(!diffNodes().some(e=>e.tagName==='pre'&&e.textContent==='assembled'));
assert.equal(diffApply().disabled,true);

// Empty model proposals are distinct from the author's empty subset selection.
for(const protocol_version of [1,2]){
  const emptyHost=new Element('div');let emptyPosts=0;
  const emptyApi=async(url,options)=>{
    if(options){emptyPosts++;throw new Error('Must not publish empty model response')}
    if(url.endsWith('/copyedits'))return {attempts:[{id:'empty',created_at:'2026-10-21',state:'needs_review'}]};
    return {...preview,attempt_id:'empty',protocol_version,edits:[],has_changes:false,can_apply:false,reason:'Стиліст не запропонував змін',decisions:[]};
  };
  const emptyPanel=mountCopyeditReview({host:emptyHost,state:{scene:{id:'s'}},api:emptyApi,json:()=>({}),notice:()=>{},onApplied:async()=>{}});
  await emptyPanel.reload();
  const nodes=descendants(emptyHost),accept=nodes.find(e=>e.textContent==='Застосувати вибрані правки');
  assert.equal(accept.hidden,true);assert.equal(accept.disabled,true);
  assert.ok(nodes.some(e=>e.textContent==='Прийняття недоступне; поточний текст не змінено.'));
  await accept.onclick();assert.equal(emptyPosts,0);
  const {setLocale}=await import(pathToFileURL(root+'/src/storygen/web/static/i18n.js'));
  const caption=nodes.find(e=>e.tagName==='option');
  setLocale('en');assert.equal(caption.textContent,'2026-10-21 · no changes');
  setLocale('uk');assert.equal(caption.textContent,'2026-10-21 · без змін');
  setLocale('en');assert.equal(caption.textContent,'2026-10-21 · no changes');
  setLocale('uk');
}

// One sentence may contain distant dependent changes: one checkbox, raw indices preserved.
const groupedHost=new Element('div'),groupedState={scene:{id:'s'},dirty:false};
let groupedBody,groupedApplied=0;
const groupedPreview={...preview,protocol_version:2,can_apply:true,reason:null,decisions:[],default_selected_indices:[],
  original:'Вона йшов до дома.',preview:'Вона йшла додому.',
  edits:[{original:'йшов',replacement:'йшла',category:'grammar'},{original:'до дома',replacement:'додому',category:'wording'}],
  groups:[{indices:[0,1],category:'mixed',before_parts:[{text:'Вона ',changed:false},{text:'йшов',changed:true},{text:' ',changed:false},{text:'до дома',changed:true},{text:'.',changed:false}],after_parts:[{text:'Вона ',changed:false},{text:'йшла',changed:true},{text:' ',changed:false},{text:'додому',changed:true},{text:'.',changed:false}]}]};
const groupedApi=async(url,options)=>{
  if(options){groupedBody=JSON.parse(options.body);return url.endsWith('/selection-preview')?{text:groupedPreview.preview,warnings:[]}:{version:{id:'v'},scene:{id:'s'}}}
  if(url.endsWith('/copyedits'))return {attempts:[{id:'a',created_at:'2026-10-22',state:'needs_review'}]};
  return groupedPreview;
};
const groupedPanel=mountCopyeditReview({host:groupedHost,state:groupedState,api:groupedApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{groupedApplied++}});
await groupedPanel.reload();
let groupNodes=descendants(groupedHost),groupInputs=groupNodes.filter(e=>e.tagName==='input');
assert.equal(groupInputs.length,1);
const groupedLines=groupNodes.filter(e=>e.className==='copyedit-sentence');
assert.equal(groupedLines[0].children.filter(e=>e.tagName==='del').length,2);
assert.equal(groupedLines[1].children.filter(e=>e.tagName==='ins').length,2);
assert.ok(groupedLines[0].children.some(e=>e.tagName==='span'&&e.textContent==='Вона '));
groupInputs[0].checked=true;groupInputs[0].onchange();
await groupNodes.find(e=>e.textContent==='Переглянути виправлений текст').onclick();
assert.deepEqual(groupedBody.selected_indices,[0,1]);
await groupNodes.find(e=>e.textContent==='Застосувати вибрані правки').onclick();
assert.deepEqual(groupedBody.selected_indices,[0,1]);assert.equal(groupedApplied,1);

// DRAFT-CHAIN: a proposal the chain accepted says so; the author's own decision over it does not.
const autoShown=async decisions=>{
  const autoHost=new Element('div'),autoPanel=mountCopyeditReview({host:autoHost,state:groupedState,api:async(url,options)=>url.endsWith('/copyedits')?groupedApi(url,options):{...groupedPreview,decisions},json:()=>({}),notice:()=>{},onApplied:async()=>{}});
  await autoPanel.reload();
  return descendants(autoHost).filter(e=>e.textContent==='Прийнято автоматично'&&!e.hidden).length;
};
const byChain={selected_indices:[0,1],mode:'auto'},byAuthor={selected_indices:[0],mode:'manual'};
assert.deepEqual([await autoShown([byChain]),await autoShown([byChain,byAuthor]),await autoShown([])],[1,0,0]);

// DRAFT-CHAIN-S01: the page may read the proposal just before the chain accepts it. The next read shows that decision, not
// the empty boxes of the first one; without a new decision the author's own boxes stay, and so does an open field.
{
  const host=new Element('div'),chainState={scene:{id:'s'},dirty:false};let decisions=[];
  const panel=mountCopyeditReview({host,state:chainState,api:async(url,options)=>url.endsWith('/copyedits')?groupedApi(url,options):{...groupedPreview,decisions},json:()=>({}),notice:()=>{},onApplied:async()=>{}});
  const nodes=()=>descendants(host),box=()=>nodes().find(e=>e.tagName==='input');
  const shown=()=>[box().checked,nodes().filter(e=>e.textContent==='Прийнято автоматично'&&!e.hidden).length];
  await panel.reload();assert.deepEqual(shown(),[false,0]);
  decisions=[byChain];await panel.reload();assert.deepEqual(shown(),[true,1]);
  box().checked=false;box().onchange();await panel.reload();assert.deepEqual(shown(),[false,1]);
}
{
  const host=new Element('div');let decisions=[];
  const panel=mountCopyeditReview({host,state:{scene:{id:'s'},dirty:false},api:async(url,options)=>url.endsWith('/copyedits')?groupedApi(url,options):{...groupedPreview,decisions},json:()=>({}),notice:()=>{},onApplied:async()=>{}});
  const field=()=>descendants(host).find(e=>e.tagName==='textarea');
  await panel.reload();
  descendants(host).find(e=>e.className==='copyedit-icon-button').onclick();
  field().value='Вона пішла.';field().oninput();
  decisions=[byChain];await panel.reload();assert.equal(field().value,'Вона пішла.');
}

// Historical partial acceptance stays visible but cannot be silently expanded or republished.
groupedPreview.decisions=[{selected_indices:[0]}];
const historicalHost=new Element('div'),historicalPanel=mountCopyeditReview({host:historicalHost,state:groupedState,api:groupedApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{}});
await historicalPanel.reload();
groupNodes=descendants(historicalHost);groupInputs=groupNodes.filter(e=>e.tagName==='input');
assert.equal(groupInputs[0].indeterminate,true);
assert.equal(groupNodes.find(e=>e.textContent==='Застосувати вибрані правки').disabled,true);
await historicalPanel.reload();
assert.equal(descendants(historicalHost).find(e=>e.tagName==='input').indeterminate,true);
// A new editing pass becomes the selected proposal; a manual choice of an older pass survives a plain reload.
{
  const passHost=new Element('div'),passState={scene:{id:'p'},dirty:false,saving:false,bufferEpoch:0};
  const attempts=[{id:'a1',created_at:'2026-11-11T13:19:50',state:'completed'}];
  const passApi=async url=>url.endsWith('/copyedits')?{attempts:[...attempts]}:{...preview,attempt_id:url.split('/').at(-1)};
  const passes=mountCopyeditReview({host:passHost,state:passState,api:passApi,json:()=>({}),notice:()=>{},onApplied:async()=>{}});
  const picker=()=>descendants(passHost).find(e=>e.tagName==='select');
  await passes.reload();assert.equal(picker().value,'a1');
  attempts.push({id:'a2',created_at:'2026-11-12T18:34:56',state:'needs_review'});
  await passes.reload();assert.equal(picker().value,'a2','a new pass replaces the previously shown one');
  picker().value='a1';await passes.reload();assert.equal(picker().value,'a1','an older pass chosen by the author stays selected');
  passState.scene={id:'q'};await passes.reload();assert.equal(picker().value,'a2','another scene starts from its latest pass');
}
// EDIT-SENTENCE-GROUPS-S04: "select all" in a split rewrite sentence refreshes the «Вийде так» line too.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const splitHost=new Element('div'),splitState={scene:{id:'r'},dirty:false,saving:false,bufferEpoch:0};
  const splitPreview={...groupedPreview,attempt_id:'r1',location:'inside',decisions:[{selected_indices:[],split_groups:[0]}],
    groups:[{...groupedPreview.groups[0],location:'inside',units:[[0],[1]],
      before_parts:groupedPreview.groups[0].before_parts.map((part,i)=>part.changed?{...part,index:i===1?0:1}:part),
      after_parts:groupedPreview.groups[0].after_parts.map((part,i)=>part.changed?{...part,index:i===1?0:1}:part)}]};
  const splitApi=async url=>url.endsWith('/rewrites')?{attempts:[{id:'r1',created_at:'2026-11-25T10:00:00',state:'needs_review'}]}:splitPreview;
  const panel=mountChangeReview({host:splitHost,state:splitState,api:splitApi,json:()=>({}),notice:()=>{},onApplied:async()=>{},adapter:{kind:'rewrite'}});
  await panel.reload();
  const nodes=()=>descendants(splitHost);
  const result=()=>nodes().find(e=>e['data-split-result']==='').textContent;
  assert.equal(nodes().filter(e=>e.tagName==='input').length,2,'the last decision restores the split view');
  assert.equal(result(),'Вийде так: Вона йшов до дома.');
  nodes().find(e=>e['data-review-select-all']==='').onclick();
  assert.equal(result(),'Вийде так: Вона йшла додому.');
}
// WORKSPACE-TRANSITION: while the panel is blocked (its material loads or failed to load) no control of it answers.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const blockedHost=new Element('div');let blocked='Матеріал завантажується';
  const blockedApi=async url=>url.endsWith('/rewrites')?{attempts:[{id:'r1',created_at:'2026-11-25T10:00:00',state:'needs_review'}]}:{...groupedPreview,attempt_id:'r1',location:'inside'};
  const panel=mountChangeReview({host:blockedHost,state:{scene:{id:'r'},dirty:false,saving:false,bufferEpoch:0},api:blockedApi,json:()=>({}),notice:()=>{},onApplied:async()=>{},adapter:{kind:'rewrite',blocked:()=>blocked}});
  await panel.reload();
  const picker=descendants(blockedHost).find(e=>e.tagName==='select'),open=descendants(blockedHost).find(e=>e.textContent==='Оновити перегляд');
  assert.deepEqual([picker.disabled,open.disabled],[true,true]);
  blocked='';panel.updateAvailability();
  assert.deepEqual([picker.disabled,open.disabled],[false,false]);
}
// EDIT-SENTENCE-GROUPS-S06: the author's own sentence replaces the group's proposal and travels as author_variants.
{
  const variantHost=new Element('div'),variantState={scene:{id:'s'},dirty:false,saving:false,bufferEpoch:0};
  const bodies=[],notices=[];let reply={version:{id:'m'},editor_version:{id:'v'},scene:{id:'s'}};
  const variantPreview={...groupedPreview,decisions:[],default_selected_indices:[]};
  const variantApi=async(url,options)=>{
    if(options){const sent=JSON.parse(options.body);bodies.push([url,sent]);return url.endsWith('/selection-preview')?{text:'Вона пішла додому.',warnings:[]}:reply}
    if(url.endsWith('/copyedits'))return {attempts:[{id:'a',created_at:'2026-12-18',state:'needs_review'}]};
    return variantPreview;
  };
  const panel=mountCopyeditReview({host:variantHost,state:variantState,api:variantApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:(...m)=>notices.push(m),onApplied:async()=>{}});
  await panel.reload();
  const nodes=()=>descendants(variantHost);
  // Text buttons by their text, icon buttons by their accessible name.
  const button=text=>nodes().find(e=>e.tagName==='button'&&(e.textContent===text||e['aria-label']===text));
  assert.equal(button('Свій варіант').className,'copyedit-icon-button');
  assert.equal(button('Свій варіант').title,'Свій варіант');
  assert.equal(button('Свій варіант').children[0].className,'icon icon-pencil');
  button('Свій варіант').onclick();
  const field=nodes().find(e=>e.tagName==='textarea');
  assert.equal(field.value,'Вона йшла додому.','the field starts from the proposed sentence');
  field.value='Вона пішла додому.';button('Готово').onclick();
  assert.equal(nodes().filter(e=>e.tagName==='input').length,0,'a replaced group has no checkbox');
  assert.ok(nodes().some(e=>e.textContent==='Ваш варіант: '));
  // Only the words the variant changes are marked, on both lines.
  const variantLines=nodes().filter(e=>e.className==='copyedit-sentence');
  assert.deepEqual(variantLines[0].children.map(e=>[e.tagName,e.textContent]),[['span','Було: '],['span','Вона '],['del','йшов до дома'],['span','.']]);
  assert.deepEqual(variantLines[1].children.map(e=>[e.tagName,e.textContent]),[['span','Ваш варіант: '],['span','Вона '],['ins','пішла додому'],['span','.']]);
  assert.equal(button('Повернути пропозицію').children[0].className,'icon icon-undo');
  // A saved variant opens again with its own text; Cancel leaves it as it was.
  button('Свій варіант').onclick();
  assert.equal(nodes().find(e=>e.tagName==='textarea').value,'Вона пішла додому.');
  nodes().find(e=>e.tagName==='textarea').value='Інше.';button('Скасувати').onclick();
  assert.equal(nodes().filter(e=>e.className==='copyedit-sentence')[1].children.map(e=>e.textContent).join(''),'Ваш варіант: Вона пішла додому.');
  assert.equal(button('Застосувати вибрані правки').disabled,true,'the variant needs the assembled preview first');
  await button('Переглянути виправлений текст').onclick();
  assert.deepEqual(bodies.at(-1)[1],{expected_revision:7,proposal_fingerprint:'hash',selected_indices:[],author_variants:{0:'Вона пішла додому.'}});
  await button('Застосувати вибрані правки').onclick();
  assert.deepEqual(bodies.at(-1),['/api/scenes/s/copyedits/a',{expected_revision:7,proposal_fingerprint:'hash',selected_indices:[],author_variants:{0:'Вона пішла додому.'}}]);
  assert.deepEqual(notices.at(-1),['Вибрані правки збережено новою версією. Для зупиненого workflow використайте продовження після прийнятого етапу.']);
  // Back to the suggestion: the checkbox returns unselected; a variant equal to the proposal is just the selected edit.
  button('Свій варіант').onclick();nodes().find(e=>e.tagName==='textarea').value='Вона пішла додому.';button('Готово').onclick();
  button('Повернути пропозицію').onclick();
  assert.deepEqual(nodes().filter(e=>e.tagName==='input').map(e=>e.checked),[false]);
  button('Свій варіант').onclick();button('Готово').onclick();
  assert.deepEqual(nodes().filter(e=>e.tagName==='input').map(e=>e.checked),[true]);
  button('Свій варіант').onclick();nodes().find(e=>e.tagName==='textarea').value='Вона йшов до дома.';button('Готово').onclick();
  assert.deepEqual(nodes().filter(e=>e.tagName==='input').map(e=>e.checked),[false],'the original sentence is the rejected edit');
  button('Свій варіант').onclick();button('Скасувати').onclick();
  assert.equal(nodes().filter(e=>e.tagName==='textarea').length,0);
  // Cancel keeps a selection made before the field opened.
  {const box=nodes().find(e=>e.tagName==='input');box.checked=true;box.onchange();}
  button('Свій варіант').onclick();button('Скасувати').onclick();
  assert.deepEqual(nodes().filter(e=>e.tagName==='input').map(e=>e.checked),[true],'Cancel restores the selected edit');
  // A failed author step: the accepted edits stay, the author's sentence comes back in the notice.
  button('Свій варіант').onclick();nodes().find(e=>e.tagName==='textarea').value='Вона пішла додому.';button('Готово').onclick();
  await button('Переглянути виправлений текст').onclick();
  reply={version:{id:'v'},scene:{id:'s'},author_variant_error:'Сцену змінено.',author_variants:{0:'Вона пішла додому.'}};
  await button('Застосувати вибрані правки').onclick();
  assert.deepEqual(notices.at(-1),['Правки редактора прийнято, але ваш варіант не збережено: Сцену змінено. Вставте його вручну: Вона пішла додому.','error']);
  // Guards: a dirty buffer disables the button and a programmatic click changes nothing.
  variantState.dirty=true;panel.updateAvailability();
  assert.equal(button('Свій варіант').disabled,true);
  button('Свій варіант').onclick();assert.equal(nodes().filter(e=>e.tagName==='textarea').length,0);
}
// EDIT-SENTENCE-GROUPS-S06: what is typed in an open field outlives every re-read of the panel.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const base=groupedPreview.groups[0],second={...base,indices:[2],before_parts:[{text:'Дощ ',changed:false},{text:'вщух',changed:true}],after_parts:[{text:'Дощ ',changed:false},{text:'стих',changed:true}]};
  // The first sentence is partly accepted (indeterminate), the second is the one being written.
  const shown={...groupedPreview,edits:[...groupedPreview.edits,{original:'вщух',replacement:'стих',category:'wording'}],groups:[base,second],default_selected_indices:[0]};
  let attempts=[{id:'a',created_at:'2026-12-27T10:00:00',state:'needs_review'}],fail='';const opened=[];
  const openApi=async url=>{
    if(url.endsWith('/copyedits')){if(fail==='list')throw new Error('Немає зв’язку');return {attempts}}
    if(fail==='preview')throw new Error('Немає зв’язку');
    opened.push(url);return {...shown,attempt_id:url.split('/').at(-1)};
  };
  const openHost=new Element('div');
  const panel=mountChangeReview({host:openHost,state:{scene:{id:'s'},dirty:false,saving:false,bufferEpoch:0},api:openApi,json:()=>({}),notice:()=>{},onApplied:async()=>{},adapter:{kind:'copyedit'}});
  await panel.reload();
  const nodes=()=>descendants(openHost),field=()=>nodes().find(e=>e.tagName==='textarea'),named=text=>nodes().filter(e=>e.tagName==='button'&&(e.textContent===text||e['aria-label']===text));
  const partial=()=>nodes().filter(e=>e.type==='checkbox').map(e=>e.indeterminate);
  assert.deepEqual(partial(),[true,false]);
  named('Свій варіант').at(-1).onclick();field().value='Дощ нарешті стих';field().oninput();
  const kept=()=>assert.deepEqual([field()?.value,partial(),named('Готово')[0]?.disabled],['Дощ нарешті стих',[true],false]);
  await panel.reload();kept();
  await Promise.all([panel.reload(),panel.reload()]);kept();
  fail='preview';await panel.reload();kept();
  fail='list';await panel.reload();kept();
  // A newer proposal does not take the place of the one the author is writing in.
  fail='';attempts=[...attempts,{id:'b',created_at:'2026-12-27T11:00:00',state:'needs_review'}];
  await panel.reload();kept();assert.equal(opened.at(-1),'/api/scenes/s/copyedits/a');
  named('Скасувати')[0].onclick();assert.equal(field(),undefined);assert.deepEqual(partial(),[true,false]);
}
// EDIT-SENTENCE-GROUPS-S07: the rewrite panel takes the author's sentence too and restores it from the last decision.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const rewriteHost=new Element('div');
  const posts=[],seen=[];let shown={...groupedPreview,attempt_id:'r1',decisions:[],groups:[{...groupedPreview.groups[0],location:'inside'}]};
  let fail=false;
  const rewriteApi=async(url,options)=>{
    if(options){
      if(fail)throw new Error('Чернетку змінено');
      const sent=JSON.parse(options.body);posts.push([url,sent]);
      if(url.endsWith('/selection-preview'))return {text:'Вона пішла додому.',warnings:[]};
      shown={...shown,decisions:[{selected_indices:sent.selected_indices,split_groups:[],author_variants:sent.author_variants}]};
      return {version:{id:'d'},scene:{id:'r'}};
    }
    return url.endsWith('/rewrites')?{attempts:[{id:'r1',created_at:'2026-12-18T10:00:00',state:'needs_review'}]}:shown;
  };
  const panel=mountChangeReview({host:rewriteHost,state:{scene:{id:'r'},dirty:false,saving:false,bufferEpoch:0},api:rewriteApi,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:()=>{},onApplied:async()=>{},onAvailability:value=>seen.push(value),adapter:{kind:'rewrite'}});
  // R20-WORKSPACE-S13: what «Редагувати» asks the panel about: is a selection waiting, and may it be accepted now.
  const waiting=()=>[seen.at(-1).open,seen.at(-1).ready];
  assert.deepEqual(waiting(),[false,false],'no proposal is read yet');
  await panel.reload();
  // The empty selection can be applied at once by its own button, but «Редагувати» waits until its text was asked for.
  assert.deepEqual([...waiting(),seen.at(-1).reason],[true,false,'Перегляньте зібраний текст перед прийняттям']);
  const nodes=()=>descendants(rewriteHost),button=text=>nodes().find(e=>e.tagName==='button'&&(e.textContent===text||e['aria-label']===text));
  const accept=()=>nodes().find(e=>e['data-review-accept']===''),field=()=>nodes().find(e=>e.tagName==='textarea');
  const mine=()=>nodes().filter(e=>e.className==='copyedit-sentence')[1].children.map(e=>e.textContent).join('');
  // An open field holds the selection: the typed sentence is neither dropped by Apply nor lost when the panel is drawn again.
  assert.deepEqual([accept().textContent,accept().className],['Лише прийняти','secondary']);
  await button('Переглянути виправлений текст').onclick();assert.equal(accept().disabled,false);
  assert.deepEqual(waiting(),[true,true]);
  assert.equal(accept().title,'Прийняти вибір без запуску Стиліста. Порожній вибір відхиляє всі зміни.');
  button('Свій варіант').onclick();assert.deepEqual(waiting(),[true,false]);field().value='Вона пішла додому.';field().oninput();
  assert.deepEqual([accept().disabled,accept().title],[true,'Спершу натисніть «Готово» або «Скасувати» у своєму варіанті']);
  assert.deepEqual([button('Переглянути виправлений текст').disabled,button('Обрати всі зміни').disabled],[true,true]);
  const sent=posts.length;await accept().onclick();await button('Переглянути виправлений текст').onclick();assert.equal(posts.length,sent);
  await panel.reload();assert.equal(field().value,'Вона пішла додому.');
  button('Готово').onclick();
  assert.equal(mine(),'Ваш варіант: Вона пішла додому.');
  assert.ok(nodes().some(e=>e.className==='copyedit-variant-location'&&e.textContent==='У межах коментованого фрагмента'));
  assert.equal(accept().disabled,true,'the variant needs the assembled preview first');
  await button('Переглянути виправлений текст').onclick();
  assert.equal(await panel.accept(),'d','the version of this decision');assert.deepEqual(waiting(),[false,false]);
  assert.deepEqual(posts.at(-1),['/api/scenes/r/rewrites/r1/apply',{expected_revision:7,proposal_fingerprint:'hash',selected_indices:[],author_variants:{0:'Вона пішла додому.'}}]);
  // After the decision the sentence is still there, the applied choice cannot be sent again.
  assert.equal(mine(),'Ваш варіант: Вона пішла додому.');
  assert.deepEqual([accept().disabled,accept().title],[true,'Цей вибір уже застосовано']);
  // Another sentence is another choice: it needs its own preview.
  button('Свій варіант').onclick();field().value='Вона бігла додому.';button('Готово').onclick();
  assert.deepEqual(waiting(),[true,false]);
  assert.equal(accept().disabled,true);assert.notEqual(accept().title,'Цей вибір уже застосовано');
  await button('Переглянути виправлений текст').onclick();assert.equal(accept().disabled,false);
  // Taking the sentence back is another choice too, though no box is checked in either.
  button('Повернути пропозицію').onclick();assert.equal(accept().disabled,false);
  // A refused decision gives no version and leaves the selection waiting.
  fail=true;assert.equal(await panel.accept(),null);assert.equal(waiting()[0],true);
}
// R20-WORKSPACE-S13: a proposal that could not be read still waits for its decision: «Редагувати» must not skip it.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const failed='Не вдалося прочитати пропозицію. Натисніть «Оновити перегляд»';
  const mount=async(attemptState,decisions,fail)=>{
    const seen=[],host=new Element('div'),control={fail};
    const api=async url=>{
      if(url.endsWith('/rewrites')){if(control.fail==='list')throw new Error('Немає зв’язку');return {attempts:[{id:'r1',created_at:'2026-12-27T10:00:00',state:attemptState}]}}
      if(control.fail==='preview')throw new Error('Немає зв’язку');
      return {...groupedPreview,attempt_id:'r1',decisions,groups:[{...groupedPreview.groups[0],location:'inside'}]};
    };
    const state={scene:{id:'r'},dirty:false,saving:false,bufferEpoch:0};
    const panel=mountChangeReview({host,state,api,json:()=>({}),notice:()=>{},onApplied:async()=>{},onAvailability:value=>seen.push([value.open,value.ready,value.reason]),adapter:{kind:'rewrite'}});
    await panel.reload();return {panel,seen,control,state};
  };
  const shown='Перегляньте зібраний текст перед прийняттям',applied=[{selected_indices:[],split_groups:[]}];
  const p=await mount('needs_review',[],'');assert.deepEqual(p.seen.at(-1),[true,false,shown]);
  for(const fail of ['preview','list']){
    p.control.fail=fail;await p.panel.reload();assert.deepEqual(p.seen.at(-1),[true,false,failed],fail);
    p.control.fail='';await p.panel.reload();assert.deepEqual(p.seen.at(-1),[true,false,shown],fail);
  }
  // The very first read: the list already says whether a decision is due.
  assert.deepEqual((await mount('needs_review',[],'preview')).seen.at(-1),[true,false,failed]);
  assert.equal((await mount('completed',applied,'preview')).seen.at(-1)[0],false);
  // Another scene owes nothing to the one left behind.
  p.control.fail='list';p.state.scene={id:'z'};await p.panel.reload();assert.equal(p.seen.at(-1)[0],false);
}
// R23-APPLY-S04: a decided rewrite keeps its selection open; the applied choice alone cannot be sent again.
{
  const {mountChangeReview}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const host=new Element('div'),posts=[],notices=[];
  const parts=side=>groupedPreview.groups[0][side].map((part,i)=>part.changed?{...part,index:i===1?0:1}:part);
  const data={...groupedPreview,attempt_id:'r1',can_apply:true,reason:null,expected_comments_revision:4,decisions:[{selected_indices:[0,1],split_groups:[]}],
    groups:[{...groupedPreview.groups[0],location:'inside',units:[[0],[1]],before_parts:parts('before_parts'),after_parts:parts('after_parts')}]};
  let shown=data;
  const api=async(url,options)=>{
    if(options){posts.push([url.split('/').at(-1),JSON.parse(options.body)]);return url.endsWith('/selection-preview')?{text:'assembled',warnings:[]}:{version:null,scene:{id:'r'}}}
    return url.endsWith('/rewrites')?{attempts:[{id:'r1',created_at:'2026-12-25T10:00:00',state:'completed'}]}:shown;
  };
  const panel=mountChangeReview({host,state:{scene:{id:'r'},dirty:false,saving:false,bufferEpoch:0},api,json:(method,value)=>({method,body:JSON.stringify(value)}),notice:text=>notices.push(String(text)),onApplied:async()=>{},
    adapter:{kind:'rewrite',extraBody:value=>({expected_comments_revision:value.expected_comments_revision})}});
  await panel.reload();
  const nodes=()=>descendants(host),button=text=>nodes().find(e=>e.tagName==='button'&&e.textContent===text);
  const accept=()=>nodes().find(e=>e['data-review-accept']===''),hint=()=>nodes().find(e=>e['data-review-reselect']==='');
  assert.deepEqual([accept().disabled,accept().title],[true,'Цей вибір уже застосовано']);
  assert.deepEqual([hint().hidden,hint().textContent],[false,'Перегляд завершено. Вибір можна змінити, доки чернетку й коментарі не змінено.']);
  assert.equal(button('Оновити перегляд').hidden,false);
  await accept().onclick();assert.deepEqual(posts,[],'a programmatic click does not repeat the decision');
  // The split alone is a new decision over the same text: no assembled preview is needed.
  nodes().find(e=>e.className==='secondary copyedit-split-toggle').onclick();assert.equal(accept().disabled,false);
  nodes().find(e=>e.className==='secondary copyedit-split-toggle').onclick();assert.equal(accept().disabled,true);
  // Other boxes need the assembled text, as the first time.
  const box=()=>nodes().find(e=>e.tagName==='input');
  box().checked=false;box().onchange();assert.equal(accept().disabled,true);
  await button('Переглянути виправлений текст').onclick();assert.equal(accept().disabled,false);
  await accept().onclick();
  assert.deepEqual(posts.at(-1),['apply',{expected_revision:groupedPreview.expected_revision,proposal_fingerprint:groupedPreview.proposal_fingerprint,selected_indices:[],expected_comments_revision:4}]);
  assert.deepEqual(notices,['Рішення збережено. Нову версію тексту не створено.'],'no version was made, so none is announced');
  // Closed for good: the reason stays, the button that could change nothing is gone.
  shown={...data,can_apply:false,reason:'Цю пропозицію вже розглянуто, а чернетку чи коментарі відтоді змінено'};await panel.reload();
  assert.deepEqual([hint().hidden,button('Оновити перегляд').hidden,accept().disabled],[true,true,true]);
  assert.ok(nodes().some(e=>e.textContent===shown.reason));
  shown={...shown,decisions:[]};await panel.reload();
  assert.equal(button('Оновити перегляд').hidden,false,'an undecided proposal keeps the button');
}
// EDIT-SENTENCE-GROUPS-S06: the word diff behind the variant card.
{
  const {wordDiff}=await import(pathToFileURL(root+'/src/storygen/web/static/change-review.js'));
  const marks=parts=>parts.map(p=>[p.text,p.changed]);
  const [was,mine]=wordDiff("Микола відклав ручку, вклав її у прес-пап'є і підвівся.",'Микола відклав ручку, поклав її поряд з прес-пап’є й підвівся.');
  assert.deepEqual(marks(was),[['Микола відклав ручку, ',false],['вклав',true],[' її ',false],["у прес-пап'є і",true],[' підвівся.',false]]);
  assert.deepEqual(marks(mine),[['Микола відклав ручку, ',false],['поклав',true],[' її ',false],['поряд з прес-пап’є й',true],[' підвівся.',false]]);
  assert.deepEqual(wordDiff('Так.','Так.').map(marks),[[['Так.',false]],[['Так.',false]]],'no change: nothing marked');
  assert.deepEqual(wordDiff('','Нове речення.').map(marks),[[],[['Нове речення.',true]]],'empty original');
  assert.deepEqual(wordDiff('Він сказав: ‘так’.','Він сказав: так.').map(marks),[[['Він сказав: ',false],['‘',true],['так',false],['’',true],['.',false]],[['Він сказав: так.',false]]],'quotes around a word are not the word');
  assert.deepEqual(wordDiff("п'ять днів",'п’ять днів').map(marks),[[["п'ять",true],[' днів',false]],[['п’ять',true],[' днів',false]]],'an apostrophe inside a word stays with it');
  assert.deepEqual(wordDiff('будь-що тут','будь що тут').map(marks),[[['будь-що',true],[' тут',false]],[['будь що',true],[' тут',false]]],'a hyphen inside a word stays with it');
  assert.deepEqual(wordDiff('Він пішов.','Він пішов!').map(marks),[[['Він пішов',false],['.',true]],[['Він пішов',false],['!',true]]],'punctuation alone');
  assert.deepEqual(wordDiff('Перший рядок\nдругий.','Перший рядок\nтретій.').map(marks),[[['Перший рядок\n',false],['другий',true],['.',false]],[['Перший рядок\n',false],['третій',true],['.',false]]],'line break kept as text');
}
