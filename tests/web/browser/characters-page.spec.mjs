import {test,expect} from '../../../frontend/browser-test.mjs';

test('characters page saves, previews and returns to the same material',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=prose`);
  await expect(page.locator('#mode-tabs [data-mode="prose"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  await page.locator('#workspace-characters').click();
  await expect(page.locator('#characters-page')).toBeVisible();
  await page.locator('#characters-add').click();
  await page.locator('[data-ui-locale="uk"]').click();
  const card=page.locator('.character-editor fieldset').last();
  await card.locator('input').fill('Олена');
  await card.getByRole('button',{name:/Додати відомість|Add detail/}).click();
  await card.locator('textarea').fill('Працює у бібліотеці. '.repeat(35));
  await card.locator('select').first().selectOption('timeless');
  await page.locator('[data-ui-locale="en"]').click();
  await expect(card.locator('input')).toHaveValue('Олена');
  await page.locator('#characters-preview').click();
  await expect(page.locator('#characters-preview-text')).toContainText('No information is available');
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toHaveText('Details saved');
  await expect(page.locator('#characters-save')).toBeDisabled();
  const saved=await(await request.get(`/api/stories/${f.story_id}/characters`)).json();
  const view=await(await request.get(`/api/stories/${f.story_id}`)).json();
  const scene=view.scenes.find(s=>s.id===f.scene_id);
  const cast=await request.patch(`/api/scenes/${f.scene_id}`,{data:{story_id:f.story_id,expected_revision:scene.revision,character_ids:[saved.cards.at(-1).id]}});
  expect(cast.ok()).toBeTruthy();
  await page.reload();
  await expect(page.locator('#characters-preview')).toBeEnabled();
  await page.locator('#characters-preview').click();
  await expect(page.locator('#characters-preview-text')).toContainText('Працює у бібліотеці.');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  await page.evaluate(()=>scrollTo(0,0));
  await page.screenshot({path:test.info().outputPath('characters-page.png'),fullPage:true});
  await page.locator('#characters-return').click();
  await expect(page.locator('#mode-tabs [data-mode="prose"]')).toHaveAttribute('aria-selected','true');
});

test('empty story, dirty navigation and failed save preserve edits',async({page,request})=>{
  const story=await(await request.post('/api/stories',{data:{title:'Персонажі без сцен'}})).json();
  await page.goto(`/stories/${story.id}/characters`);
  await expect(page.locator('#characters-preview')).toBeDisabled();
  await page.locator('#characters-add').click();
  await page.locator('.character-editor fieldset input').fill('Марія');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.locator('#characters-return').click();
  await expect(page.locator('#characters-page')).toBeVisible();
  await page.route(`**/api/stories/${story.id}/characters`,async route=>{
    if(route.request().method()==='PUT')await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Конфлікт версій'})});else await route.continue();
  });
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toContainText('Конфлікт');
  await expect(page.locator('.character-editor fieldset input')).toHaveValue('Марія');
  await expect(page.locator('#characters-save')).toBeEnabled();
});


test('unsaved manuscript is protected before opening characters',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}`);
  // The template's editor accepts text before the page script runs; the plan tab exists only once the scene is opening.
  await expect(page.locator('#mode-tabs [data-mode="plan"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('#editor')).toBeEditable();
  await page.locator('#editor').fill('Незбережений план.');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.locator('#workspace-characters').click();
  await expect(page.locator('#workspace')).toBeVisible();
  await expect(page.locator('#editor')).toHaveValue('Незбережений план.');
});


test('word target recommendation permits larger values',async({page,request})=>{
  await page.goto('/');
  const target=page.locator('[name="target_words"]');
  await target.fill('25000');
  expect(await target.evaluate(el=>el.checkValidity())).toBeTruthy();
  await expect(page.locator('#word-target-help')).toContainText(/15.?000/);
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}`);
  await page.locator('.tool-section[data-section=scene] > summary').click();
  const scene=page.locator('#scene-settings [name="target_words"]');
  await scene.fill('30000');
  expect(await scene.evaluate(el=>el.checkValidity())).toBeTruthy();
  await expect(page.locator('#scene-target-help')).toContainText(/15.?000/);
});

test('a warning about names follows the interface language on load and in preview',async({page,request})=>{
  const UK='Ім’я «Anna» мають кілька карток: Anna, anna.; у плані воно не розпізнається.';
  const EN='Several cards have the name «Anna»: Anna, anna.; a plan cannot use it.';
  const f=await(await request.post('/test-fixture')).json(),url=`/api/stories/${f.story_id}/characters`;
  const loaded=await(await request.get(url)).json();
  const cards=[...loaded.cards,{id:null,name:'Anna',entries:[detail('The lighthouse keeper.')]},{id:null,name:'anna.',entries:[detail('Her niece.')]}];
  const stored=await(await request.put(url,{data:{expected_revision:loaded.revision,cards}})).json();
  const scene=(await(await request.get(`/api/stories/${f.story_id}`)).json()).scenes.find(s=>s.id===f.scene_id);
  expect((await request.patch(`/api/scenes/${f.scene_id}`,{data:{story_id:f.story_id,expected_revision:scene.revision,character_ids:[stored.cards.at(-1).id]}})).ok()).toBeTruthy();
  await page.goto(`/stories/${f.story_id}/characters`);
  await page.locator('[data-ui-locale="en"]').click();
  const warning=page.locator('#characters-warning');
  await expect(warning).toHaveText(EN);
  await expect(page.locator('#characters-status')).toHaveText('Saved details');
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(warning).toHaveText(UK);
  await page.locator('[data-ui-locale="en"]').click();
  await page.locator('#characters-preview').click();
  const info=page.locator('#characters-preview + [role="status"]');
  await expect(info).toHaveText('Future details excluded: 0. '+EN);
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(info).toHaveText('Виключено майбутніх відомостей: 0. '+UK);
  await expect(warning).toHaveText(UK);
});

test('a detail has one of three times and only the third asks for a scene',async({page,request},testInfo)=>{
  const story=await(await request.post('/api/stories',{data:{title:'Категорії'}})).json(),url=`/api/stories/${story.id}/characters`;
  const scenes=[];
  for(const title of ['Зустріч','Злам'])scenes.push(await(await request.post(`/api/stories/${story.id}/scenes`,{data:{title}})).json());
  const loaded=await(await request.get(url)).json();
  expect((await request.put(url,{data:{expected_revision:loaded.revision,cards:[{id:null,name:'Анна',entries:[detail('Давній опис','unclassified')]}]}})).ok()).toBeTruthy();
  await page.goto(`/stories/${story.id}/characters`);
  await page.locator('[data-ui-locale="uk"]').click();
  const card=page.locator('.character-editor fieldset'),rows=card.locator('.character-entry');
  const time=row=>row.getByLabel('Якого часу стосується'),from=row=>row.getByLabel('Перша сцена доступності'),hint=row=>row.getByText('Зміна від цієї сцени або таємниця, яка в ній відкривається');
  await expect(time(rows.first()).locator('option')).toHaveText(['Позачасова — правда завжди','На початок книги','На початок сцени']);
  await expect(time(rows.first())).toHaveValue('book_start');
  await expect(from(rows.first())).toBeHidden();
  await expect(hint(rows.first())).toBeHidden();
  await expect(page.locator('#characters-warning p')).toHaveCount(0);
  await card.getByRole('button',{name:'Додати відомість'}).click();
  const added=rows.nth(1);
  await expect(time(added)).toHaveValue('book_start');
  await added.locator('textarea').fill('Має шрам');
  await time(added).selectOption('from_scene');
  await expect(hint(added)).toBeVisible();
  await from(added).selectOption({label:'2. Злам'});
  await card.screenshot({path:testInfo.outputPath('times.png')});
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toHaveText('Відомості збережено');
  const saved=await(await request.get(url)).json();
  expect(saved.cards[0].entries.map(entry=>[entry.availability,entry.available_from_scene_id])).toEqual([['book_start',null],['from_scene',scenes[1].id]]);
  await page.locator('[data-ui-locale="en"]').click();
  await expect(rows.first().getByLabel('When it is true').locator('option')).toHaveText(['Timeless — always true','At the start of the book','At the start of a scene']);
});

test('find a character filters cards, jumps and never loses edits',async({page,request})=>{
  // CHARACTER-TIME-S04 (#75)
  const story=await(await request.post('/api/stories',{data:{title:'Пошук персонажів'}})).json();
  expect((await request.post(`/api/stories/${story.id}/scenes`,{data:{title:'Зустріч'}})).ok()).toBeTruthy();
  const url=`/api/stories/${story.id}/characters`;
  const entry=text=>({id:null,text,origin:'author',sources:[],availability:'timeless',available_from_scene_id:null});
  const cards=[{id:null,name:'Маріанна',entries:[entry('Сусідка')]},{id:null,name:'Анна',entries:[entry('Лікарка')]},
    {id:null,name:'Хазяїн',entries:[entry("Інше ім'я: Джон")]}];
  const loaded=await(await request.get(url)).json();
  expect((await request.put(url,{data:{expected_revision:loaded.revision,cards}})).ok()).toBeTruthy();
  await page.goto(`/stories/${story.id}/characters`);
  const find=page.locator('#characters-find'),groups=page.locator('.character-editor fieldset'),count=page.locator('#characters-find-count');
  // The field never shares «Знайти…» with the model search button of this page.
  await page.locator('[data-ui-locale="en"]').click();
  await expect(find).toHaveAttribute('placeholder','Filter by name');
  await expect(find).toHaveAttribute('aria-label','Filter by name');
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(find).toHaveAttribute('placeholder','Фільтр за іменем');
  await expect(find).toHaveAttribute('aria-label','Фільтр за іменем');
  await expect(groups).toHaveCount(3);
  // Typing filters by the other name and never moves the cursor.
  await find.pressSequentially('джон');
  await expect(groups.filter({visible:true})).toHaveCount(1);
  await expect(count).toHaveText('Показано 1 з 3');
  await expect(find).toBeFocused();
  await find.press('Enter');
  await expect(groups.nth(2).locator('input').first()).toBeFocused();
  // A suggestion picks the exact name, not the first card containing it.
  await find.evaluate(el=>{el.value='Анна';el.dispatchEvent(new InputEvent('input',{inputType:'insertReplacementText',bubbles:true}))});
  await expect(groups.nth(1).locator('input').first()).toBeFocused();
  await expect(groups.filter({visible:true})).toHaveCount(2);
  // An edit under the filter is kept, and Save stores every card.
  await groups.nth(1).locator('input').first().fill('Анна К');
  // Removing the found name hides the card only after the cursor leaves it.
  await find.fill('джон');
  const host=groups.nth(2).locator('textarea');
  await host.fill("Інше ім'я: Петро");
  await expect(groups.nth(2)).toBeVisible();
  await find.click();
  await expect(groups.filter({visible:true})).toHaveCount(0);
  await expect(count).toHaveText('Немає персонажів за запитом');
  // A hidden card with an empty required field clears the filter on Save and on preview.
  await find.fill('');
  await groups.nth(0).locator('textarea').fill('');
  await find.fill('хаз');
  await expect(groups.nth(0)).toBeHidden();
  await page.locator('#characters-save').click();
  await expect(find).toHaveValue('');
  await expect(groups.nth(0)).toBeVisible();
  expect((await(await request.get(url)).json()).cards[1].name).toBe('Анна');
  let previews=0;page.on('request',req=>{if(req.url().endsWith('/characters/preview'))previews++});
  await find.fill('хаз');
  await expect(groups.nth(0)).toBeHidden();
  await expect(page.locator('#characters-preview')).toBeEnabled();
  await page.locator('#characters-preview').click();
  await expect(find).toHaveValue('');
  await expect(groups.nth(0)).toBeVisible();
  expect(await groups.nth(0).locator('textarea').evaluate(el=>el.matches(':invalid'))).toBeTruthy();
  expect(previews).toBe(0);
  await groups.nth(0).locator('textarea').fill('Сусідка');
  await find.fill('хаз');
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toHaveText('Відомості збережено');
  const saved=(await(await request.get(url)).json()).cards;
  expect(saved.map(card=>card.name)).toEqual(['Маріанна','Анна К','Хазяїн']);
  expect(saved[2].entries[0].text).toBe("Інше ім'я: Петро");
  // Adding a character clears the filter and focuses the new card.
  await find.fill('маріанна');
  await page.locator('#characters-add').click();
  await expect(find).toHaveValue('');
  await expect(groups).toHaveCount(4);
  await expect(groups.nth(3).locator('input').first()).toBeFocused();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
});

const detail=(text,availability='timeless')=>({id:null,text,origin:'author',sources:[],availability,available_from_scene_id:null});

test('inherited cards outside the plan are hidden until the author wants them',async({page,request},testInfo)=>{
  // CHARACTER-TIME-S05 (#714)
  const {second_id}=await(await request.post('/test-series-cards-outside')).json(),url=`/stories/${second_id}/characters`;
  await page.goto(url);
  await page.locator('[data-ui-locale="uk"]').click();
  const groups=page.locator('.character-editor fieldset'),visible=groups.filter({visible:true}),names=page.locator('.character-editor fieldset:not([hidden]) legend');
  const box=page.locator('#characters-outside'),find=page.locator('#characters-find');
  await expect(groups).toHaveCount(3);
  await expect(names).toHaveText(['Герой A']);
  await expect(page.locator('.characters-outside')).toHaveText('Показати персонажів попередніх книг поза планом (2)');
  await box.check();
  await expect(names).toHaveText(['Герой A','Марко немає в плані книги','Ніна немає в плані книги']);
  await box.uncheck();
  // The search looks through the hidden cards too, and an edited card stays after it.
  await find.fill('марко');
  await expect(names).toHaveText(['Марко немає в плані книги']);
  await groups.nth(1).locator('input').fill('Марко К');
  await find.fill('');
  await expect(names).toHaveText(['Герой A','Марко К немає в плані книги']);
  await expect(page.locator('.characters-outside')).toHaveText('Показати персонажів попередніх книг поза планом (1)');
  // Saving keeps every card; the saved copy without a detail of the author's own is hidden again.
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toHaveText('Відомості збережено');
  await expect(names).toHaveText(['Герой A']);
  const saved=(await(await request.get(`/api${url}`)).json()).cards;
  expect(saved.map(card=>card.name)).toEqual(['Герой A','Марко К','Ніна']);
  // An empty required field of a hidden card brings the card back on Save.
  await box.check();
  await groups.nth(2).getByRole('button',{name:'Додати відомість'}).click();
  await groups.nth(2).locator('textarea').fill('Лікарка');
  await box.uncheck();
  await expect(names).toHaveText(['Герой A','Ніна немає в плані книги']);
  await find.fill('герой');
  await groups.nth(2).locator('textarea').evaluate(el=>{el.value='';el.dispatchEvent(new Event('input',{bubbles:true}))});
  await expect(names).toHaveText(['Герой A']);
  await page.locator('#characters-save').click();
  await expect(find).toHaveValue('');
  await expect(names).toHaveText(['Герой A','Ніна немає в плані книги']);
  // The choice is not remembered.
  await box.check();
  page.once('dialog',dialog=>dialog.accept());
  await page.reload();
  await expect(names).toHaveText(['Герой A']);
  await expect(box).not.toBeChecked();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  await page.screenshot({path:testInfo.outputPath('outside.png'),fullPage:true});
});

test('inherited fields are rows and the blocks share both edges',async({page,request},testInfo)=>{
  const {second_id}=await(await request.post('/test-series-cards-outside')).json();
  await page.goto(`/stories/${second_id}/characters`);
  await page.locator('[data-ui-locale="uk"]').click();
  const card=page.locator('.character-editor fieldset').first(),rows=card.locator('.character-inherited');
  await expect(card.locator('.character-layer')).toHaveText('З книги 1, станом на її початок');
  await expect(card.locator('.character-layer-hint')).toHaveText('Щоб замінити поле, натисніть «Замінити» або допишіть нижче свою відомість із тією самою назвою.');
  await expect(card.locator('.character-label')).toHaveText(['Вік','Характер']);
  await expect(card.locator('.character-value')).toHaveText(['30',/^спокійний,\s+але впертий$/,'Живе біля моря.']);
  await expect(rows.nth(2).getByRole('button')).toHaveCount(0);
  const edges=await page.evaluate(()=>['.characters-tools','#characters-editor fieldset'].map(selector=>{const box=document.querySelector(selector).getBoundingClientRect();return [box.left,box.right]}));
  expect(edges[0]).toEqual(edges[1]);
  const middles=await page.evaluate(()=>['#characters-save','#characters-add','#characters-find'].map(selector=>document.querySelector(selector).getBoundingClientRect().height));
  expect(middles).toEqual([42,42,42]);
  await card.screenshot({path:testInfo.outputPath('rows.png')});
});

test('the warning stays while editing and only namesakes show an identifier',async({page,request})=>{
  const story=await(await request.post('/api/stories',{data:{title:'Банер'}})).json(),url=`/api/stories/${story.id}/characters`;
  const cards=[{id:null,name:'Анна',entries:[detail('Опис')]},{id:null,name:'Борис',entries:[detail('Опис')]},{id:null,name:'анна.',entries:[detail('Перший абзац.')]}];
  const loaded=await(await request.get(url)).json();
  const stored=await(await request.put(url,{data:{expected_revision:loaded.revision,cards}})).json();
  await page.goto(`/stories/${story.id}/characters`);
  await page.locator('[data-ui-locale="uk"]').click();
  const warning=page.locator('#characters-warning'),groups=page.locator('.character-editor fieldset'),find=page.locator('#characters-find');
  await expect(warning.locator('p').first()).toHaveText('Ім’я «Анна» мають кілька карток: Анна, анна.; у плані воно не розпізнається.');
  await expect(warning.locator('p')).toHaveCount(1);
  // Only namesakes show the ID a plan can use.
  await expect(groups.locator('.character-id:visible')).toHaveText([stored.cards[0].id,stored.cards[2].id].map(id=>`Ідентифікатор для складу сцен: ${id}`));
  await groups.nth(2).locator('input').fill('Ганна');
  await expect(groups.locator('.character-id:visible')).toHaveCount(0);
  await expect(page.locator('#characters-status')).toHaveText('Незбережені відомості');
  await expect(warning.locator('p')).toHaveCount(1);
  // Splitting is offered only when there is something to split.
  const split=groups.nth(2).getByRole('button',{name:'Розділити за абзацами'});
  await expect(split).toHaveCount(0);
  await groups.nth(2).locator('textarea').fill('Перший абзац.\n\nДругий абзац.');
  await expect(split).toHaveCount(1);
  await find.fill('ганна');
  await expect(groups.nth(1)).toBeHidden();
  await expect(warning.locator('p')).toHaveCount(1);
});
