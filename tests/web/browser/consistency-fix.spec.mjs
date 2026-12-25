import {test,expect} from '../../../frontend/browser-test.mjs';

// CONSISTENCY-FIX: «Виправити автоматично» from the row of the panel to the result: the prose comes back as a draft to
// review, the fixed brief waits for the author. Neutral stargazing book.
test.use({locale:'uk-UA'});

const seed=async(request,query='')=>(await request.post('/test-link-fix'+query)).json();
const versions=async(request,fixture)=>(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json();
const runs=async(request,fixture)=>(await(await request.get(`/api/stories/${fixture.story_id}/runs`)).json()).runs;
async function openScene(page,fixture,material){
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=${material}`);
  await expect(page.locator(`#mode-tabs [data-mode="${material}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}
const fixButton=(page,link)=>page.locator(`#scene-consistency li[data-link="${link}"] button[data-fix]`);
async function openDialog(page,link){
  await fixButton(page,link).click();
  const dialog=page.locator('#link-fix-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('#link-fix-submit')).toBeEnabled();
  return dialog;
}
const fits=dialog=>dialog.evaluate(node=>node.scrollWidth<=node.clientWidth&&node.getBoundingClientRect().right<=innerWidth);

test('the prose goes back to the draft with the remarks and is rewritten for review',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  const dialog=await openDialog(page,'prose');
  await expect(dialog.locator('#link-fix-items li')).toHaveCount(2);
  await expect(dialog.locator('#link-fix-items li').nth(1)).toContainText('піде загальною вказівкою');
  await expect(dialog.locator('#link-fix-lines')).toContainText('synthetic-rewrite');
  await expect(dialog.locator('#link-fix-lost')).toBeHidden();
  expect(await fits(dialog)).toBe(true);
  await dialog.screenshot({path:test.info().outputPath('fix-prose.png')});
  await dialog.locator('#link-fix-submit').click();
  await expect(dialog).toBeHidden();
  await expect.poll(async()=>(await runs(request,fixture)).map(run=>run.state)).toEqual(['needs_review']);
  const comments=(await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json()).comment_set;
  expect([comments.comments.map(c=>[c.anchor.display_quote,c.instruction]),comments.general])
    .toEqual([[['зорі','Ревізор: За планом Лєра бачить сузір’я']],'Ревізор: Немає дощу']);
  await openScene(page,fixture,'draft');
  await expect(page.locator('#assisted-review')).toContainText('сузір’я');
});

test('an unticked remark is not sent, and a plan changed meanwhile is shown again',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  const dialog=await openDialog(page,'prose');
  await dialog.locator('#link-fix-items input').nth(1).uncheck();
  const scene=(await versions(request,fixture)).scene;
  const saved=await request.patch(`/api/scenes/${fixture.scene_id}`,{data:{story_id:fixture.story_id,expected_revision:scene.revision,title:'Пізній вечір'}});
  expect(saved.ok()).toBeTruthy();
  await dialog.locator('#link-fix-submit').click();
  await expect(dialog.locator('#link-fix-status')).toContainText('План змінився');
  expect(await runs(request,fixture)).toEqual([]);
  await expect(dialog.locator('#link-fix-items input').nth(1)).not.toBeChecked();
  await dialog.locator('#link-fix-submit').click();
  await expect(dialog).toBeHidden();
  const comments=(await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json()).comment_set;
  expect([comments.comments.length,comments.general]).toEqual([1,'']);
});

test('cancelling keeps the focus on the panel, and unsaved text blocks the button',async({page,request})=>{
  const fixture=await seed(request);
  await openScene(page,fixture,'prose');
  const dialog=await openDialog(page,'prose');
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(page.locator('#scene-consistency')).toBeFocused();
  await page.locator('.rich-text-surface .ProseMirror').click();
  await page.keyboard.type('Нове. ');
  await expect(fixButton(page,'prose')).toBeDisabled();
  expect(await runs(request,fixture)).toEqual([]);
});

test('the fixed brief shows its changes, is rejected once and accepted the second time',async({page,request})=>{
  const fixture=await seed(request,'?link=brief');
  await openScene(page,fixture,'brief');
  const proposal=page.locator('#brief-proposal');
  const fix=async()=>{
    const dialog=await openDialog(page,'brief');
    await expect(dialog.locator('#link-fix-lines')).toContainText('Проза не зміниться');
    await dialog.locator('#link-fix-submit').click();
    await expect(dialog).toBeHidden();
    await expect(proposal).toBeVisible();
    await expect(proposal.locator('li')).toHaveText(['Біт — зміненоЛєра бачить місяцьЛєра бачить сузір’я','Обмеження — доданоБез дощу']);
  };
  await fix();
  await expect(page.locator('#workspace-primary')).toBeDisabled();
  expect(await proposal.evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
  await proposal.screenshot({path:test.info().outputPath('fix-brief.png')});
  await proposal.getByRole('button',{name:'Відхилити'}).click();
  await expect(proposal).toBeHidden();
  await expect(page.locator('#notice')).toContainText('Чинним лишилося попереднє завдання');
  await expect.poll(async()=>JSON.parse(await page.locator('#editor').inputValue()).beats[1]).toBe('Лєра бачить місяць');
  expect((await versions(request,fixture)).scene.heads.brief).toBe(fixture.brief_id);
  await fix();
  await proposal.getByRole('button',{name:'Прийняти завдання'}).click();
  await expect(proposal).toBeHidden();
  await expect(page.locator('#notice')).toContainText('Перевірити Ревізором');
  await expect(page.locator('#scene-consistency li[data-link="brief"]')).toHaveAttribute('data-state','pending');
  expect((await versions(request,fixture)).scene.heads.brief).not.toBe(fixture.brief_id);
  expect((await runs(request,fixture)).map(run=>run.state)).toEqual(['completed','completed']);
});

test('the fixed brief waits for the page to learn that its run has ended',async({page,request})=>{
  // #643: accepting completes the run, so a page still following it would show «Завершено» over the message of the acceptance.
  const fixture=await seed(request,'?link=brief');
  await openScene(page,fixture,'brief');
  // Until the test says otherwise, the page is told that the run it follows goes on; it asks again by itself.
  let told={state:'running'};
  await page.route('**/api/runs/*',async route=>{
    const response=await route.fetch(),body=await response.json();
    await route.fulfill({response,json:{...body,run:{...body.run,...told}}});
  });
  try{
    const dialog=await openDialog(page,'brief');
    await dialog.locator('#link-fix-submit').click();
    const proposal=page.locator('#brief-proposal'),accept=proposal.getByRole('button',{name:'Прийняти завдання'});
    await expect(proposal).toBeVisible();
    // The list of runs already has the end; the followed run does not.
    await expect.poll(()=>page.evaluate(async()=>{const {state}=await import('/static/editor.js');
      return [state.workspaceRun?.state,state.workspaceRuns?.map(run=>run.state)]})).toEqual(['running',['needs_review']]);
    await expect(accept).toBeDisabled();
    await expect(proposal.getByRole('button',{name:'Відхилити'})).toBeDisabled();
    told={};
    await expect(accept).toBeEnabled();
    await accept.click();
    await expect(proposal).toBeHidden();
    await expect(page.locator('#notice')).toContainText('Перевірити Ревізором');
    expect((await runs(request,fixture)).map(run=>run.state)).toEqual(['completed']);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('«Пишу сам» offers no fix of the prose',async({page,request})=>{
  const fixture=await seed(request,'?author=true');
  await openScene(page,fixture,'prose');
  await expect(page.locator('#scene-consistency li[data-link="prose"]')).toHaveAttribute('data-state','discrepancy');
  await expect(fixButton(page,'prose')).toHaveCount(0);
});

test.describe('in English',()=>{
  test.use({locale:'en-US'});
  test('the dialog is in the language of the interface',async({page,request})=>{
    const fixture=await seed(request);
    await openScene(page,fixture,'prose');
    await expect(fixButton(page,'prose')).toHaveText('Fix automatically');
    const dialog=await openDialog(page,'prose');
    await expect(dialog).toContainText('Untick those you disagree with');
    await expect(dialog.locator('#link-fix-lines')).toContainText('The new draft will wait for your review.');
  });
});
