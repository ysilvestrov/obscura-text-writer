import {test,expect} from '../../../frontend/browser-test.mjs';

// VALID-LINKS rule (г) in the browser: after a card is saved the author decides whether the dependent scenes lose the
// validity of their links; «Ні» changes nothing.
test.use({locale:'uk-UA'});

async function saveChangedCard(page,request){
  const fixture=await(await request.post('/test-card-invalidation')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
  await page.goto(`/stories/${fixture.story_id}/characters?scene=${fixture.scene_id}`);
  const card=page.locator('.character-editor fieldset').first();
  await expect(card.locator('textarea')).toHaveValue('Доглядачка маяка.');
  await card.locator('textarea').fill('Доглядачка маяка на пагорбі.');
  await page.locator('#characters-save').click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Змінено картки: Олена. Позначити залежні сцени як неперевірені? Сцен: 1.');
  return {fixture,dialog};
}

test('«Так» marks the dependent scene unchecked',async({page,request})=>{
  const {fixture,dialog}=await saveChangedCard(page,request);
  await dialog.getByRole('button',{name:'Так'}).click();
  await expect(page.locator('#notice')).toContainText('Залежні сцени позначено як неперевірені.');
  await page.locator('#characters-return').click();
  await expect(page.locator('#workspace-scene-status')).toContainText('Не перевірено');
  const view=await(await request.get(`/api/stories/${fixture.story_id}`)).json();
  expect(view.material_status[fixture.scene_id].links.brief.status).toBe('unchecked');
});

test('«Ні» keeps the scene valid',async({page,request})=>{
  const {fixture,dialog}=await saveChangedCard(page,request);
  await dialog.getByRole('button',{name:'Ні'}).click();
  await expect(dialog).toBeHidden();
  await page.locator('#characters-return').click();
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
  const view=await(await request.get(`/api/stories/${fixture.story_id}`)).json();
  expect(view.material_status[fixture.scene_id].validity).toBe('valid');
});

test('a location entry asks too, and «Так» unchecks the scene',async({page,request})=>{
  const fixture=await(await request.post('/test-card-invalidation')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
  // MEMORY-LOCATIONS-S12: the locations live on their own page; the workspace shows the outcome on return.
  await page.locator('#workspace-locations').click();
  await page.locator('#locations-page .location-node[data-path="Пагорб"]').click();
  const hill=page.locator('#locations-page .location-row[data-path="Пагорб"]');
  await hill.locator('details.location-entry-add summary').click();
  const form=hill.locator('details.location-entry-add form');
  await form.getByLabel('Текст відомості').fill('Вітряний пагорб над морем.');
  await form.getByRole('button',{name:'Додати',exact:true}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Змінено локації: Пагорб. Позначити залежні сцени як неперевірені? Сцен: 1.');
  await dialog.getByRole('button',{name:'Так'}).click();
  await expect(dialog).toBeHidden();
  await page.locator('#locations-return').click();
  await expect(page.locator('#workspace-scene-status')).toContainText('Не перевірено');
});

// LOCATION-ENTRIES: an edit and a deletion of an entry the scene sees ask about the dependent scene the same way.
async function openHillWithEntry(page,request){
  const fixture=await(await request.post('/test-card-invalidation')).json();
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const hill=data.locations.find(card=>card.path==='Пагорб');
  const added=await request.post(`/api/stories/${fixture.story_id}/locations/${hill.id}/entries`,
    {data:{aspect:'general',text:'Вітряний пагорб.',availability:'timeless',expected_revision:data.story_revision}});
  expect(added.status()).toBe(200);
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
  await page.locator('#workspace-locations').click();
  await page.locator('#locations-page .location-node[data-path="Пагорб"]').click();
  return page.locator('#locations-page .location-row[data-path="Пагорб"]');
}

async function acceptAndReturn(page){
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Змінено локації: Пагорб. Позначити залежні сцени як неперевірені? Сцен: 1.');
  await dialog.getByRole('button',{name:'Так'}).click();
  await expect(dialog).toBeHidden();
  await page.locator('#locations-return').click();
  await expect(page.locator('#workspace-scene-status')).toContainText('Не перевірено');
}

test('an edited location entry asks, and «Так» unchecks the scene',async({page,request})=>{
  const hill=await openHillWithEntry(page,request);
  await hill.getByRole('button',{name:'Змінити'}).click();
  const form=hill.locator('.location-entry-group form');
  await form.getByLabel('Текст відомості').fill('Вітряний пагорб над морем.');
  await form.getByRole('button',{name:'Зберегти'}).click();
  await acceptAndReturn(page);
});

test('a deleted location entry asks, and «Так» unchecks the scene',async({page,request})=>{
  const hill=await openHillWithEntry(page,request);
  await hill.getByRole('button',{name:'Видалити'}).click();
  await page.locator('.app-dialog').getByRole('button',{name:'Видалити'}).click();
  await acceptAndReturn(page);
});

// VALID-CARDS (import), spec 2026-12-19 §3: a locations.md file that changes what the scene shows asks the same question
// once the import is done; a repeat of the file changes nothing shown and asks nothing.
async function importLocations(page,name,text){
  // The first read of the book folds the section unless the author has opened it, so it is opened once the scene is there.
  await expect(page.locator('#mode-tabs [aria-selected="true"]')).toHaveCount(1);
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  await page.locator('.importer').evaluate(e=>e.open=true);
  await page.locator('#import-sources [name="locations"]').setInputFiles({name,mimeType:'text/plain',buffer:Buffer.from(text)});
  await page.locator('#import-sources button').click();
}

test('an imported locations file asks, «Так» unchecks the scene, and a repeat asks nothing',async({page,request})=>{
  const fixture=await(await request.post('/test-card-invalidation')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
  const file='## Пагорб\nЗагальне: Вітряний пагорб над морем.\n';
  await importLocations(page,'hill.md',file);
  const dialog=page.locator('.app-dialog');
  await expect(dialog.locator('#app-dialog-message')).toHaveText('Змінено локації: Пагорб. Позначити залежні сцени як неперевірені? Сцен: 1.');
  await dialog.getByRole('button',{name:'Так'}).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator('#workspace-scene-status')).toContainText('Не перевірено');
  await expect(page.locator('#import-sources')).not.toHaveAttribute('aria-busy','true');
  await importLocations(page,'again.md',file);
  await expect(page.locator('#import-results .import-file-result')).toContainText('again.md');
  await expect(page.locator('#import-sources')).not.toHaveAttribute('aria-busy','true');
  await expect(dialog).toHaveCount(0);
});

test('an imported file naming seven places shows five paths and the rest as a count',async({page,request})=>{
  const fixture=await(await request.post('/test-card-invalidation')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  const places=['Пагорб','Сад','Ліс','Поле','Річка','Міст','Вежа'];
  await importLocations(page,'many.md',places.map(p=>`## ${p}\nЗагальне: ${p} вдень.\n`).join(''));
  const dialog=page.locator('.app-dialog');
  await expect(dialog.locator('#app-dialog-message')).toHaveText('Змінено локації: Пагорб, Сад, Ліс, Поле, Річка, та ще 2. Позначити залежні сцени як неперевірені? Сцен: 1.');
  await dialog.getByRole('button',{name:'Ні'}).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator('#workspace-scene-status')).toContainText('Валідна');
});