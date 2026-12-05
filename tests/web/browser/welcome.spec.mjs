import {test,expect} from '../../../frontend/browser-test.mjs';

// ONBOARDING-WIZARD steps 1–4 in the browser: the way, the OpenRouter key, the bundle with its budget and the writing mode.
// The fixture's fake OpenRouter accepts «sk-or-v1-good» and refuses anything else; nothing reaches the network.
test.use({locale:'uk-UA'});
test.describe.configure({mode:'serial'});

const reset=(request,body={})=>request.post('/test-welcome',{data:{open:true,...body}});
test.afterEach(async({request})=>{await reset(request,{open:false})});  // every other spec expects a closed wizard, no route

async function noSideScroll(page){
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
}
async function toBundle(page){
  await page.goto('/welcome');
  await page.locator('#welcome-way-openrouter').click();
  await expect(page.locator('#welcome-key')).toBeVisible();
  await page.locator('#welcome-key-input').fill('sk-or-v1-good');
  await page.locator('#welcome-key-check').click();
  await expect(page.locator('#welcome-key-result')).toHaveText(/Ключ працює/);
  await page.locator('#welcome-key-next').click();
  await expect(page.locator('#welcome-bundle')).toBeVisible();
  await expect(page.locator('#welcome-bundles .welcome-card')).toHaveCount(3);
}

test('the wizard opens at the way; Claude and ChatGPT are «скоро»',async({page,request})=>{
  await reset(request);
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','way');
  await expect(page.locator('#welcome-way')).toBeVisible();
  await expect(page.locator('#welcome-way-openrouter')).toBeEnabled();
  for(const id of ['#welcome-way-claude','#welcome-way-chatgpt']){
    await expect(page.locator(id)).toBeDisabled();
    await expect(page.locator(id)).toContainText('скоро');
  }
  await noSideScroll(page);
});

test('a wrong key is refused and not saved; the right one leads to the bundle',async({page,request})=>{
  await reset(request);
  await page.goto('/welcome');
  await page.locator('#welcome-way-openrouter').click();
  await page.locator('#welcome-key-input').fill('sk-or-v1-wrong');
  await page.locator('#welcome-key-check').click();
  await expect(page.locator('#welcome-key-result')).toHaveText(/Ключ не підходить/);
  await expect(page.locator('#welcome-key-next')).toBeHidden();
  expect((await (await request.get('/api/onboarding/state')).json()).key.present).toBe(false);
  await page.locator('#welcome-key-input').fill('sk-or-v1-good');
  await page.locator('#welcome-key-check').click();
  await expect(page.locator('#welcome-key-result')).toHaveText(/Ключ працює/);
  await page.locator('#welcome-key-next').click();
  await expect(page.locator('#welcome-bundle')).toBeVisible();
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','bundle');
  await noSideScroll(page);
});

test('a key from .env has no «Замінити»',async({page,request})=>{
  await reset(request,{env_key:'sk-or-v1-good'});
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','way');  // the way comes first even with a key
  await page.locator('#welcome-way-openrouter').click();
  await expect(page.locator('#welcome-key-env')).toBeVisible();
  await expect(page.locator('#welcome-key-replace')).toBeHidden();
  await expect(page.locator('#welcome-key-input')).toBeHidden();
  await page.locator('#welcome-key-check').click();
  await expect(page.locator('#welcome-key-result')).toHaveText(/Ключ працює/);
});

test('bundle + budget 3/0.5 + «Пишу сам» → a route in author mode, then the manuscript step',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  await page.locator('#welcome-bundles input[value="balanced"]').check();
  await page.locator('#welcome-budget-story').fill('3');
  await page.locator('#welcome-budget-run').fill('0.5');
  await page.locator('#welcome-bundle-next').click();
  await expect(page.locator('#welcome-mode')).toBeVisible();
  await page.locator('input[name="welcome-mode"][value="author"]').check();
  const sent=page.waitForRequest(req=>req.method()==='PUT'&&req.url().endsWith('/api/onboarding/route'));
  await page.locator('#welcome-mode-next').click();
  expect((await sent).postDataJSON()).toEqual({bundle_id:'balanced',budget_limit_usd:'3',run_limit_usd:'0.5',
    writing_mode:'author',expected_revision:null});
  // The fixture library has books: the page offers the route for them before moving on.
  await expect(page.locator('#welcome-apply-all')).toBeVisible();
  await page.locator('#welcome-apply-all-next').click();
  await expect(page.locator('#welcome-manuscript')).toBeVisible();
  const route=(await (await request.get('/api/onboarding/route')).json());
  expect(route).toMatchObject({bundle_id:'balanced',writing_mode:'author',budget_limit_usd:'3',run_limit_usd:'0.5'});
  await noSideScroll(page);
});

test('a run limit above the story limit disables «Далі» with an explanation',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  await page.locator('#welcome-bundles input[value="cheap"]').check();
  await page.locator('#welcome-budget-story').fill('1');
  await page.locator('#welcome-budget-run').fill('2');
  await expect(page.locator('#welcome-bundle-next')).toBeDisabled();
  await expect(page.locator('#welcome-budget-hint')).toHaveText(/не може бути більшим/);
  await page.locator('#welcome-budget-run').fill('1');
  await expect(page.locator('#welcome-bundle-next')).toBeEnabled();
});

test('with books, the apply-all preview names a manually changed book as skipped',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  await page.locator('#welcome-bundles input[value="cheap"]').check();
  await page.locator('#welcome-bundle-next').click();
  await page.locator('#welcome-mode-next').click();
  const block=page.locator('#welcome-apply-all');
  await expect(block).toBeVisible();
  // The fixture's «Нічний каталог» has its own Белетрист: it keeps its models.
  await expect(block.locator('.welcome-apply-skipped')).toContainText('Нічний каталог');
  await expect(block.locator('.welcome-apply-skipped')).toContainText('змінено вручну, пропущено');
  await noSideScroll(page);
});
