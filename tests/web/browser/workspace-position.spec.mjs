import {test,expect} from '../../../frontend/browser-test.mjs';
async function selectSecond(page){
  if(test.info().project.name==='mobile'){
    const option=await page.locator('#scene-select-mobile option').nth(1).getAttribute('value');await page.locator('#scene-select-mobile').selectOption(option);
  }else await page.locator('#scene-list .scene-item').nth(1).click();
}

test('reload restores scene and material separately for each story',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await page.goto(`/stories/${fixture.story_id}`);await expect(page.locator('#scene-list .scene-item')).toHaveCount(2);
  await selectSecond(page);await page.locator('#mode-tabs [data-mode="draft"]').click();
  // The remembered place is written once the material has loaded (spec §2 п. 5).
  await opened(page,'draft');
  await page.reload();
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  const other=await(await request.post('/test-fixture')).json();await page.goto(`/stories/${other.story_id}`);
  await expect(page.locator('#mode-tabs [data-mode="plan"]')).toHaveAttribute('aria-selected','true');
  await page.locator('#mode-tabs [data-mode="prose"]').click();
  await page.goto(`/stories/${fixture.story_id}`);
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  // A direct link intentionally overrides the browser's remembered position.
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
  await opened(page,'prose');
  await selectSecond(page);await page.locator('#mode-tabs [data-mode="memory"]').click();await opened(page,'memory');await page.reload();
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
  await expect(page.locator('#mode-tabs [data-mode="memory"]')).toHaveAttribute('aria-selected','true');
});


test('deleted scene falls back to first available outline',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Тимчасова сцена'}})).json();
  await page.goto(`/stories/${fixture.story_id}`);await expect(page.locator('#scene-list .scene-item')).toHaveCount(2);
  await selectSecond(page);await page.locator('#mode-tabs [data-mode="memory"]').click();await opened(page,'memory');
  const deleted=await request.post(`/api/scenes/${second.id}/trash`,{data:{story_id:fixture.story_id,expected_revision:second.revision}});expect(deleted.ok()).toBeTruthy();
  await page.reload();await expect(page.locator('#scene-title')).toHaveText('Зорі над парком');
  await expect(page.locator('#mode-tabs [data-mode="plan"]')).toHaveAttribute('aria-selected','true');
});

test('restricted storage still restores the current URL',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.addInitScript(()=>Object.defineProperty(window,'localStorage',{get(){throw new DOMException('blocked','SecurityError');}}));
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
  await expect(page.locator('#mode-tabs [data-mode="prose"]')).toHaveAttribute('aria-selected','true');
  // The URL names the draft once it has loaded (spec §2 п. 5), not when its tab turns active.
  await page.locator('#mode-tabs [data-mode="draft"]').click();await opened(page,'draft');await page.reload();
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
});

test('history viewing does not replace the remembered current material',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await opened(page,'draft');
  const refs=await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json();
  await page.locator('#workspace-history summary').click();await page.locator('#history-version').selectOption(refs.scene.heads.prose);
  await page.getByRole('button',{name:/Переглянути версію|View version/,exact:true}).click();
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','false');await page.reload();
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  const saved=await page.evaluate(id=>JSON.parse(localStorage.getItem('obscura.workspace.v1.'+id)),fixture.story_id);
  expect(Object.keys(saved).sort()).toEqual(['material','scene_id']);
});

// WORKSPACE-TRANSITION (spec §2): the scene and tab chosen together open in one step, with «Завантаження…» until the
// material arrives; a manual scene choice keeps the tab, or takes the furthest filled one.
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
async function addDraft(request,sceneId,text){
  const refs=await(await request.get(`/api/scenes/${sceneId}/versions`)).json();
  const saved=await request.post(`/api/scenes/${sceneId}/draft`,{data:{text,expected_revision:refs.scene.revision}});
  expect(saved.status()).toBe(200);
}

test('a linked material opens on its own tab and never shows the plan first',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  // Every value written into the plain editor, including the programmatic ones that fire no input event.
  await page.addInitScript(()=>{
    window.__editorValues=[];
    const own=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value');
    Object.defineProperty(HTMLTextAreaElement.prototype,'value',{configurable:true,get(){return own.get.call(this)},
      set(value){if(this.id==='editor')window.__editorValues.push(String(value));own.set.call(this,value)}});
  });
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    await expect(tab(page,'prose')).toHaveAttribute('aria-selected','true');
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    expect([...new Set(await page.evaluate(()=>window.__editorValues))]).toEqual(['']);
    release();
    await opened(page,'prose');
    await expect(page.locator('.ProseMirror')).toContainText('Літеральні');
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a scene click from the draft opens the draft of the next scene',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await addDraft(request,second.id,'Друга чернетка.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  await chooseScene(page,1);
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
  await opened(page,'draft');
  await expect(page.locator('.ProseMirror')).toHaveText('Друга чернетка.');
});

test('a scene click from the draft opens memory, the furthest filled, of a scene without a draft',async({page,request})=>{
  const fixture=await(await request.post('/test-core-review')).json();
  await addDraft(request,fixture.scene_id,'Чернетка гостя.');
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  await chooseScene(page,0);
  await expect(page.locator('#scene-title')).toHaveText('Ранок');
  await opened(page,'memory');
});

test('the next scene action from memory opens the plan of the next scene',async({page,request})=>{
  const fixture=await(await request.post('/test-core-review')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.first_scene_id}&material=memory`);await opened(page,'memory');
  await page.locator('#workspace-primary').click();
  await expect(page.locator('#scene-title')).toHaveText('Гість');
  await opened(page,'plan');
});

test('a scene click over unsaved text asks once',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}});
  await page.addInitScript(()=>{
    window.__dialogs=0;const own=HTMLDialogElement.prototype.showModal;
    HTMLDialogElement.prototype.showModal=function(){window.__dialogs++;return own.call(this)};
  });
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=plan`);await opened(page,'plan');
  await page.locator('#editor').fill('Новий план без збереження.');
  await chooseScene(page,1);
  const dialog=page.locator('dialog[open]');
  await dialog.locator('.app-dialog-actions button').nth(1).click();
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');
  await opened(page,'plan');
  await expect(page.locator('#editor')).toHaveValue('Прогулянка.');
  expect(await page.evaluate(()=>window.__dialogs)).toBe(1);
});

test('a refresh after a failed load does not start another load by itself',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const inFlight=new Set();page.on('request',r=>inFlight.add(r));for(const event of ['requestfinished','requestfailed'])page.on(event,r=>inFlight.delete(r));
  const versionReads=[],listReads=[];
  page.on('request',r=>{const path=new URL(r.url()).pathname;if(/^\/api\/versions\/[^/]+$/.test(path))versionReads.push(path.split('/').pop());if(path===`/api/scenes/${fixture.scene_id}/versions`)listReads.push(path)});
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}));
  try{
    const refs=await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json();
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    await expect(page.locator('#workspace-material .material-load-failure')).toBeVisible();
    // The page has read the version list of the scene once, and every request of the opening is over.
    await expect.poll(()=>listReads.length).toBe(1);
    await expect.poll(()=>inFlight.size).toBe(0);
    // A change made elsewhere moves the prose head; the return to the page refreshes the view (story-refreshed).
    const changed=await request.post(`/api/scenes/${fixture.scene_id}/prose`,{data:{text:'Проза ззовні.',expected_revision:refs.scene.revision}});
    expect(changed.status()).toBe(200);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await expect.poll(()=>listReads.length).toBe(2);
    expect(versionReads).toEqual([refs.scene.heads.prose]);
    await expect(page.locator('#workspace-material .material-load-failure')).toBeVisible();
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a refresh during a load does not start a second load',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await addDraft(request,second.id,'Друга чернетка.');
  const head=(await(await request.get(`/api/scenes/${second.id}/versions`)).json()).scene.heads.draft;
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  const versionReads=[],listReads=[];
  page.on('request',r=>{const path=new URL(r.url()).pathname;if(/^\/api\/versions\/[^/]+$/.test(path))versionReads.push(path.split('/').pop());if(path===`/api/scenes/${second.id}/versions`)listReads.push(path)});
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect.poll(()=>listReads.length).toBe(1);
    // A change made elsewhere that leaves the loading head alone; the return to the page refreshes the view.
    const added=await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Третя сцена'}});
    expect(added.status()).toBe(200);
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await expect.poll(()=>listReads.length).toBe(2);
    expect(versionReads).toEqual([head]);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    release();
    await opened(page,'draft');
    await expect(page.locator('.ProseMirror')).toHaveText('Друга чернетка.');
    expect(versionReads).toEqual([head]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('a scene removed elsewhere falls back to the plan, not to the material the page opened with',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);await opened(page,'prose');
  await chooseScene(page,1);
  await expect(page.locator('#scene-title')).toHaveText('Друга сцена');await opened(page,'plan');
  const trashed=await request.post(`/api/scenes/${second.id}/trash`,{data:{story_id:fixture.story_id,expected_revision:second.revision}});
  expect(trashed.status()).toBe(200);
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(page.locator('#scene-title')).toHaveText('Зорі над парком');
  await opened(page,'plan');
  await expect(page.locator('#editor')).toHaveValue('Сцена 1: Зорі над парком\nДії: Лєра дивиться на зорі.');
});

// WORKSPACE-TRANSITION (spec §2 п. 6, §4): actions wait while the material loads (the browser tests run in English); the author comments of the target draft,
// which load on their own, do not turn Save back on over the empty buffer.
test('actions and Save stay off while the draft of another scene loads',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'Прогулянка.'}})).json();
  await addDraft(request,second.id,'Друга чернетка.');
  const listed=(await(await request.get(`/api/scenes/${second.id}/versions`)).json()).versions.length;
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await opened(page,'draft');
  const view=page.locator('#version-panel button').filter({hasText:/^View version$/});
  await expect(view).toBeEnabled();
  const inFlight=new Set(),comments=[];
  page.on('request',r=>{inFlight.add(r.url());if(new URL(r.url()).pathname===`/api/scenes/${second.id}/comments`)comments.push(r.url())});for(const event of ['requestfinished','requestfailed'])page.on(event,r=>inFlight.delete(r.url()));
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await chooseScene(page,1);
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    // The target scene's history list arrives while its material is held.
    await expect(page.locator('#history-version option')).toHaveCount(listed);
    // Every other request of the switch (the history list, the draft's author comments) has answered.
    await expect.poll(()=>[...inFlight].filter(url=>!/\/api\/versions\/[^/]+$/.test(new URL(url).pathname))).toEqual([]);
    // The author comments of the target draft wait for its text: nothing to attach them to yet.
    expect(comments).toEqual([]);
    await expect(page.locator('#save-text')).toBeDisabled();
    await expect(page.locator('#workspace-primary')).toBeDisabled();
    await expect(page.locator('#workspace-hint')).toHaveText('The material is loading');
    await expect(view).toBeDisabled();
    await expect(view).toHaveAttribute('title','The material is loading');
    release();
    await opened(page,'draft');
    await expect(page.locator('.ProseMirror')).toHaveText('Друга чернетка.');
    await expect.poll(()=>comments.length).toBe(1);
    await expect(page.locator('#save-text')).toBeEnabled();
    await expect(view).toBeEnabled();
    await expect(page.locator('#workspace-hint')).not.toHaveText('The material is loading');
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});

test('after a failed load the scene actions stay off and the history works',async({page,request})=>{
  // A book with a synthetic auditor and two unchecked scenes, so «Book validation» has no reason of its own to stay off.
  const fixture=await(await request.post('/test-book-validation')).json();
  await page.route('**/api/versions/*',route=>route.fulfill({status:500,json:{detail:'Synthetic load failure'}}));
  try{
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.second_id}&material=prose`);
    await expect(page.locator('#workspace-material .material-load-failure p')).toHaveText('Synthetic load failure');
    await expect(page.locator('#save-text')).toBeDisabled();
    await expect(page.locator('#workspace-primary')).toBeDisabled();
    await expect(page.locator('#workspace-hint')).toHaveText('The material did not load');
    await expect(page.locator('#version-panel button').filter({hasText:/^View version$/})).toBeEnabled();
    // An action over the book, not the scene, stays available (spec §2 п. 6).
    await page.locator('#story-menu-toggle').click();
    await expect(page.locator('#story-menu-validate')).toBeEnabled();
  }finally{await page.unrouteAll({behavior:'ignoreErrors'})}
});

// WORKSPACE-TRANSITION (spec §2 п. 2): the tab chrome that depends only on the tab («Edit prose», the Stylist mode) is
// drawn at once and stays disabled while the material loads, so the primary button does not move when actions turn on.
test('the prose chrome is drawn disabled while the prose loads and the primary button keeps its place',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  const inFlight=new Set();page.on('request',r=>inFlight.add(r));for(const event of ['requestfinished','requestfailed'])page.on(event,r=>inFlight.delete(r));
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=plan`);await opened(page,'plan');
  const repeat=page.locator('#workspace-edit-prose'),stylist=page.locator('#workspace-stylist-mode-wrap'),primary=page.locator('#workspace-primary');
  let release;const held=new Promise(resolve=>{release=resolve});
  await page.route('**/api/versions/*',async route=>{await held;await route.continue()});
  try{
    await tab(page,'prose').click();
    await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','true');
    await expect(repeat).toBeVisible();await expect(repeat).toBeDisabled();
    await expect(stylist).toBeVisible();await expect(page.locator('#workspace-stylist-mode')).toHaveAttribute('aria-disabled','true');
    await expect(primary).toBeDisabled();
    const loading=await primary.boundingBox();
    release();
    await opened(page,'prose');
    // The fixture story is written by the chat, so the primary action stays off for its own reason; the edit action turns on.
    await expect(page.locator('#workspace-hint')).toHaveText('The chat does this step through MCP.');
    await expect.poll(()=>inFlight.size).toBe(0);
    await expect(repeat).toBeEnabled();
    await expect(page.locator('#workspace-stylist-mode')).toHaveAttribute('aria-disabled','false');
    const loaded=await primary.boundingBox();
    expect([loaded.x,loaded.y]).toEqual([loading.x,loading.y]);
  }finally{release();await page.unrouteAll({behavior:'ignoreErrors'})}
});
