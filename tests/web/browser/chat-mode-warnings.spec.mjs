import {test,expect} from '../../../frontend/browser-test.mjs';

// WRITING-MODE-S11: a book the chat writes, with no Obscura roles, shows the chat path instead of role and model warnings;
// a «Пише Obscura» book keeps them, and a chat book with roles keeps its model line.
const CHAT_UK='Цей крок виконує чат через MCP.',ROLE_UK='Щоб запускати його тут моделлю Obscura, налаштуйте роль у налаштуваннях твору.';
const CHAT_EN='The chat does this step through MCP.',ROLE_EN='To run it here with an Obscura model, set up the role in the story settings.';
// Visible text only: the Inspector (audit) keeps «Роль не налаштовано: Ревізор» in every mode.
const NOISE=/(Роль не налаштовано|Role is not configured): (planner|writer|editor|memory)|Модель і кількість викликів: невідомо|Model and call count: unknown/;
const visible=page=>page.locator('#workspace').evaluate(node=>node.innerText);

test('a chat book without roles shows the chat path, not role or model warnings',async({page,request})=>{
  const f=await(await request.post('/test-author-mode?mode=chat')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await page.locator('[data-ui-locale="uk"]').click();
  const hint=page.locator('#workspace-hint'),telemetry=page.locator('#workspace-telemetry'),primary=page.locator('#workspace-primary');
  await expect(hint).toHaveText(CHAT_UK);
  await expect(page.locator('#workspace-hint-info')).toHaveText(ROLE_UK);
  await expect(primary).toHaveAttribute('title',`Створити новий варіант завдання\n${CHAT_UK} ${ROLE_UK}`);
  await expect(telemetry).toBeHidden();
  await expect(primary).toBeDisabled();
  expect(await visible(page)).not.toMatch(NOISE);
  await page.locator('[data-ui-locale="en"]').click();
  await expect(hint).toHaveText(CHAT_EN);
  await expect(page.locator('#workspace-hint-info')).toHaveText(ROLE_EN);
  expect(await visible(page)).not.toMatch(NOISE);
  for(const mode of ['brief','draft','prose']){
    await page.locator(`#mode-tabs [data-mode="${mode}"]`).click();
    await expect(hint).toHaveText(CHAT_EN);
    await expect(telemetry).toBeHidden();
    expect(await visible(page)).not.toMatch(NOISE);
  }
  // the draft tab offers no rewrite by an unset writer model, so no «model unknown» line there either
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(page.locator('#assisted-writing')).toBeHidden();
  await expect(page.locator('.rewrite-telemetry')).toBeHidden();
});

test('a «Пише Obscura» book without roles keeps the role and model warnings',async({page,request})=>{
  const f=await(await request.post('/test-author-mode?mode=obscura')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(page.locator('#workspace-hint')).toHaveText('Роль не налаштовано: planner');
  await expect(page.locator('#workspace-telemetry')).toHaveText('Модель і кількість викликів: невідомо');
  await expect(page.locator('#workspace-primary')).toBeDisabled();
});

test('a chat book with roles keeps its model line and action',async({page,request})=>{
  const f=await(await request.post('/test-author-mode?mode=chat&roles=true')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(page.locator('#workspace-telemetry')).toContainText('synthetic-planner');
  await expect(page.locator('#workspace-hint')).not.toHaveText(CHAT_UK);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(page.locator('#assisted-writing')).toBeVisible();
});

test('a chat book without roles hides the unknown model line for another refusal too',async({page,request})=>{
  const f=await(await request.post('/test-author-mode?mode=chat')).json();
  // e.g. the memory of the previous scene is still to be carried: refused before the roles are checked, so no missing_role
  await page.route('**/readiness?*',async route=>{const response=await route.fetch(),data=await response.json();
    for(const op of Object.values(data.operations||{})){op.ready=false;op.roles={};op.reason='Synthetic refusal';delete op.missing_role}
    await route.fulfill({response,json:data})});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await expect(page.locator('#workspace-hint')).toHaveText('Synthetic refusal');
  await expect(page.locator('#workspace-telemetry')).toBeHidden();
  await page.unrouteAll({behavior:'ignoreErrors'});
});
