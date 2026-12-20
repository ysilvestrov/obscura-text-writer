import {test,expect} from '../../../frontend/browser-test.mjs';

// RUN-AUTO-RETRY-S08–S10 in the browser: the run card of a stopped run unlocks «Повторити перерваний етап» by itself once
// the memory carry ends, its consent names the automatic retries of the server's bound, and a running run that waits for
// its automatic retry shows «Повтор після збою». Runs, readiness and events are stubbed; no provider is called.
test.use({locale:'uk-UA'});

function watchStarts(page){
  const posts=[];
  page.on('request',request=>{if(request.method()==='POST'&&/\/api\/runs(\/[^/]+\/(resume|continue-after-acceptance))?$/.test(new URL(request.url()).pathname))posts.push(new URL(request.url()).pathname)});
  return posts;
}
const ROLES={memory:{provider:'synthetic-provider',model:'synthetic-memory'}};
const CARRY={ready:false,reason:'Пам’ять переноситься: синтетичний перенос',reason_code:'carry_pending',roles:ROLES};
const READY={ready:true,calls:2,auto_retries:1,roles:ROLES,cost:{total_usd:'0.0806'}};

test('a repeat refused by the memory carry unlocks by itself and its consent names the automatic retry',async({page,request})=>{
  const f=await(await request.post('/test-book')).json();
  const starts=watchStarts(page);
  const run={id:'carry-run',story_id:f.story_id,state:'failed',error:'Synthetic carry stop',created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'memory',scene_id:f.scene_id}],request:{mode:'stage',stage:'memory',scene_id:f.scene_id}};
  // The test flips the answer once the refusal is on screen: the card's own quiet read has to bring the new one.
  let carried=false;
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/carry-run',route=>route.fulfill({json:{run,attempts:[],partial:''}}));
  await page.route('**/api/runs/carry-run/readiness',route=>route.fulfill({json:carried?READY:CARRY}));
  try{
    await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=prose`);
    await expect(page.locator('#run-status')).toContainText('Synthetic carry stop');
    const button=page.getByRole('button',{name:'Повторити перерваний етап'});
    const hint=page.locator('#'+await button.getAttribute('aria-describedby'));
    await expect(button).toBeDisabled();
    await expect(hint).toHaveText('Пам’ять переноситься: синтетичний перенос');
    carried=true;
    // The card reads the readiness again every 3 s; nothing on the page is touched meanwhile.
    await expect(button).toBeEnabled({timeout:10000});
    await expect(hint).toHaveText('');
    expect(new URL(page.url()).searchParams.get('scene')).toBe(f.scene_id);
    await button.click();
    const dialog=page.locator('dialog[open]');
    await expect(dialog.locator('#app-dialog-message')).toHaveText('Повторний виклик може повторно спожити ресурси.\nЗаплановано до 2 модельних викликів, з них автоматичних повторів після збою — до 1.\nmemory: synthetic-provider / synthetic-memory\nВартість: до $0.0806 (верхня межа).\nЗапустити?');
    await dialog.getByRole('button',{name:'Скасувати'}).click();
    await expect(dialog).toBeHidden();
    await expect(button).toBeEnabled();
    expect(starts).toEqual([]);
  }finally{await page.unrouteAll({behavior:'wait'});}
});

// A running run of one scene; `pending` and `events` (the body of its event stream; `retry` keeps the browser from
// reconnecting) are built from the scene id of the fixture.
async function waitingRun(page,request,pendingOf,eventsOf){
  const f=await(await request.post('/test-book')).json(),pending=pendingOf(f.scene_id),events=eventsOf(f.scene_id);
  const run={id:'wait-run',story_id:f.story_id,state:'running',error:null,created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'brief',scene_id:f.scene_id}],request:{mode:'stage',stage:'brief',scene_id:f.scene_id},planned_telemetry:{roles:{planner:{provider:'synthetic-provider',model:'synthetic-planner'}},calls:2}};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/wait-run',route=>route.fulfill({json:{run,attempts:[],partial:'',auto_retry_pending:pending}}));
  await page.route('**/api/runs/wait-run/events',route=>route.fulfill({status:200,headers:{'content-type':'text/event-stream','cache-control':'no-cache'},body:'retry: 600000\n\n'+events.map(event=>`data: ${JSON.stringify(event)}\n\n`).join('')}));
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  const status=page.locator('#run-status');
  await expect(status.locator('.run-summary')).toBeVisible();
  // The card of a running run is collapsed: its lines show once the author opens it.
  await status.locator('.run-summary').click();
  await expect(status).toHaveClass(/expanded/);
  return status;
}

test('after a reload the card of a waiting run shows the wait from the server',async({page,request})=>{
  try{
    const status=await waitingRun(page,request,scene=>({scene_id:scene,stage:'brief'}),()=>[]);
    await expect(status.locator('.run-auto-retry')).toHaveText('Повтор після збою: завдання, сцена 1');
  }finally{await page.unrouteAll({behavior:'wait'});}
});

test('the wait event of the stream shows the line with the scene of the run',async({page,request})=>{
  try{
    const status=await waitingRun(page,request,()=>null,scene=>[{seq:1,type:'auto_retry_wait',data:{scene_id:scene,stage:'draft',attempt_id:'a1',wait_s:15}}]);
    await expect(status.locator('.run-auto-retry')).toHaveText('Повтор після збою: чернетка, сцена 1');
  }finally{await page.unrouteAll({behavior:'wait'});}
});
