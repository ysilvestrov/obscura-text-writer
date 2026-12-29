// REWRITE-SITE: the page's own logic, run from a built directory (argv[2]); vectors come from argv[3].
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const at=name=>import(pathToFileURL(`${process.argv[2]}/${name}`).href);
const {prepare,createRewrite,resultText,saveRewrite,loadRewrite,dropRewrite,storageWorks}=await at('prepare.js');
const {overlap4gram}=await at('overlap.js');
const session=await at('ghost-session.js');

const s='Ми півроку будували продукт, який нікому не був потрібен, і лише тоді запитали людей. ';
const lengths=text=>createRewrite(text).blocks.map(block=>Array.from(block.source).length);
const write=(rewrite,texts)=>texts.forEach((text,i)=>{rewrite.index=i;if(text===null)session.skip(rewrite);else session.input(rewrite,text);});
const memory=()=>{const map=new Map();return {map,setItem:(k,v)=>void map.set(k,v),getItem:k=>map.get(k)??null,removeItem:k=>void map.delete(k),key:i=>[...map.keys()][i]??null,get length(){return map.size;}};};

// Splitting: the shapes of probe 1 of the design.
const post=Array.from({length:14},(_,i)=>i%2?'Коротко.':s.trim()).join('\n');
const chat='Ось план:\n'+Array.from({length:9},(_,i)=>`- **Крок ${i+1}.** ${s.trim()}`).join('\n')+'\n\n'+s.repeat(2).trim();
const long=s.repeat(18).trim();
const letter=['Вітаю!',s.repeat(3).trim(),s.repeat(2).trim(),'З повагою, Олена'].join('\n\n');
const flat='слово '.repeat(200).trim();
assert.deepEqual(lengths(post),[180,189,293]);
assert.deepEqual(lengths(chat),[209,199,199,299,171]);
assert.deepEqual(lengths(long),[171,171,171,171,171,171,171,171,171]);
assert.deepEqual(lengths(letter),[265,189]);
assert.deepEqual(lengths(flat),[1199]);

// Joining: blocks repeated word for word give the text back.
for(const text of [post,chat,long,letter,flat]){
  const rewrite=createRewrite(text);write(rewrite,rewrite.blocks.map(block=>block.source));
  assert.equal(resultText(rewrite),text);
}
assert.deepEqual(createRewrite(post).joins,['\n\n','\n','\n']);
assert.deepEqual(createRewrite(chat).joins,['\n\n','\n','\n','\n','\n\n']);
assert.deepEqual(createRewrite(long).joins,['\n\n',' ',' ',' ',' ',' ',' ',' ',' ']);

// Windows line ends and blank lines with spaces.
assert.equal(createRewrite('Один.\r\n \r\nДва.').input,'Один.\n \nДва.');
assert.equal(createRewrite('Один.\r\n \r\nДва.').blocks[0].source,'Один.\n\nДва.');

// A skipped block passes on the strongest join around it: the blank line before the last block of `chat`.
const skipped=createRewrite(chat);write(skipped,['а','б','в',null,'ґ']);
assert.equal(resultText(skipped),'а\nб\nв\n\nґ');
const inside=createRewrite(chat);write(inside,['а',null,'в','г','ґ']);
assert.equal(resultText(inside),'а\nв\nг\n\nґ');
// The first written block has nothing before it.
const headless=createRewrite(post);write(headless,[null,'б','в']);
assert.equal(resultText(headless),'б\nв');

// A separator and a heading inside a long paragraph without blank lines stay hard borders.
const marked=[s.repeat(2).trim(),'---','## Далі',s.repeat(3).trim()].join('\n');
const split=createRewrite(marked);
assert.deepEqual(split.blocks.map(block=>block.kind),['text','separator','text']);
assert.equal(split.blocks[2].source,'## Далі\n'+s.repeat(3).trim());
assert.deepEqual(split.joins,['\n\n','\n','\n']);
write(split,['а']);split.index=2;session.input(split,'б');
assert.equal(resultText(split),'а\n---\nб');
split.index=1;session.removeSeparator(split);
assert.equal(resultText(split),'а\nб');

// A short line before a heading or a separator joins the part before it with its own line break.
for(const border of ['## Далі','---']){
  const tail=createRewrite(`${'а'.repeat(200)}\nкоротко\n${border}\n${'б'.repeat(200)}`);
  assert.equal(tail.blocks[0].source,`${'а'.repeat(200)}\nкоротко`);
}

assert.deepEqual(prepare(' \n\n '),{text:'',pieces:[],joins:[]});
assert.equal(createRewrite('***\n\n---').blocks.some(block=>block.kind==='text'),false);

// Storage.
assert.equal(storageWorks(null),false);
assert.equal(storageWorks({setItem(){throw new Error('quota');}}),false);
const storage=memory();
assert.equal(storageWorks(storage),true);
assert.equal(storage.map.size,0);
const saved=createRewrite(post);write(saved,['а']);
assert.equal(saveRewrite(storage,saved),true);
assert.deepEqual(loadRewrite(storage),saved);
const key=[...storage.map.keys()][0],raw=JSON.parse(storage.map.get(key));
for(const broken of [{joins:['\n\n']},{joins:['\n\n','\n','-']},{joins:null},{input:7},{done:'yes'},{done:true},{blocks:[]}]){
  storage.map.set(key,JSON.stringify({...raw,...broken}));
  assert.equal(loadRewrite(storage),null,JSON.stringify(broken));
}
storage.map.set(key,'{');
assert.equal(loadRewrite(storage),null);
saveRewrite(storage,saved);dropRewrite(storage);
assert.equal(storage.map.size,0);
assert.equal(loadRewrite(null),null);

for(const vector of JSON.parse(readFileSync(process.argv[3],'utf8')))
  assert.equal(overlap4gram(vector.author,vector.draft),vector.overlap,vector.name);
