import {test,expect} from '../../../frontend/browser-test.mjs';

// R20-WORKSPACE-S12: the page follows a run through a lost connection. The rules and their timing are in run_connection.mjs;
// here the real server's run, the line in the run row and its look.
test.use({locale:'uk-UA'});
const LOST='Obscura не відповідає, тому перебіг роботи тут не оновлюється. Пробуємо з’єднатися знову. Якщо це триває довго, перевірте, чи запущена Obscura.';

test('a lost connection shows in the collapsed row, survives a redraw and goes once the connection is back',async({page,request})=>{
  const f=await(await request.post('/test-editor-slow')).json();
  const id=(await(await request.post('/api/runs',{data:{request_id:crypto.randomUUID(),request:{story_id:f.story_id,scene_id:f.scene_id,mode:'edit_loop'}}})).json()).id;
  await expect.poll(async()=>(await(await request.get(`/api/runs/${id}`)).json()).run.state).toBe('running');
  try{
    await page.route(`**/api/runs/${id}/events*`,route=>route.abort('connectionrefused'));
    await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
    const status=page.locator('#run-status'),line=status.locator('.run-connection');
    await expect(line).toHaveText(LOST,{timeout:15000});
    await expect(line).toBeVisible();
    await expect(status).not.toHaveClass(/expanded/);
    const [summary,box]=await Promise.all([status.locator('.run-summary'),line].map(item=>item.boundingBox()));
    expect([box.y>=summary.y+summary.height,box.x+box.width<=page.viewportSize().width]).toEqual([true,true]);
    // A pause redraws the row; the line stays.
    await page.locator('#run-actions').getByRole('button',{name:'Пауза'}).click();
    await expect(status.locator('.run-summary')).toContainText('Пауза');
    await expect(line).toHaveText(LOST);
    await page.unroute(`**/api/runs/${id}/events*`);
    await expect(line).toHaveCount(0,{timeout:15000});
    // The stream works again: the end arrives without a reload.
    await request.post(`/api/runs/${id}/cancel`);
    await expect(status.locator('.run-summary')).toContainText('Клієнт завершив скасування',{timeout:15000});
  }finally{await request.post(`/api/runs/${id}/cancel`);await page.unrouteAll({behavior:'ignoreErrors'});}
});

test('an error answer of the stream does not hide the end of the run',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  const id=(await(await request.post('/api/runs',{data:{request_id:crypto.randomUUID(),request:{story_id:f.story_id,scene_id:f.scene_id,mode:'edit_loop'}}})).json()).id;
  await expect.poll(async()=>(await(await request.get(`/api/runs/${id}`)).json()).run.state).toBe('completed');
  // The page still sees the run at work until the stream answers 500.
  let answered=false;
  const running=async(route,pick)=>{const response=await route.fetch(),data=await response.json();if(!answered)pick(data).state='running';await route.fulfill({response,json:data})};
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>running(route,data=>data.runs.at(-1)));
  await page.route(`**/api/runs/${id}`,route=>running(route,data=>data.run));
  await page.route(`**/api/runs/${id}/events*`,route=>{answered=true;return route.fulfill({status:500,body:'synthetic'})});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(page.locator('#run-status .run-summary')).toContainText('Завершено');
  await expect(page.locator('#notice .notice-message')).toContainText('Завершено: Стиліст не запропонував нових змін.');
  await expect(page.locator('#run-status .run-connection')).toHaveCount(0);
  await page.unrouteAll({behavior:'ignoreErrors'});
});

test('a run the server no longer has leaves the reason in the row and stops the timer',async({page,request})=>{
  const f=await(await request.post('/test-book')).json();
  const run={id:'gone-run',story_id:f.story_id,state:'running',error:null,created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'brief',scene_id:f.scene_id}],request:{mode:'stage',stage:'brief',scene_id:f.scene_id},planned_telemetry:{roles:{planner:{provider:'p',model:'m'}},calls:1}};
  let gone=false,asked=0;
  await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/gone-run',route=>{asked++;return gone?route.fulfill({status:404,json:{detail:'Запуск не знайдено'}}):route.fulfill({json:{run,attempts:[],partial:''}})});
  await page.route('**/api/runs/gone-run/events*',route=>{gone=true;return route.fulfill({status:404,json:{detail:'Запуск не знайдено'}})});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  const status=page.locator('#run-status');
  await expect(status.locator('.run-connection')).toHaveText('Запуск не знайдено');
  const before=[await status.locator('.run-elapsed').textContent(),asked];
  await page.waitForTimeout(3000);  // longer than the 2 s retry and the 1 s timer: neither may fire
  expect([await status.locator('.run-elapsed').textContent(),asked]).toEqual(before);
  await page.unrouteAll({behavior:'ignoreErrors'});
});

test('a book validation that ends normally never mentions the connection',async({page,request})=>{
  const f=await(await request.post('/test-book-validation')).json();
  await page.addInitScript(()=>{window.seen=[];document.addEventListener('DOMContentLoaded',()=>new MutationObserver(()=>{const line=document.querySelector('.run-connection'),text=document.querySelector('#notice .notice-message')?.textContent;for(const value of [line?.textContent,text])if(value&&window.seen.at(-1)!==value)window.seen.push(value)}).observe(document.body,{subtree:true,childList:true,characterData:true}))});
  // The scene of the stop is open: the message points to the panel instead of the scene.
  await page.goto(`/stories/${f.story_id}?scene=${f.first_id}&material=prose`);
  await page.locator('#story-menu-toggle').click();
  await expect(page.locator('#story-menu-validate')).toHaveText('Валідація книги (2)');
  await page.locator('#story-menu-validate').click();
  await page.locator('dialog[open]').getByRole('button',{name:'Почати валідацію'}).click();
  const stop='Валідація знайшла можливу розбіжність і чекає на ваше рішення. Подробиці — в панелі «Узгодженість сцени».';
  await expect(page.locator('#notice .notice-message')).toHaveText(stop);
  expect(await page.evaluate(()=>window.seen)).toEqual([stop]);
});
