import {test,expect} from '../../../frontend/browser-test.mjs';

// LITERARY-EDITOR: the review of the open scene from the story menu — the dialog, the run, the notes in the draft, a note
// the author deletes for good, unsaved text and a phone screen. Neutral lighthouse book.
test.use({locale:'uk-UA'});

const seed=async request=>(await request.post('/test-literary')).json();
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
const notes=async(request,fixture)=>(await(await request.get(`/api/scenes/${fixture.second_id}/comments`)).json()).comment_set;

test('a review leaves notes in the draft, and a deleted note does not come back',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  let dialog=await openDialog(page);
  await expect(dialog.locator('#literary-run-scene')).toHaveText('2. Вечір');
  await expect(dialog.locator('#literary-run-lines')).toContainText('synthetic-literary');
  await expect(dialog.locator('#literary-run-lines')).toContainText('Без оплати провайдеру');
  await expect(dialog.locator('#literary-run-source')).toBeHidden();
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
  await popup.getByRole('button',{name:'Видалити',exact:false}).click();
  await expect(marks).toHaveCount(1);
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText('Збережено');
  // The next review reads the draft; the deleted note is only in the summary, and the open draft shows the new notes.
  const before=(await notes(request,fixture)).revision;
  dialog=await openDialog(page);
  await expect(dialog.locator('#literary-run-source')).toBeVisible();
  await expect(dialog.locator('#literary-run-draft')).toBeChecked();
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
