// RUN-AUTO-RETRY-S08: the consent texts name the automatic retries of the server's bound, in Ukrainian and English.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
// The application serves ES modules directly, without a Node package manifest.
const source=readFileSync(new URL('../../../src/storygen/web/static/run-readiness.js',import.meta.url),'utf8').replace("'./i18n.js'",JSON.stringify(new URL('../../../src/storygen/web/static/i18n.js',import.meta.url).href)).replace("'./provider-key.js'",JSON.stringify(new URL('../../../src/storygen/web/static/provider-key.js',import.meta.url).href)).replace("'./amounts.js'",JSON.stringify(new URL('../../../src/storygen/web/static/amounts.js',import.meta.url).href));
const {setLocale}=await import(new URL('../../../src/storygen/web/static/i18n.js',import.meta.url).href);
const {confirmationText,memoryBuildSummary}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
// RUN-AUTO-RETRY: a preview the author can confirm names the automatic retries its call bound includes; a refused preview,
// a missing field and 0 say nothing about them.
{
  const roles={memory:{provider:'openrouter',model:'m'}},cost={per_call_usd:'0.0403',total_usd:'0.2015',reason:null};
  const tail='\nmemory: openrouter / m\nВартість: до $0.2015 (верхня межа).\nЗапустити?';
  assert.equal(confirmationText({ready:true,calls:5,auto_retries:2,roles,cost}),
    'Заплановано до 5 модельних викликів, з них автоматичних повторів після збою — до 2.'+tail);
  assert.equal(confirmationText({ready:true,calls:5,auto_retries:0,roles,cost}),'Заплановано до 5 модельних викликів.'+tail);
  assert.equal(confirmationText({ready:true,calls:5,roles,cost}),'Заплановано до 5 модельних викликів.'+tail);
  assert.equal(confirmationText({ready:false,reason:'x',calls:5,auto_retries:2,roles,cost}),'Заплановано до 5 модельних викликів.'+tail);
  assert.equal(confirmationText({ready:false,can_confirm:true,calls:5,auto_retries:1,roles,cost}),
    'Заплановано до 5 модельних викликів, з них автоматичних повторів після збою — до 1.'+tail);
  const plan={ready:true,calls:6,auto_retries:3,roles:{memory:{provider:'openrouter',model:'m'}},plan_fingerprint:'f'.repeat(64),cost};
  assert.equal(confirmationText(plan),
    'Викликів не більше 6, верхня межа ціни $0.2015.\nЗ них автоматичних повторів після збою — до 3.\nАрхіваріус: openrouter / m\nПродовжити запуск?');
  assert.equal(confirmationText({...plan,auto_retries:0}),'Викликів не більше 6, верхня межа ціни $0.2015.\nАрхіваріус: openrouter / m\nПродовжити запуск?');
  assert.equal(confirmationText({...plan,ready:false,reason:'x'}),'Викликів не більше 6, верхня межа ціни $0.2015.\nАрхіваріус: openrouter / m\nПродовжити запуск?');
  assert.equal(memoryBuildSummary(4,2,{ready:true,calls:9,auto_retries:4}),
    'Сцен: 4 (від сцени 2) · викликів моделі Архіваріуса: до 9, з них автоматичних повторів після збою — до 4');
  assert.equal(memoryBuildSummary(4,2,{ready:true,calls:5}),'Сцен: 4 (від сцени 2) · викликів моделі Архіваріуса: 5');
  assert.equal(memoryBuildSummary(4,2,{ready:false,reason:'x',calls:9,auto_retries:4}),'Сцен: 4 (від сцени 2) · викликів моделі Архіваріуса: 9');
  setLocale('en');
  assert.equal(confirmationText({ready:true,calls:5,auto_retries:2,roles,cost}),
    'Up to 5 model calls planned, including automatic retries after a failure: up to 2.\nmemory: openrouter / m\nCost: up to $0.2015 (upper bound).\nStart?');
  assert.equal(confirmationText(plan),
    'At most 6 calls, upper price bound $0.2015.\nIncluding automatic retries after a failure: up to 3.\nArchivist: openrouter / m\nContinue the run?');
  assert.equal(memoryBuildSummary(4,2,{ready:true,calls:9,auto_retries:4}),
    'Scenes: 4 (from scene 2) · Archivist model calls: up to 9, including automatic retries after a failure: up to 4');
  setLocale('uk');
}
console.log('run readiness auto retry passed');
