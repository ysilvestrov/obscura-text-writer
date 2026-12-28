import {test,expect} from '../../../frontend/browser-test.mjs';

// WORKSPACE-TRANSITION: the draft is in the editor once its tab is selected and the material panel is no longer busy.
const draftLoaded=async page=>{
  await expect(page.locator('#mode-tabs [data-mode="draft"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
};

test('one saved rewrite, draft-only review, partial apply and cleared notes',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await expect(page.locator('#author-general')).toBeEnabled();
  await expect(page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true})).toBeDisabled();
  await page.locator('#author-general').fill('Скоротити й зробити виразнішим.');
  let dialogs=0;await page.addLocatorHandler(page.locator('.app-dialog'),async dialog=>{dialogs++;await dialog.locator('.app-dialog-actions button').last().click();});
  const button=page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true});
  await expect(button).not.toHaveClass(/secondary/);
  const settings=await(await request.get(`/api/stories/${fixture.story_id}/settings`)).json();
  const writer=settings.roles.writer.provider;
  await expect(page.locator('.rewrite-telemetry')).toHaveText(new RegExp(`${writer.provider} / ${writer.model} · (до 1 викл\\.|up to 1 calls)`));
  await button.focus();await expect(page.locator('#rewrite-telemetry-details')).toBeVisible();
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  const review=page.locator('#assisted-review');
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  expect(dialogs).toBe(0);
  await review.screenshot({path:test.info().outputPath('r23-ui-rewrite.png')});
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','false');
  await expect(review.locator('input[type=checkbox]:checked')).toHaveCount(0);
  await review.locator('input[type=checkbox]').first().check();
  await review.getByRole('button',{name:/Показати вибраний текст|Preview edited text/,exact:true}).click();
  await expect(review.locator('.copyedit-selected-text')).toContainText('сузір’я');
  await review.locator('[data-review-accept]').click();
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
  await expect(page.locator('#author-general')).toHaveValue('');
  await draftLoaded(page);
  const sources=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(sources.comment_set.general).toBe('');
  const selectAll=review.locator('[data-review-select-all]');
  await expect(review.locator('input:checked')).toHaveCount(1);
  await expect(selectAll).toBeEnabled();
  await expect(review.locator('[data-review-accept]')).toBeDisabled();
  await expect(review.locator('[data-review-reselect]')).toBeVisible();
});

for(const [name,decide,note] of [
  ['accepted part',async review=>{await review.locator('input[type=checkbox]').first().check();await review.getByRole('button',{name:'Preview edited text',exact:true}).click()},''],
  ['rejection of everything',async review=>{await review.getByRole('button',{name:'Preview edited text',exact:true}).click()},'Скоротити.'],
]){
  test(`the run stops asking for a decision after the ${name}`,async({page,request})=>{
    // R20-WORKSPACE-S03 (#710): the page shows the state the decision gave the run, without a reload.
    const fixture=await(await request.post('/test-fixture')).json();
    await page.goto(`/stories/${fixture.story_id}`);
    await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
    await page.locator('[data-ui-locale="en"]').click();
    await page.locator('#author-general').fill('Скоротити.');
    await page.getByRole('button',{name:'Rewrite from comments',exact:true}).click();
    const review=page.locator('#assisted-review'),summary=page.locator('.run-summary-text'),jump=page.locator('#run-jump');
    await expect(review.locator('.copyedit-item')).toHaveCount(2);
    await expect(summary).toHaveText(/^Author decision required · /);
    await expect(jump).toBeVisible();
    await decide(review);
    await review.locator('[data-review-accept]').click();
    await expect(summary).toHaveText(/^Completed · /);
    await expect(jump).toBeHidden();
    await expect(page.locator('#author-general')).toHaveValue(note);
  });
}

test('a decided rewrite can be changed until the draft or its comments change',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  const prose=page.locator('.ProseMirror'),general=page.locator('#author-general');
  await expect(general).toBeEnabled();const original=await prose.innerText();
  await general.fill('Моя вказівка.');
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  const review=page.locator('#assisted-review'),accept=review.locator('[data-review-accept]'),hint=review.locator('[data-review-reselect]');
  const refresh=review.getByRole('button',{name:/Оновити перегляд|Refresh preview/,exact:true});
  await expect(review.locator('.copyedit-item')).toHaveCount(2);await expect(hint).toBeHidden();
  const before=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  await review.locator('input[type=checkbox]').first().check();
  await review.getByRole('button',{name:/Показати вибраний текст|Preview edited text|Переглянути виправлений текст/,exact:true}).click();
  await accept.click();
  await expect(prose).toContainText('сузір’я');await expect(general).toHaveValue('');
  await expect(hint).toBeVisible();await expect(accept).toBeDisabled();
  await expect(review.locator('input:checked')).toHaveCount(1);
  await page.screenshot({path:test.info().outputPath('rewrite-reselect.png'),fullPage:true});
  await review.locator('input:checked').uncheck();
  await review.getByRole('button',{name:/Preview edited text|Переглянути виправлений текст/,exact:true}).click();
  await accept.click();
  await expect(general).toHaveValue('Моя вказівка.');expect(await prose.innerText()).toBe(original);
  const after=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(after.source_version_id).toBe(before.source_version_id);
  await expect(hint).toBeVisible();await expect(refresh).toBeVisible();
  await general.fill('Інша вказівка.');await page.locator('#save-text').click();
  await expect(review.locator('[role=status]')).toContainText(/чернетку чи коментарі відтоді змінено|draft or comments have changed since/);
  await expect(refresh).toBeHidden();await expect(hint).toBeHidden();await expect(accept).toBeDisabled();
  await general.fill('Моя вказівка.');await page.locator('#save-text').click();
  await expect(hint).toBeVisible();await expect(refresh).toBeVisible();
});

test('failed save keeps notes and makes no rewrite call',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await expect(page.locator('#author-general')).toBeEnabled();
  await page.locator('#author-general').fill('Моя вказівка.');
  let preflights=0,runPosts=0;page.on('request',r=>{if(r.method()==='POST'&&r.url().includes('/rewrites/preflight'))preflights++;if(r.method()==='POST'&&r.url().endsWith('/api/runs'))runPosts++});
  await page.route(`**/api/scenes/${fixture.scene_id}/draft`,route=>route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:'Save conflict'})}));
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Save conflict');
  await expect(page.locator('#author-general')).toHaveValue('Моя вказівка.');
  const runs=await(await request.get(`/api/stories/${fixture.story_id}/runs`)).json();
  expect(runs.runs).toHaveLength(0);expect(preflights).toBe(0);expect(runPosts).toBe(0);
  await expect(page.locator('#save-state')).toHaveText(/Незбережено|Unsaved/);
});


test('failed preflight keeps saved notes and starts no run',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await page.locator('#author-general').fill('Моя вказівка.');
  await page.route('**/rewrites/preflight',route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ready:false,reason:'Preflight failed'})}));
  let runPosts=0;page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/runs'))runPosts++});
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  await expect(page.locator('#notice')).toContainText('Preflight failed');
  await expect(page.locator('#author-general')).toHaveValue('Моя вказівка.');expect(runPosts).toBe(0);
});


test('preflight warnings remain visible without a dialog',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await page.locator('#author-general').fill('Моя вказівка.');
  await page.route('**/rewrites/preflight',async route=>{const response=await route.fetch();const data=await response.json();data.warnings=['Synthetic warning'];await route.fulfill({response,json:data})});
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  await expect(page.locator('#rewrite-warnings')).toContainText('Synthetic warning');
  await expect(page.locator('.app-dialog')).toHaveCount(0);
});


test('reject all preserves comments and creates no duplicate draft',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await expect(page.locator('#author-general')).toBeEnabled();await page.locator('#author-general').fill('Моя вказівка.');
  await page.addLocatorHandler(page.locator('.app-dialog'),async dialog=>{await dialog.locator('.app-dialog-actions button').last().click()});
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  const review=page.locator('#assisted-review');await expect(review.locator('.copyedit-item')).toHaveCount(2);
  const before=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  await review.locator('[data-review-accept]').click();
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
  await expect(page.locator('#author-general')).toHaveValue('Моя вказівка.');
  const after=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(after.source_version_id).toBe(before.source_version_id);expect(after.comment_set.id).toBe(before.comment_set.id);
});


test('rewrite never substitutes another tab notes for the locally reviewed set',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);await expect(page.locator('#author-general')).toBeEnabled();
  await page.locator('#author-general').fill('Моя збережена вказівка.');await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText(/Збережено|Saved/);
  const before=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  const source=await(await request.get(`/api/versions/${before.source_version_id}`)).json();
  const other=await request.post(`/api/scenes/${fixture.scene_id}/draft`,{data:{text:source.text,content_format:source.version.content_format,expected_revision:before.scene.revision,expected_source_version_id:source.version.id,expected_comments_revision:before.expected_comments_revision,comment_set:{general:'Інша вкладка.',comments:[]}}});expect(other.ok()).toBeTruthy();
  await page.addLocatorHandler(page.locator('.app-dialog'),async dialog=>{await dialog.locator('.app-dialog-actions button').last().click()});
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  await expect(page.locator('#notice')).toContainText(/Коментарі змінено|Comments changed/);
  await expect(page.locator('#author-general')).toHaveValue('Моя збережена вказівка.');
  expect((await(await request.get(`/api/stories/${fixture.story_id}/runs`)).json()).runs).toHaveLength(0);
});


test('select all rewrite changes is local and still requires matching assembled preview',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await page.locator('[data-ui-locale="en"]').click();
  await page.locator('#author-general').fill('Make both sentences vivid.');
  await page.addLocatorHandler(page.locator('.app-dialog'),async dialog=>{await dialog.locator('.app-dialog-actions button').last().click()});
  await page.getByRole('button',{name:'Rewrite from comments',exact:true}).click();
  const review=page.locator('#assisted-review'),all=review.locator('[data-review-select-all]');
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  await expect(review.locator('input:checked')).toHaveCount(0);
  const before=(await(await request.get(`/api/scenes/${f.scene_id}/comments`)).json());
  let mutations=0;page.on('request',r=>{if(r.method()==='POST'||r.method()==='PUT'||r.method()==='PATCH')mutations++;});
  await expect(all).toHaveText('Select all changes');
  await all.click();
  await expect(review.locator('input:checked')).toHaveCount(2);
  await expect(all).toHaveText('Clear all changes');await expect(all).toBeEnabled();await expect(review.locator('[data-review-accept]')).toBeDisabled();
  expect(mutations).toBe(0);
  const after=(await(await request.get(`/api/scenes/${f.scene_id}/comments`)).json());
  expect(after).toEqual(before);
  await page.locator('[data-ui-locale="uk"]').click();
  await expect(review.getByRole('button',{name:'Зняти всі позначки',exact:true})).toBeEnabled();
  await expect(review.locator('input:checked')).toHaveCount(2);
  await review.getByRole('button',{name:'Переглянути виправлений текст',exact:true}).click();
  await expect(review.locator('[data-review-accept]')).toBeEnabled();
  await review.locator('input[type=checkbox]').first().uncheck();
  await expect(review.locator('[data-review-accept]')).toBeDisabled();
  await review.getByRole('button',{name:'Обрати всі зміни',exact:true}).click();
  await expect(review.locator('[data-review-accept]')).toBeDisabled();
  await review.getByRole('button',{name:'Переглянути виправлений текст',exact:true}).click();
  await page.evaluate(()=>import('/static/api.js').then(m=>m.dismissNotice()));
  await all.evaluate(e=>e.scrollIntoView({block:'center'}));
  await page.screenshot({path:test.info().outputPath('rewrite-select-all.png')});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  await review.locator('[data-review-accept]').click();
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
  await expect(page.locator('.ProseMirror')).toContainText('сузір’я');
  await expect(page.locator('.ProseMirror')).toContainText('Вечір був');
  await expect(page.locator('#author-general')).toHaveValue('');
  await expect(review.locator('[data-review-select-all]')).toHaveText('Зняти всі позначки');
  await expect(review.locator('[data-review-accept]')).toBeDisabled();
});


test('select all invalidates an in-flight subset preview and is blocked during apply',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(page.locator('#author-general')).toBeEnabled();
  await page.locator('#author-general').fill('Update both sentences.');
  await page.locator('[data-ui-locale=en]').click();await page.addLocatorHandler(page.locator('.app-dialog'),async dialog=>{await dialog.locator('.app-dialog-actions button').last().click()});
  await page.getByRole('button',{name:'Rewrite from comments',exact:true}).click();
  const review=page.locator('#assisted-review'),all=review.locator('[data-review-select-all]'),apply=review.locator('[data-review-accept]');
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  await review.locator('input[type=checkbox]').first().check();
  let release;const gate=new Promise(r=>release=r);let requested=false;
  await page.route('**/rewrites/*/selection-preview',async route=>{requested=true;const response=await route.fetch();await gate;await route.fulfill({response});});
  await review.getByRole('button',{name:'Preview edited text',exact:true}).click();
  await expect.poll(()=>requested).toBe(true);await all.click();
  const late=page.waitForResponse(r=>r.url().endsWith('/selection-preview'));release();
  await (await late).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(review.locator('.copyedit-selected-text')).toHaveText('Selection changed. Click “Preview edited text”.');
  await expect(review.getByRole('button',{name:'Preview edited text',exact:true})).toBeEnabled();
  await expect(apply).toBeDisabled();
  await page.unroute('**/rewrites/*/selection-preview');
  await review.getByRole('button',{name:'Preview edited text',exact:true}).click();await expect(apply).toBeEnabled();
  let finish;const applying=new Promise(r=>finish=r);
  await page.route('**/rewrites/*/apply',async route=>{await applying;await route.continue();});
  await apply.click();await expect(all).toBeDisabled();
  await expect(review.locator('input[type=checkbox]').first()).toBeDisabled();
  finish();await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
});


test('repeated activation during save queues only one rewrite',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await page.locator('#author-general').fill('Одна вказівка.');
  let release;const gate=new Promise(resolve=>release=resolve);let saves=0,runs=0;
  await page.route(`**/api/scenes/${fixture.scene_id}/draft`,async route=>{saves++;await gate;await route.continue()});
  page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/runs'))runs++});
  const button=page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true});
  await button.click();await expect.poll(()=>saves).toBe(1);await expect(button).toBeDisabled();
  await button.evaluate(e=>e.onclick());release();
  await expect(page.locator('#assisted-review .copyedit-item')).toHaveCount(2);
  expect(saves).toBe(1);expect(runs).toBe(1);
});

test('the author\'s own sentence is applied with the rewrite and stays editable',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  const prose=page.locator('.ProseMirror'),general=page.locator('#author-general');
  await expect(general).toBeEnabled();await general.fill('Моя вказівка.');
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  const review=page.locator('#assisted-review'),accept=review.locator('[data-review-accept]'),card=review.locator('.copyedit-variant');
  const preview=/Preview edited text|Переглянути виправлений текст/;
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  await review.locator('.copyedit-item').first().locator('.copyedit-icon-button').first().click();
  await card.locator('textarea').fill('Моє власне речення про вечір.');
  await card.locator('.copyedit-variant-actions button').first().click();
  await expect(card).toContainText('Моє власне речення про вечір.');await expect(accept).toBeDisabled();
  await review.getByRole('button',{name:preview,exact:true}).click();await accept.click();
  await expect(prose).toContainText('Моє власне речення про вечір.');await expect(general).toHaveValue('');
  await page.reload();await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  await expect(card).toContainText('Моє власне речення про вечір.');await expect(accept).toBeDisabled();
  await page.screenshot({path:test.info().outputPath('rewrite-variant.png'),fullPage:true});
  await card.locator('.copyedit-icon-button').first().click();
  await expect(card.locator('textarea')).toHaveValue('Моє власне речення про вечір.');
  await card.locator('textarea').fill('Інше речення про вечір.');
  await card.locator('.copyedit-variant-actions button').first().click();
  await review.getByRole('button',{name:preview,exact:true}).click();await accept.click();
  await expect(prose).toContainText('Інше речення про вечір.');await expect(prose).not.toContainText('Моє власне речення');
});

// EDIT-SENTENCE-GROUPS-S06: the field opens with the proposal, so its line breaks may differ from the draft's.
test('the author\'s sentence is applied when the rewrite joined two paragraphs',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);await page.locator('#mode-tabs [data-mode="draft"]').click();await draftLoaded(page);
  const general=page.locator('#author-general');
  await expect(general).toBeEnabled();await general.fill('Злий абзаци.');
  await page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true}).click();
  const review=page.locator('#assisted-review'),accept=review.locator('[data-review-accept]'),card=review.locator('.copyedit-variant');
  await expect(review.locator('.copyedit-item')).toHaveCount(1);
  await review.locator('.copyedit-icon-button').first().click();
  await expect(card.locator('textarea')).toHaveValue('Лєра побачила. Вечір був _спокійним_.');
  await card.locator('textarea').fill('Лєра побачила небо. Вечір був _спокійним_.');
  await card.locator('.copyedit-variant-actions button').first().click();
  await review.getByRole('button',{name:/Preview edited text|Переглянути виправлений текст/,exact:true}).click();
  await expect(accept).toBeEnabled();await accept.click();
  await expect(general).toHaveValue('');
  await expect(page.locator('.ProseMirror p')).toHaveText(['Лєра побачила небо. Вечір був спокійним.']);
});

// R20-WORKSPACE-S13: «Редагувати» accepts the shown rewrite and starts the Stylist in one press.
const openRewrite=async(page,request)=>{
  const fixture=await(await request.post('/test-editor-edits')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_id}&material=draft`);await draftLoaded(page);
  await expect(page.locator('#author-general')).toBeEnabled();await page.locator('#author-general').fill('Моя вказівка.');
  const applies=[],loops=[];
  page.on('request',r=>{
    if(r.method()!=='POST')return;
    if(/\/rewrites\/[^/]+\/apply$/.test(r.url()))applies.push(r.postDataJSON());
    if(r.url().endsWith('/api/runs')&&r.postDataJSON().request.mode==='edit_loop')loops.push(r.postDataJSON().request);
  });
  const rewrite=page.getByRole('button',{name:/Переписати за коментарями|Rewrite from comments/,exact:true});
  const review=page.locator('#assisted-review'),primary=page.locator('#workspace-primary');
  const head=async()=>(await(await request.get(`/api/stories/${fixture.story_id}`)).json()).scenes.find(s=>s.id===fixture.scene_id).heads.draft;
  return {fixture,applies,loops,rewrite,review,primary,head,preview:review.getByRole('button',{name:/Preview edited text|Переглянути виправлений текст/,exact:true})};
};

test('Edit accepts the previewed selection and edits exactly that draft',async({page,request})=>{
  const {applies,loops,rewrite,review,primary,head,preview}=await openRewrite(page,request);const before=await head();
  await rewrite.click();await expect(review.locator('.copyedit-item')).toHaveCount(2);
  // Nothing has been shown yet: one press must not reject the whole proposal.
  await expect(primary).toBeDisabled();
  await expect(page.locator('#workspace-hint')).toHaveText(/Перегляньте зібраний текст перед прийняттям|Review the assembled text before accepting/);
  await expect(rewrite).toBeDisabled();
  await expect(page.locator('#rewrite-hint')).toHaveText(/Спершу прийміть або відхиліть зміни Белетриста|Accept or reject the Scribe's changes first/);
  await review.locator('input[type=checkbox]').first().check();await expect(primary).toBeDisabled();
  await preview.click();await expect(primary).toBeEnabled();
  await expect(primary).toHaveAttribute('aria-label',/^(Прийняти й редагувати|Accept and edit)/);
  await expect(review.locator('[data-review-accept]')).toHaveText(/^(Лише прийняти|Accept only)$/);
  await page.screenshot({path:test.info().outputPath('accept-and-edit.png'),fullPage:true});
  await primary.click();
  await expect.poll(()=>loops.length).toBe(1);
  expect(applies.map(body=>body.selected_indices)).toEqual([[0]]);
  const after=await head();expect(after).not.toBe(before);
  expect([loops[0].editor_source_head,loops[0].editor_source_version_id]).toEqual(['draft',after]);
  await expect(page.locator('#copyedit-panel input[type=checkbox]')).toHaveCount(2);
  expect([applies.length,loops.length]).toEqual([1,1]);
});

test('Edit after a previewed empty selection rejects the rewrite and edits the original draft',async({page,request})=>{
  const {applies,loops,rewrite,review,primary,preview,head}=await openRewrite(page,request);
  await rewrite.click();await expect(review.locator('.copyedit-item')).toHaveCount(2);const saved=await head();
  await preview.click();await expect(primary).toBeEnabled();await primary.click();
  await expect.poll(()=>loops.length).toBe(1);
  expect(applies.map(body=>body.selected_indices)).toEqual([[]]);
  expect(loops[0].editor_source_version_id).toBe(saved);expect(await head()).toBe(saved);
});

test('a run that could not start keeps the accepted draft, another selection is accepted by the next press',async({page,request})=>{
  const {applies,loops,rewrite,review,primary,preview,head}=await openRewrite(page,request);
  await rewrite.click();await expect(review.locator('.copyedit-item')).toHaveCount(2);const before=await head();
  await page.route('**/api/runs',route=>route.request().method()==='POST'?route.fulfill({status:422,json:{detail:'The queue refused the run'}}):route.continue());
  await review.locator('input[type=checkbox]').first().check();await preview.click();await expect(primary).toBeEnabled();await primary.click();
  await expect(page.locator('#notice .notice-message')).toHaveText('The queue refused the run');
  const first=await head();expect(first).not.toBe(before);
  await expect(primary).toBeEnabled();await expect(primary).toHaveAttribute('aria-label',/^(Редагувати|Edit)/);
  await expect(review.locator('input:checked')).toHaveCount(1);
  // The other boxes are a new choice: the draft already accepted is not edited silently.
  await review.locator('input[type=checkbox]').nth(1).check();await expect(primary).toBeDisabled();
  await preview.click();await expect(primary).toBeEnabled();await primary.click();
  await expect.poll(()=>loops.length).toBe(2);
  const second=await head();expect(second).not.toBe(first);
  expect(applies.map(body=>body.selected_indices)).toEqual([[0],[0,1]]);
  expect(loops.map(body=>body.editor_source_version_id)).toEqual([first,second]);
});

test('both buttons wait while the rewrite runs and say why',async({page,request})=>{
  const {rewrite,review,primary}=await openRewrite(page,request);
  // The page keeps the queued state of the POST answer until its reads of the run are let through.
  let release;const gate=new Promise(resolve=>release=resolve);
  await page.route('**/api/runs/**',async route=>{await gate;await route.continue()});
  await rewrite.click();
  const wait=/Дочекайтеся поточного запуску|Wait for the current run/;
  await expect(page.locator('#rewrite-hint')).toHaveText(wait);
  await expect(rewrite).toBeDisabled();await expect(rewrite).toHaveAttribute('title',wait);
  release();
  await expect(review.locator('.copyedit-item')).toHaveCount(2);
  await expect(page.locator('#rewrite-hint')).toHaveText(/Спершу прийміть або відхиліть|Accept or reject/);await expect(rewrite).toBeDisabled();
  await expect(primary).toBeDisabled();
});

test('a page refresh in the middle of the launch does not refuse the run',async({page,request})=>{
  // The state of a decided run is read late and refreshes the story while «Редагувати» asks for the readiness.
  const {loops,primary}=await openRewrite(page,request);
  await page.locator('#author-general').fill('');
  await page.reload();await draftLoaded(page);await expect(primary).toBeEnabled();
  await page.route('**/readiness?*operation=edit_loop*',async route=>{
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent('story-refreshed')));await route.continue();
  },{times:1});
  await primary.click();
  await expect.poll(()=>loops.length).toBe(1);
});
