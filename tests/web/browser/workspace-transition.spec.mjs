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
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

// #592: a finished run read before the story answers refreshes the page behind its first open; both refreshes share one
// story answer. The second one must join the open of the place the address names, not put the plan over it.
test('a finished run read while the page opens leaves it on the material of the address',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const head=(await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json()).scene.heads.prose;
  const run={id:'finished-run',story_id:fixture.story_id,state:'completed',error:null,created_at:new Date().toISOString(),cursor:0,tasks:[{stage:'draft',scene_id:fixture.scene_id}],request:{mode:'scene',scene_id:fixture.scene_id}};
  const reads=versionReads(page);
  await page.route(`**/api/stories/${fixture.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/runs/finished-run',route=>route.fulfill({json:{run,attempts:[],partial:'Synthetic run output'}}));
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route(`**/api/stories/${fixture.story_id}`,async route=>{await held;await route.continue()});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    // The page writes the run's output and asks for its refresh in one step.
    await expect(page.locator('body')).toContainText('Synthetic run output');
    release();
    await opened(page,'prose');
    await expect(page.locator('#editor')).toHaveValue('Літеральні *зірочки* та &amp;.');
    await page.waitForLoadState('networkidle');
    await expect(tab(page,'prose')).toHaveAttribute('aria-selected','true');
    expect(new URL(page.url()).search).toBe(`?scene=${fixture.scene_id}&material=prose`);
    expect(reads).toEqual([head]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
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
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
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
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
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
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

// WORKSPACE-TRANSITION (spec §2 п. 2, §6 «вимір зсуву»): in a book written by the Obscura models, where the primary
// action turns on once its readiness answers, the primary button stays at one [x,y] from the held load through the
// moment the material is in (`aria-busy="false"`) to the end of every request of the switch. So does the top of the
// material: the line above it is reserved, and «Checking prerequisites…» goes away without moving the editor.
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
    const top=()=>page.locator('#workspace-material').evaluate(element=>element.getBoundingClientRect().y+scrollY);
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
      const loading=await primary.boundingBox(),loadingTop=await top();
      release();
      await opened(page,material);
      // The readiness of the primary action is still held: this is the moment the actions turn on.
      await expect(page.locator('#workspace-hint')).toHaveText('Checking prerequisites…');
      const enabled=await primary.boundingBox(),enabledTop=await top();
      releaseReady();
      await expect(primary).toBeEnabled();
      await expect(page.locator('#workspace-hint')).toBeHidden();
      // The panel of the target material that waits for its own request has asked once, and every request is over.
      await expect.poll(()=>paths.filter(path=>path===`/api/scenes/${book[to]}/${ownRead}`).length).toBe(1);
      await expect.poll(()=>inFlight.size).toBe(0);
      const settled=await primary.boundingBox(),settledTop=await top();
      expect([enabled.x,enabled.y]).toEqual([loading.x,loading.y]);
      expect([settled.x,settled.y]).toEqual([loading.x,loading.y]);
      expect([enabledTop,settledTop]).toEqual([loadingTop,loadingTop]);
    }finally{release();releaseReady();await page.unrouteAll({behavior:'ignoreErrors'})}
  });
}

// R20-WORKSPACE: the notes line above the editor keeps one line of space with no note in it; full screen gives it back.
test('the empty notes line stands above the editor, but not in full screen',async({page,request})=>{
  const book=await obscuraBook(request);
  await page.goto(`/stories/${book.story}?scene=${book.first}&material=draft`);await opened(page,'draft');
  await expect(page.locator('#workspace-primary')).toBeEnabled();
  await expect(page.locator('.workspace-pinned-notes > :not([hidden])')).toHaveCount(0);
  const height=()=>page.locator('.workspace-pinned-notes').evaluate(element=>Math.round(element.getBoundingClientRect().height*10)/10);
  expect(await height()).toBe(28.8);
  await page.locator('#workspace-focus').click();
  await expect(page.locator('#workspace-focus')).toHaveAttribute('aria-pressed','true');
  expect(await height()).toBe(0);
  await page.keyboard.press('Escape');
  await expect(page.locator('#workspace-focus')).toHaveAttribute('aria-pressed','false');
  expect(await height()).toBe(28.8);
});

// WORKSPACE-TRANSITION (spec §2 п. 2): the frames of the draft panels are known from the tab, the scene head and the
// writing mode, so they stand at once, inert, while the draft loads: what is under them does not jump when it arrives.
// The third scene has only a draft, so its consistency panel has no check to refuse and the run row itself stays; for the
// first scene the reason of that check changes with the load (on a phone by a line), so there the panel's top is pinned.
for(const [under,from,title,target] of [['#workspace-status-row','first','Третя сцена',2],['#scene-consistency','second','Ліхтарі',0]])
test(`${under} keeps its place when the draft of the scene «${title}» arrives`,async({page,request})=>{
  const book=await obscuraBook(request);
  const third=await(await request.post(`/api/stories/${book.story}/scenes`,{data:{title:'Третя сцена',beats:'Повернення.'}})).json();
  await saveMaterial(request,third.id,'draft','Третя чернетка.');
  await page.goto(`/stories/${book.story}?scene=${book[from]}&material=draft`);await opened(page,'draft');
  const waiting=new Set();
  page.on('request',r=>waiting.add(r));for(const event of ['requestfinished','requestfailed'])page.on(event,r=>waiting.delete(r));
  const others=()=>[...waiting].map(r=>new URL(r.url()).pathname).filter(path=>!/^\/api\/(versions\/[^/]+|stories\/[^/]+\/readiness)$/.test(path));
  // The place of the run row in the very task that puts the material in, before any later answer can move it.
  await page.evaluate(under=>{
    const material=document.querySelector('#workspace-material'),row=document.querySelector(under);
    window.__busy=[];
    new MutationObserver(()=>window.__busy.push([material.getAttribute('aria-busy'),row.getBoundingClientRect().y+scrollY])).observe(material,{attributes:true,attributeFilter:['aria-busy']});
  },under);
  let release,releaseReady;const held=new Promise(resolve=>{release=resolve}),heldReady=new Promise(resolve=>{releaseReady=resolve});
  // The line «Checking prerequisites…» goes away with the readiness answer: that later shift is not measured here.
  await page.route('**/api/stories/*/readiness?*',async route=>{await heldReady;await route.continue()});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,target);
    await expect(page.locator('#scene-title')).toHaveText(title);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    // The version list, the statistics and the proposals of the target scene are in; only its draft is held.
    await expect.poll(others).toEqual([]);
    for(const frame of ['#author-comments','#assisted-writing','#assisted-review']){
      await expect(page.locator(frame)).toBeVisible();
      await expect(page.locator(frame)).toHaveJSProperty('inert',true);
    }
    await expect(page.locator('#author-general')).toBeDisabled();
    await expect(page.locator('#workspace-ghost')).toBeDisabled();
    await expect(page.locator('#assisted-writing button')).toBeDisabled();
    // A late refresh of the scene left behind may have recorded its own end of loading: only this scene's counts.
    const loading=await page.evaluate(under=>{window.__busy=[];return document.querySelector(under).getBoundingClientRect().y+scrollY},under);
    release();
    await opened(page,'draft');
    expect(await page.evaluate(()=>window.__busy.find(([busy])=>busy==='false')[1])).toBe(loading);
    await expect(page.locator('#author-general')).toBeEnabled();
    await expect(page.locator('#workspace-ghost')).toBeEnabled();
    await expect(page.locator('#assisted-review')).toHaveJSProperty('inert',false);
  }finally{release();releaseReady();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('the comments and the rewrite proposal of the previous scene are gone while the next draft loads',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await saveMaterial(request,second.id,'draft','Друга чернетка.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  const general=page.locator('#author-general'),comments=page.locator('#author-comments'),review=page.locator('#assisted-review');
  await expect(general).toBeEnabled();
  await page.locator('.ProseMirror').evaluate(element=>{
    element.focus();const text=document.createTreeWalker(element.querySelector('strong'),NodeFilter.SHOW_TEXT).nextNode();
    window.getSelection().setBaseAndExtent(text,0,text,4);document.dispatchEvent(new Event('selectionchange'));
  });
  await page.getByRole('button',{name:'Comment selection',exact:true}).click();
  await page.locator('#author-comment-input').fill('Зробити опис емоційнішим.');
  await page.getByRole('button',{name:'Save comment',exact:true}).click();
  await general.fill('Скоротити вступ.');
  await page.getByRole('button',{name:'Rewrite from comments',exact:true}).click();
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  await expect(comments.locator('.author-comment-row')).toHaveCount(1);
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(comments).toBeVisible();await expect(review).toBeVisible();
    await expect(general).toHaveValue('');await expect(general).toBeDisabled();
    await expect(comments.locator('.author-comment-row')).toHaveCount(0);
    await expect(review.locator('.copyedit-item')).toHaveCount(0);
    await expect(review.locator('option')).toHaveCount(0);
    await expect(review.locator('.copyedit-selected-text')).toHaveText('');
    await expect(review.locator('pre').first()).toHaveText('');
    await expect(review.locator('[data-review-accept]')).toBeDisabled();
    release();
    await opened(page,'draft');
    await expect(general).toBeEnabled();await expect(general).toHaveValue('');
    await expect(comments.locator('.author-comment-row')).toHaveCount(0);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
  // Back to the first scene: its own proposal may come before its draft, but nothing of it can be chosen or applied yet.
  let releaseBack;const heldBack=new Promise(resolve=>{releaseBack=resolve});
  await page.route('**/api/versions/*',async route=>{await heldBack;await route.continue()});
  try{
    await chooseScene(page,0);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(review.locator('.copyedit-item')).toHaveCount(2);
    await expect(review.locator('.copyedit-item input:disabled')).toHaveCount(2);
    await expect(review.locator('[data-review-select-all]')).toBeDisabled();
    await expect(review.locator('[data-review-accept]')).toBeDisabled();
    await expect(review.locator('select')).toBeDisabled();
    await expect(review.getByRole('button',{name:'Refresh preview',exact:true})).toBeDisabled();
    await expect(general).toHaveValue('');
    releaseBack();
    await opened(page,'draft');
    await expect(general).toHaveValue('Скоротити вступ.');
    await expect(comments.locator('.author-comment-row')).toHaveCount(1);
    await expect(review.locator('[data-review-select-all]')).toBeEnabled();
    await expect(review.locator('select')).toBeEnabled();
  }finally{releaseBack();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('after a failed draft load the draft panels stand empty and inert',async({page,request})=>{
  const book=await obscuraBook(request);
  const comments=[];
  page.on('request',r=>{const path=new URL(r.url()).pathname;if(path===`/api/scenes/${book.first}/comments`)comments.push(path)});
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${book.story}?scene=${book.first}&material=draft`);
    const failure=page.locator('#workspace-material .material-load-failure');
    await expect(failure.locator('p')).toHaveText('Synthetic load failure');
    for(const frame of ['#author-comments','#assisted-writing','#assisted-review']){
      await expect(page.locator(frame)).toBeVisible();
      await expect(page.locator(frame)).toHaveJSProperty('inert',true);
    }
    await expect(page.locator('#author-comments [role="status"]')).toHaveText('The material did not load');
    await expect(page.locator('#author-general')).toBeDisabled();
    await expect(page.locator('#save-text')).toBeDisabled();
    await expect(page.locator('#workspace-ghost')).toBeVisible();
    await expect(page.locator('#workspace-ghost')).toBeDisabled();
    expect(comments).toEqual([]);
    await failure.getByRole('button',{name:'Try again',exact:true}).click();
    await opened(page,'draft');
    await expect(page.locator('#author-general')).toBeEnabled();
    expect(comments).toEqual([`/api/scenes/${book.first}/comments`]);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

// The other direction of the author's way: the draft of the second scene has a prose, so its edit stays off for its own reason.
test('the primary button keeps its place when the draft of the next scene loads and its action stays off',async({page,request})=>{
  const book=await obscuraBook(request);
  await page.goto(`/stories/${book.story}?scene=${book.first}&material=draft`);await opened(page,'draft');
  const primary=page.locator('#workspace-primary'),hint=page.locator('#workspace-hint');
  const inFlight=new Set();
  page.on('request',r=>inFlight.add(r));for(const event of ['requestfinished','requestfailed'])page.on(event,r=>inFlight.delete(r));
  let release,releaseReady;const held=new Promise(resolve=>{release=resolve}),heldReady=new Promise(resolve=>{releaseReady=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  await page.route('**/api/stories/*/readiness?*',async route=>{await heldReady;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(hint).toHaveText('The material is loading');
    const loading=await primary.boundingBox();
    release();
    await opened(page,'draft');
    await expect(hint).toHaveText('Checking prerequisites…');
    const enabled=await primary.boundingBox();
    releaseReady();
    await expect(hint).toHaveText('Selected prose or draft needs updating');
    await expect.poll(()=>inFlight.size).toBe(0);
    await expect(primary).toBeDisabled();
    const settled=await primary.boundingBox();
    expect([enabled.x,enabled.y]).toEqual([loading.x,loading.y]);
    expect([settled.x,settled.y]).toEqual([loading.x,loading.y]);
  }finally{release();releaseReady();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('the Ghost Mode statistics of the previous scene are not shown while the next draft loads',async({page,request})=>{
  const book=await obscuraBook(request);
  const refs=await(await request.get(`/api/scenes/${book.first}/versions`)).json();
  const ghost=await request.post(`/api/scenes/${book.first}/ghost-rewrite`,{data:{source_draft_id:refs.scene.heads.draft,text:'Лєра минула алею, рахуючи ліхтарі.',
    expected_revision:refs.scene.revision,client_stats:{peeks:3,peek_ms:4200,pastes_blocked:1,blocks_skipped:0}}});
  expect(ghost.status()).toBe(200);
  await page.goto(`/stories/${book.story}?scene=${book.first}&material=draft`);await opened(page,'draft');
  const stats=page.locator('.ghost-entry-stats');
  await expect(stats).toBeVisible();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  // The version list of the target scene names its draft; until it answers only the previous scene's is known.
  await page.route(`**/api/scenes/${book.second}/versions`,async route=>{await held;await route.continue()});
  await page.route(`**/api/scenes/${book.second}/statistics*`,async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(page.locator('#workspace-ghost')).toBeVisible();
    await expect(page.locator('#workspace-ghost')).toBeDisabled();
    await expect(stats).toBeHidden();
    release();
    await opened(page,'draft');
    await expect(stats).toBeHidden();
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

// The scene's delete action: the icon in the list on desktop, the named button under the scene picker on a phone.
const deleteScene=page=>page.locator('.scene-delete:visible, .scene-delete-mobile:visible');
const confirmDialog=page=>page.locator('dialog[open] .app-dialog-actions button:not(.secondary)');
const brief=beat=>JSON.stringify({objective:'Прогулянка',beats:[beat],constraints:[],proposed_changes:[]});

test('after a scene that failed to load goes to the trash the author can type in the next plan',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}});
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    await expect(page.locator('.material-load-failure p')).toHaveText('Synthetic load failure');
    await deleteScene(page).click();
    await confirmDialog(page).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Scene deleted: it is in the scene trash');
    await opened(page,'plan');
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    const editor=page.locator('#editor');
    await expect(editor).toHaveValue('Прогулянка.');
    await editor.click();await page.keyboard.press('Control+End');await page.keyboard.type(' Далі ставок.');
    await expect(editor).toHaveValue('Прогулянка. Далі ставок.');
    await expect(page.locator('#save-text')).toBeEnabled();
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('the failure goes away with the only scene when it is moved to the trash',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    const failure=page.locator('.material-load-failure');
    await expect(failure.locator('p')).toHaveText('Synthetic load failure');
    await deleteScene(page).click();
    await confirmDialog(page).click();
    await expect(page.locator('#notice .notice-message')).toHaveText('Scene deleted: it is in the scene trash');
    await expect(page.locator('#scene-title')).toHaveText('Select a scene');
    await expect(failure).toHaveCount(0);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
    await expect(page.locator('#editor')).toHaveJSProperty('readOnly',false);
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

// «Try again» stays clickable while the trash request is on its way, so a read may outlive its scene.
test('a late answer does not bring the only scene back after it went to the trash',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const reads=versionReads(page);
  let releaseRead,releaseTrash;const heldRead=new Promise(resolve=>{releaseRead=resolve}),heldTrash=new Promise(resolve=>{releaseTrash=resolve});
  await page.route('**/api/versions/*',async route=>{await heldRead;await route.continue()});
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  await page.route('**/api/scenes/*/trash',async route=>{await heldTrash;await route.continue()});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    const retry=page.locator('.material-load-failure').getByRole('button',{name:'Try again',exact:true});
    await expect(retry).toBeVisible();
    await deleteScene(page).click();
    const trash=page.waitForRequest(r=>r.method()==='POST'&&r.url().endsWith(`/api/scenes/${fixture.scene_id}/trash`));
    await confirmDialog(page).click();await trash;
    await retry.click();
    await expect.poll(()=>reads.length).toBe(2);
    releaseTrash();
    await expect(page.locator('#notice .notice-message')).toHaveText('Scene deleted: it is in the scene trash');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
    const answered=page.waitForResponse(r=>r.url().endsWith('/api/versions/'+reads[1]));
    releaseRead();await(await answered).finished();
    // One more round trip of the page itself: the late answer has been handled by now.
    await page.evaluate(()=>fetch('/api/trash').then(response=>response.json()));
    await expect(page.locator('#scene-title')).toHaveText('Select a scene');
    await expect(page.locator('#editor')).toHaveValue('');
    expect(await page.evaluate(async()=>{const {state}=await import('/static/editor.js');return [state.scene,state.loading,state.loadFailed,state.bufferOrigin]})).toEqual([null,null,null,'current']);
  }finally{releaseRead();releaseTrash();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('the proposal, the scene trash and the draft variant wait while the brief of another scene loads',async({page,request})=>{
  const fixture=await(await request.post('/test-draft-writer')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await saveMaterial(request,second.id,'brief',brief('Лєра йде алеєю.'));
  const run={id:'prepare-run',story_id:fixture.story_id,state:'completed',created_at:'2026-12-21T10:00:00Z',cursor:1,tasks:[],request:{mode:'prepare'}};
  await page.route(`**/api/stories/${fixture.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=brief`);await opened(page,'brief');
  const variant=page.locator('#workspace-draft-variant'),menu=page.locator('#workspace-draft-variant-menu');
  const named=page.locator('.scene-delete-mobile'),extra=name=>page.locator('#generation-controls button').filter({hasText:name});
  const proposal=extra('Preview structure proposal'),apply=extra('Apply structure proposal'),latest=extra('View latest run');
  await expect(proposal).toBeEnabled();await expect(named).toBeEnabled();
  await expect(variant).toHaveAttribute('aria-disabled','false');
  await variant.click();await expect(menu).toBeVisible();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    for(const button of [proposal,apply,named]){
      await expect(button).toBeDisabled();
      await expect(button).toHaveAttribute('title','The material is loading');
    }
    // It shows a run and opens no material.
    await expect(latest).toBeEnabled();
    await expect(menu).toBeHidden();
    await expect(variant).toBeVisible();
    await expect(variant).toHaveAttribute('aria-disabled','true');
    await expect(variant).toHaveAttribute('title','Draft variant: Draft\nThe material is loading');
    await variant.focus();await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
    await expect(menu).toBeHidden();
    // The icon in the scene list stays enabled (WORKSPACE-TOOLS): the click says why nothing happens.
    await page.locator('#scene-list .scene-delete').evaluate(button=>button.click());
    await expect(page.locator('#notice .notice-message')).toHaveText('The material is loading');
    await expect(page.locator('dialog[open]')).toHaveCount(0);
    release();
    await opened(page,'brief');
    await expect(variant).toHaveAttribute('aria-disabled','false');
    await expect(variant).toHaveAttribute('title','Draft variant: Draft');
    await expect(named).toBeEnabled();await expect(proposal).toBeEnabled();
    await variant.click();await expect(menu).toBeVisible();
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('after a failed brief load the scene trash, the proposal and the draft variant stay available',async({page,request})=>{
  const fixture=await(await request.post('/test-draft-writer')).json();
  const run={id:'prepare-run',story_id:fixture.story_id,state:'completed',created_at:'2026-12-21T10:00:00Z',cursor:1,tasks:[],request:{mode:'prepare'}};
  await page.route(`**/api/stories/${fixture.story_id}/runs`,route=>route.fulfill({json:{runs:[run]}}));
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=brief`);
    await expect(page.locator('.material-load-failure p')).toHaveText('Synthetic load failure');
    await expect(page.locator('#generation-controls button').filter({hasText:'Preview structure proposal'})).toBeEnabled();
    await expect(page.locator('.scene-delete-mobile')).toBeEnabled();
    await expect(page.locator('#workspace-draft-variant')).toHaveAttribute('aria-disabled','false');
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('try again from the keyboard keeps the focus in the material panel',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    const material=page.locator('#workspace-material');
    await material.getByRole('button',{name:'Try again',exact:true}).focus();
    await page.keyboard.press('Enter');
    await expect(material).toHaveAttribute('aria-busy','true');
    await expect(material).toBeFocused();
    release();
    await opened(page,'prose');
    await expect(material).toBeFocused();
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('two quick arrow keys on the tab list move two tabs from the draft',async({page,request})=>{
  const fixture=await(await request.post('/test-draft-writer')).json();
  await saveMaterial(request,fixture.scene_id,'draft','Перша чернетка.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  await expect(page.locator('#author-general')).toBeEnabled();
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await tab(page,'draft').focus();
    await page.keyboard.press('ArrowLeft');
    await expect(tab(page,'brief')).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(tab(page,'brief')).toBeFocused();
    await page.keyboard.press('ArrowLeft');
    await opened(page,'plan');
    await expect(tab(page,'plan')).toBeFocused();
    await expect(page.locator('#editor')).toHaveValue('Лєра йде парком.');
    // Back to the draft: its comments put the caret into the arrived text, but the arrow keys stay on the tab list.
    release();
    await page.keyboard.press('ArrowRight');await opened(page,'brief');
    await page.keyboard.press('ArrowRight');await opened(page,'draft');
    await expect(page.locator('#author-general')).toBeEnabled();
    await expect(tab(page,'draft')).toBeFocused();
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a scene removed elsewhere while its material loads does not come back with the late answer',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  const written=await saveMaterial(request,second.id,'prose','Проза другої сцени.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);await opened(page,'prose');
  const reads=versionReads(page);
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route(`**/api/versions/${written.heads.prose}`,async route=>{const response=await route.fetch();await held;await route.fulfill({response})});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect.poll(()=>reads).toEqual([written.heads.prose]);
    const trashed=await request.post(`/api/scenes/${second.id}/trash`,{data:{story_id:fixture.story_id,expected_revision:written.revision}});
    expect(trashed.status()).toBe(200);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await expect(page.locator('#scene-title')).toHaveText('Зорі над парком');
    await opened(page,'plan');
    const late=page.waitForEvent('requestfinished',r=>r.url().endsWith(written.heads.prose));
    release();await late;
    await page.evaluate(()=>fetch('/test-fixture').then(response=>response.json()));
    await expect(page.locator('#scene-title')).toHaveText('Зорі над парком');
    await expect(page.locator('#editor')).toHaveValue('Сцена 1: Зорі над парком\nДії: Лєра дивиться на зорі.');
    expect(new URL(page.url()).searchParams.get('scene')).toBe(fixture.scene_id);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

// #571: text typed before editor.js ran was unknown to the page: leaving asked nothing, and the first open replaced it.
async function holdEditorScript(page){
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/static/editor.js*',async route=>{await held;await route.continue()});
  return release;
}
test('the editor takes no text before its script runs, then opens the plan for editing',async({page,request})=>{
  const {story_id}=await(await request.post('/test-fixture')).json();
  const {scenes}=await(await request.get(`/api/stories/${story_id}`)).json();
  const release=await holdEditorScript(page);
  try{
    await page.goto(`/stories/${story_id}`,{waitUntil:'commit'});
    const editor=page.locator('#editor');
    await editor.click();
    await page.keyboard.type('Набране рано');
    await expect(editor).toHaveValue('');
    await expect(editor).not.toBeEditable();
    release();
    await expect(editor).toHaveValue(scenes[0].beats);
    await expect(editor).toBeEditable();
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a book without scenes opens its editor once the script runs',async({page,request})=>{
  const {id}=await(await request.post('/api/stories',{data:{title:'Книга без сцен',language:'uk'}})).json();
  const release=await holdEditorScript(page);
  try{
    await page.goto(`/stories/${id}`,{waitUntil:'commit'});
    const editor=page.locator('#editor');
    await expect(editor).not.toBeEditable();
    release();
    await expect(editor).toBeEditable();
    await editor.fill('Перші нотатки');
    await expect(page.locator('#save-state')).toHaveText('Unsaved changes');
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

// WORKSPACE-TRANSITION-S06 (#803): an opened draft takes the caret once its comments are read; an author who went
// elsewhere meanwhile keeps the focus and every key typed there.
const prose=page=>page.locator('.rich-text-surface .ProseMirror');
const caretUrl=book=>`/stories/${book.story_id}?scene=${book.scene_id}&material=draft`;
const commentsRead=page=>expect(page.locator('#author-general')).toBeEnabled();
const refreshStory=page=>page.evaluate(()=>import('/static/editor.js').then(module=>module.refresh()));
async function caretBook(request){
  const fixture=await(await request.post('/test-draft-writer')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await saveMaterial(request,fixture.scene_id,'draft','Перша чернетка.');await saveMaterial(request,second.id,'draft','Друга чернетка.');
  return {...fixture,second_id:second.id};
}
// Holds the answers to `pattern`; `asked` resolves with the first request, `release` lets every one through.
async function hold(page,pattern){
  let release,ask;const gate=new Promise(resolve=>{release=resolve}),asked=new Promise(resolve=>{ask=resolve});
  await page.route(pattern,async route=>{ask();await gate;await route.continue()});
  return {asked,release};
}
async function openDraft(page,book){await page.goto(caretUrl(book));await opened(page,'draft');await commentsRead(page)}
async function budgetField(page){
  await page.locator('#run-options summary').click();
  const field=page.locator('#run-budget');await field.fill('');return field;
}

test('a page opened on the draft puts the caret into the text',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await expect(prose(page)).toBeFocused();
  await page.keyboard.type('Я');
  await expect(prose(page)).toHaveText('ЯПерша чернетка.');
});

test('a click on the draft tab puts the caret into the text',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await tab(page,'plan').click();await opened(page,'plan');
  await tab(page,'draft').click();await opened(page,'draft');await commentsRead(page);
  await expect(prose(page)).toBeFocused();
  await page.keyboard.type('Я');
  await expect(prose(page)).toHaveText('ЯПерша чернетка.');
});

test('a scene chosen by click or Enter puts the caret into its draft',async({page,request})=>{
  test.skip(test.info().project.name==='mobile','the scene list is replaced by a picker on narrow screens');
  await openDraft(page,await caretBook(request));
  await page.locator('#scene-list .scene-item').nth(1).click();
  await expect(prose(page)).toHaveText('Друга чернетка.');await commentsRead(page);
  await expect(prose(page)).toBeFocused();
  await page.locator('#scene-list .scene-item').nth(0).focus();await page.keyboard.press('Enter');
  await expect(prose(page)).toHaveText('Перша чернетка.');await commentsRead(page);
  await expect(prose(page)).toBeFocused();
});

test('the scene picker of a narrow screen keeps the focus out of the text',async({page,request})=>{
  test.skip(test.info().project.name!=='mobile','desktop has the scene list');
  await openDraft(page,await caretBook(request));
  await page.locator('#scene-select-mobile').focus();
  await chooseScene(page,1);
  await expect(prose(page)).toHaveText('Друга чернетка.');await commentsRead(page);
  await expect(page.locator('#scene-select-mobile')).toBeFocused();
});

test('try again puts the caret into the draft',async({page,request})=>{
  const book=await caretBook(request);
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}),{times:1});
  try{
    await page.goto(caretUrl(book));
    await page.locator('.material-load-failure button').click();
    await opened(page,'draft');await commentsRead(page);
    await expect(prose(page)).toBeFocused();
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a click on the text that is still locked puts the caret into it',async({page,request})=>{
  const book=await caretBook(request),comments=await hold(page,'**/api/scenes/*/comments*');
  try{
    await page.goto(caretUrl(book));await comments.asked;
    await prose(page).click();
    comments.release();await commentsRead(page);
    await expect(prose(page)).toBeFocused();
  }finally{comments.release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a draft whose comments cannot be read takes no caret',async({page,request})=>{
  const book=await caretBook(request);
  await page.route('**/api/scenes/*/comments*',route=>route.fulfill({status:500,json:{detail:'Synthetic comments failure'}}));
  try{
    await page.goto(caretUrl(book));
    await expect(page.getByText('Synthetic comments failure')).toHaveCount(1);
    await expect(prose(page)).not.toBeFocused();
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

for(const [name,pattern] of [['story','**/api/stories/*'],['comments','**/api/scenes/*/comments*']])
  test(`keys typed in a field while the ${name} loads stay in the field`,async({page,request})=>{
    const book=await caretBook(request),answer=await hold(page,pattern);
    try{
      await page.goto(caretUrl(book));await answer.asked;
      const field=await budgetField(page);
      await page.keyboard.type('12');
      answer.release();await opened(page,'draft');await commentsRead(page);
      await page.keyboard.type('34');
      await expect(field).toHaveValue('1234');
      await expect(prose(page)).toHaveText('Перша чернетка.');
    }finally{answer.release();await page.unrouteAll({behavior:'ignoreErrors'})}
  });

test('a field visited during the load cancels the caret for good',async({page,request})=>{
  const book=await caretBook(request),comments=await hold(page,'**/api/scenes/*/comments*');
  try{
    await page.goto(caretUrl(book));await comments.asked;
    const field=await budgetField(page);await field.blur();
    comments.release();await commentsRead(page);
    await expect(page.locator('body')).toBeFocused();
  }finally{comments.release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a new version of the draft returns the caret only to the text it was in',async({page,request})=>{
  const book=await caretBook(request);await openDraft(page,book);
  await expect(prose(page)).toBeFocused();
  await saveMaterial(request,book.scene_id,'draft','Друга версія.');await refreshStory(page);
  await expect(prose(page)).toHaveText('Друга версія.');await commentsRead(page);
  await expect(prose(page)).toBeFocused();
  const field=await budgetField(page);
  await saveMaterial(request,book.scene_id,'draft','Третя версія.');await refreshStory(page);
  await expect(prose(page)).toHaveText('Третя версія.');await commentsRead(page);
  await expect(field).toBeFocused();
  await field.blur();
  await saveMaterial(request,book.scene_id,'draft','Четверта версія.');await refreshStory(page);
  await expect(prose(page)).toHaveText('Четверта версія.');await commentsRead(page);
  await expect(page.locator('body')).toBeFocused();
});

test('new comments return the caret to its place in the text',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await expect(prose(page)).toBeFocused();
  // The comment button needs a selection: once it is enabled, the editor knows the selected letter.
  await page.keyboard.press('Shift+ArrowRight');
  await expect(page.getByRole('button',{name:'Comment selection',exact:true})).toBeEnabled();
  const comments=await hold(page,'**/api/scenes/*/comments*');
  try{
    await page.evaluate(()=>document.dispatchEvent(new Event('draft-comments-changed')));await comments.asked;
    comments.release();await commentsRead(page);
    await expect(prose(page)).toBeFocused();
    await page.keyboard.type('|');
    await expect(prose(page)).toHaveText('|ерша чернетка.');
  }finally{comments.release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('an open comment that new comments close returns the caret to the text',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await expect(prose(page)).toBeFocused();
  await page.keyboard.press('Shift+ArrowRight');
  await page.getByRole('button',{name:'Comment selection',exact:true}).click();
  const popup=page.locator('#author-comment-popover:popover-open');
  await expect(popup.locator('textarea')).toBeFocused();
  await page.evaluate(()=>document.dispatchEvent(new Event('draft-comments-changed')));
  await expect(popup).toHaveCount(0);await commentsRead(page);
  await expect(prose(page)).toBeFocused();
});

test('a version that arrives while the comments are read keeps the caret of the opening',async({page,request})=>{
  const book=await caretBook(request),comments=await hold(page,'**/api/scenes/*/comments*');
  try{
    await page.goto(caretUrl(book));await comments.asked;
    await saveMaterial(request,book.scene_id,'draft','Друга версія.');await refreshStory(page);
    await expect(prose(page)).toHaveText('Друга версія.');
    comments.release();await commentsRead(page);
    await expect(prose(page)).toBeFocused();
  }finally{comments.release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a draft shown by another action leaves the focus alone',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await tab(page,'plan').click();await opened(page,'plan');
  await page.evaluate(()=>{document.activeElement.blur();return import('/static/workspace-commands.js').then(module=>module.invokeWorkspaceCommand('show','draft'))});
  await opened(page,'draft');await commentsRead(page);
  await expect(page.locator('body')).toBeFocused();
});

test('an arrow key on the tabs does not take the focus back from a field',async({page,request})=>{
  await openDraft(page,await caretBook(request));
  await tab(page,'brief').click();await opened(page,'brief');
  const field=await budgetField(page),versions=await hold(page,'**/api/versions/*');
  try{
    await tab(page,'brief').focus();await page.keyboard.press('ArrowRight');await versions.asked;
    await field.focus();
    versions.release();await opened(page,'draft');await commentsRead(page);
    await page.keyboard.type('12');
    await expect(field).toHaveValue('12');
  }finally{versions.release();await page.unrouteAll({behavior:'ignoreErrors'})}
});
