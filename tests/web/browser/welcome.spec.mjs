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

test('the wizard opens at the way and offers OpenRouter, Claude and Codex',async({page,request})=>{
  await reset(request);
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','way');
  await expect(page.locator('#welcome-way')).toBeVisible();
  await expect(page.locator('#welcome-way-openrouter')).toBeEnabled();
  await expect(page.locator('#welcome-way-claude')).toBeEnabled();
  await expect(page.locator('#welcome-way-claude')).not.toContainText('скоро');
  await expect(page.locator('#welcome-way-chatgpt')).toBeEnabled();
  await expect(page.locator('#welcome-way-chatgpt')).toContainText('ChatGPT через Codex');
  // ONBOARDING-WIZARD-S16: before a way is chosen the navigation is OpenRouter's, numbered without gaps.
  await expect(page.locator('.welcome-steps li:visible')).toHaveCount(7);
  await expect(page.locator('[data-goto="claude"]')).toBeHidden();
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

// Step 5: a saved route (the fake catalog) and a key from the environment; the wizard opens at the manuscript.
async function withRoute(request){
  await reset(request,{env_key:'sk-or-v1-good'});
  const saved=await request.put('/api/onboarding/route',{data:{bundle_id:'cheap',expected_revision:null}});
  expect(saved.ok()).toBeTruthy();
}
const manuscript=async(request,parts=false)=>{
  const fixture=await (await request.post('/test-manuscript-import'+(parts?'?parts=true':''))).json();
  return {name:'manuscript.md',mimeType:'text/markdown',buffer:Buffer.from(fixture.md_base64,'base64')};
};
async function previewIn(page,file){
  await page.locator('#manuscript-import-open').click();
  const dialog=page.locator('#manuscript-import-dialog');
  await expect(dialog).toBeVisible();
  await dialog.locator('#manuscript-import-file').setInputFiles(file);
  await expect(dialog.locator('#manuscript-import-scenes .manuscript-import-scene-title').first()).toBeVisible();
  return dialog;
}

test('«У мене немає рукопису» → the sample book, then the memory of the first chapters',async({page,request})=>{
  await withRoute(request);
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','manuscript');
  await page.locator('#welcome-sample').click();
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
  await expect(page.locator('#welcome-first')).toBeVisible();
  const state=await (await request.get('/api/onboarding/state')).json();
  expect(state.story.title).toBe('Годинник на вулиці Липовій');
});

test('no rating → «Імпортувати» disabled; 0/1/0 → the consent block; «Погоджуюся» → step 6',async({page,request})=>{
  await withRoute(request);
  await page.goto('/welcome');
  const dialog=await previewIn(page,await manuscript(request));
  await expect(dialog.locator('#manuscript-import-trial-row')).toHaveCount(0);
  await expect(dialog.locator('#manuscript-import-series-row')).toHaveCount(0);
  await expect(dialog.locator('#manuscript-import-submit')).toBeDisabled();
  await expect(dialog.locator('#manuscript-import-rating-required')).toBeVisible();
  await dialog.locator('#manuscript-import-rating-sexual').selectOption('0');
  await dialog.locator('#manuscript-import-rating-violence').selectOption('1');
  await dialog.locator('#manuscript-import-rating-themes').selectOption('0');
  await expect(dialog.locator('#manuscript-import-submit')).toBeEnabled();
  await dialog.locator('#manuscript-import-submit').click();
  await expect(dialog).toBeHidden();
  const consent=page.locator('#welcome-consent');
  await expect(consent).toBeVisible();
  await expect(consent.locator('#welcome-consent-models li')).toHaveCount(4);
  await expect(page.locator('#welcome-manuscript-next')).toBeHidden();
  await page.locator('#welcome-consent-agree').click();
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
  await noSideScroll(page);
});

test.describe('Store edition',()=>{
  test.afterEach(async({request})=>{await request.post('/test-build-edition',{data:{edition:'full'}})});
  test('level 2 of sexual content is not offered',async({page,request})=>{
    await withRoute(request);
    await request.post('/test-build-edition',{data:{edition:'store'}});
    await page.goto('/welcome');
    const dialog=await previewIn(page,await manuscript(request));
    const level2=dialog.locator('#manuscript-import-rating-sexual option[value="2"]');
    await expect(level2).toHaveJSProperty('disabled',true);  // also hidden: a hidden option is never «disabled» to Playwright
    await expect(dialog.locator('#manuscript-import-rating-violence option[value="2"]')).toHaveJSProperty('disabled',false);
  });
});

test('a manuscript with parts → «стануть звичайними розділами», a book without parts',async({page,request})=>{
  await withRoute(request);
  await page.goto('/welcome');
  const dialog=await previewIn(page,await manuscript(request,true));
  await expect(dialog.locator('#manuscript-import-parts-flat')).toHaveText('Частини книги стануть звичайними розділами.');
  for(const axis of ['sexual','violence','themes'])await dialog.locator('#manuscript-import-rating-'+axis).selectOption('0');
  const sent=page.waitForRequest(req=>req.method()==='POST'&&/\/api\/manuscript-import\/[^/]+$/.test(req.url())&&!req.url().endsWith('/preview'));
  await dialog.locator('#manuscript-import-submit').click();
  const body=(await sent).postDataJSON();
  expect(body.parts).toEqual([]);
  expect(body.scenes.some(scene=>'part_index' in scene)).toBe(false);
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
  const state=await (await request.get('/api/onboarding/state')).json();
  const book=await (await request.get(`/api/stories/${state.story.id}`)).json();
  expect(book.story.book_structure??null).toBeNull();  // a flat book: the page shows one implicit part, the story stores none
});

// Step 6: the wizard's book in a prepared state (/test-welcome-first); no model is called.
async function firstIn(page,request,state){
  await withRoute(request);
  const book=await (await request.post('/test-welcome-first',{data:{state}})).json();
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','first');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind',/./);
  return book;
}

test('next=extract: both prices; «Знайти персонажів» starts the search over the range with the fingerprint',async({page,request})=>{
  const book=await firstIn(page,request,'extract');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','extract');
  await expect(page.locator('#welcome-first-scenes li')).toHaveCount(2);
  await expect(action.locator('.welcome-cost')).toContainText('до $');
  await expect(action.locator('.welcome-cost')).toContainText('очікувано');
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/api/runs'));
  await action.locator('#welcome-first-go').click();
  const run=(await sent).postDataJSON().request;
  expect(run).toMatchObject({story_id:book.story_id,mode:'character_extract',extract_from_scene_id:book.scene_ids[0],
    extract_until_scene_id:book.scene_ids[1]});
  expect(run.extract_plan_fingerprint).toMatch(/^[0-9a-f]{64}$/);
  await noSideScroll(page);
});

test('next=review: «Прийняти все» accepts every marked item; an unmarked one is not sent',async({page,request})=>{
  const book=await firstIn(page,request,'review');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','review');
  await expect(action).toContainText('Марко');
  await expect(action).toContainText('Марко махнув їй з човна');
  await action.locator(`input[data-cast="${book.scene_ids[1]}"]`).uncheck();
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/character-proposal/accept')&&req.postDataJSON().dry_run===false);
  await action.locator('#welcome-first-go').click();
  const body=(await sent).postDataJSON();
  expect(body.run_id).toBe(book.run_id);
  expect(body.cards).toEqual([{key:'n1',names:['Марк']}]);
  expect(body.casts).toEqual([book.scene_ids[0]]);
  expect(body.protagonist).toBe(true);
  await expect(action).not.toHaveAttribute('data-kind','review');
});

test('a reload in the middle of review comes back to review',async({page,request})=>{
  await firstIn(page,request,'review');
  await page.reload();
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','review');
});

test('next=ages: «дорослий» is saved, then the build',async({page,request})=>{
  await firstIn(page,request,'ages');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','ages');
  await action.locator('input[data-card="A"]').fill('дорослий');
  await action.locator('#welcome-first-go').click();
  await expect(action).toHaveAttribute('data-kind','build');
  await expect(action.locator('#welcome-first-go')).toHaveText('Побудувати пам’ять');
  await expect(action.locator('.welcome-cost')).toContainText('очікувано');
});

test('next=ages with a minor: the explanation and a link to the scene, no build button',async({page,request})=>{
  const book=await firstIn(page,request,'minors');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','ages');
  await expect(action).toContainText('Олена');
  await expect(action.locator(`a[href="/stories/${book.story_id}?scene=${book.scene_ids[0]}&material=plan"]`)).toBeVisible();
  await expect(action.locator('#welcome-first-go')).toHaveCount(0);
  await noSideScroll(page);
});

test('next=topup: the account text; «Повторити» resumes the same run',async({page,request})=>{
  const book=await firstIn(page,request,'topup');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','topup');
  await expect(action).toContainText('Рахунок OpenRouter порожній');
  await expect(action.locator('a[href="https://openrouter.ai/settings/credits"]')).toBeVisible();
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith(`/api/runs/${book.run_id}/resume`));
  await action.locator('#welcome-first-go').click();
  // «Повторити» is the person's decision to repeat the stopped stage: without it the queue refuses a failed build.
  expect((await sent).postDataJSON()).toEqual({repeat_interrupted:true});
});

// Step 7: the first chapters' memory is current; the rest of the book is offered with its price.
test('результат: «Дообробити решту» відкриває перегляд з діапазоном решти книги',async({page,request})=>{
  await withRoute(request);
  const book=await (await request.post('/test-welcome-first',{data:{state:'result'}})).json();
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','result');
  const result=page.locator('#welcome-result');
  await expect(result).toContainText('Олена');
  await expect(result).toContainText('Олена стояла на пірсі');
  await expect(result.locator('#welcome-result-memory li')).toHaveText(['Пірс: Олена чекає на пірсі, Марко пливе до неї.','Пірс: Олена · одяг: Синя сукня']);
  await expect(result.locator('#welcome-result-open')).toHaveAttribute('href',`/stories/${book.story_id}?scene=${encodeURIComponent(book.scene_ids[0])}&material=prose`);
  const rest=result.locator('#welcome-result-rest');
  await expect(rest).toContainText('до $');
  await expect(rest).toContainText('очікувано');
  const started=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/api/runs'));
  await rest.click();
  const run=(await started).postDataJSON().request;
  expect(run).toMatchObject({story_id:book.story_id,mode:'character_extract',extract_from_scene_id:book.scene_ids[1],
    extract_until_scene_id:book.scene_ids[2]});
  await expect(page).toHaveURL(new RegExp(`/stories/${book.story_id}/characters$`));
});

test('route-status показує причину; «Застосувати ще раз» прибирає рядок',async({page,request})=>{
  await withRoute(request);
  const {story_id}=await (await request.post('/test-route-failed')).json();
  for(const path of [`/stories/${story_id}/settings`,`/stories/${story_id}`]){
    await page.goto(path);
    await expect(page.locator('#route-status')).toBeVisible();
    await expect(page.locator('#route-status')).toContainText('Типові моделі не застосовано: Пресет типової дороги не знайдено');
  }
  await page.locator('#route-status-apply').click();
  await expect(page.locator('#route-status')).toBeHidden();
  await page.reload();
  await expect(page.locator('#route-status')).toBeHidden();
});

test('«Пропустити» closes the wizard for good: the library opens and stays',async({page,request})=>{
  await reset(request,{open:true});
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','way');
  await page.locator('#welcome-skip').click();
  await expect(page.locator('#new-story')).toBeVisible();
  // Closed in the record: an empty library would no longer redirect here, and the invite is gone.
  const state=await (await request.get('/api/onboarding/state')).json();
  expect(state.record.dismissed_at).toBeTruthy();
  await expect(page.locator('#welcome-invite')).toHaveCount(0);
});

// Wizard polish (spec 2026-12-05-wizard-polish-design, PR 2): every stop names its reason and leaves a way out.
// `patchState` rewrites the state answer the page reads, for facts the fixture has no state for.
async function patchState(page,patch){
  await page.route('**/api/onboarding/state',async route=>{
    if(route.request().method()!=='GET')return route.continue();
    let response,body;
    try{
      response=await route.fetch();
      body=await response.json();
    }catch(error){
      if(page.isClosed()||/Response has been disposed/.test(String(error)))return;
      throw error;
    }
    patch(body);
    await route.fulfill({response,json:body}).catch(()=>{});
  });
}

test('polish #9: two quick loads of the bundles never double the cards',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  await page.route('**/api/onboarding/bundles',async route=>{await new Promise(done=>setTimeout(done,400));await route.continue()});
  const nav=page.locator('[data-goto="bundle"]');
  await nav.click();await nav.click();
  await page.waitForTimeout(1200);
  await expect(page.locator('#welcome-bundles .welcome-card')).toHaveCount(3);
});

test('polish #30, #31: steps not reached yet are closed; the step buttons are roomy',async({page,request})=>{
  await reset(request);
  await page.goto('/welcome');
  await expect(page.locator('[data-goto="way"]')).toBeEnabled();
  for(const step of ['key','bundle','mode','manuscript','first','result'])await expect(page.locator(`[data-goto="${step}"]`)).toBeDisabled();
  const box=await page.locator('[data-goto="way"]').boundingBox();
  expect(box.height).toBeGreaterThanOrEqual(28);
  await expect(page.locator('[data-goto="way"]')).toContainText('1.');
});

test('polish #30: the step the person stands on and the steps passed stay open',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  for(const step of ['way','key','bundle'])await expect(page.locator(`[data-goto="${step}"]`)).toBeEnabled();
  await page.locator('#welcome-bundles input[value="cheap"]').check();
  await page.locator('#welcome-bundle-next').click();
  await expect(page.locator('#welcome-mode')).toBeVisible();
  await expect(page.locator('[data-goto="mode"]')).toBeEnabled();
  await page.locator('[data-goto="key"]').click();
  await expect(page.locator('[data-goto="mode"]')).toBeEnabled();  // back and forth returns to the step reached
  await expect(page.locator('[data-goto="manuscript"]')).toBeDisabled();
});

test('polish #29: a 409 on «Застосувати й до наявних» reads the preview again',async({page,request})=>{
  await reset(request);
  await toBundle(page);
  await page.locator('#welcome-bundles input[value="cheap"]').check();
  await page.locator('#welcome-bundle-next').click();
  let previews=0;  // one book the route would apply to, whatever the fixture library holds
  await page.route('**/api/onboarding/route/apply-all/preview',route=>{previews++;route.fulfill({json:{apply:[{story_id:'s1',title:'Книга'}],skipped:[],revision_token:`t${previews}`}})});
  await page.locator('#welcome-mode-next').click();
  await expect(page.locator('#welcome-apply-all')).toBeVisible();
  await page.route('**/api/onboarding/route/apply-all',route=>route.fulfill({status:409,json:{detail:'Твори змінилися після перегляду; перегляньте ще раз'}}));
  await page.locator('#welcome-apply-all-do').click();
  await page.locator('.app-dialog .app-dialog-actions button').last().click();  // the confirm dialog's accept
  await expect.poll(()=>previews).toBe(2);
  await expect(page.locator('#welcome-apply-all-done')).toContainText('перегляньте ще раз');
  await expect(page.locator('#welcome-apply-all-do')).toBeEnabled();
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/api/onboarding/route/apply-all'));
  await page.locator('#welcome-apply-all-do').click();
  await page.locator('.app-dialog .app-dialog-actions button').last().click();
  expect((await sent).postDataJSON().revision_token).toBe('t2');  // the next click carries the fresh token
});

test('polish #24: a preview that is not ready shows its reason instead of a price and a button',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'extract'}});
  await page.route('**/character-extract/preview',route=>route.fulfill({json:{ready:false,reason:'Задайте роль Архіваріуса',cost:null}}));
  await page.goto('/welcome');
  const action=page.locator('#welcome-first-action');
  await expect(action).toContainText('Задайте роль Архіваріуса');
  await expect(action.locator('#welcome-first-go')).toHaveCount(0);
});

test('polish #2: an expected price below a cent reads «< $0.01»',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'extract'}});
  await patchState(page,body=>{body.first.expected_usd.extract='0.0004'});
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action .welcome-cost')).toContainText('очікувано < $0.01');
});

test('polish #23: a search that cannot go on offers a new one and says why',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'extract'}});
  await patchState(page,body=>{body.first.extract={run_id:'r',state:'failed',quota:false,resumable:false};body.first.next='extract'});
  await page.goto('/welcome');
  const action=page.locator('#welcome-first-action');
  await expect(action).toContainText('Попередній пошук не можна продовжити');
  await expect(action.locator('#welcome-first-go')).toHaveText('Почати пошук заново');
});

test('polish #26, #7: ages without fields offer «Перевірити ще раз»; a card that is gone is fixed in the scene',async({page,request})=>{
  const book=await firstIn(page,request,'minors');
  await patchState(page,body=>{body.first.ages.dangling=[{card_id:'gone',scene_ids:[book.scene_ids[1]]}]});
  await page.reload();
  const action=page.locator('#welcome-first-action');
  await expect(action).toContainText('немає картки');
  await expect(action.locator('.welcome-review',{hasText:'немає картки'}).locator(`a[href="/stories/${book.story_id}?scene=${book.scene_ids[1]}&material=plan"]`)).toBeVisible();
  await expect(action.locator('input[data-card="gone"]')).toHaveCount(0);
  const read=page.waitForRequest(req=>req.method()==='GET'&&req.url().endsWith('/api/onboarding/state'));
  await action.locator('#welcome-first-recheck').click();
  await read;
});

test('polish #28: the review shows the other names for existing cards and sends only the ticked ones',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'review'}});
  await page.route('**/character-proposal',async route=>{
    const response=await route.fetch();const body=await response.json();
    body.proposal.name_updates=[{card_id:'A',names:[{name:'Оленка',suggested:true},{name:'пані',suggested:false}]}];
    await route.fulfill({response,json:body});
  });
  await page.goto('/welcome');
  const action=page.locator('#welcome-first-action');
  await expect(action).toContainText('Оленка');
  await expect(action).toContainText('пані');
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/character-proposal/accept'));
  await action.locator('#welcome-first-go').click();
  expect((await sent).postDataJSON().name_updates).toEqual([{card_id:'A',names:['Оленка']}]);
});

test('polish #27: step 6 stops polling once the person leaves it',async({page,request})=>{
  const book=await firstIn(page,request,'extract');
  await patchState(page,body=>{body.first.extract={run_id:'polled',state:'running',quota:false};body.first.next='wait'});
  let polls=0;
  await page.route('**/api/runs/polled',route=>{polls++;return route.fulfill({json:{run:{state:'running'}}})});
  await page.reload();
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','wait');
  await page.locator('[data-goto="manuscript"]').click();
  const before=polls;
  await page.waitForTimeout(4500);
  expect(polls).toBe(before);
  expect(book.story_id).toBeTruthy();
});

test('polish #25, #17: the rest names why it cannot start and what its runs will still ask',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'result'}});
  // Casts of the rest are empty until its search runs, so an empty cast alone is not something to warn about.
  await patchState(page,body=>{body.rest.consent_missing=['memory'];body.rest.ages={missing:[],minors:[],empty_cast:[body.rest.from_scene_id],dangling:[]}});
  await page.route('**/character-extract/preview',route=>route.fulfill({json:{ready:false,reason:'Кінець діапазону в кошику',cost:null}}));
  await page.goto('/welcome');
  const note=page.locator('#welcome-result-rest-note');
  await expect(note).toBeVisible();
  await expect(note).toContainText('Кінець діапазону в кошику');
  await expect(note).toContainText('згод');
  await expect(note).not.toContainText('вік персонажів');
  await expect(page.locator('#welcome-result-rest')).toBeHidden();
});

test('polish #22: a book the runs would refuse keeps the manuscript step with the reason',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'extract'}});
  await patchState(page,body=>{body.story.blocked='У творі немає сцен для обробки';body.step='manuscript'});
  await page.goto('/welcome');
  await page.locator('[data-goto="manuscript"]').click();
  await expect(page.locator('#welcome-manuscript-blocked')).toContainText('У творі немає сцен для обробки');
  await expect(page.locator('#welcome-manuscript-next')).toBeHidden();
});

test('the review sends no setting entries or conflicts, which it never shows',async({page,request})=>{
  // LOCATION-ENTRIES §5: a proposal with server-selected entries and conflicts; the wizard shows neither, so sends neither.
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'review'}});
  await page.route('**/character-proposal',async route=>{
    const response=await route.fetch();const body=await response.json();
    body.proposal.entries=[{id:'pe1',scene_id:'s',card_id:'l',path:'Пірс',aspect:'floor',text:'дошки',quote:'дошки',source:'prose',
      sources:[{scene_id:'s',quote:'дошки',kind:'prose'}],selected:true}];
    body.proposal.conflicts=[{id:'pc1',scene_id:'s',card_id:'l',path:'Пірс',aspect:'floor',text:'бетон',quote:'бетон',source:'prose',
      against:{proposal_entry:'pe1'},selected:true}];
    await route.fulfill({response,json:body});
  });
  await page.goto('/welcome');
  const action=page.locator('#welcome-first-action');
  await expect(action).toHaveAttribute('data-kind','review');
  await expect(action).not.toContainText('дошки');
  const sent=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith('/character-proposal/accept'));
  await page.route('**/character-proposal/accept',route=>route.abort());
  await action.locator('#welcome-first-go').click();
  const body=(await sent).postDataJSON();
  expect([body.entries,body.conflicts]).toEqual([[],[]]);
});

test('a pending proposal of the pass over places is not reviewed here: steps 6 and 7 link to «Локації»',async({page,request})=>{
  // LOCATION-ENTRIES §5: the wizard reviews only a character proposal; one of places waits on the locations page.
  await withRoute(request);
  const book=await (await request.post('/test-welcome-first',{data:{state:'ages',places:true}})).json();
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','ages');
  const note=page.locator('#welcome-first-places');
  await expect(note).toBeVisible();
  await expect(note).toContainText('Пропозиція проходу по місцях чекає на перегляд на сторінці «Локації».');
  await expect(page.locator('#welcome-first-places-link')).toHaveAttribute('href',`/stories/${book.story_id}/locations`);
  await expect(page.locator('#welcome-first-places-link')).toHaveText('Відкрити «Локації»');
  await withRoute(request);
  const done=await (await request.post('/test-welcome-first',{data:{state:'result',places:true}})).json();
  await page.goto('/welcome');
  await expect(page.locator('#welcome')).toHaveAttribute('data-step','result');
  await expect(page.locator('#welcome-result-places')).toBeVisible();
  await expect(page.locator('#welcome-result-places-link')).toHaveAttribute('href',`/stories/${done.story_id}/locations`);
});

test('without a proposal of places the notes stay hidden',async({page,request})=>{
  await withRoute(request);
  await request.post('/test-welcome-first',{data:{state:'review'}});
  await page.goto('/welcome');
  await expect(page.locator('#welcome-first-action')).toHaveAttribute('data-kind','review');
  await expect(page.locator('#welcome-first-places')).toBeHidden();
});
