import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});
// UI-APP-DIALOGS-S02: an action refused after the author's intent names the reason; a late answer the author has
// superseded with a choice of their own is dropped in silence.
const CHANGED='Матеріал змінився, поки дія готувалася. Дію не виконано.',UNSAVED='Спершу збережіть правки';

const post=async(request,url,data)=>{const answer=await request.post(url,{data});expect(answer.ok(),url).toBe(true);return answer.json()};
const sceneOf=async(request,id)=>(await(await request.get(`/api/scenes/${id}/versions`)).json()).scene;
const save=async(request,id,material,text)=>post(request,`/api/scenes/${id}/${material}`,{text,expected_revision:(await sceneOf(request,id)).revision,content_format:'plain'});
const addScene=(request,f)=>post(request,`/api/stories/${f.story_id}/scenes`,{title:'Друга сцена',beats:'План другої.'});
const tab=(page,mode)=>page.locator(`#mode-tabs [data-mode="${mode}"]`);
const message=page=>page.locator('#notice .notice-message');
const confirm=page=>page.locator('dialog[open] .app-dialog-actions button:not(.secondary)').click();
const asked=page=>page.locator('dialog[open]').waitFor();
const inEditor=page=>page.evaluate(async()=>{const {state,textEditor}=await import('/static/editor.js');return {scene:state.scene.title,mode:state.mode,origin:state.bufferOrigin,dirty:state.dirty,epoch:state.bufferEpoch,text:textEditor.read()}});

async function opened(page,mode){
  await expect(tab(page,mode)).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
}
// Every notice text and every request that changes data.
async function open(page,f,mode){
  const writes=[];
  await page.addInitScript(()=>{globalThis.shownNotices=[];document.addEventListener('DOMContentLoaded',()=>{const box=document.querySelector('#notice');
    if(box)new MutationObserver(()=>{if(!box.hidden)globalThis.shownNotices.push(box.querySelector('.notice-message').textContent)}).observe(box,{attributes:true,attributeFilter:['hidden'],childList:true,subtree:true})})});
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=${mode}`);
  await opened(page,mode);
  // The history is drawn again after the page's own refresh, which would reset a version chosen before it.
  await page.waitForLoadState('networkidle');
  await expect(page.locator('#history-version option').first()).toBeAttached();
  page.on('request',r=>{if(r.method()!=='GET')writes.push(r.method()+' '+new URL(r.url()).pathname)});
  return writes;
}
const notices=page=>page.evaluate(()=>globalThis.shownNotices);
async function chooseScene(page,index){
  if(test.info().project.name==='mobile'){
    const id=await page.locator('#scene-select-mobile option').nth(index).getAttribute('value');await page.locator('#scene-select-mobile').selectOption(id);
  }else await page.locator('#scene-list .scene-item').nth(index).click();
}
async function history(page){await page.locator('#workspace-history summary').click()}
async function historyOf(page,versionId){await history(page);await page.locator('#history-version').selectOption(versionId)}
const historyButton=(page,name)=>page.locator('#version-panel > button',{hasText:name});
// Holds the reads of one address (`times`: only that many first ones); `hit` resolves when the page has sent one.
async function hold(page,url,options={}){
  let release,seen;const gate=new Promise(resolve=>{release=resolve}),hit=new Promise(resolve=>{seen=resolve});
  await page.route(url,async route=>{seen();await gate;await route.continue()},options);
  return {hit,async release(){const answer=page.waitForResponse(url);release();await(await answer).finished();await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,150)))}};
}
// The page notices a change made elsewhere when the author returns to it; the check runs at most once in two seconds.
async function noticed(page,done){
  await expect.poll(async()=>{await page.evaluate(()=>dispatchEvent(new Event('focus')));return done()},{timeout:15000,intervals:[500]}).toBe(true);
}
const editorShows=(page,text)=>noticed(page,async()=>(await inEditor(page)).text===text);
async function type(page){await page.evaluate(async()=>(await import('/static/editor.js')).textEditor.focus());await page.keyboard.type('Ще. ')}

test.describe('restore a version',()=>{
  test.afterEach(async({request})=>{await request.post('/test-build-edition',{data:{edition:'full'}})});
  async function start(page,request){
    await post(request,'/test-build-edition',{edition:'store'});
    const f=await post(request,'/test-fixture');await addScene(request,f);
    const old=(await sceneOf(request,f.scene_id)).heads.prose;
    await save(request,f.scene_id,'prose','Нова проза.');
    const writes=await open(page,f,'prose');await historyOf(page,old);
    return {f,old,writes};
  }
  test('a change made elsewhere behind the question',async({page,request})=>{
    const {f,writes}=await start(page,request);
    await historyButton(page,'Повернути цю версію').click();await asked(page);
    await save(request,f.scene_id,'prose','Ззовні.');await editorShows(page,'Ззовні.');
    await confirm(page);
    await expect(message(page)).toHaveText(CHANGED);expect(writes).toEqual([]);
  });
  test('typing while the version loads',async({page,request})=>{
    const {old,writes}=await start(page,request),read=await hold(page,`**/api/versions/${old}`);
    await historyButton(page,'Повернути цю версію').click();await confirm(page);await read.hit;
    await type(page);await read.release();
    await expect(message(page)).toHaveText(UNSAVED);expect(writes).toEqual([]);
  });
  test('another scene chosen while the version loads: the confirmed action still answers',async({page,request})=>{
    const {old,writes}=await start(page,request),read=await hold(page,`**/api/versions/${old}`);
    await historyButton(page,'Повернути цю версію').click();await confirm(page);await read.hit;
    await chooseScene(page,1);await opened(page,'plan');await read.release();
    await expect(message(page)).toHaveText(CHANGED);expect(writes).toEqual([]);
  });
});

// The moment of the answer: the newer text is in the editor, or the page knows of it and still loads it.
const known=(page,kind,id)=>noticed(page,()=>page.evaluate(async([kind,id])=>(await import('/static/editor.js')).state.view.scenes.some(scene=>scene.heads[kind]===id),[kind,id]));
const moments=[
  ['after the newer text is shown',async page=>{await editorShows(page,'Ззовні.');return async()=>{}}],
  ['while the newer text still loads',async(page,kind,id)=>{const read=await hold(page,`**/api/versions/${id}`);await known(page,kind,id);await read.hit;return read.release}],
];
for(const [when,reach] of moments){
  test(`deleting a scene changed elsewhere, ${when}`,async({page,request})=>{
    const f=await post(request,'/test-fixture');
    await page.route(`**/api/stories/${f.story_id}/runs`,route=>route.fulfill({json:{runs:[{id:'stopped-run',state:'paused',scene_id:f.scene_id,request:{mode:'prepare'}}]}}));
    const writes=await open(page,f,'prose');
    await page.locator('#scene-list .scene-delete:visible, .scene-delete-mobile:visible').click();await asked(page);
    const newer=(await save(request,f.scene_id,'prose','Ззовні.')).version.id;
    const finish=await reach(page,'prose',newer);
    await confirm(page);
    await expect(message(page)).toHaveText(CHANGED);
    // The stopped run is not cancelled either.
    expect(writes).toEqual([]);
    await finish();
  });
  test(`«Це вже мій текст» over a draft changed elsewhere, ${when}`,async({page,request})=>{
    const f=await post(request,'/test-scene-outline'),writes=await open(page,f,'draft');
    await history(page);await historyButton(page,'Це вже мій текст').click();await asked(page);
    const newer=(await save(request,f.scene_id,'draft','Ззовні.')).version.id;
    const finish=await reach(page,'draft',newer);
    await confirm(page);
    await expect(message(page)).toHaveText(CHANGED);expect(writes).toEqual([]);
    expect((await sceneOf(request,f.scene_id)).heads.draft).toBe(newer);
    await finish();
  });
}

test.describe('view a version',()=>{
  async function start(page,request){
    const f=await post(request,'/test-fixture');await addScene(request,f);
    const old=(await sceneOf(request,f.scene_id)).heads.prose,next=(await save(request,f.scene_id,'prose','Нова проза.')).version.id;
    await open(page,f,'prose');await historyOf(page,old);
    return {f,old,next,read:await hold(page,`**/api/versions/${old}`)};
  }
  const view=page=>historyButton(page,'Переглянути версію').click();
  test('typing while it loads',async({page,request})=>{
    const {read}=await start(page,request);
    await view(page);await read.hit;await type(page);await read.release();
    await expect(message(page)).toHaveText(UNSAVED);expect(await inEditor(page)).toMatchObject({origin:'current',dirty:true});
  });
  test('a change made elsewhere while it loads',async({page,request})=>{
    const {f,read}=await start(page,request);
    await view(page);await read.hit;await save(request,f.scene_id,'prose','Ззовні.');await editorShows(page,'Ззовні.');await read.release();
    await expect(message(page)).toHaveText(CHANGED);expect(await inEditor(page)).toMatchObject({origin:'current',text:'Ззовні.'});
  });
  test('the last of two quick clicks opens its version',async({page,request})=>{
    const {next,read}=await start(page,request);
    const second=await hold(page,`**/api/versions/${next}`);
    await view(page);await read.hit;await page.locator('#history-version').selectOption(next);await view(page);await second.hit;
    await read.release();expect((await inEditor(page)).origin).toBe('current');
    await second.release();
    expect(await inEditor(page)).toMatchObject({origin:'history',text:'Нова проза.'});expect(await notices(page)).toEqual([]);
  });
  test('the same tab chosen again since: silence',async({page,request})=>{
    const {read}=await start(page,request);
    await view(page);await read.hit;
    const before=(await inEditor(page)).epoch;await tab(page,'prose').click();
    await expect.poll(async()=>(await inEditor(page)).epoch).toBe(before+1);
    await read.release();
    expect(await inEditor(page)).toMatchObject({origin:'current',mode:'prose',text:'Нова проза.'});expect(await notices(page)).toEqual([]);
  });
  test('another scene chosen since: silence',async({page,request})=>{
    const {read}=await start(page,request);
    await view(page);await read.hit;await chooseScene(page,1);await opened(page,'plan');await read.release();
    expect(await inEditor(page)).toMatchObject({scene:'Друга сцена',origin:'current'});expect(await notices(page)).toEqual([]);
  });
});

// #575: the answer of a history action that comes after the author has opened another scene.
test.describe('a history action answered after another scene was chosen',()=>{
  test.afterEach(async({request})=>{await request.post('/test-build-edition',{data:{edition:'full'}})});
  const brief={objective:'Лєра повертається до парку',beats:['Вечір'],constraints:[],proposed_changes:[],introduced:[]};
  const saveBrief=async(request,id)=>post(request,`/api/scenes/${id}/brief`,{text:JSON.stringify(brief),expected_revision:(await sceneOf(request,id)).revision,source_brief_id:null});
  // Two scenes; the history of the first one stands on its current version of `kind`. `prepare` runs before the page.
  const nothing=async()=>{};
  async function start(page,request,{kind='prose',edition='full',prepare=nothing,after=nothing}={}){
    await post(request,'/test-build-edition',{edition});
    const f=await post(request,'/test-fixture');await addScene(request,f);
    await prepare(request,f.scene_id);
    const old=(await sceneOf(request,f.scene_id)).heads[kind];
    await after(request,f.scene_id);
    await open(page,f,'prose');await historyOf(page,old);
    return {f};
  }
  const newerProse=(request,id)=>save(request,id,'prose','Нова проза.');
  const secondScene=async page=>{await chooseScene(page,1);await opened(page,'plan')};
  for(const [path,name,kind,prepare] of [['select-version','Зробити поточною прозою','prose',nothing],['accept-brief','Прийняти завдання','brief',saveBrief],['accept-draft','Прийняти чернетку','draft',nothing]]){
    test(`${path}: the text typed in the second scene is saved there`,async({page,request})=>{
      const {f}=await start(page,request,{kind,prepare}),answer=await hold(page,`**/api/scenes/*/${path}`);
      await historyButton(page,name).click();await answer.hit;
      await secondScene(page);await type(page);await answer.release();
      expect(await inEditor(page)).toMatchObject({scene:'Друга сцена',mode:'plan',dirty:true});
      await expect(page.locator('dialog[open]')).toHaveCount(0);
      const plan=(await inEditor(page)).text,first=(await sceneOf(request,f.scene_id)).beats;
      await page.evaluate(async()=>(await import('/static/editor.js')).saveCurrentMaterial());
      const beats=(await(await request.get(`/api/stories/${f.story_id}`)).json()).scenes.map(scene=>scene.beats);
      expect(beats).toEqual([first,plan]);
    });
  }
  for(const [edition,name,after] of [['full','Порівняти з чернеткою',nothing],['store','Порівняти з поточним текстом',newerProse]]){
    test(`«${name}» draws nothing in the history of the second scene`,async({page,request})=>{
      await start(page,request,{edition,after});const answer=await hold(page,'**/api/versions/compare?*');
      await historyButton(page,name).click();await answer.hit;await secondScene(page);await answer.release();
      expect((await inEditor(page)).scene).toBe('Друга сцена');
      await expect(page.locator('#version-panel .comparison')).toHaveCount(0);
    });
  }
  for(const [edition,name,path,after,agree] of [['full','Зробити поточною прозою','select-version',nothing,nothing],['store','Повернути цю версію','prose',newerProse,confirm]]){
    test(`«${name}»: the second scene chosen while the book is read again keeps its plan`,async({page,request})=>{
      const {f}=await start(page,request,{edition,after}),read=await hold(page,`**/api/stories/${f.story_id}`);
      const done=page.waitForResponse(`**/api/scenes/*/${path}`);
      await historyButton(page,name).click();
      await agree(page);
      await done;await read.hit;await secondScene(page);await read.release();
      expect(await inEditor(page)).toMatchObject({scene:'Друга сцена',mode:'plan'});
    });
  }
});

test.describe('open Ghost Mode',()=>{
  async function start(page,request){
    const f=await post(request,'/test-ghost-mode');await open(page,f,'draft');
    return {f,read:await hold(page,`**/api/versions/${f.draft_id}`)};
  }
  const press=page=>page.locator('#workspace-ghost').click(),mode=page=>page.locator('#ghost-mode');
  test('typing while the draft loads',async({page,request})=>{
    const {read}=await start(page,request);
    await press(page);await read.hit;await type(page);await read.release();
    await expect(message(page)).toHaveText(UNSAVED);await expect(mode(page)).toBeHidden();
  });
  test('a draft saved elsewhere while the old one loads',async({page,request})=>{
    const {f,read}=await start(page,request);
    await press(page);await read.hit;await save(request,f.scene_id,'draft','Ззовні.');await editorShows(page,'Ззовні.');await read.release();
    await expect(message(page)).toHaveText(CHANGED);await expect(mode(page)).toBeHidden();
  });
  test('a plan changed elsewhere does not stand in the way',async({page,request})=>{
    const {f,read}=await start(page,request);
    await press(page);await read.hit;
    const scene=await sceneOf(request,f.scene_id);
    expect((await request.patch(`/api/scenes/${f.scene_id}`,{data:{story_id:f.story_id,expected_revision:scene.revision,beats:'Новий план.'}})).ok()).toBe(true);
    await noticed(page,()=>page.evaluate(async()=>{const {state}=await import('/static/editor.js');return state.view.scenes[0].beats==='Новий план.'}));
    await read.release();
    await expect(mode(page)).toBeVisible();expect(await notices(page)).toEqual([]);
  });
  test('the author left and came back: the old request opens nothing, in silence',async({page,request})=>{
    const f=await post(request,'/test-ghost-mode');await open(page,f,'draft');
    // Only the read of the mode waits. The page joins equal reads until it checks for changes made elsewhere, so the check
    // on the author's return makes the draft tab opened again read its text on its own.
    const read=await hold(page,`**/api/versions/${f.draft_id}`,{times:1});
    await press(page);await read.hit;await tab(page,'plan').click();await opened(page,'plan');
    const checked=page.waitForResponse('**/scene-revisions');await page.evaluate(()=>dispatchEvent(new Event('focus')));await checked;
    await tab(page,'draft').click();await opened(page,'draft');await read.release();
    expect(await inEditor(page)).toMatchObject({mode:'draft',origin:'current'});
    await expect(mode(page)).toBeHidden();expect(await notices(page)).toEqual([]);
    expect((await sceneOf(request,f.scene_id)).heads.draft).toBe(f.draft_id);
  });
  test('while a newer draft loads, the mode takes the newer one',async({page,request})=>{
    const f=await post(request,'/test-ghost-mode');await open(page,f,'draft');
    const newer=(await save(request,f.scene_id,'draft','Ззовні прийшов новий текст.')).version.id,read=await hold(page,`**/api/versions/${newer}`);
    await known(page,'draft',newer);
    await read.hit;await press(page);await read.release();
    await expect(mode(page).locator('.ghost-ai')).toContainText('Ззовні прийшов новий текст.');
  });
  async function followsDeadLink(page,request,f){
    await post(request,`/api/scenes/${f.scene_id}/trash`,{story_id:f.story_id,expected_revision:(await sceneOf(request,f.scene_id)).revision});
    await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft&ghost=1`);
    await expect(message(page)).toHaveText('Ghost Mode не відкрито: сцени з посилання немає серед сцен твору.');
    await expect(mode(page)).toBeHidden();
  }
  test('a chat link to a deleted scene',async({page,request})=>{
    const f=await post(request,'/test-ghost-mode');await addScene(request,f);await followsDeadLink(page,request,f);
  });
  test('a chat link to a deleted scene of a book without scenes',async({page,request})=>{
    await followsDeadLink(page,request,await post(request,'/test-ghost-mode'));
  });
});

test('a core draft survives a refused tab, scene or version and goes with the material',async({page,request})=>{
  const f=await post(request,'/test-core-review');await open(page,f,'memory');
  const rows=page.locator('#memory-view .core-review section.core-review-group .core-review-row');
  const keep=index=>rows.nth(index).getByRole('button',{name:'Лишити попереднє'}).click();
  const draft=()=>page.evaluate(async()=>(await import('/static/editor.js')).state.coreReview.dirty());
  const moved=()=>page.evaluate(async()=>{(await import('/static/editor.js')).state.bufferEpoch++});
  await keep(0);expect(await draft()).toBe(true);
  for(const choose of [()=>tab(page,'plan').click(),()=>chooseScene(page,0)]){
    await choose();await asked(page);await moved();await confirm(page);
    await expect(message(page)).toHaveText(CHANGED);expect(await draft()).toBe(true);expect((await inEditor(page)).mode).toBe('memory');
    await page.locator('#notice-close').click();
  }
  // One more core edit while the agreed version loads: it was not part of the consent.
  await historyOf(page,(await sceneOf(request,f.scene_id)).heads.prose);
  const read=await hold(page,/\/api\/versions\/[^/]+$/);
  await historyButton(page,'Переглянути версію').click();await confirm(page);await read.hit;await keep(1);await read.release();
  await expect(message(page)).toHaveText(UNSAVED);expect(await draft()).toBe(true);
  await tab(page,'plan').click();await confirm(page);await opened(page,'plan');expect(await draft()).toBe(false);
});

test('character cards: edits behind the reload question and while it reads',async({page,request})=>{
  const f=await post(request,'/test-fixture');await page.goto(`/stories/${f.story_id}/characters`);
  await page.locator('#characters-add').click();
  const name=page.locator('.character-editor fieldset').last().locator('input');await name.fill('Олена');
  const reload=page.locator('#characters-page').getByRole('button',{name:'Перезавантажити',exact:false}).first();
  await reload.click();await asked(page);
  await name.evaluate(node=>{node.value='Олена Т.';node.dispatchEvent(new Event('input',{bubbles:true}))});
  await confirm(page);await expect(message(page)).toHaveText(CHANGED);await expect(name).toHaveValue('Олена Т.');
  await page.locator('#notice-close').click();
  const read=await hold(page,`**/api/stories/${f.story_id}/characters`);
  await reload.click();await confirm(page);await read.hit;await name.fill('Олена К.');await read.release();
  await expect(message(page)).toHaveText(UNSAVED);await expect(name).toHaveValue('Олена К.');
});

test('publication card: an edit behind the reload question',async({page,request})=>{
  const f=await post(request,'/test-fixture');await page.goto(`/stories/${f.story_id}/publication`);
  const title=page.locator('#publication-form input[type="text"], #publication-form input:not([type])').first();
  await title.fill('Перша назва');await page.locator('#publication-reload').click();await asked(page);
  await title.evaluate(node=>{node.value='Друга назва';node.dispatchEvent(new Event('input',{bubbles:true}))});
  await confirm(page);await expect(message(page)).toHaveText(CHANGED);await expect(title).toHaveValue('Друга назва');
});
