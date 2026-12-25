import {test,expect} from '../../../frontend/browser-test.mjs';

// EDIT-LOOP-STOP-S06: a stopped Copyeditor loop says how many edits wait and how many passes are done, nothing else.
for(const [locale,text] of [['uk-UA','Запропоновано правок: 2. Зроблено проходів: 2 із 5.'],['en-US','Edits proposed: 2. Passes done: 2 of 5.']]){
  test.describe(locale,()=>{
    test.use({locale});
    test('the notice of a stopped loop counts the edits and the passes',async({page,request})=>{
      const f=await(await request.post('/test-editor-edits')).json();
      await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
      page.on('dialog',dialog=>dialog.accept());
      await expect(page.locator('#workspace-primary')).toBeEnabled();
      await page.locator('#workspace-primary').click();
      await expect(page.locator('#notice .notice-message')).toHaveText(text);
      await expect(page.locator('#copyedit-panel input[type=checkbox]')).toHaveCount(2);
    });
  });
}
