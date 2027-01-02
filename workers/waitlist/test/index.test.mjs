// WAITLIST-001: the waitlist Worker against a fake D1 and a fake Turnstile check.
// Every test name starts with its scenario id; tests/test_waitlist_worker.py checks them by that prefix.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker, { handle, purge, retentionCutoff, verifyTurnstile, REFUSAL } from '../src/index.js';

const SITE = 'https://obscurawriter.com';

// A D1 stand-in that keeps rows and honours the waitlist INSERT's ON CONFLICT(email) DO NOTHING.
// `calls` and `counts` are about the list and its sign-up counter; sent forms and site opens have their own maps.
function fakeDb({ fail = false, failCount = false, failSubmit = false, rows = [] } = {}) {
  const add = (map, values) => {
    map.set(values.join('|'), (map.get(values.join('|')) ?? 0) + 1);
    return { meta: { changes: 1 } };
  };
  const db = {
    calls: [],
    counts: new Map(),
    submits: new Map(),
    visits: new Map(),
    rows: new Map(rows.map((row) => [row.email, { ...row }])),
    prepare(sql) {
      return {
        bind(...values) {
          return {
            async run() {
              if (sql.startsWith('INSERT INTO submit_counts')) {
                if (fail || failSubmit) throw new Error('submit counter down');
                return add(db.submits, values);
              }
              if (sql.startsWith('INSERT INTO visit_counts')) {
                if (fail) throw new Error('D1 down');
                return add(db.visits, values);
              }
              db.calls.push([sql, values]);
              if (fail) throw new Error('D1 down');
              if (sql.startsWith('INSERT INTO signup_counts')) {
                if (failCount) throw new Error('counter down');
                const key = values.join('|');
                db.counts.set(key, (db.counts.get(key) ?? 0) + 1);
                return { meta: { changes: 1 } };
              }
              if (!sql.startsWith('INSERT INTO waitlist')) return { meta: { changes: 1 } };
              const [email, lang, privacy_edition, created_at, variant] = values;
              if (db.rows.has(email)) return { meta: { changes: 0 } };
              db.rows.set(email, { email, lang, privacy_edition, created_at, variant });
              return { meta: { changes: 1 } };
            },
          };
        },
      };
    },
  };
  return db;
}

function env(db = fakeDb()) {
  return {
    ALLOWED_ORIGINS: 'https://obscurawriter.com, http://localhost:8000', PRIVACY_EDITIONS: '2026-11-15, 2027-01-02', DB: db,
    SOURCES: 'fb,fb_group,reddit,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube,store_app,store_trial',
  };
}

function deps({ verify, logs = [] } = {}) {
  const calls = [];
  return {
    calls,
    verify: async (token, ip) => {
      calls.push([token, ip]);
      return verify ? verify(token, ip) : { success: true, hostname: 'obscurawriter.com' };
    },
    now: () => new Date('2026-11-16T10:20:30.456Z'),
    log: (entry) => logs.push(entry),
  };
}

function form(fields, { origin = SITE, type = 'application/x-www-form-urlencoded', body, method = 'POST', path = '/', headers = {} } = {}) {
  const all = { ...headers };
  if (origin !== null) all.Origin = origin; // null = no Origin header (undefined would take the default)
  if (type) all['Content-Type'] = type;
  return new Request(`https://waitlist.obscurawriter.com${path}`, {
    method,
    headers: all,
    body: method === 'GET' ? undefined : body ?? new URLSearchParams(fields).toString(),
  });
}

// A chunked body: a stream has no Content-Length, so only the byte count of what was read can refuse it.
function streamed(text) {
  const bytes = new TextEncoder().encode(text);
  const body = new ReadableStream({
    start(controller) {
      for (let at = 0; at < bytes.length; at += 1000) controller.enqueue(bytes.slice(at, at + 1000));
      controller.close();
    },
  });
  const request = new Request('https://waitlist.obscurawriter.com/', {
    method: 'POST', body, duplex: 'half',
    headers: { Origin: SITE, 'Content-Type': 'application/x-www-form-urlencoded' },
  });
  assert.equal(request.headers.get('Content-Length'), null);
  return request;
}

const GOOD = { email: 'ann@example.com', consent: 'yes', lang: 'en', 'cf-turnstile-response': 't' };

test('S01: new address is recorded and redirects to the page language', async () => {
  const db = fakeDb();
  const res = await handle(form(GOOD), env(db), deps());
  assert.equal(res.status, 303);
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.equal(db.calls.length, 2); // the row, then its counter (#408)
  assert.deepEqual(db.calls[0][1], ['ann@example.com', 'en', '2026-11-15', '2026-11-16T10:20:30Z', null]);
  assert.match(db.calls[0][0], /^INSERT INTO waitlist \(email, lang, privacy_edition, created_at, variant\) VALUES \(\?, \?, \?, \?, \?\) ON CONFLICT\(email\) DO NOTHING$/);
});

test('S01: unknown lang falls back to uk', async () => {
  const db = fakeDb();
  const res = await handle(form({ ...GOOD, lang: 'de' }), env(db), deps());
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/paid.html#waitlist-ok');
  assert.equal(db.calls[0][1][1], 'uk');
});

test('S01: localhost origin redirects back to localhost', async () => {
  const db = fakeDb();
  const d = deps({ verify: () => ({ success: true, hostname: 'localhost' }) });
  const res = await handle(form({ ...GOOD, lang: 'uk' }, { origin: 'http://localhost:8000' }), env(db), d);
  assert.equal(res.headers.get('Location'), 'http://localhost:8000/paid.html#waitlist-ok');
  assert.equal(db.calls.length, 2); // the row, then its counter (#408)
});

test('S01: the client address goes to Turnstile but not to D1', async () => {
  const db = fakeDb();
  const d = deps();
  await handle(form(GOOD, { headers: { 'CF-Connecting-IP': '203.0.113.7' } }), env(db), d);
  assert.deepEqual(d.calls, [['t', '203.0.113.7']]);
  assert.ok(!JSON.stringify(db.calls).includes('203.0.113.7'));
});

test('S02: same address in another case gives the same ok and leaves the row unchanged', async () => {
  const before = { email: 'ann@example.com', lang: 'uk', privacy_edition: '2026-11-01', created_at: '2026-11-02T08:00:00Z' };
  const db = fakeDb({ rows: [before] });
  const res = await handle(form({ ...GOOD, email: '  Ann@Example.COM ' }), env(db), deps());
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.equal(db.calls[0][1][0], 'ann@example.com');
  assert.equal(db.rows.size, 1);
  assert.deepEqual(db.rows.get('ann@example.com'), before);
});

test('S02: a new address after an existing one adds exactly one row', async () => {
  const db = fakeDb();
  const first = await handle(form(GOOD), env(db), deps());
  const again = await handle(form({ ...GOOD, email: 'ANN@example.com', lang: 'uk' }), env(db), deps());
  assert.equal(first.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.equal(again.headers.get('Location'), 'https://obscurawriter.com/paid.html#waitlist-ok');
  assert.equal(db.rows.size, 1);
  assert.equal(db.rows.get('ann@example.com').lang, 'en');
});

test('S03: invalid email or missing consent gives invalid without verify or D1', async () => {
  const cases = [
    { email: '' }, { email: 'no-at' }, { email: 'a@b' }, { email: 'a@@b.c' }, { email: 'a b@c.d' },
    { email: 'тест@приклад.укр' }, { email: 'a\tb@c.d' }, { email: 'a@b..c' }, { email: '@b.c' },
    { email: 'a'.repeat(243) + '@example.com' },
    { consent: undefined }, { consent: 'on' },
  ];
  for (const change of cases) {
    const fields = { ...GOOD, ...change };
    for (const key of Object.keys(fields)) if (fields[key] === undefined) delete fields[key];
    const db = fakeDb();
    const d = deps();
    const res = await handle(form(fields), env(db), d);
    assert.equal(res.status, 303, JSON.stringify(change));
    assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-invalid', JSON.stringify(change));
    assert.equal(d.calls.length, 0, JSON.stringify(change));
    assert.equal(db.calls.length, 0, JSON.stringify(change));
    assert.deepEqual([...db.submits], [['invalid|none|en', 1]], JSON.stringify(change));
  }
});

test('S04: turnstile failure, wrong hostname or empty token gives captcha without a row', async () => {
  const cases = [
    [GOOD, () => ({ success: false, 'error-codes': ['timeout-or-duplicate'] })],
    [GOOD, () => ({ success: true, hostname: 'evil.example' })],
    [GOOD, () => ({ success: true })],
    [{ ...GOOD, 'cf-turnstile-response': '' }, undefined],
  ];
  for (const [fields, verify] of cases) {
    const db = fakeDb();
    const res = await handle(form(fields), env(db), deps({ verify }));
    assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-captcha');
    assert.equal(db.calls.length, 0);
    assert.deepEqual([...db.submits], [['captcha|none|en', 1]]);
  }
});

test('S05: refusals are plain text without redirect', async () => {
  const big = new URLSearchParams({ ...GOOD, pad: 'x'.repeat(5000) }).toString();
  const cases = [
    [405, form(GOOD, { method: 'GET' })],
    [405, form(GOOD, { method: 'PUT' })],
    [405, form(GOOD, { path: '/other' })],
    [405, form(GOOD, { path: '/visit/' })],
    [403, form(GOOD, { origin: null })],
    [403, form(GOOD, { origin: 'null' })],
    [403, form(GOOD, { origin: 'https://www.obscurawriter.com' })],
    [403, form(GOOD, { origin: 'https://obscurawriter.com.evil.example' })],
    [415, form(GOOD, { type: 'application/json' })],
    [415, form(GOOD, { type: '' })],
    [413, form(GOOD, { headers: { 'Content-Length': '5000' } })],
    [413, form(GOOD, { body: big })],
    [413, streamed(big)],
  ];
  for (const [status, request] of cases) {
    const db = fakeDb();
    const d = deps();
    const res = await handle(request, env(db), d);
    assert.equal(res.status, status);
    assert.equal(res.headers.get('Location'), null);
    assert.equal(res.headers.get('Content-Type'), 'text/plain; charset=utf-8');
    assert.equal(await res.text(), REFUSAL);
    assert.equal(d.calls.length, 0);
    assert.equal(db.calls.length, 0);
    assert.equal(db.submits.size, 0);
  }
});

test('S05: the refusal text names privacy@ in both languages', () => {
  assert.match(REFUSAL, /Запит відхилено/);
  assert.match(REFUSAL, /Request refused/);
  assert.equal(REFUSAL.match(/privacy@obscurawriter\.com/g).length, 2);
});

test('S06: D1 or network failure gives error and logs no address', async () => {
  const runs = [
    [fakeDb({ fail: true }), undefined, { state: 'error', error: 'Error', submit: 'Error' }],
    [fakeDb(), () => { throw new TypeError('fetch failed'); }, { state: 'error', error: 'TypeError' }],
  ];
  for (const [db, verify, entry] of runs) {
    const logs = [];
    const res = await handle(form(GOOD), env(db), deps({ verify, logs }));
    assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-error');
    assert.deepEqual(logs, [entry]);
    const text = JSON.stringify(logs);
    assert.ok(!text.includes('ann@example.com'));
    assert.ok(!text.includes('"t"'));
  }
});

test('S06: every outcome is logged without the address', async () => {
  const logs = [];
  await handle(form(GOOD), env(), deps({ logs }));
  await handle(form({ ...GOOD, email: 'bad' }), env(), deps({ logs }));
  await handle(form(GOOD, { origin: 'null' }), env(), deps({ logs }));
  await handle(form(GOOD), env(), deps({ logs, verify: () => ({ success: false }) }));
  assert.deepEqual(logs, [{ state: 'ok' }, { state: 'invalid' }, { refused: 403 }, { state: 'captcha' }]);
});

test('S09: purge deletes rows older than the retention period', async () => {
  const calls = [];
  const db = { prepare: (sql) => ({ bind: (...values) => ({ run: async () => { calls.push([sql, values]); return { meta: { changes: 3 } }; } }) }) };
  const logs = [];
  assert.equal(retentionCutoff(new Date('2028-11-16T03:17:00.900Z'), '24'), '2026-11-16T03:17:00Z');
  assert.equal(await purge({ DB: db, RETENTION_MONTHS: '24' }, new Date('2028-11-16T03:17:00Z'), (e) => logs.push(e)), 3);
  assert.deepEqual(calls, [['DELETE FROM waitlist WHERE created_at < ?', ['2026-11-16T03:17:00Z']]]);
  assert.deepEqual(logs, [{ purged: 3 }]);
});

test('S09: a missing day clamps to the end of the target month, never deleting early', () => {
  assert.equal(retentionCutoff(new Date('2028-02-29T03:17:00Z'), '24'), '2026-02-28T03:17:00Z');
  assert.equal(retentionCutoff(new Date('2027-03-31T03:17:00Z'), '1'), '2027-02-28T03:17:00Z');
  assert.equal(retentionCutoff(new Date('2028-03-31T03:17:00Z'), '1'), '2028-02-29T03:17:00Z');
  assert.equal(retentionCutoff(new Date('2027-01-31T00:00:00Z'), '3'), '2026-10-31T00:00:00Z');
  assert.equal(retentionCutoff(new Date('2027-01-15T00:00:00Z'), '13'), '2025-12-15T00:00:00Z');
});

// The real Turnstile check, with fetch stubbed: what is sent to siteverify and how its answers are read.
async function withFetch(answer, run) {
  const original = globalThis.fetch;
  const sent = [];
  globalThis.fetch = async (url, init) => {
    sent.push({ url, method: init.method, body: Object.fromEntries(init.body.entries()) });
    if (answer instanceof Error) throw answer;
    return answer;
  };
  try {
    return await run(sent);
  } finally {
    globalThis.fetch = original;
  }
}

test('S04: verifyTurnstile posts secret, token and client address to siteverify', async () => {
  await withFetch(Response.json({ success: true, hostname: 'obscurawriter.com' }), async (sent) => {
    assert.deepEqual(await verifyTurnstile('tok', '203.0.113.7', { TURNSTILE_SECRET: 's3' }), { success: true, hostname: 'obscurawriter.com' });
    assert.deepEqual(sent, [{
      url: 'https://challenges.cloudflare.com/turnstile/v0/siteverify', method: 'POST',
      body: { secret: 's3', response: 'tok', remoteip: '203.0.113.7' },
    }]);
  });
  await withFetch(Response.json({ success: false }), async (sent) => {
    await verifyTurnstile('tok', null, { TURNSTILE_SECRET: 's3' });
    assert.deepEqual(sent[0].body, { secret: 's3', response: 'tok' });
  });
});

test('S06: verifyTurnstile throws on a non-200 answer or a network failure', async () => {
  await withFetch(new Response('busy', { status: 503 }), async () => {
    await assert.rejects(verifyTurnstile('tok', null, { TURNSTILE_SECRET: 's3' }), /siteverify 503/);
  });
  await withFetch(new TypeError('fetch failed'), async () => {
    await assert.rejects(verifyTurnstile('tok', null, { TURNSTILE_SECRET: 's3' }), TypeError);
  });
});

test('S01: worker.fetch uses the real Turnstile check and records the address', async () => {
  const db = fakeDb();
  const quiet = console.log;
  console.log = () => {};
  try {
    await withFetch(Response.json({ success: true, hostname: 'obscurawriter.com' }), async (sent) => {
      const res = await worker.fetch(form(GOOD), { ...env(db), TURNSTILE_SECRET: 's3' });
      assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
      assert.equal(sent.length, 1);
      assert.equal(sent[0].body.secret, 's3');
    });
  } finally {
    console.log = quiet;
  }
  assert.equal(db.rows.size, 1);
});

test('S09: invalid RETENTION_MONTHS deletes nothing', async () => {
  for (const months of ['', 'abc', '0', '-1', '1.5', ' 24', undefined]) {
    const db = fakeDb();
    const logs = [];
    assert.equal(retentionCutoff(new Date('2028-11-16T03:17:00Z'), months), null, String(months));
    assert.equal(await purge({ DB: db, RETENTION_MONTHS: months }, new Date('2028-11-16T03:17:00Z'), (e) => logs.push(e)), null);
    assert.equal(db.calls.length, 0);
    assert.deepEqual(logs, [{ purge: 'invalid RETENTION_MONTHS' }]);
  }
});

test('S09: scheduled hands purge to waitUntil', async () => {
  const db = fakeDb();
  const pending = [];
  const quiet = console.log;
  console.log = () => {};
  try {
    worker.scheduled({ scheduledTime: Date.parse('2028-11-16T03:17:00Z') }, { DB: db, RETENTION_MONTHS: '24' }, { waitUntil: (p) => pending.push(p) });
    assert.equal(pending.length, 1);
    await pending[0];
  } finally {
    console.log = quiet;
  }
  assert.deepEqual(db.calls, [['DELETE FROM waitlist WHERE created_at < ?', ['2026-11-16T03:17:00Z']]]);
});

test('S11: low and high are stored with the row', async () => {
  for (const variant of ['low', 'high']) {
    const db = fakeDb();
    await handle(form({ ...GOOD, email: `${variant}@example.com`, variant }), env(db), deps());
    assert.equal(db.rows.get(`${variant}@example.com`).variant, variant);
  }
});

test('S11: any other or missing variant is stored as NULL', async () => {
  for (const variant of [undefined, '', 'LOW', 'mid', 'low ']) {
    const db = fakeDb();
    const fields = { ...GOOD };
    if (variant !== undefined) fields.variant = variant;
    await handle(form(fields), env(db), deps());
    assert.equal(db.rows.get('ann@example.com').variant, null, String(variant));
  }
});

test('S11: a repeated address keeps its first variant', async () => {
  const db = fakeDb({ rows: [{ email: 'ann@example.com', lang: 'uk', privacy_edition: 'x', created_at: 'y', variant: 'low' }] });
  await handle(form({ ...GOOD, email: 'ANN@example.com', variant: 'high' }), env(db), deps());
  assert.equal(db.rows.get('ann@example.com').variant, 'low');
});

test('S12: a new address adds one to its source, variant and lang', async () => {
  const db = fakeDb();
  await handle(form({ ...GOOD, source: 'reddit', variant: 'low' }), env(db), deps());
  assert.deepEqual([...db.counts], [['reddit|low|en', 1]]);
});

test('S12: a repeated address changes no counter', async () => {
  const db = fakeDb();
  await handle(form({ ...GOOD, source: 'reddit', variant: 'low' }), env(db), deps());
  await handle(form({ ...GOOD, email: 'ANN@example.com', source: 'fb', variant: 'high' }), env(db), deps());
  assert.deepEqual([...db.counts], [['reddit|low|en', 1]]);
});

test('S12: source is trimmed and lower-cased before the allow-list', async () => {
  const db = fakeDb();
  await handle(form({ ...GOOD, source: ' Reddit ', variant: 'high' }), env(db), deps());
  assert.deepEqual([...db.counts], [['reddit|high|en', 1]]);
});

test('S12: an unknown source is other and an empty one is none', async () => {
  const db = fakeDb();
  await handle(form({ ...GOOD, source: 'twitter', variant: 'low' }), env(db), deps());
  await handle(form({ ...GOOD, email: 'bob@example.com', source: '', variant: 'low' }), env(db), deps());
  assert.deepEqual([...db.counts], [['other|low|en', 1], ['none|low|en', 1]]);
});

test('S12: an old form without the new fields counts as none/none', async () => {
  const db = fakeDb();
  const { lang, ...old } = GOOD;
  await handle(form(old), env(db), deps());
  assert.deepEqual([...db.counts], [['none|none|uk', 1]]);
  assert.equal(db.rows.get('ann@example.com').variant, null);
});

test('S12: the one-price form (no variant) counts the Store labels as their own sources', async () => {
  const db = fakeDb();
  await handle(form({ ...GOOD, source: 'store_app' }), env(db), deps());
  await handle(form({ ...GOOD, email: 'bob@example.com', source: ' Store_Trial ' }), env(db), deps());
  assert.deepEqual([...db.counts], [['store_app|none|en', 1], ['store_trial|none|en', 1]]);
  assert.equal(db.rows.get('ann@example.com').variant, null);
});

test('S12: without SOURCES every source is other', async () => {
  const db = fakeDb();
  const { SOURCES, ...bare } = env(db);
  await handle(form({ ...GOOD, source: 'reddit', variant: 'low' }), bare, deps());
  assert.deepEqual([...db.counts], [['other|low|en', 1]]);
});

test('S12: a counter failure keeps ok and logs the error class', async () => {
  const db = fakeDb({ failCount: true });
  const logs = [];
  const res = await handle(form({ ...GOOD, source: 'reddit', variant: 'low' }), env(db), deps({ logs }));
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.ok(db.rows.has('ann@example.com'));
  assert.deepEqual(logs, [{ state: 'ok', count: 'Error' }]);
  assert.ok(!JSON.stringify(logs).includes('ann@') && !JSON.stringify(logs).includes('reddit'));
});

test('S13: invalid, captcha and error keep the source in the redirect', async () => {
  const fields = { ...GOOD, source: 'reddit' };
  const invalid = await handle(form({ ...fields, email: 'nope' }), env(), deps());
  assert.equal(invalid.headers.get('Location'), 'https://obscurawriter.com/en/paid.html?utm_source=reddit#waitlist-invalid');
  const captcha = await handle(form({ ...fields, 'cf-turnstile-response': '' }), env(), deps());
  assert.equal(captcha.headers.get('Location'), 'https://obscurawriter.com/en/paid.html?utm_source=reddit#waitlist-captcha');
  const error = await handle(form(fields), env(fakeDb({ fail: true })), deps());
  assert.equal(error.headers.get('Location'), 'https://obscurawriter.com/en/paid.html?utm_source=reddit#waitlist-error');
});

test('S13: ok and none redirect without a query', async () => {
  const ok = await handle(form({ ...GOOD, source: 'reddit' }), env(), deps());
  assert.equal(ok.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  const { lang, ...uk } = GOOD;
  const invalid = await handle(form({ ...uk, email: 'nope' }), env(), deps());
  assert.equal(invalid.headers.get('Location'), 'https://obscurawriter.com/paid.html#waitlist-invalid');
});

test('S13: an unknown source is redirected as other, never verbatim', async () => {
  const { lang, ...uk } = GOOD;
  const res = await handle(form({ ...uk, email: 'nope', source: 'a@b.c<script>' }), env(), deps());
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/paid.html?utm_source=other#waitlist-invalid');
});

test('S13: the variant never reaches the redirect', async () => {
  for (const fields of [{ ...GOOD, variant: 'low' }, { ...GOOD, variant: 'low', email: 'nope' }, { ...GOOD, variant: 'low', source: 'fb', 'cf-turnstile-response': '' }]) {
    const res = await handle(form(fields), env(), deps());
    const location = res.headers.get('Location');
    assert.ok(!location.includes('variant') && !location.includes('low'), location);
  }
});

const VISIT = { step: 'paid', lang: 'en', source: 'reddit' };

test('S22: every step adds one to its UTC day, source and lang', async () => {
  const db = fakeDb();
  const d = deps();
  for (const fields of [{ ...VISIT, step: 'home' }, VISIT, VISIT, { ...VISIT, step: 'form', lang: 'uk' }]) {
    const res = await handle(form(fields, { path: '/visit' }), env(db), d);
    assert.equal(res.status, 204);
    assert.equal(res.headers.get('Location'), null);
  }
  assert.deepEqual([...db.visits], [
    ['2026-11-16|home|reddit|en', 1], ['2026-11-16|paid|reddit|en', 2], ['2026-11-16|form|reddit|uk', 1],
  ]);
  assert.equal(d.calls.length, 0);
  assert.equal(db.calls.length, 0);
  assert.equal(db.submits.size, 0);
});

test('S22: source is an allowed label, site, other or none; an unknown lang is uk', async () => {
  const cases = [
    [{ source: ' Reddit ' }, 'reddit'], [{ source: ' Site ' }, 'site'], [{ source: 'twitter' }, 'other'],
    [{ source: 'none' }, 'other'], [{ source: '' }, 'none'], [{}, 'none'],
  ];
  for (const [label, expected] of cases) {
    const db = fakeDb();
    await handle(form({ step: 'home', lang: 'de', ...label }, { path: '/visit' }), env(db), deps());
    assert.deepEqual([...db.visits], [[`2026-11-16|home|${expected}|uk`, 1]], JSON.stringify(label));
  }
});

test('S22: an unknown step is refused and written nowhere', async () => {
  for (const fields of [{ step: '', lang: 'en' }, { step: 'submit', lang: 'en' }, { step: 'PAID', lang: 'en' }, { lang: 'en' }]) {
    const db = fakeDb();
    const logs = [];
    const res = await handle(form(fields, { path: '/visit' }), env(db), deps({ logs }));
    assert.equal(res.status, 400, JSON.stringify(fields));
    assert.equal(await res.text(), REFUSAL);
    assert.deepEqual(logs, [{ refused: 400 }]);
    assert.equal(db.visits.size, 0);
  }
});

test('S22: a foreign, mistyped or oversized request is refused as on the form', async () => {
  const cases = [
    [405, { method: 'GET' }], [403, { origin: null }], [403, { origin: 'https://evil.example' }],
    [415, { type: 'application/json' }], [413, { headers: { 'Content-Length': '5000' } }],
  ];
  for (const [status, options] of cases) {
    const db = fakeDb();
    const res = await handle(form(VISIT, { ...options, path: '/visit' }), env(db), deps());
    assert.equal(res.status, status);
    assert.equal(db.visits.size, 0);
  }
});

test('S22: a D1 failure still answers 204; only the failure is logged, without visitor data', async () => {
  const logs = [];
  const headers = { 'CF-Connecting-IP': '203.0.113.7', 'User-Agent': 'UA', Referer: 'https://example.com/x' };
  const ok = await handle(form(VISIT, { path: '/visit', headers }), env(), deps({ logs }));
  assert.equal(ok.status, 204);
  assert.deepEqual(logs, []);
  const failed = await handle(form(VISIT, { path: '/visit', headers }), env(fakeDb({ fail: true })), deps({ logs }));
  assert.equal(failed.status, 204);
  assert.deepEqual(logs, [{ visit: 'error', error: 'Error' }]);
});

test('S23: a sent form is counted by result, source and lang, a repeated address too', async () => {
  const db = fakeDb();
  const fields = { ...GOOD, source: 'reddit' };
  await handle(form(fields), env(db), deps());
  await handle(form(fields), env(db), deps());
  await handle(form({ ...fields, email: 'bad', lang: 'uk' }), env(db), deps());
  await handle(form({ ...fields, source: 'site' }), env(db), deps({ verify: () => ({ success: false }) }));
  await handle(form(fields), env(db), deps({ verify: () => { throw new Error('down'); } }));
  assert.deepEqual([...db.submits], [
    ['ok|reddit|en', 2], ['invalid|reddit|uk', 1], ['captcha|other|en', 1], ['error|reddit|en', 1],
  ]);
});

test('S23: visits=off leaves the sent form out, but the address and its sign-up are recorded', async () => {
  const db = fakeDb();
  const res = await handle(form({ ...GOOD, source: 'reddit', visits: 'off' }), env(db), deps());
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.equal(db.submits.size, 0);
  assert.equal(db.rows.size, 1);
  assert.deepEqual([...db.counts], [['reddit|none|en', 1]]);
});

test('S23: a failed count keeps the answer and logs the error class', async () => {
  const db = fakeDb({ failSubmit: true });
  const logs = [];
  const res = await handle(form(GOOD), env(db), deps({ logs }));
  assert.equal(res.headers.get('Location'), 'https://obscurawriter.com/en/paid.html#waitlist-ok');
  assert.equal(db.rows.size, 1);
  assert.deepEqual(logs, [{ state: 'ok', submit: 'Error' }]);
});

test('S26: the edition the form names is stored; a missing or unknown one is the oldest', async () => {
  const cases = [
    [{ edition: '2027-01-02' }, '2027-01-02'], [{ edition: '2026-11-15' }, '2026-11-15'], [{}, '2026-11-15'],
    [{ edition: '' }, '2026-11-15'], [{ edition: '2030-01-01' }, '2026-11-15'],
  ];
  for (const [named, expected] of cases) {
    const db = fakeDb();
    await handle(form({ ...GOOD, ...named }), env(db), deps());
    assert.equal(db.rows.get('ann@example.com').privacy_edition, expected, JSON.stringify(named));
  }
});
