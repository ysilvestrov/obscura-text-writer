// CALLS-AND-COSTS-S04, S05: calls made, money spent and model prices. A real zero stays; a malformed number never shows.
import assert from 'node:assert/strict';
import {progressText} from '../../../src/storygen/web/static/run-progress.js';
import {addRunCost,runCostText,usageUsd} from '../../../src/storygen/web/static/run-summary.js';
import {usd,menuBudgetText} from '../../../src/storygen/web/static/budget-format.js';
import {countText,callsText,columnTotal,estimatedText,estimatedSceneText,ratioText,historyTsv} from '../../../src/storygen/web/static/budget-history-format.js';
import {modelMetadataLabel} from '../../../src/storygen/web/static/model-catalog.js';
import {formatPrice} from '../../../src/storygen/web/static/model-picker.js';

const run={request:{mode:'memory_facts'}},base={calls:{done:5,planned:23},spent_usd:'0.4000',spent_known:true,bound_usd:'2.1000'};
const progress=change=>progressText(run,{...base,...change},[]);
const counts=change=>progress(change).counts;

// S04: real zeros.
assert.equal(counts({calls:{done:0,planned:23},spent_usd:'0.0000'}),'Викликів: 0 / 23 · Витрачено: $0.0000 з $2.10 (верхня межа)');
assert.equal(counts({calls:{done:0,planned:0},spent_usd:'0.0000',bound_usd:null}),'');
assert.equal(counts({calls:{done:2,planned:0},spent_usd:'0.0000',bound_usd:null}),'Викликів: 2');
assert.equal(usd(0),'$0');
assert.equal(menuBudgetText({exposure_nanos:0,limit_nanos:null}),'Бюджет · витрачено $0');

// S05: malformed numbers.
for(const planned of [-2,NaN,1.5,'23'])assert.equal(counts({calls:{done:5,planned},spent_usd:'0.0000',bound_usd:null}),'Викликів: 5');
for(const done of [-2,NaN,1.5,null,undefined]){
  assert.equal(counts({calls:{done,planned:23},spent_usd:'0.0000',bound_usd:null}),'Викликів: — / 23');
  assert.equal(progress({calls:{done,planned:23}}).fraction,null);
}
for(const spent_usd of ['-20','NaN',''])assert.equal(counts({spent_usd}),'Викликів: 5 / 23 · Витрачено: $— з $2.10 (верхня межа)');
for(const bound_usd of ['-20','NaN',''])assert.equal(counts({bound_usd}),'Викликів: 5 / 23 · Витрачено: $0.40');

assert.deepEqual([usageUsd({cost:-2}),usageUsd({cost:{usd:-2}}),usageUsd({cost:0})],[null,null,0]);
assert.equal(runCostText(addRunCost(null,'r','a',{cost:-2}),'r'),'$—');
assert.deepEqual([usd(-2e9),usd(NaN),usd(null)],['$—','$—','не задано']);

assert.deepEqual([countText(0,0),countText(2,6000000),countText(2,-1),countText(-2,6000000)],['0','2 · $0,006','2 · $—','—']);
assert.deepEqual([callsText(0),callsText(4),callsText(-2),callsText(NaN)],['0','4','—','—']);
assert.deepEqual([estimatedText({estimated_nanos:null}),estimatedText({estimated_nanos:-1})],['—','$—']);
assert.equal(estimatedSceneText({estimated_nanos:1200000,estimated_missing:-3}),'$0,0012');
// One malformed scene makes the whole total unknown, never a smaller sum.
const rows=[{calls:2,actual_nanos:1000000000},{calls:3,actual_nanos:-1}];
assert.deepEqual([usd(columnTotal(rows,'actual_nanos')),callsText(columnTotal(rows,'calls'))],['$—','5']);
assert.equal(callsText(columnTotal([{calls:5},{calls:-2}],'calls')),'—');
assert.deepEqual([columnTotal([{actual_nanos:1},{actual_nanos:null}],'actual_nanos'),columnTotal([{calls:2},{}],'calls')],[NaN,NaN]);
assert.equal(columnTotal([],'calls'),0);
assert.equal(ratioText({actual_nanos:-1,estimated_nanos:5}),'—');
const call={sent_at:'2026-12-27T10:00:00Z',scene_id:'s',provider:'p',model:'m',estimated_nanos:-1,actual_nanos:-1,unconfirmed_nanos:0,input_tokens:1,output_tokens:1};
assert.deepEqual(historyTsv({scenes:[{scene_id:'s',number:1,title:'А'}],calls:[call]}).split('\r\n')[1].split('\t').slice(5,9),['','','0','']);

// Prices: OpenRouter gives -1 for its router models.
const label=modelMetadataLabel({tariff:{expires_at:'2030-01-01T00:00:00Z',kind:'official',input_per_million:'-1',output_per_million:'0.60',request_usd:null}},Date.parse('2026-12-27'));
assert.ok(label.endsWith('Вхід: — USD / 1 000 000 токенів; вихід: 0.60 USD / 1 000 000 токенів; запит: — USD.'),label);
assert.deepEqual([formatPrice('-1'),formatPrice('0'),formatPrice('0.6')],['—','0','0.6']);
