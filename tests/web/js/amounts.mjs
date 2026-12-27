// CALLS-AND-COSTS: the number of model calls and the sums the interface shows. Task 1: the consent texts.
import assert from 'node:assert/strict';
import {setLocale} from '../../../src/storygen/web/static/i18n.js';
import {callCount,moneyValue,rateText,callsNote,callsAndCostText} from '../../../src/storygen/web/static/amounts.js';
import {confirmationText,continuationText,costLine,memoryBuildSummary} from '../../../src/storygen/web/static/run-readiness.js';
import {previewLines as factLines,factConfirmationText} from '../../../src/storygen/web/static/fact-run.js';
import {fixLines} from '../../../src/storygen/web/static/link-fix.js';
import {previewLines as literaryLines} from '../../../src/storygen/web/static/literary-run.js';

const NO_CALLS='Модельних викликів не буде.',CALLS_UNKNOWN='Кількість викликів невідома.',COST_UNKNOWN='Вартість невідома.';
const BAD_COUNTS=[-2,1.5,NaN,Infinity,'2',null,undefined],BAD_SUMS=['-20','NaN','Infinity','',' ',-0.01,NaN];
const cloud={provider:'openrouter',model:'m'},local={provider:'local',model:'m'};

assert.deepEqual([0,1,23].map(callCount),[0,1,23]);
assert.deepEqual(BAD_COUNTS.map(callCount),BAD_COUNTS.map(()=>null));
assert.deepEqual([0,2.5,'0.0000','0.2015'].map(moneyValue),[0,2.5,0,0.2015]);
assert.deepEqual([...BAD_SUMS,null,undefined,true].map(moneyValue),[...BAD_SUMS,null,undefined,true].map(()=>null));
assert.deepEqual(['0.15',0,'-1',null,undefined].map(rateText),['0.15',0,'—','—','—']);
assert.deepEqual([callsNote(3),callsNote(0),callsNote(-2)],['',NO_CALLS,CALLS_UNKNOWN]);

// CALLS-AND-COSTS-S01: a run that makes no call says so, without a number and without a price.
assert.equal(confirmationText({ready:true,reason:null,roles:{},calls:0,evaluator:null,auto_retries:0}),NO_CALLS+'\nЗапустити?');  // memory_carry
assert.equal(confirmationText({ready:true,plan_fingerprint:'f',roles:{memory:cloud},calls:0,cost:{total_usd:'0.0000',reason:null}}),  // memory_entities
  NO_CALLS+'\nАрхіваріус: openrouter / m\nПродовжити запуск?');
assert.equal(confirmationText({ready:true,roles:{editor:cloud},calls:0,cost:{total_usd:'0.0000',reason:null}}),NO_CALLS+'\neditor: openrouter / m\nЗапустити?');  // edit_loop
assert.equal(confirmationText({ready:true,roles:{auditor:cloud},links:[],calls:0,cost:{total_usd:'0.0000',reason:null}}),NO_CALLS+'\nЗапустити перевірку?');
assert.equal(continuationText({after_acceptance:{ready:true,calls:0,cost:{total_usd:'0.0000',reason:null}}}).split('\n').at(-1),NO_CALLS);
assert.equal(callsAndCostText(0,{total_usd:'0.0000'},false),NO_CALLS);
assert.equal(callsAndCostText(0,{total_usd:null,reason:null},true),NO_CALLS);
const facts={ready:true,scenes:[],model:cloud,measured:{model:'m',effort:'e'},cost:{total_usd:'0.0000',reason:null}};
assert.equal(factConfirmationText({...facts,calls:0,calls_bound:4}).split('\n')[0],NO_CALLS);

// CALLS-AND-COSTS-S02: a malformed count reads as unknown; a good bound stays.
for(const calls of BAD_COUNTS){
  assert.equal(confirmationText({ready:true,auto_retries:2,roles:{editor:cloud},calls,cost:{total_usd:'0.2000'}}),
    CALLS_UNKNOWN+'\neditor: openrouter / m\nВартість: до $0.2000 (верхня межа).\nЗапустити?');
  assert.equal(callsAndCostText(calls,{total_usd:'0.2000'},false),CALLS_UNKNOWN+' Вартість: до $0.2000 (верхня межа).');
  assert.equal(callsAndCostText(calls,{total_usd:'-20'},false),CALLS_UNKNOWN+' '+COST_UNKNOWN);
}
assert.equal(confirmationText({ready:true,plan_fingerprint:'f',auto_retries:2,roles:{memory:cloud},calls:-2,cost:{total_usd:'0.2000'}}),
  CALLS_UNKNOWN+' Вартість: до $0.2000 (верхня межа).\nАрхіваріус: openrouter / m\nПродовжити запуск?');
assert.equal(memoryBuildSummary(4,2,{ready:true,calls:-2,auto_retries:1}),'Сцен: 4 (від сцени 2) · Кількість викликів невідома');
assert.equal(memoryBuildSummary(4,2,{ready:true,calls:0}),'Сцен: 4 (від сцени 2) · Модельних викликів не буде');
assert.equal(memoryBuildSummary(4,2,{ready:true,calls:5,auto_retries:1.5}),'Сцен: 4 (від сцени 2) · викликів моделі Архіваріуса: 5');

// The notes about the number of calls go with the number.
assert.equal(confirmationText({ready:true,roles:{auditor:cloud},links:[],calls:-2,cost:{total_usd:'0.2000'}}),
  CALLS_UNKNOWN+'\nВартість: до $0.2000 (верхня межа).\nЗапустити перевірку?');

// CALLS-AND-COSTS-S03: a malformed sum is an unknown price, never a free run.
for(const total_usd of BAD_SUMS){
  assert.equal(costLine({total_usd,reason:null}),COST_UNKNOWN);
  assert.equal(callsAndCostText(4,{total_usd,typical_usd:'0.1'},false),'Викликів не більше 4. Вартість невідома.');
}
assert.equal(callsAndCostText(4,{total_usd:'0.2000',typical_usd:'-1'},false),'Викликів не більше 4, верхня межа ціни $0.2000.');
assert.equal(costLine({total_usd:null,reason:null}),'Без оплати провайдеру за виклики.');

// Every dialog that joins the count and the sum follows the same table.
const broken={calls:-2,cost:{total_usd:'-20',typical_usd:'-20',reason:null}},unknown=CALLS_UNKNOWN+' '+COST_UNKNOWN;
const texts=lines=>lines.map(line=>line());
assert.ok(texts(factLines('memory_facts',{...facts,...broken,calls_bound:-2})).includes(unknown));
assert.ok(texts(fixLines({...broken,ready:true,model:cloud},'prose')).includes(unknown));
const literary={...broken,reading:null,model:cloud,scenes:[{scene_id:'s',source:'draft'}],versions:{s:'v'},overview:{included:true}};
const overview='Огляд може коштувати трохи більше за показане: він отримає ще й зауваги, знайдені цим запуском.';
assert.ok(texts(literaryLines(literary)).includes(unknown));
for(const calls of [-2,0])assert.ok(!texts(literaryLines({...literary,calls,cost:{total_usd:'0.2000'}})).includes(overview));
assert.ok(!texts(literaryLines({...literary,calls:2})).includes(overview));
assert.ok(texts(literaryLines({...literary,calls:2,cost:{total_usd:'0.2000',typical_usd:'0.1000'}})).includes(overview));

// CALLS-AND-COSTS-S04: a real zero price of a run that does call stays.
assert.equal(callsAndCostText(2,{total_usd:'0.0000'},false),'Викликів не більше 2, верхня межа ціни $0.0000.');
assert.equal(callsAndCostText(2,{total_usd:null,reason:null},true),'Заплановано до 2 модельних викликів. Без оплати провайдеру за виклики.');

setLocale('en');
assert.deepEqual([callsNote(0),callsNote(-2),costLine({total_usd:'NaN'})],['No model calls will be made.','The number of calls is unknown.','The cost is unknown.']);
setLocale('uk');
