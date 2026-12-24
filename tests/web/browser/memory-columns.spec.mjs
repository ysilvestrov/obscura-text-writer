import {test,expect} from '../../../frontend/browser-test.mjs';
test.use({locale:'en-US'});

// The words of an element that the layout broke across lines.
const brokenWords=cell=>cell.evaluate(element=>{
  const broken=[],walker=document.createTreeWalker(element,NodeFilter.SHOW_TEXT);
  for(let node=walker.nextNode();node;node=walker.nextNode())for(const word of node.data.matchAll(/\p{L}+/gu)){
    const range=document.createRange();range.setStart(node,word.index);range.setEnd(node,word.index+word[0].length);
    if(new Set([...range.getClientRects()].map(rect=>Math.round(rect.top))).size>1)broken.push(word[0]);
  }
  return broken;
});

// #672: an open long quote took the width, and the category and the source were left one letter wide.
test('an open quote leaves the other columns of the memory table readable',async({page,request})=>{
  const fixture=await(await request.post('/test-core-review')).json();
  await page.route('**/memory-view',async route=>{
    const response=await route.fetch(),data=await response.json();
    data.rows=data.rows.slice(0,1).map(row=>({...row,category:'timeline',category_label:'Хронологія',source_title:'Matthew Cuthbert is surprised',quote:'She had been waiting there for a long time, looking at everything around her. '.repeat(6)}));
    await route.fulfill({response,json:data});
  });
  await page.goto(`/stories/${fixture.story_id}?scene=${fixture.first_scene_id}&material=memory`);
  const table=page.locator('#memory-view table.memory-table'),row=table.locator('tbody tr').first();
  await row.locator('summary').click();
  await expect(row.locator('details p').first()).toBeVisible();
  await page.screenshot({path:test.info().outputPath('memory-columns.png')});
  await expect(row.locator('td').nth(2)).toContainText('Timeline');
  for(const cell of [2,3])expect(await brokenWords(row.locator('td').nth(cell))).toEqual([]);
  expect(await brokenWords(table.locator('thead'))).toEqual([]);
  const wrap=page.locator('#memory-view .memory-table-wrap');
  expect(await wrap.evaluate(el=>el.scrollWidth-el.clientWidth)).toBe(0);
});
