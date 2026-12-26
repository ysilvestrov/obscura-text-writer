import {test,expect} from '../../../frontend/browser-test.mjs';

// VALID-MEMORY-S10 on the real server: a rebuild from the scene page of a book still being written covers the written
// scenes up to the first one without prose, and a plan that changed after the dialog starts nothing.
test.use({locale:'uk-UA'});

const RANGE='Пам’ять сцен 2–3.\nЗапуск спиниться перед сценою 4 «Лише план»: у ній ще немає готової прози.\nНаписаних сцен після неї: 1. Цей запуск їх не перебудує.\n';
const FROM_THIS='Нова пам’ять цієї й наступних сцен';
const dialogOf=page=>page.locator('dialog[open]');
const answer=(page,name)=>dialogOf(page).getByRole('button',{name,exact:true}).click();
const rebuilds=async(request,f)=>(await(await request.get(`/api/stories/${f.story_id}/runs`)).json()).runs.filter(run=>run.request.mode==='rebuild_memory');

async function openDialog(page,request){
  const f=await(await request.post('/test-rebuild-range')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_ids[1]}&material=memory`);
  await page.locator('#scene-consistency').getByRole('button',{name:FROM_THIS,exact:true}).click();
  await expect(dialogOf(page).locator('#app-dialog-message')).toContainText(RANGE);
  return f;
}

test('the dialog names the written scenes and the run covers only them',async({page,request})=>{
  const f=await openDialog(page,request);
  const shown=(await(await request.get(`/api/stories/${f.story_id}/readiness?scene_id=${f.scene_ids[1]}&operation=rebuild_memory&memory_written_range=true`)).json()).operations.rebuild_memory;
  const posted=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/runs'&&response.request().method()==='POST');
  await answer(page,'Підтвердити');
  const response=await posted,{request:body}=response.request().postDataJSON();
  expect(response.status(),await response.text()).toBe(200);
  expect([body.mode,body.scene_id,body.memory_until_scene_id,body.memory_plan_fingerprint])
    .toEqual(['rebuild_memory',f.scene_ids[1],f.scene_ids[2],shown.plan_fingerprint]);
  const [run]=await rebuilds(request,f);
  expect((await request.post(`/api/runs/${run.id}/cancel`)).status()).toBe(200);  // the model holds the queue until then
});

test('the row of a waiting scene names the actions of the stop scene',async({page,request})=>{
  const f=await(await request.post('/test-rebuild-range')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_ids[2]}&material=memory`);
  const row=page.locator('#scene-consistency li[data-link="memory"]');
  await expect(row.getByRole('button')).toHaveText(['Нова пам’ять лише тієї сцени','Нова пам’ять тієї й наступних сцен']);
});

// Another window puts a scene between the two scenes of the shown range.
async function insertScene(request,f){
  const response=await request.post(`/api/stories/${f.story_id}/scenes`,{data:{title:'Вставка',beats:'Студія',position:2}});
  expect(response.status(),await response.text()).toBe(200);
  return await response.json();
}
async function insertWrittenScene(request,f){
  const scene=await insertScene(request,f);
  const response=await request.post(`/api/scenes/${scene.id}/prose`,{data:{text:'Олена чекала.',expected_revision:scene.revision}});
  expect(response.status(),await response.text()).toBe(200);
}

for(const [title,change,reason] of [
  ['an unwritten scene put in the range',insertScene,'Спершу виберіть завершену прозу сцени 3'],
  ['a written scene put in the range',insertWrittenScene,'План побудови пам’яті змінився. Перегляньте його ще раз'],
])test(`${title} after the dialog starts nothing and the preview is read again`,async({page,request})=>{
  const f=await openDialog(page,request);
  await change(request,f);
  const reread=page.waitForRequest(item=>item.url().includes('/readiness?')&&item.url().includes('memory_written_range=true'));
  await answer(page,'Підтвердити');
  await expect(page.locator('#notice .notice-message')).toContainText(reason);
  await reread;
  expect(await rebuilds(request,f)).toEqual([]);
});
