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
  const hill=page.locator('#locations-page #story-locations .location-row').filter({has:page.locator('strong',{hasText:/^Пагорб$/})});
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
  return page.locator('#locations-page #story-locations .location-row').filter({has:page.locator('strong',{hasText:/^Пагорб$/})});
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
