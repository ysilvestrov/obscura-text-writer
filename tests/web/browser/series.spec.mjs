import {test,expect} from '../../../frontend/browser-test.mjs';

// SERIES-S07 in the browser: the series list, the series screen (variant B), «Нова книга серії», the book settings
// form (neutral book); SERIES-S13: «Оновити з попередньої книги» for a fresh snapshot.
test.use({locale:'uk-UA'});
// Both projects share one fixture server, so series titles carry the project name.
const name=title=>`${title} ${test.info().project.name}`;
const view=async(request,id)=>(await request.get(`/api/stories/${id}`)).json();

async function seriesWithBook(request,title){
  const {story_id}=await(await request.post('/test-fixture')).json();
  const item=await(await request.post('/api/series',{data:{title}})).json();
  const story=(await view(request,story_id)).story;
  const put=await request.patch(`/api/stories/${story_id}/series`,{data:{series_id:item.id,number:1,expected_revision:story.revision}});
  expect(put.ok(),await put.text()).toBeTruthy();
  return {item,story_id};
}

test('the library links to the series list where a series is created',async({page})=>{
  await page.goto('/');
  await page.getByRole('link',{name:'Серії'}).click();
  await expect(page).toHaveURL(/\/series$/);
  await page.getByLabel('Назва серії').fill(name('Морська сага'));
  await page.getByRole('button',{name:'Створити серію'}).click();
  await expect(page.locator('#series-title')).toHaveText(name('Морська сага'));
});

// #598: the page's script takes the forms over only after /api/app-info; before that a submit was the browser's own
// GET, which dropped the typed title and created nothing.
async function holdAppInfo(page){
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/app-info',async route=>{await held;await route.continue()});
  return release;
}
test('the browser tab of the series follows the language switch',async({page})=>{
  // R24-LOCALE-S02 (#719)
  await page.goto('/series');
  await expect(page).toHaveTitle('Серії — Obscura');
  await page.locator('[data-ui-locale="en"]').click();
  await expect(page).toHaveTitle('Series — Obscura');
});

test('a series title typed before the page is ready is kept and creates the series once it is',async({page})=>{
  const release=await holdAppInfo(page);
  try{
    await page.goto('/series');
    const title=page.getByLabel('Назва серії'),create=page.getByRole('button',{name:'Створити серію'});
    await title.fill(name('Рання сага'));
    await expect(create).toBeDisabled();
    await title.press('Enter');
    await expect(page).toHaveURL('/series');
    await expect(title).toHaveValue(name('Рання сага'));
    release();
    await create.click();
    await expect(page.locator('#series-title')).toHaveText(name('Рання сага'));
  }finally{release();await page.unrouteAll({behavior:'wait'})}
});

test('a series can be renamed only once its screen is ready',async({page,request})=>{
  const {item}=await seriesWithBook(request,name('Сага до перейменування'));
  const release=await holdAppInfo(page);
  try{
    await page.goto(`/series/${item.id}`);
    const rename=page.locator('#series-rename button');
    await expect(rename).toBeDisabled();
    release();
    await expect(rename).toBeEnabled();
    await page.locator('#series-rename input[name=title]').fill(name('Перейменована сага'));
    await rename.click();
    await expect(page.locator('#series-title')).toHaveText(name('Перейменована сага'));
    await expect(page).toHaveURL(`/series/${item.id}`);
  }finally{release();await page.unrouteAll({behavior:'wait'})}
});

test('the series screen shows both orders and creates the next book',async({page,request})=>{
  const {item,story_id}=await seriesWithBook(request,name('Сага екрана'));
  await page.goto(`/series/${item.id}`);
  await expect(page.locator('#series-books .series-book')).toHaveCount(1);
  await expect(page.locator('#series-books .series-book').first()).toContainText('перша книга серії');
  await expect(page.locator('#series-axis li')).toHaveCount(1);
  await expect(page.locator('#series-axis li').first()).toContainText('точка відліку');
  await expect(page.locator('#series-delete')).toBeDisabled();
  await page.locator('#series-new-book').click();
  await page.locator('dialog input').fill('Книга 2');
  await page.locator('dialog').getByRole('button',{name:'Підтвердити'}).click();
  await expect(page).toHaveURL(/\/stories\//);
  await expect(page.locator('#story-series')).toContainText(`Серія «${name('Сага екрана')}», книга 2`);
  const books=(await(await request.get(`/api/series/${item.id}`)).json()).books;
  expect(books.map(b=>b.number)).toEqual([1,2]);
  expect(books[0].id).toBe(story_id);
});

test('the book settings put a book into a series',async({page,request})=>{
  const {story_id}=await(await request.post('/test-fixture')).json();
  await request.post('/api/series',{data:{title:name('Сага налаштувань')}});
  await page.goto(`/stories/${story_id}/settings`);
  if(test.info().project.name==='mobile')await page.locator('#settings-section-mobile').selectOption('writing');
  else await page.locator('[data-settings-nav="writing"]').click();
  const form=page.locator('#story-series-form');
  await expect(form).toBeVisible();
  await form.locator('select[name="series_id"]').selectOption({label:name('Сага налаштувань')});
  await form.locator('input[name="number"]').fill('1');
  await form.locator('input[name="start"]').fill('Рік 0, опора 1');
  await form.getByRole('button',{name:'Зберегти'}).click();
  await expect(page.locator('#notice')).toContainText('Серію збережено');
  const series=(await view(request,story_id)).series;
  expect([series.title,series.number,series.start.offset]).toEqual([name('Сага налаштувань'),1,'Рік 0']);
  await expect(form.locator('[data-series-status]')).toContainText('перша книга серії');
});

test('a prequel reviews the facts of later books and saves the marks',async({page,request})=>{
  const {prequel_id}=await(await request.post('/test-series-prequel')).json();
  await page.goto(`/stories/${prequel_id}/settings`);
  if(test.info().project.name==='mobile')await page.locator('#settings-section-mobile').selectOption('writing');
  else await page.locator('[data-settings-nav="writing"]').click();
  const form=page.locator('#story-series-form');
  await expect(form.locator('[data-series-status]')).toContainText('Приквел');
  await form.getByRole('button',{name:'Переглянути факти пізніших книг'}).click();
  const dialog=page.locator('#series-facts-dialog');
  await expect(dialog.locator('.series-fact')).toHaveCount(2);
  const clothes=dialog.locator('.series-fact',{hasText:'Халат'});
  await expect(clothes).toContainText('Книга 1');
  await expect(clothes.getByLabel('Майбутнє')).toBeChecked();
  await expect(dialog.getByRole('button',{name:'Зберегти позначки'})).toBeDisabled();
  await clothes.getByLabel('Минуле').check();
  await expect(dialog.locator('[data-facts-changed]')).toHaveText('Змінено: 1');
  await dialog.getByRole('button',{name:'Зберегти позначки'}).click();
  await page.locator('dialog.app-dialog').getByRole('button',{name:'Зберегти позначки'}).click();
  await expect(page.locator('#notice')).toContainText('Позначки збережено');
  const facts=(await(await request.get(`/api/stories/${prequel_id}/series/facts`)).json()).facts;
  expect(facts.map(f=>[f.text,f.decision])).toEqual([['Сусід пішов','future'],['Халат','past']]);
});

test('series screen shows the sources after a prequel',async({page,request})=>{
  const {sources_series_id,third_id}=await(await request.post('/test-series-prequel')).json();
  await page.goto(`/series/${sources_series_id}`);
  const card=page.locator(`.series-book[data-book-id="${third_id}"]`);
  await expect(card.locator('.series-sources')).toHaveText('Джерела: «Перша книга», «Приквел 2»');
  const resolved=card.locator('details.series-resolved');
  await expect(resolved.locator('summary')).toHaveText('Автоматично розв’язано конфліктів: 1');
  await resolved.locator('summary').click();
  await expect(resolved.locator('li')).toHaveText('«Сорочка» з книги «Приквел 2» → лишилося значення книги «Перша книга»');
  await expect(page.locator('.series-book .series-sources')).toHaveCount(1);
});

test('a book with a fresh snapshot takes the places of the previous book',async({page,request})=>{
  const {series_id,first_id,second_id}=await(await request.post('/test-series-places')).json();
  await page.goto(`/series/${series_id}`);
  const second=page.locator(`.series-book[data-book-id="${second_id}"]`);
  await expect(second).toContainText('знімок актуальний');
  await expect(second.getByRole('button',{name:'Оновити з попередньої книги'})).toBeVisible();
  await expect(page.locator(`.series-book[data-book-id="${first_id}"]`).getByRole('button',{name:'Оновити з попередньої книги'})).toHaveCount(0);
  await page.goto(`/stories/${second_id}/settings?section=writing`);
  // The event reaches the button on mobile too, where a section select replaces the side navigation.
  await page.locator('[data-settings-nav="writing"]').dispatchEvent('click');
  const refresh=page.locator('#story-series-form').getByRole('button',{name:'Оновити з попередньої книги'});
  const confirm=page.locator('dialog.app-dialog');
  await refresh.click();
  await expect(confirm).toContainText('локації з обстановкою');
  await confirm.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(page.locator('#notice .notice-message')).toHaveText('Знімок попередньої книги оновлено. Локації: додано карток — 1, відомостей — 2, розбіжностей — 1. Сцен зі зміненою обстановкою — 0.');
  await page.locator('#notice-close').click();
  await refresh.click();
  await confirm.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(page.locator('#notice .notice-message')).toHaveText('Знімок попередньої книги оновлено.');
});

// SERIES-S15, SERIES-S16: the books a book starts from.
async function choiceForm(page,story_id){
  await page.goto(`/stories/${story_id}/settings`);
  await page.locator('[data-settings-nav="writing"]').dispatchEvent('click');
  const form=page.locator('#story-series-form');
  return {form,group:form.getByRole('group',{name:'Починається з пам’яті'}),status:form.locator('[data-series-status]'),
    save:async()=>{
      const reloaded=page.waitForResponse(response=>/\/api\/series\/[^/]+$/.test(response.url()));
      await form.getByRole('button',{name:'Зберегти'}).click();
      await expect(page.locator('#notice')).toContainText('Серію збережено');
      await reloaded;await page.locator('#notice-close').click();
    }};
}
const chosen=async(request,id)=>(await view(request,id)).series.sources;

test('the author chooses the books a book starts from',async({page,request})=>{
  const {series_id,first_id,second_id,third_id}=await(await request.post('/test-series-choice')).json();
  const {form,group,status,save}=await choiceForm(page,third_id);
  await expect(group.getByLabel('Автоматично (книга 2)')).toBeChecked();
  await expect(group.getByRole('checkbox')).toHaveCount(0);
  await group.getByLabel('Вибрані книги').check();
  await expect(group).toContainText('Незалежна книга: пам’ять, картки й локації інших книг не беруться.');
  await group.getByLabel('1. Перша').check();
  await group.getByLabel('2. Друга').check();
  await expect(group).not.toContainText('Незалежна книга');
  await save();
  expect(await chosen(request,third_id)).toEqual([first_id,second_id]);
  await expect(status).toHaveText('⚠ джерела змінилися: у знімку книга 2; тепер книга 1, книга 2');
  await form.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  const confirm=page.locator('dialog.app-dialog');
  await expect(confirm).toContainText('Знімок візьметься з поточного підсумку: книга 1, книга 2.');
  await confirm.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(status).toHaveText('знімок актуальний');
  await page.goto(`/series/${series_id}`);
  await expect(page.locator(`.series-book[data-book-id="${third_id}"] .series-sources`)).toHaveText('Джерела: «Перша», «Друга»');
  await expect(page.locator(`.series-book[data-book-id="${second_id}"] .series-status`)).toHaveText('незалежна книга');
});

// SERIES-S18: the calendar of the snapshot.
test('a snapshot without a calendar asks for one update, a moved book for another',async({page,request})=>{
  const {second_id}=await(await request.post('/test-series-calendar')).json();
  const {form,status,save}=await choiceForm(page,second_id);
  await expect(status).toHaveText('знімок актуальний. Знімок без календаря: оновіть його, щоб модель знала, коли були події');
  const update=async()=>{
    await form.getByRole('button',{name:'Оновити з попередньої книги'}).click();
    await page.locator('dialog.app-dialog').getByRole('button',{name:'Оновити з попередньої книги'}).click();
    await expect(status).toHaveText('знімок актуальний');
    await page.locator('#notice-close').click();
  };
  await update();
  await form.getByLabel('Початок').fill('Рік 2, опора 1');
  await save();
  await expect(status).toHaveText('⚠ «Початок» або номери книг змінилися після знімка');
  await update();
});

// SERIES-S19, S21: the cards copied from the previous book.
test('an old copy of a card becomes the read-only part the author adds to',async({page,request})=>{
  const {second_id}=await(await request.post('/test-series-card-layers')).json();
  const {form,status}=await choiceForm(page,second_id);
  await expect(status).toHaveText('знімок актуальний. Карток без позначки книги: 1. Оновіть знімок, щоб ваші відомості замінювали старі');
  await form.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await page.locator('dialog.app-dialog').getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(status).toHaveText('знімок актуальний');
  await page.goto(`/stories/${second_id}/characters`);
  const card=page.locator('.character-editor fieldset').first();
  await expect(card.locator('.character-layer')).toContainText('З книги 1, станом на її початок');
  await expect(card.locator('.character-inherited')).toHaveText(['Вік: 30Замінити','Стосунки: чужинецьЗамінити',"Інше ім'я: Незнайомець"]);
  await expect(card.locator('textarea')).toHaveCount(0);
  await card.getByRole('button',{name:'Додати відомість'}).click();
  await card.locator('textarea').fill('Вік: 35');
  await card.locator('select').first().selectOption('timeless');
  await page.locator('#characters-preview').click();
  await expect(page.locator('#characters-preview-text')).toHaveText(/— Стосунки: чужинець\s+Інше ім'я: Незнайомець\s+ПОЗАЧАСОВІ ВІДОМОСТІ\s+— Вік: 35/);
});

test('a field of an earlier book is replaced on the page and its records since are listed',async({page,request},testInfo)=>{
  const {second_id}=await(await request.post('/test-series-card-layers')).json();
  const {form,status}=await choiceForm(page,second_id);
  await form.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await page.locator('dialog.app-dialog').getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(status).toHaveText('знімок актуальний');
  await page.goto(`/stories/${second_id}/characters`);
  const card=page.locator('.character-editor fieldset').first(),since=card.locator('.character-since'),own=card.locator('textarea');
  const replace=card.getByRole('button',{name:'Замінити поле «Стосунки»'});
  await expect(since.locator('li').first()).toBeHidden();
  await since.locator('summary').click();
  await expect(since.locator('summary')).toHaveText('Що сталося відтоді: 2');
  await expect(since.locator('li')).toHaveText(['[кн. 1, час невідомий] Перша: плащ','[кн. 1, час невідомий] Перша: стан']);
  await replace.click();
  await expect(own).toBeFocused();
  await expect(own).toHaveValue('Стосунки: чужинець');
  await page.keyboard.type(', потім друг');
  await expect(own).toHaveValue('Стосунки: чужинець, потім друг');
  await own.fill('Тло: місто\n— **Стосунки:** чужинець\nФах: лікар');
  await replace.click();
  await expect(own).toHaveCount(1);
  await expect(own).toBeFocused();
  await page.keyboard.type(', потім друг');
  await expect(own).toHaveValue('Тло: місто\n— **Стосунки:** чужинець, потім друг\nФах: лікар');
  await page.locator('#characters-save').click();
  await expect(page.locator('#characters-status')).toHaveText('Відомості збережено');
  await expect(card.locator('.character-inherited')).toHaveText(['Вік: 30Замінити','Стосунки: чужинецьзамінено',"Інше ім'я: Незнайомець"]);
  await expect(card.locator('s')).toHaveText('Стосунки: чужинець');
  const [title,line]=await Promise.all([card.locator('.character-layer').boundingBox(),card.locator('.character-inherited').first().boundingBox()]);
  expect([line.x,line.width]).toEqual([title.x,title.width]);
  await card.screenshot({path:testInfo.outputPath('replaced.png')});
});

// SERIES-S23: the copies made before the layers are named on the characters page, with the refresh.
const HINT='Ще не поділено карток із попередньої книги: 1 (Герой A). Доки знімок не оновлено, додане вами поле не замінює в них старого: у запит ідуть обидва.';
const NEAR='У картках, які ще не поділено, додане вами поле стоїть поруч зі старим. Оновіть знімок угорі сторінки.';
async function oldCopies(page,request){
  const {second_id}=await(await request.post('/test-series-card-layers')).json();
  const opened=async()=>{await page.goto(`/stories/${second_id}/characters`);await expect(page.locator('.character-editor fieldset')).toHaveCount(1)};
  const hint=page.locator('#characters-unmarked');
  return {second_id,opened,hint,near:page.locator('#characters-unmarked-preview'),refresh:hint.getByRole('button',{name:'Оновити з попередньої книги'}),
    confirm:page.locator('dialog.app-dialog').getByRole('button',{name:'Оновити з попередньої книги'}),
    card:page.locator('.character-editor fieldset').first(),preview:page.locator('#characters-preview-text')};
}
const showPreview=async(page,text)=>{await page.locator('#characters-preview').click();await expect(page.locator('#characters-preview-text')).toContainText(text)};

test('the characters page names the old copies and refreshes them in place',async({page,request},testInfo)=>{
  const {opened,hint,near,refresh,confirm,card,preview}=await oldCopies(page,request);
  await opened();
  await expect(hint.locator('p')).toHaveText(HINT);
  await expect(near).toHaveText(NEAR);
  await showPreview(page,'Стосунки: чужинець');
  await hint.screenshot({path:testInfo.outputPath('hint.png')});
  await refresh.click();
  await expect(page.locator('dialog.app-dialog')).toContainText('Знімок візьметься з поточного підсумку попередньої книги.');
  await confirm.click();
  await expect(card.locator('.character-layer')).toContainText('З книги 1, станом на її початок');
  await expect(hint).toBeHidden();
  await expect(near).toBeHidden();
  await expect(preview).toHaveText('');
  await expect(page.locator('#characters-status')).toBeFocused();
  await expect(page.locator('#characters-add')).toBeEnabled();
});

test('unsaved edits hold the refresh of old copies and stay after it',async({page,request})=>{
  const {opened,hint,refresh,confirm,card}=await oldCopies(page,request);
  await opened();
  const reason=hint.getByText('Спершу збережіть зміни');
  await expect(refresh).toBeEnabled();
  await expect(reason).toBeHidden();
  await card.getByRole('button',{name:'Додати відомість'}).click();
  await card.locator('textarea').last().fill('Стосунки: друг');
  await expect(refresh).toBeDisabled();
  await expect(refresh).toHaveAccessibleDescription('Спершу збережіть зміни');
  await expect(reason).toBeVisible();
  await page.locator('#characters-save').click();
  await expect(refresh).toBeEnabled();
  await expect(reason).toBeHidden();
  await refresh.click();
  await confirm.click();
  await expect(card.locator('textarea')).toHaveCount(1);
  await expect(card.locator('textarea')).toHaveValue('Стосунки: друг');
  await expect(card.locator('s')).toHaveText('Стосунки: чужинець');
});

test('a cancelled refresh of old copies leaves the page as it was',async({page,request})=>{
  const {opened,hint,refresh,card,preview}=await oldCopies(page,request);
  await opened();
  await showPreview(page,'Стосунки: чужинець');
  await refresh.click();
  await page.locator('dialog.app-dialog').getByRole('button',{name:'Скасувати'}).click();
  await expect(refresh).toBeEnabled();
  await expect(refresh).toBeFocused();
  await expect(hint.locator('p')).toHaveText(HINT);
  await expect(preview).toContainText('Стосунки: чужинець');
  await expect(card.locator('textarea')).toBeEditable();
});

test('the cards cannot be edited while old copies are refreshed',async({page,request})=>{
  const {opened,refresh,confirm,card}=await oldCopies(page,request);
  await opened();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/series/refresh',async route=>{await held;await route.continue()});
  await refresh.click();
  const sent=page.waitForRequest('**/series/refresh');
  await confirm.click();
  await sent;
  await expect(card.locator('textarea')).toBeDisabled();
  for(const id of ['characters-save','characters-add','characters-preview'])await expect(page.locator(`#${id}`)).toBeDisabled();
  await expect(page.getByRole('button',{name:'Перезавантажити',exact:true})).toBeDisabled();
  release();
  await expect(card.locator('.character-layer')).toBeVisible();
  await expect(card.getByRole('button',{name:'Додати відомість'})).toBeEnabled();
});

test('a lost answer of the refresh still shows the split cards',async({page,request})=>{
  const {opened,hint,refresh,confirm,card,preview}=await oldCopies(page,request);
  await opened();
  await showPreview(page,'Стосунки: чужинець');
  await page.route('**/series/refresh',async route=>{await route.fetch();await route.abort()});
  await refresh.click();
  await confirm.click();
  await expect(card.locator('.character-layer')).toContainText('З книги 1, станом на її початок');
  await expect(hint).toBeHidden();
  await expect(preview).toHaveText('');
});

test('a prequel to review gets the settings instead of the refresh of old copies',async({page,request})=>{
  const {second_id,opened,hint,near,refresh}=await oldCopies(page,request);
  const story=await view(request,second_id);
  story.series.status.state='prequel_review';
  await page.route(`**/api/stories/${second_id}`,route=>route.fulfill({json:story}));
  await opened();
  await expect(hint.getByRole('link',{name:'Відкрити налаштування твору'})).toHaveAttribute('href',`/stories/${second_id}/settings?section=writing`);
  await expect(refresh).toBeHidden();
  await expect(near).toHaveText('У картках, які ще не поділено, додане вами поле стоїть поруч зі старим. Що зробити, сказано вгорі сторінки.');
});

for(const [title,change] of [
  ['no old copies',story=>{story.series.status.unmarked_cards=[]}],
  ['no long prose',story=>{story.long_prose=false}],
  ['no series',story=>{story.series=null}],
])test(`the characters page has no hint with ${title}`,async({page,request})=>{
  const {second_id,opened,hint,near}=await oldCopies(page,request);
  const story=await view(request,second_id);
  change(story);
  await page.route(`**/api/stories/${second_id}`,route=>route.fulfill({json:story}));
  const read=page.waitForResponse(`**/api/stories/${second_id}`);
  await opened();
  await read;
  await expect(page.locator('#characters-add')).toBeEnabled();
  await expect(hint).toBeHidden();
  await expect(near).toBeHidden();
});

test('the cards work when the state of the series cannot be read',async({page,request})=>{
  const {second_id,opened,hint,card}=await oldCopies(page,request);
  await page.route(`**/api/stories/${second_id}`,route=>route.fulfill({status:500,json:{detail:'x'}}));
  const read=page.waitForResponse(`**/api/stories/${second_id}`);
  await opened();
  await read;
  await expect(card.locator('textarea')).toBeEditable();
  await expect(hint).toBeHidden();
});

test('a book without ticks becomes independent and loses the snapshot',async({page,request})=>{
  const {third_id}=await(await request.post('/test-series-choice')).json();
  const {form,group,status,save}=await choiceForm(page,third_id);
  await group.getByLabel('Вибрані книги').check();
  await save();
  expect(await chosen(request,third_id)).toEqual([]);
  await expect(status).toHaveText('⚠ джерела змінилися: у знімку книга 2; тепер жодної книги');
  await form.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  const confirm=page.locator('dialog.app-dialog');
  await expect(confirm).toContainText('Скопійовані картки й локації залишаться.');
  await confirm.getByRole('button',{name:'Оновити з попередньої книги'}).click();
  await expect(page.locator('#notice .notice-message')).toHaveText('Знімок прибрано, книга незалежна.');
  await expect(status).toHaveText('незалежна книга');
  await expect(form.getByRole('button',{name:'Оновити з попередньої книги'})).toBeHidden();
  await form.locator('input[name="start"]').fill('Рік 1, опора 1');
  await save();
  expect(await chosen(request,third_id)).toEqual([]);
});

test('the list follows the number and the series and is hidden when there is nothing to choose',async({page,request})=>{
  const {third_id}=await(await request.post('/test-series-choice')).json();
  const {form,group}=await choiceForm(page,third_id);
  const number=form.locator('input[name="number"]'),series=form.locator('select[name="series_id"]'),own=await series.inputValue();
  await group.getByLabel('Вибрані книги').check();
  await expect(group.getByRole('checkbox')).toHaveCount(2);
  await number.fill('2');
  await expect(group.getByRole('checkbox')).toHaveCount(1);
  await number.fill('1');
  await expect(group).toBeHidden();
  await number.fill('3');
  await expect(group.getByRole('checkbox')).toHaveCount(2);
  await series.selectOption('');
  await expect(group).toBeHidden();
  await series.selectOption('__new__');
  await expect(group).toBeHidden();
  await series.selectOption(own);
  await expect(group).toBeVisible();
  await form.getByLabel('Біблія світу').check();
  await expect(group).toBeHidden();
});

test('a chosen book that is no longer earlier is named, kept by other edits and can be removed',async({page,request})=>{
  const {series_id,first_id,third_id}=await(await request.post('/test-series-choice')).json();
  const patch=async(id,data)=>{
    const response=await request.patch(`/api/stories/${id}/series`,{data:{series_id,expected_revision:(await view(request,id)).story.revision,...data}});
    expect(response.ok(),await response.text()).toBeTruthy();
  };
  await patch(third_id,{number:3,sources:[first_id]});
  await patch(first_id,{number:9});
  const {form,group,status,save}=await choiceForm(page,third_id);
  await expect(status).toHaveText('⚠ вибраних книг бракує: «Перша» (має більший номер). Поверніть книгу або зніміть позначку');
  await expect(form.getByRole('button',{name:'Оновити з попередньої книги'})).toBeHidden();
  const lost=group.getByLabel('9. Перша');
  await expect(lost).toBeChecked();
  await form.locator('input[name="number"]').fill('4');
  await save();
  expect(await chosen(request,third_id)).toEqual([first_id]);
  await lost.uncheck();
  await expect(lost).toBeDisabled();
  await save();
  expect(await chosen(request,third_id)).toEqual([]);
  await expect(group.getByRole('checkbox')).toHaveCount(1);
});

test('a book with a choice can leave the series and become its bible',async({page,request})=>{
  const {third_id}=await(await request.post('/test-series-choice')).json();
  const {form,group,save}=await choiceForm(page,third_id);
  await group.getByLabel('Вибрані книги').check();
  await save();
  const series=form.locator('select[name="series_id"]');
  await form.getByLabel('Біблія світу').check();
  await save();
  expect((await view(request,third_id)).series.bible).toBe(true);
  await series.selectOption('');
  await form.getByRole('button',{name:'Зберегти'}).click();
  await expect(page.locator('#notice')).toContainText('Серію збережено');
  await expect.poll(async()=>(await view(request,third_id)).series).toBeUndefined();
});
