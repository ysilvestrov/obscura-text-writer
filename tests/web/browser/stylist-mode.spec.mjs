import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});

// STYLIST-MODE-S01/S03/S04: «Стиль і помилки ▾ / Тільки помилки» on the draft and prose steps, stored on the scene.
const toggle=page=>page.locator('#workspace-stylist-mode');
const menu=page=>page.locator('#workspace-stylist-mode-menu');
const scene=async(request,f)=>(await(await request.get(`/api/stories/${f.story_id}`)).json()).scenes.find(s=>s.id===f.scene_id);

test('the author switches the mode on the draft step and it survives a reload',async({page,request})=>{
  const f=await(await request.post('/test-author-mode?mode=obscura')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(toggle(page)).toBeVisible();
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Стиль і помилки');
  await expect(toggle(page)).toHaveAttribute('aria-haspopup','menu');
  await toggle(page).focus();await page.keyboard.press('Enter');
  await expect(menu(page).getByRole('menuitemradio',{name:'Стиль і помилки'})).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(menu(page).getByRole('menuitemradio',{name:'Тільки помилки'})).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu(page)).toBeHidden();await expect(toggle(page)).toBeFocused();
  const put=page.waitForRequest(r=>r.url().endsWith(`/api/scenes/${f.scene_id}/stylist-mode`)&&r.method()==='PUT');
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Тільки помилки'}).click();
  expect((await put).postDataJSON().stylist_mode).toBe('errors');
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Тільки помилки');
  expect((await scene(request,f)).stylist_mode).toBe('errors');
  await page.reload();
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Тільки помилки');
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Стиль і помилки'}).click();
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Стиль і помилки');
  expect((await scene(request,f)).stylist_mode).toBeUndefined();
});

test('a Ghost Mode save turns «Тільки помилки» on',async({page,request})=>{
  const f=await(await request.post('/test-ghost-mode?format=plain')).json();
  const current=await scene(request,f);
  const saved=await request.post(`/api/scenes/${f.scene_id}/ghost-rewrite`,{data:{source_draft_id:f.draft_id,text:'Сонце сідало над морем, маяк уже світив.\n\nДоглядачка піднялася нагору й зупинилася біля вікна.',
    content_format:'plain',expected_revision:current.revision}});
  expect(saved.ok(),await saved.text()).toBeTruthy();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Тільки помилки');
});

test('hidden for an outline head and in «Пишу сам»',async({page,request})=>{
  const outline=await(await request.post('/test-scene-outline')).json();
  await page.goto(`/stories/${outline.story_id}?scene=${outline.scene_id}&material=draft`);
  await expect(page.locator('#workspace-outline-badge')).toBeVisible();
  await expect(toggle(page)).toBeHidden();
  const author=await(await request.post('/test-author-mode')).json();
  await page.goto(`/stories/${author.story_id}?scene=${author.scene_id}&material=draft`);
  await expect(page.locator('#workspace-primary')).toBeVisible();
  await expect(toggle(page)).toBeHidden();
});

test('locked to «Тільки помилки» once the author wrote the scene from an outline',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  const current=await scene(request,f);
  const saved=await request.post(`/api/scenes/${f.scene_id}/ghost-rewrite`,{data:{source_draft_id:f.draft_id,text:'Лєра вийшла в парк.\n\nЛіхтарі вздовж алеї вже горіли.\n\nБіля ставка вона зупинилася.',
    content_format:'plain',expected_revision:current.revision}});
  expect(saved.ok(),await saved.text()).toBeTruthy();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(toggle(page)).toBeVisible();
  await expect(toggle(page)).toHaveAccessibleName('Режим Стиліста: Тільки помилки');
  await expect(toggle(page)).toHaveAttribute('aria-disabled','true');
  // R20-WORKSPACE-ICONS: the icon button keeps why it is locked, after its name.
  await expect(toggle(page)).toHaveAttribute('title','Режим Стиліста: Тільки помилки\nСцену пишуть із конспекту: Стиліст лише виправляє помилки');
  // Playwright does not click an aria-disabled control by itself; the click must still reach the button and open nothing.
  await toggle(page).click({force:true});
  await expect(menu(page)).toBeHidden();
});
