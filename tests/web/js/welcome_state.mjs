import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {keyMessage,bundleCards,budgetBody,validUsd,budgetProblem,memoryRows,navAllowed}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));

// ONBOARDING-WIZARD step 2: the message for every answer of POST /api/onboarding/openrouter/key.
assert.equal(keyMessage({ok:false,reason:'invalid'}),'welcome.key.invalid');
assert.equal(keyMessage({ok:false,reason:'network'}),'welcome.key.network');
assert.equal(keyMessage({ok:false,reason:'key_limit'}),'welcome.key.limit');
assert.equal(keyMessage({ok:false,reason:'env_set',source:'env'}),'welcome.key.env_set');
assert.equal(keyMessage({ok:true,is_free_tier:true,source:'store'}),'welcome.key.ok_free');
assert.equal(keyMessage({ok:true,is_free_tier:false,source:'store'}),'welcome.key.ok');
assert.equal(keyMessage({ok:true,is_free_tier:null,source:'env'}),'welcome.key.ok');

// Step 3: amounts in the core's form (_usd), greater than zero; the run limit not above the story limit.
for(const good of ['5','0.5','10','0.000000001'])assert.ok(validUsd(good),good);
for(const bad of ['0','1e3','-1','',' 5','5,0','0.0000000001','12345678901','NaN'])assert.ok(!validUsd(bad),bad);
assert.equal(budgetProblem('5','1'),null);
assert.equal(budgetProblem('3','3'),null);
assert.equal(budgetProblem('1','2'),'welcome.budget.run_over');
assert.equal(budgetProblem('0','1'),'welcome.budget.invalid');
assert.equal(budgetProblem('5','x'),'welcome.budget.invalid');

// Cards in the page's language, an unavailable bundle keeps its reason.
const options=[{id:'cheap',name:{uk:'Найдешевший',en:'Cheapest'},description:{uk:'Опис',en:'About'},available:true,reason:null,models:{},price_10k_words_usd:'0.12'},
  {id:'best',name:{uk:'Найкращий',en:'Best'},description:{uk:'О',en:'A'},available:false,reason:'Немає доступної моделі Белетриста',models:{},price_10k_words_usd:null}];
assert.deepEqual(bundleCards(options,'en'),[{id:'cheap',name:'Cheapest',description:'About',price:'0.12',available:true,reason:null},
  {id:'best',name:'Best',description:'A',price:null,available:false,reason:'Немає доступної моделі Белетриста'}]);
assert.equal(bundleCards(options,'uk')[0].name,'Найдешевший');

// Step 4: exactly the fields of RouteUpdate; null revision for the first save, the route's own after it.
assert.deepEqual(budgetBody('balanced','3','0.5','author',null),{bundle_id:'balanced',budget_limit_usd:'3',run_limit_usd:'0.5',writing_mode:'author',expected_revision:null});
assert.equal(budgetBody('cheap','5','1','obscura',2).expected_revision,2);

// Step 6: one action per `first.next`, prices from the state; one progress line for both runs.
const {firstAction,progressLine}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
const first={next:'extract',expected_usd:{extract:'0.04',memory:'0.07'},extract:null,memory:null};
const NEXT=['consent','wait','topup','resume','review','extract','ages','build','done'];
const labels=new Set();
for(const next of NEXT){
  const action=firstAction({...first,next});
  assert.equal(action.kind,next);assert.equal(action.label,'welcome.first.'+next);labels.add(action.label);
}
assert.equal(labels.size,NEXT.length);
assert.deepEqual(firstAction(first).cost,{upper:null,expected:'0.04'});
assert.deepEqual(firstAction({...first,next:'build'}).cost,{upper:null,expected:'0.07'});
assert.deepEqual(firstAction({...first,next:'review'}).cost,{upper:null,expected:null});
assert.deepEqual(firstAction({...first,next:'build',expected_usd:{extract:null,memory:null}}).cost,{upper:null,expected:null});

assert.deepEqual(progressLine(first),{key:'welcome.progress',p0:'welcome.run.none',p1:'welcome.run.none'});
assert.deepEqual(progressLine({...first,extract:{run_id:'a',state:'running',quota:false},memory:null}),
  {key:'welcome.progress',p0:'welcome.run.active',p1:'welcome.run.none'});
assert.deepEqual(progressLine({...first,extract:{run_id:'a',state:'completed',quota:false},memory:{run_id:'b',state:'failed',quota:true}}),
  {key:'welcome.progress',p0:'welcome.run.done',p1:'welcome.run.quota'});
assert.deepEqual(progressLine({...first,extract:{run_id:'a',state:'paused',quota:false},memory:{run_id:'b',state:'pause_requested',quota:false}}),
  {key:'welcome.progress',p0:'welcome.run.stopped',p1:'welcome.run.active'});

// Wizard polish #32: step 7's memory rows by the scene they came from, open rows only, at most 12; the order inside a
// scene stays the server's.
assert.deepEqual(memoryRows([{text:'c',source_scene:6},{text:'a',source_scene:1},{text:'x',source_scene:1,closed:true},
  {text:'b',source_scene:2},{text:'a2',source_scene:1}]).map(row=>row.text),['a','a2','b','c']);
assert.equal(memoryRows(Array.from({length:20},(_,i)=>({text:String(i),source_scene:i}))).length,12);

// Wizard polish #30: a step button opens only steps up to the server's step; steps 6–7 need the wizard's book.
assert.equal(navAllowed('key',{step:'way',story:null}),false);
assert.equal(navAllowed('way',{step:'bundle',story:null}),true);
assert.equal(navAllowed('bundle',{step:'bundle',story:null}),true);
assert.equal(navAllowed('first',{step:'result',story:null}),false);
assert.equal(navAllowed('result',{step:'result',story:{id:'s'}}),true);
assert.equal(navAllowed('result',{step:'first',story:{id:'s'}}),false);
assert.equal(navAllowed('mode',{step:'way',story:null},'mode'),true);  // a step reached on the page, not yet in the facts
assert.equal(navAllowed('manuscript',{step:'way',story:null},'mode'),false);
assert.equal(navAllowed('bundle',{step:'manuscript',story:null},'way'),true);

// ONBOARDING-WIZARD-S16: the Claude way — its steps, the route kind, the route body, the soft rating warning, the mode.
const {visibleSteps,routeKind,claudeRouteBody,adultWarning,modeChoice}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
assert.deepEqual(visibleSteps('claude_chat'),['way','claude','mode','manuscript','first','result']);
assert.deepEqual(visibleSteps('openrouter'),['way','key','bundle','mode','manuscript','first','result']);
assert.deepEqual(visibleSteps(null),visibleSteps('openrouter'));
assert.equal(routeKind({record:{route_kind:'openrouter'},kind:'claude_chat'}),'openrouter');
assert.equal(routeKind({record:{route_kind:null},kind:'claude_chat'}),'claude_chat');
assert.equal(routeKind({record:{}}),null);
assert.deepEqual(claudeRouteBody('author',3),{kind:'claude_chat',writing_mode:'author',expected_revision:3});
assert.equal(claudeRouteBody('chat').expected_revision,null);
assert.equal(adultWarning({kind:'claude_chat',record:{},story:{content_rating:{sexual:1}}}),true);
assert.equal(adultWarning({kind:'claude_chat',record:{},story:{content_rating:{sexual:0}}}),false);
assert.equal(adultWarning({kind:'claude_chat',record:{},story:null}),false);
assert.equal(adultWarning({kind:'openrouter',record:{},story:{content_rating:{sexual:2}}}),false);
assert.equal(navAllowed('mode',{step:'claude',story:null},'claude'),false);
assert.equal(navAllowed('claude',{step:'manuscript',story:null}),true);
// The saved mode is kept only on a route of the same kind and only when that kind allows it.
assert.equal(modeChoice('claude_chat',null),'chat');
assert.equal(modeChoice('openrouter',null),'obscura');
assert.equal(modeChoice('claude_chat',{kind:'claude_chat',writing_mode:'author'}),'author');
assert.equal(modeChoice('claude_chat',{kind:'openrouter',writing_mode:'author'}),'chat');
assert.equal(modeChoice('openrouter',{kind:'claude_chat',writing_mode:'chat'}),'obscura');
assert.equal(modeChoice('openrouter',{kind:'openrouter',writing_mode:'author'}),'author');
assert.equal(modeChoice('openrouter',{kind:'openrouter',writing_mode:'chat'}),'obscura');

// ONBOARDING-WIZARD-S17: steps 6–7 of the Claude way — the progress line, what «Відкрити Claude ще раз» opens, the rest's action.
const {chatProgress,chatAction,REJECTED_LIMIT,restChatAction}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
assert.deepEqual(chatProgress({extract:{done:1,total:3,stale:false},memory:{done:0,total:2}}),{key:'welcome.claude.progress_extract',params:{p0:2,p1:3}});
assert.deepEqual(chatProgress({extract:{done:0,total:1,stale:false},memory:{done:0,total:2}}),{key:'welcome.claude.progress_extract',params:{p0:1,p1:1}});
assert.deepEqual(chatProgress({extract:{done:3,total:3,stale:false},memory:{done:1,total:2}}),{key:'welcome.claude.progress_memory',params:{p0:1,p1:2}});
assert.deepEqual(chatProgress({extract:null,memory:{done:0,total:2}}),{key:'welcome.claude.progress_memory',params:{p0:0,p1:2}});
assert.equal(chatAction({chat:{extract:{done:0,total:2}}}),'extract');
assert.equal(chatAction({chat:{extract:{done:2,total:2}}}),'memory');
assert.equal(chatAction({chat:{extract:null}}),'memory');
assert.equal(REJECTED_LIMIT,3);
const restState=(chat,{pending=false,ages=null}={})=>({first:{proposal_pending:pending},rest:{chat,ages}});
const restChat=(extract,memory={done:0,total:2},writable=true)=>({extract,memory,memory_writable:writable,rejected:0});
assert.deepEqual(restChatAction({first:{},rest:null}),{kind:'rest_none'});
assert.deepEqual(restChatAction(restState(restChat(null))),{kind:'rest_extract',stale:false});
assert.deepEqual(restChatAction(restState(restChat({done:1,total:2,stale:true}))),{kind:'rest_extract',stale:true});
assert.deepEqual(restChatAction(restState(restChat({done:1,total:2,stale:false}))),{kind:'rest_wait'});
assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false}),{pending:true})),{kind:'rest_review'});
for(const ages of [{missing:[{card_id:'A'}],minors:[],empty_cast:[]},{missing:[],minors:[{card_id:'B'}],empty_cast:[]},{missing:[],minors:[],empty_cast:['s3']}])
  assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false}),{ages})),{kind:'rest_ages'});
assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false}),{ages:{missing:[],minors:[],empty_cast:[]}})),{kind:'rest_memory'});
assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false},{done:0,total:2},false))),{kind:'rest_mode'});
assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false},{done:2,total:2}))),{kind:'rest_done'});

// Final review: a cast naming a missing card blocks the rest's memory too; the copied request belongs to one action only.
assert.deepEqual(restChatAction(restState(restChat({done:2,total:2,stale:false}),{ages:{missing:[],minors:[],empty_cast:[],dangling:[{card_id:'X',scene_ids:['s3']}]}})),{kind:'rest_ages'});
const {queryFor}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
assert.equal(queryFor({action:'extract',story_id:'A',query:'q'},'extract','A'),'q');
assert.equal(queryFor({action:'extract',story_id:'A',query:'q'},'memory','A'),null);
assert.equal(queryFor({action:'memory',story_id:'A',query:'q'},'rest_memory','A'),null);
assert.equal(queryFor(null,'extract','A'),null);
assert.equal(queryFor(null,undefined,'A'),null);  // cross-review: a step-7 state without an action
assert.equal(queryFor({action:'extract',story_id:'A',query:'q'},'extract','B'),null);  // another book's request

const {chatRouteBody}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
assert.deepEqual(visibleSteps('codex_chat'),['way','codex','mode','manuscript','first','result']);
assert.equal(modeChoice('codex_chat',null),'chat');
assert.equal(modeChoice('codex_chat',{kind:'codex_chat',writing_mode:'author'}),'author');
assert.deepEqual(chatRouteBody('codex_chat','author',3),{kind:'codex_chat',writing_mode:'author',expected_revision:3});

// LOCATION-ENTRIES §5: a pending proposal of the pass over places is not the wizard's review (the server gives no
// `proposal_pending` for it); steps 6 and 7 link to «Локації», where it is reviewed.
const {placesProposalHref}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));
assert.equal(placesProposalHref({story:{id:'a b'},first:{proposal_pending:false,proposal_scope:'places'}}),'/stories/a%20b/locations');
assert.equal(placesProposalHref({story:{id:'A'},first:{proposal_pending:true,proposal_scope:'all'}}),null);
assert.equal(placesProposalHref({story:{id:'A'},first:{proposal_pending:false,proposal_scope:null}}),null);
assert.equal(placesProposalHref({story:null,first:null}),null);
const placesRest={first:{proposal_pending:false,proposal_scope:'places'},rest:{chat:restChat({done:2,total:2,stale:false}),ages:null}};
assert.deepEqual(restChatAction(placesRest),{kind:'rest_memory'});
