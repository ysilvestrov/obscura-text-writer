import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});

// R20-WORKSPACE-ICONS: the stage toolbar shows icons; the primary button an icon and one short word, its full name in aria-label/title.
const primary=page=>page.locator('#workspace-primary');
const icon=page=>page.locator('#workspace-primary .primary-icon');
const width=async page=>(await primary(page).boundingBox()).width;
// WORKSPACE-TRANSITION: the material is in the editor once its tab is selected and the material panel is no longer busy.
const loaded=async(page,mode)=>{
  await expect(page.locator(`#mode-tabs [data-mode="${mode}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
};

test('the plan action keeps one word and one width across first run, new version and unsaved new version',async({page,request})=>{
  const first=await(await request.post('/test-fixture')).json();  // no brief yet
  await page.goto(`/stories/${first.story_id}?scene=${first.scene_id}&material=plan`);
  await loaded(page,'plan');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й створити завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-clipboard-list');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  const w1=await width(page);

  const again=await(await request.post('/test-draft-writer')).json();  // the brief exists
  await page.goto(`/stories/${again.story_id}?scene=${again.scene_id}&material=plan`);
  await loaded(page,'plan');
  await expect(primary(page)).toHaveAccessibleName('Створити новий варіант завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-refresh-cw');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  const w2=await width(page);

  const editor=page.locator('#editor');
  await expect(editor).toBeEditable();await editor.fill('Лєра йде парком до ставка.');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й створити новий варіант завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-refresh-cw');
  await expect(primary(page)).toHaveClass(/has-unsaved/);
  await expect(primary(page)).toHaveAttribute('title',/^Зберегти й створити новий варіант завдання(\n|$)/);
  const w3=await width(page);
  expect([w2,w3]).toEqual([w1,w1]);
});

test('switching the interface to English redraws the word, the name and the title',async({page,request})=>{
  const f=await(await request.post('/test-draft-writer')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await expect(primary(page)).toHaveText('Завдання');
  await page.evaluate(async()=>{const i=await import('/static/i18n.js');i.setLocale('en')});
  await expect(primary(page)).toHaveText('Brief');
  await expect(primary(page)).toHaveAccessibleName('Create a new version of brief');
  await expect(primary(page)).toHaveAttribute('title',/^Create a new version of brief(\n|$)/);
});

test('a pending run turns the primary button into Stop with the x icon and no dot',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  let release,posted;const gate=new Promise(resolve=>release=resolve),sent=new Promise(resolve=>posted=resolve);
  // The page only POSTs to this exact path (reads carry a run id or a query), so every request held here is the run start.
  await page.route('**/api/runs',async route=>{
    posted();await gate;await route.fulfill({status:503,json:{detail:'Synthetic dispatch captured; no model called'}});
  });
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(primary(page)).toBeEnabled();await primary(page).click();await sent;
  await expect(primary(page)).toHaveText('Зупинити');
  await expect(primary(page)).toHaveAccessibleName('Зупинити');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-x');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  release();
});

test('secondary actions are icons named by their full label, with their own hint after the name',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();  // draft and prose heads
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  const save=page.locator('#save-text'),renumber=page.locator('#plan-renumber');
  await expect(save).toHaveAccessibleName('Зберегти');await expect(save).toHaveText('');await expect(save).toHaveAttribute('title','Зберегти');
  await expect(renumber).toBeVisible();await expect(renumber).toHaveAccessibleName('Перенумерувати');await expect(renumber).toHaveText('');
  await expect(renumber).toHaveAttribute('title','Перенумерувати\nВирівняти номери всіх нумерованих списків плану');
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const take=page.locator('#workspace-use-draft');
  await expect(take).toBeVisible();await expect(take).toHaveAccessibleName('Взяти як прозу');await expect(take).toHaveText('');
  await page.locator('#mode-tabs [data-mode="prose"]').click();
  const again=page.locator('#workspace-edit-prose');
  await expect(again).toBeVisible();await expect(again).toHaveAccessibleName('Редагувати поточну прозу');await expect(again).toHaveText('');
});

test('Save names the trashed scene while it is gone and goes back to plain Save after the restore',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.clock.install();  // the return-to-page check runs at most once per 2 s; the test moves the clock past it
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await loaded(page,'plan');
  const save=page.locator('#save-text');
  await expect(save).toHaveAttribute('title','Зберегти');
  // Unsaved typing keeps the buffer, so the page names the deletion instead of closing the scene.
  await page.locator('#editor').focus();await page.keyboard.type(' ще рядок');
  const before=(await(await request.get(`/api/stories/${f.story_id}`)).json()).scenes.find(s=>s.id===f.scene_id);
  const trashed=await request.post(`/api/scenes/${f.scene_id}/trash`,{data:{story_id:f.story_id,expected_revision:before.revision}});
  expect(trashed.status()).toBe(200);
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(save).toHaveAttribute('title','Зберегти\nСцену перенесено в кошик в іншому вікні — скопіюйте текст');
  const restored=await request.post(`/api/scenes/${f.scene_id}/restore`,{data:{story_id:f.story_id,expected_revision:(await trashed.json()).revision}});
  expect(restored.status()).toBe(200);
  await page.clock.fastForward(2500);
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(save).toHaveAttribute('title','Зберегти');
});

test('at 1280×800 every stage keeps its toolbar on one line',async({page,request})=>{
  test.skip(test.info().project.name!=='desktop','the one-line promise is for the desktop window (R20-WORKSPACE-ICONS)');
  await page.setViewportSize({width:1280,height:800});
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  for(const mode of ['plan','brief','draft','review','prose','memory']){
    await page.locator(`#mode-tabs [data-mode="${mode}"]`).click();
    await loaded(page,mode);
    // One line: every shown item crosses one horizontal line (the lowest top is above the highest bottom).
    const boxes=await page.locator('.editor-toolbar > :not(#current-kind)').evaluateAll(nodes=>nodes
      .map(node=>node.getBoundingClientRect()).filter(r=>r.height>0).map(r=>[Math.round(r.top),Math.round(r.bottom)]));
    expect(Math.max(...boxes.map(b=>b[0]))<Math.min(...boxes.map(b=>b[1])),`${mode}: ${JSON.stringify(boxes)}`).toBe(true);
  }
});
