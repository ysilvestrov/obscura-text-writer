import {pathToFileURL} from 'node:url';
// LOCATION-ENTRIES §5: the places proposal on the pages — the accept body from the server's `selected`, the rows as shown
// (the earliest scene of the sources, «з плану» per source, «Наявне» of a conflict) and the note of the other scope.
const root=process.argv[2];
const {acceptBody,defaultSelection,settingRows,otherScope}=await import(pathToFileURL(root+'/src/storygen/web/static/character-extract.js'));
const proposal={fingerprint:'f',scope:'places',cards:[],name_updates:[],protagonist:null,casts:[],
  locations:[{scene_id:'s3',mode:'add',places:[{ref:'l1',path:'Маяк',new:false,suggested:true}]}],
  entries:[
    // Prose of scene 3 confirmed by the plan of scene 1: the row is chosen, its «зі сцени» is scene 1.
    {id:'pe1',scene_id:'s3',card_id:'l1',path:'Маяк',aspect:'floor',text:'Плитка.',quote:'плитка',source:'prose',
      sources:[{scene_id:'s3',quote:'плитка',kind:'prose'},{scene_id:'s1',quote:'підлога з плитки',kind:'plan'}],selected:true},
    // A plan alone: not chosen.
    {id:'pe2',scene_id:'s2',card_id:'l1',path:'Маяк',aspect:'walls',text:'Білі.',quote:'білі стіни',source:'plan',
      sources:[{scene_id:'s2',quote:'білі стіни',kind:'plan'}],selected:false}],
  conflicts:[
    {id:'pc1',scene_id:'s2',card_id:'l1',path:'Маяк',aspect:'floor',text:'Лінолеум.',quote:'лінолеум',source:'prose',
      against:{proposal_entry:'pe1'},selected:true},
    {id:'pc2',scene_id:'s3',card_id:'l1',path:'Маяк',aspect:'lighting',text:'Тьмяне.',quote:'тьмяно',source:'plan',
      against:{entry_id:'e9',text:'Яскраве.'},selected:false}]};
const strip=body=>{const {run_id,fingerprint,dry_run,...rest}=body;if(run_id!=='r'||fingerprint!=='f'||dry_run!==false)throw new Error('envelope');return rest};
const selection=defaultSelection(proposal);
const result={default:strip(acceptBody(proposal,selection,'r',false))};
selection.entries.delete('pe1');selection.entries.add('pe2');selection.conflicts.add('pc2');
result.changed=strip(acceptBody(proposal,selection,'r',false));
// A scene no longer active (s9) sorts last; a row of it keeps its sources.
result.rows=settingRows(proposal,new Map([['s1',0],['s2',1],['s3',2]]));
result.gone=settingRows({entries:[{id:'pe3',scene_id:'s9',card_id:'l1',path:'Маяк',aspect:'general',text:'Т.',
  sources:[{scene_id:'s9',quote:'а',kind:'prose'},{scene_id:'s2',quote:'б',kind:'plan'}]}]},new Map([['s2',1]])).entries[0].sources;
// Same scene, prose before plan.
result.same=settingRows({entries:[{id:'pe4',scene_id:'s1',card_id:'l1',path:'Маяк',aspect:'general',text:'Т.',
  sources:[{scene_id:'s1',quote:'п',kind:'plan'},{scene_id:'s1',quote:'р',kind:'prose'}]}]},new Map([['s1',0]])).entries[0].sources;
result.empty=settingRows({cards:[]},new Map());
result.other={
  places_on_characters:otherScope({scope:'places'},'all','a b'),
  all_on_locations:otherScope({scope:'all'},'places','st1'),
  unscoped_on_locations:otherScope({},'places','st1'),
  own:otherScope({scope:'places'},'places','st1'),
  none:otherScope(null,'places','st1')};
process.stdout.write(JSON.stringify(result));
