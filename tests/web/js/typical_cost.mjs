// TYPICAL-COST: the usual price beside the bound at the places that name the price of planned calls (the memory build
// is in memory-build.spec.mjs: its module needs the page), and the consent
// text that is compared without it.
import assert from 'node:assert/strict';
import {setLocale} from '../../../src/storygen/web/static/i18n.js';
import {bothSums,callsAndCostText,settingCost} from '../../../src/storygen/web/static/amounts.js';
import {confirmationText,continuationText,costLine,withoutTypical} from '../../../src/storygen/web/static/run-readiness.js';
import {costText as extractCost} from '../../../src/storygen/web/static/character-extract.js';

const cost=(typical_usd,total_usd='2.5843')=>({per_call_usd:'0.0630',total_usd,typical_usd,reason:null});
const PLACES=[costLine,extractCost,settingCost],all=value=>PLACES.map(place=>place(value));

// Both sums are the server's strings, in one sentence at every place.
assert.deepEqual(all(cost('0.04')),Array(3).fill('Орієнтовно $0.04, не більше $2.5843.'));
assert.equal(callsAndCostText(44,cost('0.04'),false),'Викликів не більше 44. Орієнтовно $0.04, не більше $2.5843.');
assert.equal(callsAndCostText(undefined,cost('0.04'),false),'Кількість викликів невідома. Орієнтовно $0.04, не більше $2.5843.');

// Without a usual price each place says what it said about the bound.
const BOUND=['Вартість: до $2.5843 (верхня межа).','Вартість — не більше 2.5843 $','Вартість — не більше 2.5843 $'];
for(const typical of [null,undefined,'-1','NaN','']){
  assert.deepEqual(all(cost(typical)),BOUND);
  assert.equal(callsAndCostText(44,cost(typical),false),'Викликів не більше 44, верхня межа ціни $2.5843.');
}
// Without a bound the usual price is not shown.
assert.deepEqual(all(cost('0.04','NaN')),['Вартість невідома.','Вартість невідома','Вартість невідома']);
assert.equal(callsAndCostText(44,cost('0.04','NaN'),false),'Викликів не більше 44. Вартість невідома.');
assert.equal(bothSums(null),null);

// The consent of a run and of a resume.
const roles={memory:{provider:'openrouter',model:'m'}},run={ready:true,calls:2,roles,cost:cost('0.04')};
assert.equal(confirmationText(run),'Заплановано до 2 модельних викликів.\nmemory: openrouter / m\nОрієнтовно $0.04, не більше $2.5843.\nЗапустити?');
assert.equal(confirmationText({...run,plan_fingerprint:'f'}),'Викликів не більше 2. Орієнтовно $0.04, не більше $2.5843.\nАрхіваріус: openrouter / m\nПродовжити запуск?');

// A usual price that moved behind the dialog is the same consent; another bound is not.
const agreed=value=>confirmationText(withoutTypical({...run,cost:cost(...value)}));
assert.equal(agreed(['0.04']),agreed(['0.05']));
assert.equal(agreed(['0.04']),agreed([null]));
assert.notEqual(agreed(['0.04']),agreed(['0.04','2.6000']));
const next=value=>continuationText(withoutTypical({ready:true,after_acceptance:{finished:false,ready:true,calls:1,cost:cost(...value)}}));
assert.equal(next(['0.04']),next(['0.05']));
assert.notEqual(next(['0.04']),next(['0.04','2.6000']));
assert.deepEqual([withoutTypical(null),withoutTypical({ready:false})],[null,{ready:false}]);

setLocale('en');
assert.deepEqual(all(cost('0.04')),Array(3).fill('About $0.04, at most $2.5843.'));
assert.equal(callsAndCostText(44,cost('0.04'),false),'At most 44 calls. About $0.04, at most $2.5843.');
assert.equal(costLine(cost(null)),'Cost: up to $2.5843 (upper bound).');
