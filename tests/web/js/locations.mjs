import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const m=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/locations.js'));

// MEMORY-LOCATIONS-S07: rows of the «Locations» panel from GET /api/stories/{id}/locations (pure).
const card=(id,path,extra={})=>({id,path,parent_id:null,merged_into:null,target_path:null,scenes:[],entries:[],conflicts:[],disagreements:[],...extra});
const data={story_revision:4,locations:[
  card('house','Дім'),
  card('yard','двір',{scenes:[{id:'s2',position:1,title:'Вечір'}]}),
  card('kitchen','Дім / кухня',{parent_id:'house',entries:[{id:'e1',aspect:'general',text:'Тісна.'}],scenes:[{id:'s1',position:0,title:'Ранок'},{id:'s2',position:1,title:'Вечір'}]}),
  card('pantry','Дім / кухня / комора',{parent_id:'kitchen'}),
  card('typo','Дiм',{merged_into:'house',target_path:'Дім'}),
],suggestions:[{a:'house',b:'yard',a_path:'Дім',b_path:'двір'}]};

const rows=m.locationRows(data);
assert.deepEqual(rows.map(r=>[r.id,r.depth]),[['house',0],['kitchen',1],['pantry',2],['typo',1],['yard',0]],
  'nested cards follow their parent; a merged card sits under its target');
assert.deepEqual(rows.map(r=>[r.id,r.merged,r.canMerge,r.canSplit,r.editable]),[
  ['house',false,true,false,true],['kitchen',false,true,false,true],['pantry',false,true,false,true],
  ['typo',true,false,true,false],['yard',false,true,false,true]]);
assert.equal(rows[1].scenes,'1. Ранок, 2. Вечір');
assert.equal(rows[0].scenes,'');
assert.equal(rows[3].targetPath,'Дім');
assert.deepEqual(rows[1].entries,[{id:'e1',aspect:'general',text:'Тісна.'}]);
assert.deepEqual([rows[0].entries,rows[0].conflicts,rows[0].disagreements],[[],[],[]]);
assert.deepEqual(m.mergeTargets(data,'kitchen').map(t=>t.id),['house','pantry','yard'],'only unmerged cards, never itself');
assert.deepEqual(m.suggestionRows(data),[{a:'house',b:'yard',aPath:'Дім',bPath:'двір'}]);
assert.deepEqual(m.locationRows(undefined),[]);
assert.deepEqual(m.suggestionRows(undefined),[]);
// A broken parent chain (a parent that is not in the list) still shows the card at the top level once.
assert.deepEqual(m.locationRows({locations:[card('lost','Х / Y',{parent_id:'gone'})]}).map(r=>[r.id,r.depth]),[['lost',0]]);
console.log('ok');

// Merges follow the final target: a parent merged into its own child does not invert the tree, and a chain А→Б→В
// shows А and Б under В.
const inverted=m.locationRows({locations:[card('a','Маяк',{merged_into:'b',target_path:'Маяк / ліхтарна'}),card('b','Маяк / ліхтарна',{parent_id:'a'})]});
assert.deepEqual(inverted.map(r=>[r.id,r.depth]),[['b',0],['a',1]]);
const chain=m.locationRows({locations:[card('x','А',{merged_into:'y',target_path:'В'}),card('y','Б',{merged_into:'z',target_path:'В'}),card('z','В'),card('k','Б / кухня',{parent_id:'y'})]});
assert.deepEqual(chain.map(r=>[r.id,r.depth]),[['z',0],['k',1],['x',1],['y',1]]);
console.log('merge tree ok');

// R-51 (MEMORY-LOCATIONS-S08): an unmerged card offers to remove itself from scenes whose places a model gave.
const model=m.locationRows({locations:[
  card('pier','Пірс',{scenes:[{id:'s1',position:0,title:'Ранок',source:'plan'},{id:'s3',position:2,title:'Ніч',source:'model'}]}),
  card('typo','Пiрс',{merged_into:'pier',target_path:'Пірс',scenes:[{id:'s4',position:3,title:'Світанок',source:'model'}]}),
]});
assert.deepEqual(model.map(r=>[r.id,r.modelScenes]),[['pier',[{id:'s3',label:'3. Ніч'}]],['typo',[]]]);
assert.equal(model[0].scenes,'1. Ранок, 3. Ніч');
console.log('model places ok');

// MEMORY-LOCATIONS-S11: «Склеїти з…» offers the phrases of glue candidates that name the card; «Склеєні назви» lists glues.
const glueData={locations:[card('bar','Бар'),card('cafe','в якому пахне кавою'),card('glued','Бар, в якому пахне кавою')],
  glues:[{key:'місто, двір',phrase:'Місто, двір'}],
  glue_candidates:[{phrase:'Бар, в якому пахне кавою',key:'бар, в якому пахне кавою',card_ids:['bar','cafe'],scene_ids:['s1','s2']},
    {phrase:'Бар, в якому пахне кавою, вулиця',key:'бар, в якому пахне кавою, вулиця',card_ids:['glued','street'],scene_ids:['s3']},
    {phrase:'Бар, '+'х'.repeat(196),key:'long',card_ids:['bar'],scene_ids:['s4']}]};
assert.deepEqual(m.glueOptions(glueData,'bar'),[{key:'бар, в якому пахне кавою',phrase:'Бар, в якому пахне кавою',cardIds:['bar','cafe'],scenes:2}],
  'only candidates naming the card, phrases of 3–200 characters');
assert.deepEqual(m.glueOptions(glueData,'glued').map(o=>o.key),['бар, в якому пахне кавою, вулиця']);
assert.deepEqual(m.glueOptions(glueData,'nobody'),[]);
assert.deepEqual(m.glueOptions(undefined,'bar'),[]);
assert.deepEqual(m.glueRows(glueData),[{key:'місто, двір',phrase:'Місто, двір'}]);
assert.deepEqual(m.glueRows(undefined),[]);
console.log('glue ok');

// MEMORY-LOCATIONS-S12: the page asks before leaving with typed descriptions; the memory tab links to the page.
assert.equal(m.hasDrafts(new Map()),false);
assert.equal(m.hasDrafts(new Map([['loc_1','текст']])),true);
assert.equal(m.memoryLinkHref('s1',null,null),'/stories/s1/locations');
assert.equal(m.memoryLinkHref('s1','sc1',null),'/stories/s1/locations');
assert.equal(m.memoryLinkHref('s1','sc1','memory'),'/stories/s1/locations?scene=sc1&material=memory');
console.log('page ok');

// LOCATION-ENTRIES: a typed entry not saved yet keeps the page asking; it is dropped once its card is merged away (an
// unsaved new entry), its entry is gone, or the server holds the same values.
{
  const saved={id:'e1',aspect:'floor',text:'плитка',availability:'timeless',available_from_scene_id:null};
  const fresh={locations:[card('a','А',{entries:[saved]}),card('c','В',{merged_into:'a',target_path:'А',entries:[{...saved,id:'e2'}]})]};
  const draft=(cardId,entry,values)=>({card:cardId,entry,aspect:'floor',text:'плитка',availability:'timeless',scene:'',...values});
  const drafts=new Map([
    ['a/new',draft('a',null,{text:'нове'})],['a/new2',draft('a',null,{text:''})],
    ['a/e1',draft('a','e1',{text:'лінолеум'})],['a/e1same',draft('a','e1',{})],
    ['c/new',draft('c',null,{text:'злита'})],['c/e2',draft('c','e2',{availability:'from_scene',scene:'s2'})],
    ['a/gone',draft('a','gone',{text:'х'})],['x/new',draft('x',null,{text:'зникла'})]]);
  assert.deepEqual([...m.liveDrafts(drafts,fresh).keys()],['a/new','a/e1','c/e2']);
  assert.deepEqual([...m.liveDrafts(drafts,null).keys()],[...drafts.keys()]);
  assert.deepEqual(m.entryDraft('a',null),{card:'a',entry:null,aspect:'general',text:'',availability:'timeless',scene:''});
  // A description migrated into a `general` entry may hold line breaks; the one-line field gets spaces, not glued words.
  assert.deepEqual(m.entryDraft('a',{...saved,aspect:'general',text:'Тісна.\r\n  Один монітор\nі лампа'}).text,'Тісна. Один монітор і лампа');
  // Every separator Python's str.splitlines() splits on is a line break here too.
  assert.deepEqual(['\n','\r','\r\n','\x0b','\x0c','\x1c','\x1d','\x1e','\x85','\u2028','\u2029']
    .map(separator=>m.entryDraft('a',{...saved,aspect:'general',text:'а '+separator+' б'}).text),
    ['а б','а б','а б','а б','а б','а б','а б','а б','а б','а б','а б']);
  assert.equal(m.entryDraft('a',{...saved,text:'одна  лінія\tз табом'}).text,'одна  лінія\tз табом','a one-line text is left as it is');
  assert.deepEqual(m.entryDraft('a',{...saved,availability:'from_scene',available_from_scene_id:'s3'}),
    {card:'a',entry:'e1',aspect:'floor',text:'плитка',availability:'from_scene',scene:'s3'});
  const pair={id:'c1',entry_id:'e9',text:'трава',actions:['keep','replace','both']};
  const group={locations:[{id:'a',entries:[],conflicts:[pair]},{id:'b',merged_into:'a',entries:[{id:'e9',text:'гравій'}],conflicts:[]}]};
  assert.equal(m.bothText(group,pair),'гравій; трава');
  const both=text=>new Map([['a/conflict/c1',{card:'a',conflict:'c1',text}]]);
  assert.deepEqual([m.liveDrafts(both('гравій і трава'),group).size,m.liveDrafts(both('гравій; трава'),group).size],[1,0]);
  const settled={locations:[{id:'a',entries:[],conflicts:[]}]};
  assert.equal(m.liveDrafts(both('гравій і трава'),settled).size,0);
  console.log('drafts ok');
}

// LOCATION-ENTRIES: the entries of a card grouped by aspect in ASPECTS order with the catalog labels; empty groups are
// not returned.
const e=(aspect,text,extra={})=>({id:aspect+':'+text,aspect,text,availability:'timeless',available_from_scene_id:null,origin:'author',anchor_trashed:false,...extra});
assert.deepEqual(m.entryGroups({entries:[e('walls','сірі'),e('floor','плитка')]},'uk').map(g=>[g.aspect,g.label,g.entries.length]),
  [['floor','покриття',1],['walls','стіни',1]]);
assert.deepEqual(m.entryGroups({entries:[e('general','тісно'),e('smell_sound','кава'),e('general','темно'),e('layout','вузька')]},'en')
  .map(g=>[g.aspect,g.label,g.entries.map(x=>x.text)]),
  [['layout','layout',['вузька']],['smell_sound','smell and sound',['кава']],['general','general',['тісно','темно']]]);
assert.deepEqual(m.entryGroups({entries:[]},'uk'),[]);
assert.deepEqual(m.entryGroups({},'uk'),[]);
assert.deepEqual(m.ASPECTS,['layout','floor','walls','ceiling','windows','doors','furniture','appliances','lighting','finish','smell_sound','general']);
console.log('entry groups ok');

// The body of an entry form: the scene goes only with «from a scene».
const form=values=>Object.fromEntries(Object.entries(values).map(([name,value])=>[name,{value}]));
assert.deepEqual(m.entryBody(form({aspect:'floor',text:'плитка',availability:'from_scene',scene:'s3'})),
  {aspect:'floor',text:'плитка',availability:'from_scene',available_from_scene_id:'s3'});
assert.deepEqual(m.entryBody(form({aspect:'general',text:'x',availability:'timeless',scene:'s3'})),
  {aspect:'general',text:'x',availability:'timeless'});
assert.deepEqual(m.entryBody(form({aspect:'floor',text:'плитка',availability:'from_scene',scene:''})),
  {aspect:'floor',text:'плитка',availability:'from_scene',available_from_scene_id:''},'no scene picked: the server refuses, nothing falls to a first scene');
console.log('entry body ok');

// Where an entry is available from: the beginning, an active scene of the story, or a scene in the trash.
const scenes=[{id:'s1',position:0,title:'Ранок'},{id:'s3',position:2,title:'Ніч'}];
assert.deepEqual(m.entryAnchor(e('floor','плитка'),scenes),{kind:'timeless',label:''});
assert.deepEqual(m.entryAnchor(e('floor','плитка',{availability:'from_scene',available_from_scene_id:'s3'}),scenes),{kind:'from_scene',label:'3. Ніч'});
assert.deepEqual(m.entryAnchor(e('floor','плитка',{availability:'from_scene',available_from_scene_id:'s9',anchor_trashed:true}),scenes),{kind:'trashed',label:''});
assert.deepEqual(m.entryAnchor(e('floor','плитка',{availability:'from_scene',available_from_scene_id:'s3'}),[]),{kind:'from_scene',label:''});
console.log('entry anchor ok');

// Open conflicts of a card: the existing entry (text and where it starts) next to the new text, its quote and its scene
// (title and link; none for a conflict from a file); the actions exactly as the server gives them, also where the page
// could guess otherwise (c3: a scene with a title but no «from the scene»; c4: none given); disagreements of a merge
// target as aspect labels.
const sceneList=[{id:'s1',position:0,title:'Ранок'},{id:'s3',position:2,title:'Ніч'}];
const conflicted={entries:[e('floor','плитка',{id:'e1'}),e('walls','білі',{id:'e2',availability:'from_scene',available_from_scene_id:'s1'}),
  e('ceiling','низька',{id:'e3',availability:'from_scene',available_from_scene_id:'s9',anchor_trashed:true})],conflicts:[
  {id:'c1',aspect:'floor',entry_id:'e1',text:'лінолеум',quote:'на лінолеумі',origin:'memory',scene_id:'s3',scene_title:'Ніч',waiting_scene_ids:['s3'],actions:['keep','replace','from_scene']},
  {id:'c2',aspect:'walls',entry_id:'e2',text:'жовті',quote:'',origin:'imported',scene_id:null,scene_title:null,actions:['keep','replace']},
  {id:'c3',aspect:'ceiling',entry_id:'e3',text:'висока',quote:'',origin:'model',scene_id:'s3',scene_title:'Ніч',actions:['keep','replace']},
  {id:'c4',aspect:'floor',entry_id:'gone',text:'бетон',quote:'',origin:'imported',scene_id:null,scene_title:null},
  {id:'c5',aspect:'walls',entry_id:'e1',text:'сірі',quote:'',origin:'memory',scene_id:'s9',scene_title:null,actions:['keep']}],disagreements:['floor','ceiling']};
assert.deepEqual(m.conflictRows(conflicted,'uk',sceneList,'st 1'),[
  {id:'c1',label:'покриття',existing:'плитка',anchor:{kind:'timeless',label:''},text:'лінолеум',quote:'на лінолеумі',
    sceneTitle:'Ніч',sceneHref:'/stories/st%201?scene=s3&material=prose',waiting:['s3'],actions:['keep','replace','from_scene'],sceneGone:false},
  {id:'c2',label:'стіни',existing:'білі',anchor:{kind:'from_scene',label:'1. Ранок'},text:'жовті',quote:'',
    sceneTitle:'',sceneHref:'',waiting:[],actions:['keep','replace'],sceneGone:false},
  {id:'c3',label:'стеля',existing:'низька',anchor:{kind:'trashed',label:''},text:'висока',quote:'',
    sceneTitle:'Ніч',sceneHref:'/stories/st%201?scene=s3&material=prose',waiting:[],actions:['keep','replace'],sceneGone:false},
  {id:'c4',label:'покриття',existing:'',anchor:null,text:'бетон',quote:'',sceneTitle:'',sceneHref:'',waiting:[],actions:[],sceneGone:false},
  {id:'c5',label:'стіни',existing:'плитка',anchor:{kind:'timeless',label:''},text:'сірі',quote:'',
    sceneTitle:'',sceneHref:'',waiting:[],actions:['keep'],sceneGone:true}]);
assert.deepEqual(m.conflictRows({},'uk',[],'st'),[]);
assert.deepEqual(m.disagreementLabels(conflicted,'en'),['floor or ground','ceiling']);
assert.deepEqual(m.disagreementLabels({},'uk'),[]);
console.log('conflicts ok');

// LOCATION-ENTRIES (§4.1): the count of the «Записати обстановку сцен (N)» button and the exact request of the run.
assert.equal(m.waitingScenes({waiting_scenes:3}),3);
assert.equal(m.waitingScenes({waiting_scenes:0}),0);
assert.equal(m.waitingScenes({}),0);
assert.equal(m.waitingScenes(null),0);
assert.deepEqual(m.settingRunRequest('st1',{plan_fingerprint:'f'.repeat(64),scene_ids:['s1'],calls:1}),
  {story_id:'st1',mode:'place_setting',setting_plan_fingerprint:'f'.repeat(64)});
assert.deepEqual(m.settingRunRequest('st1',{plan_fingerprint:'f'.repeat(64)},'s2'),
  {story_id:'st1',mode:'place_setting',scene_id:'s2',setting_plan_fingerprint:'f'.repeat(64)});
const both=[{id:'s1',position:0,title:'Ранок'},{id:'s2',position:1,title:'Вечір'},{id:'s3',position:2,title:'Ніч'}];
const waitingRow={entries:[{waiting_scene_ids:['s2','s1']},{waiting_scene_ids:[]},{}],conflicts:[{waiting_scene_ids:['s2']}]};
assert.deepEqual(m.rereadScenes(waitingRow,both),[{id:'s1',label:'1. Ранок'},{id:'s2',label:'2. Вечір'}]);
assert.deepEqual(m.rereadScenes({},both),[]);
assert.deepEqual(m.waitingLabels(['s2'],both),['2. Вечір']);
assert.deepEqual(m.waitingLabels(undefined,both),[]);
assert.equal(m.locationRows({locations:[card('house','Дім',{nested_scenes:[{id:'s2',position:1,title:'Вечір',path:'Дім / кухня'}]})]})[0].nestedScenes,
  '2. Вечір (Дім / кухня)');
console.log('place setting ok');
