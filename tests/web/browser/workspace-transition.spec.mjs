import {test,expect} from '../../../frontend/browser-test.mjs';
// WORKSPACE-TRANSITION (spec §2, §6): the scenarios of one scene + tab transition that need a held or failed
// `GET /api/versions/*`; the rest live in workspace-position.spec.mjs and run-cost.spec.mjs. The browser tests run in English.

async function chooseScene(page,index){
  if(test.info().project.name==='mobile'){
    const option=await page.locator('#scene-select-mobile option').nth(index).getAttribute('value');await page.locator('#scene-select-mobile').selectOption(option);
  }else await page.locator('#scene-list .scene-item').nth(index).click();
}
const tab=(page,mode)=>page.locator(`#mode-tabs [data-mode="${mode}"]`);
async function opened(page,mode){
  await expect(tab(page,mode)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}
async function saveMaterial(request,sceneId,material,text){
  const refs=await(await request.get(`/api/scenes/${sceneId}/versions`)).json();
  const saved=await request.post(`/api/scenes/${sceneId}/${material}`,{data:{text,expected_revision:refs.scene.revision}});
  expect(saved.status()).toBe(200);
  return (await saved.json()).scene;
}
// Every `GET /api/versions/{id}` the page sends, by version id.
function versionReads(page){
  const reads=[];
  page.on('request',r=>{const path=new URL(r.url()).pathname;if(/^\/api\/versions\/[^/]+$/.test(path))reads.push(path.split('/').pop())});
  return reads;
}

test('try again opens the material after a failed load',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const head=(await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json()).scene.heads.prose;
  const reads=versionReads(page);
  // Only the first read fails; «Try again» goes to the server.
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    const failure=page.locator('#workspace-material .material-load-failure');
    await expect(failure.locator('p')).toHaveText('Synthetic load failure');
    await expect(page.locator('#workspace-hint')).toHaveText('The material did not load');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#workspace-edit-prose')).toBeDisabled();
    // The URL is written only by a successful load (spec §2 п. 5, п. 6).
    expect(new URL(page.url()).search).toBe(`?scene=${fixture.scene_id}&material=prose`);
    await failure.getByRole('button',{name:'Try again',exact:true}).click();
    await opened(page,'prose');
    await expect(failure).toHaveCount(0);
    await expect(page.locator('#editor')).toHaveValue('Літеральні *зірочки* та &amp;.');
    await expect(page.locator('#workspace-edit-prose')).toBeEnabled();
    // The fixture book is written by the chat: the primary action keeps its own reason, not the failed load.
    await expect(page.locator('#workspace-hint')).toHaveText('The chat does this step through MCP.');
    expect(reads).toEqual([head,head]);
  }finally{await page.unrouteAll({behavior:'wait'})}
});

test('a new head that appears while the old one loads is the one the editor shows',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const before=(await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json()).scene.heads.prose;
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  const reads=versionReads(page);
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await tab(page,'prose').click();
    await expect(tab(page,'prose')).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect.poll(()=>reads).toEqual([before]);
    // A change made elsewhere moves the prose head; the return to the page refreshes the view (story-refreshed).
    const changed=await saveMaterial(request,fixture.scene_id,'prose','Проза, збережена деінде.');
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await expect.poll(()=>page.evaluate(async id=>(await import('/static/editor.js')).state.view.scenes.find(s=>s.id===id).heads.prose,fixture.scene_id)).toBe(changed.heads.prose);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    release();
    await opened(page,'prose');
    await expect(page.locator('#editor')).toHaveValue('Проза, збережена деінде.');
    expect(reads).toEqual([before,changed.heads.prose]);
  }finally{release();await page.unrouteAll({behavior:'wait'})}
});

test('two quick scene clicks open the second one',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  const third=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Третя сцена',beats:'Повернення.'}})).json();
  const secondHead=(await saveMaterial(request,second.id,'draft','Друга чернетка.')).heads.draft;
  const thirdHead=(await saveMaterial(request,third.id,'draft','Третя чернетка.')).heads.draft;
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  const reads=versionReads(page);
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect.poll(()=>reads).toEqual([secondHead]);
    await chooseScene(page,2);
    await expect(page.locator('#scene-title')).toHaveText('Третя сцена');
    await expect.poll(()=>reads).toEqual([secondHead,thirdHead]);
    release();
    await opened(page,'draft');
    await expect(page.locator('#scene-title')).toHaveText('Третя сцена');
    await expect(page.locator('.ProseMirror')).toHaveText('Третя чернетка.');
    await expect.poll(()=>new URL(page.url()).searchParams.get('scene')).toBe(third.id);
    expect(reads).toEqual([secondHead,thirdHead]);
  }finally{release();await page.unrouteAll({behavior:'wait'})}
});

// WORKSPACE-TRANSITION (spec §2 п. 2): the Stylist mode is drawn disabled while the material loads, so its open menu
// closes when a load starts; otherwise its items would stay offered over a material that is not there yet.
test('the open Stylist menu closes when the prose of another scene starts to load',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await saveMaterial(request,second.id,'prose','Друга проза.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);await opened(page,'prose');
  const toggle=page.locator('#workspace-stylist-mode'),menu=page.locator('#workspace-stylist-mode-menu');
  await expect(toggle).toHaveAttribute('aria-disabled','false');
  await toggle.click();
  await expect(menu).toBeVisible();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(menu).toBeHidden();
    await expect(toggle).toHaveAttribute('aria-expanded','false');
    await expect(toggle).toHaveAttribute('aria-disabled','true');
    release();
    await opened(page,'prose');
    await expect(menu).toBeHidden();
  }finally{release();await page.unrouteAll({behavior:'wait'})}
});

// WORKSPACE-TRANSITION (spec §2 п. 2, §6 «вимір зсуву»): in a book written by the Obscura models, where the primary
// action turns on once its readiness answers, the primary button stays at one [x,y] from the held load through the
// moment the material is in (`aria-busy="false"`) to the end of every request of the switch. The run row below still
// moves when the «Checking prerequisites…» line goes away; its size is in the spec, not in this test.
async function obscuraBook(request){
  const fixture=await(await request.post('/test-author-mode?mode=obscura&roles=true')).json();
  const firstProse=(await saveMaterial(request,fixture.scene_id,'prose','Перша проза.')).heads.prose;
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await saveMaterial(request,second.id,'draft','Друга чернетка.');
  await saveMaterial(request,second.id,'prose','Друга проза.');
  // The memory of the first scene lets the second scene's prose step run (it needs the previous scene's memory).
  await saveMaterial(request,fixture.scene_id,'memory',JSON.stringify({source_prose_ids:[firstProse]}));
  return {story:fixture.story_id,first:fixture.scene_id,second:second.id};
}
for(const [material,from,to,title,target,ownRead] of [
  ['draft','second','first','Ліхтарі',0,'comments'],
  ['prose','first','second','Друга сцена',1,'brief-link'],
]){
  test(`the primary button keeps its place when the ${material} of another scene loads and its action turns on`,async({page,request})=>{
    const book=await obscuraBook(request);
    await page.goto(`/stories/${book.story}?scene=${book[from]}&material=${material}`);await opened(page,material);
    const primary=page.locator('#workspace-primary');
    const inFlight=new Set(),paths=[];
    page.on('request',r=>{inFlight.add(r);paths.push(new URL(r.url()).pathname)});for(const event of ['requestfinished','requestfailed'])page.on(event,r=>inFlight.delete(r));
    let release,releaseReady;const held=new Promise(resolve=>{release=resolve}),heldReady=new Promise(resolve=>{releaseReady=resolve});
    await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
    await page.route('**/api/stories/*/readiness?*',async route=>{await heldReady;await route.continue()});
    try{
      await chooseScene(page,target);
      await expect(page.locator('#scene-title')).toHaveText(title);
      await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
      await expect(primary).toBeDisabled();
      const loading=await primary.boundingBox();
      release();
      await opened(page,material);
      // The readiness of the primary action is still held: this is the moment the actions turn on.
      await expect(page.locator('#workspace-hint')).toHaveText('Checking prerequisites…');
      const enabled=await primary.boundingBox();
      releaseReady();
      await expect(primary).toBeEnabled();
      await expect(page.locator('#workspace-hint')).toBeHidden();
      // The panel of the target material that waits for its own request has asked once, and every request is over.
      await expect.poll(()=>paths.filter(path=>path===`/api/scenes/${book[to]}/${ownRead}`).length).toBe(1);
      await expect.poll(()=>inFlight.size).toBe(0);
      const settled=await primary.boundingBox();
      expect([enabled.x,enabled.y]).toEqual([loading.x,loading.y]);
      expect([settled.x,settled.y]).toEqual([loading.x,loading.y]);
    }finally{release();releaseReady();await page.unrouteAll({behavior:'wait'})}
  });
}
