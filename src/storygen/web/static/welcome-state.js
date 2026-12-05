// ONBOARDING-WIZARD (steps 2–4): pure functions of the /welcome page; no imports, so node tests load the module directly.

// The i18n key of the answer of POST /api/onboarding/openrouter/key (KeyCheck: ok, reason, is_free_tier, source).
export function keyMessage(check){
  if(check?.ok)return check.is_free_tier===true?'welcome.key.ok_free':'welcome.key.ok';
  return {invalid:'welcome.key.invalid',key_limit:'welcome.key.limit',env_set:'welcome.key.env_set'}[check?.reason]||'welcome.key.network';
}

// The same amount form as the core's route limits: up to 10 digits, up to 9 decimals, greater than zero.
const USD=/^[0-9]{1,10}(\.[0-9]{1,9})?$/;
export const validUsd=text=>typeof text==='string'&&USD.test(text)&&Number(text)>0;

// null when the story and run limits can be saved; otherwise the i18n key of the explanation.
export function budgetProblem(budget,run){
  if(!validUsd(budget)||!validUsd(run))return 'welcome.budget.invalid';
  return Number(run)>Number(budget)?'welcome.budget.run_over':null;
}

// GET /api/onboarding/bundles → the cards of step 3, in the page's language.
export function bundleCards(options,locale){
  const pick=value=>value?.[locale]??value?.uk??null;
  return options.map(option=>({id:option.id,name:pick(option.name)??option.id,description:pick(option.description)??'',
    price:option.price_10k_words_usd??null,available:option.available===true,reason:option.reason??null}));
}

// The body of PUT /api/onboarding/route (RouteUpdate); `revision` is null for the first save, else the saved route's.
export function budgetBody(bundleId,budget,run,mode,revision){
  return {bundle_id:bundleId,budget_limit_usd:budget,run_limit_usd:run,writing_mode:mode,expected_revision:revision??null};
}
