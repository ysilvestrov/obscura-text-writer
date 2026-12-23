import {test,expect,richEditorReady} from '../../../frontend/browser-test.mjs';

// #656: the workspace reads the evaluator settings when the story is loaded or the policy changes; typing only redraws the buttons.
test.use({locale:'uk-UA'});

const evaluatorSettings=policy=>({config:{provider:'local',model:'synthetic-judge',max_input_chars:100000},context_tokens:128000,policy});

async function openProse(page,request){
  const f=await(await request.post('/test-editor-no-changes')).json();
  expect((await request.put(`/api/stories/${f.story_id}/evaluator`,{data:evaluatorSettings('report')})).status()).toBe(200);
  const reads=[];
  page.on('request',r=>{if(r.method()==='GET'&&new URL(r.url()).pathname===`/api/stories/${f.story_id}/evaluator`)reads.push(r.url())});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=prose`);
  await richEditorReady(page,'prose');
  await page.locator('#evaluation-section').evaluate(details=>{details.open=true});
  const button=page.locator('#evaluation-panel button',{hasText:/^Оцінити сцену$/});
  await expect(button).toBeEnabled();
  return {f,reads,button};
}
// A request the page sent before this one has already been counted.
const barrier=page=>page.evaluate(()=>fetch('/test-fixture').then(response=>response.json()));

test('typing disables the evaluation without reading the evaluator again',async({page,request})=>{
  const {reads,button}=await openProse(page,request);
  await barrier(page);
  reads.length=0;
  await page.locator('.ProseMirror').press('End');
  await page.keyboard.type(' Дописано.');
  await expect(button).toBeDisabled();
  await expect(button).toHaveAttribute('title','Спершу збережіть правки');
  await barrier(page);
  expect(reads).toEqual([]);
});

test('a policy changed during a run is read at once',async({page,request})=>{
  const {f}=await openProse(page,request);
  expect((await request.put(`/api/stories/${f.story_id}/evaluator`,{data:evaluatorSettings('off')})).status()).toBe(200);
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent('evaluation-policy-changed')));
  await expect(page.locator('#evaluation-section')).toBeHidden();
});
