import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.argv[2];
const {progressText}=await import(pathToFileURL(root+'/src/storygen/web/static/run-progress.js'));

const book={id:'r',state:'running',request:{mode:'audit',audit_scope:'story'}};
const scenes=[{id:'s5',title:'Назва',position:4}];
const base={calls:{done:5,planned:23},spent_usd:'0.0200',spent_known:true,bound_usd:'2.1000',
  scene:{id:'s5',index:5,total:16},step:{link:'brief'},stopped:null};
let view=progressText(book,base,scenes);
assert.equal(view.title,'Валідація книги: перевірено сцен 5 з 16 · «Назва»');
assert.equal(view.step,'завдання ↔ план');
assert.equal(view.counts,'Викликів: 5 / 23 · Витрачено: $0.02 з $2.10 (верхня межа)');
assert.ok(Math.abs(view.fraction-5/23)<1e-9);
assert.equal(progressText(book,{...base,scene:{id:'s5',index:17,total:16}},scenes).title,'Валідація книги: перевірено сцен 17 · «Назва»');
assert.equal(progressText(book,{...base,scene:{id:'s5',index:5,total:null}},scenes).title,'Валідація книги: перевірено сцен 5 · «Назва»');
assert.equal(progressText(book,{...base,scene:{id:null,index:0,total:16},step:null},scenes).title,'Валідація книги');
assert.equal(progressText(book,{...base,scene:{id:'gone',index:2,total:16}},scenes).title,'Валідація книги: перевірено сцен 2 з 16 · «—»');
assert.equal(progressText(book,{...base,bound_usd:null},scenes).counts,'Викликів: 5 / 23 · Витрачено: $0.02');
assert.equal(progressText(book,{...base,spent_known:false},scenes).counts,'Викликів: 5 / 23 · Витрачено: $— з $2.10 (верхня межа)');
assert.equal(progressText(book,{...base,spent_usd:'0.0000',spent_known:false,bound_usd:null},scenes).counts,'Викликів: 5 / 23');  // Р5: local, no price
assert.equal(progressText(book,{...base,calls:{done:0,planned:23},spent_usd:'0.0000',spent_known:true,bound_usd:null},scenes).counts,'Викликів: 0 / 23');  // no «$0.0000» before the first call
assert.equal(progressText(book,{...base,spent_usd:'0.0100',spent_known:false,bound_usd:null},scenes).counts,'Викликів: 5 / 23 · Витрачено: $—');
assert.equal(progressText(book,{...base,calls:{done:0,planned:23},spent_usd:'0.0000'},scenes).counts,'Викликів: 0 / 23 · Витрачено: $0.0000 з $2.10 (верхня межа)');
const open=progressText(book,{...base,calls:{done:5,planned:null}},scenes);
assert.equal(open.fraction,null);assert.match(open.counts,/^Викликів: 5 · /);
assert.equal(progressText(book,{...base,calls:{done:30,planned:23}},scenes).fraction,1);
const sceneCheck={...book,request:{mode:'audit',audit_scope:'scene',scene_id:'s5'}};
assert.equal(progressText(sceneCheck,{...base,scene:{id:'s5',index:1,total:1},step:{link:'memory'}},scenes).step,"пам'ять ↔ проза");
assert.equal(progressText(sceneCheck,{...base,scene:{id:'s5',index:1,total:1}},scenes).title,'Перевірка сцени «Назва»');
const gen={id:'g',state:'running',request:{mode:'remaining'}};
view=progressText(gen,{...base,bound_usd:null,scene:{id:'s5',index:3,total:10},step:{stage:'draft'}},scenes);
assert.equal(view.title,'Сцена 3 з 10, етап: чернетка');assert.equal(view.step,'');
// Every task stage of the server has a label; an unknown id keeps its raw name.
for(const [stage,label] of [['prepare','підготовка структури'],['rewrite','переписування за коментарями'],['classify','класифікація змін'],
  ['publication_suggest','пропозиція картки публікації'],['timeline_summary','підсумок хронології'],['place_setting','Обстановка місць']])
  assert.equal(progressText(gen,{...base,scene:null,step:{stage}},scenes).title,`Етап: ${label}`);
for(const [mode,label] of [['memory_facts','Доповнити пам’ять'],['fact_check','Перевірити факти']])assert.equal(progressText({request:{mode}},{...base,scene:null,step:null},scenes).title,label);
// A run without tasks is named before its first call too, never «Етап: ».
for(const [mode,label] of [['character_extract','пошук персонажів і місць'],['memory_entities','розмітка сутностей пам’яті'],['literary','літературне редагування']])
  for(const step of [null,{stage:mode}])assert.equal(progressText({request:{mode}},{...base,scene:null,step},scenes).title,`Етап: ${label}`);
assert.equal(progressText(gen,{...base,scene:null,step:{stage:'mystery'}},scenes).title,'Етап: mystery');
assert.equal(progressText(gen,null,scenes),null);
// A progress without spent_usd or calls gives no «$NaN» and no NaN fraction.
const bare=progressText(book,{scene:{id:'s5',index:1,total:2},step:null,bound_usd:'1.0000'},scenes);
assert.ok(!bare.counts.includes('NaN'),bare.counts);assert.equal(bare.fraction,null);
assert.ok(!progressText(book,{...base,spent_usd:undefined},scenes).counts.includes('NaN'));
assert.ok(!progressText(book,{...base,spent_usd:'x',bound_usd:null},scenes).counts.includes('NaN'));
assert.equal(progressText(book,{...base,calls:{done:undefined,planned:4}},scenes).fraction,null);

// A planned count that is not a number reads as an open plan: no « / » and no fraction.
const odd=progressText(book,{...base,calls:{done:2,planned:'x'}},scenes);
assert.ok(odd.counts.startsWith('Викликів: 2')&&!odd.counts.includes(' / '),odd.counts);
assert.equal(odd.fraction,null);

// The bound rounds up, the spent amount rounds as before.
assert.equal(progressText(book,{...base,spent_usd:'0.0149',bound_usd:'0.0149'},scenes).counts,'Викликів: 5 / 23 · Витрачено: $0.01 з $0.02 (верхня межа)');

// N is an upper bound with the automatic retries (RUN-AUTO-RETRY): a completed run below it shows a full bar and the counts
// as they are; a failed one, and a completed one with an open plan, keep their own fraction.
{
  const stage={id:'r1',state:'completed',request:{mode:'stage',stage:'memory',scene_id:'s5'}};
  const once={...base,calls:{done:1,planned:2},spent_usd:'0.0000',spent_known:true,bound_usd:null,scene:{id:'s5',index:1,total:1},step:{stage:'memory'}};
  assert.deepEqual([progressText(stage,once,scenes).fraction,progressText(stage,once,scenes).counts],[1,'Викликів: 1 / 2']);
  assert.equal(progressText({...stage,state:'failed'},once,scenes).fraction,0.5);
  assert.equal(progressText({...stage,state:'running'},once,scenes).fraction,0.5);
  assert.equal(progressText(stage,{...once,calls:{done:1,planned:null}},scenes).fraction,null);
  assert.equal(progressText(stage,{...once,calls:{done:0,planned:0}},scenes).fraction,null);
}

// A run stopped for the author's decision names the link it waits for; with everything decided it can be finished.
{
  const stopped={...sceneCheck,state:'needs_review'};
  const wait={...base,calls:{done:1,planned:1},scene:{id:'s5',index:1,total:1},step:{link:'brief'},awaiting:{scene_id:'s5',link:'brief',status:'discrepancy'},finishable:false};
  assert.equal(progressText(stopped,wait,scenes).step,'Чекає вашого рішення: завдання ↔ план');
  assert.equal(progressText(stopped,wait,scenes).fraction,1);
  assert.equal(progressText(stopped,{...wait,awaiting:null,finishable:true},scenes).step,'Усе вирішено: перевірку можна завершити');
  assert.equal(progressText(stopped,{...wait,awaiting:null},scenes).step,'завдання ↔ план');
  assert.equal(progressText(stopped,{...wait,awaiting:{scene_id:'s5',link:'memory',status:'unavailable'}},scenes).step,"Чекає вашої дії: пам'ять ↔ проза");
}
