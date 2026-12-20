import {test,expect} from '../../../frontend/browser-test.mjs';

// BUDGET-001-S06 in the browser: the consent dialog names the server's cost bound as is; cancelling starts nothing.
test.use({locale:'uk-UA'});

function watchStarts(page){
  const posts=[];
  page.on('request',request=>{if(request.method()==='POST'&&/\/api\/runs(\/[^/]+\/resume)?$/.test(new URL(request.url()).pathname))posts.push(new URL(request.url()).pathname)});
  return posts;
}

async function failedMemoryRun(page,request,cost){
  const f=await(await request.post('/test-book')).json();
  const run={id:'cost-failed-run',story_id:f.story_id,state:'failed',error:'Synthetic cost failure',created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'memory',scene_id:f.scene_id}],request:{mode:'stage',stage:'memory',scene_id:f.scene_id}};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/cost-failed-run',route=>route.fulfill({json:{run,attempts:[],partial:''}}));
  await page.route('**/api/runs/cost-failed-run/readiness',route=>route.fulfill({json:{ready:true,calls:1,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},cost}}));
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=prose`);
  await expect(page.locator('#run-status')).toContainText('Synthetic cost failure');
}

test('a stage button names the cost bound and cancelling starts nothing',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  const starts=watchStarts(page);
  await page.route('**/api/stories/*/readiness*',async route=>{
    const response=await route.fetch(),data=await response.json();
    data.operations.draft={ready:true,calls:1,roles:{writer:{provider:'synthetic-provider',model:'synthetic-writer'}},cost:{total_usd:'0.0403'}};
    await route.fulfill({response,json:data});
  });
  try{
    await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
    await page.locator('.workspace-extra summary').click();
    await page.locator('#generation-controls button',{hasText:/^Написати$/}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Вартість: до $0.0403 (верхня межа).');
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await expect(dialog).toBeHidden();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'wait'});}
});

test('repeating an interrupted memory stage names the bound, not a missing estimate',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await failedMemoryRun(page,request,{total_usd:'0.4030'});
    await page.getByRole('button',{name:'Повторити перерваний етап'}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Вартість: до $0.4030 (верхня межа).');
    await expect(dialog).not.toContainText('оцінки ціни немає');
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await expect(dialog).toBeHidden();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'wait'});}
});

test('a preview without a sum shows its reason instead',async({page,request})=>{
  const starts=watchStarts(page);
  try{
    await failedMemoryRun(page,request,{total_usd:null,reason:'Ціна моделі застаріла; оновіть ціни в налаштуваннях'});
    await page.getByRole('button',{name:'Повторити перерваний етап'}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Суму не пораховано: Ціна моделі застаріла; оновіть ціни в налаштуваннях');
    await expect(dialog).not.toContainText('Без оплати провайдеру');
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await expect(dialog).toBeHidden();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'wait'});}
});

test('the timeline summary dialog names the bound before «Продовжити?»',async({page,request})=>{
  const fixture=await(await request.post('/test-timeline-summaries')).json();
  const starts=watchStarts(page);
  await page.route('**/timeline-summaries/readiness*',route=>route.fulfill({json:{ready:true,roles:{memory:{provider:'synthetic-provider',model:'synthetic-memory'}},estimated_tokens:1200,cost:{total_usd:'0.0150'}}}));
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
    const second=page.locator('#timeline-summaries .timeline-summary-row').nth(1);
    await second.getByRole('button',{name:'Створити підсумок'}).click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog).toContainText('Вартість: до $0.0150 (верхня межа).');
    await expect(dialog).toContainText('Продовжити?');
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await expect(dialog).toBeHidden();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'wait'});}
});
