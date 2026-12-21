import {test,expect} from '../../../frontend/browser-test.mjs';

test.use({locale:'uk-UA'});
const view=async(request,id)=>(await request.get(`/api/stories/${id}`)).json();
// The scene panel lives in a collapsed details block on both layouts; opening it is not layout specific.
// WORKSPACE-TRANSITION: these tests open and click scenes from the Plan tab; the plan is always filled, so §3 keeps the
// Plan. The material is in the editor once the Plan tab is selected and the material panel is no longer busy.
const planLoaded=async page=>{
  await expect(page.locator('#mode-tabs [data-mode="plan"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
};
// The scene panel is opened over the loaded material: the test's actions follow it.
const openPanel=async page=>{
  await planLoaded(page);
  await page.locator('.tool-section[data-section=scene]').evaluate(details=>{details.open=true});
  await expect(page.locator('#scene-settings')).toBeVisible();
};
const selectScene=async(page,index)=>{
  if(test.info().project.name==='mobile'){
    const option=await page.locator('#scene-select-mobile option').nth(index).getAttribute('value');await page.locator('#scene-select-mobile').selectOption(option);
  }else await page.locator('#scene-list .scene-item').nth(index).click();
  await expect(page.locator('#scene-list .scene-item').nth(index)).toHaveAttribute('aria-current','true');
  await planLoaded(page);
};
const selectedSceneId=page=>page.evaluate(async()=>(await import('/static/editor.js')).state.scene?.id??null);

test('a slow scene settings save does not pull the selection back to its scene',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await expect(page.locator('#scene-list .scene-item')).toHaveCount(2);
  await openPanel(page);
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route(`**/api/scenes/${scene_id}`,async route=>{if(route.request().method()==='PATCH')await held;await route.continue()});
  const form=page.locator('#scene-settings');
  await form.locator('input[name="title"]').fill('Перейменована сцена');
  await form.getByRole('button',{name:'Зберегти параметри'}).click();
  await selectScene(page,1);
  await expect.poll(()=>selectedSceneId(page)).toBe(second.id);
  release();
  await expect(page.locator('#notice')).toContainText('Параметри сцени збережено');
  expect(await selectedSceneId(page)).toBe(second.id);
  await expect(form.locator('input[name="title"]')).toHaveValue('Друга сцена');
  expect((await view(request,story_id)).scenes.find(s=>s.id===scene_id).title).toBe('Перейменована сцена');
});

test('scene field hints open from a "?" button and the flashback checkbox shares a row with its name',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-settings');
  const hints={
    'scene-target-help':'Рекомендовано до 15 000 слів',
    'scene-language-help':'Зміна мови прози робить чернетку й прозу сцени застарілими.',
    'scene-flashback-help':'Спогад додає до пам’яті лише факти й не змінює станів персонажів.',
    'scene-cast-help':'Склад визначається рядком «Персонажі:» або «Хто бере участь:» у плані.',
  };
  for(const [id,text] of Object.entries(hints)){
    const tip=form.locator(`#${id}`),help=form.locator(`button.help-tip[aria-describedby="${id}"]`);
    await expect(tip).toBeHidden();
    await expect(tip).toHaveText(text);
    await expect(help).toHaveAttribute('aria-label','Підказка до поля');
    await help.focus();
    await expect(tip).toBeVisible();
    await help.blur();
  }
  await expect(form.locator('small')).toHaveCount(0);
  // The help buttons are not the labelled controls: the field names still name their inputs.
  await expect(form.getByLabel('Орієнтир, слів')).toHaveAttribute('name','target_words');
  await expect(form.getByLabel('Мова прози')).toHaveAttribute('name','prose_language');
  const box=await form.locator('input[name="flashback"]').boundingBox(),name=await form.locator('label[for="scene-flashback"]').boundingBox();
  expect(Math.abs((box.y+box.height/2)-(name.y+name.height/2))).toBeLessThan(4);
  expect(name.x).toBeGreaterThan(box.x);
  await form.locator('label[for="scene-flashback"]').click();
  await expect(form.locator('input[name="flashback"]')).toBeChecked();
});

// UI-002-S03: a story refresh redraws the scene forms; what the author typed for the same scene stays in them.
const refreshed=page=>page.evaluate(()=>{window.__refreshed=new Promise(resolve=>document.addEventListener('story-refreshed',resolve,{once:true}))});
const refreshNow=page=>page.evaluate(()=>import('/static/editor.js').then(m=>m.refresh()));
const sceneOf=async(request,story_id,scene_id)=>(await view(request,story_id)).scenes.find(s=>s.id===scene_id);

test('saving the plan keeps the word target the author typed but could not save yet',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-settings'),words=form.locator('input[name="target_words"]');
  await page.locator('#editor').focus();await page.keyboard.type(' Ще рядок.');
  await words.fill('1500');
  await form.getByRole('button',{name:'Зберегти параметри'}).click();
  await expect(page.locator('#notice')).toContainText('Спершу збережіть текст');
  await refreshed(page);
  await page.locator('#save-text').click();
  await page.evaluate(()=>window.__refreshed);
  await expect(words).toHaveValue('1500');
  await form.getByRole('button',{name:'Зберегти параметри'}).click();
  await expect(page.locator('#notice')).toContainText('Параметри сцени збережено');
  const saved=await sceneOf(request,story_id,scene_id);
  expect([saved.target_words,saved.title]).toEqual([1500,'Зорі над парком']);
  expect(saved.beats).toContain('Ще рядок.');
});

test('a refresh without any save keeps typed scene fields and switching scenes drops them',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await request.post(`/api/stories/${story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}});
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-settings');
  await form.locator('input[name="target_words"]').fill('1500');
  await form.locator('input[name="title"]').fill('Нова назва');
  await refreshNow(page);
  await expect(form.locator('input[name="target_words"]')).toHaveValue('1500');
  await expect(form.locator('input[name="title"]')).toHaveValue('Нова назва');
  await selectScene(page,1);
  await expect(form.locator('input[name="title"]')).toHaveValue('Друга сцена');
  await selectScene(page,0);
  await expect(form.locator('input[name="title"]')).toHaveValue('Зорі над парком');
  await expect(form.locator('input[name="target_words"]')).toHaveValue('1000');
});

test('an emptied word target stays empty over a refresh',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const words=page.locator('#scene-settings input[name="target_words"]');
  await words.fill('');
  await refreshNow(page);
  await expect(words).toHaveValue('');
});

test('saving the word target sends only it and keeps a title changed elsewhere',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-settings');
  await form.locator('input[name="target_words"]').fill('1500');
  const before=await sceneOf(request,story_id,scene_id);
  expect((await request.patch(`/api/scenes/${scene_id}`,{data:{story_id,expected_revision:before.revision,title:'Назва з чату'}})).status()).toBe(200);
  // What scene-sync-workspace does when the author returns to the tab after a change made elsewhere.
  await page.evaluate(()=>import('/static/editor.js').then(m=>{m.state.externalChange=true;return m.refresh({fresh:true})}));
  await expect(form.locator('input[name="title"]')).toHaveValue('Назва з чату');
  await expect(form.locator('input[name="target_words"]')).toHaveValue('1500');
  const bodies=[];page.on('request',r=>{if(r.method()==='PATCH'&&r.url().endsWith(`/api/scenes/${scene_id}`))bodies.push(r.postDataJSON())});
  await form.getByRole('button',{name:'Зберегти параметри'}).click();
  await expect(page.locator('#notice')).toContainText('Параметри сцени збережено');
  expect(bodies).toEqual([{story_id,expected_revision:before.revision+1,target_words:1500}]);
  const saved=await sceneOf(request,story_id,scene_id);
  expect([saved.target_words,saved.title]).toEqual([1500,'Назва з чату']);
  await form.getByRole('button',{name:'Зберегти параметри'}).click();
  await expect(page.locator('#notice')).toContainText('Без змін');
  expect(bodies.length).toBe(1);
});

test('a flashback mark saved in the plan wins over the unchecked flashback field',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-settings'),flashback=form.locator('input[name="flashback"]');
  await form.locator('label[for="scene-flashback"]').click();
  await expect(flashback).toBeChecked();
  await form.locator('label[for="scene-flashback"]').click();
  await expect(flashback).not.toBeChecked();
  await page.locator('#editor').fill('Початок: Рік -2 (спогад)\nДії: Лєра дивиться на зорі.');
  await refreshed(page);
  await page.locator('#save-text').click();
  await page.evaluate(()=>window.__refreshed);
  await expect(flashback).toBeChecked();
  await expect(flashback).toBeDisabled();
});

test('an unsaved own scene rating survives a refresh with all three axes',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const form=page.locator('#scene-rating');
  await form.getByLabel('Власний рейтинг').check();
  await form.locator('select[name="violence"]').selectOption('2');
  await refreshNow(page);
  await expect(form.getByLabel('Власний рейтинг')).toBeChecked();
  expect(await Promise.all(['sexual','violence','themes'].map(axis=>form.locator(`select[name="${axis}"]`).inputValue()))).toEqual(['0','2','0']);
  await form.getByRole('button',{name:'Зберегти рейтинг сцени'}).click();
  await expect(page.locator('#notice')).toContainText('Рейтинг сцени збережено');
  expect((await view(request,story_id)).scene_ratings[scene_id]).toEqual({effective:{sexual:0,violence:2,themes:0},source:'scene'});
});

// #516: the scene section shows only the scene settings and rating; its empty-state line says so and is gone once a
// scene's forms are drawn.
test('the scene section names what it shows and hides its empty-state line while a scene is selected',async({page,request})=>{
  const {story_id,scene_id}=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${story_id}?scene=${scene_id}`);
  await openPanel(page);
  const empty=page.locator('#context-content');
  await expect(empty).toBeHidden();
  await expect(empty).toHaveText('Виберіть сцену — тут з’являться її параметри й рейтинг.');
  const scene=await sceneOf(request,story_id,scene_id);
  expect((await request.post(`/api/scenes/${scene_id}/trash`,{data:{story_id,expected_revision:scene.revision}})).ok()).toBe(true);
  await page.goto(`/stories/${story_id}`);
  await page.locator('.tool-section[data-section=scene]').evaluate(details=>{details.open=true});
  await expect(empty).toBeVisible();
  await expect(page.locator('#scene-settings')).toHaveCount(0);
  await expect(page.locator('#scene-rating')).toHaveCount(0);
});
