import {test,expect} from '../../../frontend/browser-test.mjs';

test.use({locale:'uk-UA'});
const reset=(request,body={})=>request.post('/test-welcome',{data:{open:true,...body}});
test.beforeEach(async({request})=>{await reset(request)});
test.afterEach(async({request})=>{await reset(request,{open:false})});

const profile='C:/NeutralUser/.codex/config.toml';
async function config(page,state){
  await page.route('**/api/connect/codex/status',route=>route.fulfill({json:{
    mcp:{state:state.value,path:state.path??profile},command:'storygen-mcp --url http://127.0.0.1:8765'
  }}));
  await page.route('**/api/connect/codex',route=>{
    state.value='configured';
    return route.fulfill({json:{result:'configured',path:profile}});
  });
}
async function seeded(request,state){
  return (await request.post('/test-welcome-first',{data:{state,route:'codex'}})).json();
}

test('a saved Codex route falls back to the available ways when the way is switched off',async({page,request})=>{
  const seed=await request.post('/test-welcome-first',{data:{state:'extract',route:'codex',codex_off:true}});
  expect(seed.status()).toBe(200);
  const state=await (await request.get('/api/onboarding/state')).json();
  expect(state.record.route_kind).toBe('codex_chat');
  expect(state.codex_available).toBe(false);
  await page.goto('/welcome');
  await expect(page.locator('#welcome-way')).toBeVisible();
  const card=page.locator('#welcome-way-chatgpt');
  await expect(card).toBeDisabled();
  await expect(card.locator('[data-i18n="welcome.codex.unavailable"]')).toHaveText('Ця дорога ще недоступна в цьому виданні Obscura.');
  await expect(page.locator('[data-goto="codex"]')).toBeHidden();
  await expect(page.locator('[data-goto="key"]')).toBeVisible();
  await expect(page.locator('[data-goto="bundle"]')).toBeVisible();
  await page.locator('#welcome-way-openrouter').click();
  await expect(page.locator('#welcome-key')).toBeVisible();
});

// #528: «Далі» goes through the same wait as the Claude step's.
test('«Далі» of the Codex step pressed before the state is read opens the mode',async({page,request})=>{
  const {record}=await(await request.get('/api/onboarding/state')).json();
  const saved=await request.put('/api/onboarding/state',{data:{expected_revision:record.revision,step:'codex',route_kind:'codex_chat'}});
  expect(saved.status()).toBe(200);
  await config(page,{value:'missing'});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/onboarding/state',async route=>{await held;await route.continue()});
  try{
    await page.goto('/welcome');
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','codex');
    await page.locator('#welcome-codex-connect').click();
    await page.locator('#welcome-codex-next').click();
    release();
    await expect(page.getByText('Пише Codex',{exact:true})).toBeVisible();
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','mode');
    expect(errors).toEqual([]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('saves the profile and completes a sample with synthetic chat results',async({page,request})=>{
  await config(page,{value:'missing'});
  await page.goto('/welcome');
  await page.locator('#welcome-way-chatgpt').click();
  await expect(page.locator('#welcome-codex')).toBeVisible();
  await expect(page.locator('#welcome-codex-next')).toBeDisabled();
  await expect(page.locator('[data-goto="key"]')).toBeHidden();
  await page.locator('#welcome-codex-connect').click();
  await expect(page.locator('#welcome-codex-status')).toHaveText('Налаштування збережено.');
  await page.locator('#welcome-codex-next').click();
  await expect(page.getByText('Пише Codex',{exact:true})).toBeVisible();
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-manuscript')).toBeVisible();
  expect((await (await request.get('/api/onboarding/route')).json()).kind).toBe('codex_chat');
  await page.locator('#welcome-sample').click();
  await expect(page.locator('#welcome-first-action')).toContainText('Знайти персонажів у Codex');
  await expect(page.locator('.welcome-cost')).toHaveCount(0);
  await expect(page.locator('#welcome-first-progress')).toHaveText('Пам’ять у Codex: сцен 0 з 6');
  await page.reload();
  await expect(page.locator('#welcome-first')).toBeVisible();
  const work=page.locator('#welcome-first-action');
  await work.getByRole('button',{name:'Скопіювати запит'}).click();
  await expect(work.locator('textarea')).toBeVisible();
  const extract=await request.post('/test-codex-sample-answer',{data:{stage:'extract'}});
  expect(extract.ok(),await extract.text()).toBe(true);
  await work.getByRole('button',{name:'Прийняти все'}).click();
  await expect(work.getByRole('button',{name:'Побудувати пам’ять у Codex'})).toBeVisible();
  await work.getByRole('button',{name:'Скопіювати запит'}).click();
  await expect(work.locator('textarea')).toHaveValue(/stage=memory/);
  const memory=await request.post('/test-codex-sample-answer',{data:{stage:'memory'}});
  expect(memory.ok(),await memory.text()).toBe(true);
  await expect(page.locator('#welcome-result')).toBeVisible();
  await expect(page.locator('#welcome-result-cards')).toContainText('Марта Ковальчук');
  await expect(page.locator('#welcome-result-claude')).toBeHidden();
});

test('stale profile blocks copy until a manual check and then prepares one request',async({page,request})=>{
  const book=await seeded(request,'extract');
  await config(page,{value:'different'});
  await page.goto('/welcome');
  const box=page.locator('#welcome-first-action');
  await box.getByRole('button',{name:'Скопіювати запит'}).click();
  await expect(box.getByRole('alert')).toContainText('Профіль відрізняється');
  await expect(box.locator('textarea')).toBeHidden();
  await box.getByRole('button',{name:'Перевірити підключення Codex'}).click();
  await page.locator('#welcome-codex details summary').click();
  await page.locator('#welcome-codex-verified').check();
  await page.locator('#welcome-codex-next').click();
  await page.locator('#welcome-mode-next').click();
  await page.locator('#welcome-manuscript-next').click();
  const sent=page.waitForRequest(req=>req.url().endsWith('/api/onboarding/codex/open'));
  await box.getByRole('button',{name:'Скопіювати запит'}).click();
  expect((await sent).postDataJSON()).toEqual({story_id:book.story_id,action:'extract',launch:false,restart:false});
  await expect(box.locator('textarea')).toHaveValue(new RegExp(book.story_id));
  await expect(box).toContainText('Очікуємо результат із Codex');
});

test('a late response cannot reappear after changing steps',async({page,request})=>{
  await seeded(request,'extract');
  await config(page,{value:'configured'});
  let release;
  const delayed=new Promise(resolve=>{release=resolve});
  await page.route('**/api/onboarding/codex/open',async route=>{
    await delayed;
    await route.fulfill({json:{activation:'requested',query:'Stale response'}});
  });
  await page.goto('/welcome');
  const box=page.locator('#welcome-first-action');
  const sent=page.waitForRequest(req=>req.url().endsWith('/api/onboarding/codex/open'));
  await box.getByRole('button',{name:'Знайти персонажів у Codex'}).click();
  await sent;
  await page.locator('[data-goto="manuscript"]').click();
  release();
  await page.locator('#welcome-manuscript-next').click();
  await expect(box.locator('textarea')).toBeHidden();
  await expect(box.getByRole('button',{name:'Скопіювати запит'})).toBeEnabled();
});

test('result offers the rest and a successful launch warns about empty input',async({page,request})=>{
  const book=await seeded(request,'result');
  await config(page,{value:'configured'});
  await page.route('**/api/onboarding/codex/open',async route=>{
    const response=await route.fetch({postData:JSON.stringify({...route.request().postDataJSON(),launch:false})});
    await route.fulfill({response,json:{...await response.json(),activation:'requested'}});
  });
  await page.goto('/welcome');
  const rest=page.locator('#welcome-result-claude');
  await expect(page.locator('#welcome-result')).toBeVisible();
  await rest.getByRole('button',{name:'Знайти персонажів решти книги у Codex'}).click();
  await expect(rest.locator('textarea')).toHaveValue(new RegExp(book.story_id));
  await expect(rest).toContainText('Якщо поле вводу в Codex порожнє');
  await expect(rest).toContainText('Очікуємо результат із Codex');
});

test('three refusals and fallback preserve the book without starting a model',async({page,request})=>{
  await reset(request,{env_key:'sk-or-v1-good'});
  const book=await seeded(request,'rejected');
  await config(page,{value:'configured'});
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toContainText('відхилила 3 відповідей');
  await page.locator('#welcome-first-action').getByRole('button',{name:'Перейти на OpenRouter'}).click();
  await page.locator('#welcome-way-openrouter').click();
  await page.locator('#welcome-key-next').click();
  await page.locator('#welcome-bundles input[value="balanced"]').check();
  await page.locator('#welcome-bundle-next').click();
  await page.locator('#welcome-mode-next').click();
  await page.locator('#welcome-manuscript-next').click();
  await expect(page.locator('#welcome-first-action')).toContainText('налаштуйте роль пам’яті');
  await expect(page.locator('#welcome-first-action a').first()).toHaveAttribute('href',new RegExp(book.story_id+'/settings'));
  const state=await (await request.get('/api/onboarding/state')).json();
  expect(state.story.id).toBe(book.story_id);
  expect(state.model_setup_required).toBe(true);
});


test('layouts fit long profile paths and keep keyboard and disabled states in both languages',async({page},testInfo)=>{
  await config(page,{value:'missing',path:'C:/NeutralUser/'+ 'NeutralProfile'.repeat(12)+'/config.toml'});
  await page.goto('/welcome');
  const card=page.locator('#welcome-way-chatgpt');
  for(const [language,label] of [['uk','Українська'],['en','English']]){
    await page.getByRole('button',{name:label,exact:true}).click();
    await card.hover();
    await card.focus();
    await expect(card).toBeFocused();
    await page.screenshot({path:testInfo.outputPath(language+'-way.png'),fullPage:true});
    await card.click();
    const next=page.locator('#welcome-codex-next');
    await expect(next).toBeDisabled();
    await expect(page.locator('#welcome-codex-profile')).toContainText('NeutralProfile');
    await page.locator('#welcome-codex details').evaluate(details=>{details.open=true});
    const control=await page.locator('#welcome-codex-verified').boundingBox();
    const labelBounds=await page.locator('#welcome-codex .checkbox span').boundingBox();
    expect(control.x+control.width).toBeLessThan(labelBounds.x);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(await page.evaluate(()=>innerWidth));
    await page.screenshot({path:testInfo.outputPath(language+'-connection.png'),fullPage:true});
    await page.locator('[data-goto="way"]').click();
  }
});
