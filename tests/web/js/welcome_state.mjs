import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {keyMessage,bundleCards,budgetBody,validUsd,budgetProblem}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/welcome-state.js'));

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
