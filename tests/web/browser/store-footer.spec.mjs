import {test,expect} from '../../../frontend/browser-test.mjs';

// R20-WORKSPACE: «Use as prose» sits on the main panel of the Draft tab, left of the primary action.
test('use as prose sits left of the primary action on the draft tab',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);
  const take=page.locator('#workspace-use-draft'),primary=page.locator('#workspace-primary');
  await expect(take).toBeVisible();
  await expect(take).toHaveAccessibleName(/Use as prose|Взяти як прозу/);
  expect(await take.evaluate(el=>!!(el.compareDocumentPosition(document.querySelector('#workspace-primary'))&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  expect(await take.evaluate(el=>el.closest('.editor-toolbar')!==null)).toBe(true);
  await page.locator('[data-mode="plan"]').click();
  await expect(take).toBeHidden();
  await page.locator('[data-mode="draft"]').click();
  await take.click();
  await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
  await expect(page.locator('#current-kind')).toHaveText(/PROSE|ПРОЗА/);
  const scene=(await(await request.get(`/api/stories/${fixture.story_id}`)).json()).scenes.find(s=>s.id===fixture.scene_id);
  const prose=await(await request.get(`/api/versions/${scene.heads.prose}`)).json();
  expect(prose.text).toContain('Лєра побачила **зорі**.');
  expect(prose.version.content_format).toBe('markdown');
  await expect(primary).toBeVisible();
});

// STORE-FOOTER-S01: the Store footer keeps the statistics materials, the history and the run controls only.
test.describe('Store edition footer',()=>{
  test.afterEach(async({request})=>{await request.post('/test-build-edition',{data:{edition:'full'}})});
  test('Store footer keeps only what an author needs',async({page,request})=>{
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json();
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);
    await expect(page.locator('#workspace-primary')).toBeVisible();
    for(const selector of ['#run-options','.workspace-extra','#generation-controls','#pause-each'])await expect(page.locator(selector)).toHaveCount(0);
    await expect(page.locator('#workspace-history')).toHaveCount(1);
    const stats=page.locator('#scene-statistics details');
    await stats.locator('summary').click();
    await expect(stats).toContainText(/Current prose: .* whole story\)|Поточна проза: .* весь твір\)/);
    await expect(stats.locator('select')).toHaveCount(0);
    await expect(stats.locator('h3')).toHaveCount(1);
    expect(errors).toEqual([]);
  });
  // STORE-FOOTER-S02: text versions only, three actions (on an outline head «This is already my text» shows as well, SCENE-OUTLINE-S08);
  // restore saves a new author version in the version's format.
  test('Store history views, compares and restores text versions',async({page,request})=>{
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json(),scene=fixture.scene_id;
    const history=async()=>(await(await request.get(`/api/scenes/${scene}/versions`)).json());
    const save=async(text,content_format)=>{const {scene:current}=await history();expect((await request.post(`/api/scenes/${scene}/prose`,{data:{text,expected_revision:current.revision,content_format}})).ok()).toBe(true)};
    await save('Нова **проза**.','markdown');await save('Третя проза.','plain');
    let data=await history();
    const markdown=data.versions.find(v=>v.kind==='manual'&&v.content_format==='markdown'),plain=data.versions.find(v=>v.kind==='manual'&&v.id!==data.scene.heads.prose&&v.content_format==='plain');
    await page.goto(`/stories/${fixture.story_id}?scene=${scene}&material=prose`);
    await page.locator('#workspace-history summary').click();
    const list=page.locator('#history-version');
    await expect(list.locator('option')).toHaveCount(data.versions.filter(v=>['draft','edited','manual'].includes(v.kind)).length);
    const labels=await list.locator('option').allTextContents();
    for(const label of labels)expect(label).toMatch(/^(Draft|Prose|Edited) · /);
    const buttons=page.locator('#version-panel > button:visible');
    await expect(buttons).toHaveText(['View version','Compare with the current text','Restore this version']);
    const restore=buttons.nth(2);
    await list.selectOption(data.scene.heads.prose);await expect(restore).toBeDisabled();
    await list.selectOption(plain.id);await buttons.nth(1).click();
    await expect(page.locator('#version-panel .comparison')).toBeVisible();
    // A run that starts while the history is open disables restore at once.
    await list.selectOption(markdown.id);await expect(restore).toBeEnabled();
    const signal=async run=>page.evaluate(async run=>{const m=await import('/static/editor.js');m.state.workspaceRun=run;document.dispatchEvent(new CustomEvent('workspace-run-state',{detail:run}))},run);
    await signal({id:'fake',state:'running',request:{mode:'stage',stage:'draft'}});await expect(restore).toBeDisabled();
    await signal({id:'fake',state:'cancelled',request:{mode:'stage',stage:'draft'}});await expect(restore).toBeEnabled();
    await list.selectOption(markdown.id);await restore.click();
    await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
    await expect.poll(async()=>(await history()).scene.heads.prose).not.toBe(data.scene.heads.prose);
    data=await history();
    const head=await(await request.get(`/api/versions/${data.scene.heads.prose}`)).json();
    expect(head.text).toBe('Нова **проза**.');expect(head.version.content_format).toBe('markdown');expect(head.version.kind).toBe('manual');
    const count=data.versions.length;
    await expect(list).toBeVisible();
    await list.selectOption(markdown.id);await restore.click();
    await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
    await expect(page.locator('#notice')).toContainText('The text is already the same');
    expect((await history()).versions.length).toBe(count);
  });
  test('Store history restores a Markdown draft over a plain draft head',async({page,request})=>{
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json(),scene=fixture.scene_id;
    const history=async()=>(await(await request.get(`/api/scenes/${scene}/versions`)).json());
    let data=await history();const markdownDraft=data.scene.heads.draft;
    expect((await request.post(`/api/scenes/${scene}/draft`,{data:{text:'Проста чернетка.',expected_revision:data.scene.revision,content_format:'plain'}})).ok()).toBe(true);
    const count=data.versions.length,plainDraft=(await history()).scene.heads.draft;
    await page.goto(`/stories/${fixture.story_id}?scene=${scene}&material=draft`);
    await page.locator('#workspace-history summary').click();
    await page.locator('#history-version').selectOption(markdownDraft);
    await page.locator('#version-panel > button',{hasText:'Restore this version'}).click();
    await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
    // The version is stored before it becomes the head, so the head is the sign of a finished restore.
    await expect.poll(async()=>(await history()).scene.heads.draft).not.toBe(plainDraft);
    data=await history();
    expect(data.versions.length).toBe(count+2);
    const head=await(await request.get(`/api/versions/${data.scene.heads.draft}`)).json();
    expect(head.version.kind).toBe('draft');expect(head.version.content_format).toBe('markdown');expect(head.text).toContain('Лєра побачила **зорі**.');
  });
  // #586: a refresh of the book (also the page's own one after the load) draws the history again.
  test('the picked version survives a refresh of the book',async({page,request})=>{
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json(),scene=fixture.scene_id;
    const before=await(await request.get(`/api/scenes/${scene}/versions`)).json(),old=before.scene.heads.prose;
    expect((await request.post(`/api/scenes/${scene}/prose`,{data:{text:'Друга проза.',expected_revision:before.scene.revision,content_format:'plain'}})).ok()).toBe(true);
    await page.goto(`/stories/${fixture.story_id}?scene=${scene}&material=prose`);
    await page.locator('#workspace-history summary').click();
    const list=page.locator('#history-version');
    await list.selectOption(old);
    await list.evaluate(node=>{node.dataset.earlier='yes'});
    await page.evaluate(async()=>(await import('/static/editor.js')).refresh());
    await expect(page.locator('#history-version:not([data-earlier])')).toHaveCount(1);
    await expect(list).toHaveValue(old);
    await expect(page.locator('#version-panel > button',{hasText:'Restore this version'})).toBeEnabled();
  });
  test('a late history of the previous scene does not replace the one of the open scene',async({page,request})=>{
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json();
    const second=await(await request.post(`/api/stories/${fixture.story_id}/scenes`,{data:{title:'Друга сцена',beats:'План другої.'}})).json();
    let release,seen;const gate=new Promise(resolve=>{release=resolve}),hit=new Promise(resolve=>{seen=resolve});
    const url=`**/api/scenes/${fixture.scene_id}/versions`;
    await page.route(url,async route=>{seen();await gate;await route.continue()});
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=prose`);
    await hit;
    const drawn=page.waitForResponse(`**/api/scenes/${second.id}/versions`);
    await page.evaluate(async id=>{const {state,selectScene}=await import('/static/editor.js');await selectScene(state.view.scenes.find(scene=>scene.id===id))},second.id);
    await (await drawn).finished();
    await expect(page.locator('#history-version')).toHaveCount(1);
    await expect(page.locator('#history-version option')).toHaveCount(0);
    const late=page.waitForResponse(url);release();await (await late).finished();
    await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,150)));
    await expect(page.locator('#history-version option')).toHaveCount(0);
  });
  test('Store restore sends nothing when the author starts typing while the version loads',async({page,request})=>{
    await request.post('/test-build-edition',{data:{edition:'store'}});
    const fixture=await(await request.post('/test-fixture')).json(),scene=fixture.scene_id;
    const history=async()=>(await(await request.get(`/api/scenes/${scene}/versions`)).json());
    let data=await history();
    expect((await request.post(`/api/scenes/${scene}/prose`,{data:{text:'Друга проза.',expected_revision:data.scene.revision,content_format:'plain'}})).ok()).toBe(true);
    data=await history();
    const old=data.versions.find(v=>v.kind==='manual'&&v.id!==data.scene.heads.prose);
    await page.goto(`/stories/${fixture.story_id}?scene=${scene}&material=prose`);
    await page.locator('#workspace-history summary').click();
    await page.locator('#history-version').selectOption(old.id);
    let release;const gate=new Promise(resolve=>{release=resolve});const posts=[];
    page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith(`/api/scenes/${scene}/prose`))posts.push(r.url())});
    await page.route(`**/api/versions/${old.id}`,async route=>{await gate;await route.continue()});
    await page.locator('#version-panel > button',{hasText:'Restore this version'}).click();
    await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
    await page.locator('#workspace-material .ProseMirror').click();
    await page.keyboard.type('Нове речення. ');
    release();
    await page.waitForTimeout(500);
    expect(posts).toEqual([]);
    expect((await history()).scene.heads.prose).toBe(data.scene.heads.prose);
  });
  test('focus mode hides the moved secondary actions',async({page,request})=>{
    const fixture=await(await request.post('/test-fixture')).json();
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);
    await expect(page.locator('#workspace-use-draft')).toBeVisible();
    await page.locator('#workspace-focus').click();
    await expect(page.locator('#workspace-use-draft')).toBeHidden();
    await page.keyboard.press('Escape');
    await page.locator('[data-mode="prose"]').click();
    await expect(page.locator('#workspace-edit-prose')).toBeVisible();
    await page.locator('#workspace-focus').click();
    await expect(page.locator('#workspace-edit-prose')).toBeHidden();
  });
  test('full edition keeps run options and extra actions',async({page,request})=>{
    const fixture=await(await request.post('/test-fixture')).json();
    await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);
    await expect(page.locator('#run-options')).toHaveCount(1);
    await expect(page.locator('.workspace-extra #generation-controls')).toHaveCount(1);
    const stats=page.locator('#scene-statistics details');
    await stats.locator('summary').click();
    await expect(stats.locator('select')).toHaveCount(1);
  });
});
