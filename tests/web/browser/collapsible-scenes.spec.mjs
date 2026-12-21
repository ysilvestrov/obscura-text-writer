import {test,expect} from '../../../frontend/browser-test.mjs';

test('long scene list collapses above imports without losing dirty text or selection',async({page,request})=>{
  const f=await(await request.post('/test-fixture')).json();
  const plan=Array.from({length:64},(_,i)=>`Сцена ${i+2}: Прогулянка\nОпис події.\n`).join('\n');
  const imported=await request.post(`/api/stories/${f.story_id}/sources`,{multipart:{plan:{name:'many-scenes.md',mimeType:'text/plain',buffer:Buffer.from(plan)}}});expect(imported.ok()).toBeTruthy();
  await page.goto(`/stories/${f.story_id}?scene=${f.scene_id}&material=draft`);
  await expect(page.locator('#scene-count')).toHaveText('65');
  await expect(page.locator('#mode-tabs [data-mode=draft]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy','false');
  const list=page.locator('#scene-list-section');
  await expect(list).toHaveAttribute('open','');
  await expect(page.locator('.ProseMirror')).toHaveAttribute('contenteditable','true');
  await page.locator('.ProseMirror').fill('Незбережений авторський текст.');
  // Read-only previews use POST too (the «Узгодженість сцени» panel asks /audit/preview); they change no data.
  const readOnly=url=>new URL(url).pathname.endsWith('/audit/preview');
  let mutations=0;page.on('request',r=>{if(['POST','PUT','PATCH','DELETE'].includes(r.method())&&!readOnly(r.url()))mutations++;});
  await list.locator(':scope > summary').click({timeout:3000});
  await expect(list).not.toHaveAttribute('open','');
  await expect(page.locator('.importer')).toBeVisible();
  expect(await list.evaluate(e=>e.nextElementSibling.matches('.importer'))).toBe(true);
  await expect(page.locator('.importer > summary')).toBeInViewport();
  await expect(page.locator('#scene-select-mobile')).toHaveValue(f.scene_id);
  await expect(page.locator('#mode-tabs [data-mode=draft]')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('.ProseMirror')).toHaveText('Незбережений авторський текст.');
  await page.locator('[data-ui-locale=en]').click();
  await expect(list).not.toHaveAttribute('open','');
  await expect(list.locator('summary')).toContainText('SCENES');
  await page.evaluate(()=>import('/static/editor.js').then(m=>m.refresh()));
  await expect(list).not.toHaveAttribute('open','');
  await expect(page.locator('.ProseMirror')).toHaveText('Незбережений авторський текст.');
  await page.evaluate(()=>scrollTo(0,0));
  const panel=await page.locator('.scene-panel').boundingBox();
  await page.screenshot({path:test.info().outputPath('collapsed-scenes.png'),clip:{x:panel.x,y:panel.y,width:panel.width,height:Math.min(220,panel.height)}});
  await list.locator(':scope > summary').focus();await page.keyboard.press('Enter');
  await expect(list).toHaveAttribute('open','');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  await expect(page.locator('#scene-select-mobile')).toHaveValue(f.scene_id);
  page.once('dialog',d=>d.accept());await page.reload();
  await expect(list).toHaveAttribute('open','');
  await expect(page.locator('#scene-select-mobile')).toHaveValue(f.scene_id);
  expect(mutations).toBe(0);
});

