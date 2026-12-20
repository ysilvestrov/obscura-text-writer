import {test,expect} from '../../../frontend/browser-test.mjs';

// BUILD-EDITION-001-S11: the store edition shows no evaluator and reads no evaluation reports; the full edition still does.
test.use({locale:'uk-UA'});
test.afterEach(async({request})=>{expect((await(await request.post('/test-build-edition',{data:{edition:'full'}})).json()).edition).toBe('full')});

const EVALUATOR={config:{provider:'codex_cli',max_input_chars:100000},context_tokens:128000,policy:'report'};
const configuredStory=async request=>{
  const ids=await(await request.post('/test-unrated')).json();
  expect((await request.put(`/api/stories/${ids.story_id}/evaluator`,{data:EVALUATOR})).status()).toBe(200);
  return ids;
};
const reportRequests=page=>{const seen=[];page.on('request',r=>{if(r.url().includes('/evaluations'))seen.push(r.url())});return seen};

test('store workspace hides evaluation and asks for no reports',async({page,request})=>{
  const {story_id}=await configuredStory(request);
  await request.post('/test-build-edition',{data:{edition:'store'}});
  const reports=reportRequests(page);
  // The app fires story-refreshed only after it has loaded the story view; firing it earlier breaks handlers that read the view.
  await page.addInitScript(()=>{window.storyRefreshes=0;document.addEventListener('story-refreshed',()=>window.storyRefreshes++)});
  const evaluator=page.waitForResponse(r=>r.url().endsWith(`/api/stories/${story_id}/evaluator`));
  await page.goto(`/stories/${story_id}`);
  expect((await evaluator).status()).toBe(400);
  await page.waitForFunction(()=>window.storyRefreshes>0);
  // Subscribe before the event: the refresh may join a GET already in flight, and its answer may come before a later subscription.
  const refreshed=page.waitForResponse(r=>r.url().endsWith(`/api/stories/${story_id}/evaluator`));
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('story-refreshed')));
  expect((await refreshed).status()).toBe(400);
  await expect(page.locator('#evaluation-section')).toBeHidden();
  await expect(page.locator('#story-menu-evaluate')).toBeHidden();
  await expect(page.locator('#notice')).toHaveText('');
  expect(reports).toEqual([]);
});

test('full workspace still shows evaluation and reads its reports',async({page,request})=>{
  const {story_id}=await configuredStory(request);
  const reports=page.waitForResponse(r=>r.url().endsWith(`/api/stories/${story_id}/evaluations`));
  await page.goto(`/stories/${story_id}`);
  expect((await reports).status()).toBe(200);
  await expect(page.locator('#evaluation-section')).toBeVisible();
});

test('store settings open the models for an evaluator link and offer no evaluator',async({page,request})=>{
  const {story_id}=await configuredStory(request);
  await request.post('/test-build-edition',{data:{edition:'store'}});
  await page.goto(`/stories/${story_id}/settings?section=evaluator`);
  await expect(page.locator('[data-settings-section="models"]')).toBeVisible();
  await expect(page.locator('[data-settings-section="evaluator"]')).toHaveCount(0);
  await expect(page.locator('[data-settings-nav="evaluator"]')).toHaveCount(0);
  await expect(page.locator('input[name="include_evaluator"]')).toHaveCount(0);
});
