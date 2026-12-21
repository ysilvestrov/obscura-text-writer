import {test,expect} from '../../../frontend/browser-test.mjs';

// The prose editor behind a stopped memory carry, on the real server with a stubbed provider: the dialog names the stop
// scene, the consent goes with the request, and a consent given for other data is refused and asked again.
test.use({locale:'uk-UA'});

const EDITED='Олена тихо увійшла до нової бібліотеки.';
const consent=(versions,texts)=>'Перенос пам’яті зупинився на сцені «Сцена 1». Редактор візьме стару пам’ять сцени 3: зміни в ранніх сценах він може не врахувати. '
  +`Версії джерел відрізняються: ${versions}. Тексти справді змінено: ${texts}.\n`
  +'Редагуйте від останньої сцени до першої: прийняті правки роблять чернетки пізніших сцен застарілими.\n\n'
  +'Заплановано до 2 модельних викликів.\neditor: local / synthetic-prose-editor\nПопередження:\nДжерело: чернетка.\n'
  +'Окрема робоча копія; один підсумковий перегляд для кожної сцени. Поточні тексти не зміняться до прийняття.\n'
  +'Без оплати провайдеру за виклики.\nЗапустити?';
const STALE='Чернетка застаріла, а нову не створити, поки перенос пам’яті стоїть на сцені «Сцена 1». Створіть нову пам’ять тієї сцени. Надалі редагуйте від останньої сцени до першої.';

// The requests that start a run.
function watchStarts(page){
  const posts=[];
  page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/api/runs')posts.push(request.postDataJSON().request)});
  return posts;
}
const versionsOf=async(request,scene)=>(await(await request.get(`/api/scenes/${scene}/versions`)).json()).scene;
const fingerprint=async(request,f,scene)=>{
  const draft=(await versionsOf(request,scene)).heads.draft;
  const url=`/api/stories/${f.story_id}/readiness?scene_id=${scene}&operation=edit_loop&editor_source_head=draft&editor_source_version_id=${draft}`;
  return (await(await request.get(url)).json()).operations.edit_loop.memory_review.fingerprint;
};
const dialogOf=page=>page.locator('dialog[open]');
const answer=(page,name)=>dialogOf(page).getByRole('button',{name,exact:true}).click();

test('the consent names the stop scene, the accepted edits become the prose, and the next scene names the order',async({page,request})=>{
  const f=await(await request.post('/test-editor-carry')).json(),scene=f.scene_ids[3];
  const starts=watchStarts(page),token=await fingerprint(request,f,scene);
  await page.goto(`/stories/${f.story_id}?scene=${scene}&material=draft`);
  const primary=page.locator('#workspace-primary'),message=dialogOf(page).locator('#app-dialog-message');
  await expect(primary).toBeEnabled();
  await primary.click();
  await expect(message).toHaveText(consent(0,0));
  await answer(page,'Скасувати');
  await expect(dialogOf(page)).toBeHidden();
  await expect(primary).toBeEnabled();
  expect(starts).toEqual([]);

  await primary.click();
  await expect(message).toHaveText(consent(0,0));
  await answer(page,'Підтвердити');
  await expect(page.locator('#mode-tabs [data-mode="review"]')).toHaveAttribute('aria-selected','true');
  expect(starts.map(start=>[start.mode,start.scene_id,start.memory_approval])).toEqual([['edit_loop',scene,token]]);
  // The author takes every edit; without a classifier none is chosen beforehand.
  const panel=page.locator('#copyedit-panel');
  await panel.getByRole('button',{name:'Обрати всі зміни',exact:true}).click();
  await panel.getByRole('button',{name:'Переглянути виправлений текст',exact:true}).click();
  await expect(panel.locator('.copyedit-selected-text')).toHaveText(EDITED);
  await expect(primary).toBeEnabled();
  await primary.click();
  await expect(page.locator('#mode-tabs [data-mode="prose"]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('.ProseMirror')).toHaveText(EDITED);
  const prose=await(await request.get(`/api/versions/${(await versionsOf(request,scene)).heads.prose}`)).json();
  expect(prose.text).toBe(EDITED);

  await page.goto(`/stories/${f.story_id}?scene=${f.scene_ids[4]}&material=draft`);
  await expect(page.locator('#workspace-hint')).toHaveText(STALE);
  await expect(primary).toBeDisabled();
  expect(starts).toHaveLength(1);
});

test('data changed behind the open dialog is refused on the screen and asked again',async({page,request})=>{
  const f=await(await request.post('/test-editor-carry?old_draft=true')).json(),scene=f.scene_ids[3];
  const starts=watchStarts(page),before=await fingerprint(request,f,scene);
  await page.goto(`/stories/${f.story_id}?scene=${scene}&material=draft`);
  const primary=page.locator('#workspace-primary'),message=dialogOf(page).locator('#app-dialog-message');
  await expect(primary).toBeEnabled();
  await primary.click();
  await expect(message).toHaveText(consent(0,0));
  // Another window saves new prose of an earlier scene.
  const earlier=await versionsOf(request,f.scene_ids[1]);
  expect((await request.post(`/api/scenes/${earlier.id}/prose`,{data:{text:'Олена стояла біля вікна.',expected_revision:earlier.revision}})).status()).toBe(200);
  const after=await fingerprint(request,f,scene);
  await answer(page,'Підтвердити');
  await expect(page.locator('#notice .notice-message')).toHaveText('Некоректні дані: Дані змінилися після підтвердження пам’яті; перегляньте їх заново');
  await expect(primary).toBeEnabled();
  expect(starts.map(start=>start.memory_approval)).toEqual([before]);

  await primary.click();
  await expect(message).toHaveText(consent(1,1));
  await answer(page,'Підтвердити');
  await expect(page.locator('#mode-tabs [data-mode="review"]')).toHaveAttribute('aria-selected','true');
  expect(starts.map(start=>start.memory_approval)).toEqual([before,after]);
  expect(after).not.toBe(before);
});

test('the runs panel asks the same question as the main action',async({page,request})=>{
  const f=await(await request.post('/test-editor-carry')).json(),scene=f.scene_ids[3];
  const starts=watchStarts(page);
  await page.goto(`/stories/${f.story_id}?scene=${scene}&material=draft`);
  await expect(page.locator('#workspace-primary')).toBeEnabled();
  await page.locator('details:has(#generation-controls)').evaluate(details=>{details.open=true});
  const button=page.locator('#generation-controls').getByRole('button',{name:'Редагувати',exact:true});
  await expect(button).toBeEnabled();
  await button.click();
  await expect(dialogOf(page).locator('#app-dialog-message')).toHaveText(consent(0,0));
  await answer(page,'Скасувати');
  await expect(dialogOf(page)).toBeHidden();
  await expect(button).toBeEnabled();
  expect(starts).toEqual([]);
});

test.describe('in English',()=>{
  test.use({locale:'en-US'});
  test('the dialog has no Ukrainian sentence',async({page,request})=>{
    const f=await(await request.post('/test-editor-carry')).json();
    await page.goto(`/stories/${f.story_id}?scene=${f.scene_ids[3]}&material=draft`);
    await expect(page.locator('#workspace-primary')).toBeEnabled();
    await page.locator('#workspace-primary').click();
    await expect(dialogOf(page).locator('#app-dialog-message')).toHaveText(
      'The memory carry stopped at scene “Сцена 1”. The editor will use the old memory of scene 3: it may not take changes in earlier scenes into account. Different source versions: 0. Actually changed texts: 0.\n'
      +'Edit from the last scene to the first: accepted edits make the drafts of later scenes outdated.\n\n'
      +'Up to 2 model calls planned.\neditor: local / synthetic-prose-editor\nWarnings:\nSource: draft.\n'
      +'A separate working copy; one combined review per scene. Current texts remain unchanged until acceptance.\n'
      +'No provider charge for these calls.\nStart?');
  });
});
