import assert from 'node:assert/strict';
import {promptState,promptResetVisible} from '../../../src/storygen/web/static/settings-state.js';
// PROMPT-CONTRACT-S06: the field shows the built-in text when nothing is stored; the server keeps blank or identical text standard.
const builtIn='Напиши художню сцену.';
assert.equal(promptState(false,builtIn,builtIn),'standard');
assert.equal(promptState(false,builtIn,''),'standard');
assert.equal(promptState(false,builtIn,'  \n '),'standard');
assert.equal(promptState(false,builtIn,null),'standard');
assert.equal(promptState(false,builtIn,builtIn+' Без точного часу.'),'standard_edited');
// Exact comparison, as on the server: trailing whitespace is a different text.
assert.equal(promptState(false,builtIn,builtIn+' '),'standard_edited');
// Blank as Python's str.strip() sees it: U+FEFF is text there, U+001C and U+0085 are whitespace.
assert.equal(promptState(false,builtIn,'\ufeff'),'standard_edited');
assert.equal(promptState(false,builtIn,'\x1c\x85\u3000'),'standard');
assert.equal(promptState(true,'Власний.','\ufeff'),'custom');
assert.equal(promptState(true,'Власний.','Власний.'),'custom');
assert.equal(promptState(true,'Власний.','Інший.'),'custom');
assert.equal(promptState(true,'Власний.',''),'custom_cleared');
assert.equal(promptState(true,'Власний.','   '),'custom_cleared');
assert.equal(promptResetVisible('standard'),false);
assert.equal(promptResetVisible('standard_edited'),true);
assert.equal(promptResetVisible('custom'),true);
assert.equal(promptResetVisible('custom_cleared'),false);
console.log('Prompt state regressions passed');
