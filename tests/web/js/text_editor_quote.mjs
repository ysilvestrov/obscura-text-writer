import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {findQuote,quoteRuns}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/text-editor.js').href);
// Runs of text as the rich editor shows them (`gap` — a new block or a line break); the quote is prose source: marks, escapes and line breaks may differ.
const runs=[{text:'Перший абзац. '},{text:'Том'},{text:' був рудий.'},{text:'Другий  абзац.',gap:true}];
assert.deepEqual(findQuote(runs,'Том був рудий.'),{from:[1,0],to:[2,11]});
assert.deepEqual(findQuote(runs,'**Том** був _рудий_.'),{from:[1,0],to:[2,11]});
assert.deepEqual(findQuote(runs,'був рудий.\n\nДругий абзац'),{from:[2,1],to:[3,13]});
assert.deepEqual(findQuote(runs,'рудий.\n\n> Другий'),{from:[2,5],to:[3,6]});
assert.equal(findQuote(runs,'немає'),null);
assert.equal(findQuote(runs,' ** '),null);
// Words keep their borders.
assert.deepEqual(findQuote([{text:'Give them an apple. Later the man left.'}],'the man'),{from:[0,26],to:[0,33]});
// A hard break before formatted text: the break is not a sibling of the text node.
const p1={},node=(data,block)=>({nodeType:3,data,parentElement:{closest:()=>block}}),p2={};
const list=[node('перший рядок',p1),{nodeType:1,nodeName:'BR'},{nodeType:1,nodeName:'STRONG'},node('другий',p1),node(' далі',p1),node('абзац',p2)];
const dom={ownerDocument:{createTreeWalker:()=>({nextNode:()=>list.shift()||null})}};
const read=quoteRuns(dom);
assert.deepEqual(read.map(run=>run.gap),[false,true,false,true]);
assert.deepEqual(findQuote(read,'перший рядок\n**другий** далі'),{from:[0,0],to:[2,5]});
