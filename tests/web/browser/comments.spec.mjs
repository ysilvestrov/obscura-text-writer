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

// COMMENT-NAVIGATION: a draft of 60 paragraphs; `notes`: [paragraph, instruction] in the order they are written. Saved, in Ukrainian.
const PREVIOUS='Попередній коментар',NEXT='Наступний коментар';
async function selectStart(editor,paragraph,start,end){
  await editor.locator('p').nth(paragraph).evaluate((element,[start,end])=>{
    element.closest('.ProseMirror').focus();element.scrollIntoView({block:'center'});
    const text=document.createTreeWalker(element,NodeFilter.SHOW_TEXT).nextNode();
    window.getSelection().setBaseAndExtent(text,start,text,end);document.dispatchEvent(new Event('selectionchange'));
  },[start,end]);
}
const SIXTY=Array.from({length:60},(_,index)=>`Абзац ${index+1} про море.`);
async function longDraft(page,request,notes,paragraphs=SIXTY){
  const fixture=await(await request.post('/test-fixture')).json();
  const {scene}=await(await request.get(`/api/scenes/${fixture.scene_id}/versions`)).json();
  await request.post(`/api/scenes/${fixture.scene_id}/draft`,{data:{text:paragraphs.join('\n\n'),expected_revision:scene.revision,content_format:'markdown'}});
  await page.goto(`/stories/${fixture.story_id}`);
  await page.locator('#mode-tabs [data-mode="draft"]').click();
  await activate(page.locator('[data-ui-locale="uk"]'));
  const editor=page.locator('.rich-text-surface .ProseMirror'),popup=page.locator('#author-comment-popover'),field=popup.locator('textarea');
  await expect(editor).toHaveAttribute('contenteditable','true');
  for(const [paragraph,instruction] of notes){
    await selectStart(editor,paragraph,0,5);
    await activate(page.getByRole('button',{name:'Коментувати',exact:true}));
    await field.fill(instruction);
    await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  }
  await page.locator('#save-text').click();
  await expect(page.locator('#save-state')).toHaveText('Збережено');
  const button=name=>popup.getByRole('button',{name,exact:true});
  // The row of the author's fragment list opens the comment without a click in the text.
  const openRow=async index=>{
    await page.locator('#author-comments details').evaluate(element=>{element.open=true;});
    await page.locator('.author-comment-row').nth(index).getByRole('button',{name:'Редагувати коментар',exact:true}).click();
    await expect(popup).toBeVisible();
  };
  return {fixture,editor,popup,field,previous:button(PREVIOUS),next:button(NEXT),button,openRow};
}
const THREE=[[30,'Другий.'],[59,'Третій.'],[0,'Перший.']];

test('the arrows walk the comments in text order and stop at the ends',async({page,request})=>{
  const {editor,popup,field,previous,next,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await expect(field).toHaveValue('Перший.');
  await expect(previous).toBeDisabled();await expect(next).toBeEnabled();
  await popup.screenshot({path:test.info().outputPath('comment-navigation.png')});
  await activate(next);
  await expect(field).toHaveValue('Другий.');
  await expect(previous).toBeEnabled();await expect(next).toBeEnabled();
  await activate(next);
  await expect(field).toHaveValue('Третій.');
  await expect(previous).toBeEnabled();await expect(next).toBeDisabled();
  await activate(previous);
  await expect(field).toHaveValue('Другий.');
  await expect(page.locator('#save-state')).toHaveText('Збережена версія');
  await page.keyboard.press('Escape');
  await expect(popup).toBeHidden();
  await expect(editor).toBeFocused();
});

test('a single comment has nowhere to go, and a new one has no arrows',async({page,request})=>{
  const {editor,popup,previous,next,openRow}=await longDraft(page,request,[[0,'Перший.']]);
  await openRow(0);
  await expect(previous).toBeDisabled();await expect(next).toBeDisabled();
  await page.keyboard.press('Escape');
  await selectStart(editor,1,0,5);
  await activate(page.getByRole('button',{name:'Коментувати',exact:true}));
  await expect(popup).toBeVisible();
  await expect(previous).toBeHidden();await expect(next).toBeHidden();
});

test('a move keeps what is typed; cancel then drops only the current comment',async({page,request})=>{
  const {fixture,field,next,previous,button,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await field.fill('Перший, уточнений.');
  await activate(next);
  await expect(field).toHaveValue('Другий.');
  await field.fill('Не лишиться.');
  await activate(button('Скасувати'));
  await expect(page.locator('#save-state')).toHaveText('Незбережені зміни');
  await openRow(1);
  await expect(field).toHaveValue('Другий.');
  await activate(previous);
  await expect(field).toHaveValue('Перший, уточнений.');
  await page.keyboard.press('Escape');
  const sent=page.waitForRequest(`**/api/scenes/${fixture.scene_id}/draft`);
  await page.locator('#save-text').click();
  expect((await sent).postDataJSON().comment_set.comments.map(comment=>comment.instruction)).toEqual(['Перший, уточнений.','Другий.','Третій.']);
});

test('an emptied field keeps the author on the comment and says why',async({page,request})=>{
  const {popup,field,next,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await field.fill('');
  await activate(next);
  await expect(popup.locator('[role="alert"]')).toHaveText('Вкажіть непорожній коментар до 8000 символів.');
  await expect(popup.locator('blockquote')).toHaveText('Абзац');
  await expect(field).toHaveValue('');
  await field.fill('Знову перший.');
  await activate(next);
  await expect(field).toHaveValue('Другий.');
  await expect(popup.locator('[role="alert"]')).toBeEmpty();
  // A new language renders the texts again, but not the error that is gone.
  await page.evaluate(()=>document.querySelector('[data-ui-locale="en"]').click());
  await expect(popup.getByRole('button',{name:'Next comment',exact:true})).toBeVisible();
  await expect(popup.locator('[role="alert"]')).toBeEmpty();
});

// Exactly `length` characters of ordinary words.
const words=length=>'слово '.repeat(length).slice(0,length-1)+'.';
test('a move takes the longest instruction, and one character more keeps the author on the comment',async({page,request})=>{
  const {popup,field,previous,next,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await field.fill(words(8001));
  await activate(next);
  await expect(popup.locator('[role="alert"]')).toHaveText('Вкажіть непорожній коментар до 8000 символів.');
  await expect(field).toHaveValue(words(8001));
  await field.fill(words(8000));
  await activate(next);
  await expect(field).toHaveValue('Другий.');
  await activate(previous);
  await expect(field).toHaveValue(words(8000));
});

test('a move over the common limit of the instructions leaves the working notes as they were',async({page,request})=>{
  const long=words(8000);
  const {popup,field,next,openRow}=await longDraft(page,request,[[0,'Перший.'],...[10,20,30,40,50].map(paragraph=>[paragraph,long])]);
  // 40,000 in the other comments and 3,000 here leave 7,000 of the 50,000.
  await page.locator('#author-general').fill(words(3000));
  await openRow(0);
  await field.fill(words(7001));
  await activate(next);
  await expect(popup.locator('[role="alert"]')).toHaveText('Інструкції перевищують сумарний ліміт 50000 символів.');
  await expect(field).toHaveValue(words(7001));
  await page.keyboard.press('Escape');
  await openRow(0);
  await expect(field).toHaveValue('Перший.');
  await field.fill(words(7000));
  await activate(next);
  await expect(field).toHaveValue(long);
});

test('a comment that lost its place in the text stays in the queue',async({page,request})=>{
  const {editor,field,next,openRow}=await longDraft(page,request,THREE);
  await selectStart(editor,30,2,2);await page.keyboard.type('!');
  await expect(page.locator('#author-comments')).toContainText('Потребує прив’язки');
  await openRow(0);
  await activate(next);
  await expect(field).toHaveValue('Другий.');
  await activate(next);
  await expect(field).toHaveValue('Третій.');
});

test('the keyboard stays on the arrow and turns to the other one at the end',async({page,request})=>{
  const {editor,field,previous,next,button,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await next.focus();
  await page.keyboard.press('Enter');
  await expect(field).toHaveValue('Другий.');
  await expect(next).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(field).toHaveValue('Третій.');
  await expect(previous).toBeFocused();
  await page.keyboard.press('Escape');
  await activate(page.locator('[data-ui-locale="en"]'));
  await activate(editor.locator('.author-comment').last());
  await expect(button('Previous comment')).toHaveAttribute('title','Previous comment');
  await expect(button('Next comment')).toHaveAttribute('title','Next comment');
});

const rowOf=popup=>popup.locator('.actions').evaluate(element=>{const box=element.getBoundingClientRect();return {left:Math.round(box.left),top:Math.round(box.top)};});

test('the row of buttons stays under the pointer, and returns after a comment as tall as the screen',async({page,request})=>{
  const {popup,field,previous,next,openRow}=await longDraft(page,request,[[0,'Перший.'],[20,lines(8)],[40,lines(100)],[59,'Останній.']]);
  await openRow(0);
  // Low enough for the eight lines to grow upwards.
  await popup.evaluate(element=>{element.anchorRect=new DOMRect(100,innerHeight-60,40,20);window.dispatchEvent(new Event('resize'));});
  const row=await rowOf(popup);
  await activate(next);
  await expect(field).toHaveValue(lines(8));
  expect(await rowOf(popup)).toEqual(row);
  await activate(next);
  await expect(field).toHaveValue(lines(100));
  expect(await measure(popup)).toMatchObject({top:16,bottom:16,buttonsInside:true});
  await activate(next);
  await expect(field).toHaveValue('Останній.');
  expect(await rowOf(popup)).toEqual(row);
  await activate(previous);await activate(previous);
  await expect(field).toHaveValue(lines(8));
  expect(await rowOf(popup)).toEqual(row);
});

test('a size set by the corner lives through a move',async({page,request})=>{
  await page.setViewportSize(LARGE);
  const {popup,field,next,openRow}=await longDraft(page,request,[[0,'Перший.'],[59,lines(20)]]);
  await openRow(0);
  await dragCorner(page,popup,-100,-20);
  const before=await measure(popup);
  await activate(next);
  await expect(field).toHaveValue(lines(20));
  const {left,top,width,height}=await measure(popup);
  expect({left,top,width,height}).toEqual({left:before.left,top:before.top,width:before.width,height:before.height});
});

// The part of the fragment the author sees: inside the box of the draft and off the comment window.
const fragmentSeen=(page,index)=>page.evaluate(index=>{
  const mark=document.querySelectorAll('.author-comment')[index].getBoundingClientRect(),text=document.querySelector('.rich-text-surface .ProseMirror').getBoundingClientRect(),popup=document.querySelector('#author-comment-popover').getBoundingClientRect();
  return {inDraft:mark.top>=text.top&&mark.bottom<=text.bottom,onScreen:mark.top>=0&&mark.bottom<=innerHeight,offWindow:mark.bottom<=popup.top||mark.top>=popup.bottom};
},index);
const SEEN={inDraft:true,onScreen:true,offWindow:true};

for(const [where,control] of [['on the page','#mode-tabs [data-mode="draft"]'],['in the focus mode','#workspace-focus']])test(`a move shows the fragment beside the window ${where}`,async({page,request})=>{
  const {editor,popup,field,previous,next}=await longDraft(page,request,THREE);
  await page.locator(control).click();
  await editor.evaluate(element=>{element.scrollTop=0;});
  await activate(editor.locator('.author-comment').first());
  await expect(popup).toBeVisible();
  await activate(next);await expect(field).toHaveValue('Другий.');
  expect(await fragmentSeen(page,1)).toEqual(SEEN);
  await activate(next);await expect(field).toHaveValue('Третій.');
  expect(await fragmentSeen(page,2)).toEqual(SEEN);
  await page.screenshot({path:test.info().outputPath('comment-navigation-last.png')});
  await activate(previous);await activate(previous);await expect(field).toHaveValue('Перший.');
  expect(await fragmentSeen(page,0)).toEqual(SEEN);
});

test('a fragment taller than the draft is shown from its beginning',async({page,request})=>{
  const tall='слово '.repeat(900).trim();
  const {editor,field,popup,next,openRow}=await longDraft(page,request,[[0,'Перший.']],[...SIXTY.slice(0,20),tall,...SIXTY.slice(20)]);
  await selectStart(editor,20,0,tall.length);
  await activate(page.getByRole('button',{name:'Коментувати',exact:true}));
  await field.fill('Довгий.');
  await popup.getByRole('button',{name:'Зберегти коментар',exact:true}).click();
  await openRow(0);
  await activate(next);await expect(field).toHaveValue('Довгий.');
  const start=await page.evaluate(()=>{
    const line=document.querySelectorAll('.author-comment')[1].getClientRects()[0],text=document.querySelector('.rich-text-surface .ProseMirror').getBoundingClientRect(),popup=document.querySelector('#author-comment-popover').getBoundingClientRect();
    return {inDraft:line.top>=text.top&&line.bottom<=text.bottom,onScreen:line.top>=0&&line.bottom<=innerHeight,offWindow:line.bottom<=popup.top||line.top>=popup.bottom};
  });
  expect(start).toEqual(SEEN);
});

test('after a move a resized visible area leaves the window where it is',async({page,request})=>{
  const {popup,field,next,openRow}=await longDraft(page,request,THREE);
  await openRow(0);
  await activate(next);await expect(field).toHaveValue('Другий.');
  const before=await measure(popup);
  // The fragment the window was opened at is elsewhere by now; the keyboard of a phone closes.
  await popup.evaluate(element=>{element.anchorRect=new DOMRect(0,0,10,10);window.visualViewport.dispatchEvent(new Event('resize'));});
  expect(await measure(popup)).toEqual(before);
  expect(await fragmentSeen(page,1)).toEqual(SEEN);
});
