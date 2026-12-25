import {test,expect} from '../../../frontend/browser-test.mjs';

// MEMORY-MERGE-S04 in the browser: the merge window in the memory panel of a meeting scene (neutral example: arcs A and B
// dress Anna differently before they meet in scene 4).
test.use({locale:'uk-UA'});
const view=async(request,id)=>(await request.get(`/api/stories/${id}`)).json();

async function openMerge(page,request){
  const fixture=await(await request.post('/test-memory-merge')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_ids[3]}&material=memory`);
  const section=page.locator('#memory-merge');
  await expect(section).toBeVisible();
  return {fixture,section};
}

// A no-op structure save: the story revision moves on, nothing else changes.
async function bumpRevision(request,storyId){
  const data=await view(request,storyId);
  const parts=data.book_structure.parts.map(part=>({id:part.id,title:part.title,arcs:part.arcs.map(arc=>({id:arc.id,title:arc.title,protagonist_id:arc.protagonist_id||null}))}));
  const scene_arcs=Object.fromEntries(data.scenes.map(scene=>[scene.id,scene.arc_ids.length===1?scene.arc_ids[0]:scene.arc_ids]));
  const put=await request.put(`/api/stories/${storyId}/structure`,{data:{expected_revision:data.story.revision,parts,scene_arcs}});
  expect(put.ok(),await put.text()).toBeTruthy();
}

test('the merge window lists heads and the conflict',async({page,request})=>{
  const {section}=await openMerge(page,request);
  await expect(section.locator('h3')).toHaveText('Злиття пам’яті');
  await expect(section.locator('.memory-merge-state')).toHaveText('Не підтверджено');
  await expect(section.locator('.memory-merge-heads li')).toHaveText(['2. Сцена 2 — A','3. Сцена 3 — B']);
  const row=section.locator('.memory-merge-row');
  await expect(row).toHaveCount(1);
  await expect(row.getByRole('radio')).toHaveCount(3);
  await expect(row).toContainText('Анна в куртці');
  await expect(row).toContainText('Анна в плащі');
  await expect(section.getByRole('button',{name:'Підтвердити злиття'})).toBeDisabled();
  await expect(section).toContainText('Виберіть значення для кожного конфлікту');
});

test('choosing a head confirms the merge',async({page,request})=>{
  const {fixture,section}=await openMerge(page,request);
  await section.getByRole('radio',{name:/Анна в плащі/}).check();
  await section.getByRole('button',{name:'Підтвердити злиття'}).click();
  await expect(page.locator('#notice')).toContainText('Злиття пам’яті підтверджено');
  await expect(section.locator('.memory-merge-state')).toHaveText('Актуальне');
  await expect(section.getByRole('radio',{name:/Анна в плащі/})).toBeChecked();
  const merge=await(await request.get(`/api/stories/${fixture.story_id}/memory-merges?scene_id=${fixture.scene_ids[3]}`)).json();
  expect(merge.carried).toEqual({'slot:c1:clothing':{choice:fixture.scene_ids[2]}});
});

test('the field of an author value follows the language switch',async({page,request})=>{
  // R24-LOCALE-S02 (#719)
  const {section}=await openMerge(page,request);
  await section.getByRole('radio',{name:'Своє значення'}).check();
  const field=section.locator('textarea');
  await field.fill('Анна в светрі');
  await expect(field).toHaveAccessibleName('Своє значення');
  await page.locator('[data-ui-locale="en"]').click();
  await expect(field).toHaveAccessibleName('Own value');
  await expect(field).toHaveValue('Анна в светрі');
});

test('an author value is saved',async({page,request})=>{
  const {fixture,section}=await openMerge(page,request);
  await section.getByRole('radio',{name:'Своє значення'}).check();
  await section.getByRole('textbox',{name:'Своє значення'}).fill('Анна в шубі');
  await section.getByRole('button',{name:'Підтвердити злиття'}).click();
  await expect(page.locator('#notice')).toContainText('Злиття пам’яті підтверджено');
  const merge=await(await request.get(`/api/stories/${fixture.story_id}/memory-merges?scene_id=${fixture.scene_ids[3]}`)).json();
  expect(merge.carried).toEqual({'slot:c1:clothing':{choice:'author',text:'Анна в шубі'}});
});

test('a revision conflict keeps the choice',async({page,request})=>{
  const {fixture,section}=await openMerge(page,request);
  await section.getByRole('radio',{name:/Анна в куртці/}).check();
  await bumpRevision(request,fixture.story_id);
  await section.getByRole('button',{name:'Підтвердити злиття'}).click();
  await expect(page.locator('#notice')).toContainText('перегляньте злиття заново');
  await expect(section.getByRole('radio',{name:/Анна в куртці/})).toBeChecked();
  await section.getByRole('button',{name:'Підтвердити злиття'}).click();
  await expect(page.locator('#notice')).toContainText('Злиття пам’яті підтверджено');
});

test('a scene waiting for the merge links to it',async({page,request})=>{
  const fixture=await(await request.post('/test-memory-merge')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_ids[3]}&material=plan`);
  const open=page.locator('#memory-merge-open');
  await expect(open).toHaveText('Відкрити злиття пам’яті');
  await open.click();
  await expect(page.locator('#memory-merge')).toBeVisible();
  await expect(page.locator('#memory-merge')).toBeFocused();
});

// #576: the link of a run stopped before the merge of another scene, pressed over unsaved text.
async function linkOverUnsaved(page,request){
  const fixture=await(await request.post('/test-memory-merge')).json();
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.scene_ids[0]}&material=plan`);
  await expect(page.locator('#mode-tabs [data-mode="plan"]')).toHaveAttribute('aria-selected','true');
  await page.waitForLoadState('networkidle');
  await page.evaluate(async()=>(await import('/static/editor.js')).textEditor.focus());
  await page.keyboard.type('Нове. ');
  await page.evaluate(async sceneId=>{
    const {state}=await import('/static/editor.js');
    state.workspaceRun={id:'stopped-run',state:'needs_review',error:'Потрібне злиття пам’яті перед цією сценою',cursor:0,tasks:[{scene_id:sceneId,stage:'draft'}],request:{mode:'stage',stage:'draft'}};
    document.dispatchEvent(new CustomEvent('workspace-run-state',{detail:state.workspaceRun}));
  },fixture.scene_ids[3]);
  await page.locator('#memory-merge-open').click();
  await page.locator('dialog[open]').waitFor();
  return fixture;
}
const place=page=>page.evaluate(async()=>{const {state}=await import('/static/editor.js');return {scene:state.scene.id,mode:state.mode,dirty:state.dirty}});
const settled=page=>page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,300)));

test('the merge link stays in the open scene when the author keeps its unsaved text',async({page,request})=>{
  const fixture=await linkOverUnsaved(page,request);
  await page.locator('dialog[open] .app-dialog-actions button.secondary').click();
  await settled(page);
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  expect(await place(page)).toEqual({scene:fixture.scene_ids[0],mode:'plan',dirty:true});
});

test('the merge link opens the merge of the other scene once the author agrees',async({page,request})=>{
  const fixture=await linkOverUnsaved(page,request);
  await page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
  await expect(page.locator('#memory-merge')).toBeFocused();
  expect(await place(page)).toEqual({scene:fixture.scene_ids[3],mode:'memory',dirty:false});
});

test('arrow keys move between values without losing focus',async({page,request})=>{
  const {section}=await openMerge(page,request);
  const radios=section.locator('.memory-merge-row').getByRole('radio');
  await radios.nth(0).check();
  await radios.nth(0).focus();
  await page.keyboard.press('ArrowDown');
  await expect(radios.nth(1)).toBeChecked();
  await expect(radios.nth(1)).toBeFocused();
});
