import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {findQuote}=await import(pathToFileURL(process.argv[2]+'/src/storygen/web/static/text-editor.js').href);
// Runs of text as the rich editor shows them; the quote is prose source: marks, escapes and line breaks may differ.
const runs=['Перший абзац. ','Том',' був рудий.','Другий абзац.'];
assert.deepEqual(findQuote(runs,'Том був рудий.'),{from:[1,0],to:[2,11]});
assert.deepEqual(findQuote(runs,'**Том** був _рудий_.'),{from:[1,0],to:[2,11]});
assert.deepEqual(findQuote(runs,'був рудий.\n\nДругий'),{from:[2,1],to:[3,6]});
assert.equal(findQuote(runs,'немає'),null);
assert.equal(findQuote(runs,' ** '),null);
