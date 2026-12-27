import {test,expect} from '../../../frontend/browser-test.mjs';

// LITERARY-EDITOR: the review of the open scene from the story menu — the dialog, the run, the notes in the draft, a note
// the author deletes for good, unsaved text and a phone screen. Neutral lighthouse book.
test.use({locale:'uk-UA'});

const seed=async(request,query='')=>(await request.post('/test-literary'+query)).json();
async function openScene(page,fixture,material){
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.second_id}&material=${material}`);
  await expect(page.locator('#scene-title')).toHaveText('Вечір');
  await expect(page.locator(`#mode-tabs [data-mode="${material}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}
async function openDialog(page){
  await page.locator('#story-menu-toggle').click();
  await page.locator('#story-menu-literary').click();
  const dialog=page.locator('#literary-run-dialog');
  await expect(dialog).toBeVisible();
  return dialog;
}
// The last scene of the book offers the overview, on by default; these cases review the scene alone.
async function withoutOverview(dialog){
  await expect(dialog.locator('#literary-run-lines')).toContainText('Заплановано до 4 модельних викликів');
  await dialog.locator('#literary-run-overview').uncheck();
  await expect(dialog.locator('#literary-run-lines')).toContainText('Заплановано до 2 модельних викликів');
}
const notes=async(request,fixture)=>(await(await request.get(`/api/scenes/${fixture.second_id}/comments`)).json()).comment_set;

test('a review leaves notes in the draft, and a deleted note does not come back',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  let dialog=await openDialog(page);
  await expect(dialog.locator('#literary-run-scene')).toHaveText('2. Вечір');
  await expect(dialog.locator('#literary-run-lines')).toContainText('synthetic-literary');
  await expect(dialog.locator('#literary-run-lines')).toContainText('Без оплати провайдеру');
  await expect(dialog.locator('#literary-run-lines')).toContainText('запит буде надіслано ще раз');
  await expect(dialog.locator('#literary-run-source')).toBeHidden();
  await withoutOverview(dialog);
  await dialog.locator('#literary-run-submit').click();
  await expect(dialog).toBeHidden();
  const result=page.locator('#run-status .literary-result');
  await expect(result).toContainText('Зауваг у чернетці: 2.');
  await expect(result).toContainText('Чернетку створено з тексту прози.');
  await result.getByRole('link',{name:'Відкрити чернетку із заувагами'}).click();
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  const marks=page.locator('.rich-text-surface .ProseMirror .author-comment');
  await expect(marks).toHaveText(['Світло лягло на воду','бо було темно']);
  // The author deletes one note and saves.
  await marks.nth(1).click();
  const popup=page.locator('#author-comment-popover');
  await expect(popup.locator('textarea')).toHaveValue('Літературний редактор: Зайве пояснення\nЧитач це вже знає.');
  await popup.getByRole('button',{name:'Видалити: зауваження хибне',exact:true}).click();
  await expect(marks).toHaveCount(1);
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText('Збережено');
  // The next review reads the draft; the deleted note is only in the summary, and the open draft shows the new notes.
  const before=(await notes(request,fixture)).revision;
  dialog=await openDialog(page);
  await expect(dialog.locator('#literary-run-source')).toBeVisible();
  await expect(dialog.locator('#literary-run-draft')).toBeChecked();
  await withoutOverview(dialog);
  await dialog.locator('#literary-run-submit').click();
  await expect(result).toContainText('Зауваг у чернетці: 1.');
  await expect(result).toContainText('Місце, де ви вже відхилили заувагу');
  await expect(marks).toHaveText(['Світло лягло на воду']);
  const after=await notes(request,fixture);
  expect([after.revision,after.comments.map(comment=>comment.anchor.source_quote)]).toEqual([before+1,['Світло лягло на воду']]);
  // The draft read the new revision, so the author's next Save is not a conflict.
  await expect(page.locator('#author-general')).toBeEnabled();
  await page.locator('#author-general').fill('Мій коментар.');
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText('Збережено');
  expect((await notes(request,fixture)).general).toBe('Мій коментар.');
});

test('unsaved text blocks the start; Escape returns the focus to the menu and starts nothing',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  const editor=page.locator('.rich-text-surface .ProseMirror');
  await editor.click();await page.keyboard.type('Ще ');
  await expect(page.locator('#save-state')).toContainText('Незбережені');
  const dialog=await openDialog(page);
  await expect(dialog.locator('#literary-run-lines')).toContainText('synthetic-literary');
  await expect(dialog.locator('#literary-run-submit')).toBeDisabled();
  await expect(dialog.locator('#literary-run-reason')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(page.locator('#story-menu-toggle')).toBeFocused();
  expect((await(await request.get(`/api/stories/${fixture.story_id}/runs`)).json()).runs).toEqual([]);
});

test('the dialog fits a phone and works from the keyboard',async({page,request})=>{
  await page.setViewportSize({width:390,height:844});
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  await page.locator('#story-menu-toggle').focus();await page.keyboard.press('Enter');
  await page.locator('#story-menu-literary').focus();await page.keyboard.press('Enter');
  const dialog=page.locator('#literary-run-dialog');
  await expect(dialog.locator('#literary-run-submit')).toBeEnabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  const box=await dialog.boundingBox();
  expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(390);
  await dialog.locator('#literary-run-submit').focus();await page.keyboard.press('Enter');
  await expect(page.locator('#run-status .literary-result')).toContainText('Зауваг у чернетці: 2.');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

async function openBook(page){
  await page.locator('#story-menu-toggle').click();
  await page.locator('#story-menu-literary-book').click();
  const dialog=page.locator('#literary-run-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('#literary-run-submit')).toBeEnabled();
  return dialog;
}
const comments=async(request,id)=>(await(await request.get(`/api/scenes/${id}/comments`)).json()).comment_set?.comments||[];

test('the whole book is read by scenes with an overview, and every scene has a line',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  const dialog=await openBook(page);
  await expect(dialog.locator('#literary-run-scene')).toHaveText('Уся книга');
  await expect(dialog.locator('#literary-run-scenes')).toBeChecked();
  await expect(dialog.locator('#literary-run-overview')).toBeChecked();
  // The box stands beside its text, as in the choices above it.
  const [check,text]=[await dialog.locator('#literary-run-overview').boundingBox(),await dialog.locator('#literary-run-overview-label span').boundingBox()];
  expect(check.x+check.width).toBeLessThanOrEqual(text.x);expect(check.y).toBeLessThan(text.y+text.height);
  await expect(dialog.locator('#literary-run-lines')).toContainText('Заплановано до 6 модельних викликів');
  await dialog.locator('#literary-run-overview').uncheck();
  await expect(dialog.locator('#literary-run-lines')).toContainText('Заплановано до 4 модельних викликів');
  await dialog.locator('#literary-run-overview').check();
  await expect(dialog.locator('#literary-run-lines')).toContainText('Заплановано до 6 модельних викликів');
  await dialog.locator('#literary-run-submit').click();
  const result=page.locator('#run-status .literary-result');
  await expect(result).toContainText('Уся книга');
  await expect(result.getByRole('link')).toHaveText(['1. Ранок','2. Вечір','1. Ранок']);
  const [first,second]=[await comments(request,fixture.first_id),await comments(request,fixture.second_id)];
  expect(first.map(item=>item.anchor.source_quote)).toEqual(['Світло лягло на воду','Човен стояв біля пірса']);
  expect(second.map(item=>item.anchor.source_quote)).toEqual(['Світло лягло на воду','бо було темно']);
  await result.getByRole('link',{name:'1. Ранок'}).first().click();
  await expect(page.locator('#scene-title')).toHaveText('Ранок');
  await expect(page.locator('.rich-text-surface .ProseMirror .author-comment')).toHaveText(['Світло лягло на воду','Човен стояв біля пірса']);
});

test('only repeats need no model, and the choice of reading comes from the settings',async({page,request})=>{
  await page.setViewportSize({width:390,height:844});
  const fixture=await seed(request);
  await page.goto(`/stories/${fixture.story_id}/settings?role=literary`);
  const form=page.locator('form[data-role="literary"]');
  await expect(form.locator('[name="literary_reading"]')).toBeVisible();
  await expect(form.locator('[name="literary_reading"]')).toHaveValue('scenes');
  await form.locator('[name="literary_reading"]').selectOption('book');
  await page.locator('#settings-save').click();
  await expect.poll(async()=>(await(await request.get(`/api/stories/${fixture.story_id}/settings`)).json()).roles.literary.literary_reading).toBe('book');
  await openScene(page,fixture,'prose');
  const dialog=await openBook(page);
  await expect(dialog.locator('#literary-run-book')).toBeChecked();
  await expect(dialog.locator('#literary-run-overview-label')).toBeHidden();
  await dialog.locator('#literary-run-repeats').check();
  await expect(dialog.locator('#literary-run-lines')).toContainText('Модель не викликається');
  await expect(dialog.locator('#literary-run-reading')).toBeHidden();
  const box=await dialog.boundingBox();
  expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(390);
  await dialog.locator('#literary-run-submit').click();
  const result=page.locator('#run-status .literary-result');
  await expect(result).toContainText('Повторів у чернетці: 1.');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  expect((await comments(request,fixture.first_id)).length).toBe(0);
  expect((await comments(request,fixture.second_id)).map(item=>item.instruction)).toEqual(['Повтор: „Світло лягло на воду“ — ще в сцені 1']);
});

test('the dialog says whether the editor reads the earlier books of the series',async({page,request})=>{
  for(const [query,present,absent] of [['?series=true','Редактор читає також події попередніх книг серії.','не вмістилися'],
    ['?series=true&tight=true','Події попередніх книг не вмістилися в запит.','Редактор читає також'],['','Модель ролі','попередніх книг']]){
    const fixture=await seed(request,query);
    await openScene(page,fixture,'prose');
    const dialog=await openDialog(page);
    await withoutOverview(dialog);
    await expect(dialog.locator('#literary-run-lines')).toContainText(present);
    await expect(dialog.locator('#literary-run-lines')).not.toContainText(absent);
  }
});

test('a run stopped by reasoning links to the role, and repeating the stage finishes the review',async({page,request})=>{
  const fixture=await seed(request,'?thinking=true');
  await openScene(page,fixture,'prose');
  const dialog=await openDialog(page);
  await withoutOverview(dialog);
  await dialog.locator('#literary-run-submit').click();
  const link=page.locator('#run-status a.role-settings-link');
  await expect(link).toContainText('витратила ліміт відповіді на міркування');
  await expect(link).toHaveAttribute('href',`/stories/${fixture.story_id}/settings?role=literary`);
  await link.click();
  await expect(page.locator('form[data-role="literary"]')).toBeVisible();
  // The author changes the role, comes back and repeats the stage.
  const url=`/api/stories/${fixture.story_id}/settings`,before=await(await request.get(url)).json(),role=before.roles.literary;
  const put=await request.put(url,{data:{expected_revision:before.story.revision,role:'literary',settings:{...role,provider:{...role.provider,model:'synthetic-literary'}}}});
  expect(put.ok(),await put.text()).toBe(true);
  await openScene(page,fixture,'prose');
  await page.getByRole('button',{name:'Повторити перерваний етап'}).click();
  await page.getByRole('button',{name:'Підтвердити'}).click();
  await expect(page.locator('#run-status .literary-result')).toContainText('Зауваг у чернетці: 2.');
  await expect(link).toHaveCount(0);
});

test('another error and a warning of a run stay plain text in its card',async({page,request})=>{
  const fixture=await seed(request,'?thinking=true');
  // The same stopped run, with another error and with the role text as a warning.
  await page.route(/\/api\/runs\/[^/?]+$/,async route=>{
    const response=await route.fetch(),data=await response.json();
    await route.fulfill({response,json:{...data,run:{...data.run,error:'Матеріал не знайдено',warning:'Налаштуйте модель Белетриста'}}});
  });
  await openScene(page,fixture,'prose');
  const dialog=await openDialog(page);
  await withoutOverview(dialog);
  await dialog.locator('#literary-run-submit').click();
  await expect(page.locator('#run-status p.run-detail')).toHaveText(['Матеріал не знайдено','Налаштуйте модель Белетриста']);
  await expect(page.locator('#run-status a.role-settings-link')).toHaveCount(0);
  await page.unrouteAll({behavior:'ignoreErrors'});  // a poll of the run may still be in the route when the page closes
});
