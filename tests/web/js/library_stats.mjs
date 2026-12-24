// LIBRARY-STATS: the «Статистика» section of the library block over a fake DOM and a scripted API.
// Run: node library_stats.mjs <repo root> <scenario>
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {makeDocument,tick} from './fact-dom.mjs';
const at=name=>import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/'+name).href);
const doc=makeDocument([]);
const {mountLibraryStats,labelValue,postLink,chartDays}=await at('library-stats.js');
const i18n=await at('i18n.js');
const {setLocale}=i18n;

const zero={book:0,chapter:0,epub:0,pdf:0};
const common={schema:1,since:'2026-12-20',from:'2026-12-18',to:'2026-12-22',sources_omitted:0,
  totals:{book:5,chapter:12,epub:2,pdf:1},
  days:[{day:'2026-12-20',...zero,book:4},{day:'2026-12-22',book:1,chapter:12,epub:2,pdf:1}],
  sources:[{via:'utm',source:'facebook',campaign:'rizdvo',...zero,book:3},{via:'utm',source:'x',campaign:'',...zero,book:2},
    {via:'ref',source:'example.com',campaign:'',...zero,chapter:4},{via:'site',source:'',campaign:'',...zero,chapter:8},
    {via:'direct',source:'',campaign:'',...zero,epub:2},{via:'other',source:'',campaign:'',...zero,pdf:1}]};
const story={...common,edition_id:'e1',title:'Маяк',chapters:[{n:1,title:'<b>Перша</b>',count:9},{n:2,title:'Друга',count:0},{n:7,title:null,count:3}]};
const library={...common,books:[{edition_id:'e1',title:'Маяк',...zero,book:5},{edition_id:'0123456789ab',title:null,local_title:null,...zero,pdf:1},
  {edition_id:'e3',title:null,local_title:'Чернетка',...zero,epub:2}]};
const url=(scope,days)=>(scope==='library'?'/api/library/stats':'/api/stories/s1/library/stats')+'?days='+days;
const failure=(status,data)=>Object.assign(new Error('Помилка сервера'),{status,data});

function setup(answers){
  const host=doc.createElement('section');doc.body.append(host);
  const calls=[];
  const request=async target=>{calls.push(target);return answers.shift()()};
  const mounted=mountLibraryStats(host,{storyId:'s1',request,i18n});
  const one=name=>host.byClass(name)[0];
  const rows=name=>one(name).all(node=>node.tag==='tr').map(row=>row.children.map(cell=>cell.textContent));
  const choose=(name,value)=>{one(name).value=value;one(name).fire('change')};
  const open=()=>{const box=one('library-stats');box.open=true;box.fire('toggle')};
  const type=(name,value)=>{one(name).value=value;one(name).fire('input')};
  return {host,calls,mounted,one,rows,choose,open,type};
}
const settle=async()=>{for(let i=0;i<6;i++)await tick()};
const later=()=>{let resolve;const promise=new Promise(done=>{resolve=done});return {promise,resolve}};

const scenarios={
  async nothing_is_asked_until_the_section_opens(){
    const {calls,one,open}=setup([()=>story]);await settle();
    assert.deepEqual(calls,[]);
    open();await settle();
    assert.deepEqual(calls,[url('story','30')]);
    one('library-stats').open=false;one('library-stats').fire('toggle');open();await settle();
    assert.deepEqual(calls,[url('story','30')]);
  },
  async a_story_shows_totals_days_chapters_and_sources(){
    const {one,rows,open}=setup([()=>story]);open();await settle();
    assert.deepEqual(one('library-stats-totals').children.map(tile=>tile.children.map(part=>part.textContent)),
      [['Сторінка книжки','5'],['Глави','12'],['EPUB','2'],['PDF','1']]);
    assert.deepEqual(rows('library-stats-days'),[['День','Сторінка книжки','Глави','EPUB','PDF'],['20 груд. 2026 р.','4','0','0','0'],
      ['21 груд. 2026 р.','0','0','0','0'],['22 груд. 2026 р.','1','12','2','1']]);
    assert.deepEqual(one('library-stats-chart').children.map(day=>day.children[0].style.height),['25%','0%','100%']);
    assert.deepEqual(rows('library-stats-items'),[['Номер','Назва','Відкриття'],['1','<b>Перша</b>','9'],['2','Друга','0'],['7','Глава 7 (немає в поточній версії)','3']]);
    assert.deepEqual(rows('library-stats-sources').map(row=>row[0]),
      ['Джерело','facebook / rizdvo','x','example.com','Перехід усередині сайту','Без джерела','Інше']);
    assert.deepEqual(rows('library-stats-sources')[1],['facebook / rizdvo','3','0','0','0']);
    assert.equal(one('library-stats-omitted'),undefined);
    assert.equal(one('library-stats-note').textContent,'Рахуються відкриття, а не люди. Твої відвідини теж тут. Дані з 20 груд. 2026 р.');
    assert.equal(one('library-stats-status').textContent,'');
  },
  async the_library_shows_books(){
    const {calls,one,rows,open,choose}=setup([()=>story,()=>({...library,sources_omitted:3})]);open();await settle();
    choose('library-stats-scope','library');await settle();
    assert.deepEqual(calls,[url('story','30'),url('library','30')]);
    assert.deepEqual(rows('library-stats-items'),[['Книжка','Сторінка книжки','Глави','EPUB','PDF'],['Маяк','5','0','0','0'],
      ['Знята книжка 01234567','0','0','0','1'],['Чернетка','0','0','2','0']]);
    assert.equal(one('library-stats-omitted').textContent,'Ще джерел: 3');
    assert.equal(one('library-stats-shown').textContent,'Уся бібліотека, 20 груд. 2026 р. – 22 груд. 2026 р.');
  },
  async a_late_answer_does_not_replace_a_newer_one(){
    const slow=later(),{calls,one,open,choose}=setup([()=>story,()=>slow.promise,()=>({...story,totals:{...story.totals,book:77}})]);
    open();await settle();
    choose('library-stats-period','90');await settle();
    assert.equal(one('library-stats-status').textContent,'Завантажую…');
    assert.equal(one('library-stats-totals').children[0].children[1].textContent,'5');
    choose('library-stats-period','7');await settle();
    slow.resolve({...story,totals:{...story.totals,book:11}});await settle();
    assert.deepEqual(calls,[url('story','30'),url('story','90'),url('story','7')]);
    assert.equal(one('library-stats-totals').children[0].children[1].textContent,'77');
    assert.equal(one('library-stats-status').textContent,'');
  },
  async a_late_failure_does_not_cover_a_newer_answer(){
    const slow=later(),{one,open,choose}=setup([()=>slow.promise,()=>story]);
    open();choose('library-stats-period','7');await settle();
    slow.resolve(Promise.reject(failure(502,{error:'Бібліотека недоступна. Перевірте з\'єднання.'})));await settle();
    assert.equal(one('library-stats-status').textContent,'');
  },
  async a_failure_keeps_the_numbers_and_is_translated(){
    const {one,open}=setup([()=>story,()=>{throw failure(502,{error:'Ця бібліотека ще не підтримує статистики',retry_after:null})},
      ()=>{throw failure(422,{issues:['Задайте токен публікації']})}]);
    open();await settle();
    one('library-stats-refresh').click();await settle();
    assert.equal(one('library-stats-status').textContent,'Ця бібліотека ще не підтримує статистики');
    assert.equal(one('library-stats-totals').children[0].children[1].textContent,'5');
    setLocale('en');
    assert.equal(one('library-stats-status').textContent,'This library does not support statistics yet');
    assert.deepEqual(one('library-stats-totals').children.map(tile=>tile.children[0].textContent),['Book page','Chapters','EPUB','PDF']);
    assert.equal(one('library-stats-note').textContent,'Openings are counted, not people. Your own visits are here too. Data since 20 Dec 2026');
    setLocale('uk');
    one('library-stats-refresh').click();await settle();
    assert.equal(one('library-stats-status').textContent,'Задайте токен публікації');
  },
  async an_empty_period_says_so(){
    const {one,open}=setup([()=>({...story,totals:zero,days:[],sources:[]})]);open();await settle();
    assert.equal(one('library-stats-empty').textContent,'За цей період відкриттів немає');
    assert.equal(one('library-stats-chart'),undefined);
    assert.equal(one('library-stats-sources'),undefined);
  },
  async chart_days_start_with_the_counting(){
    assert.deepEqual(chartDays(common).map(day=>[day.day,day.book]),[['2026-12-20',4],['2026-12-21',0],['2026-12-22',1]]);
    assert.deepEqual(chartDays({...common,since:'2026-12-01',from:'2026-12-31',to:'2027-01-01',days:[]}).map(day=>day.day),['2026-12-31','2027-01-01']);
    assert.deepEqual(chartDays({...common,since:'2026-12-23'}),[]);
  },
  async labels_follow_the_rules_of_the_library(){
    for(const [text,limit,value] of [[' FaceBook ',32,'facebook'],[' Post.1 ',64,'post.1'],['Rizdvo  2026',64,'rizdvo-2026'],['x_y',32,'x_y'],
      ['a'.repeat(32),32,'a'.repeat(32)],['a'.repeat(33),32,null],['a'.repeat(64),64,'a'.repeat(64)],['a'.repeat(65),64,null],
      ['різдво',64,null],['-x',32,null],['a/b',32,null],['',32,''],['   ',64,'']])assert.equal(labelValue(text,limit),value,text);
    assert.equal(postLink('https://obscurabooks.com/books/e1','facebook','rizdvo'),'https://obscurabooks.com/books/e1?utm_source=facebook&utm_campaign=rizdvo');
    assert.equal(postLink('https://obscurabooks.com/books/e1','x',''),'https://obscurabooks.com/books/e1?utm_source=x');
  },
  async a_post_link_is_made_only_for_a_published_story(){
    const copied=[];let refuse=false;
    Object.defineProperty(globalThis,'navigator',{configurable:true,value:{clipboard:{writeText:async text=>{if(refuse)throw new Error('ні');copied.push(text)}}}});
    const {one,mounted,type}=setup([]),form=one('library-post'),copy=one('library-post-copy');
    assert.equal(form.hidden,true);
    mounted.setPublished({url:'https://obscurabooks.com/books/e1'});
    assert.deepEqual([form.hidden,copy.disabled,one('library-post-source-hint').hidden],[false,true,true]);
    assert.deepEqual(one('library-post-networks').children.map(option=>option.value),['facebook','instagram','threads','telegram','x','reddit']);
    type('library-post-source',' Facebook ');type('library-post-campaign','Різдво');
    assert.deepEqual([copy.disabled,one('library-post-campaign-hint').hidden,one('library-post-campaign-hint').textContent],
      [true,false,'Латинські літери, цифри, крапка, дефіс і підкреслення']);
    type('library-post-campaign','Rizdvo 2026');
    assert.deepEqual([copy.disabled,one('library-post-campaign-hint').hidden],[false,true]);
    const link='https://obscurabooks.com/books/e1?utm_source=facebook&utm_campaign=rizdvo-2026';
    assert.equal(one('library-post-link').textContent,link);
    copy.click();await settle();
    assert.deepEqual(copied,[link]);
    assert.equal(one('library-post-status').textContent,'Посилання скопійовано.');
    refuse=true;copy.click();await settle();
    assert.equal(one('library-post-status').textContent,'Не вдалося скопіювати. Виділіть адресу й скопіюйте її вручну.');
    type('library-post-source','');
    assert.deepEqual([copy.disabled,one('library-post-link').textContent,one('library-post-status').textContent],[true,'','']);
    mounted.setPublished(null);
    assert.equal(form.hidden,true);
  },
};
await scenarios[process.argv[3]]();
