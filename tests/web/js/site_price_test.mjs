// #408 (WAITLIST-001-S15): docs/site/price-test.js shows one of two planned prices, picked per page load,
// and fills the hidden form fields; it keeps nothing on the device.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const code = readFileSync(new URL('../../../docs/site/price-test.js', import.meta.url), 'utf-8');

function load() {
  const module = { exports: {} };
  vm.runInNewContext(code, { module, URLSearchParams });
  return module.exports;
}

function page({ blocks = true } = {}) {
  const el = (hidden) => ({ hidden, value: '' });
  const nodes = blocks
    ? { '[data-price-none]': el(false), '[data-price-variant="low"]': el(true), '[data-price-variant="high"]': el(true),
        'input[name="variant"]': el(false), 'input[name="source"]': el(false) }
    : {};
  return { nodes, doc: { querySelector: (selector) => nodes[selector] ?? null } };
}

function fixedCrypto(...bytes) {
  const crypto = { calls: 0, getRandomValues(array) { array[0] = bytes[crypto.calls++ % bytes.length]; return array; } };
  return crypto;
}

const visible = (nodes) => Object.entries(nodes).filter(([key, node]) => key.startsWith('[') && !node.hidden).map(([key]) => key);

test('S15: one random byte shows one variant and fills its field', () => {
  const { setup } = load();
  for (const [byte, variant] of [[0, 'low'], [1, 'high'], [254, 'low'], [255, 'high']]) {
    const { nodes, doc } = page();
    assert.equal(setup(doc, { hash: '', search: '' }, fixedCrypto(byte)), variant);
    assert.deepEqual(visible(nodes), [`[data-price-variant="${variant}"]`]);
    assert.equal(nodes['input[name="variant"]'].value, variant);
  }
});

test('S15: the shown block and the field come from one draw', () => {
  const { setup } = load();
  const { nodes, doc } = page();
  const crypto = fixedCrypto(0, 1);
  setup(doc, { hash: '', search: '' }, crypto);
  assert.equal(crypto.calls, 1);
  assert.equal(nodes['input[name="variant"]'].value, 'low');
  assert.deepEqual(visible(nodes), ['[data-price-variant="low"]']);
});

test('S15: low and high are split evenly', () => {
  const { setup } = load();
  let low = 0;
  const runs = 20000;
  for (let i = 0; i < runs; i++) if (setup(page().doc, { hash: '', search: '' }, globalThis.crypto) === 'low') low++;
  assert.ok(Math.abs(low / runs - 0.5) <= 0.015, `low share ${low / runs}`);
});

test('S15: after a sign-up no price is shown', () => {
  const { setup } = load();
  const { nodes, doc } = page();
  const crypto = fixedCrypto(0);
  assert.equal(setup(doc, { hash: '#waitlist-ok', search: '?utm_source=reddit' }, crypto), null);
  assert.deepEqual(visible(nodes), []);
  assert.equal(crypto.calls, 0);
  assert.equal(nodes['input[name="variant"]'].value, '');
  assert.equal(nodes['input[name="source"]'].value, '');
});

test('S15: a failed sign-up draws again', () => {
  const { setup } = load();
  for (const hash of ['#waitlist-captcha', '#waitlist-invalid', '#waitlist-error']) {
    const { nodes, doc } = page();
    assert.equal(setup(doc, { hash, search: '?utm_source=reddit' }, fixedCrypto(1)), 'high');
    assert.equal(nodes['input[name="variant"]'].value, 'high');
    assert.equal(nodes['input[name="source"]'].value, 'reddit');
  }
});

test('S15: utm_source goes to the source field', () => {
  const { setup } = load();
  const a = page();
  setup(a.doc, { hash: '', search: '?utm_source=reddit&x=1' }, fixedCrypto(0));
  assert.equal(a.nodes['input[name="source"]'].value, 'reddit');
  const b = page();
  setup(b.doc, { hash: '', search: '' }, fixedCrypto(0));
  assert.equal(b.nodes['input[name="source"]'].value, '');
});

test('S15: a long utm_source is cut to 32 characters', () => {
  const { setup } = load();
  const a = page();
  setup(a.doc, { hash: '', search: `?utm_source=${'a'.repeat(40)}` }, fixedCrypto(0));
  assert.equal(a.nodes['input[name="source"]'].value, 'a'.repeat(32));
  const b = page();
  setup(b.doc, { hash: '', search: '?utm_source=%3Cb%3E%26' }, fixedCrypto(0));
  assert.equal(b.nodes['input[name="source"]'].value, '<b>&');
});

test('S15: without crypto nothing is shown and the fields stay empty', () => {
  const { setup } = load();
  for (const crypto of [undefined, {}]) {
    const { nodes, doc } = page();
    assert.equal(setup(doc, { hash: '', search: '?utm_source=reddit' }, crypto), null);
    assert.deepEqual(visible(nodes), ['[data-price-none]']);
    assert.equal(nodes['input[name="variant"]'].value, '');
  }
});

test('S15: a page without the price block is left alone', () => {
  const { setup } = load();
  assert.equal(setup(page({ blocks: false }).doc, { hash: '', search: '' }, fixedCrypto(0)), null);
});

test('S15: the script keeps nothing on the device', () => {
  // The browser branch: no `module`; cookies, storage and network throw when touched.
  const { nodes, doc } = page();
  const touch = (what) => () => { throw new Error(`price-test.js touched ${what}`); };
  Object.defineProperty(doc, 'cookie', { get: touch('document.cookie'), set: touch('document.cookie') });
  const window = { crypto: fixedCrypto(1) };
  for (const name of ['localStorage', 'sessionStorage', 'fetch', 'XMLHttpRequest', 'navigator']) {
    Object.defineProperty(window, name, { get: touch(`window.${name}`) });
  }
  vm.runInNewContext(code, { document: doc, location: { hash: '', search: '?utm_source=fb' }, window, URLSearchParams });
  assert.deepEqual(visible(nodes), ['[data-price-variant="high"]']);
  assert.equal(nodes['input[name="source"]'].value, 'fb');
});
