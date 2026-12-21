import {test,expect} from '../../../frontend/browser-test.mjs';

// UI-002-S04/S05: a stage of the author's own run writes another material of the open scene. The run is played by the
// same two steps the page sees: the server gets the new version, then the page calls the refresh of `stage_finished`.
test.use({locale:'uk-UA'});
const brief=objective=>JSON.stringify({objective,beats:['Вечір у парку.'],constraints:[],proposed_changes:[]});
const NEWER='Є новіша версія на сервері';
const scene=async(request,id)=>(await(await request.get(`/api/scenes/${id}/versions`)).json()).scene;
const post=(material,text)=>async(request,f)=>request.post(`/api/scenes/${f.scene_id}/${material}`,{data:{expected_revision:(await scene(request,f.scene_id)).revision,text}});
const patchPlan=async(request,f)=>request.patch(`/api/scenes/${f.scene_id}`,{data:{story_id:f.story_id,expected_revision:(await scene(request,f.scene_id)).revision,beats:'План із запуску.'}});
const newBrief=post('brief',brief('Завдання із запуску.')),newDraft=post('draft','Чернетка із запуску.'),newProse=post('prose','Проза із запуску.');
const buffer=page=>page.evaluate(async()=>{const {state,textEditor}=await import('/static/editor.js');return {revision:state.scene.revision,text:textEditor.read(),dirty:state.dirty}});

async function open(page,request,mode){
  const f=await(await request.post('/test-editor-no-changes')).json();
  expect((await post('brief',brief('Старе завдання.'))(request,f)).status()).toBe(200);
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=${mode}`);
  await expect(page.locator(`#mode-tabs [data-mode="${mode}"]`)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  return f;
}
async function stage(page,request,f,write){
  expect((await write(request,f)).status()).toBe(200);
  await page.evaluate(async()=>(await import('/static/editor.js')).refresh({fresh:true}));
  return (await scene(request,f.scene_id)).revision;
}
async function save(page,f){
  const answer=page.waitForResponse(r=>['PATCH','POST'].includes(r.request().method())&&r.url().includes(`/api/scenes/${f.scene_id}`));
  await page.locator('#save-text').click();
  return (await answer).status();
}
const typePlain=(page,text)=>page.locator('#editor').fill(text);
const typeRich=(page,text)=>page.locator('.rich-text-surface .ProseMirror').fill(text);
const typeBrief=async(page,text)=>{await page.locator('#brief-advanced').click();await page.locator('#editor').fill(brief(text))};

for(const [mode,name,write] of [['plan','brief',newBrief],['brief','draft',newDraft],['draft','brief',newBrief],['review','brief',newBrief],['prose','brief',newBrief],['memory','brief',newBrief]])
  test(`UI-002-S04 a clean ${mode} follows the scene after a new ${name}`,async({page,request})=>{
    const f=await open(page,request,mode),before=await buffer(page);
    const revision=await stage(page,request,f,write);
    await expect.poll(()=>buffer(page)).toEqual({...before,revision});
    await expect(page.locator('#save-state')).not.toContainText(NEWER);
  });

test('UI-002-S04 a clean plan shows the new plan',async({page,request})=>{
  const f=await open(page,request,'plan'),revision=await stage(page,request,f,patchPlan);
  await expect.poll(()=>buffer(page)).toEqual({revision,text:'План із запуску.',dirty:false});
  await expect(page.locator('#save-state')).not.toContainText(NEWER);
});

test('UI-002-S04 an edit started after the stage is saved',async({page,request})=>{
  const f=await open(page,request,'plan');await stage(page,request,f,newBrief);
  await typePlain(page,'План після запуску.');
  expect(await save(page,f)).toBe(200);
  expect((await scene(request,f.scene_id)).beats).toBe('План після запуску.');
});

// Renumbering changes the text of a plan that has no saved version, so there is no new head to notice.
test('UI-002-S04 a clean plan without a version shows its new number',async({page,request})=>{
  const f=await open(page,request,'plan'),{story_id}=f;
  const added=await(await request.post(`/api/stories/${story_id}/scenes`,{data:{title:'Друга',beats:'Сцена 2: Друга\nПрогулянка.'}})).json();
  expect(added.heads).toEqual({});
  await page.goto(`/stories/${story_id}?scene=${added.id}&material=plan`);
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  expect((await buffer(page)).text).toBe('Сцена 2: Друга\nПрогулянка.');
  const revision=(await(await request.get(`/api/stories/${story_id}`)).json()).story.revision;
  expect((await request.put(`/api/stories/${story_id}/scene-order`,{data:{scene_ids:[added.id,f.scene_id],expected_revision:revision}})).status()).toBe(200);
  await page.evaluate(async()=>(await import('/static/editor.js')).refresh({fresh:true}));
  const moved=await scene(request,added.id);
  expect(moved.heads).toEqual({});
  await expect.poll(()=>buffer(page)).toEqual({revision:moved.revision,text:'Сцена 1: Друга\nПрогулянка.',dirty:false});
  await expect(page.locator('#save-state')).not.toContainText(NEWER);
});

// The run writes a brief after the server has saved the plan and before the page refreshes at the end of that save.
test('UI-002-S05 a stage that lands during a save leaves no notice and no refusal',async({page,request})=>{
  const f=await open(page,request,'plan');await typePlain(page,'Перша правка.');
  await page.route(`**/api/scenes/${f.scene_id}`,async route=>{
    const response=await route.fetch();
    expect((await newBrief(request,f)).status()).toBe(200);
    await route.fulfill({response});
  },{times:1});
  expect(await save(page,f)).toBe(200);
  const revision=(await scene(request,f.scene_id)).revision;
  await expect.poll(()=>buffer(page)).toEqual({revision,text:'Перша правка.',dirty:false});
  await expect(page.locator('#save-state')).not.toContainText(NEWER);
  await expect(page.locator('#save-text')).toBeEnabled();
  await typePlain(page,'Друга правка.');
  expect(await save(page,f)).toBe(200);
});

test('UI-002-S04 a notice shown while a rewrite from memory was open goes away after it',async({page,request})=>{
  const f=await open(page,request,'draft');
  await page.evaluate(()=>document.body.classList.add('ghost-open'));
  await stage(page,request,f,newBrief);
  await expect(page.locator('#save-state')).toContainText(NEWER);
  await page.evaluate(()=>document.body.classList.remove('ghost-open'));
  const revision=await stage(page,request,f,newProse);
  await expect.poll(async()=>(await buffer(page)).revision).toBe(revision);
  await expect(page.locator('#save-state')).not.toContainText(NEWER);
});

for(const [mode,name,type,write] of [['plan','brief',typePlain,newBrief],['brief','draft',typeBrief,newDraft],['draft','prose',typeRich,newProse]])
  test(`UI-002-S05 unsaved ${mode} is saved after a new ${name}`,async({page,request})=>{
    const f=await open(page,request,mode);await type(page,'Правка автора.');
    const typed=await buffer(page),revision=await stage(page,request,f,write);
    expect(await buffer(page)).toEqual({text:typed.text,dirty:true,revision});
    expect(await save(page,f)).toBe(200);
    await expect.poll(async()=>(await buffer(page)).dirty).toBe(false);
  });

for(const [mode,name,type,write] of [['plan','plan',typePlain,patchPlan],['draft','brief',typeRich,newBrief],['draft','draft',typeRich,newDraft],['prose','draft',typeRich,newDraft]])
  test(`UI-002-S05 unsaved ${mode} is refused after a new ${name}`,async({page,request})=>{
    const f=await open(page,request,mode);await type(page,'Правка автора.');
    const typed=await buffer(page);await stage(page,request,f,write);
    const stored=await scene(request,f.scene_id);
    expect(await save(page,f)).toBe(409);
    expect(await buffer(page)).toEqual(typed);
    expect(await scene(request,f.scene_id)).toEqual(stored);
  });
