import {test,expect} from '../../../frontend/browser-test.mjs';

// LIBRARY-CARDS in the browser: words and marks arrive after the page, one failure stays on its card, the whole card is
// a link next to the trash button, the texts follow a live language switch (neutral texts).
test.use({locale:'uk-UA'});
const NBSP=/[\u00a0\u202f]/g;
const PNG=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==','base64');

const story=async(request,title,data={})=>(await(await request.post('/api/stories',{data:{title,...data}})).json());
const cardOf=(page,id)=>page.locator(`[data-story-card="${id}"]`);
const words=async card=>(await card.locator('.card-words').textContent()).replace(NBSP,' ');
const answer=(page,cards)=>page.route('**/api/library/cards',route=>route.fulfill({json:{cards}}));
const mark=(card,name)=>card.locator(`[data-mark="${name}"]`);
async function withCover(request,id){
  const asset=await(await request.post(`/api/stories/${id}/publication/cover`,{multipart:{file:{name:'c.png',mimeType:'image/png',buffer:PNG}}})).json();
  const {card}=await(await request.get(`/api/stories/${id}/publication`)).json();
  const {story_id,revision,...data}=card;
  const saved=await request.put(`/api/stories/${id}/publication`,{data:{data:{...data,cover_id:asset.id},expected_revision:revision,expected_signature_revisions:{}}});
  expect(saved.ok(),await saved.text()).toBeTruthy();
}

test('words and marks arrive after the page and the card keeps its height',async({page,request})=>{
  const item=await story(request,'Маяк на розі',{target_words:15000});
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/library/cards',async route=>{await held;await route.fulfill({json:{cards:[{story_id:item.id,words:12700,complete:true,valid:false}]}})});
  await page.goto('/');
  const card=cardOf(page,item.id);
  await expect.poll(()=>words(card)).toBe('… / 15 000 слів');
  await expect(mark(card,'complete')).toHaveAttribute('title','Рахуємо…');
  await expect(mark(card,'published')).toHaveAttribute('title','Не опубліковано в бібліотеці');
  const before=(await card.boundingBox()).height;
  release();
  await expect.poll(()=>words(card)).toBe('12 700 / 15 000 слів');
  await expect(mark(card,'complete')).toHaveClass('card-mark card-mark-complete is-on');
  await expect(mark(card,'complete')).toHaveAttribute('title','Завершено: усі сцени мають затверджену прозу');
  await expect(mark(card,'valid')).toHaveClass('card-mark card-mark-valid');
  await expect(mark(card,'valid')).toHaveAttribute('aria-label','Ще не валідна: немає прози або є неперевірені зв’язки');
  expect((await card.boundingBox()).height).toBe(before);
  await page.locator('[data-ui-locale="en"]').click();
  expect(await words(card)).toBe('12,700 / 15,000 words');
  await expect(mark(card,'complete')).toHaveAttribute('title','Complete: every scene has approved prose');
  await expect(card.locator('.card-trash')).toHaveAttribute('title','Move to trash');
});

test('the bar stops at the target while the text keeps the real number',async({page,request})=>{
  const item=await story(request,'Понад ціль',{target_words:10000});
  await answer(page,[{story_id:item.id,words:12000,complete:true,valid:true}]);
  await page.goto('/');
  const card=cardOf(page,item.id);
  await expect.poll(()=>words(card)).toBe('12 000 / 10 000 слів');
  expect(await card.locator('.card-bar > span').evaluate(bar=>bar.style.width)).toBe('100%');
});

test('one unreadable book keeps the others counted',async({page,request})=>{
  const broken=await story(request,'Пошкоджена'),whole=await story(request,'Ціла');
  await answer(page,[{story_id:broken.id,error:true},{story_id:whole.id,words:7000,complete:true,valid:true}]);
  await page.goto('/');
  await expect.poll(()=>words(cardOf(page,broken.id))).toBe('— / 7 000 слів');
  await expect(mark(cardOf(page,broken.id),'valid')).toHaveAttribute('title','Не вдалося порахувати');
  await expect.poll(()=>words(cardOf(page,whole.id))).toBe('7 000 / 7 000 слів');
});

test('a failed request leaves the cards usable',async({page,request})=>{
  const item=await story(request,'Без підрахунку');
  await page.route('**/api/library/cards',route=>route.fulfill({status:500,json:{error:'збій'}}));
  await page.goto('/');
  await expect.poll(()=>words(cardOf(page,item.id))).toBe('— / 7 000 слів');
  await cardOf(page,item.id).locator('.card-link').click();
  await expect(page).toHaveURL(new RegExp(`/stories/${item.id}`));
});

test('the empty corner of a card and a mark open the book, the trash button does not',async({page,request})=>{
  const item=await story(request,'Клікабельна');
  await page.goto('/');
  const card=cardOf(page,item.id),box=await card.boundingBox();
  await card.click({position:{x:6,y:box.height-6}});
  await expect(page).toHaveURL(new RegExp(`/stories/${item.id}`));
  await page.goto('/');
  await mark(card,'valid').click();
  await expect(page).toHaveURL(new RegExp(`/stories/${item.id}`));
  await page.goto('/');
  await card.getByRole('button',{name:'У кошик'}).click();
  await expect(page.locator('dialog[open]')).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
});

test('the link is named by the title, described by the state, and Tab reaches the trash button next',async({page,request})=>{
  const item=await story(request,'Ключ під килимком');
  await answer(page,[{story_id:item.id,words:3500,complete:false,valid:true}]);
  await page.goto('/');
  const card=cardOf(page,item.id),link=card.locator('.card-link');
  await expect.poll(()=>words(card)).toBe('3 500 / 7 000 слів');
  await expect(link).toHaveAccessibleName('Ключ під килимком');
  await expect(link).toHaveAccessibleDescription(/слів Не опубліковано в бібліотеці Не завершено: не всі сцени мають затверджену прозу Книга валідна: неперевірених зв’язків немає$/);
  await link.focus();await page.keyboard.press('Tab');
  await expect(card.locator('.card-trash')).toBeFocused();
});

test('a cover stands left of the title; a cover that does not load leaves no gap',async({page,request})=>{
  const item=await story(request,'Довга назва книги, яка мусить перенестися й не зайти під кошик');
  await withCover(request,item.id);
  await page.goto('/');
  const card=cardOf(page,item.id),cover=card.locator('.card-cover');
  await cover.scrollIntoViewIfNeeded();
  const [image,title,trash]=await Promise.all([cover,card.locator('h2'),card.locator('.card-trash')].map(part=>part.boundingBox()));
  expect([image.width,image.height]).toEqual([72,108]);
  expect(title.x).toBeGreaterThan(image.x+image.width);
  expect(title.x+title.width).toBeLessThanOrEqual(trash.x);
  await page.route('**/publication/covers/**',route=>route.fulfill({status:404,body:''}));
  await page.reload();
  await expect(cover).toHaveCount(0);
  await expect(card.locator('.card-link')).toHaveClass('card-link');
});

test('a page restored by Back is loaded again',async({page,request})=>{
  await story(request,'Повернення');
  await page.goto('/');
  const loaded=page.waitForEvent('load');
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
  await loaded;
});

test('the books of no series are the last group',async({page,request})=>{
  const series=await(await request.post('/api/series',{data:{title:`Сага карток ${Date.now()}`}})).json();
  const inside=await story(request,'Книга саги'),alone=await story(request,'Окрема книга');
  const joined=await request.patch(`/api/stories/${inside.id}/series`,{data:{series_id:series.id,number:1,expected_revision:inside.revision}});
  expect(joined.ok(),await joined.text()).toBeTruthy();
  await page.goto('/');
  const last=page.locator('.library-series').last();
  await expect(last.locator('h2').first()).toHaveText('Без серії');
  await expect(last.locator(`[data-story-card="${alone.id}"]`)).toHaveCount(1);
  await page.locator('[data-ui-locale="en"]').click();
  await expect(last.locator('h2').first()).toHaveText('No series');
});
