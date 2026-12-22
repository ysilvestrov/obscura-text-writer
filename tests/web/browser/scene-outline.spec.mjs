import {test,expect,richEditorReady} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});

// SCENE-OUTLINE-S01/S08/S11: «Чернетка / Конспект» on the brief step, the outline head on the draft tab, «Це вже мій текст».
const toggle=page=>page.locator('#workspace-draft-variant');
const menu=page=>page.locator('#workspace-draft-variant-menu');
const primary=page=>page.locator('#workspace-primary');

async function openBrief(page,f){
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=brief`);
  await expect(primary(page)).toBeEnabled();
}

test('choosing «Конспект» changes the action, the readiness and the run request',async({page,request})=>{
  const f=await(await request.post('/test-draft-writer')).json();
  await openBrief(page,f);
  await expect(toggle(page)).toBeVisible();
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Чернетка');
  await expect(toggle(page)).toHaveAttribute('aria-haspopup','menu');
  await expect(toggle(page)).toHaveAttribute('aria-expanded','false');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати чернетку');
  // Keyboard: the menu opens, arrows move between the items, Escape closes and returns focus.
  await toggle(page).focus();await page.keyboard.press('Enter');
  await expect(menu(page)).toBeVisible();
  await expect(toggle(page)).toHaveAttribute('aria-expanded','true');
  await expect(menu(page).getByRole('menuitemradio',{name:'Чернетка'})).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(menu(page).getByRole('menuitemradio',{name:'Конспект'})).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu(page)).toBeHidden();
  await expect(toggle(page)).toBeFocused();
  const readiness=page.waitForRequest(r=>r.url().includes('/readiness?')&&r.url().includes('draft_variant=outline'));
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  await expect(menu(page)).toBeHidden();
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Конспект');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати конспект');
  await readiness;
  await expect(primary(page)).toBeEnabled();
  const run=page.waitForRequest(r=>r.url().endsWith('/api/runs')&&r.method()==='POST');
  await primary(page).click();
  expect((await run).postDataJSON().request.draft_variant).toBe('outline');
  // The finished outline opens on the draft tab with its badge and the Ghost Mode action.
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-outline-badge')).toBeVisible();
  await expect(primary(page)).toHaveAccessibleName('Відкрити Ghost Mode');
});

test('the choice is remembered for the scene after a reload',async({page,request})=>{
  const f=await(await request.post('/test-draft-writer')).json();
  await openBrief(page,f);
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  expect(await page.evaluate(id=>localStorage.getItem('obscura.draftVariant.'+id),f.scene_id)).toBe('outline');
  await page.reload();
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Конспект');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати конспект');
  await toggle(page).click();
  await expect(menu(page).getByRole('menuitemradio',{name:'Конспект'})).toHaveAttribute('aria-checked','true');
  await menu(page).getByRole('menuitemradio',{name:'Чернетка'}).click();
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати чернетку');
  expect(await page.evaluate(id=>localStorage.getItem('obscura.draftVariant.'+id),f.scene_id)).toBe('prose');
});

test('a throwing storage gives «Чернетка» and a plain draft run without an error',async({page,request})=>{
  await page.addInitScript(()=>{
    for(const name of ['getItem','setItem','removeItem']){
      const original=Storage.prototype[name];
      Storage.prototype[name]=function(key,...rest){if(String(key).startsWith('obscura.draftVariant.'))throw new DOMException('denied','SecurityError');return original.call(this,key,...rest)};
    }
  });
  const f=await(await request.post('/test-draft-writer')).json();
  await openBrief(page,f);
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Чернетка');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати чернетку');
  const run=page.waitForRequest(r=>r.url().endsWith('/api/runs')&&r.method()==='POST');
  await primary(page).click();
  expect('draft_variant' in (await run).postDataJSON().request).toBe(false);
  await expect(page.locator('#workspace-material')).toContainText('Абзац 60');
  await expect(page.locator('#notice[data-kind="error"]')).toHaveCount(0);
});

test('a choice made while the storage throws lives in memory until reload',async({page,request})=>{
  await page.addInitScript(()=>{
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,...rest){if(String(key).startsWith('obscura.draftVariant.'))throw new DOMException('quota','QuotaExceededError');return original.call(this,key,...rest)};
  });
  const f=await(await request.post('/test-draft-writer')).json();
  await openBrief(page,f);
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати конспект');
  await page.reload();
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Чернетка');
  await expect(page.locator('#notice[data-kind="error"]')).toHaveCount(0);
});

test('an outline head: badge, «Відкрити Ghost Mode», no taking as prose and no editing',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(page.locator('#workspace-outline-badge')).toBeVisible();
  await expect(page.locator('#workspace-outline-badge')).toHaveText('Конспект');
  await expect(primary(page)).toHaveAccessibleName('Відкрити Ghost Mode');
  await expect(page.locator('#workspace-use-draft')).toBeHidden();
  await expect(page.locator('#workspace-ghost')).toBeHidden();
  await expect(toggle(page)).toBeHidden();
  // The scene list names the outline.
  await expect(page.locator('#scene-list .scene-item.active small')).toContainText('конспект');
  await primary(page).click();
  await expect(page.locator('#ghost-mode')).toBeVisible();
  await expect(page.locator('#ghost-mode .ghost-progress')).toContainText('Блок 1 з 3');
});

test('«Це вже мій текст» removes the outline mark after a confirmation',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(page.locator('#workspace-outline-badge')).toBeVisible();
  await page.locator('#workspace-history summary').click();
  await expect(page.locator('#history-version option').first()).toContainText('Конспект');
  const unmark=page.locator('#version-panel').getByRole('button',{name:'Це вже мій текст'});
  await expect(unmark).toBeEnabled();
  const call=page.waitForRequest(r=>r.url().endsWith(`/api/scenes/${f.scene_id}/draft/unmark-outline`)&&r.method()==='POST');
  await unmark.click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Зняти позначку конспекту?');
  await dialog.locator('.app-dialog-actions button').last().click();
  expect((await call).postDataJSON().version_id).toBe(f.draft_id);
  await expect(page.locator('#workspace-outline-badge')).toBeHidden();
  // The author's text in outline mode is edited again (errors only on the server).
  await expect(primary(page)).toHaveAccessibleName('Зберегти й редагувати');
  await expect(page.locator('#workspace-use-draft')).toBeVisible();
  await expect(page.locator('#workspace-ghost')).toBeVisible();
  await expect(page.locator('#history-version option').first()).not.toContainText('Конспект');
  await expect(unmark).toBeHidden();
});

test('an edited outline is saved and still opens Ghost Mode',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(primary(page)).toHaveAccessibleName('Відкрити Ghost Mode');
  await richEditorReady(page,'draft');
  await page.locator('#editor').focus();
  await page.keyboard.type('Вечір теплий.');await page.keyboard.press('Enter');
  await expect(page.locator('#save-text')).toBeEnabled();
  await primary(page).click();
  await expect(page.locator('#ghost-mode')).toBeVisible();
  await expect(page.locator('#ghost-mode .ghost-progress')).toContainText('Блок 1 з 4');
  await expect(page.locator('#notice[data-kind="error"]')).toHaveCount(0);
  const data=await(await request.get(`/api/scenes/${f.scene_id}/versions`)).json();
  expect(data.versions.find(v=>v.id===data.scene.heads.draft).draft_form).toBe('outline');
});

test('the menu button names its purpose and the current variant',async({page,request})=>{
  const f=await(await request.post('/test-draft-writer')).json();
  await openBrief(page,f);
  await expect(toggle(page)).toHaveAttribute('aria-label','Варіант чернетки: Чернетка');
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  await expect(toggle(page)).toHaveAttribute('aria-label','Варіант чернетки: Конспект');
});

test('with a draft already there, «Конспект» offers a new outline version',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=brief`);
  await expect(toggle(page)).toBeVisible();
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  await expect(primary(page)).toHaveAccessibleName('Створити новий варіант конспекту');
});

test('a choice of this page wins over a value the storage could not replace',async({page,request})=>{
  await page.addInitScript(()=>{
    const original=Storage.prototype.setItem;window.__setItem=original;
    Storage.prototype.setItem=function(key,...rest){if(String(key).startsWith('obscura.draftVariant.'))throw new DOMException('quota','QuotaExceededError');return original.call(this,key,...rest)};
  });
  const f=await(await request.post('/test-draft-writer')).json();
  await page.goto('/');
  await page.evaluate(id=>window.__setItem.call(localStorage,'obscura.draftVariant.'+id,'prose'),f.scene_id);
  await openBrief(page,f);
  await toggle(page).click();
  await menu(page).getByRole('menuitemradio',{name:'Конспект'}).click();
  await expect(primary(page)).toHaveAccessibleName('Зберегти й написати конспект');
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Конспект');
});

test('the outline guards hold while the version history cannot be loaded',async({page,request})=>{
  const f=await(await request.post('/test-scene-outline')).json();
  let hits=0;
  await page.route(/\/api\/scenes\/[^/]+\/versions/,route=>{hits++;return route.fulfill({status:500,contentType:'application/json',body:'{"detail":"down"}'})});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect.poll(()=>hits).toBeGreaterThan(0);
  await expect(primary(page)).toHaveAccessibleName('Відкрити Ghost Mode');
  await expect(page.locator('#workspace-use-draft')).toBeHidden();
  await expect(page.locator('#workspace-ghost')).toBeHidden();
  await expect(page.locator('#workspace-outline-badge')).toBeVisible();
});
