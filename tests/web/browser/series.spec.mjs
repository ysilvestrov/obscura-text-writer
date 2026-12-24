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
  await page.goto(`/stories/${second_id}/settings`);
  if(test.info().project.name==='mobile')await page.locator('#settings-section-mobile').selectOption('writing');
  else await page.locator('[data-settings-nav="writing"]').click();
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
