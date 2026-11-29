import assert from 'node:assert/strict';
import {expectedPromptContract} from '../../../src/storygen/web/static/settings-state.js';
const v2={stage:'memory',mode:'evidence_delta',schema_version:2},v3={...v2,schema_version:3},v4={...v2,schema_version:4};
// Mirrors configure_prompts: a custom memory/evidence_delta/2, /3 or /4 prompt keeps its stored contract until upgraded.
assert.equal(expectedPromptContract('memory','evidence_delta',v2,true,'Власний промпт'),'memory/evidence_delta/2');
assert.equal(expectedPromptContract('memory','evidence_delta',v3,true,'Змінений власний промпт'),'memory/evidence_delta/3');
// Clearing the text returns the standard prompt, which is v5.
assert.equal(expectedPromptContract('memory','evidence_delta',v2,true,'  '),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('memory','evidence_delta',v4,true,'Власний'),'memory/evidence_delta/4');
assert.equal(expectedPromptContract('memory','evidence_delta',v4,true,'Змінений власний'),'memory/evidence_delta/4');
assert.equal(expectedPromptContract('memory','evidence_delta',null,false,'Новий'),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('memory','evidence_delta',v2,false,'Новий'),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('edit','patches',null,false,''),'edit/patches/1');
assert.equal(expectedPromptContract('memory','evidence_delta',v4,true,'',false),'memory/evidence_delta/5');
// Opt-in upgrade moves a custom /2, /3 or /4 prompt to /5 (upgrade_memory_wire); the default keeps the old contract.
assert.equal(expectedPromptContract('memory','evidence_delta',v2,true,'текст',true),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('memory','evidence_delta',v3,true,'текст',true),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('memory','evidence_delta',v4,true,'текст',true),'memory/evidence_delta/5');
assert.equal(expectedPromptContract('memory','evidence_delta',v4,true,'текст',false),'memory/evidence_delta/4');
assert.equal(expectedPromptContract('memory','evidence_delta',v2,true,'текст',false),'memory/evidence_delta/2');
assert.equal(expectedPromptContract('memory','evidence_delta',v3,true,'текст'),'memory/evidence_delta/3');
console.log('Prompt contract label regressions passed');
