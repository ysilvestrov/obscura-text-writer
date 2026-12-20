import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
// The application serves ES modules directly, without a Node package manifest.
const source=readFileSync(new URL('../../../src/storygen/web/static/run-readiness.js',import.meta.url),'utf8').replace("'./i18n.js'",JSON.stringify(new URL('../../../src/storygen/web/static/i18n.js',import.meta.url).href)).replace("'./provider-key.js'",JSON.stringify(new URL('../../../src/storygen/web/static/provider-key.js',import.meta.url).href));
const {setLocale}=await import(new URL('../../../src/storygen/web/static/i18n.js',import.meta.url).href);
const {operationReason,confirmationText,continuationText,costLine,runKind,controlReason,materialReason,editorLoopOperation,memoryBuildSummary}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
assert.match(operationReason({dirty:true},{ready:true}),/збережіть/);
assert.match(operationReason({saving:true},{ready:true}),/збереження/);
assert.equal(operationReason({},{ready:false,reason:'Немає чернетки'}),'Немає чернетки');
assert.equal(operationReason({},{ready:true}),'');
assert.equal(operationReason({},{ready:false,can_confirm:true,memory_review:{fingerprint:'approved'}}),'');
const reuse=confirmationText({calls:1,roles:{memory:{provider:'local',model:'memory-model'}},memory_review:{memory_scene_number:8,changed_version_count:6,changed_text_count:0,risk:false}});
assert.match(reuse,/Тексти справді змінено: 0/);assert.match(reuse,/дослівно збігаються/);
const risky=confirmationText({calls:1,roles:{},memory_review:{memory_scene_number:8,changed_version_count:1,changed_text_count:1,risk:true}});
assert.match(risky,/Факти можуть не відповідати/);
const confirmation=confirmationText({calls:1,roles:{memory:{provider:'local',model:'memory-model'}},evaluator:null});
assert.match(confirmation,/memory-model/);assert.doesNotMatch(confirmation,/writer|editor|Оцінювач/);
assert.doesNotMatch(confirmation,/непідтвердженим ядром/);
const unconfirmed=confirmationText({calls:2,roles:{writer:{provider:'local',model:'w'}},warnings:['Увага'],unconfirmed_core_scenes:3,cost:{per_call_usd:'0.0403',total_usd:'0.0806',reason:null}});
assert.match(unconfirmed,/Увага\nСцен із непідтвердженим ядром пам’яті: 3\. Автоматичний режим не чекає підтвердження\.\nВартість/);
assert.doesNotMatch(confirmationText({calls:1,roles:{},unconfirmed_core_scenes:0}),/ядром/);
// BUDGET-001-S06: the consent dialog of a run names the server's bound, else its reason, else says nothing is paid; a preview
// without `cost` (refused before its calls are known) claims nothing about the price.
{
  const base={calls:2,roles:{memory:{provider:'openrouter',model:'m'}}};
  const head='Заплановано до 2 модельних викликів.\nmemory: openrouter / m\n';
  assert.equal(confirmationText({...base,cost:{per_call_usd:'0.0403',total_usd:'0.0806',reason:null}}),head+'Вартість: до $0.0806 (верхня межа).\nЗапустити?');
  assert.equal(confirmationText({...base,cost:{per_call_usd:null,total_usd:null,reason:'Ціна моделі застаріла; оновіть ціни в налаштуваннях'}}),
    head+'Суму не пораховано: Ціна моделі застаріла; оновіть ціни в налаштуваннях\nЗапустити?');
  assert.equal(confirmationText({...base,cost:{per_call_usd:null,total_usd:null,reason:null}}),head+'Без оплати провайдеру за виклики.\nЗапустити?');
  assert.equal(confirmationText(base),head+'Запустити?');
  assert.equal(costLine(undefined),'');
  assert.equal(costLine({per_call_usd:null,total_usd:null,reason:null}),'Без оплати провайдеру за виклики.');
  setLocale('en');
  assert.equal(confirmationText({...base,cost:{per_call_usd:'0.0403',total_usd:'0.0806',reason:null}}),
    'Up to 2 model calls planned.\nmemory: openrouter / m\nCost: up to $0.0806 (upper bound).\nStart?');
  setLocale('uk');
}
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
assert.equal(runKind('failed'),'error');assert.equal(runKind('completed'),'success');assert.equal(runKind('interrupted'),'warning');
assert.ok(controlReason('pause',null));assert.ok(controlReason('pause',{state:'completed'}));
assert.equal(controlReason('pause',{state:'running'}),'');
assert.ok(controlReason('resume',{state:'interrupted'}));
assert.equal(controlReason('repeat',{state:'interrupted'}),'');
assert.ok(materialReason('latest',{},[]));
assert.equal(materialReason('latest',{},[{}]),'');
assert.ok(materialReason('proposal',{},[{request:{mode:'prepare'},state:'failed'}]));
assert.equal(materialReason('proposal',{},[{request:{mode:'prepare'},state:'completed'}]),'');
assert.ok(materialReason('apply',{mode:'plan'},[]));
assert.equal(materialReason('apply',{mode:'blueprint',dirty:true},[]),'');
console.log('Run readiness and feedback regressions passed');
// EDIT-LOOP: the server fills the pass limit from the editor settings, so the call count comes as is.
const loop=editorLoopOperation({ready:true,calls:3,roles:{editor:{provider:'local',model:'editor-model'}},warnings:[]});
assert.equal(loop.calls,3);assert.match(confirmationText(loop),/до 3 модельних/);
assert.match(confirmationText(loop),/один підсумковий перегляд/);
assert.doesNotMatch(confirmationText(loop),/writer|memory/);
const remaining=editorLoopOperation({ready:true,calls:8,edit_loop_scenes:2,edit_pass_limit:3,roles:{editor:{provider:'local',model:'editor'}}});
assert.equal(remaining.calls,8);
assert.match(confirmationText(remaining),/для кожної сцени/);
// VALID-LINKS §9: the scene check lists the links it visits in reading order and says the count is an upper bound.
const audit=confirmationText({ready:true,calls:2,roles:{auditor:{provider:'local',model:'auditor-model'}},warnings:[],
  links:[{link:'brief',status:'unchecked',reason:null},{link:'prose',status:'discrepancy',reason:'x'},{link:'memory',status:'unchecked',reason:null}]});
assert.match(audit,/Зв’язки до перевірки: завдання, проза, пам’ять\./);
assert.match(audit,/межа/);assert.match(audit,/auditor-model/);
assert.doesNotMatch(confirmation,/Зв’язки до перевірки/);
{
  const short=(mode,state)=>({id:mode+state,story_id:'s',request_id:'q',state,created_at:'2026-01-01T00:00:00+00:00',request:{story_id:'s',mode},impact:null});
  const history=[short('prepare','completed'),short('stage','completed')];
  assert.equal(materialReason('proposal',{},history),'');
  assert.equal(materialReason('latest',{},history),'');
  assert.ok(materialReason('proposal',{},[short('prepare','failed'),short('stage','completed')]));
}

// A stopped audit run (VALID-RUN-S16): resume is blocked while the first link it visits awaits the author, and a run
// with nothing left to check is finished without the consent dialog.
{
  const {auditResumeReason,auditFinishable}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
  const audit={ready:true,calls:0,roles:{auditor:{provider:'venice',model:'m'}},plan_fingerprint:'f',cost:{total_usd:'0.0000'}};
  assert.equal(auditResumeReason({...audit,links:[{link:'brief',status:'discrepancy'}],awaiting_decision:{scene_id:'s',link:'brief',status:'discrepancy'}}),
    'Спершу вирішіть зв’язок «завдання ↔ план» у панелі «Узгодженість сцени»');
  assert.equal(auditResumeReason({...audit,links:[]}),'');
  assert.equal(auditResumeReason({...audit,calls:1,links:[{link:'prose',status:'unchecked'}],awaiting_decision:null}),'');
  assert.equal(auditResumeReason(null),'');
  assert.equal(auditFinishable({...audit,links:[],awaiting_decision:null}),true);
  assert.equal(auditFinishable({...audit,links:[{link:'brief',status:'discrepancy'}],awaiting_decision:{link:'brief'}}),false);
  assert.equal(auditFinishable({...audit,ready:false,links:[]}),false);
  assert.equal(auditFinishable({ready:true,calls:0,roles:{memory:{}},evaluator:null}),false);  // not an audit run
}

// CHARACTER-EXTRACT, MEMORY-ENTITIES: resuming shows the Archivist, the calls that are left and their bound, not the auditor's link check.
{
  const plan={ready:true,calls:3,roles:{memory:{provider:'venice',model:'memory-model'}},evaluator:null,warnings:['Увага'],
    plan_fingerprint:'f'.repeat(64),groups:[['c1']],cost:{per_call_usd:'0.0100',total_usd:'0.0300',reason:null}};
  const text=confirmationText(plan);
  assert.equal(text,'Викликів не більше 3, верхня межа ціни $0.0300.\nАрхіваріус: venice / memory-model\nПопередження:\nУвага\nПродовжити запуск?');
  assert.match(confirmationText({...plan,cost:{per_call_usd:null,total_usd:null,reason:'Ціни немає'}}),/не більше 3\. Вартість невідома: Ціни немає/);
  const none={per_call_usd:null,total_usd:null,reason:null},tail='Попередження:\nУвага\nПродовжити запуск?';
  // No cloud call: nothing is paid to a provider.
  assert.equal(confirmationText({...plan,roles:{memory:{provider:'local',model:'memory-model'}},cost:none}),
    'Заплановано до 3 модельних викликів. Без оплати провайдеру за виклики.\nАрхіваріус: local / memory-model\n'+tail);
  // A resume of a run started without a price has no sum and no reason either, though its model is paid: never called free.
  assert.equal(confirmationText({...plan,cost:none}),'Викликів не більше 3. Вартість невідома.\nАрхіваріус: venice / memory-model\n'+tail);
  // A preview without `cost` claims nothing about a free run.
  assert.equal(confirmationText({...plan,roles:{memory:{provider:'local',model:'memory-model'}},cost:null}),
    'Викликів не більше 3. Вартість невідома.\nАрхіваріус: local / memory-model\n'+tail);
  // A failed run can be cancelled (it publishes what is done); a published one can be neither repeated nor cancelled.
  for(const [mode,phase] of [['character_extract','reading'],['memory_entities','marking']]){
    const run=(state,checkpoint)=>({state,request:{mode},checkpoint});
    assert.equal(controlReason('cancel',run('failed',{phase})),'',mode);
    assert.notEqual(controlReason('cancel',run('failed',{phase:'done'})),'');
    assert.notEqual(controlReason('cancel',run('failed',null)),'');
    assert.equal(controlReason('repeat',run('failed',{phase})),'');
    assert.equal(controlReason('repeat',run('failed',null)),'');
    for(const state of ['failed','cancelled','interrupted'])assert.notEqual(controlReason('repeat',run(state,{phase:'done'})),'',mode+state);
    assert.notEqual(controlReason('resume',run('paused',{phase:'done'})),'');
  }
}

// BUDGET-001-S06: «continue after the accepted stage» names the bound of the stages behind the accepted one.
{
  const ask='Продовжити після вибраного результату без повтору цього етапу? Наступні етапи можуть викликати налаштовані моделі.';
  const after=extra=>({ready:false,reason:'Потрібне рішення',cost:{total_usd:'9.0000'},after_acceptance:{finished:false,ready:true,calls:2,...extra}});
  assert.equal(continuationText(after({cost:{per_call_usd:'0.0403',total_usd:'0.0806',reason:null}})),ask+'\nВартість: до $0.0806 (верхня межа).');
  assert.equal(continuationText(after({cost:{per_call_usd:null,total_usd:null,reason:null}})),ask+'\nБез оплати провайдеру за виклики.');
  assert.equal(continuationText({after_acceptance:{finished:true}}),
    'Продовжити після вибраного результату без повтору цього етапу? Наступних етапів немає, тож моделі не викликатимуться.');
  // No preview, or one the server would refuse: the question as before and no claim about the price.
  assert.equal(continuationText({ready:false,cost:{total_usd:'9.0000'}}),ask);
  assert.equal(continuationText(null),ask);
  assert.equal(continuationText(after({ready:false,cost:{total_usd:'0.0403'}})),ask);
}
