import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
// LOCATION-ENTRIES §5: the choices of the places proposal — what the accept request carries and what each choice says it does.
const web=process.argv[2]+'/src/storygen/web/static/';
const m=await import(pathToFileURL(web+'place-proposal.js')),{acceptBody}=await import(pathToFileURL(web+'character-extract.js'));
const all=['keep','replace','both','from_scene'];
const conflict=(id,scene_id,extra)=>({id,scene_id,card_id:'l1',path:'Маяк',aspect:'floor',text:'килим',quote:'килим',source:'prose',selected:true,actions:all,...extra});
const proposal={fingerprint:'f',cards:[],name_updates:[],protagonist:null,casts:[],locations:[],
  entries:[{id:'pe1',scene_id:'s2',card_id:'l1',path:'Маяк',aspect:'floor',text:'плитка',quote:'п',source:'prose',selected:true},
    {id:'pe2',scene_id:'s2',card_id:'l1',path:'Маяк',aspect:'doors',text:'білі',quote:'б',source:'plan',selected:false}],
  conflicts:[conflict('pc1','s3',{against:{proposal_entry:'pe1'},existing_start_scene_id:'s2'}),
    conflict('pc2','s1',{against:{entry_id:'e1',text:'дошки'},existing_start_scene_id:'s2'}),
    conflict('pc3','s1',{against:{entry_id:'e2',text:'дерево'},existing_start_scene_id:null,actions:['keep','replace','both'],selected:false})]};
const positions=new Map([['s1',0],['s2',1],['s3',2]]),label=id=>id.toUpperCase();
const {settingRows}=await import(pathToFileURL(web+'character-extract.js')),setting=settingRows(proposal,positions);
const [pc1,pc2,pc3]=setting.conflicts,[pe1,pe2]=setting.entries;
const start=()=>({cards:new Set(),names:new Set(),protagonist:false,casts:new Set(),places:new Set(),entries:new Set(['pe1']),conflicts:new Set(['pc1','pc2']),
  choices:m.startingChoices(setting)});
const sent=selection=>{const {entries,conflicts,resolutions,declined}=acceptBody(proposal,selection,'r',false);return {entries,conflicts,resolutions,declined}};
const choose=(selection,id,action,text)=>{const choice=selection.choices.get(id);choice.action=action;if(text!==undefined)choice.text=text};

// At first a selected conflict is left for later and the other one is not saved: nothing is decided or refused.
let selection=start();
assert.deepEqual(sent(selection),{entries:['pe1'],conflicts:['pc1','pc2'],resolutions:{},declined:[]});
assert.deepEqual(m.choiceCounts(setting,selection),{added:1,decided:0,later:2});
// Without choices (the characters page, the wizard) the request has no fields for them.
assert.deepEqual(Object.keys(acceptBody(proposal,{...start(),choices:undefined},'r',false)),
  ['run_id','fingerprint','cards','name_updates','protagonist','casts','locations','entries','conflicts','dry_run']);

choose(selection,'pc1','both','плитка; килим');choose(selection,'pc2','none');choose(selection,'pc3','replace');
assert.deepEqual(sent(selection),{entries:['pe1'],conflicts:['pc1','pc3'],
  resolutions:{pc1:{action:'both',text:'плитка; килим'},pc3:{action:'replace'}},declined:[]});
assert.deepEqual(m.choiceCounts(setting,selection),{added:1,decided:2,later:0});

// An unticked entry the server selected is a refusal, a plan row never is; the conflict with it can only be left out.
selection.entries=new Set();
assert.deepEqual(sent(selection),{entries:[],conflicts:['pc3'],resolutions:{pc3:{action:'replace'}},declined:['pe1']});
assert.deepEqual([m.choicesOf(pc1,selection),m.choicesOf(pc2,selection),m.choicesOf(pc3,selection)],
  [['none'],['later','from_scene','replace','both','keep','none'],['later','replace','both','keep','none']]);
assert.deepEqual([m.entryEffect(pe1,selection,label),m.entryEffect(pe2,selection,label)],[['effect_declined',[]],['effect_left',[]]]);
assert.deepEqual(m.conflictEffect(pc1,selection,positions,label),['effect_locked',['плитка']]);
selection=start();
assert.deepEqual(m.entryEffect(pe1,selection,label),['effect_add',['S2']]);
assert.equal(selection.choices.get('pc2').text,'дошки; килим');

const effect=(row,action)=>{choose(selection,row.id,action);return m.conflictEffect(row,selection,positions,label)};
// `pc1` is said after the start of the text it differs from, `pc2` before it, `pc3` differs from a text of the whole book.
assert.deepEqual(['later','from_scene','replace','both','keep','none'].map(action=>effect(pc1,action)),[['effect_later',['плитка']],
  ['effect_from_scene',['S3','килим','плитка']],['effect_replace',['плитка','килим','S2']],['effect_both',['плитка; килим','S2']],
  ['effect_keep',['плитка','S2']],['effect_none',[]]]);
// A text that stays takes the earlier start of the two as well.
assert.deepEqual([effect(pc2,'keep'),effect(pc3,'keep')],[['effect_keep',['дошки','S1']],['effect_keep_start',['дерево']]]);
assert.deepEqual(['from_scene','replace','both'].map(action=>effect(pc2,action)),[['effect_from_scene_earlier',['S1','килим','S2','дошки']],
  ['effect_replace',['дошки','килим','S1']],['effect_both',['дошки; килим','S1']]]);
assert.deepEqual(['replace','both'].map(action=>effect(pc3,action)),[['effect_replace_start',['дерево','килим']],
  ['effect_both_start',['дерево; килим']]]);
choose(selection,'pc3','both','я'.repeat(301));
assert.deepEqual(m.conflictEffect(pc3,selection,positions,label),['effect_too_long',[301,300]]);
