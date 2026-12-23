import {test,expect} from '../../../frontend/browser-test.mjs';

test.use({locale:'uk-UA'});
// BUDGET-001: a refreshed OpenRouter price names the ceiling its requests carry; other tariffs have none.
const tariff={input_per_million:'0.096',output_per_million:'0.296',expires_at:'2027-01-01T12:00:00+00:00'};
const ceiling={ceiling_input_per_million:'0.12',ceiling_output_per_million:'0.37',ceiling_request_usd:'0'};
test('a refreshed price shows the request ceiling only when the tariff has one',async({page,request})=>{
  const {story_id}=await(await request.post('/test-unrated')).json();
  let answer={...tariff,...ceiling};
  await page.route('**/budget/prices',route=>route.fulfill({json:answer}));
  await page.goto(`/stories/${story_id}/settings`);
  if(test.info().project.name==='mobile')await page.locator('#settings-section-mobile').selectOption('budget');
  else await page.locator('[data-settings-nav="budget"]').click();
  const form=page.locator('#budget-price-form'),result=form.locator('.price-result');
  await page.locator('details',{has:form}).locator('summary').click();
  await form.locator('[name="model"]').fill('google/gemma');
  await form.locator('.catalog-price').click();
  await expect(result).toContainText('Каталог: вхід $0.096/M, вихід $0.296/M; межа запиту: $0.12/M і $0.37/M; чинний до ');
  answer=tariff;
  await form.locator('.catalog-price').click();
  await expect(result).toContainText('Каталог: вхід $0.096/M, вихід $0.296/M; чинний до ');
});
