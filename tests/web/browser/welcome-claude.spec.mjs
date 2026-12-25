import {test,expect} from '../../../frontend/browser-test.mjs';

// ONBOARDING-WIZARD-S16: steps 1–5 of the Claude way in the browser. The test server isolates Claude Desktop: its settings live
// in the server's own AppData (/test-claude-desktop), a restart starts no process, «Open in Claude» only records the link.
test.use({locale:'uk-UA'});
test.describe.configure({mode:'serial'});

const reset=(request,body={})=>request.post('/test-welcome',{data:{open:true,...body}});
test.afterEach(async({request})=>{
  await reset(request,{open:false});
  await request.post('/test-claude-desktop',{data:{present:false}});
});

const navTexts=page=>page.locator('.welcome-steps li:visible').allInnerTexts();
const route=async request=>(await (await request.get('/api/onboarding/route')).json());

async function toClaude(page){
  await page.goto('/welcome');
  await page.locator('#welcome-way-claude').click();
  await expect(page.locator('#welcome-claude')).toBeVisible();
}

test('the Claude way: connect, restart choice, mode «Пише Claude», a claude_chat route',async({page,request})=>{
  await reset(request);
  await request.post('/test-claude-desktop',{data:{}});
  await toClaude(page);
  expect((await navTexts(page)).map(text=>text.replace(/\s+/g,' ').trim())).toEqual(
    ['1. Дорога','2. Claude Desktop','3. Режим','4. Рукопис','5. Пам’ять','6. Результат']);
  await expect(page.locator('[data-goto="key"]')).toBeHidden();
  await expect(page.locator('[data-goto="bundle"]')).toBeHidden();
  await expect(page.locator('#welcome-claude a[href="https://claude.ai/download"]')).toBeVisible();
  await page.locator('#welcome-claude-connect').click();
  const result=page.locator('#welcome-claude-result');
  await expect(result).toContainText('claude_desktop_config.json');
  await expect(result).not.toContainText(/підключено/i);
  await result.getByRole('button',{name:'Перезапущу сам'}).click();
  await expect(result).toContainText('області сповіщень');
  await page.locator('#welcome-claude-next').click();
  await expect(page.locator('#welcome-mode')).toBeVisible();
  await expect(page.locator('input[name="welcome-mode"][value="obscura"]')).toBeHidden();
  await expect(page.locator('input[name="welcome-mode"][value="chat"]')).toBeChecked();
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-manuscript')).toBeVisible();
  expect(await route(request)).toMatchObject({kind:'claude_chat',writing_mode:'chat'});
  await expect(page.locator('#welcome-consent')).toBeHidden();
});

test('a restart now asks first and starts no real process',async({page,request})=>{
  await reset(request);
  await request.post('/test-claude-desktop',{data:{}});
  await toClaude(page);
  await page.locator('#welcome-claude-connect').click();
  await page.locator('#welcome-claude-result').getByRole('button',{name:'Перезапустити Claude зараз'}).click();
  const dialog=page.getByRole('dialog');
  await expect(dialog).toContainText('ненадісланим текстом');
  await dialog.getByRole('button',{name:'Перезапустити Claude зараз'}).click();
  await expect(page.locator('#welcome-claude-result')).toContainText('перезапускається');
});

test('no Desktop config → the obscura.mcpb fallback',async({page,request})=>{
  await reset(request);
  await toClaude(page);
  await page.locator('#welcome-claude-connect').click();
  const result=page.locator('#welcome-claude-result');
  await expect(result).toContainText('Файла налаштувань Claude Desktop немає');
  await expect(result.getByRole('button',{name:'Підготувати файл розширення'})).toBeVisible();
  await expect(page.locator('#welcome-claude-next')).toBeEnabled();  // the way goes on: Obscura cannot see Claude anyway
});

test('back to OpenRouter from the way, and back to Claude',async({page,request})=>{
  await reset(request);
  await toClaude(page);
  await page.locator('#welcome-claude-next').click();
  await page.locator('input[name="welcome-mode"][value="author"]').check();
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-manuscript')).toBeVisible();
  expect(await route(request)).toMatchObject({kind:'claude_chat',writing_mode:'author'});

  await page.locator('[data-goto="way"]').click();
  await page.locator('#welcome-way-openrouter').click();
  await expect(page.locator('#welcome-key')).toBeVisible();
  expect((await navTexts(page)).map(text=>text.replace(/\s+/g,' ').trim()).slice(0,3)).toEqual(['1. Дорога','2. Ключ','3. Комплект']);
  await expect(page.locator('[data-goto="claude"]')).toBeHidden();
  await page.locator('#welcome-key-input').fill('sk-or-v1-good');
  await page.locator('#welcome-key-check').click();
  await expect(page.locator('#welcome-key-result')).toHaveText(/Ключ працює/);
  await page.locator('#welcome-key-next').click();
  await expect(page.locator('#welcome-bundles .welcome-card')).toHaveCount(3);
  await expect(page.locator('#welcome-budget-story')).toHaveValue('5');
  await expect(page.locator('#welcome-budget-run')).toHaveValue('1');
  await page.locator('#welcome-bundles input[value="balanced"]').check();
  await page.locator('#welcome-bundle-next').click();
  await expect(page.locator('input[name="welcome-mode"][value="chat"]')).toBeHidden();
  await expect(page.locator('input[name="welcome-mode"][value="obscura"]')).toBeChecked();
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-mode-error')).toBeHidden();
  await expect.poll(async()=>(await route(request)).kind).toBe('openrouter');
  expect(await route(request)).toMatchObject({writing_mode:'obscura',bundle_id:'balanced'});

  await page.goto('/welcome');
  await page.locator('[data-goto="way"]').click();
  await page.locator('#welcome-way-claude').click();
  await page.locator('#welcome-claude-next').click();
  await expect(page.locator('input[name="welcome-mode"][value="chat"]')).toBeChecked();
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-mode-error')).toBeHidden();
  await expect.poll(async()=>(await route(request)).kind).toBe('claude_chat');
  expect(await route(request)).toMatchObject({writing_mode:'chat'});
});

test('an adult book on the Claude way: the soft warning, import not blocked',async({page,request})=>{
  await reset(request);
  await request.post('/test-welcome-first',{data:{state:'extract',route:'claude',rating:1}});
  await page.goto('/welcome');
  await page.locator('[data-goto="manuscript"]').click();
  await expect(page.locator('#welcome-claude-adult')).toBeVisible();
  await expect(page.locator('#welcome-claude-adult')).toContainText('OpenRouter');
  await expect(page.locator('#welcome-consent')).toBeHidden();
  await expect(page.locator('#welcome-manuscript-next')).toBeVisible();
});

// #528, #569: a click before the first GET of the state opened its step, broke on the missing state, and the read then
// put the page back on the server's step.
async function holdState(page){
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/onboarding/state',async route=>{await held;await route.continue()});
  return release;
}
test('the step buttons wait for the state, then a click opens the step',async({page,request})=>{
  await reset(request);
  await request.post('/test-welcome-first',{data:{state:'extract',route:'claude',rating:1}});
  const release=await holdState(page);
  try{
    await page.goto('/welcome');
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
    await expect(page.locator('.welcome-steps button:enabled')).toHaveCount(0);
    release();
    await page.locator('[data-goto="manuscript"]').click();
    await expect(page.locator('#welcome-claude-adult')).toBeVisible();
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','manuscript');
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('«Далі» of the Claude step pressed before the state is read opens the mode',async({page,request})=>{
  await reset(request);
  const {record}=await(await request.get('/api/onboarding/state')).json();
  const saved=await request.put('/api/onboarding/state',{data:{expected_revision:record.revision,step:'claude',route_kind:'claude_chat'}});
  expect(saved.status()).toBe(200);
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const release=await holdState(page);
  try{
    await page.goto('/welcome');
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','claude');
    await page.locator('#welcome-claude-next').click();
    release();
    await expect(page.locator('input[name="welcome-mode"][value="chat"]')).toBeChecked();
    await expect(page.locator('#welcome')).toHaveAttribute('data-step','mode');
    expect(errors).toEqual([]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

// ONBOARDING-WIZARD-S17: steps 6–7 of the Claude way. «Open in Claude» goes to the real route; the test server records the link.
async function claudeBook(request,state){
  await reset(request);
  await request.post('/test-claude-open',{data:{registered:true}});
  return (await request.post('/test-welcome-first',{data:{state,route:'claude'}})).json();
}
const opened=async request=>(await (await request.post('/test-claude-open',{data:{}})).json()).opened;

test('Claude step 6: «Знайти персонажів у Claude» opens Claude, then «Claude працює» with the group line',async({page,request})=>{
  const book=await claudeBook(request,'extract');
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
  await expect(page.locator('.welcome-cost')).toHaveCount(0);
  await expect(page.locator('#welcome-first-action')).toContainText('у межах вашої підписки');
  const sent=page.waitForRequest(req=>req.url().endsWith('/api/onboarding/claude/open'));
  await page.locator('#welcome-first-go').click();
  expect((await sent).postDataJSON()).toMatchObject({action:'extract',story_id:book.story_id});
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','chat');
  await expect(page.locator('#welcome-first-progress')).toContainText('група 1 з 1');
  await expect(page.locator('#welcome-first-action')).toContainText('Надіслати');
  await expect(page.locator('#welcome-first-go')).toHaveText('Відкрити Claude ще раз');
  const links=await opened(request);
  expect(links).toHaveLength(1);
  expect(links[0]).toMatch(/^claude:\/\/claude\.ai\/new\?q=/);
  await expect(page.locator('#welcome-claude-missing')).toBeHidden();
});

test('no Claude Desktop → the request to copy',async({page,request,context})=>{
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  await claudeBook(request,'extract');
  await request.post('/test-claude-open',{data:{registered:false}});
  await page.goto('/welcome');
  await page.locator('#welcome-first-go').click();
  const missing=page.locator('#welcome-claude-missing');
  await expect(missing).toBeVisible();
  await expect(missing.locator('textarea')).toHaveValue(/Пірс на світанку/);
  await expect(missing.locator('a[href="https://claude.ai/download"]')).toBeVisible();
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','chat');  // the work is prepared all the same
  await expect(missing).toBeVisible();
  await expect(page.locator('#welcome-first-action')).toContainText('Вставте скопійований запит');
  await expect(page.locator('#welcome-first-action')).not.toContainText('Надіслати');
  await missing.getByRole('button',{name:'Копіювати'}).click();
  expect(await page.evaluate(()=>navigator.clipboard.readText())).toMatch(/Пірс на світанку/);
  expect(await opened(request)).toHaveLength(0);

  await page.route('**/api/onboarding/claude/open',route=>route.fulfill({status:409,contentType:'application/json',
    body:JSON.stringify({detail:'Межу пам’яті змінено',detail_original:'Межу пам’яті змінено'})}));
  await page.reload();
  await expect(page.locator('#welcome-claude-missing')).toBeHidden();
  await page.locator('#welcome-first-go').click();
  await expect(page.locator('#welcome-status')).toContainText('Межу пам’яті змінено');
  await expect(page.locator('#welcome-claude-missing')).toBeHidden();
});

test('three refusals → the explanation and «Перейти на OpenRouter»',async({page,request})=>{
  await claudeBook(request,'rejected');
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','chat');
  await expect(page.locator('#welcome-first-action')).toContainText('не дав придатної відповіді');
  await page.locator('#welcome-first-action').getByRole('button',{name:'Перейти на OpenRouter'}).click();
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','way');
});

test('an «Obscura writes» book: the reason instead of «Побудувати пам\'ять у Claude»',async({page,request})=>{
  await claudeBook(request,'obscura_mode');
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','build');
  await expect(page.locator('#welcome-first-action')).toContainText('«пише Obscura»');
  await expect(page.locator('#welcome-first-go')).toHaveCount(0);
});

test('Claude step 6: a book with cards opens the memory build in Claude',async({page,request})=>{
  const book=await claudeBook(request,'build');
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','build');
  const sent=page.waitForRequest(req=>req.url().endsWith('/api/onboarding/claude/open'));
  await page.locator('#welcome-first-go').click();
  expect((await sent).postDataJSON()).toMatchObject({action:'memory',story_id:book.story_id});
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','chat');
  await expect(page.locator('#welcome-first-progress')).toContainText('0 з 2');
});

test('leaving step 6 stops the polling',async({page,request})=>{
  await claudeBook(request,'chat');
  let reads=0;
  page.on('request',req=>{if(req.method()==='GET'&&req.url().endsWith('/api/onboarding/state'))reads++});
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','chat');
  await expect.poll(()=>reads,{timeout:8000}).toBeGreaterThan(1);  // it polls while Claude works
  await page.locator('[data-goto="manuscript"]').click();
  const before=reads;
  await page.waitForTimeout(7000);
  expect(reads).toBe(before);
});

test('step 7 on Claude: the rest in Claude',async({page,request})=>{
  const book=await claudeBook(request,'result');
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','result');
  await expect(page.locator('#welcome-result-rest')).toBeHidden();
  const go=page.locator('#welcome-result-claude').getByRole('button',{name:'Знайти персонажів решти в Claude'});
  const sent=page.waitForRequest(req=>req.url().endsWith('/api/onboarding/claude/open'));
  await go.click();
  expect((await sent).postDataJSON()).toMatchObject({action:'rest_extract',story_id:book.story_id});
  await expect(page.locator('#welcome-result-claude')).toContainText('група 1 з');
  expect(await opened(request)).toHaveLength(1);
});

test('a mode picked before the route is saved stays after going back to the bundle',async({page,request})=>{
  await reset(request,{env_key:'sk-or-v1-good'});
  await page.goto('/welcome');
  await page.locator('#welcome-way-openrouter').click();
  await page.locator('#welcome-key-next').click();
  await page.locator('#welcome-bundles input[value="balanced"]').check();
  await page.locator('#welcome-bundle-next').click();
  await page.locator('input[name="welcome-mode"][value="author"]').check();
  await page.locator('[data-goto="bundle"]').click();
  await page.locator('#welcome-bundle-next').click();
  await expect(page.locator('input[name="welcome-mode"][value="author"]')).toBeChecked();
});

// Owner's live run, 06.12.2026: readable hover, links that look like links, a restart that loses the page, the review layout,
// «Відкрити книгу» on the prose.
test('live run: a hovered way card stays readable and the download link looks like a link',async({page,request})=>{
  await reset(request);
  await page.goto('/welcome');
  await page.locator('#welcome-way-claude').hover();
  const look=await page.evaluate(()=>{const css=element=>getComputedStyle(element);
    const card=document.querySelector('#welcome-way-claude'),other=document.querySelector('#welcome-way-openrouter');
    return {hovered:css(card).backgroundColor,plain:css(other).backgroundColor,text:css(card.querySelector('small')).color,
      textPlain:css(other.querySelector('small')).color}});
  expect(look.hovered).toBe(look.plain);
  expect(look.text).toBe(look.textPlain);
  await page.locator('#welcome-way-claude').click();
  const link=page.locator('#welcome-claude a[href="https://claude.ai/download"]');
  expect(await link.evaluate(a=>getComputedStyle(a).textDecorationLine)).toContain('underline');
});

test('live run: a restart that loses the page says so in plain words',async({page,request})=>{
  await reset(request);
  await request.post('/test-claude-desktop',{data:{}});
  await toClaude(page);
  await page.locator('#welcome-claude-connect').click();
  await page.route('**/api/connect/claude-desktop/restart',route=>route.abort('connectionreset'));
  await page.locator('#welcome-claude-result').getByRole('button',{name:'Перезапустити Claude зараз'}).click();
  await page.getByRole('dialog').getByRole('button',{name:'Перезапустити Claude зараз'}).click();
  const result=page.locator('#welcome-claude-result');
  await expect(result).toContainText('меню «Пуск»');
  await expect(result).not.toContainText('Failed to fetch');
  await expect(page.locator('#welcome-claude')).toContainText('Settings → Plugins');
});

test('live run: each review checkbox sits left of its own text',async({page,request})=>{
  await claudeBook(request,'review');
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action [data-card]').first()).toBeVisible();
  // Every tick, the protagonist's included: the box sits just left of its own text, on the same line.
  const labels=page.locator('#welcome-first-action label.checkbox');
  expect(await labels.count()).toBeGreaterThan(3);
  for(const label of await labels.all()){
    const [input,text]=await Promise.all([label.locator('input').boundingBox(),label.locator('span').boundingBox()]);
    expect(input.x+input.width).toBeLessThanOrEqual(text.x);
    expect(text.x-(input.x+input.width)).toBeLessThan(16);
    expect(Math.abs((input.y+input.height/2)-(text.y+text.height/2))).toBeLessThan(12);
  }
});

test('live run: «Відкрити книгу» opens the prose of the first scene',async({page,request})=>{
  const book=await claudeBook(request,'result');
  await page.goto('/welcome');
  await expect(page.locator('#welcome-result-open')).toHaveAttribute('href',
    `/stories/${book.story_id}?scene=${encodeURIComponent(book.scene_ids[0])}&material=prose`);
});
