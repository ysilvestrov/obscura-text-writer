// CALLS-AND-COSTS: the preview panels and the line of a run's plan.
import assert from 'node:assert/strict';
import {setLocale} from '../../../src/storygen/web/static/i18n.js';
import {costText as extractCost,summaryText as extractSummary} from '../../../src/storygen/web/static/character-extract.js';
import {settingSummary,runPlanText,workspaceModelTexts} from '../../../src/storygen/web/static/amounts.js';

// A price of a panel: the server's string, or unknown for a malformed sum.
assert.equal(extractCost({total_usd:'0.0200'}),'Вартість — не більше 0.0200 $');
for(const total_usd of ['-20','NaN',''])assert.equal(extractCost({total_usd,reason:null}),'Вартість невідома');

const extract={scenes_count:2,groups:[1]};
assert.equal(extractSummary({...extract,calls_bound:4}),'Буде прочитано сцен: 2, груп: 1; викликів моделі — не більше 4');
assert.equal(extractSummary({scenes_count:0,groups:[],calls_bound:0}),'Буде прочитано сцен: 0, груп: 0. Модельних викликів не буде.');
assert.equal(extractSummary({...extract,calls_bound:-2}),'Буде прочитано сцен: 2, груп: 1. Кількість викликів невідома.');

assert.equal(settingSummary(1,2),'Сцен: 1; викликів моделі: 2');
assert.equal(settingSummary(1,0),'Сцен: 1. Модельних викликів не буде.');
assert.equal(settingSummary(1,NaN),'Сцен: 1. Кількість викликів невідома.');

// The plan of a run: without a number to show, the model and the source stay.
const plan=(calls,mode='stage')=>runPlanText(mode,'openrouter / m',calls,'чернетка');
assert.equal(plan(5),'План: openrouter / m · до 5 викл. · чернетка');
assert.equal(plan(5,'audit'),'План: openrouter / m · до 5 викл.');
for(const calls of [0,-2,NaN,undefined])assert.deepEqual([plan(calls),plan(calls,'audit')],['План: openrouter / m · чернетка','План: openrouter / m']);

// The model card of the workspace: the short line and the details.
assert.deepEqual(workspaceModelTexts('openrouter / m',5,'чернетка'),['openrouter / m · до 5 викл.','Заплановано до 5 модельних викликів (Джерело: чернетка)']);
assert.deepEqual(workspaceModelTexts('openrouter / m',0,'чернетка'),['openrouter / m','Модельних викликів не буде. (Джерело: чернетка)']);
assert.deepEqual(workspaceModelTexts('openrouter / m',undefined,'чернетка'),['openrouter / m','Кількість викликів невідома. (Джерело: чернетка)']);

setLocale('en');
assert.equal(settingSummary(1,0),'Scenes: 1. No model calls will be made.');
assert.equal(plan(0),'Planned: openrouter / m · чернетка');
setLocale('uk');
