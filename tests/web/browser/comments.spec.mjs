import {test,expect} from '../../../frontend/browser-test.mjs';
const activate=locator=>test.info().project.name==='mobile'?locator.tap():locator.click();

// `node`: which text node of the bold word; every highlight splits them.
async function selectWord(editor,offset=0,end=4,node=0){
  await editor.evaluate((element,{offset,end,node})=>{
    element.focus();const texts=document.createTreeWalker(element.querySelector('strong'),NodeFilter.SHOW_TEXT);
    const text=Array.from({length:node+1},()=>texts.nextNode()).at(-1);
    window.getSelection().setBaseAndExtent(text,offset,text,end);
    document.dispatchEvent(new Event('selectionchange'));
  },{offset,end,node});
}

test('fragment popover, general comment, atomic Save, reload and undo',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const editor=page.locator('.rich-text-surface .ProseMirror');
  await expect(editor).toHaveAttribute('contenteditable','true');
  await selectWord(editor);
  await activate(page.getByRole('button',{name:/Коментувати|Comment selection/,exact:true}));
  const popup=page.locator('#author-comment-popover');
  await expect(popup).toBeVisible();
  await popup.locator('textarea').fill('Зробити опис емоційнішим.');
  await popup.getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true}).click();
  await expect(editor.locator('.author-comment')).toHaveText('зорі');
  await page.locator('#author-general').fill('Скоротити вступ.');
  await page.locator('#workspace-material').screenshot({path:test.info().outputPath('r23-ui-comments.png')});
  const before=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(before.comment_set).toBeNull();
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText(/Збережено|Saved/);
  const saved=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(saved.comment_set.general).toBe('Скоротити вступ.');
  expect(saved.comment_set.comments[0].anchor.display_quote).toBe('зорі');
  await page.reload();await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(editor.locator('.author-comment')).toHaveText('зорі');
  await expect(page.locator('#author-general')).toHaveValue('Скоротити вступ.');
  await selectWord(editor,1,1);await page.keyboard.type('!');
  await expect(page.locator('#author-comments')).toContainText(/Потребує прив’язки|Needs reattachment/);
  await page.getByRole('button',{name:/Скасувати правку|Undo/,exact:true}).click();
  await expect(editor.locator('.author-comment-pending')).toHaveCount(0);
  await expect(page.locator('#save-state')).toContainText(/Збережена версія|Saved version/);
  await page.getByRole('button',{name:/Повторити правку|Redo/,exact:true}).click();
  await expect(page.locator('#author-comments')).toContainText(/Потребує прив’язки|Needs reattachment/);
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText(/Збережено|Saved/);
  const pending=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(pending.comment_set.comments[0].anchor.state).toBe('needs_review');
  expect(pending.comment_set.comments[0].anchor.origin.version_id).toBe(saved.source_version_id);
});

test('a new draft text opens without the comments of the old one; they return with it',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const editor=page.locator('.rich-text-surface .ProseMirror');
  await expect(editor).toHaveAttribute('contenteditable','true');
  await selectWord(editor);
  await activate(page.getByRole('button',{name:/Коментувати|Comment selection/,exact:true}));
  await page.locator('#author-comment-popover textarea').fill('Зробити опис емоційнішим.');
  await page.locator('#author-comment-popover').getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true}).click();
  await page.locator('#author-general').fill('Скоротити вступ.');
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toContainText(/Збережено|Saved/);
  const saved=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  const old=await(await request.get(`/api/versions/${saved.source_version_id}`)).json();
  const replace=async(text,scene)=>(await(await request.post(`/api/scenes/${fixture.scene_id}/draft`,{data:{text,expected_revision:scene.revision,content_format:'markdown'}})).json()).scene;
  const scene=await replace('Зовсім **інша** сцена.',saved.scene);
  await page.reload();await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(editor).toHaveText('Зовсім інша сцена.');
  await expect(page.locator('#author-general')).toBeEnabled();
  await expect(page.locator('#author-general')).toHaveValue('');
  await expect(page.locator('.author-comment-row')).toHaveCount(0);
  await expect(page.locator('#author-comments')).not.toContainText(/Потребує прив’язки|Needs reattachment/);
  await replace(old.text,scene);
  await page.reload();await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(editor.locator('.author-comment')).toHaveText('зорі');
  await expect(page.locator('#author-general')).toHaveValue('Скоротити вступ.');
});

test('highlight reopens editable popover; overlapping ranges are blocked',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const editor=page.locator('.rich-text-surface .ProseMirror');
  await expect(editor).toHaveAttribute('contenteditable','true');
  await selectWord(editor);
  const comment=page.getByRole('button',{name:/Коментувати|Comment selection/,exact:true});
  await activate(comment);
  const popup=page.locator('#author-comment-popover');
  await popup.locator('textarea').fill('Перша вказівка.');
  await popup.getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true}).click();
  await selectWord(editor,1,3);
  await expect(comment).toBeDisabled();
  await activate(editor.locator('.author-comment'));
  await expect(popup).toBeVisible();
  await page.screenshot({path:test.info().outputPath('r23-ui-popover.png')});
  await expect(popup.locator('textarea')).toHaveValue('Перша вказівка.');
  await popup.locator('textarea').fill('Уточнена вказівка.');
  await page.keyboard.press('Escape');
  await expect(popup).toBeHidden();
  await activate(editor.locator('.author-comment'));
  await expect(popup).toBeVisible();
  await expect(popup.locator('textarea')).toHaveValue('Перша вказівка.');
  await popup.getByRole('button',{name:/^(Видалити: виправлено|Delete: fixed)$/}).click();
  await expect(editor.locator('.author-comment')).toHaveCount(0);
});

const WRONG='Видалити: зауваження хибне',FIXED='Видалити: виправлено';
// A saved draft with comments on the first and the third letter of the bold word; the draft is open.
async function twoComments(page,request){
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  await activate(page.locator('[data-ui-locale="uk"]'));
  const editor=page.locator('.rich-text-surface .ProseMirror'),popup=page.locator('#author-comment-popover');
  await expect(editor).toHaveAttribute('contenteditable','true');
  for(const [start,text] of [[2,'Другий.'],[0,'Перший.']]){
    await selectWord(editor,start,start+1);
    await activate(page.getByRole('button',{name:'Коментувати',exact:true}));
    await popup.locator('textarea').fill(text);
    await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  }
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText('Збережено');
  const url=`/api/scenes/${fixture.scene_id}/comments`,read=async()=>(await(await request.get(url)).json()).comment_set;
  return {fixture,editor,popup,read,ids:(await read()).comments.map(comment=>comment.id)};
}

test('a comment is closed as wrong or as fixed, and the reason waits for a save that succeeds',async({page,request})=>{
  const {fixture,editor,popup,read,ids}=await twoComments(page,request),bodies=[];
  const url=`**/api/scenes/${fixture.scene_id}/draft`;
  await page.route(`**/api/scenes/${fixture.scene_id}/draft`,route=>route.fulfill({status:500,json:{detail:'Збій'}}),{times:1});
  page.on('request',sent=>bodies.push(...[sent].filter(item=>item.url().endsWith(`/${fixture.scene_id}/draft`)).map(item=>item.postDataJSON().closed_comments)));
  await activate(editor.locator('.author-comment').first());
  await expect(popup.locator('.comment-close-help')).toHaveText('✕ — зауваження хибне, ✓ — виправлено. Обидві кнопки прибирають коментар.');
  const tops=await popup.locator('.comment-close').evaluateAll(buttons=>buttons.map(button=>button.getBoundingClientRect().top));
  expect(tops[0]).toBe(tops[1]);
  await popup.screenshot({path:test.info().outputPath('comment-close.png')});
  await activate(popup.getByRole('button',{name:WRONG,exact:true}));
  await expect(popup).toBeHidden();
  await expect(editor).toBeFocused();
  await activate(editor.locator('.author-comment'));
  await popup.getByRole('button',{name:FIXED,exact:true}).focus();
  await page.keyboard.press('Enter');
  await expect(editor.locator('.author-comment')).toHaveCount(0);
  await page.locator('#save-text').click();
  await expect(page.locator('#notice')).toContainText('Збій');
  await expect(page.locator('#save-text')).toBeEnabled();
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText('Збережено');
  const reasons={[ids[0]]:'invalid',[ids[1]]:'fixed'};
  expect(bodies).toEqual([reasons,reasons]);
  expect((await read()).closed).toEqual([{comment_id:ids[0],reason:'invalid'},{comment_id:ids[1],reason:'fixed'}]);
  await page.locator('#author-general').fill('Далі.');
  await page.locator('#save-text').click();
  await expect.poll(()=>bodies.length).toBe(3);
  expect(bodies[2]).toBeUndefined();
});

test('a closing the author left unsaved is forgotten with the other unsaved work',async({page,request})=>{
  const {fixture,editor,popup}=await twoComments(page,request);
  await activate(editor.locator('.author-comment').first());
  await activate(popup.getByRole('button',{name:WRONG,exact:true}));
  await expect(editor.locator('.author-comment')).toHaveCount(1);
  await page.locator('#mode-tabs [data-mode="prose"]').click();
  await page.locator('.app-dialog button').last().click();
  await expect(page.locator('#mode-tabs [data-mode="prose"]')).toHaveAttribute('aria-selected','true');
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(editor.locator('.author-comment')).toHaveCount(2);
  await page.locator('#author-general').fill('Далі.');
  const sent=page.waitForRequest(`**/api/scenes/${fixture.scene_id}/draft`);
  await page.locator('#save-text').click();
  expect((await sent).postDataJSON().closed_comments).toBeUndefined();
});

test('a comment closed before its first save is not sent, and a new one has nothing to close',async({page,request})=>{
  const {fixture,editor,popup}=await twoComments(page,request);
  await selectWord(editor,0,1,1);
  await activate(page.getByRole('button',{name:'Коментувати',exact:true}));
  await expect(popup).toBeVisible();
  for(const name of [WRONG,FIXED])await expect(popup.getByRole('button',{name,exact:true})).toBeHidden();
  await expect(popup.locator('.comment-close-help')).toBeHidden();
  await popup.locator('textarea').fill('Третій.');
  await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  await activate(page.locator('[data-ui-locale="en"]'));
  await activate(editor.locator('.author-comment').nth(1));
  await expect(popup.locator('textarea')).toHaveValue('Третій.');
  await expect(popup.getByRole('button',{name:'Delete: the note is wrong',exact:true})).toHaveAttribute('title','Delete: the note is wrong');
  await activate(popup.getByRole('button',{name:'Delete: fixed',exact:true}));
  await expect(editor.locator('.author-comment')).toHaveCount(2);
  await page.locator('#author-general').fill('Далі.');
  const sent=page.waitForRequest(`**/api/scenes/${fixture.scene_id}/draft`);
  await page.locator('#save-text').click();
  expect((await sent).postDataJSON().closed_comments).toBeUndefined();
});

test('unsaved origin proof, reattachment and locale preserve author input',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const editor=page.locator('.rich-text-surface .ProseMirror');
  await expect(editor).toHaveAttribute('contenteditable','true');
  await editor.click();await page.keyboard.press('Control+Home');await page.keyboard.type('X');
  await selectWord(editor);
  await activate(page.getByRole('button',{name:/Коментувати|Comment selection/,exact:true}));
  const popup=page.locator('#author-comment-popover');
  await popup.locator('textarea').fill('Не втратити цю вказівку.');
  await activate(page.locator('[data-ui-locale="uk"]'));
  await expect(popup).toBeVisible();
  await expect(popup.locator('textarea')).toHaveValue('Не втратити цю вказівку.');
  await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  await selectWord(editor,1,1);await page.keyboard.type('!');
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText('Збережено');
  const pending=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(pending.comment_set.comments[0].anchor.origin.version_id).toBeNull();
  expect(pending.comment_set.comments[0].anchor.origin.relative_path).toContain('/c/');
  await page.reload();await page.locator('#mode-tabs [data-mode="draft"]').click();
  await expect(editor).toHaveAttribute('contenteditable','true');
  await selectWord(editor,0,5);
  await page.getByRole('button',{name:'Прив’язати до виділення',exact:true}).click();
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText('Збережено');
  const fixed=await(await request.get(`/api/scenes/${fixture.scene_id}/comments`)).json();
  expect(fixed.source_version_id).toBe(pending.source_version_id);
  expect(fixed.comment_set.comments[0].anchor.state).toBe('valid');
  expect(fixed.comment_set.comments[0].anchor.source_quote).toBe('з!орі');
});

test('notes conflict preserves working input and unlocks the editor',async({page,request})=>{
  const fixture=await(await request.post('/test-fixture')).json();
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const general=page.locator('#author-general');await expect(general).toBeEnabled();
  await general.fill('Моя незбережена вказівка.');
  const versions=await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json();
  const ref=await(await request.get(`/api/versions/${versions.scene.heads.draft}`)).json();
  const other=await request.post(`/api/scenes/${fixture.scene_id}/draft`,{data:{
    text:ref.text,content_format:ref.version.content_format,expected_revision:versions.scene.revision,
    expected_source_version_id:ref.version.id,expected_comments_revision:0,comment_set:{general:'Інша вкладка.',comments:[]}
  }});
  expect(other.ok()).toBeTruthy();
  await page.locator('#save-text').click();
  await expect(page.locator('#notice')).toContainText(/Коментарі змінено|Comments changed/);
  await expect(general).toHaveValue('Моя незбережена вказівка.');
  await expect(general).toBeEnabled();
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
});

test('a long link in a comment wraps in the list instead of widening the page',async({page,request})=>{
  const {editor,popup}=await twoComments(page,request);
  await activate(editor.locator('.author-comment').first());
  await popup.locator('textarea').fill('https://example.com/'+'a'.repeat(100));
  await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  await page.locator('#author-comments summary').click();
  const text=page.locator('.author-comment-row').first().locator('p').nth(1);
  await expect(text).toBeVisible();
  expect(await text.evaluate(element=>element.scrollWidth-element.clientWidth)).toBe(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(page.viewportSize().width);
});

// COMMENT-DIALOG-SIZE: the comment window on a fragment that has none yet; `size` is the browser window.
async function openWindow(page,request,size){
  const fixture=await(await request.post('/test-fixture')).json();
  await page.setViewportSize(size);
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  const editor=page.locator('.rich-text-surface .ProseMirror'),popup=page.locator('#author-comment-popover');
  await expect(editor).toHaveAttribute('contenteditable','true');
  await expect(popup).toBeHidden();
  await selectWord(editor);
  await activate(page.getByRole('button',{name:/Коментувати|Comment selection/,exact:true}));
  await expect(popup).toBeVisible();
  return {editor,popup,field:popup.locator('textarea')};
}
const measure=popup=>popup.evaluate(element=>{
  const box=element.getBoundingClientRect(),field=element.querySelector('textarea'),save=element.querySelector('.actions').getBoundingClientRect();
  // Whole pixels: a dragged size is written without its fraction.
  return {left:Math.round(box.left),top:Math.round(box.top),width:Math.round(box.width),height:Math.round(box.height),right:Math.round(innerWidth-box.right),bottom:Math.round(innerHeight-box.bottom),
    fieldWidth:field.offsetWidth,fieldHeight:field.offsetHeight,hiddenText:field.scrollHeight-field.clientHeight,
    hiddenWindow:element.scrollHeight-element.clientHeight,hiddenWidth:element.scrollWidth-element.clientWidth,buttonsInside:save.bottom<=box.bottom};
});
async function dragCorner(page,popup,dx,dy){
  const box=await popup.boundingBox(),x=box.x+box.width-4,y=box.y+box.height-4;
  await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(x+dx,y+dy,{steps:8});await page.mouse.up();
}
const lines=count=>Array.from({length:count},(_,index)=>`Рядок ${index+1}`).join('\n');
const LARGE={width:1440,height:900};

test('a long comment opens whole, and one longer than the screen scrolls inside its field',async({page,request})=>{
  const {editor,popup,field}=await openWindow(page,request,LARGE);
  await field.fill(lines(15));
  await popup.getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true}).click();
  await activate(editor.locator('.author-comment'));
  await expect(popup).toBeVisible();
  await expect(field).toHaveValue(lines(15));
  // 24 px a line and 26 px of padding and border.
  expect(await measure(popup)).toMatchObject({width:640,fieldHeight:386,hiddenText:0,hiddenWindow:0,hiddenWidth:0,buttonsInside:true});
  await popup.screenshot({path:test.info().outputPath('comment-window-long.png')});
  await field.fill(lines(100));
  const full=await measure(popup);
  expect(full).toMatchObject({top:16,bottom:16,hiddenWindow:0,buttonsInside:true});
  expect(full.hiddenText).toBe(2426-full.fieldHeight);
});

test('the comment field follows the typing both ways',async({page,request})=>{
  const {popup,field}=await openWindow(page,request,LARGE);
  const opened=await measure(popup);
  expect(opened.fieldHeight).toBe(122);
  await field.fill(lines(10));
  expect(await measure(popup)).toMatchObject({top:opened.top,fieldHeight:266});
  await field.fill('Рядок');
  expect(await measure(popup)).toMatchObject({top:opened.top,fieldHeight:122});
});

test('the corner resizes the window with its field until it closes',async({page,request})=>{
  const {editor,popup,field}=await openWindow(page,request,LARGE);
  await field.fill(lines(4));
  const before=await measure(popup);
  await dragCorner(page,popup,100,60);
  const after=await measure(popup);
  expect(after).toMatchObject({left:before.left,top:before.top,width:740,height:before.height+60,fieldWidth:before.fieldWidth+100,fieldHeight:182,hiddenWidth:0});
  await popup.screenshot({path:test.info().outputPath('comment-window-resized.png')});
  await field.fill(lines(20));
  expect(await measure(popup)).toMatchObject({width:740,height:after.height,hiddenText:506-182});
  await field.fill(lines(4));
  await popup.getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true}).click();
  await activate(editor.locator('.author-comment'));
  await expect(popup).toBeVisible();
  expect(await measure(popup)).toMatchObject({width:640,fieldHeight:122});
});

test('a narrower window rewraps its text, and the corner stops 16 px from the screen edge',async({page,request})=>{
  const {popup,field}=await openWindow(page,request,LARGE);
  await field.fill('слово '.repeat(90));
  await popup.evaluate(element=>{element.style.width='400px';});
  await expect.poll(async()=>(await measure(popup)).hiddenText).toBe(0);
  await dragCorner(page,popup,3000,3000);
  expect(await measure(popup)).toMatchObject({right:16,bottom:16,hiddenWidth:0,buttonsInside:true});
  await dragCorner(page,popup,-3000,-3000);
  expect(await measure(popup)).toMatchObject({width:280,height:320,hiddenWidth:0});
});

test('a low visible area keeps the whole comment window reachable',async({page,request})=>{
  const {popup,field}=await openWindow(page,request,LARGE);
  await field.fill(lines(30));
  await page.setViewportSize({width:640,height:300});
  await expect.poll(async()=>{const {top,bottom,fieldHeight}=await measure(popup);return {top,bottom,fieldHeight};}).toEqual({top:16,bottom:16,fieldHeight:96});
  // The field is shorter here than its four rows, so measuring it could move the text under the caret.
  const scroll=()=>field.evaluate(element=>element.scrollTop),end=(await measure(popup)).hiddenText;
  await field.evaluate(element=>{element.setSelectionRange(element.value.length,element.value.length);element.scrollTop=element.scrollHeight;});
  expect(await scroll()).toBe(end);
  await page.keyboard.type('!');
  expect(await scroll()).toBe(end);
  const save=popup.getByRole('button',{name:/Зберегти коментар|Save comment/,exact:true});
  await save.scrollIntoViewIfNeeded();
  await expect(save).toBeInViewport({ratio:1});
});

test('the comment window follows a visible area shifted by the keyboard or a pinch',async({page,request})=>{
  const {popup,field}=await openWindow(page,request,LARGE);
  await field.fill(lines(30));
  // What a phone reports: the page keeps its size, and only a part of it is visible.
  const show=area=>page.evaluate(area=>{
    Object.defineProperties(window.visualViewport,Object.fromEntries(Object.entries(area).map(([name,value])=>[name,{value,configurable:true}])));
    window.visualViewport.dispatchEvent(new Event('scroll'));
  },area);
  await show({width:600,height:400,offsetLeft:300,offsetTop:200});
  expect(await measure(popup)).toMatchObject({left:316,top:216,width:568,height:368});
  await field.fill(lines(31));
  expect(await measure(popup)).toMatchObject({left:316,top:216,width:568,height:368});
  await show({width:240,height:300,offsetLeft:100,offsetTop:50});
  expect(await measure(popup)).toMatchObject({left:116,top:66,width:208,height:268});
});
