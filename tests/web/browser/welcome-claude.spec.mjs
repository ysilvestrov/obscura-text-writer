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
