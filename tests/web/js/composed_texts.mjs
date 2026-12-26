// R24-MESSAGES-S03 (#723): the page translates the same composed messages as `web/localization.py`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
const {diagnostic,setLocale}=await import('../../../src/storygen/web/static/i18n.js');
const samples=JSON.parse(fs.readFileSync(new URL('./composed_texts.json',import.meta.url),'utf8'));
await setLocale('en');
assert.deepEqual(samples.map(([uk])=>diagnostic(uk)),samples.map(([,en])=>en));
const title='а; '.repeat(11)+'к',ten=Array.from({length:10},(_,i)=>i+1);
assert.equal(diagnostic(ten.map(n=>`Сцена ${n} «${title}» не має арки зі структури книги`).join('; ')),
  ten.map(n=>`Scene ${n} “${title}” has no arc from the book structure`).join('; '));
const moon='🌙'.repeat(199);
assert.equal(diagnostic(`Сцена 2 «${moon}» з частини «${moon}» стоїть після сцена 1 «${moon}» з частини «${moon}; x»: частини мають іти по черзі; Сцена 3 «Бал» не має арки зі структури книги`),
  `Scene 2 “${moon}” of part “${moon}” comes after scene 1 “${moon}” of part “${moon}; x”: parts must go in order; Scene 3 “Бал” has no arc from the book structure`);
const long='x; '.repeat(1950);
assert.equal(diagnostic('Оцінювання не підтверджене: '+long),'The evaluation is not confirmed: '+long);
await setLocale('uk');
assert.deepEqual(samples.map(([uk])=>diagnostic(uk)),samples.map(([uk])=>uk));
console.log('Composed messages passed');
