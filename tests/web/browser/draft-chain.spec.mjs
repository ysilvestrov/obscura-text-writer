import {test,expect,materialReady} from '../../../frontend/browser-test.mjs';

// DRAFT-CHAIN: «Чернетка з вичиткою» from the menu of the brief step to the finished text on «Чернетка»; a refusal, a stop
// that goes on, «Стоп» for good. Neutral park story, local models.
test.use({locale:'uk-UA'});
const FINAL='Лєра йшла алеєю.\n\nЛіхтарі ледь блимали. Вона не поспішала додому.';
const EDITED='Лєра йшла алеєю.\n\nЛіхтарі горіли. Вона не поспішала додому.';

const seed=async(request,query='')=>(await request.post('/test-draft-chain'+query)).json();
const toggle=page=>page.locator('#workspace-draft-variant');
const item=page=>page.locator('#draft-chain-open');
const dialog=page=>page.locator('#draft-chain-dialog');
const row=page=>page.locator('#run-status');
const goOn=page=>page.getByRole('button',{name:'Продовжити вичитку'});
async function openBrief(page,f){
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=brief`);
  await expect(page.locator('#workspace-primary')).toBeEnabled();
}
async function openDialog(page){
  await toggle(page).click();await item(page).click();
  await expect(dialog(page)).toBeVisible();
}
async function begin(page){
  await openDialog(page);
  await page.locator('#draft-chain-submit').click();
  await expect(dialog(page)).toBeHidden();
}
async function headText(request,f,head){
  const {scene}=await(await request.get(`/api/scenes/${f.scene_id}/versions`)).json();
  return (await(await request.get('/api/versions/'+scene.heads[head])).json()).text;
}

test('one action leads to the finished draft',async({page,request})=>{
  const f=await seed(request,'?prose=true');
  await openBrief(page,f);
  // Keyboard: the action is the last stop of the menu, and the remembered choice stays «Чернетка».
  await toggle(page).focus();await page.keyboard.press('Enter');await page.keyboard.press('End');
  await expect(item(page)).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page)).toHaveAccessibleName('Чернетка з вичиткою');
  await expect(page.locator('#draft-chain-scene')).toHaveText('Сцена 1: Ліхтарі');
  const lines=page.locator('#draft-chain-lines p');
  await expect(lines.nth(0)).toHaveText('1. Белетрист пише чернетку: local / chain-writer');
  await expect(lines.nth(3)).toHaveText('4. Белетрист переписує за зауваженнями, усі зміни приймаються в чернетку: local / chain-writer');
  await expect(page.locator('#draft-chain-lines')).toContainText('Прозу сцени замінить версія після Стиліста.');
  const box=await dialog(page).boundingBox(),view=page.viewportSize();
  expect([box.x>=0,box.x+box.width<=view.width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)]).toEqual([true,true,true]);
  await page.locator('#draft-chain-submit').click();
  await expect(row(page)).toContainText('Чернетка з вичиткою готова. Зауваг, переданих на переписування: 1.');
  await expect(row(page)).toContainText('Чернетка з вичиткою: крок 4 із 4');
  await materialReady(page,'draft');
  await expect(page.locator('.rich-text-surface')).toContainText('Ліхтарі ледь блимали.');
  await expect(toggle(page)).toBeHidden();
  expect([await headText(request,f,'draft'),await headText(request,f,'prose')]).toEqual([FINAL,EDITED]);
  // The note without a place stays readable, and the accepted rewrite names who accepted it.
  await expect(row(page)).toContainText('Чуже місце');
  await expect(page.locator('#assisted-review [data-review-auto]')).toHaveText('Прийнято автоматично');
  await page.locator('#mode-tabs [data-mode="brief"]').click();await materialReady(page,'brief');
  await expect(toggle(page)).toHaveAccessibleName('Варіант чернетки: Чернетка');
});

test('without notes the draft takes the text the Copyeditor left',async({page,request})=>{
  const f=await seed(request,'?literary=chain-silent');
  await openBrief(page,f);await begin(page);
  await expect(row(page)).toContainText('Зауваг не було, тож у чернетці текст після Стиліста.');
  await materialReady(page,'draft');
  expect(await headText(request,f,'draft')).toBe(EDITED);
});

test('a review that failed is continued to the end',async({page,request})=>{
  const f=await seed(request,'?literary=chain-unusable');
  await openBrief(page,f);await begin(page);
  await expect(row(page)).toContainText('Чернетка з вичиткою зупинилася: Відповідь Літературного редактора не відповідає схемі');
  await expect(page.getByRole('button',{name:'Повторити перерваний етап'})).toBeHidden();
  await request.post(`/test-draft-chain/role?story_id=${f.story_id}&role=literary&model=chain-literary`);
  await page.reload();
  await goOn(page).click();
  await expect(dialog(page)).toHaveAccessibleName('Продовжити вичитку');
  await expect(page.locator('#draft-chain-lines p').nth(0)).toHaveText('3. Літературний редактор лишає зауваги: local / chain-literary');
  await expect(page.locator('#draft-chain-lines')).toContainText('Крок 3 буде виконано й оплачено ще раз.');
  await page.locator('#draft-chain-submit').click();
  await expect(row(page)).toContainText('Чернетка з вичиткою готова.');
  await expect(goOn(page)).toBeHidden();
  expect(await headText(request,f,'draft')).toBe(FINAL);
});

test('«Скасувати» ends the chain for good',async({page,request})=>{
  const f=await seed(request,'?editor=synthetic-slow');
  await openBrief(page,f);await begin(page);
  await expect(row(page)).toContainText('Чернетка з вичиткою: крок 2 із 4');
  // A second chain waits: the item says why.
  await expect(item(page)).toHaveAttribute('aria-disabled','true');
  await expect(item(page)).toHaveAttribute('title','Дочекайтеся поточного запуску');
  await page.locator('#run-actions').getByRole('button',{name:'Скасувати'}).click();
  await expect(row(page)).toContainText('Клієнт завершив скасування');
  await expect(goOn(page)).toBeHidden();
  const {runs}=await(await request.get(`/api/stories/${f.story_id}/runs`)).json();
  expect(runs.map(run=>run.state)).toEqual(['completed','cancelled']);
});

test('a refusal names its reason and starts nothing',async({page,request})=>{
  const f=await seed(request);
  await request.post(`/test-draft-chain/role?story_id=${f.story_id}&role=editor&model=%20`);
  await openBrief(page,f);await openDialog(page);
  await expect(page.locator('#draft-chain-reason')).toContainText('Роль не налаштовано: editor');
  await expect(page.locator('#draft-chain-submit')).toBeDisabled();
  await page.keyboard.press('Escape');
  await expect(dialog(page)).toBeHidden();
  expect((await(await request.get(`/api/stories/${f.story_id}/runs`)).json()).runs).toEqual([]);
});
