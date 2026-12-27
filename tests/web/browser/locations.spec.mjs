import {test,expect} from '../../../frontend/browser-test.mjs';

// MEMORY-LOCATIONS-S07, S12 in the browser: the «Locations» page lists cards, merges a look-alike, splits it back and
// adds, edits and deletes setting entries (LOCATION-ENTRIES); the workspace links to it and back, and a location change
// does not make the next memory-kind change a conflict once the author is back.
test.use({locale:'uk-UA'});

async function openPanel(page,request){
  const fixture=await(await request.post('/test-locations')).json();
  await page.goto(`/stories/${fixture.story_id}/locations?scene=${fixture.scene_id}&material=memory`);
  const panel=page.locator('#locations-page #story-locations');
  await expect(panel.locator('.location-node')).toHaveCount(4);
  return {fixture,panel};
}

// The card of a place; the page shows one, opened from the tree.
const row=(panel,path)=>panel.locator(`.location-row[data-path="${path}"]`);
const node=(panel,path)=>panel.locator(`.location-node[data-path="${path}"]`);
async function open(panel,path){await node(panel,path).click();await expect(row(panel,path)).toBeVisible();return row(panel,path)}
// LOCATION-ENTRIES: the «Add an entry» form of a card (open it first) and an entry added by another tab, which moves the
// story revision.
const addForm=card=>card.locator('details.location-entry-add form');
async function typeEntry(card,text,aspect='general'){
  await card.locator('details.location-entry-add summary').click();
  await addForm(card).getByLabel('Аспект').selectOption(aspect);
  await addForm(card).getByLabel('Текст відомості').fill(text);
}
async function addElsewhere(request,storyId,path,text,aspect='general'){
  const data=await(await request.get(`/api/stories/${storyId}/locations`)).json();
  const card=data.locations.find(item=>item.path===path);
  const response=await request.post(`/api/stories/${storyId}/locations/${card.id}/entries`,
    {data:{aspect,text,availability:'timeless',expected_revision:data.story_revision}});
  expect(response.status()).toBe(200);
}

test('the panel lists cards and merges a suggested look-alike, then splits it back',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  await expect(await open(panel,'Квартира Джорджа / вітальня')).toContainText('Сцени: 1. Ранок');
  await page.getByRole('button',{name:'Можливі дублікати (1)'}).click();
  const pairs=page.locator('#locations-duplicates'),hint=pairs.locator('.location-suggestion');
  await expect(hint).toHaveCount(1);
  await expect(hint.locator('h3')).toHaveText('Схожі назви');
  await expect(hint.locator('.location-side b')).toHaveText(['Квартира Джорджа','Квартира Джоржа']);
  await expect(hint.getByLabel('Лишити назву').locator('option:checked')).toHaveText('Квартира Джорджа');
  await hint.getByRole('button',{name:'Злити'}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Злити «Квартира Джоржа» у «Квартира Джорджа»?');
  await expect(dialog).toContainText('текст планів не зміниться');
  await dialog.getByRole('button',{name:'Злити'}).click();
  await expect(pairs.locator('#locations-duplicates-status')).toHaveText('Локації злито.');
  await expect(pairs.locator('#locations-duplicates-list')).toHaveText('Дублікатів не лишилося.');
  await expect(pairs.getByRole('button',{name:'Закрити'})).toBeFocused();
  await pairs.getByRole('button',{name:'Закрити'}).click();
  await expect(page.locator('#locations-duplicates-open')).toBeDisabled();
  // The target of the merge is open; the merged card is named on it and has no place of its own in the tree.
  const target=row(panel,'Квартира Джорджа');
  await expect(target).toContainText('Сцени: 2. Вечір');
  await expect(target.locator('.location-merged')).toContainText('Сюди злито «Квартира Джоржа»');
  await expect(node(panel,'Квартира Джоржа')).toHaveCount(0);
  await target.getByRole('button',{name:'Розділити: Квартира Джоржа'}).click();
  await expect(page.locator('#notice')).toContainText('Злиття скасовано.');
  await expect(target.locator('.location-merged')).toHaveCount(0);
  await expect(node(panel,'Квартира Джоржа')).toBeVisible();
});

test('an entry is added and a revision conflict keeps the typed text',async({page,request})=>{
  const {fixture,panel}=await openPanel(page,request);
  const yard=await open(panel,'двір');
  await expect(yard.locator('.location-entries')).toContainText('Відомостей ще немає.');
  await typeEntry(yard,'Лавка під липою.','furniture');
  // Another tab changes the story first.
  await addElsewhere(request,fixture.story_id,'Квартира Джорджа / вітальня','Інша вкладка.');
  await addForm(yard).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Твір уже змінено');
  await expect(addForm(row(panel,'двір')).getByLabel('Текст відомості')).toHaveValue('Лавка під липою.');
  await expect(addForm(row(panel,'двір')).getByLabel('Аспект')).toHaveValue('furniture');
  await addForm(row(panel,'двір')).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Відомість додано.');
  const group=row(panel,'двір').locator('.location-entry-group[data-aspect="furniture"]');
  await expect(group.locator('h3')).toHaveText('меблі');
  await expect(group.locator('.location-entry-text')).toHaveText(['Лавка під липою.']);
  await expect(group.locator('.location-entry-since')).toHaveText(['діє з початку книги']);
  await expect(row(panel,'двір').locator('details.location-entry-add')).toHaveJSProperty('open',false);
  await expect((await open(panel,'Квартира Джорджа / вітальня')).locator('.location-entry-text')).toHaveText(['Інша вкладка.']);
});

test.describe('in English',()=>{
  test.use({locale:'en-US'});
  test('a refused entry shows the catalog text in the page language and keeps the typed text',async({page,request})=>{
    const {panel}=await openPanel(page,request);
    const yard=await open(panel,'двір');
    await yard.locator('details.location-entry-add summary').click();
    await addForm(yard).getByLabel('Entry text').fill('A bench under the lime tree.');
    await addForm(yard).getByLabel('Availability').selectOption('from_scene');
    // No scene picked: the server refuses with its Ukrainian catalog text, the page shows the English one.
    await addForm(yard).getByRole('button',{name:'Add',exact:true}).click();
    await expect(page.locator('#notice')).toContainText('The scene is not available');
    await expect(addForm(row(panel,'двір')).getByLabel('Entry text')).toHaveValue('A bench under the lime tree.');
    await expect(row(panel,'двір').locator('.location-entries')).toContainText('No entries yet.');
  });
});

const pickKind=page=>async value=>{
  const kind=page.locator('button.memory-kind').first();
  await kind.click();await page.locator(`.memory-kind-menu:not([hidden]) [role=menuitemradio][data-kind="${value}"]`).click();
};
const noSideScroll=page=>page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth);

test('the header and the memory tab open the page, which returns to the same scene and material',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  const position=`scene=${fixture.scene_id}&material=memory`;
  await page.goto(`/stories/${fixture.story_id}?${position}`);
  await expect(page.locator('#memory-view #story-locations')).toHaveCount(0);
  const line=page.locator('#memory-view > .memory-locations-link');
  await expect(line).toContainText('Локації твору →');
  await expect(page.locator('#memory-view > :last-child')).toHaveClass(/memory-locations-link/);
  await expect(line.locator('a')).toHaveAttribute('href',`/stories/${fixture.story_id}/locations?${position}`);
  expect(await noSideScroll(page)).toBe(true);
  await page.locator('#workspace-locations').click();
  await expect(page).toHaveURL(url=>url.pathname===`/stories/${fixture.story_id}/locations`&&url.search==='?'+position);
  await expect(page.locator('#locations-page h1')).toHaveText('Локації');
  await expect(page.locator('#locations-page .location-node')).toHaveCount(4);
  expect(await noSideScroll(page)).toBe(true);
  await page.locator('#locations-return').click();
  await expect(page).toHaveURL(url=>url.pathname===`/stories/${fixture.story_id}`&&url.search==='?'+position);
  await expect(page.locator('button.memory-kind').first()).toBeVisible();
});

test('a story without locations explains where cards come from',async({page,request})=>{
  const story=await(await request.post('/api/stories',{data:{title:'Порожньо'}})).json();
  await page.goto(`/stories/${story.id}/locations`);
  const section=page.locator('#locations-page #story-locations');
  await expect(section).toContainText('Картки з’являються з рядка «Локація:» у плані сцени');
  await expect(section.getByRole('link',{name:'Персонажі'})).toHaveAttribute('href',`/stories/${story.id}/characters`);
  await expect(page.locator('#locations-return')).toHaveAttribute('href',`/stories/${story.id}`);
});

test('leaving with a typed entry asks first',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Ще не збережено.');
  let asked=null;
  page.once('dialog',dialog=>{asked=dialog.type();void dialog.dismiss();});
  await page.locator('#locations-return').click();
  await expect.poll(()=>asked).toBe('beforeunload');
  await expect(page.locator('#locations-page')).toBeVisible();
  await expect(addForm(row(panel,'двір')).getByLabel('Текст відомості')).toHaveValue('Ще не збережено.');
});

test('a draft of a card merged away does not keep the page asking',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Не встиг зберегти.');
  await yard.getByRole('button',{name:'Злити з іншим місцем…'}).click();
  await yard.locator('.location-merge select').selectOption({label:'Квартира Джорджа'});
  await yard.getByRole('button',{name:'Злити',exact:true}).click();
  await page.locator('.app-dialog').getByRole('button',{name:'Злити'}).click();
  await expect(page.locator('#notice')).toContainText('Локації злито.');
  let asked=null;
  page.once('dialog',dialog=>{asked=dialog.type();void dialog.dismiss();});
  await page.locator('#locations-return').click();
  await expect(page.locator('#workspace')).toBeVisible();
  expect(asked).toBeNull();
});

test('the page restored from the browser cache reloads the list before the next change',async({page,request})=>{
  const {fixture,panel}=await openPanel(page,request);
  // The workspace (or another tab) moved the story revision while this page waited in the cache.
  await addElsewhere(request,fixture.story_id,'Квартира Джорджа / вітальня','Змінено деінде.');
  const reloaded=page.waitForResponse(response=>new URL(response.url()).pathname===`/api/stories/${fixture.story_id}/locations`);
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  await reloaded;
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Після повернення.');
  await addForm(yard).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Відомість додано.');
});

test('a location change does not turn the next memory-kind change into a conflict after the return',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  const pick=pickKind(page);
  await expect(page.locator('button.memory-kind').first()).toBeVisible();
  await page.locator('#workspace-locations').click();
  const panel=page.locator('#locations-page #story-locations');
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Тісний двір.');
  await addForm(yard).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Відомість додано.');
  // A merge: the memory row names the target after the return.
  const room=await open(panel,'Квартира Джорджа / вітальня');
  await room.getByRole('button',{name:'Злити з іншим місцем…'}).click();
  await room.locator('select').selectOption({label:'двір'});
  await room.getByRole('button',{name:'Злити',exact:true}).click();
  await page.locator('.app-dialog').getByRole('button',{name:'Злити'}).click();
  await expect(page.locator('#notice')).toContainText('Локації злито.');
  await page.locator('#locations-return').click();
  await expect(page.locator('.memory-locations').first()).toContainText('Локації: двір');
  await pick('atmosphere');
  await expect(page.locator('#notice')).toContainText('Тип запису збережено');
});

test('a workspace restored from the page cache notices a story change made elsewhere',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=memory`);
  const pick=pickKind(page);
  await expect(page.locator('button.memory-kind').first()).toBeVisible();
  // The locations page (another tab, or the page left before «Back») changes the story.
  await addElsewhere(request,fixture.story_id,'двір','Двір змінено деінде.');
  const reloaded=page.waitForResponse(response=>new URL(response.url()).pathname===`/api/stories/${fixture.story_id}`);
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  await reloaded;
  await pick('core');
  await expect(page.locator('#notice')).toContainText('Тип запису збережено');
});

test('a story change noticed on return leaves unsaved scene text alone',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=plan`);
  const editor=page.locator('#editor');
  await expect(editor).toBeVisible();
  await editor.focus();await page.keyboard.press('Control+End');await page.keyboard.type(' Незбережена правка плану.');
  await expect(page.locator('#save-text')).toBeEnabled();
  await addElsewhere(request,fixture.story_id,'двір','Змінено деінде.');
  const reloaded=page.waitForResponse(response=>new URL(response.url()).pathname===`/api/stories/${fixture.story_id}`);
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  await reloaded;
  await page.waitForTimeout(300);
  await expect(editor).toHaveValue(/Незбережена правка плану\.$/);
  await expect(page.locator('#save-text')).toBeEnabled();
});

test('a slow reload after a return does not undo a save made meanwhile',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  // The restoration GET reads the list before the save, but its answer arrives after it.
  let release;const held=new Promise(resolve=>{release=resolve});
  let holding=true;
  await page.route(url=>url.pathname.endsWith('/locations'),async route=>{
    if(!holding||route.request().method()!=='GET')return route.continue();
    holding=false;const response=await route.fetch();await held;await route.fulfill({response});
  });
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Збережено під час перечитування.','layout');
  await addForm(yard).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Відомість додано.');
  release();
  await page.waitForTimeout(500);
  await expect(row(panel,'двір').locator('.location-entry-text')).toHaveText(['Збережено під час перечитування.']);
  await typeEntry(row(panel,'двір'),'Друга правка.');
  await addForm(row(panel,'двір')).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Відомість додано.');
  await expect(row(panel,'двір').locator('.location-entry-text')).toHaveText(['Збережено під час перечитування.','Друга правка.']);
});

test('a draft of a card merged elsewhere is dropped when the refused save reloads the list',async({page,request})=>{
  const {fixture,panel}=await openPanel(page,request);
  const yard=await open(panel,'двір');
  await typeEntry(yard,'Набрано до злиття.');
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const card=path=>data.locations.find(item=>item.path===path);
  expect((await request.post(`/api/stories/${fixture.story_id}/locations/${card('двір').id}/merge`,
    {data:{into:card('Квартира Джорджа').id,expected_revision:data.story_revision}})).ok()).toBeTruthy();
  await addForm(yard).getByRole('button',{name:'Додати',exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Твір уже змінено');
  await expect(row(panel,'Квартира Джорджа').locator('.location-merged')).toContainText('Сюди злито «двір»');
  let asked=null;
  page.once('dialog',dialog=>{asked=dialog.type();void dialog.dismiss();});
  await page.locator('#locations-return').click();
  await expect(page.locator('#workspace')).toBeVisible();
  expect(asked).toBeNull();
});

test('a place a prose search gave a scene is removed from it; a plan place has no such button',async({page,request})=>{
  // MEMORY-LOCATIONS-S08: «двір» is named by the plan of «Вечір» and was given to «Ніч» by a search.
  const fixture=await(await request.post('/test-locations?model=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  const yard=await open(panel,'двір');
  await expect(yard).toContainText('Сцени: 2. Вечір, 3. Ніч');
  await expect(panel.getByRole('button',{name:/^Прибрати з/})).toHaveCount(1);
  await yard.getByRole('button',{name:'Прибрати з «3. Ніч»'}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Прибрати «двір» зі сцени «3. Ніч»?');
  await dialog.getByRole('button',{name:'Прибрати'}).click();
  await expect(page.locator('#notice')).toContainText('Місце прибрано зі сцени.');
  await expect(row(panel,'двір')).toContainText('Сцени: 2. Вечір');
  await expect(row(panel,'двір')).not.toContainText('Ніч');
  await expect(panel.getByRole('button',{name:/^Прибрати з/})).toHaveCount(0);
});

test('a name the parse cut is glued into one card and unglued back',async({page,request})=>{
  // MEMORY-LOCATIONS-S11: «Кава» names «Бар, в якому пахне кавою»; the comma cut it into «Бар» and «в якому пахне кавою».
  const fixture=await(await request.post('/test-locations?glue=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  await expect(await open(panel,'Бар')).toContainText('Сцени: 3. Кава');
  await row(panel,'Бар').getByRole('button',{name:'Склеїти з…'}).click();
  const select=row(panel,'Бар').getByRole('combobox',{name:'Яку назву склеїти з «Бар»'});
  await expect(select.locator('option')).toHaveText(['Бар, в якому пахне кавою']);
  await row(panel,'Бар').getByRole('button',{name:'Склеїти',exact:true}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Склеїти «Бар, в якому пахне кавою» в одну назву? Сцен: 1. План не зміниться');
  await dialog.getByRole('button',{name:'Склеїти'}).click();
  await expect(page.locator('#notice')).toContainText('Назву склеєно.');
  await expect(await open(panel,'Бар, в якому пахне кавою')).toContainText('Сцени: 3. Кава');
  await expect(await open(panel,'Бар')).toContainText('Жодна сцена не називає це місце прямо');
  const glued=panel.locator('.location-glues');
  await expect(glued).toContainText('Склеєні назви');
  await expect(glued).toContainText('Бар, в якому пахне кавою');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
  await glued.getByRole('button',{name:'Розклеїти'}).click();
  await expect(dialog).toContainText('Ваші злиття лишаться');
  await dialog.getByRole('button',{name:'Розклеїти'}).click();
  await expect(page.locator('#notice')).toContainText('Назву розклеєно.');
  await expect(row(panel,'Бар')).toContainText('Сцени: 3. Кава');
  await expect(panel.locator('.location-glues')).toHaveCount(0);
});

// LOCATION-ENTRIES: entries of a card by aspect, conflicts, edit and delete (fixture ?entries=true).
test('an entry is edited and deleted; contradictions and markup are shown as text',async({page,request})=>{
  const fixture=await(await request.post('/test-locations?entries=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  const room=()=>row(panel,'Квартира Джорджа / вітальня');
  await open(panel,'Квартира Джорджа / вітальня');
  const floor=()=>room().locator('.location-entry-group[data-aspect="floor"]');
  await expect(room().locator('.location-entry-group h3')).toHaveText(['покриття','загальне']);
  // The contradictions stand inside their aspect; an entry in one is not listed again below.
  await expectClashes(room(),[['лінолеум',LINOLEUM,WAITS],['кахель','імпорт',WAITS]]);
  await expect(floor().locator('.location-entry')).toHaveCount(0);
  await clash(room(),'lc_floor').getByRole('button',{name:'Обрати: плитка'}).click();
  await expect(page.locator('#notice')).toContainText('Вибір записано.');
  await clash(room(),'lc_file').getByRole('button',{name:'Обрати: плитка'}).click();
  await expectFloor(room(),[['плитка','вписали ви','діє з початку книги'],['кахель','імпорт','не діє: обрано іншу'],['лінолеум',LINOLEUM,'не діє: обрано іншу']],[false,true,true]);
  const tile=()=>floor().locator('.location-entry').first();
  await expect(tile().locator('button')).toHaveText(['Змінити вибір','Змінити вибір','Змінити','Видалити']);
  // Each entry's buttons name the entry they act on.
  await expect(tile().locator('button').nth(0)).toHaveAttribute('aria-label','Змінити вибір: плитка / лінолеум');
  await expect(tile().locator('button').nth(2)).toHaveAttribute('aria-label','Змінити: плитка');
  await expect(tile().locator('button').nth(3)).toHaveAttribute('aria-label','Видалити: плитка');
  // The text of an entry is text, never markup.
  await expect(room().locator('.location-entry-group[data-aspect="general"] .location-entry-text')).toHaveText(['Напис <img> на дверях']);
  await expect(room().locator('.location-entries img')).toHaveCount(0);
  // Edit: new text, available from scene 2.
  await floor().getByRole('button',{name:'Змінити: плитка'}).click();
  const form=floor().locator('form');
  await expect(form.getByLabel('Сцена')).toBeHidden();
  await form.getByLabel('Текст відомості').fill('дубовий паркет');
  await form.getByLabel('Доступність').selectOption('from_scene');
  await form.getByLabel('Сцена').selectOption({label:'2. Вечір'});
  await form.getByRole('button',{name:'Зберегти'}).click();
  await expect(page.locator('#notice')).toContainText('Відомість збережено.');
  // The choice holds the corrected text, from the start of what it was chosen against.
  await expect(tile().locator('.location-entry-text')).toHaveText('дубовий паркет');
  await expect(tile().locator('.location-entry-since')).toHaveText('діє з початку книги');
  // Delete: confirmed first; what the entry was chosen against is in force again.
  await floor().getByRole('button',{name:'Видалити: кахель'}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Видалити відомість «кахель»?');
  await dialog.getByRole('button',{name:'Видалити'}).click();
  await expect(page.locator('#notice')).toContainText('Відомість видалено.');
  await floor().getByRole('button',{name:'Видалити: дубовий паркет'}).click();
  await dialog.getByRole('button',{name:'Видалити'}).click();
  await expectFloor(room(),[['лінолеум',LINOLEUM,'діє від сцени 1. Ранок']],[false]);
});

// Each contradiction of the floor: its second text, where that came from and whether it applies.
const LINOLEUM=/^проза, «Пристань», сцена 1\. Ранок, .+ · на лінолеумі$/,WAITS='чекає на ваше рішення';
async function expectClashes(room,rows){
  const items=room.locator('.location-clash'),second=items.locator('.location-clash-side:nth-of-type(2)');
  await expect(items.locator('h4')).toHaveText(rows.map(()=>'Суперечність'));
  await expect(second.locator('b')).toHaveText(rows.map(item=>item[0]));
  await expect(second.locator('.location-sources')).toHaveText(rows.map(item=>item[1]));
  await expect(second.locator('.location-side-note')).toHaveText(rows.map(item=>item[2]));
}
// The floor entries: the text, where it came from and where it applies from. Entries with one start stand in the order of
// their random ids, so each is found by its text; `out` says which rows, top to bottom, a decision took out.
async function expectFloor(room,rows,out){
  const items=room.locator('.location-entry-group[data-aspect="floor"] .location-entry');
  await expect(items).toHaveCount(rows.length);
  for(const [text,source,since] of rows){
    const item=items.filter({has:room.page().getByText(text,{exact:true})});
    await expect(item.locator('.location-sources')).toHaveText(source);
    await expect(item.locator('.location-entry-since > span:first-child')).toHaveText(since);
  }
  expect(await items.evaluateAll(nodes=>nodes.map(node=>node.classList.contains('is-unused')))).toEqual(out);
}
const clash=(card,id)=>card.locator(`.location-clash[data-clash="${id}"]`);
async function openConflicts(page,request){
  const fixture=await(await request.post('/test-locations?entries=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  await expect(panel.locator('.location-node')).toHaveCount(4);
  return {fixture,panel,room:await open(panel,'Квартира Джорджа / вітальня')};
}

test('a contradiction has its buttons named after it, a link to its scene and no scene button for a file',async({page,request})=>{
  const {fixture,room}=await openConflicts(page,request);
  const memory=clash(room,'lc_floor'),file=clash(room,'lc_file');
  await expect(memory.locator('button')).toHaveText(['Обрати','Обрати','Злити відомості','Змінилося від сцени 1']);
  await expect(memory.locator('button').nth(0)).toHaveAttribute('aria-label','Обрати: плитка');
  await expect(memory.locator('button').nth(1)).toHaveAttribute('aria-label','Обрати: лінолеум');
  await expect(memory.locator('button').nth(2)).toHaveAttribute('aria-label','Злити відомості: покриття — плитка / лінолеум');
  await expect(memory.locator('button').nth(3)).toHaveAttribute('aria-label','Змінилося від сцени 1: покриття — плитка / лінолеум');
  await expect(memory.locator('a')).toHaveText('1. Ранок');
  await expect(memory.locator('a')).toHaveAttribute('href',new RegExp(`^/stories/${fixture.story_id}\\?scene=[^&]+&material=prose$`));
  await expect(file.locator('button')).toHaveText(['Обрати','Обрати','Злити відомості']);
  await expect(file.locator('a')).toHaveCount(0);
});

test('a contradiction whose scene is gone names it in words and has no link and no scene button',async({page,request})=>{
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    // As the server gives a conflict whose scene is gone: no title, not waiting and no «from the scene» among its actions.
    for(const card of answer.locations)for(const item of card.conflicts)if(item.id==='lc_floor')Object.assign(item,{scene_title:null,sources:[],waiting_scene_ids:[],actions:['keep','replace','both']});
    await route.fulfill({json:answer});
  });
  const {room}=await openConflicts(page,request);
  const gone=clash(room,'lc_floor');
  await expect(gone.locator('b')).toHaveText(['плитка','лінолеум']);
  await expect(gone.locator('.location-sources').nth(1)).toHaveText('проза, сцену видалено · на лінолеумі');
  await expect(gone.locator('a')).toHaveCount(0);
  await expect(gone.locator('button')).toHaveText(['Обрати','Обрати','Злити відомості']);
});

test('a choice takes the other text out, and «Change the choice» asks again',async({page,request})=>{
  const {panel,room}=await openConflicts(page,request);
  await expect(panel.locator('.location-node[aria-current]')).toContainText('Рішення: 2');
  await clash(room,'lc_floor').getByRole('button',{name:'Обрати: лінолеум'}).click();
  await expect(page.locator('#notice')).toContainText('Вибір записано.');
  // The conflict of the file now stands against the linoleum: it is what the place has.
  await expect(clash(room,'lc_file').locator('b')).toHaveText(['лінолеум','кахель']);
  // A text in a block still carries the choice it won, so a wrong press is taken back at once.
  await expect(clash(room,'lc_file').getByRole('button',{name:'Змінити вибір: лінолеум / плитка'})).toHaveCount(1);
  await expect(panel.locator('.location-node[aria-current]')).toContainText('Рішення: 1');
  await clash(room,'lc_file').getByRole('button',{name:'Обрати: лінолеум'}).click();
  await expectFloor(room,[['лінолеум',LINOLEUM,'діє з початку книги'],['кахель','імпорт','не діє: обрано іншу'],['плитка','вписали ви','не діє: обрано іншу']],[false,true,true]);
  await room.getByRole('button',{name:'Змінити вибір: лінолеум / плитка'}).click();
  await expect(page.locator('#notice')).toContainText('Суперечність знову чекає на рішення.');
  const again=room.locator('.location-clash');
  await expect(again.locator('b')).toHaveText(['плитка','лінолеум']);
  await expect(again.locator('button').first()).toBeFocused();
  // Chosen over the text of the file too, the linoleum still holds from the beginning: no scene of a change to name.
  // The linoleum also carries the choice over the file's text.
  await expect(again.locator('button')).toHaveText(['Обрати','Змінити вибір','Обрати','Злити відомості']);
});

test('«changed from the scene» keeps both texts, each for its scenes',async({page,request})=>{
  const {room}=await openConflicts(page,request);
  await clash(room,'lc_file').getByRole('button',{name:'Обрати: плитка'}).click();
  await expect(clash(room,'lc_file')).toHaveCount(0);
  await clash(room,'lc_floor').getByRole('button',{name:/^Змінилося від сцени 1/}).click();
  await expect(page.locator('#notice')).toContainText('Записано, від якої сцени змінилося.');
  await expectFloor(room,[['плитка','вписали ви','не діє: новіша каже інше від першої сцени'],['лінолеум',LINOLEUM,'діє від сцени 1. Ранок'],
    ['кахель','імпорт','не діє: обрано іншу']],[false,false,true]);
});

test('a contradiction decided in another tab shows the catalog text and reloads the page',async({page,request})=>{
  const {fixture,room}=await openConflicts(page,request);
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const card=data.locations.find(item=>item.path==='Квартира Джорджа / вітальня');
  const settled=await request.post(`/api/stories/${fixture.story_id}/locations/${card.id}/conflicts/lc_floor/resolve`,
    {data:{action:'keep',expected_revision:data.story_revision}});
  expect(settled.status()).toBe(200);
  await clash(room,'lc_floor').getByRole('button',{name:'Обрати: лінолеум'}).click();
  await expect(page.locator('#notice')).toContainText('Твір уже змінено');
  await expectClashes(room,[['кахель','імпорт',WAITS]]);
  await expectFloor(room,[['лінолеум',LINOLEUM,'не діє: обрано іншу']],[true]);
});

test('«merge the entries» offers the two texts, keeps the typed one through a refusal and leaves one in force',async({page,request})=>{
  const {fixture,room}=await openConflicts(page,request);
  const item=clash(room,'lc_floor'),field=item.getByRole('textbox',{name:'Текст з обох — покриття'});
  const save=item.getByRole('button',{name:'Зберегти'}),merge=item.getByRole('button',{name:/^Злити відомості/});
  await merge.click();
  await expect(field).toHaveValue('плитка; лінолеум');
  await expect(field).toBeFocused();
  await field.fill('  ');
  await expect(save).toBeDisabled();
  await field.fill('а'.repeat(301));
  await save.click();
  await expect(page.locator('#notice')).toContainText('Відомість задовга');
  await expect(field).toHaveValue('а'.repeat(301));
  await item.getByRole('button',{name:'Скасувати'}).click();
  await expect(item.locator('button')).toHaveText(['Обрати','Обрати','Злити відомості','Змінилося від сцени 1']);

  await merge.click();
  await field.fill('плитка біля дверей; далі лінолеум');
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const card=data.locations.find(one=>one.path==='Квартира Джорджа / вітальня');
  const other=await request.post(`/api/stories/${fixture.story_id}/locations/${card.id}/conflicts/lc_file/resolve`,
    {data:{action:'keep',expected_revision:data.story_revision}});
  expect(other.status()).toBe(200);
  await save.click();
  await expect(page.locator('#notice')).toContainText('Твір уже змінено');
  await expect(field).toHaveValue('плитка біля дверей; далі лінолеум');
  await save.click();
  await expect(page.locator('#notice')).toContainText('Спільну відомість записано.');
  await expect(item).toHaveCount(0);
  const rows=room.locator('.location-entry-group[data-aspect="floor"] .location-entry');
  await expect(rows.first().locator('.location-entry-text')).toHaveText('плитка біля дверей; далі лінолеум');
  await expect(rows.first().locator('.location-entry-since')).toHaveText('діє з початку книги');
  const out=room.locator('.location-entry.is-unused .location-entry-since > span:first-child');
  await expect(out.filter({hasText:'не діє: злито'})).toHaveCount(2);
  await expect(out.filter({hasText:'не діє: обрано іншу'})).toHaveCount(1);
  // Changing the choice shows the two texts again and the form starts from the joined one.
  await room.getByRole('button',{name:/^Змінити вибір: плитка біля дверей/}).click();
  await room.locator('.location-clash').getByRole('button',{name:/^Злити відомості/}).click();
  await expect(room.locator('.location-clash').getByRole('textbox')).toHaveValue('плитка біля дверей; далі лінолеум');
});

test('the author marks two entries that contradict and lets them be, with the keyboard',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json(),path='Квартира Джорджа / вітальня';
  await addElsewhere(request,fixture.story_id,path,'круглий стіл','furniture');
  await addElsewhere(request,fixture.story_id,path,'вузький стіл','furniture');
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const room=await open(page.locator('#locations-page #story-locations'),path);
  await room.getByRole('button',{name:'Суперечить іншій: круглий стіл'}).focus();
  await page.keyboard.press('Enter');
  const other=room.getByRole('combobox',{name:'Якій відомості суперечить «круглий стіл»'});
  await expect(other).toBeFocused();
  await expect(other.locator('option')).toHaveText(['вузький стіл']);
  await room.getByRole('button',{name:'Позначити'}).focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#notice')).toContainText('Суперечність позначено.');
  const block=room.locator('.location-entry-group[data-aspect="furniture"] .location-clash');
  await expect(block.locator('b')).toHaveCount(2);
  // Both hold from the beginning, so there is no scene of a change.
  await expect(block.locator('button')).toHaveText(['Обрати','Обрати','Злити відомості','Не суперечать']);
  await expect(page.locator('.location-node[aria-current]')).toContainText('Рішення: 1');
  await block.getByRole('button',{name:/^Не суперечать/}).focus();
  await page.keyboard.press('Enter');
  await expect(block).toHaveCount(0);
  await expect(room.getByRole('button',{name:/^Змінити вибір/})).toHaveCount(1);
  const wide=await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth);
  expect(wide).toBe(0);
});

test('an entry from a scene in the trash is marked and keeps no silent anchor',async({page,request})=>{
  const fixture=await(await request.post('/test-locations?entries=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  const yard=await open(panel,'двір');
  const bench=yard.locator('.location-entry[data-trashed="true"]');
  await expect(bench.locator('.location-entry-text')).toHaveText('лавка під липою');
  await expect(bench.locator('.location-entry-since')).toHaveText('сцена в кошику');
  await bench.getByRole('button',{name:'Змінити'}).click();
  const form=yard.locator('.location-entry-group[data-aspect="furniture"] form');
  // The trashed scene is not offered and nothing else is picked for the author.
  await expect(form.getByLabel('Сцена').locator('option')).toHaveText(['— оберіть сцену —','1. Ранок','2. Вечір']);
  await expect(form.getByLabel('Сцена')).toHaveValue('');
  await form.getByRole('button',{name:'Скасувати'}).click();
  await expect(yard.locator('.location-entry[data-trashed="true"] .location-entry-since')).toHaveText('сцена в кошику');
});

test('a migrated two-line entry is shown on one line and saved only after the author changes it',async({page,request})=>{
  const fixture=await(await request.post('/test-locations?entries=true')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  await open(panel,'двір');
  const general=()=>row(panel,'двір').locator('.location-entry-group[data-aspect="general"]');
  await general().getByRole('button',{name:'Змінити'}).click();
  const form=general().locator('form');
  await expect(form.getByLabel('Текст відомості')).toHaveValue('Тісний двір. Липа біля воріт.');
  // Untouched, the entry is never rewritten.
  await expect(form.getByRole('button',{name:'Зберегти'})).toBeDisabled();
  await form.getByLabel('Доступність').selectOption('from_scene');
  await form.getByLabel('Сцена').selectOption({label:'2. Вечір'});
  await expect(form.getByRole('button',{name:'Зберегти'})).toBeEnabled();
  await form.getByRole('button',{name:'Зберегти'}).click();
  await expect(page.locator('#notice')).toContainText('Відомість збережено.');
  await expect(general().locator('.location-entry-text')).toHaveText(['Тісний двір. Липа біля воріт.']);
  await expect(general().locator('.location-entry-since')).toHaveText(['діє від сцени 2. Вечір']);
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  expect(data.locations.find(card=>card.path==='двір').entries.filter(e=>e.aspect==='general').map(e=>e.text)).toEqual(['Тісний двір. Липа біля воріт.']);
});

test('a merge target names the single aspects its merged cards disagree on',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await addElsewhere(request,fixture.story_id,'Квартира Джорджа','плитка','floor');
  await addElsewhere(request,fixture.story_id,'Квартира Джоржа','лінолеум','floor');
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const card=path=>data.locations.find(item=>item.path===path);
  expect((await request.post(`/api/stories/${fixture.story_id}/locations/${card('Квартира Джоржа').id}/merge`,
    {data:{into:card('Квартира Джорджа').id,expected_revision:data.story_revision}})).status()).toBe(200);
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations');
  const home=row(panel,'Квартира Джорджа'),differ=home.locator('.location-disagreement');
  await expect(differ.locator('h3')).toHaveText('покриття: злиті картки кажуть різне');
  // The author's texts have no scene, so both start with the book and the target's own one goes to the writer.
  await expect(differ.locator('.location-writer')).toHaveText('Поки ви не вирішите, Белетрист отримує лише «плитка».');
  await expect(differ.locator('.location-side b')).toHaveText(['плитка','лінолеум']);
  await expect(differ.locator('.location-side-note')).toHaveText(['як спільний текст діятиме з початку книги',
    'зі злитої «Квартира Джоржа» · як спільний текст діятиме з початку книги']);
  await expect(node(panel,'Квартира Джорджа').locator('.location-node-need')).toHaveText('Рішення: 1');
  // The entries of the merged card stand among those of the target, say whose they are and are changed on their own card.
  await expect(home.locator('.location-entry-text')).toHaveText(['плитка','лінолеум']);
  await expect(home.locator('.location-entry-since')).toHaveText(['діє з початку книги','діє з початку книги · зі злитої «Квартира Джоржа»']);
  await home.getByRole('button',{name:'Змінити: лінолеум'}).click();
  await home.locator('.location-entry-group form').getByLabel('Текст відомості').fill('плитка');
  await home.locator('.location-entry-group form').getByRole('button',{name:'Зберегти'}).click();
  await expect(page.locator('#notice')).toContainText('Відомість збережено.');
  await expect(differ).toHaveCount(0);
  const saved=(await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json()).locations;
  expect(saved.map(item=>[item.path,item.entries.map(entry=>entry.text)]).filter(item=>item[1].length))
    .toEqual([['Квартира Джорджа',['плитка']],['Квартира Джоржа',['плитка']]]);
});

test('merged cards that disagree get one text: both joined by keyboard, then split back',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await addElsewhere(request,fixture.story_id,'Квартира Джорджа','плитка','floor');
  await addElsewhere(request,fixture.story_id,'Квартира Джоржа','лінолеум','floor');
  const data=await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json();
  const card=path=>data.locations.find(item=>item.path===path);
  await request.post(`/api/stories/${fixture.story_id}/locations/${card('Квартира Джоржа').id}/merge`,
    {data:{into:card('Квартира Джорджа').id,expected_revision:data.story_revision}});
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const panel=page.locator('#locations-page #story-locations'),home=row(panel,'Квартира Джорджа'),differ=home.locator('.location-disagreement');
  await expect(differ.locator('.actions button')).toHaveText(['Обидва правильні','Лишити перший','Лишити другий','Це різні місця, розділити']);
  await differ.getByRole('button',{name:'Обидва правильні: покриття'}).focus();
  await page.keyboard.press('Enter');
  const text=differ.getByLabel('Текст з обох — покриття');
  await expect(text).toBeFocused();
  await expect(text).toHaveValue('плитка; лінолеум');
  await expect(differ.locator('form .hint')).toHaveText('як спільний текст діятиме з початку книги');
  // The server names the limit; the typed text stays.
  await text.fill('я'.repeat(301));
  await expect(differ.locator('.location-too-long')).toHaveText('Зараз 301 знаків, а відомість має до 300.');
  await page.keyboard.press('Enter');
  await expect(page.locator('#notice')).toContainText('Відомість задовга');
  await expect(text).toHaveValue('я'.repeat(301));
  await expect(differ.getByRole('button',{name:'Зберегти'})).toBeEnabled();  // the list is read again after a refusal
  await text.fill('плитка біля плити, далі лінолеум');
  await page.keyboard.press('Enter');
  await expect(page.locator('#notice')).toContainText('Спільний текст записано.');
  await expect(differ).toHaveCount(0);
  await expect(home.locator('h2')).toBeFocused();
  await expect(home.locator('.location-entry-text')).toHaveText(['плитка біля плити, далі лінолеум','лінолеум']);
  await expect(home.locator('.location-entry.is-unused .location-entry-since')).toHaveText(
    ['діє з початку книги · зі злитої «Квартира Джоржа» · не використовується: діє спільний текст']);
  expect(await noSideScroll(page)).toBe(true);
  await home.getByRole('button',{name:'Розділити: Квартира Джоржа'}).click();
  await expect(home.locator('.location-entry-text')).toHaveText(['плитка']);
});

test('three merged cards offer to keep any one text',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json(),url=`/api/stories/${fixture.story_id}/locations`;
  for(const [path,text] of [['Квартира Джорджа','плитка'],['Квартира Джоржа','лінолеум'],['двір','дошки']])await addElsewhere(request,fixture.story_id,path,text,'floor');
  for(const path of ['Квартира Джоржа','двір']){
    const data=await(await request.get(url)).json(),id=name=>data.locations.find(item=>item.path===name).id;
    await request.post(`${url}/${id(path)}/merge`,{data:{into:id('Квартира Джорджа'),expected_revision:data.story_revision}});
  }
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const home=row(page.locator('#locations-page #story-locations'),'Квартира Джорджа'),differ=home.locator('.location-disagreement');
  await expect(differ.locator('.location-side b')).toHaveText(['плитка','лінолеум','дошки']);
  await expect(differ.locator('.actions button')).toHaveText(['Усі правильні']);
  await expect(differ).toContainText('Якщо якесь зі злитих місць насправді інше, розділіть його вгорі картки.');
  expect(await noSideScroll(page)).toBe(true);
  await differ.getByRole('button',{name:'Лишити: покриття — дошки'}).click();
  await expect(differ).toHaveCount(0);
  await expect(home.locator('.location-entry-text')).toHaveText(['дошки','лінолеум','дошки']);
});

test('a merge names the places inside that go along, and merges them',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  await page.route('**/api/stories/*/locations',async route=>{  // both flats have a living room
    const answer=await(await route.fetch()).json(),home=answer.locations.find(card=>card.path==='Квартира Джоржа');
    answer.locations.push({...home,id:'loc_other_room',path:'Квартира Джоржа / Вітальня',key:'квартира джоржа / вітальня',parent_id:home.id,scenes:[]});
    answer.suggestions[0].nested=['Вітальня'];
    await route.fulfill({json:answer});
  });
  const bodies=[];
  await page.route('**/locations/*/merge',route=>{bodies.push(route.request().postDataJSON());return route.fulfill({status:409,json:{detail:'Твір уже змінено'}})});
  await page.reload();
  await expect(panel.locator('.location-node')).toHaveCount(5);
  await page.locator('#locations-duplicates-open').click();
  const pair=page.locator('#locations-duplicates .location-suggestion');
  await expect(pair.locator('> .hint')).toHaveText(
    'Разом зіллються вкладені місця з однаковою назвою: Вітальня. Розділити їх можна потім лише на їхніх картках.');
  await pair.getByRole('button',{name:'Злити'}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText(/Разом зіллються вкладені місця з однаковою назвою: вітальня\./i);
  await dialog.getByRole('button',{name:'Злити'}).click();
  await expect.poll(()=>bodies.map(body=>body.nested)).toEqual([true]);
});

test('the address names the place; Back returns to the earlier one and to the scene after that',async({page,request})=>{
  const {fixture,panel}=await openPanel(page,request);
  const id=async path=>(await node(panel,path).getAttribute('data-id'));
  const yard=await id('двір'),room=await id('Квартира Джорджа / вітальня');
  await expect(node(panel,'Квартира Джорджа')).toHaveAttribute('aria-current','true');
  await open(panel,'двір');
  await open(panel,'Квартира Джорджа / вітальня');
  await expect(page).toHaveURL(url=>url.searchParams.get('place')===room&&url.searchParams.get('scene')===fixture.scene_id
    &&url.searchParams.get('material')==='memory');
  await expect(panel.locator('.location-node[aria-current]')).toHaveText(['вітальня']);
  await page.goBack();
  await expect(row(panel,'двір')).toBeVisible();
  await expect(page).toHaveURL(url=>url.searchParams.get('place')===yard);
  await page.goForward();
  await expect(row(panel,'Квартира Джорджа / вітальня')).toBeVisible();
  // The path above the name leads up; the heading of the opened place takes the focus.
  await row(panel,'Квартира Джорджа / вітальня').getByRole('button',{name:'Квартира Джорджа',exact:true}).click();
  await expect(row(panel,'Квартира Джорджа').locator('h2')).toBeFocused();
  await row(panel,'Квартира Джорджа').locator('.location-inside').getByRole('button',{name:'вітальня'}).click();
  await expect(row(panel,'Квартира Джорджа / вітальня')).toBeVisible();
  await page.reload();
  await expect(row(panel,'Квартира Джорджа / вітальня')).toBeVisible();
  await page.goto(`/stories/${fixture.story_id}/locations?place=loc_unknown`);
  await expect(row(panel,'Квартира Джорджа')).toBeVisible();
  expect(await noSideScroll(page)).toBe(true);
});

test('a typed entry stays while the author looks at another place, which the tree marks',async({page,request})=>{
  const {panel}=await openPanel(page,request);
  await typeEntry(await open(panel,'двір'),'Лавка під липою.');
  await expect(node(panel,'двір').locator('.location-node-unsaved')).toHaveText('не збережено');
  await open(panel,'Квартира Джорджа');
  await expect(panel.locator('.location-node-unsaved')).toHaveCount(1);
  const yard=await open(panel,'двір');
  await expect(addForm(yard).getByLabel('Текст відомості')).toHaveValue('Лавка під липою.');
  await addForm(yard).getByLabel('Текст відомості').fill('');
  await expect(panel.locator('.location-node-unsaved')).toHaveCount(0);
});

test('a place of an earlier book outside the plan is hidden until asked for, and a search finds it',async({page,request})=>{
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    // As the server marks an inherited place no scene of the book reaches.
    answer.locations.push({id:'loc_station',path:'Вокзал',parent_id:null,merged_into:null,target_path:null,scenes:[],nested_scenes:[],
      conflicts:[],disagreements:[],outside_plan:true,entries:[{id:'e_roof',aspect:'ceiling',text:'скляне склепіння',availability:'timeless',
        available_from_scene_id:null,origin:'imported',waiting_scene_ids:[],anchor_trashed:false,sources:[],given:[{kind:'book',title:'Перша книга',likely:false}]}]});
    await route.fulfill({json:answer});
  });
  const {panel}=await openPanel(page,request);
  const names=panel.locator('.location-node-name'),find=page.getByRole('searchbox',{name:'Знайти місце або відомість'});
  await expect(names).toHaveText(['Квартира Джорджа','вітальня','Квартира Джоржа','двір']);
  const more=page.getByRole('checkbox',{name:'Показати місця попередніх книг поза планом (1)'});
  await more.check();
  await expect(panel.locator('.locations-tree h2')).toHaveText(['Місця цієї книги','З попередніх книг, поза планом']);
  await expect(names).toHaveText(['Квартира Джорджа','вітальня','Квартира Джоржа','двір','Вокзал']);
  await more.uncheck();
  await find.fill('СКЛЯНЕ');
  await expect(names).toHaveText(['Вокзал']);
  await expect(find).toBeFocused();
  const station=await open(panel,'Вокзал');
  await expect(station.locator('.badge')).toHaveText('немає в плані книги');
  await expect(station.locator('.location-sources')).toHaveText('з книги «Перша книга»');
  // The open place stays in the tree once the search is cleared.
  await find.fill('');
  await expect(names).toHaveText(['Квартира Джорджа','вітальня','Квартира Джоржа','двір','Вокзал']);
  await find.fill('вітальня');
  await expect(names).toHaveText(['Квартира Джорджа','вітальня']);
  await expect(node(panel,'Квартира Джорджа')).toHaveClass(/is-context/);
  await find.fill('маяк');
  await expect(names).toHaveCount(0);
  await expect(panel.locator('.locations-tree')).toHaveText('Немає місць за цим запитом');
});

test('the filter leaves the places that wait for a decision',async({page,request})=>{
  const {panel}=await openConflicts(page,request);
  const only=page.locator('.locations-check').filter({hasText:'Лише ті, що чекають на рішення'});
  await expect(only).toHaveText('Лише ті, що чекають на рішення (1)');
  await only.getByRole('checkbox').check();
  await expect(panel.locator('.location-node-name')).toHaveText(['Квартира Джорджа','вітальня']);
  await expect(panel.locator('.location-node-need')).toHaveText(['Рішення: 2']);
});

test('a description no scene gets says so; the pair is called two places or merged with the other name kept',async({page,request})=>{
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    // As the server marks a described card without scenes next to its look-alike with scenes.
    for(const pair of answer.suggestions)pair.lost='a';
    await route.fulfill({json:answer});
  });
  const {panel}=await openPanel(page,request);
  const lost=(await open(panel,'Квартира Джорджа')).locator('.location-lost');
  await expect(lost.locator('h3')).toHaveText('Опис не доходить до сцен');
  await expect(lost.locator('button')).toHaveText(['Злити з «Квартира Джоржа»','Це різні місця']);
  await expect(node(panel,'Квартира Джорджа').locator('.location-node-need')).toHaveText('Рішення: 1');
  await page.locator('#locations-duplicates-open').click();
  const pair=page.locator('#locations-duplicates .location-suggestion');
  await expect(pair.locator('h3')).toHaveText('Опис одного місця не доходить до сцен іншого');
  const keep=pair.getByLabel('Лишити назву');
  await expect(keep.locator('option:checked')).toHaveText('Квартира Джоржа');
  await keep.selectOption({label:'Квартира Джорджа'});
  await pair.getByRole('button',{name:'Злити'}).click();
  const dialog=page.locator('.app-dialog');
  await expect(dialog).toContainText('Злити «Квартира Джоржа» у «Квартира Джорджа»?');
  await dialog.getByRole('button',{name:'Скасувати'}).click();
  await expect(keep.locator('option:checked')).toHaveText('Квартира Джорджа');
  await pair.getByRole('button',{name:'Це різні місця'}).click();
  await expect(page.locator('#locations-duplicates-status')).toHaveText('Більше не пропонуватимемо цю пару.');
  await page.locator('#locations-duplicates-close').click();
  await expect(lost).toHaveCount(0);
  await page.reload();
  await expect(page.locator('#locations-duplicates-open')).toHaveText('Можливі дублікати (0)');
});

test('the focus follows an entry through its form, the save and the deletion',async({page,request})=>{
  const {room}=await openConflicts(page,request);
  const part=room.locator('.location-entry-group[data-aspect="general"]'),edit=part.getByRole('button',{name:/^Змінити/});
  await edit.focus();await page.keyboard.press('Enter');
  await expect(part.getByLabel('Текст відомості')).toBeFocused();
  await part.getByLabel('Текст відомості').fill('дошки');
  await page.keyboard.press('Enter');
  await expect(page.locator('#notice')).toContainText('Відомість збережено.');
  await expect(edit).toBeFocused();
  await part.getByRole('button',{name:/^Видалити/}).click();
  await page.locator('.app-dialog').getByRole('button',{name:'Видалити'}).click();
  await expect(page.locator('#notice')).toContainText('Відомість видалено.');
  await expect(room.locator('h2')).toBeFocused();
});

test('a contradiction shows only the actions the server offers for it',async({page,request})=>{
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    for(const card of answer.locations)for(const item of card.conflicts)if(item.id==='lc_floor')item.actions=['keep'];
    await route.fulfill({json:answer});
  });
  const {room}=await openConflicts(page,request);
  // The scene still has a title and a link; the page does not offer what the server would refuse.
  await expect(clash(room,'lc_floor').locator('a')).toHaveText('1. Ранок');
  await expect(clash(room,'lc_floor').locator('button')).toHaveText(['Обрати']);
  await expect(clash(room,'lc_file').locator('button')).toHaveText(['Обрати','Обрати','Злити відомості']);
});

// LOCATION-ENTRIES (design §4.1, «Окрема дія»): the scenes waiting for their setting are written by a separate run.
// Scene 1 of the fixture has a place and prose and no stage key, so it waits.
const FINGERPRINT_A='a'.repeat(64),FINGERPRINT_B='b'.repeat(64);
const settingPlan=(fixture,fingerprint)=>({ready:true,reason:null,scene_ids:[fixture.scene_id],calls:1,
  cost:{per_call_usd:'0.0100',total_usd:'0.0100',calls:1,reason:null},plan_fingerprint:fingerprint,roles:{},evaluator:null,warnings:[]});

// CALLS-AND-COSTS-S01, S02: no «0» and no malformed number in the preview.
for(const [name,calls,text,cost] of [['no calls',0,'Сцен: 1. Модельних викликів не буде.',''],['a malformed count',-2,'Сцен: 1. Кількість викликів невідома.','Вартість невідома']])
  test(`the preview of the setting with ${name} shows no number`,async({page,request})=>{
    const fixture=await(await request.post('/test-locations')).json();
    const plan={...settingPlan(fixture,FINGERPRINT_A),calls,cost:{per_call_usd:null,total_usd:'-20',reason:null}};
    await page.route(`**/api/stories/${fixture.story_id}/place-setting/preview`,route=>route.fulfill({json:plan}));
    await page.goto(`/stories/${fixture.story_id}/locations`);
    await page.locator('#place-setting-open').click();
    await expect(page.locator('#place-setting-summary')).toHaveText(text);
    await expect(page.locator('#place-setting-cost')).toHaveText(cost);
  });

test('the setting of waiting scenes is previewed and started with the fingerprint of the preview',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.route(`**/api/stories/${fixture.story_id}/place-setting/preview`,route=>route.fulfill({json:settingPlan(fixture,FINGERPRINT_A)}));
  const bodies=[];
  await page.route('**/api/runs',route=>{bodies.push(route.request().postDataJSON());return route.fulfill({json:{id:'run_setting',state:'queued',request:bodies[0].request}})});
  await page.route('**/api/runs/run_setting',route=>route.fulfill({json:{run:{id:'run_setting',state:'completed',error:null}}}));
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const open=page.locator('#place-setting-open');
  await expect(open).toHaveText('Записати обстановку сцен (1)');
  await open.click();
  const dialog=page.locator('#place-setting-dialog');
  await expect(dialog.locator('#place-setting-summary')).toHaveText('Сцен: 1; викликів моделі: 1');
  await expect(dialog.locator('#place-setting-scenes li')).toHaveText(['1. Ранок']);
  await expect(dialog.locator('#place-setting-cost')).toHaveText('Вартість — не більше 0.0100 $');
  await expect(dialog.locator('#place-setting-reason')).toBeHidden();
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator('#notice')).toContainText('Запис обстановки сцен запущено.');
  expect(bodies.length).toBe(1);
  expect(bodies[0].request).toEqual({story_id:fixture.story_id,mode:'place_setting',setting_plan_fingerprint:FINGERPRINT_A});
  expect(bodies[0].request_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
  // The run row of the workspace shows its progress; the page reloads the list once it ends.
  await expect(page.locator('#notice')).toContainText('Запис обстановки сцен завершено.');
});

test('a plan changed after the preview reads the preview again and the next start sends the new fingerprint',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  let previews=0;
  await page.route(`**/api/stories/${fixture.story_id}/place-setting/preview`,route=>{
    previews++;return route.fulfill({json:settingPlan(fixture,previews===1?FINGERPRINT_A:FINGERPRINT_B)});
  });
  const bodies=[];
  await page.route('**/api/runs',route=>{
    bodies.push(route.request().postDataJSON());
    return bodies.length===1?route.fulfill({status:409,json:{detail:'План обстановки змінився; перегляньте знову'}})
      :route.fulfill({json:{id:'run_setting',state:'queued',request:bodies[1].request}});
  });
  await page.route('**/api/runs/run_setting',route=>route.fulfill({json:{run:{id:'run_setting',state:'running',error:null}}}));
  await page.goto(`/stories/${fixture.story_id}/locations`);
  await page.locator('#place-setting-open').click();
  const dialog=page.locator('#place-setting-dialog');
  await expect(dialog.locator('#place-setting-summary')).toHaveText('Сцен: 1; викликів моделі: 1');
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog.locator('#place-setting-status')).toHaveText('План змінився: перевірте перегляд і запустіть знову');
  await expect(dialog).toBeVisible();
  expect(previews).toBe(2);
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog).toBeHidden();
  expect(bodies.map(body=>body.request.setting_plan_fingerprint)).toEqual([FINGERPRINT_A,FINGERPRINT_B]);
  // While the run goes, the page says so and offers no second run.
  await expect(page.locator('#place-setting-run')).toHaveText('Записую обстановку сцен…');
  await expect(page.locator('#place-setting-run')).toBeFocused();
  await expect(page.locator('#place-setting-open')).toBeHidden();
});

test('a preview without the Archivist links to its settings and keeps «Запустити» disabled',async({page,request})=>{
  // The fixture has no Archivist model: the server's own preview is not ready.
  const fixture=await(await request.post('/test-locations')).json();
  await page.goto(`/stories/${fixture.story_id}/locations`);
  await page.locator('#place-setting-open').click();
  const dialog=page.locator('#place-setting-dialog');
  await expect(dialog.locator('#place-setting-summary')).toHaveText('Сцен: 1; викликів моделі: 2');
  await expect(dialog.locator('#place-setting-cost')).toHaveText('Вартість невідома');
  const link=dialog.locator('#place-setting-reason a.role-settings-link');
  await expect(link).toHaveText('Налаштуйте Архіваріуса: обстановку сцен записує його модель');
  await expect(link).toHaveAttribute('href',`/stories/${fixture.story_id}/settings?role=memory`);
  await expect(dialog.getByRole('button',{name:'Запустити'})).toBeDisabled();
});

test('with no scene waiting for its setting there is no button',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    await route.fulfill({json:{...answer,waiting_scenes:0}});
  });
  await page.goto(`/stories/${fixture.story_id}/locations`);
  await expect(page.locator('#locations-page .location-node')).toHaveCount(4);
  await expect(page.locator('#place-setting')).toBeHidden();
  await expect(page.locator('#place-setting-open')).toBeHidden();
});

test('a run cancelled from the run row ends with a neutral notice and the list is read again',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.route(`**/api/stories/${fixture.story_id}/place-setting/preview`,route=>route.fulfill({json:settingPlan(fixture,FINGERPRINT_A)}));
  await page.route('**/api/runs',route=>route.fulfill({json:{id:'run_setting',state:'queued',request:{}}}));
  await page.route('**/api/runs/run_setting',route=>route.fulfill({json:{run:{id:'run_setting',state:'cancelled',error:null}}}));
  await page.goto(`/stories/${fixture.story_id}/locations`);
  await page.locator('#place-setting-open').click();
  await expect(page.locator('#place-setting-summary')).toHaveText('Сцен: 1; викликів моделі: 1');
  const reloaded=page.waitForResponse(response=>response.url().endsWith(`/api/stories/${fixture.story_id}/locations`));
  await page.locator('#place-setting-dialog').getByRole('button',{name:'Запустити'}).click();
  await expect(page.locator('#notice')).toContainText('Запуск скасовано.');
  await expect(page.locator('#notice')).not.toContainText('причину не вказано');
  await reloaded;
  await expect(page.locator('#place-setting-open')).toHaveText('Записати обстановку сцен (1)');
});

// LOCATION-ENTRIES-S16: the comparison of the entries of the waiting scenes is started from the same dialog.
async function comparisonPage(page,request){
  const fixture=await(await request.post('/test-locations')).json();
  await page.route('**/api/stories/*/locations',async route=>{
    const answer=await(await route.fetch()).json();
    await route.fulfill({json:{...answer,waiting_scenes:1,waiting_compare_scene_ids:[fixture.scene_id]}});
  });
  const previews=[];
  await page.route(`**/api/stories/${fixture.story_id}/place-compare/preview`,route=>{previews.push(route.request().postDataJSON());
    return route.fulfill({json:settingPlan(fixture,previews.length===1?FINGERPRINT_A:FINGERPRINT_B)})});
  await page.goto(`/stories/${fixture.story_id}/locations`);
  return {fixture,previews,open:page.locator('#place-compare-open'),dialog:page.locator('#place-setting-dialog')};
}

test('the comparison is previewed, a stale plan is read again, and the run hides both buttons until it ends',async({page,request})=>{
  const {fixture,previews,open,dialog}=await comparisonPage(page,request);
  const bodies=[];
  await page.route('**/api/runs',route=>{
    bodies.push(route.request().postDataJSON().request);
    return bodies.length===1?route.fulfill({status:409,json:{detail:'План звірки змінився; перегляньте знову'}})
      :route.fulfill({json:{id:'run_compare',state:'queued',request:bodies[1]}});
  });
  let state='running';
  await page.route('**/api/runs/run_compare',route=>route.fulfill({json:{run:{id:'run_compare',state,error:null,request:bodies[1]}}}));
  await expect(open).toHaveText('Звірити обстановку (1)…');
  await open.click();
  await expect(dialog.locator('h2')).toHaveText('Звірити обстановку');
  await expect(dialog.locator('#place-setting-summary')).toHaveText('Сцен: 1; викликів моделі: 1');
  await dialog.locator('#place-setting-cancel').click();
  await expect(open).toBeFocused();
  await page.locator('#place-setting-open').click();
  await expect(dialog.locator('h2')).toHaveText('Записати обстановку сцен');
  await dialog.locator('#place-setting-cancel').click();
  previews.length=0;
  await open.click();
  await expect(dialog.locator('#place-setting-scenes li')).toHaveText(['1. Ранок']);
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog.locator('#place-setting-status')).toHaveText('План змінився: перевірте перегляд і запустіть знову');
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator('#place-setting-run')).toHaveText('Звіряю обстановку…');
  await expect(page.locator('#place-setting-run')).toBeFocused();
  await expect(open).toBeHidden();
  await expect(page.locator('#place-setting-open')).toBeHidden();
  state='completed';
  await expect(page.locator('#notice')).toContainText('Звірку обстановки завершено.');
  await expect(open).toBeVisible();
  expect(previews).toEqual([{},{}]);
  expect(bodies).toEqual([FINGERPRINT_A,FINGERPRINT_B].map(print=>({story_id:fixture.story_id,mode:'place_compare',compare_plan_fingerprint:print})));
});

test('both buttons fit a narrow window',async({page,request})=>{
  await page.setViewportSize({width:320,height:800});
  const {open}=await comparisonPage(page,request);
  await expect(open).toBeVisible();
  await expect(page.locator('#place-setting-open')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth)).toBe(0);
});

// LOCATION-ENTRIES §5: «Шукати обстановку місць» is the character search with `scope='places'` — the same preview, run
// and proposal; the proposal adds the setting entries by place and the conflicts, chosen as the server's `selected` says.
const placesPlan=fingerprint=>({ready:true,reason:null,scenes_count:2,groups:[['x']],calls_bound:2,skipped:[],pending_proposal:false,
  cost:{total_usd:'0.0200',reason:null},plan_fingerprint:fingerprint});
async function placesProposal(request,fixture){
  const view=await(await request.get(`/api/stories/${fixture.story_id}`)).json();
  const evening=view.scenes.find(scene=>scene.title==='Вечір').id;
  const cards=(await(await request.get(`/api/stories/${fixture.story_id}/locations`)).json()).locations;
  const room=cards.find(card=>card.path==='Квартира Джорджа / вітальня').id,yard=cards.find(card=>card.path==='двір').id;
  return {evening,proposal:{fingerprint:'fp_places',scope:'places',cards:[],name_updates:[],protagonist:null,casts:[],calls:2,skipped_scenes:[],
    locations:[{scene_id:evening,mode:'add',places:[{ref:yard,path:'двір',new:false,suggested:true}]}],
    entries:[
      // The prose of «Вечір» confirmed by the plan of «Ранок»: chosen, and «зі сцени» is «Ранок».
      {id:'pe1',scene_id:evening,card_id:room,path:'Квартира Джорджа / вітальня',aspect:'floor',text:'плитка',quote:'по плитці',source:'prose',
        sources:[{scene_id:evening,quote:'по плитці',kind:'prose'},{scene_id:fixture.scene_id,quote:'підлога — плитка',kind:'plan'}],selected:true},
      // A plan alone: not chosen.
      {id:'pe2',scene_id:fixture.scene_id,card_id:room,path:'Квартира Джорджа / вітальня',aspect:'walls',text:'білі',quote:'білі стіни',source:'plan',
        sources:[{scene_id:fixture.scene_id,quote:'білі стіни',kind:'plan'}],selected:false}],
    conflicts:[
      {id:'pc1',scene_id:evening,card_id:yard,path:'двір',aspect:'lighting',text:'тьмяне',quote:'тьмяний ліхтар',source:'prose',
        against:{entry_id:'e_light',text:'яскраве'},existing_start_scene_id:null,actions:['keep','replace','both','from_scene'],selected:true},
      {id:'pc2',scene_id:fixture.scene_id,card_id:room,path:'Квартира Джорджа / вітальня',aspect:'floor',text:'лінолеум',quote:'лінолеум',source:'plan',
        against:{proposal_entry:'pe1'},existing_start_scene_id:fixture.scene_id,actions:['keep','replace','both'],selected:false}],
    not_offered:[{path:'двір',aspect:'windows',text:'вікна',reason:'empty',existing:null},
      {path:'двір',aspect:'floor',text:'бруківка',reason:'part',existing:'стара бруківка'}]}};
}

test('«Шукати обстановку місць» previews and starts the places pass; its proposal is accepted as the server selected it',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  const {evening,proposal}=await placesProposal(request,fixture);
  const previews=[],runs=[],accepts=[];
  await page.route(`**/api/stories/${fixture.story_id}/character-extract/preview`,route=>{
    previews.push(route.request().postDataJSON());return route.fulfill({json:placesPlan(FINGERPRINT_A)});
  });
  await page.route('**/api/runs',route=>{
    runs.push(route.request().postDataJSON());
    return route.fulfill({json:{id:'run_places',state:'queued',request:runs[0].request,checkpoint:null}});
  });
  // The run reads one group, then ends once `finished` is set.
  let finished=false;
  const placesRun=()=>finished?{id:'run_places',state:'completed',error:null,request:runs[0].request,checkpoint:{phase:'done'}}
    :{id:'run_places',state:'running',error:null,request:runs[0].request,checkpoint:{phase:'reading',pending:[['x']],state:{calls:1}}};
  await page.route('**/api/runs/run_places',route=>route.fulfill({json:{run:placesRun()}}));
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal`,route=>finished
    ?route.fulfill({json:{run_id:'run_places',state:'completed',scope:'places',proposal}})
    :route.fulfill({status:404,json:{detail:'Немає пропозиції'}}));
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal/accept`,route=>{
    const body=route.request().postDataJSON();
    if(body.dry_run)return route.fulfill({json:{applied:[],skipped:[],stale_memory_scenes:[]}});
    accepts.push(body);
    return route.fulfill({json:{applied:[{kind:'location',scene_id:evening},{kind:'entry',id:'pe1'}],
      skipped:[{item:{kind:'conflict',id:'pc1'},reason:'Відомість змінилась після пошуку'}],stale_memory_scenes:[]}});
  });
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const open=page.getByRole('button',{name:'Шукати обстановку місць'});
  await expect(open).toBeVisible();
  // The setting of waiting scenes keeps its own button next to it.
  await expect(page.locator('#place-setting-open')).toHaveText('Записати обстановку сцен (1)');
  await open.click();
  const dialog=page.locator('#character-extract-dialog');
  await expect(dialog.locator('#character-extract-title')).toHaveText('Шукати обстановку місць');
  await expect(dialog.locator('#character-extract-summary')).toHaveText('Буде прочитано сцен: 2, груп: 1; викликів моделі — не більше 2');
  await expect(dialog.locator('#character-extract-cost')).toHaveText('Вартість — не більше 0.0200 $');
  await expect(dialog.locator('small.muted')).toHaveText('Від 1 000 до 20 000. Більша група — менше викликів, але кожен виклик довший.');
  expect(previews).toEqual([{group_words:5000,scope:'places'}]);
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog).toBeHidden();
  expect(runs.length).toBe(1);
  expect(runs[0].request).toEqual({story_id:fixture.story_id,mode:'character_extract',group_words:5000,
    extract_plan_fingerprint:FINGERPRINT_A,extract_scope:'places'});
  // The run row and the dialog name the places search, not a character search.
  await expect(page.locator('#character-extract-run-status')).toHaveText('Пошук обстановки місць: лишилося груп — 1, викликів зроблено — 1');
  await open.click();
  await expect(dialog.locator('#character-extract-reason')).toHaveText('Пошук обстановки місць уже йде');
  await dialog.getByRole('button',{name:'Скасувати'}).click();
  finished=true;
  await expect(page.locator('#character-extract-run')).toBeHidden();
  // The page keeps one line about the proposal; the rows are in its dialog.
  await expect(page.locator('#place-proposal-line')).toHaveText('Нових відомостей: 2. Розбіжностей: 2. Сцен, яким знайдено місця: 1.');
  await page.getByRole('button',{name:'Переглянути пропозицію'}).click();
  const shown=page.locator('#place-proposal');
  await expect(shown.locator('.character-proposal-group h3')).toHaveText(['Місця сцен (1)','Нові відомості (2)','Книга каже інше, ніж картка (2)']);
  const entries=shown.locator('.character-proposal-group').nth(1),conflicts=shown.locator('.character-proposal-group').nth(2);
  await expect(entries.locator('.character-proposal-name')).toHaveText(['Квартира Джорджа / вітальня']);
  await expect(entries.getByRole('checkbox',{name:'Квартира Джорджа / вітальня — покриття: плитка',exact:true})).toBeChecked();
  await expect(entries.getByRole('checkbox',{name:'Квартира Джорджа / вітальня — стіни: білі',exact:true})).not.toBeChecked();
  // «зі сцени» is the earliest scene of the sources, linked to its plan; each source has its quote, scene and «з плану».
  const floor=entries.locator('[data-row="pe1"]');
  await expect(floor.locator('.character-proposal-sources > small')).toHaveText('зі сцени 1. Ранок');
  await expect(floor.locator('.character-proposal-sources > small a')).toHaveAttribute('href',
    `/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=plan`);
  await expect(floor.locator('.character-proposal-quotes li')).toHaveText(['«підлога — плитка» — 1. Ранок з плану','«по плитці» — 2. Вечір']);
  // Every row says what will happen: a chosen conflict waits on the card, a plan one is left out.
  await expect(entries.locator('.place-proposal-effect')).toHaveText(['Додасться й діятиме від сцени 1. Ранок','Не додасться']);
  await expect(conflicts.locator('select option:checked')).toHaveText(['Вирішити пізніше','Не записувати']);
  await expect(conflicts.locator('.place-proposal-effect')).toHaveText(['З’явиться на картці місця, вирішите там. Доти на ній лишається «яскраве».',
    'Не запишеться. Наступний пошук може запропонувати це знову.']);
  await expect(shown.locator('#place-proposal-summary')).toHaveText('Додасться: 1. Вирішиться: 0. Лишиться на потім: 1.');
  await expect(shown.locator('#character-proposal-stale')).toHaveText('');
  await shown.locator('.place-proposal-left summary').click();
  await expect(shown.locator('.place-proposal-left li')).toHaveText(['двір, вікна: «вікна». Немає жодної ознаки.','двір, покриття: «бруківка». Це вже є: «стара бруківка».']);
  expect(await noSideScroll(page)).toBe(true);
  const reloaded=page.waitForResponse(response=>response.url().endsWith(`/api/stories/${fixture.story_id}/locations`));
  await page.locator('#character-proposal-accept').click();
  const result=page.locator('#character-proposal-result');
  await expect(result.locator('p').first()).toHaveText('Прийнято пунктів: 2, пропущено: 1');
  await expect(result.locator('li')).toHaveText(['двір — освітлення: тьмяне — Відомість змінилась після пошуку']);
  expect(accepts).toEqual([{run_id:'run_places',fingerprint:'fp_places',cards:[],name_updates:[],protagonist:false,casts:[],
    locations:[{scene_id:evening,places:['двір']}],entries:['pe1'],conflicts:['pc1'],dry_run:false,resolutions:{},declined:[]}]);
  await expect(shown).toBeHidden();
  await expect(result).toBeFocused();
  // The accepted proposal moved the story revision: the list is read again.
  await reloaded;
  await expect(page.locator('#place-proposal-open')).toHaveCount(0);
});

test('conflicts of the proposal are decided in its dialog; an unticked entry is refused for good',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  const {proposal}=await placesProposal(request,fixture),dry=[],accepts=[];
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal`,route=>accepts.length?route.fulfill({status:404,json:{detail:'Немає пропозиції'}})
    :route.fulfill({json:{run_id:'run_places',state:'completed',scope:'places',proposal}}));
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal/accept`,route=>{
    const body=route.request().postDataJSON(),text=body.resolutions.pc1?.text??'';
    if(!body.dry_run){accepts.push(body);return route.fulfill({json:{applied:[{kind:'conflict',id:'pc1'}],skipped:[],stale_memory_scenes:[]}})}
    dry.push(body);
    if(text.length>300)return route.fulfill({status:400,json:{detail:'Відомість задовга'}});
    const skipped=body.resolutions.pc1?.action==='from_scene'?[{item:{kind:'conflict',id:'pc1',open:true},reason:'Така відомість уже є'}]:[];
    return route.fulfill({json:{applied:[],skipped,stale_memory_scenes:text?['s']:[]}});
  });
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const view=page.getByRole('button',{name:'Переглянути пропозицію'}),shown=page.locator('#place-proposal'),save=shown.getByRole('button',{name:'Записати'});
  await view.focus();await page.keyboard.press('Enter');
  await expect(save).toBeEnabled();
  const [light,floor]=['pc1','pc2'].map(id=>shown.locator(`[data-row="${id}"]`)),choice=light.getByRole('combobox');
  await expect(choice).toHaveAccessibleName('Що зробити: двір — освітлення: тьмяне');
  await expect(choice.locator('option')).toHaveText(['Вирішити пізніше','Замінити від сцени 2. Вечір','Замінити всюди','Обидва правильні','Лишити як є','Не записувати']);
  // What the check says will not work stands under the row.
  await choice.selectOption('from_scene');
  await expect(light.locator('.place-proposal-effect')).toHaveText('Так вирішити не вийде: Така відомість уже є. Розбіжність лишиться на картці місця.');
  await choice.selectOption('replace');
  await expect(light.locator('.place-proposal-effect')).toHaveText('Замість «яскраве» діятиме «тьмяне», з початку книги.');
  await choice.selectOption('both');
  const both=light.getByLabel('Спільний текст, його можна виправити');
  await expect(both).toBeFocused();
  await expect(both).toHaveValue('яскраве; тьмяне');
  await both.fill('я'.repeat(301));
  await expect(save).toBeDisabled();
  await expect(light.locator('.place-proposal-effect')).toHaveText('Зараз 301 знаків, а відомість має до 300. Скоротіть спільний текст.');
  await expect(shown.locator('#character-proposal-stale')).toHaveText('Відомість задовга');
  await both.fill('яскраве, ввечері тьмяне');
  await expect(light.locator('.place-proposal-effect')).toHaveText('Діятиме «яскраве, ввечері тьмяне», з початку книги. Обидва попередні тексти лишаться на картці.');
  await expect(save).toBeEnabled();
  await expect(both).toBeFocused();
  await expect(shown.locator('#character-proposal-stale')).toHaveText("Пам'ять 1 сцен стане застарілою");
  // A conflict with an entry of this proposal needs that entry.
  await floor.getByRole('combobox').selectOption('keep');
  await shown.getByRole('checkbox',{name:'Квартира Джорджа / вітальня — покриття: плитка'}).uncheck();
  await expect(shown.locator('[data-row="pe1"] .place-proposal-effect')).toHaveText('Не додасться й більше не пропонуватиметься');
  await expect(floor.getByRole('combobox')).toBeDisabled();
  await expect(floor.locator('.place-proposal-effect')).toHaveText('Не запишеться, бо нову відомість «плитка» не вибрано.');
  await expect(shown.locator('#place-proposal-summary')).toHaveText('Додасться: 0. Вирішиться: 1. Лишиться на потім: 0.');
  await page.keyboard.press('Escape');
  await expect(view).toBeFocused();
  await view.click();
  await expect(both).toHaveValue('яскраве, ввечері тьмяне');  // a closed dialog keeps the choice
  await save.click();
  await expect(shown).toBeHidden();
  expect(accepts.map(({entries,conflicts,resolutions,declined})=>({entries,conflicts,resolutions,declined}))).toEqual([
    {entries:[],conflicts:['pc1'],resolutions:{pc1:{action:'both',text:'яскраве, ввечері тьмяне'}},declined:['pe1']}]);
});

test('a proposal of the characters page is named on the locations page with a link, not shown as an empty one',async({page,request})=>{
  const fixture=await(await request.post('/test-locations')).json();
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal`,route=>route.fulfill({json:{run_id:'run_all',state:'completed',scope:'all',
    proposal:{fingerprint:'f',scope:'all',cards:[{key:'n1',name:'Марко',other_names:[],quotes:[]}],name_updates:[],protagonist:null,casts:[],locations:[]}}}));
  let dryRuns=0;
  await page.route(`**/api/stories/${fixture.story_id}/character-proposal/accept`,route=>{dryRuns++;return route.abort()});
  await page.route(`**/api/stories/${fixture.story_id}/character-extract/preview`,route=>route.fulfill({json:{...placesPlan(FINGERPRINT_A),pending_proposal:true}}));
  await page.goto(`/stories/${fixture.story_id}/locations`);
  const note=page.locator('#character-proposal-other');
  await expect(note).toHaveText('Остання пропозиція пошуку — персонажі й місця сцен; переглянути й прийняти її можна на сторінці Персонажі');
  await expect(note.getByRole('link',{name:'Персонажі'})).toHaveAttribute('href',`/stories/${fixture.story_id}/characters`);
  await expect(page.locator('#character-proposal .character-proposal-group')).toHaveCount(0);
  await expect(page.locator('#place-proposal-open')).toHaveCount(0);
  await expect(page.locator('#character-proposal')).not.toContainText('Марко');
  expect(dryRuns).toBe(0);
  // The preview warns about the pending proposal by its own scope: here the characters' one.
  await page.getByRole('button',{name:'Шукати обстановку місць'}).click();
  await expect(page.locator('#character-extract-pending')).toHaveText('Є неприйнята пропозиція персонажів: після нового пошуку її вже не можна буде прийняти.');
});

// LOCATION-ENTRIES-S11: the scene that gave a conflict waits for its stage; its card names it and reads only it again.
test('a waiting scene is named on its conflict and read again alone',async({page,request})=>{
  const {fixture,panel,room}=await openConflicts(page,request);
  await expect(clash(room,'lc_floor').locator('.location-waiting')).toHaveText('сцена 1. Ранок чекає на повторний запис');
  await expect(clash(room,'lc_file').locator('.location-waiting')).toHaveCount(0);
  await expect((await open(panel,'Квартира Джорджа')).locator('.location-nested')).toHaveText('Сцени вкладених місць: 1. Ранок (Квартира Джорджа / вітальня)');
  await open(panel,'Квартира Джорджа / вітальня');
  const previews=[],bodies=[];
  await page.route(`**/api/stories/${fixture.story_id}/place-setting/preview`,route=>{previews.push(route.request().postDataJSON());
    return route.fulfill({json:settingPlan(fixture,FINGERPRINT_A)})});
  await page.route('**/api/runs',route=>{bodies.push(route.request().postDataJSON());
    return route.fulfill({json:{id:'run_one',state:'queued',request:bodies[0].request}})});
  let state='running';
  await page.route('**/api/runs/run_one',route=>route.fulfill({json:{run:{id:'run_one',state,error:null}}}));
  const again=room.locator('.location-reread button');
  await expect(again).toHaveText(['Перечитати сцену 1. Ранок']);
  await again.click();
  const dialog=page.locator('#place-setting-dialog');
  await expect(dialog.locator('#place-setting-scenes li')).toHaveText(['1. Ранок']);
  await dialog.locator('#place-setting-cancel').click();
  await expect(again).toBeFocused();
  await again.click();
  await dialog.getByRole('button',{name:'Запустити'}).click();
  await expect(dialog).toBeHidden();
  await expect(again).toBeDisabled();
  state='completed';
  await expect(page.locator('#notice')).toContainText('Запис обстановки сцен завершено.');
  await expect(again).toBeEnabled();
  expect(previews).toEqual([{scene_id:fixture.scene_id},{scene_id:fixture.scene_id}]);
  expect(bodies.map(body=>body.request)).toEqual([{story_id:fixture.story_id,mode:'place_setting',scene_id:fixture.scene_id,setting_plan_fingerprint:FINGERPRINT_A}]);
});
