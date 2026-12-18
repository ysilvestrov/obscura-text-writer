import {test,expect} from '../../../frontend/browser-test.mjs';

test.use({locale:'uk-UA'});
// CHARACTER-TIME: the brief/draft/edit prompt reaches the request whole, so its field carries the spoiler hint instead of a run warning.
test('Plotter, Scribe and Copyeditor prompts carry the spoiler hint, other roles do not',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}/settings`);
  const hint=role=>page.locator(`form[data-role="${role}"] [data-spoiler-hint]`);
  const UK='Переконайтеся, що промпт не містить спойлерів, інакше вони можуть просочитися у вашу прозу.';
  await expect(hint('planner')).toHaveText(UK);
  await expect(hint('writer')).toHaveText(UK);
  await expect(hint('editor')).toHaveText(UK);
  await expect(hint('memory')).toHaveCount(0);
  await expect(hint('auditor')).toHaveCount(0);
  await page.locator('[data-ui-locale="en"]').first().click();
  await expect(hint('writer')).toHaveText('Make sure the prompt contains no spoilers, or they may leak into your prose.');
});
