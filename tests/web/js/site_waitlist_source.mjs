// #408 (WAITLIST-001-S18): docs/site/waitlist.js writes utm_source into the hidden `source` field on submit
// and keeps nothing on the device.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const code = readFileSync(new URL('../../../docs/site/waitlist.js', import.meta.url), 'utf-8');

function load() {
  const module = { exports: {} };
  vm.runInNewContext(code, { module, URLSearchParams });
  return module.exports;
}

function page() {
  const field = { value: '' };
  const listeners = {};
  const form = {
    querySelector: (selector) => (selector === 'input[name="source"]' ? field : null),
    addEventListener: (name, handler) => { listeners[name] = handler; },
  };
  const doc = { querySelector: (selector) => (selector === 'form.waitlist-form' ? form : null) };
  return { doc, field, listeners };
}

test('S18: the label of the address goes into source on submit, not before', () => {
  const { setup } = load();
  const { doc, field, listeners } = page();
  const loc = { search: '?utm_source=store_app&utm_medium=app' };
  assert.equal(setup(doc, loc), true);
  assert.equal(field.value, '');
  assert.deepEqual(Object.keys(listeners), ['submit']);
  loc.search = '?utm_source=reddit';
  listeners.submit();
  assert.equal(field.value, 'reddit');
});

test('S18: without a label the field is empty; a long label is cut to 32 characters', () => {
  const { label } = load();
  assert.equal(label(''), '');
  assert.equal(label('?utm_medium=post'), '');
  assert.equal(label(undefined), '');
  assert.equal(label('?utm_source=' + 'a'.repeat(40)), 'a'.repeat(32));
});

test('S18: without the form or the field nothing is set up', () => {
  const { setup } = load();
  assert.equal(setup({ querySelector: () => null }, { search: '?utm_source=reddit' }), false);
  const form = { querySelector: () => null, addEventListener: () => assert.fail('no listener without the field') };
  assert.equal(setup({ querySelector: () => form }, { search: '' }), false);
});

// The page context has no localStorage, sessionStorage, fetch or XMLHttpRequest (touching them would throw), and
// document.cookie throws on read and on write.
test('S18: the script runs in a page without storage, cookies or network', () => {
  const field = { value: '' };
  let submit = null;
  const form = { querySelector: () => field, addEventListener: (name, handler) => { submit = handler; } };
  const document = { querySelector: (selector) => (selector === 'form.waitlist-form' ? form : null) };
  Object.defineProperty(document, 'cookie', { get() { throw new Error('cookie read'); }, set() { throw new Error('cookie write'); } });
  vm.runInNewContext(code, { document, location: { search: '?utm_source=fb' }, URLSearchParams });
  submit();
  assert.equal(field.value, 'fb');
});
