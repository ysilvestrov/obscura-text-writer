// WAITLIST-001: the paid-version waitlist. The site's form posts here; the Worker checks the form and
// Turnstile, stores the address once in D1 and sends the visitor back to the page with a result anchor.
// Neither the address nor the Turnstile token is ever logged.

export const REFUSAL =
  'Запит відхилено. Якщо ви заповнювали форму на obscurawriter.com, напишіть на privacy@obscurawriter.com.\n' +
  'Request refused. If you were filling in the form on obscurawriter.com, write to privacy@obscurawriter.com.\n';

const MAX_BODY = 4096;
const FORM_TYPE = 'application/x-www-form-urlencoded';
// One @, visible ASCII without spaces, a domain of non-empty dot-separated labels with at least one dot.
const EMAIL = /^[\x21-\x3f\x41-\x7e]+@[\x21-\x2d\x2f-\x3f\x41-\x7e]+(\.[\x21-\x2d\x2f-\x3f\x41-\x7e]+)+$/;
const INSERT =
  'INSERT INTO waitlist (email, lang, privacy_edition, created_at, variant) VALUES (?, ?, ?, ?, ?) ON CONFLICT(email) DO NOTHING';
// #408: sign-ups per link label, price variant and page language; no address and no date.
const COUNT =
  'INSERT INTO signup_counts (source, variant, lang, n) VALUES (?, ?, ?, 1) ON CONFLICT (source, variant, lang) DO UPDATE SET n = n + 1';
// Site opens per UTC day, step, link label and page language (WAITLIST-001-S22); no address, no visitor data.
const VISIT =
  'INSERT INTO visit_counts (day, step, source, lang, n) VALUES (?, ?, ?, ?, 1) ON CONFLICT (day, step, source, lang) DO UPDATE SET n = n + 1';
const STEPS = ['home', 'paid', 'form'];
// Sent forms per result, without a date (WAITLIST-001-S23): a dated count could be matched with the time of an entry.
const SUBMIT =
  'INSERT INTO submit_counts (state, source, lang, n) VALUES (?, ?, ?, 1) ON CONFLICT (state, source, lang) DO UPDATE SET n = n + 1';
const SITEVERIFY = 'https://challenges.cloudflare.com/turnstile/v0/siteverify';

function defaultLog(entry) {
  console.log(JSON.stringify(entry));
}

export function normalizeEmail(raw) {
  const email = String(raw ?? '').trim().toLowerCase();
  return email.length <= 254 && EMAIL.test(email) ? email : null;
}

// #408: the price variant the visitor saw; exactly 'low' or 'high', anything else is stored as NULL.
export function normalizeVariant(raw) {
  return raw === 'low' || raw === 'high' ? raw : null;
}

export function allowedOrigins(env) {
  return String(env.ALLOWED_ORIGINS ?? '').split(',').map((origin) => origin.trim()).filter(Boolean);
}

export function allowedSources(env) {
  return String(env.SOURCES ?? '').split(',').map((source) => source.trim().toLowerCase()).filter(Boolean);
}

// The link label (utm_source) a visitor came with: an allowed value as is, any other non-empty one is
// "other", an empty one is "none". So no free text from the form reaches D1 or the redirect.
export function normalizeSource(raw, env) {
  const source = String(raw ?? '').trim().toLowerCase();
  if (!source) return 'none';
  return allowedSources(env).includes(source) ? source : 'other';
}

// An open also knows "site": an unlabelled visitor who came from another page of this site.
export function normalizeVisitSource(raw, env) {
  return String(raw ?? '').trim().toLowerCase() === 'site' ? 'site' : normalizeSource(raw, env);
}

// The Privacy edition the page showed (the form's `edition` field). Only pages of the oldest listed edition have
// no such field, so a missing or unknown value is stored as that edition (WAITLIST-001-S26).
export function normalizeEdition(raw, env) {
  const editions = String(env.PRIVACY_EDITIONS ?? '').split(',').map((edition) => edition.trim()).filter(Boolean);
  return editions.includes(raw) ? raw : editions[0];
}

function stamp(date) {
  return date.toISOString().slice(0, 19) + 'Z';
}

function refuse(status, log) {
  log({ refused: status });
  return new Response(REFUSAL, { status, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}

// A retry after invalid, captcha or error keeps the link label, so the sign-up is not counted as "none".
// The source is already an allowed value, "other" or "none" (normalizeSource), never form text.
function back(origin, lang, state, source = 'none') {
  const query = state !== 'ok' && source !== 'none' ? `?utm_source=${encodeURIComponent(source)}` : '';
  const page = `${origin}/${lang === 'en' ? 'en/' : ''}paid.html${query}#waitlist-${state}`;
  return new Response(null, { status: 303, headers: { Location: page } });
}

export async function verifyTurnstile(token, ip, env) {
  const body = new FormData();
  body.append('secret', env.TURNSTILE_SECRET ?? '');
  body.append('response', token);
  if (ip) body.append('remoteip', ip);
  const answer = await fetch(SITEVERIFY, { method: 'POST', body });
  if (!answer.ok) throw new Error(`siteverify ${answer.status}`);
  return answer.json();
}

// WAITLIST-001-S22: one open of a page. A failed write is logged and never reaches the visitor.
async function visit(fields, env, now, log) {
  const step = fields.get('step');
  if (!STEPS.includes(step)) return refuse(400, log);
  const lang = fields.get('lang') === 'en' ? 'en' : 'uk';
  const day = now().toISOString().slice(0, 10);
  try {
    await env.DB.prepare(VISIT).bind(day, step, normalizeVisitSource(fields.get('source'), env), lang).run();
  } catch (error) {
    log({ visit: 'error', error: error?.name ?? 'Error' });
  }
  return new Response(null, { status: 204 });
}

export async function handle(request, env, deps = {}) {
  const verify = deps.verify ?? ((token, ip) => verifyTurnstile(token, ip, env));
  const now = deps.now ?? (() => new Date());
  const log = deps.log ?? defaultLog;

  const path = new URL(request.url).pathname;
  if (request.method !== 'POST' || !['/', '/visit'].includes(path)) return refuse(405, log);
  const origin = request.headers.get('Origin');
  if (!origin || !allowedOrigins(env).includes(origin)) return refuse(403, log);
  if (!(request.headers.get('Content-Type') ?? '').toLowerCase().startsWith(FORM_TYPE)) return refuse(415, log);
  if (Number(request.headers.get('Content-Length') ?? 0) > MAX_BODY) return refuse(413, log);
  const raw = await request.text();
  if (new TextEncoder().encode(raw).length > MAX_BODY) return refuse(413, log);

  const fields = new URLSearchParams(raw);
  if (path === '/visit') return visit(fields, env, now, log);
  const lang = fields.get('lang') === 'en' ? 'en' : 'uk';
  const source = normalizeSource(fields.get('source'), env);
  const variant = normalizeVariant(fields.get('variant'));
  const result = async (state, details = {}) => {
    const entry = { state, ...details };
    if (fields.get('visits') !== 'off') {
      // As with the sign-up counter, a failed count changes only the log.
      try {
        await env.DB.prepare(SUBMIT).bind(state, source, lang).run();
      } catch (error) {
        entry.submit = error?.name ?? 'Error';
      }
    }
    log(entry);
    return back(origin, lang, state, source);
  };
  const email = normalizeEmail(fields.get('email'));
  if (!email || fields.get('consent') !== 'yes') return result('invalid');

  const token = fields.get('cf-turnstile-response') ?? '';
  if (!token) return result('captcha');
  let check;
  try {
    check = await verify(token, request.headers.get('CF-Connecting-IP'));
  } catch (error) {
    return result('error', { error: error?.name ?? 'Error' });
  }
  if (check?.success !== true || check.hostname !== new URL(origin).hostname) return result('captcha');

  let outcome;
  try {
    outcome = await env.DB.prepare(INSERT).bind(email, lang, normalizeEdition(fields.get('edition'), env), stamp(now()), variant).run();
  } catch (error) {
    return result('error', { error: error?.name ?? 'Error' });
  }
  if (outcome?.meta?.changes === 1) {
    // The address is already stored: a failed counter must not turn the sign-up into an error.
    try {
      await env.DB.prepare(COUNT).bind(source, variant ?? 'none', lang).run();
    } catch (error) {
      return result('ok', { count: error?.name ?? 'Error' });
    }
  }
  return result('ok');
}

// Rows older than RETENTION_MONTHS are deleted daily. A day missing from the target month (29 February
// two years back, 31 March − 1) clamps to that month's last day, so no row goes before its time.
export function retentionCutoff(now, months) {
  if (!/^\d+$/.test(String(months ?? '')) || Number(months) <= 0) return null;
  const total = now.getUTCFullYear() * 12 + now.getUTCMonth() - Number(months);
  const year = Math.floor(total / 12);
  const month = total - year * 12;
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const cutoff = new Date(Date.UTC(year, month, Math.min(now.getUTCDate(), lastDay),
    now.getUTCHours(), now.getUTCMinutes(), now.getUTCSeconds()));
  return stamp(cutoff);
}

export async function purge(env, now, log = defaultLog) {
  const cutoff = retentionCutoff(now, env.RETENTION_MONTHS);
  if (cutoff === null) {
    log({ purge: 'invalid RETENTION_MONTHS' });
    return null;
  }
  const outcome = await env.DB.prepare('DELETE FROM waitlist WHERE created_at < ?').bind(cutoff).run();
  const purged = outcome?.meta?.changes ?? 0;
  log({ purged });
  return purged;
}

export default {
  fetch(request, env) {
    return handle(request, env);
  },
  scheduled(event, env, ctx) {
    ctx.waitUntil(purge(env, new Date(event.scheduledTime)));
  },
};
