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
assert.deepEqual(m.suggestionRows(data),[{a:'house',b:'yard',aPath:'Дім',bPath:'двір',lost:null,nested:[]}]);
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
  const pair={id:'c1',aspect:'floor',entry_id:'e9',text:'трава',actions:['keep','replace','both']};
  const gravel={id:'e9',aspect:'floor',text:'гравій',availability:'timeless',available_from_scene_id:null};
  const group={locations:[card('a','А',{conflicts:[pair]}),card('b','Б',{merged_into:'a',entries:[gravel]})]};
  const joined=text=>new Map([['a/clash/c1',{card:'a',clash:'c1',text}]]);
  assert.deepEqual([m.liveDrafts(joined('гравій і трава'),group).size,m.liveDrafts(joined('гравій; трава'),group).size],[1,0]);
  assert.equal(m.liveDrafts(joined('гравій і трава'),{locations:[card('a','А')]}).size,0);
  // The text joined before the author changed the choice is what the form starts from.
  const record={id:'c1',aspect:'furniture',older_id:'e9',newer_id:'e8',decision:'open',merged_text:'два столи',since_scene_id:null,actions:['choose','merge']};
  const asked=decision=>({locations:[card('a','А',{contradictions:[{...record,decision}],entries:[{...gravel},{...gravel,id:'e8'}]})]});
  assert.deepEqual([m.liveDrafts(joined('стіл'),asked('open')).size,m.liveDrafts(joined('два столи'),asked('open')).size,
    m.liveDrafts(joined('стіл'),asked('chosen')).size],[1,0,0]);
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

// Where a text came from: scenes first, then a book or a file; `likely` for an answer worked out from an equal text.
const said=(id,position,title,quote,kind='prose')=>({scene_id:id,position,scene_title:title,quote,kind});
const source=(kind,more={})=>({kind,author:false,likely:false,name:'',label:'',href:'',quote:'',...more});
assert.deepEqual(m.entrySources({origin:'memory',sources:[said('s1',0,'Ранок','біла підлога'),said('s3',2,'Ніч','','plan')],given:[]},'st 1'),[
  source('prose',{label:'1. Ранок',href:'/stories/st%201?scene=s1&material=prose',quote:'біла підлога'}),
  source('plan',{label:'3. Ніч',href:'/stories/st%201?scene=s3&material=plan'})]);
assert.deepEqual(m.entrySources({origin:'imported',given:[{kind:'book',title:'Перша',likely:true},{kind:'file',name:'місця.md',likely:true}]}),
  [source('book',{name:'Перша',likely:true}),source('file',{name:'місця.md',likely:true})]);
assert.deepEqual(m.entrySources({origin:'imported',given:[{kind:'book',title:null,likely:false}]}),[source('earlier_book')]);
assert.deepEqual(m.entrySources({origin:'author',sources:[said('s1',0,'Ранок','q')]},'x'),
  [source('prose',{author:true,label:'1. Ранок',href:'/stories/x?scene=s1&material=prose',quote:'q'})]);
// With the book given, prose is named by the book and dated, a plan is not; a file has the day of its import.
assert.deepEqual(m.entrySources({origin:'memory',sources:[said('s1',0,'Ранок','q'),said('s3',2,'Ніч','','plan')],
  given:[{kind:'file',name:'місця.md',likely:false,at:'2026-12-20T10:00:00+00:00'}]},'st',{title:'Чайки',dates:{s1:'2026-12-22T10:00:00+00:00'}}),[
  source('prose',{name:'Чайки',day:'2026-12-22T10:00:00+00:00',label:'1. Ранок',href:'/stories/st?scene=s1&material=prose',quote:'q'}),
  source('plan',{label:'3. Ніч',href:'/stories/st?scene=s3&material=plan'}),
  source('file',{name:'місця.md',day:'2026-12-20T10:00:00+00:00'})]);
assert.deepEqual([{origin:'author'},{origin:'imported'},{origin:'model'},{origin:'memory',quote:'стара цитата'}].map(item=>m.entrySources(item)),
  [[source('author',{author:true})],[source('import')],[source('gone')],[source('gone',{quote:'стара цитата'})]]);
console.log('sources ok');

// Where an entry applies, with what the decisions change for it.
const sceneList=[{id:'s1',position:0,title:'Ранок'},{id:'s3',position:2,title:'Ніч'}];
{
  const state=(extra={})=>({gone:null,held:false,from_scene_id:null,until_scene_id:null,...extra});
  const from={availability:'from_scene',available_from_scene_id:'s3'};
  const force=extra=>{const f=m.entryForce(e('floor','плитка',extra),sceneList);return [f.key.replace('locations.',''),f.p0,f.p1]};
  assert.deepEqual([force(),force(from),force({...from,available_from_scene_id:'s9',anchor_trashed:true}),
    force({...from,state:state()}),force({state:state({until_scene_id:'s3'})}),force({state:state({until_scene_id:'s1'})}),
    force({...from,available_from_scene_id:'s1',state:state({from_scene_id:'s1',until_scene_id:'s3'})}),
    force({...from,state:state({from_scene_id:'s3',held:true})}),force({state:state({gone:'chosen'})}),force({state:state({gone:'merged'})})],
  [['since.timeless','',''],['since.from_scene','3. Ніч',''],['entry.trashed','',''],
    ['since.timeless','',''],['force.until','3. Ніч',''],['force.none','',''],
    ['force.between','1. Ранок','3. Ніч'],
    ['force.held','',''],['force.chosen','',''],['force.merged','','']]);
  console.log('entry force ok');
}

// What waits in an aspect: a conflict of the floor, walls or ceiling and an open record of two entries look the same; the
// older text stands first and only the actions of the server are there.
{
  const mine=[source('author',{author:true})],waits={key:'locations.force.held',p0:'',p1:''},always={key:'locations.since.timeless',p0:'',p1:''};
  const own={path:'Дім',id:'a',merged:false,entries:[e('floor','плитка',{id:'e1'}),e('furniture','стіл',{id:'o'}),e('furniture','лава',{id:'x'})],
    contradictions:[
      {id:'r1',aspect:'furniture',older_id:'o',newer_id:'n',decision:'open',merged_text:null,since_scene_id:'s3',carrier_id:null,actions:['choose','merge','since','both']},
      {id:'r2',aspect:'furniture',older_id:'o',newer_id:'x',decision:'both',merged_text:null,since_scene_id:null,carrier_id:'o',actions:['open']}],
    conflicts:[
      {id:'c1',aspect:'floor',entry_id:'e1',scene_id:'s3',text:'лінолеум',quote:'q',origin:'memory',sources:[said('s3',2,'Ніч','q')],waiting_scene_ids:['s3'],actions:['keep','replace','both','from_scene']},
      {id:'c2',aspect:'walls',entry_id:'w',scene_id:'s1',text:'жовті',quote:'',origin:'memory',sources:[],actions:['keep','from_scene']},
      {id:'c3',aspect:'ceiling',entry_id:'gone',scene_id:null,text:'висока',quote:'',origin:'imported',sources:[],actions:['keep']}]};
  const other={path:'Хата',id:'b',merged:true,contradictions:[],conflicts:[],entries:[
    e('furniture','столик',{id:'n',availability:'from_scene',available_from_scene_id:'s3'}),
    e('walls','білі',{id:'w',availability:'from_scene',available_from_scene_id:'s3'})]};
  const night={key:'locations.since.from_scene',p0:'3. Ніч',p1:''};
  assert.deepEqual(m.clashRows([own,other],'uk',sceneList,'st'),[
    {kind:'record',id:'r1',card:'a',aspect:'furniture',label:'меблі',waiting:[],since:3,joined:'стіл; столик',actions:['merge','since','both'],sides:[
      {id:'o',text:'стіл',card:'',sources:mine,force:always,pick:'choose'},{id:'n',text:'столик',card:'Хата',sources:mine,force:night,pick:'choose'}]},
    {kind:'conflict',id:'c1',card:'a',aspect:'floor',label:'покриття',waiting:['s3'],since:3,joined:'плитка; лінолеум',actions:['merge','since'],sides:[
      {id:'e1',text:'плитка',card:'',sources:mine,force:always,pick:'keep'},
      {id:null,text:'лінолеум',card:'',sources:[source('prose',{label:'3. Ніч',href:'/stories/st?scene=s3&material=prose',quote:'q'})],force:waits,pick:'replace'}]},
    {kind:'conflict',id:'c2',card:'a',aspect:'walls',label:'стіни',waiting:[],since:3,joined:'жовті; білі',actions:['since'],sides:[
      {id:null,text:'жовті',card:'',sources:[source('gone')],force:waits,pick:null},
      {id:'w',text:'білі',card:'Хата',sources:mine,force:night,pick:'keep'}]},
    {kind:'conflict',id:'c3',card:'a',aspect:'ceiling',label:'стеля',waiting:[],since:0,joined:'висока',actions:['close'],sides:[
      {id:null,text:'висока',card:'',sources:[source('import')],force:waits,pick:null}]}]);
  assert.deepEqual(m.clashRows([{}],'uk'),[]);
  const [,desk,bench]=own.entries;
  assert.deepEqual([m.carriedRecords([own,other],desk),m.carriedRecords([own,other],bench)],[[{id:'r2',card:'a',other:'лава'}],[]]);
  // Another entry of the aspect may be named, unless the pair is asked about already, one is out, or the aspect holds one.
  const names=entry=>m.rivals([own,other],entry).map(r=>r.id);
  assert.deepEqual([names(desk),names(bench),names(own.entries[0]),names({...desk,state:{gone:'chosen'}})],[['x'],['o','n'],[],[]]);
  const [walls]=m.entryGroups({entries:[]},'uk',['walls']);
  assert.deepEqual([walls.aspect,walls.entries],['walls',[]]);
  console.log('contradictions ok');
}
const mine=[source('author',{author:true})];

// A merge disagreement: every text with the card it stands on, and the one the last scene gets (or none).
{
  const target={path:'Дім',merged:false,entries:[e('floor','плитка',{id:'t'})],disagreements:[{aspect:'floor',current_entry_id:'t',
    both_start_scene_id:null,
    options:[{entry_id:'t',card_id:'a',text:'плитка',start_scene_id:null},{entry_id:'u',card_id:'b',text:'дошки',start_scene_id:'s2'}]}],settled:[]};
  const other={path:'Хата',merged:true,entries:[e('floor','дошки',{id:'u'})],disagreements:[],settled:[]},scenes=[{id:'s2',position:1,title:'Вечір'}];
  const options=[{text:'плитка',card:'',sources:mine,start:''},{text:'дошки',card:'Хата',sources:mine,start:'2. Вечір'}],joined={bothText:'плитка; дошки',bothStart:''};
  assert.deepEqual(m.disagreementRows([target,other],'en','',scenes),[{aspect:'floor',label:'floor or ground',current:'плитка',options,...joined}]);
  target.disagreements[0].current_entry_id=null;
  assert.deepEqual(m.disagreementRows([target,other],'uk','',scenes),[{aspect:'floor',label:'покриття',current:null,options,...joined}]);
  assert.deepEqual(m.disagreementRows([other],'uk'),[]);
  // Once settled, a text of the merged card is not used, unless it is the common text itself.
  assert.equal(m.unusedText([target,other],other,other.entries[0]),false);
  target.settled=['floor'];
  assert.deepEqual([m.unusedText([target,other],other,other.entries[0]),m.unusedText([target,other],target,target.entries[0]),
    m.unusedText([target,other],other,e('floor','плитка',{id:'w'})),m.unusedText([target,other],other,e('walls','білі',{id:'v'}))],[true,false,false,false]);
  // A typed common text is kept while the cards disagree and it differs from the joined one.
  const book={locations:[card('a','Дім',{disagreements:target.disagreements})]},typed=text=>new Map([['k',{card:'a',settle:'floor',text}]]);
  assert.deepEqual([m.liveDrafts(typed('килим'),book).size,m.liveDrafts(typed('плитка; дошки'),book).size,
    m.liveDrafts(typed('килим'),{locations:[card('a','Дім')]}).size],[1,0,0]);
  console.log('disagreements ok');
}

// The places a merge takes along, as the server's `nested_pairs`: one with the same name on each side, at every depth.
{
  const at=(id,path,parent,extra={})=>card(id,path,{key:path.toLowerCase(),parent_id:parent,...extra});
  const cards=[at('a','Дім',null),at('ak','Дім / Кухня','a'),at('ap','Дім / Кухня / Комора','ak'),at('as','Дім / Сад','a'),
    at('b','Хата',null),at('bk','Хата / кухня','b'),at('bp','Хата / кухня / комора','bk'),at('bs','Хата / Сад','b'),at('bt','Хата / Піч','b')];
  assert.deepEqual(m.nestedNames({locations:cards},'b','a'),['кухня','Сад','комора']);
  assert.deepEqual(m.nestedNames({locations:cards,dismissed:[['ak','bk']]},'b','a'),['Сад']);
  assert.deepEqual(m.nestedNames({locations:[...cards,at('c','Дача',null,{merged_into:'b'}),at('cs','Дача / Сад','c')]},'b','a'),['кухня','комора'],
    'two places of one name on a side stay');
  assert.deepEqual(m.nestedNames({locations:cards},'a','ak'),[]);
}

// The tree: places of the book and those of earlier books outside the plan; decisions of a merged card count for its target.
{
  const text=value=>({entries:[{id:value,aspect:'general',text:value}]});
  const book={locations:[
    card('flat','Квартира',{outside_plan:true}),
    card('hall','Квартира / коридор',{parent_id:'flat',outside_plan:true,...text('вузька килимова доріжка')}),
    card('home','Дім'),
    card('attic','Дім / горище',{parent_id:'home',outside_plan:true}),
    card('room','Дім / вітальня',{parent_id:'home',...text('піаніно')}),
    card('salon','Салон',{merged_into:'room',target_path:'Дім / вітальня',conflicts:[{id:'c'}],...text('дзеркало')}),
    card('shed','Сарай',text('верстак')),
  ],suggestions:[{a:'home',b:'shed',a_path:'Дім',b_path:'Сарай',lost:'b'},{a:'room',b:'shed',a_path:'Дім / вітальня',b_path:'Сарай',lost:null}]};
  const names=nodes=>nodes.map(n=>[n.label+(n.context?' ~':''),...names(n.children)]);
  const tree=options=>{const t=m.placeTree(book,options);return [names(t.book),names(t.outside)]};
  assert.deepEqual(tree(),[[['Дім',['вітальня']],['Сарай']],[]]);
  assert.deepEqual(tree({outside:true}),[[['Дім',['вітальня']],['Сарай']],[['Квартира',['коридор']],['Дім / горище']]],
    'a place outside the plan whose parent is in the book stands under its full path');
  assert.deepEqual(tree({current:'hall'}),[[['Дім',['вітальня']],['Сарай']],[['Квартира / коридор']]],'the open place is always there');
  assert.deepEqual(tree({query:' ДОРІЖКА '}),[[],[['Квартира / коридор']]],'a search looks at the hidden ones');
  assert.deepEqual(tree({query:'дзеркало'}),[[['Дім ~',['вітальня']]],[]],'an entry of a merged card finds its target');
  assert.deepEqual(tree({waiting:true,current:'home'}),[[['Дім ~',['вітальня']],['Сарай']],[]]);
  assert.deepEqual(tree({query:'маяк'}),[[],[]]);
  const whole=m.placeTree(book);
  assert.deepEqual([whole.waitingCount,whole.outsideCount,whole.book[0].children[0].count,whole.book[1].count],[2,3,1,1]);
  assert.deepEqual(m.decisions(book,'shed'),{conflicts:0,disagreements:0,lost:[{id:'home',path:'Дім'}],count:1});
  assert.deepEqual(['room','salon','hall','gone',null].map(id=>m.resolvePlace(book,id)),['room','room','hall','home','home']);
  assert.equal(m.resolvePlace({locations:[card('only','А',{outside_plan:true})]},null),'only');
  assert.equal(m.resolvePlace(undefined,'x'),null);
  const circle={locations:[card('a','А',{merged_into:'y',target_path:'Б / Г'}),card('x','А / В',{parent_id:'a'}),
    card('b','Б',{merged_into:'x',target_path:'А / В'}),card('y','Б / Г',{parent_id:'b'}),card('z','Б / Г / Д',{parent_id:'y'})]};
  assert.deepEqual(names(m.placeTree(circle).book),[['А / В',['Г',['Д']]]],'places merged across each other stay in the tree');
  assert.deepEqual(m.placeTree(undefined),{book:[],outside:[],waitingCount:0,outsideCount:0});
  assert.deepEqual(m.locationRows({locations:[card('pier','Пірс',{scenes:[{id:'s1',position:0,title:'Ранок',source:'plan'},{id:'s3',position:2,title:'Ніч',source:'model'}]})]})[0].sceneLinks,
    [{id:'s1',label:'1. Ранок',material:'plan'},{id:'s3',label:'3. Ніч',material:'prose'}]);
  console.log('tree ok');
}

// LOCATION-ENTRIES (§4.1): the count of the «Записати обстановку сцен (N)» button and the exact request of the run.
assert.equal(m.waitingScenes({waiting_scenes:3}),3);
assert.equal(m.waitingScenes({waiting_scenes:0}),0);
assert.equal(m.waitingScenes({}),0);
assert.equal(m.waitingScenes(null),0);
assert.deepEqual([{waiting_compare_scene_ids:['s1','s3']},{waiting_compare_scene_ids:[]},{},null].map(m.comparingScenes),[2,0,0,0]);
assert.deepEqual(m.settingRunRequest('st1',{plan_fingerprint:'f'.repeat(64)},null,'place_compare'),
  {story_id:'st1',mode:'place_compare',compare_plan_fingerprint:'f'.repeat(64)});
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
