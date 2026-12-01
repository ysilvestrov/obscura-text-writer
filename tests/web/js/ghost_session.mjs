import assert from 'node:assert/strict';
const root=new URL('../../../src/storygen/web/static/',import.meta.url);
const s=await import(new URL('ghost-session.js',root));

const long='Довгий абзац '+'слово '.repeat(30);
const text=`${long.trim()}\n\n***\n\n${long.trim()}`;
const session=s.createSession({sceneId:'s1',draftId:'d1',format:'markdown',text});
assert.deepEqual(session.blocks.map(b=>b.state),['reading','separator','reading']);
assert.equal(session.blocks[1].source,'***');
assert.equal(s.canSave(session),false);

// Tab on an untouched block does nothing: the AI text is already visible.
assert.equal(s.peekStart(session),false);
assert.equal(session.peeks,0);
// An empty input before typing keeps reading; the first change switches to writing for good.
assert.equal(s.input(session,''),false);
assert.equal(session.blocks[0].state,'reading');
assert.equal(s.input(session,'Мій текст.'),true);
assert.equal(session.blocks[0].state,'writing');
assert.equal(s.input(session,''),true);
assert.equal(session.blocks[0].state,'writing','erasing everything does not bring the AI text back');

// Peek only from writing; editing is locked while peeking; counters grow only on writing -> peek.
assert.equal(s.peekStart(session),true);
assert.equal(s.input(session,'під час проблиску'),false);
assert.equal(s.go(session,1),false,'no navigation during a peek');
assert.equal(s.peekEnd(session,1234.4),true);
assert.equal(s.peekEnd(session,50),false);
assert.deepEqual([session.peeks,session.peekMs],[1,1234]);

s.input(session,'Мій текст.');
assert.equal(s.canSave(session),false,'every text block must be written or skipped');
assert.equal(s.go(session,1),true);
assert.equal(s.go(session,1),true);
assert.equal(session.index,2);
assert.equal(s.skip(session),true);
assert.equal(s.canSave(session),true);
assert.equal(s.skippedCount(session),1);
assert.equal(s.resultText(session),'Мій текст.\n\n***');
assert.equal(s.unskip(session),true);
assert.equal(session.blocks[2].state,'reading','an untouched skipped block returns to reading');
s.input(session,'Другий.');
assert.equal(s.resultText(session),'Мій текст.\n\n***\n\nДругий.');
// A separator can be removed explicitly and restored; text blocks have no such action and the skip counter ignores it.
assert.equal(s.removeSeparator(session),false,'the current block is text');
session.index=1;
assert.equal(s.skip(session),false,'a separator is removed, not skipped');
assert.equal(s.removeSeparator(session),true);
assert.equal(session.blocks[1].state,'removed');
assert.equal(s.removeSeparator(session),false);
assert.deepEqual([s.removedSeparators(session),s.skippedCount(session),s.canSave(session)],[1,0,true]);
assert.equal(s.resultText(session),'Мій текст.\n\nДругий.');
assert.equal(s.restoreSeparator(session),true);
assert.equal(s.restoreSeparator(session),false);
assert.equal(s.resultText(session),'Мій текст.\n\n***\n\nДругий.');
s.removeSeparator(session);
session.index=2;
s.blockPasted(session);
assert.deepEqual(s.clientStats(session),{peeks:1,peek_ms:1234,pastes_blocked:1,blocks_skipped:0});

// Format: a plain draft becomes Markdown once a written block was serialized as Markdown.
const plain=s.createSession({sceneId:'s1',draftId:'p1',format:'plain',text:['Один.','***','Два.'].join('\n\n')});
assert.equal(plain.blocks[0].format,'plain');
s.input(plain,'Один.');
s.go(plain,2);s.input(plain,'**Два**.','markdown');
assert.equal(s.resultFormat(plain),'markdown');
assert.equal(plain.blocks[2].format,'markdown');
s.skip(plain);
assert.equal(s.resultFormat(plain),'plain','a skipped Markdown block does not change the format');

// Removing a separator alone is work: cancel asks first and a reload warns.
const sepOnly=s.createSession({sceneId:'s1',draftId:'d3',format:'markdown',text});
assert.equal(s.hasWork(sepOnly),false);
sepOnly.index=1;s.removeSeparator(sepOnly);
assert.equal(s.hasWork(sepOnly),true);

// All blocks skipped is not a rewrite.
const empty=s.createSession({sceneId:'s1',draftId:'d2',format:'plain',text:'Один короткий абзац.'});
s.skip(empty);
assert.equal(s.canSave(empty),false);

// Storage: a peek is never persisted; broken or foreign data is ignored; a throwing storage is tolerated.
const memory=new Map();
const storage={getItem:k=>memory.get(k)??null,setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k),get length(){return memory.size},key:i=>[...memory.keys()][i]};
s.peekStart(session);
assert.equal(s.saveSession(storage,session),true);
const restored=s.loadSession(storage,'s1','d1');
assert.equal(restored.blocks[2].state,'writing');
assert.equal(restored.blocks[0].text,'Мій текст.');
assert.equal(restored.blocks[1].state,'removed','a removed separator survives a reload');
assert.equal(s.findSession(storage,'s1'),'d1');
assert.equal(s.loadSession(storage,'s1','other'),null);
memory.set(s.sessionKey('s1','bad'),'{');
assert.equal(s.loadSession(storage,'s1','bad'),null);
// Structurally broken sessions are ignored, not resumed.
const valid=JSON.parse(memory.get(s.sessionKey('s1','d1')));
for(const broken of [{...valid,index:99},{...valid,index:-1},{...valid,blocks:[]},{...valid,format:'html'},{...valid,peeks:-1},
  {...valid,blocks:[{...valid.blocks[0],state:'peek'}]},{...valid,blocks:[{...valid.blocks[0],text:5}]},{...valid,blocks:[{...valid.blocks[0],state:'removed'}],index:0},{...valid,blocks:[{kind:'separator',source:'***',text:'',touched:false,state:'reading'}],index:0}]){
  memory.set(s.sessionKey('s1','d1'),JSON.stringify(broken));
  assert.equal(s.loadSession(storage,'s1','d1'),null,JSON.stringify(broken).slice(0,80));
}
memory.set(s.sessionKey('s1','d1'),JSON.stringify(valid));
assert.ok(s.loadSession(storage,'s1','d1'));
const broken={getItem(){throw new Error('denied')},setItem(){throw new Error('denied')},removeItem(){throw new Error('denied')},get length(){throw new Error('denied')}};
assert.equal(s.saveSession(broken,session),false);
assert.equal(s.loadSession(broken,'s1','d1'),null);
assert.equal(s.findSession(broken,'s1'),null);
s.dropSession(broken,'s1','d1');
s.dropSession(storage,'s1','d1');
assert.equal(s.loadSession(storage,'s1','d1'),null);

// Stats line: every field, overlap as a percentage, null overlap as a dash.
const t=(key,args)=>key+':'+Object.values(args).join('|');
assert.equal(s.ghostStatsText({blocks:12,blocks_written:11,blocks_skipped:1,overlap_4gram:0.0612,peeks:7,peek_ms:41200,pastes_blocked:2},t),'ghost.stats:11|12|1|6 %|7|41|2');
assert.equal(s.ghostStatsText({blocks:1,blocks_written:1,blocks_skipped:0,overlap_4gram:null,peeks:0,peek_ms:0,pastes_blocked:0},t),'ghost.stats:1|1|0|—|0|0|0');
assert.equal(s.ghostStatsText(null,t),'');

// SCENE-OUTLINE-S03: a session over an outline has one block per paragraph; a prose session keeps the default merge.
{
  const text='Пункт один.\n\nПункт два.\n\nПункт три.';
  const outline=s.createSession({sceneId:'s',draftId:'o',format:'plain',text,minChars:0});
  assert.equal(outline.blocks.filter(b=>b.kind==='text').length,3);
  const prose=s.createSession({sceneId:'s',draftId:'p',format:'plain',text});
  assert.equal(prose.blocks.filter(b=>b.kind==='text').length,1);
}
