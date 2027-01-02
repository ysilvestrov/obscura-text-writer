// WAITLIST-001-S24: docs/site/visits.js counts opens by link label, keeps only the switch on the device and
// gives the Turnstile widget a label it accepts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const code = readFileSync(new URL('../../../docs/site/visits.js', import.meta.url), 'utf-8');
const KEY = 'obscura.site.visits';
const ENDPOINT = 'https://waitlist.example/visit';

function load() {
  const module = { exports: {} };
  vm.runInNewContext(code, { module, URL, URLSearchParams });
  return module.exports.setup;
}

// The Paid version page in English, opened at `url`.
function page(url, { referrer = '', stored = {}, storage = true, agent = 'Mozilla/5.0', webdriver = false, prerendering = false, observer = true, form = true, alt = '../paid.html', fetch } = {}) {
  const sent = [];
  const seen = { sent, kept: { ...stored }, attributes: {}, fields: [], listeners: {}, observers: [] };
  const win = {
    location: new URL(url),
    innerHeight: 800,
    navigator: { userAgent: agent, webdriver },
    fetch: fetch ?? ((to, init) => { sent.push([to, Object.fromEntries(init.body), init]); return Promise.resolve(); }),
    document: {
      referrer, prerendering,
      documentElement: { lang: 'en', getAttribute: (name) => (name === 'data-alt' ? alt : null) },
      querySelector: (selector) => (!form ? null : selector === 'form.waitlist-form' ? { appendChild: (field) => seen.fields.push(field) }
        : selector === '.cf-turnstile' ? { setAttribute: (name, value) => { seen.attributes[name] = value; } } : null),
      createElement: (tag) => ({ tag }),
      addEventListener: (name, handler) => { seen.listeners[name] = handler; },
    },
  };
  Object.defineProperty(win, 'localStorage', { get() {
    if (!storage) throw new Error('storage blocked');
    return {
      getItem: (key) => seen.kept[key] ?? null,
      setItem: (key, value) => { seen.kept[key] = value; },
      removeItem: (key) => { delete seen.kept[key]; },
    };
  } });
  if (observer) win.IntersectionObserver = class {
    constructor(handler, options) { Object.assign(this, { handler, options, live: true }); seen.observers.push(this); }
    observe() {}
    disconnect() { this.live = false; }
  };
  seen.win = win;
  return seen;
}

function run(url, options, step = 'paid') {
  const seen = page(url, options);
  load()(seen.win, ENDPOINT, step);
  seen.bodies = () => seen.sent.map(([, body]) => body);
  return seen;
}

const PAID = 'https://obscurawriter.com/en/paid.html';

test('S24: an open sends the step, language and label without credentials', () => {
  const seen = run(`${PAID}?utm_source=Reddit_Lounge`);
  assert.equal(seen.sent.length, 1);
  const [to, body, init] = seen.sent[0];
  assert.equal(to, ENDPOINT);
  assert.deepEqual(body, { step: 'paid', lang: 'en', source: 'reddit_lounge' });
  assert.deepEqual([init.method, init.mode, init.credentials, init.keepalive], ['POST', 'no-cors', 'omit', true]);
  assert.equal(seen.attributes['data-action'], 'reddit_lounge');
  assert.deepEqual(seen.kept, {});
  assert.deepEqual(seen.fields, []);
});

test('S24: the home page has no form and sends only its open', () => {
  const seen = run('https://obscurawriter.com/en/index.html', { form: false }, 'home');
  assert.deepEqual(seen.bodies(), [{ step: 'home', lang: 'en', source: '' }]);
  assert.equal(seen.observers.length, 0);
});

test('S24: a label Turnstile would refuse becomes other', () => {
  for (const raw of ['bad value!', 'допис', 'a'.repeat(33), 'a.b']) {
    const seen = run(`${PAID}?utm_source=${encodeURIComponent(raw)}`);
    assert.deepEqual(seen.bodies(), [{ step: 'paid', lang: 'en', source: 'other' }], raw);
    assert.equal(seen.attributes['data-action'], 'other', raw);
  }
});

test('S24: without a label the referrer tells another page of the site from everything else', () => {
  const cases = [
    ['', '', 'none'], ['https://www.reddit.com/', '', 'none'],
    ['https://obscurawriter.com/en/index.html', 'site', 'site'], ['https://obscurawriter.com/en/', 'site', 'site'],
    ['https://obscurawriter.com/paid.html', '', 'none'],
  ];
  for (const [referrer, source, action] of cases) {
    const seen = run(PAID, { referrer });
    assert.equal(seen.bodies()[0].source, source, referrer);
    assert.equal(seen.attributes['data-action'], action, referrer);
  }
});

test('S24: the redirect from the Ukrainian home page is not a visit from the site', () => {
  for (const referrer of ['https://obscurawriter.com/', 'https://obscurawriter.com/index.html']) {
    const seen = run('https://obscurawriter.com/en/index.html', { referrer, form: false, alt: '../index.html' }, 'home');
    assert.deepEqual(seen.bodies(), [{ step: 'home', lang: 'en', source: '' }], referrer);
  }
});

test('S24: visits=off is remembered, marks the widget and the form and sends nothing', () => {
  const first = run(`${PAID}?visits=off&utm_source=reddit`);
  assert.deepEqual(first.kept, { [KEY]: 'off' });
  const later = run(`${PAID}?utm_source=reddit`, { stored: first.kept });
  for (const seen of [first, later]) {
    assert.deepEqual(seen.sent, []);
    assert.equal(seen.observers.length, 0);
    assert.equal(seen.attributes['data-action'], 'off');
    assert.deepEqual(seen.fields, [{ tag: 'input', type: 'hidden', name: 'visits', value: 'off' }]);
  }
});

test('S24: visits=on forgets the switch and counts again', () => {
  const seen = run(`${PAID}?visits=on`, { stored: { [KEY]: 'off' } });
  assert.deepEqual(seen.kept, {});
  assert.equal(seen.sent.length, 1);
});

test('S24: with storage blocked opens count, and visits=off holds for that open', () => {
  assert.equal(run(PAID, { storage: false }).sent.length, 1);
  assert.equal(run(`${PAID}?visits=off`, { storage: false }).sent.length, 0);
});

test('S24: the return with a form result is not a new open', () => {
  for (const state of ['ok', 'invalid', 'captcha', 'error']) {
    const seen = run(`${PAID}?utm_source=reddit#waitlist-${state}`);
    assert.deepEqual(seen.sent, [], state);
    assert.equal(seen.attributes['data-action'], 'return', state);
  }
  assert.equal(run(`${PAID}#waitlist-form`).sent.length, 1);
});

test('S24: bots and automated browsers are not counted', () => {
  assert.deepEqual(run(PAID, { agent: 'Googlebot/2.1' }).sent, []);
  assert.deepEqual(run(PAID, { webdriver: true }).sent, []);
});

test('S24: a prerendered page counts only once it is shown', () => {
  const seen = run(PAID, { prerendering: true });
  assert.deepEqual(seen.sent, []);
  seen.listeners.prerenderingchange();
  assert.equal(seen.sent.length, 1);
});

function entry(visible, form, room = 800) {
  return [{ isIntersecting: visible > 0, intersectionRect: { height: visible }, boundingClientRect: { height: form }, rootBounds: { height: room } }];
}

test('S24: the form counts once, when half of it is visible', () => {
  const seen = run(`${PAID}?utm_source=reddit`);
  const [observer] = seen.observers;
  observer.handler(entry(0, 400));
  observer.handler(entry(195, 400));
  assert.equal(seen.sent.length, 1);
  observer.handler(entry(200, 400));
  assert.deepEqual(seen.bodies()[1], { step: 'form', lang: 'en', source: 'reddit' });
  assert.equal(observer.live, false);
});

// Half of the 250px window is 125px of the 600px form, ratio 0.2083: the last step before it is 0.20 (120px), and
// the browser reports nothing between the two.
test('S24: a form taller than the window counts at the last step before half of the window', () => {
  const seen = run(PAID);
  const [observer] = seen.observers;
  assert.equal(observer.options.threshold.length, 101);
  assert.deepEqual([observer.options.threshold[19], observer.options.threshold[20]], [0.19, 0.2]);
  observer.handler(entry(114, 600, 250));
  assert.equal(seen.sent.length, 1);
  observer.handler(entry(120, 600, 250));
  assert.deepEqual(seen.bodies()[1], { step: 'form', lang: 'en', source: '' });
});

test('S24: no IntersectionObserver means no form step; a failing fetch breaks nothing', () => {
  assert.equal(run(PAID, { observer: false }).sent.length, 1);
  run(PAID, { fetch: () => { throw new Error('blocked'); } });
  run(PAID, { fetch: () => Promise.reject(new Error('offline')) });
});

test('S24: on the page the script takes its endpoint and step from its own tag', () => {
  const seen = page(PAID);
  seen.win.document.currentScript = { getAttribute: (name) => ({ 'data-endpoint': ENDPOINT, 'data-step': 'paid' })[name] };
  vm.runInNewContext(code, { window: seen.win, document: seen.win.document, URL, URLSearchParams });
  assert.deepEqual(seen.sent.map(([to, body]) => [to, body.step]), [[ENDPOINT, 'paid']]);
});
