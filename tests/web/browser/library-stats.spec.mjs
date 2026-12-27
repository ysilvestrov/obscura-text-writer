import {test,expect} from '../../../frontend/browser-test.mjs';

// LIBRARY-STATS in the browser: both views and the post link (neutral texts; the library's answers are scripted here).
test.use({locale:'uk-UA'});
const zero={book:0,chapter:0,epub:0,pdf:0};
const common={schema:1,since:'2026-12-20',from:'2026-11-25',to:'2026-12-24',totals:{book:14,chapter:31,epub:3,pdf:2},
  days:[{day:'2026-12-20',book:4,chapter:6,epub:1,pdf:0},{day:'2026-12-22',book:9,chapter:25,epub:2,pdf:1},{day:'2026-12-24',...zero,book:1,pdf:1}],
  sources:[{via:'utm',source:'facebook',campaign:'rizdvo',book:9,chapter:20,epub:2,pdf:1},{via:'direct',source:'',campaign:'',book:5,chapter:11,epub:1,pdf:1}],sources_omitted:0};
const chapters=[{n:1,title:'<i>Пристань</i>',count:20},{n:2,title:'Шторм',count:11},{n:5,title:null,count:0}];
const books=[{edition_id:'e1',title:'Маяк',book:14,chapter:31,epub:3,pdf:1},{edition_id:'0123456789ab',title:null,local_title:null,...zero,pdf:1}];

async function open(page,request,extra={}){
  const story=await(await request.post('/api/stories',{data:{title:'Маяк'}})).json(),asked=[];
  const published={url:'https://obscurabooks.com/books/e1',published_at:'2026-12-20T10:00:00Z',updated_at:'2026-12-20T10:00:00Z',package_sha256:'ab',age_rating:'0+'};
  await page.route(`**/api/stories/${story.id}/library`,route=>route.fulfill({json:{published,age_rating:'0+',issues:[],cover_key:null,confirmed:{age_neutral_cover:false,not_erotica:false},
    connection:{url:'https://obscurabooks.com',token:{source:'store',stored:true,store_available:true}}}}));
  await page.route('**/library/stats?*',route=>{
    const url=new URL(route.request().url()),whole=url.pathname==='/api/library/stats';
    asked.push([whole?'library':'story',url.searchParams.get('days')]);
    return route.fulfill({json:{...common,...extra,...(whole?{books}:{edition_id:'e1',title:'Маяк',chapters})}});
  });
  await page.goto(`/stories/${story.id}/publication`);
  await expect(page.locator('.library-state')).toContainText('Опубліковано');
  return asked;
}

test('both views show their numbers and fit the page',async({page,request})=>{
  const asked=await open(page,request);
  expect(asked).toEqual([]);
  await page.locator('.library-stats > summary').click();
  await expect(page.locator('.library-stats-totals dd')).toHaveText(['14','31','3','2']);
  await expect(page.locator('.library-stats-day')).toHaveCount(5);
  const heights=await page.locator('.library-stats-day > span').evaluateAll(bars=>bars.map(bar=>Math.round(bar.getBoundingClientRect().height)));
  expect(heights.map(height=>height>0)).toEqual([true,false,true,false,true]);
  await expect(page.locator('.library-stats-items tbody tr').first()).toHaveText('1<i>Пристань</i>20');
  await page.locator('.library-stats-scope').selectOption({label:'Уся бібліотека'});
  await expect(page.locator('.library-stats-items tbody tr').nth(1)).toHaveText('Знята книжка 012345670001');
  await page.locator('.library-stats-period').selectOption({label:'Увесь час'});
  await expect.poll(()=>asked).toEqual([['story','30'],['library','30'],['library','all']]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
});

test('a long chart opens at the newest day with the dates under their bars',async({page,request})=>{
  await page.setViewportSize({width:375,height:800});
  await open(page,request,{since:'2026-06-01',from:'2026-09-26'});
  await page.locator('.library-stats > summary').click();
  await expect(page.locator('.library-stats-day')).toHaveCount(90);
  const right=locator=>locator.evaluate(node=>Math.round(node.getBoundingClientRect().right));
  const plot=page.locator('.library-stats-plot'),last=page.locator('.library-stats-day').last(),label=page.locator('.library-stats-axis span').last();
  expect([await right(last),await right(label)]).toEqual([await right(plot),await right(plot)]);
});

test('a post link is copied with its label',async({page,request,context})=>{
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  await open(page,request);
  await page.locator('.library-stats > summary').click();
  await page.getByLabel('Мережа').fill(' Facebook ');
  await page.getByLabel('Назва допису').fill('Різдво');
  await expect(page.locator('.library-post-campaign-hint')).toBeVisible();
  await expect(page.getByRole('button',{name:'Копіювати',exact:true})).toBeDisabled();
  await page.getByLabel('Назва допису').fill('Rizdvo 2026');
  await page.getByRole('button',{name:'Копіювати',exact:true}).click();
  await expect(page.locator('.library-post-status')).toHaveText('Посилання скопійовано.');
  expect(await page.evaluate(()=>navigator.clipboard.readText())).toBe('https://obscurabooks.com/books/e1?utm_source=facebook&utm_campaign=rizdvo-2026');
});
