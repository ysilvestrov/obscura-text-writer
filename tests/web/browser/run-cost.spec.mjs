import {test,expect} from '../../../frontend/browser-test.mjs';

// BUDGET-001-S06 in the browser: the consent dialog names the server's cost bound as is; cancelling starts nothing.
test.use({locale:'uk-UA'});

function watchStarts(page){
  const posts=[];
  page.on('request',request=>{if(request.method()==='POST'&&/\/api\/(runs(\/[^/]+\/(resume|continue-after-acceptance))?|stories\/[^/]+\/evaluate)$/.test(new URL(request.url()).pathname))posts.push(new URL(request.url()).pathname)});
  return posts;
}

// The workspace opens a scene on its plan and only then loads the material the address names (a deferred
// restorePosition → show). That load moves the run buttons and starts a new buffer epoch, so a click before it can miss
// the button or be discarded as stale; a test acts only once the material's tab is selected.
async function openScene(page,f,material){
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=${material}`);
  await expect(page.locator(`#mode-tabs [data-mode="${material}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}
// Spec probe П1: the prose changes elsewhere (an MCP chat, another window) while a consent dialog is open, and the page
// notices it when focus returns; the clean buffer is reloaded behind the dialog. Resolves once the buffer holds the
// scene at the revision the change made.
async function changeProseElsewhere(page,request,f,text){
  const {scene}=await(await request.get(`/api/scenes/${f.scene_id}/versions`)).json();
  const saved=await request.post(`/api/scenes/${f.scene_id}/prose`,{data:{expected_revision:scene.revision,text}});
  expect(saved.status()).toBe(200);
  const revision=(await saved.json()).scene.revision;
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect.poll(()=>page.evaluate(async()=>(await import('/static/editor.js')).state.scene.revision)).toBe(revision);
}

async function stoppedRun(page,request,state,fields,attempts=()=>[]){
  const f=await(await request.post('/test-book')).json();
  const run={id:'cost-run',story_id:f.story_id,state,error:'Synthetic cost stop',created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'memory',scene_id:f.scene_id}],request:{mode:'stage',stage:'memory',scene_id:f.scene_id}};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/cost-run',route=>route.fulfill({json:{run,attempts:attempts(f),partial:''}}));
  await page.route('**/api/runs/cost-run/readiness',route=>route.fulfill({json:{ready:true,calls:1,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},...fields}}));
  await openScene(page,f,'prose');
  await expect(page.locator('#run-status')).toContainText('Synthetic cost stop');
  return {run,f};
}
// The action's button is disabled from the click to the end of its handler (`finally`), so once it is enabled again
// every request of the action has been sent.
async function cancelAndSettle(dialog,button){
  await dialog.getByRole('button',{name:'Скасувати'}).click();
  await expect(dialog).toBeHidden();
  await expect(button).toBeEnabled();
}
const message=dialog=>dialog.locator('#app-dialog-message');
const CONTINUE='Продовжити після вибраного результату без повтору цього етапу?';

test('a stage button names the cost bound and cancelling starts nothing',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  const starts=watchStarts(page);
  await page.route('**/api/stories/*/readiness*',async route=>{
    const response=await route.fetch(),data=await response.json();
    data.operations.draft={ready:true,calls:1,roles:{writer:{provider:'synthetic-provider',model:'synthetic-writer'}},cost:{total_usd:'0.0403'}};
    await route.fulfill({response,json:data});
  });
  try{
    await openScene(page,f,'draft');
    await page.locator('.workspace-extra summary').click();
    const button=page.locator('#generation-controls button',{hasText:/^Написати$/});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Вартість: до $0.0403 (верхня межа).');
    await cancelAndSettle(dialog,button);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('repeating an interrupted memory stage names the bound, not a missing estimate',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await stoppedRun(page,request,'failed',{cost:{total_usd:'0.4030'}});
    const button=page.getByRole('button',{name:'Повторити перерваний етап'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Вартість: до $0.4030 (верхня межа).');
    await expect(dialog).not.toContainText('оцінки ціни немає');
    await cancelAndSettle(dialog,button);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a preview without a sum shows its reason instead',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await stoppedRun(page,request,'failed',{cost:{total_usd:null,reason:'Ціна моделі застаріла; оновіть ціни в налаштуваннях'}});
    const button=page.getByRole('button',{name:'Повторити перерваний етап'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Суму не пораховано: Ціна моделі застаріла; оновіть ціни в налаштуваннях');
    await expect(dialog).not.toContainText('Без оплати провайдеру');
    await cancelAndSettle(dialog,button);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('«Продовжити» of a paused run names the bound',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await stoppedRun(page,request,'paused',{cost:{total_usd:'0.1209'}});
    const button=page.getByRole('button',{name:'Продовжити',exact:true});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(message(dialog)).toHaveText('Заплановано до 1 модельних викликів.\nmemory: synthetic-provider / synthetic-memory\nВартість: до $0.1209 (верхня межа).\nЗапустити?');
    await cancelAndSettle(dialog,button);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a preview that changes behind the open dialog is said aloud and starts nothing',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await stoppedRun(page,request,'paused',{cost:{total_usd:'0.1209'}});
    const button=page.getByRole('button',{name:'Продовжити',exact:true});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('$0.1209');
    await page.route('**/api/runs/cost-run/readiness',route=>route.fulfill({json:{ready:true,calls:1,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},cost:{total_usd:'0.9000'}}}));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Перегляд змінився, поки діалог був відкритий. Перевірте його ще раз.');
    await expect(button).toBeEnabled();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a usual price that moves behind the open resume dialog does not hold the run back',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await stoppedRun(page,request,'paused',{cost:{total_usd:'0.1209',typical_usd:'0.02'}});
    await page.route('**/api/runs/cost-run/resume',route=>route.fulfill({status:409,json:{detail:'Synthetic refusal'}}));
    await page.getByRole('button',{name:'Продовжити',exact:true}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Орієнтовно $0.02, не більше $0.1209.');
    await page.route('**/api/runs/cost-run/readiness',route=>route.fulfill({json:{ready:true,calls:1,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},cost:{total_usd:'0.1209',typical_usd:'0.03'}}}));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Synthetic refusal');
    expect(starts).toEqual(['/api/runs/cost-run/resume']);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('an external change behind the open resume dialog still starts the run',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    const {f}=await stoppedRun(page,request,'paused',{cost:{total_usd:'0.1209'}});
    await page.route('**/api/runs/cost-run/resume',route=>route.fulfill({status:409,json:{detail:'Synthetic refusal'}}));
    const button=page.getByRole('button',{name:'Продовжити',exact:true});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('$0.1209');
    await changeProseElsewhere(page,request,f,'Марія згадала лист і заплакала.');
    await expect(page.locator('#editor')).toHaveValue('Марія згадала лист і заплакала.');
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Synthetic refusal');
    expect(starts).toEqual(['/api/runs/cost-run/resume']);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

// The stopped stage is memory-free here: the accepted draft of the scene is the result the run waits for.
async function acceptedRun(page,request,after_acceptance){
  const f=await(await request.post('/test-editor-no-changes')).json();
  const {scene}=await(await request.get(`/api/scenes/${f.scene_id}/versions`)).json();
  const run={id:'accepted-run',story_id:f.story_id,state:'alternative',error:'Synthetic accepted stop',created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'draft',scene_id:f.scene_id},{stage:'edit',scene_id:f.scene_id}],request:{mode:'scene',scene_id:f.scene_id}};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/accepted-run',route=>route.fulfill({json:{run,attempts:[{stage:'draft',scene_id:f.scene_id,result_version_id:scene.heads.draft}],partial:''}}));
  await page.route('**/api/runs/accepted-run/readiness',route=>route.fulfill({json:{ready:true,calls:2,roles:{},cost:{total_usd:'9.0000'},...after_acceptance}}));
  await openScene(page,f,'draft');
  await expect(page.locator('#run-status')).toContainText('Synthetic accepted stop');
  return f;
}
for(const [name,after_acceptance,text] of [
  ['names the bound of the stages left',{after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823'}}},CONTINUE+' Наступні етапи можуть викликати налаштовані моделі.\nВартість: до $0.0823 (верхня межа).'],
  ['says that no model follows the last stage',{after_acceptance:{finished:true}},CONTINUE+' Наступних етапів немає, тож моделі не викликатимуться.'],
  ['asks without a price when the preview failed',{},CONTINUE+' Наступні етапи можуть викликати налаштовані моделі.'],
])test(`continuing after an accepted stage ${name}`,async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await acceptedRun(page,request,after_acceptance);
    const button=page.getByRole('button',{name:'Продовжити після прийнятого етапу'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(message(dialog)).toHaveText(text);
    await cancelAndSettle(dialog,button);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a continuation whose price changed behind the open dialog is said aloud and starts nothing',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await acceptedRun(page,request,{after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823'}}});
    const button=page.getByRole('button',{name:'Продовжити після прийнятого етапу'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('$0.0823');
    await page.route('**/api/runs/accepted-run/readiness',route=>route.fulfill({json:{ready:true,calls:2,roles:{},cost:{total_usd:'9.0000'},after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.9000'}}}}));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Перегляд змінився, поки діалог був відкритий. Перевірте його ще раз.');
    await expect(button).toBeEnabled();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a confirmed continuation with the same price starts once',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await acceptedRun(page,request,{after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823'}}});
    await page.route('**/api/runs/accepted-run/continue-after-acceptance',route=>route.fulfill({status:409,json:{detail:'Synthetic refusal'}}));
    const button=page.getByRole('button',{name:'Продовжити після прийнятого етапу'});
    await button.click();
    await page.locator('dialog[open]').getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Synthetic refusal');
    expect(starts).toEqual(['/api/runs/accepted-run/continue-after-acceptance']);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a usual price that moves behind the open continuation dialog does not hold the run back',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await acceptedRun(page,request,{after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823',typical_usd:'0.02'}}});
    await page.route('**/api/runs/accepted-run/continue-after-acceptance',route=>route.fulfill({status:409,json:{detail:'Synthetic refusal'}}));
    await page.getByRole('button',{name:'Продовжити після прийнятого етапу'}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Орієнтовно $0.02, не більше $0.0823.');
    await page.route('**/api/runs/accepted-run/readiness',route=>route.fulfill({json:{ready:true,calls:2,roles:{},cost:{total_usd:'9.0000'},after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823',typical_usd:'0.03'}}}}));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Synthetic refusal');
    expect(starts).toEqual(['/api/runs/accepted-run/continue-after-acceptance']);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

// The continuation the author consented to names the scene revision it continues from (expected_scene_revision); a
// change made elsewhere moves that revision, so the consented continuation no longer exists and the refusal is said aloud.
test('an external change behind the open continuation dialog is said aloud and starts nothing',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    const f=await acceptedRun(page,request,{after_acceptance:{finished:false,ready:true,calls:1,cost:{total_usd:'0.0823'}}});
    const button=page.getByRole('button',{name:'Продовжити після прийнятого етапу'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('$0.0823');
    await changeProseElsewhere(page,request,f,'Марія згадала лист і заплакала.');
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Перегляд змінився, поки діалог був відкритий. Перевірте його ще раз.');
    await expect(button).toBeEnabled();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

// The evaluation buttons are never busy, so the order of the page's own requests is the barrier: the handler ends in the
// microtasks after the dialog closes, and a request sent later from the page cannot overtake a wrong POST.
async function evaluationDialog(page,request,previewed){
  const f=await(await request.post('/test-editor-no-changes')).json();
  const saved=await request.put(`/api/stories/${f.story_id}/evaluator`,{data:{config:{provider:'local',model:'synthetic-judge',max_input_chars:100000},context_tokens:128000,policy:'report'}});
  expect(saved.status()).toBe(200);
  await previewed(page,f);
  await openScene(page,f,'prose');
  const button=page.locator('#evaluation-panel button',{hasText:/^Оцінити сцену$/});
  await page.locator('#evaluation-section').evaluate(details=>{details.open=true});
  await button.click();
  return page.locator('dialog[open]');
}
async function cancelEvaluation(page,dialog){
  await dialog.getByRole('button',{name:'Скасувати'}).click();
  await expect(dialog).toBeHidden();
  await page.evaluate(()=>fetch('/test-fixture').then(response=>response.json()));
}
const JUDGE='Оцінювач: local / synthetic-judge. Запустити оцінювання через спільну чергу?';
for(const [name,previewed,text] of [
  ['names the bound',(page,f)=>page.route(`**/api/stories/${f.story_id}/evaluate/readiness?mode=scene&scene_id=${f.scene_id}`,route=>route.fulfill({json:{calls:1,evaluator:{provider:'local',model:'synthetic-judge'},cost:{total_usd:'0.4063'}}})),JUDGE+'\nВартість: до $0.4063 (верхня межа).'],
  ['is free for a local evaluator',async()=>{},JUDGE+'\nБез оплати провайдеру за виклики.'],
  ['asks without a price when the preview failed',(page,f)=>page.route(`**/api/stories/${f.story_id}/evaluate/readiness*`,route=>route.fulfill({status:400,json:{detail:'Synthetic refusal'}})),JUDGE],
])test(`the evaluation dialog ${name}`,async({page,request})=>{
  const starts=watchStarts(page);
  try{
    const dialog=await evaluationDialog(page,request,previewed);
    await expect(message(dialog)).toHaveText(text);
    await cancelEvaluation(page,dialog);
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('an evaluator preview that changes behind the open dialog is said aloud and starts nothing',async({page,request})=>{
  const starts=watchStarts(page);
  const preview=total_usd=>route=>route.fulfill({json:{calls:1,evaluator:{provider:'local',model:'synthetic-judge'},cost:{total_usd}}});
  try{
    const dialog=await evaluationDialog(page,request,(page,f)=>page.route('**/evaluate/readiness*',preview('0.0100')));
    await expect(message(dialog)).toHaveText(JUDGE+'\nВартість: до $0.0100 (верхня межа).');
    await page.route('**/evaluate/readiness*',preview('0.9000'));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Перегляд змінився, поки діалог був відкритий. Перевірте його ще раз.');
    await page.evaluate(()=>fetch('/test-fixture').then(response=>response.json()));
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('a usual price that moves behind the open evaluation dialog does not hold the evaluation back',async({page,request})=>{
  const starts=watchStarts(page);
  const preview=typical_usd=>route=>route.fulfill({json:{calls:1,evaluator:{provider:'local',model:'synthetic-judge'},cost:{total_usd:'0.0900',typical_usd}}});
  try{
    const dialog=await evaluationDialog(page,request,(page,f)=>page.route('**/evaluate/readiness*',preview('0.02')));
    await expect(message(dialog)).toHaveText(JUDGE+'\nОрієнтовно $0.02, не більше $0.0900.');
    await page.route('**/evaluate/readiness*',preview('0.03'));
    await page.route('**/api/stories/*/evaluate',route=>route.fulfill({status:409,json:{detail:'Synthetic refusal'}}));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Synthetic refusal');
    expect(starts).toHaveLength(1);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

// The consent is read again after «Підтвердити»; text typed during that read is unsaved work, so the evaluation is refused.
test('text typed while the evaluator consent is read again is said aloud and starts nothing',async({page,request})=>{
  const starts=watchStarts(page);
  let release;const held=new Promise(resolve=>{release=resolve});
  const preview={json:{calls:1,evaluator:{provider:'local',model:'synthetic-judge'},cost:{total_usd:'0.0100'}}};
  try{
    const dialog=await evaluationDialog(page,request,(page,f)=>page.route('**/evaluate/readiness*',route=>route.fulfill(preview)));
    await expect(message(dialog)).toHaveText(JUDGE+'\nВартість: до $0.0100 (верхня межа).');
    await page.route('**/evaluate/readiness*',async route=>{await held;await route.fulfill(preview)});
    const reread=page.waitForRequest('**/evaluate/readiness*');
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await reread;
    await page.locator('.ProseMirror').press('End');
    await page.keyboard.type(' Дописано.');
    await expect.poll(()=>page.evaluate(async()=>(await import('/static/editor.js')).state.dirty)).toBe(true);
    release();
    await expect(page.locator('#notice .notice-message')).toHaveText('Спершу збережіть правки');
    await page.evaluate(()=>fetch('/test-fixture').then(response=>response.json()));
    expect(starts).toEqual([]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'});}
});

// A completed «prepare» run whose result is a structure proposal; «Переглянути пропозицію структури» opens it read-only.
test('a blueprint proposal edited behind the open dialog is said aloud and applies nothing',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  const applies=[];
  page.on('request',r=>{if(r.method()==='POST'&&new URL(r.url()).pathname.endsWith('/blueprint/apply'))applies.push(new URL(r.url()).pathname)});
  const run={id:'prepare-run',story_id:f.story_id,state:'completed',created_at:new Date().toISOString(),cursor:1,tasks:[],request:{mode:'prepare'}};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/prepare-run',route=>route.fulfill({json:{run,attempts:[{result_version_id:'proposal-version'}],partial:''}}));
  await page.route('**/api/versions/proposal-version',route=>route.fulfill({json:{text:'{"canon":"Перша пропозиція"}'}}));
  try{
    await openScene(page,f,'plan');
    await page.locator('.workspace-extra summary').click();
    await page.getByRole('button',{name:'Переглянути пропозицію структури'}).click();
    await expect(page.locator('#editor')).toHaveValue('{"canon":"Перша пропозиція"}');
    const button=page.getByRole('button',{name:'Застосувати пропозицію структури'});
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Застосувати відредаговану пропозицію канону й персонажів?');
    await page.evaluate(async()=>(await import('/static/editor.js')).textEditor.replaceText('{"canon":"Друга пропозиція"}'));
    await dialog.getByRole('button',{name:'Підтвердити'}).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Матеріал змінився, поки діалог був відкритий. Нічого не застосовано.');
    await expect(button).toBeEnabled();
    expect(applies).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('the timeline summary dialog names the bound before «Продовжити?»',async({page,request})=>{
  const fixture=await(await request.post('/test-timeline-summaries')).json();
  const starts=watchStarts(page);
  await page.route('**/timeline-summaries/readiness*',route=>route.fulfill({json:{ready:true,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},estimated_tokens:1200,cost:{total_usd:'0.0150'}}}));
  try{
    await openScene(page,fixture,'memory');
    const second=page.locator('#timeline-summaries .timeline-summary-row').nth(1);
    await second.getByRole('button',{name:'Створити підсумок'}).click();
    const dialog=page.locator('dialog[open]');
    await expect(message(dialog)).toHaveText('Підсумок напише модель Архіваріуса (synthetic-memory), приблизно 1200 токенів входу.\nВартість: до $0.0150 (верхня межа).\nПродовжити?');
    // The panel reads its list again when the action ends (`finally`), after any request the action sent.
    const listed=page.waitForRequest(r=>r.method()==='GET'&&new URL(r.url()).pathname.endsWith('/timeline-summaries'));
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await listed;
    await expect(dialog).toBeHidden();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'});}
});
