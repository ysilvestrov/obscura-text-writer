import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'uk-UA'});

// The new-story form keeps its field explanations behind a "?" next to the field name, as the scene settings do.
const HINTS={
  'word-target-help':'Рекомендовано до 15 000 слів',
  'story-language-hint':'Мову твору можна змінити, доки в ньому немає матеріалу, створеного моделлю.',
  'writing-mode-help':'«Пише Obscura»: тексти пишуть моделі Obscura, а чат через MCP лише допомагає. «Пише чат»: чат через MCP пише тексти сам. «Пишу сам»: прозу пишете ви, а моделі ведуть пам’ять і перевіряють узгодженість, але не пишуть і не переписують прози. Режим можна змінити в налаштуваннях твору.',
};
const helpButton=(form,id)=>form.locator(`button.help-tip[aria-describedby="${id}"]`);

test('new story hints open on mouse hover, a press beside the circle and keyboard focus',async({page})=>{
  const created=[];
  await page.route('**/api/stories',route=>{created.push(route.request().method());return route.abort()});
  await page.goto('/');
  const form=page.locator('#new-story'),title=form.getByLabel('Назва нового твору',{exact:true});
  await title.fill('Маяк');  // a valid form: only the button type keeps a "?" press from sending it
  for(const [id,text] of Object.entries(HINTS)){
    const tip=form.locator(`#${id}`),help=helpButton(form,id);
    await expect(tip).toBeHidden();
    await expect(tip).toHaveText(text);
    await help.hover();
    await expect(tip).toBeVisible();
    await page.mouse.move(1,1);
    await expect(tip).toBeHidden();
    // The invisible press area is 42px wide, so a press 9px above the 24px circle still counts.
    await help.click({position:{x:12,y:-9},force:true});
    await page.mouse.move(1,1);
    await expect(tip).toBeVisible();
    await title.focus();
    await expect(tip).toBeHidden();
    await help.focus();
    await expect(tip).toBeVisible();
    await title.focus();
    await expect(tip).toBeHidden();
  }
  expect(created).toEqual([]);
});

test('new story fields keep their names, one row and a 42px press area for the hints',async({page})=>{
  await page.setViewportSize({width:1280,height:900});
  await page.goto('/');
  const form=page.locator('#new-story');
  await expect(form.locator('small')).toHaveCount(0);
  await expect(form.getByLabel('Орієнтир, слів',{exact:true})).toHaveAttribute('aria-describedby','word-target-help');
  await expect(form.getByLabel('Мова твору',{exact:true})).toHaveAttribute('aria-describedby','story-language-hint');
  await expect(form.getByLabel('Хто пише тексти',{exact:true})).toHaveAttribute('aria-describedby','writing-mode-help');
  const tops=await form.evaluate(el=>['title','target_words','language','writing_mode'].map(name=>Math.round(el.elements[name].getBoundingClientRect().top)));
  expect(tops).toEqual([tops[0],tops[0],tops[0],tops[0]]);
  const areas=await form.locator('.help-tip').evaluateAll(buttons=>buttons.map(button=>{
    const box=button.getBoundingClientRect(),area=getComputedStyle(button,'::before');
    return [box.width,box.height,parseFloat(area.width),parseFloat(area.height)];
  }));
  expect(areas).toEqual([[24,24,42,42],[24,24,42,42],[24,24,42,42]]);
});

for(const width of [375,660,1280])test(`an open new story hint stays inside a ${width}px window`,async({page})=>{
  await page.setViewportSize({width,height:900});
  await page.goto('/');
  const form=page.locator('#new-story');
  for(const id of Object.keys(HINTS)){
    await helpButton(form,id).focus();
    await expect(form.locator(`#${id}`)).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth)).toBeLessThanOrEqual(0);
  }
});
