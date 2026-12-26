import {test,expect} from '../../../frontend/browser-test.mjs';

// STORY-TIME-S07 in the browser: the note above the scene plan whose «Початок:» line is filled but not read (#649).
const UK='Час сцени не розпізнано: «день 2, 17;30». Напишіть, наприклад, «день 2, 17:30», «14.11.2025, 16:00» або «невідомо».';
async function openScene(page,request,beats){
  const {story_id}=await(await request.post('/test-fixture')).json();
  const scene=await(await request.post(`/api/stories/${story_id}/scenes`,{data:{title:'Озеро',beats}})).json();
  await page.goto(`/stories/${story_id}?scene=${scene.id}&material=plan`);
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('#editor')).toHaveValue(beats);
  return {hint:page.locator('#plan-start-hint'),editor:page.locator('#editor')};
}
async function openTab(page,mode){
  await page.locator(`#mode-tabs [data-mode="${mode}"]`).click();
  await expect(page.locator(`#mode-tabs [data-mode="${mode}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}

test.describe('Ukrainian',()=>{
  test.use({locale:'uk-UA'});
  test('an unread time is named on the Plan tab until a corrected plan is saved',async({page,request})=>{
    const {hint,editor}=await openScene(page,request,'Початок: день 2, 17;30\nДії: Лєра йде до озера.');
    await expect(hint).toBeVisible();await expect(hint).toHaveText(UK);
    await page.screenshot({path:test.info().outputPath('plan-start-hint.png')});
    await page.locator('[data-ui-locale="en"]').click();
    await expect(hint).toContainText('The scene time was not recognised: “день 2, 17;30”.');
    await page.locator('[data-ui-locale="uk"]').click();
    await expect(hint).toHaveText(UK);
    await openTab(page,'draft');await expect(hint).toBeHidden();
    await openTab(page,'plan');await expect(hint).toHaveText(UK);
    await editor.fill('Початок: 2025-11-14\nДії: Лєра йде до озера.');
    await expect(hint).toBeVisible();
    await page.locator('#save-text').click();
    await expect(hint).toBeHidden();
  });

  test('a saved mistake brings the note, and its text is shown as text',async({page,request})=>{
    const {hint,editor}=await openScene(page,request,'Початок:\nДії: Лєра йде до озера.');
    await expect(hint).toBeHidden();
    await editor.fill('Початок: <b>ранок</b>');
    await page.locator('#save-text').click();
    await expect(hint).toContainText('«<b>ранок</b>»');
    await expect(hint.locator('b')).toHaveCount(0);
  });
});

test.describe('English',()=>{
  test.use({locale:'en-US'});
  test('the note is in the interface language',async({page,request})=>{
    const {hint}=await openScene(page,request,'Start: day 2, evening');
    await expect(hint).toHaveText('The scene time was not recognised: “day 2, evening”. Write, for example, “day 2, 17:30”, “14.11.2025, 16:00” or “unknown”.');
  });
});
