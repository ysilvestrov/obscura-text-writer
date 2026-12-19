import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});

// R20-WORKSPACE-ICONS: the stage toolbar shows icons; the primary button an icon and one short word, its full name in aria-label/title.
const primary=page=>page.locator('#workspace-primary');
const icon=page=>page.locator('#workspace-primary .primary-icon');
const width=async page=>(await primary(page).boundingBox()).width;

test('the plan action keeps one word and one width across first run, new version and unsaved new version',async({page,request})=>{
  const first=await(await request.post('/test-fixture')).json();  // no brief yet
  await page.goto(`/stories/${first.story_id}?scene=${first.scene_id}&material=plan`);
  await expect(primary(page)).toHaveAccessibleName('Зберегти й створити завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-clipboard-list');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  const w1=await width(page);

  const again=await(await request.post('/test-draft-writer')).json();  // the brief exists
  await page.goto(`/stories/${again.story_id}?scene=${again.scene_id}&material=plan`);
  await expect(primary(page)).toHaveAccessibleName('Створити новий варіант завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-refresh-cw');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  const w2=await width(page);

  const editor=page.locator('#editor');
  await expect(editor).toBeEditable();await editor.fill('Лєра йде парком до ставка.');
  await expect(primary(page)).toHaveAccessibleName('Зберегти й створити новий варіант завдання');
  await expect(primary(page)).toHaveText('Завдання');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-refresh-cw');
  await expect(primary(page)).toHaveClass(/has-unsaved/);
  await expect(primary(page)).toHaveAttribute('title',/^Зберегти й створити новий варіант завдання(\n|$)/);
  const w3=await width(page);
  expect([w2,w3]).toEqual([w1,w1]);
});

test('switching the interface to English redraws the word, the name and the title',async({page,request})=>{
  const f=await(await request.post('/test-draft-writer')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=plan`);
  await expect(primary(page)).toHaveText('Завдання');
  await page.evaluate(async()=>{const i=await import('/static/i18n.js');i.setLocale('en')});
  await expect(primary(page)).toHaveText('Brief');
  await expect(primary(page)).toHaveAccessibleName(/^Create a new/);
  await expect(primary(page)).toHaveAttribute('title',/^Create a new/);
});

test('a pending run turns the primary button into Stop with the x icon and no dot',async({page,request})=>{
  const f=await(await request.post('/test-editor-no-changes')).json();
  let release,posted;const gate=new Promise(resolve=>release=resolve),sent=new Promise(resolve=>posted=resolve);
  await page.route('**/api/runs',async route=>{
    if(route.request().method()!=='POST')return route.continue();
    posted();await gate;await route.fulfill({status:503,json:{detail:'Synthetic dispatch captured; no model called'}});
  });
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(primary(page)).toBeEnabled();await primary(page).click();await sent;
  await expect(primary(page)).toHaveText('Зупинити');
  await expect(primary(page)).toHaveAccessibleName('Зупинити');
  await expect(icon(page)).toHaveClass('icon primary-icon icon-x');
  await expect(primary(page)).not.toHaveClass(/has-unsaved/);
  release();
});
