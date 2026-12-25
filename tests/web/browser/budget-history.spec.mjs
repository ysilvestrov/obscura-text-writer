import {test,expect} from '../../../frontend/browser-test.mjs';

test.use({locale:'uk-UA',permissions:['clipboard-read','clipboard-write']});
// BUDGET-HISTORY: spending by scene, the calls of a scene, the copy and the manual check of a lost call.
async function open(page,request,query=''){
  const {story_id}=await(await request.post('/test-budget-history'+query)).json();
  await page.goto(`/stories/${story_id}/settings?section=budget`);
  await page.locator('.budget-history > summary').click();
  return page.locator('.budget-history');
}
test('scenes show their spending and expand into calls',async({page,request},info)=>{
  const history=await open(page,request),first=history.locator('.budget-scene').first();
  await expect(first.locator('th,td')).toHaveText(['1. Перша <b>сцена</b>','2','1 · $0,00216','0','$0,0024','$0,00336','$0']);
  await expect(history.locator('tfoot').locator('th,td')).toHaveText(['Усього за твір','4','1 · $0,00216','2 · $0,006','$0,0024 (без 2 викл.)','$0,00336','$0,006']);
  const toggle=first.getByRole('button'),calls=history.locator('.budget-scene-detail').first();
  await expect(toggle).toHaveAttribute('aria-expanded','false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded','true');
  await expect(calls.locator('tbody tr')).toHaveCount(2);
  await expect(calls.locator('tbody tr').first().locator('td').nth(6)).toHaveText('×1,8');
  await expect(calls.locator('tbody tr').first().locator('td').nth(7)).toHaveText('готово, повторно');
  await page.screenshot({path:info.outputPath('history.png'),fullPage:true});
  // On a wide screen every column fits; a narrow one scrolls inside the box and never widens the page.
  const [inner,outer]=await history.locator('.budget-history-wrap').evaluate(box=>[box.scrollWidth,box.clientWidth]);
  expect(inner>outer).toBe(info.project.name==='mobile');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth)).toBe(0);
  await toggle.click();
  await expect(calls).toBeHidden();
});
test('the whole table is copied although no scene is expanded',async({page,request})=>{
  const history=await open(page,request);
  await history.locator('.copy-calls').click();
  await expect(page.locator('#notice')).toContainText('Усі виклики твору скопійовано');
  const lines=(await page.evaluate(()=>navigator.clipboard.readText())).split(/\r?\n/);
  expect(lines).toHaveLength(5);
  expect(lines.map(line=>line.split('\t').length)).toEqual([13,13,13,13,13]);
});
test('a checked call leaves the draft of another check in place',async({page,request})=>{
  const history=await open(page,request),items=history.locator('.budget-checks li');
  await expect(items).toHaveCount(2);
  await expect(items.nth(0).locator('form')).toBeHidden();
  for(const index of [0,1])await items.nth(index).locator('summary').click();
  await items.nth(1).locator('[name=source]').fill('чернетка джерела');
  await items.nth(0).locator('[name=amount_usd]').fill('0.001');
  await items.nth(0).locator('[name=source]').fill('кабінет провайдера');
  await items.nth(0).getByRole('button').click();
  await expect(items).toHaveCount(1);
  await expect(items.locator('[name=source]')).toHaveValue('чернетка джерела');
  await expect(history.locator('tfoot').locator('td').nth(4)).toHaveText('$0,00436');
  await expect(history.locator('tfoot').locator('td').nth(5)).toHaveText('$0,003');
});
test('calls of an active run wait without a form',async({page,request})=>{
  const history=await open(page,request,'?running=true');
  await expect(history.locator('.budget-checks li')).toHaveCount(2);
  await expect(history.locator('.budget-checks form')).toHaveCount(0);
  await expect(history.locator('.budget-checks li').first()).toContainText('Звірка стане доступною після завершення запуску.');
});
test('a story without calls says so',async({page,request})=>{
  const {story_id}=await(await request.post('/test-unrated')).json();
  await page.goto(`/stories/${story_id}/settings?section=budget`);
  await page.locator('.budget-history > summary').click();
  await expect(page.locator('.budget-history-body')).toHaveText('Облік нових викликів ще порожній.');
  await expect(page.locator('.copy-calls')).toBeDisabled();
});
