# A/B-тест ціни: Worker (PR 1, ядро) — план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Worker списку очікування приймає варіант ціни й канал переходу, веде агрегатний лічильник `канал × варіант × мова` і не губить канал при повторі після помилки.

**Architecture:** Зміни лише в `workers/waitlist/` (ES-модуль без залежностей), разова міграція D1 і документація. Ядро — PR 1 зі специфікації; сайт (PR 2) отримає окремий план після злиття й рев'ю ядра (правило «спершу ядро»).

**Tech Stack:** Cloudflare Workers, D1 (SQLite), `node --test`, pytest-обгортка `tests/test_waitlist_worker.py`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-04-paid-price-ab-test-design.md` (розділи «Worker (PR 1)», «Аналіз», «Специфікація й перевірка»).

## Global Constraints

- Worker — ES-модуль без залежностей npm; журнал MUST NOT містити адреси, токена, каналу й варіанта.
- `variant` ∈ {`low`, `high`} точно (без зміни регістру); будь-що інше чи відсутнє → `NULL`.
- Канал: обрізання, нижній регістр; є в `SOURCES` → як є; непорожнє поза списком → `other`; порожнє → `none`.
- `SOURCES = "fb,fb_group,reddit,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube"` у `[vars]` `wrangler.toml`.
- Лічильник збільшується лише коли `INSERT` у `waitlist` дав `meta.changes === 1`; варіант `NULL` у лічильнику → `'none'`.
- Збій лічильника після успішної вставки → стан `ok`, журнал `{state: 'ok', count: '<клас помилки>'}`.
- Переадресація `invalid`/`captcha`/`error` додає `?utm_source=<нормалізоване>`, якщо воно не `none`; `ok` — без рядка запиту; `variant` у переадресації — ніколи.
- Назва кожного тесту Node починається з ID сценарію (`S11: …`).
- Документація українською; маркери OpenSpec англійською. Тимчасові теки pytest — `C:\tmp\pt\` (ставить `tests/conftest.py`); інтерпретатор — `C:\Projects\text-generator\.venv\Scripts\python.exe`.

## Review Focus

1. Стара форма без полів `variant` і `source` (сайт до PR 2) → рядок з `variant = NULL`, лічильник `('none', 'none', lang)` +1. — Task 2, тест `S12: an old form without the new fields counts as none/none`.
2. Канал з регістром і пробілами (`" Reddit "`) → `reddit`. — Task 2, тест `S12: source is trimmed and lower-cased before the allow-list`.
3. Повторна адреса з іншим каналом чи варіантом → ні рядок, ні лічильник не змінюються. — Task 2, тест `S12: a repeated address changes no counter`.
4. Довільний текст у `source` (зокрема адреса чи `<script>`) ніколи не потрапляє в `Location` чи D1 дослівно. — Task 3, тест `S13: an unknown source is redirected as other, never verbatim`.
5. `SOURCES` відсутній чи порожній → кожне непорожнє значення стає `other`, Worker не падає. — Task 2, тест `S12: without SOURCES every source is other`.

---

### Task 1: Поле `variant` і міграція D1 (S11)

**Files:**
- Create: `workers/waitlist/migrations/2026-12-ab-test.sql`
- Modify: `workers/waitlist/schema.sql`, `workers/waitlist/src/index.js` (`INSERT`, `handle`), `workers/waitlist/test/index.test.mjs` (`fakeDb`), `tests/test_waitlist_worker.py`, `SPEC.MD` (WAITLIST-001), `docs/verification/traceability.json`

**Interfaces:**
- Produces: `export function normalizeVariant(raw: unknown): 'low' | 'high' | null`; `INSERT` з п'ятьма значеннями `(email, lang, privacy_edition, created_at, variant)`; `fakeDb` зберігає `variant` у рядку.

- [ ] **Step 1: Failing tests (Node)** у `index.test.mjs`; `fakeDb` розбирає п'яте значення `variant`:

```js
test('S11: low and high are stored with the row', async () => {
  for (const variant of ['low', 'high']) {
    const db = fakeDb();
    await handle(form({ email: `${variant}@example.com`, consent: 'yes', lang: 'en', variant, 'cf-turnstile-response': 't' }), env(db), deps());
    assert.equal(db.rows.get(`${variant}@example.com`).variant, variant);
  }
});
test('S11: any other or missing variant is stored as NULL', async () => {
  for (const variant of [undefined, '', 'LOW', 'mid', 'low ']) {
    const db = fakeDb();
    const fields = { email: 'a@example.com', consent: 'yes', 'cf-turnstile-response': 't' };
    if (variant !== undefined) fields.variant = variant;
    await handle(form(fields), env(db), deps());
    assert.equal(db.rows.get('a@example.com').variant, null);
  }
});
test('S11: a repeated address keeps its first variant', async () => {
  const db = fakeDb({ rows: [{ email: 'a@example.com', lang: 'uk', privacy_edition: 'x', created_at: 'y', variant: 'low' }] });
  await handle(form({ email: 'A@example.com', consent: 'yes', variant: 'high', 'cf-turnstile-response': 't' }), env(db), deps());
  assert.equal(db.rows.get('a@example.com').variant, 'low');
});
```

- [ ] **Step 2:** `node --test workers/waitlist/test/index.test.mjs` → нові `S11` падають; S01–S09 зелені (у S01 перевірку `bind` доповнити п'ятим значенням `null`, якщо тест порівнює всі значення).

- [ ] **Step 3: Код.** `normalizeVariant` — `raw === 'low' || raw === 'high' ? raw : null`. `INSERT = 'INSERT INTO waitlist (email, lang, privacy_edition, created_at, variant) VALUES (?, ?, ?, ?, ?) ON CONFLICT(email) DO NOTHING'`. Міграція (точний текст):

```sql
-- #408: A/B-тест ціни. Разово: повторний запуск падає на ALTER (duplicate column), нічого не змінивши.
ALTER TABLE waitlist ADD COLUMN variant TEXT CHECK (variant IN ('low','high'));
CREATE TABLE IF NOT EXISTS signup_counts (
  source TEXT NOT NULL,
  variant TEXT NOT NULL CHECK (variant IN ('low','high','none')),
  lang TEXT NOT NULL CHECK (lang IN ('uk','en')),
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (source, variant, lang)
);
```

`schema.sql` для нової бази: колонка `variant TEXT CHECK (variant IN ('low','high'))` у `CREATE TABLE waitlist` і той самий `CREATE TABLE IF NOT EXISTS signup_counts`.

- [ ] **Step 4: pytest-обгортка** `test_s11_variant_is_kept` (`assert_scenario(node_results, 'S11')`) і `test_schema_and_migration_agree`: виконати в `sqlite3` `:memory:` старий `CREATE TABLE waitlist` (рядок до міграції), вставити рядок, виконати файл міграції → старий рядок має `variant IS NULL`, `INSERT` з `'mid'` кидає `sqlite3.IntegrityError`; окремо `schema.sql` у новій базі дає ті самі колонки `waitlist` і `signup_counts`, що й стара схема + міграція (`PRAGMA table_info`).

- [ ] **Step 5: SPEC.MD.** WAITLIST-001: поле `variant`, нова вставка, колонка в описі таблиці, файл міграції; Scenario `WAITLIST-001-S11 — Варіант ціни` (GIVEN/WHEN/THEN з тестів Step 1) з якорем `<a id="waitlist-001-s11"></a>`; запис у `traceability.json` → два тести pytest вище.

- [ ] **Step 6:** `node --test workers/waitlist/test/index.test.mjs` і `C:\Projects\text-generator\.venv\Scripts\python.exe -m pytest -q tests/test_waitlist_worker.py` → PASS; `PYTHONIOENCODING=utf-8 … scripts/check_docs.py` → «узгоджені».

- [ ] **Step 7: Commit** `feat(waitlist): варіант ціни в записі й міграція D1 (#408)`.

### Task 2: Канал і лічильник (S12)

**Files:**
- Modify: `workers/waitlist/src/index.js`, `workers/waitlist/wrangler.toml` (`SOURCES`), `workers/waitlist/test/index.test.mjs` (`fakeDb` веде `counts`), `tests/test_waitlist_worker.py`, `SPEC.MD`, `docs/verification/traceability.json`

**Interfaces:**
- Consumes: `normalizeVariant` (Task 1).
- Produces: `export function allowedSources(env): string[]`; `export function normalizeSource(raw: unknown, env): string` (значення зі списку, `'other'` або `'none'`); константа `COUNT = 'INSERT INTO signup_counts (source, variant, lang, n) VALUES (?, ?, ?, 1) ON CONFLICT (source, variant, lang) DO UPDATE SET n = n + 1'`; `fakeDb({ failCount })` з `db.counts: Map<'source|variant|lang', number>`.

- [ ] **Step 1: Failing tests (Node)** — `env()` отримує `SOURCES: 'fb,fb_group,reddit,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube'`:
  - `S12: a new address adds one to its source, variant and lang` — `source=reddit, variant=low, lang=en` → `db.counts.get('reddit|low|en') === 1`;
  - `S12: a repeated address changes no counter` — друга відправка тієї самої адреси з `source=fb, variant=high` → `counts` без змін, одна пара ключ/значення;
  - `S12: source is trimmed and lower-cased before the allow-list` — `' Reddit '` → ключ `reddit|…`;
  - `S12: an unknown source is other and an empty one is none` — `'twitter'` → `other`, `''` → `none`;
  - `S12: an old form without the new fields counts as none/none` — без `source` і `variant`, `lang` відсутній → `none|none|uk` = 1;
  - `S12: without SOURCES every source is other` — `env` без `SOURCES`, `source=reddit` → `other|…`;
  - `S12: a counter failure keeps ok and logs the error class` — `fakeDb({ failCount: true })` → `Location` закінчується `#waitlist-ok`, рядок записано, у журналі `{ state: 'ok', count: 'Error' }`, у журналі немає адреси й рядка `reddit`.

- [ ] **Step 2:** `node --test …` → нові `S12` падають.

- [ ] **Step 3: Код.** Після успішного `INSERT`: якщо `outcome?.meta?.changes === 1` — `env.DB.prepare(COUNT).bind(source, variant ?? 'none', lang).run()` в окремому `try`; при винятку — `result('ok')` з полем `count: error?.name ?? 'Error'` (розширити `result`/журнал так, щоб запис був рівно `{ state: 'ok', count }`). `allowedSources` — як `allowedOrigins`, але з нижнім регістром. `wrangler.toml` `[vars]`: `SOURCES` (значення з Global Constraints) з коментарем `# #408: allowed utm_source values; anything else is counted as "other"`.

- [ ] **Step 4: pytest** `test_s12_signups_are_counted_by_source`: `assert_scenario(node_results, 'S12')` і `wrangler()['vars']['SOURCES'] == 'fb,fb_group,reddit,reddit_ads,discord,drukarnia,arkush,ukrwriter,youtube'`.

- [ ] **Step 5: SPEC.MD.** WAITLIST-001: поле `source`, `SOURCES`, таблиця `signup_counts` (без дат і адрес), умова `meta.changes === 1`, збій лічильника; у «Відомих обмеженнях» — канал є міткою посилання (перепощене посилання рахується під чужою міткою), агрегат не анонімний за дуже малих чисел, видалення адреси на запит лічильник не зменшує. Scenario `WAITLIST-001-S12 — Лічильник за каналом` + traceability.

- [ ] **Step 6:** Node, pytest, `check_docs.py` → PASS.

- [ ] **Step 7: Commit** `feat(waitlist): лічильник записів за каналом без адрес (#408)`.

### Task 3: Канал у переадресації повтору (S13)

**Files:**
- Modify: `workers/waitlist/src/index.js` (`back`), `workers/waitlist/test/index.test.mjs`, `tests/test_waitlist_worker.py`, `SPEC.MD`, `docs/verification/traceability.json`

**Interfaces:**
- Consumes: `normalizeSource` (Task 2).
- Produces: `back(origin: string, lang: 'uk'|'en', state: string, source: string): Response`.

- [ ] **Step 1: Failing tests (Node):**
  - `S13: invalid, captcha and error keep the source in the redirect` — `source=reddit, lang=en`: хибна адреса → `https://obscurawriter.com/en/paid.html?utm_source=reddit#waitlist-invalid`; порожній токен → `…?utm_source=reddit#waitlist-captcha`; D1 відмовляє → `…?utm_source=reddit#waitlist-error`;
  - `S13: ok and none redirect without a query` — `source=reddit` з успіхом → `…/en/paid.html#waitlist-ok`; без `source` з хибною адресою → `…/paid.html#waitlist-invalid`;
  - `S13: an unknown source is redirected as other, never verbatim` — `source='a@b.c<script>'`, хибна адреса → `Location` дорівнює `https://obscurawriter.com/paid.html?utm_source=other#waitlist-invalid`;
  - `S13: the variant never reaches the redirect` — `variant=low` у всіх станах → `Location` не містить `variant` і `low`.

- [ ] **Step 2:** `node --test …` → нові `S13` падають.

- [ ] **Step 3: Код.** `source` обчислюється одразу після `lang` (до перевірки адреси), `result` передає його в `back`; рядок запиту лише для станів ≠ `ok` і `source !== 'none'`. Відмови `405/403/415/413` без змін.

- [ ] **Step 4: pytest** `test_s13_retry_keeps_source` (`assert_scenario(node_results, 'S13')`).

- [ ] **Step 5: SPEC.MD.** Абзац про `303` у WAITLIST-001 доповнити рядком запиту; Scenario `WAITLIST-001-S13 — Повтор після помилки зберігає канал` + traceability.

- [ ] **Step 6:** Node, pytest, `check_docs.py` → PASS.

- [ ] **Step 7: Commit** `feat(waitlist): канал у переадресації повтору (#408)`.

### Task 4: Інструкція власника, ручна перевірка лічильника (S16), прогін

**Files:**
- Modify: `docs/waitlist.md`, `docs/verification/manual.md`, `docs/verification/traceability.json`, `SPEC.MD`, `docs/superpowers/plans/2026-10-20-remediation-progress.md` (запис про #408)

**Interfaces:**
- Consumes: міграція (Task 1), `SOURCES` (Task 2).

- [ ] **Step 1: `docs/waitlist.md`** — новий розділ «A/B-тест ціни (#408)»:
  - оновлення наявної бази: **спершу** `npx wrangler d1 execute obscura-waitlist --remote --file migrations/2026-12-ab-test.sql`, **потім** `npx wrangler deploy` (код до міграції падає на відсутній колонці → `#waitlist-error`); повтор міграції падає на `duplicate column` і нічого не змінює;
  - перевірка лічильника — посилання на процедуру S16;
  - старт тесту (після PR 2): видалити свої тестові адреси, `DELETE FROM signup_counts;`, записати дату старту;
  - щотижневі запити й звірка, підсумковий запит, зупинка, аналіз без `fb`/`reddit_ads` лише з лічильника — тексти SQL дослівно зі специфікації, розділ «Аналіз»;
  - фрагмент Python для точного двостороннього біноміального тесту:

```python
from math import comb
def p_two_sided(low, high):
    n = low + high
    pk = comb(n, low) / 2**n
    return sum(comb(n, i) / 2**n for i in range(n + 1) if comb(n, i) / 2**n <= pk * (1 + 1e-9))
```

  - список `SOURCES` і правило: нова мітка → правка `wrangler.toml` і `deploy` до першого посту з нею.
  - SQL-розділ: `UPDATE` вікна редакцій — лише згадка, що він з'явиться разом із PR 2.

- [ ] **Step 2: `docs/verification/manual.md`** — процедура з якорем `waitlist-counts`, після міграції й розгортання PR 1, на живому `https://obscurawriter.com/paid.html` (його форма ще без нових полів): надіслати нову тестову адресу → `SELECT source, variant, lang, n FROM signup_counts;` дає `none | none | uk | 1`, а рядок у `waitlist` має `variant` `NULL`; надіслати ту саму адресу великими літерами → лічильник без змін; звірний запит зі специфікації (з датою старту = момент перевірки) збігається; потім `DELETE FROM waitlist WHERE email = '<тестова>';` і `DELETE FROM signup_counts;`.

- [ ] **Step 3: SPEC.MD** — Scenario `WAITLIST-001-S16 — Лічильник на живому D1`; traceability: `tests: []`, `manual.procedure = "docs/verification/manual.md#waitlist-counts"`, `reason`: «Потрібні розгорнутий Worker, справжня D1 і Turnstile; поведінку `meta.changes` живого D1 локальні тести не відтворюють».

- [ ] **Step 4: Журнал виконання** — рядок про #408: дизайн затверджено 04.12.2026, PR 1 у роботі, PR 2 — окремий план після рев'ю ядра.

- [ ] **Step 5:** `PYTHONIOENCODING=utf-8 C:\Projects\text-generator\.venv\Scripts\python.exe scripts/check_docs.py` → «узгоджені»; `… scripts/verify.py` → записати коміт і passed/failed/errors/skipped для опису PR (`docs/STATUS.md` не комітити).

- [ ] **Step 6: Commit** `docs(waitlist): міграція, запити тесту й ручна перевірка лічильника (#408)`.

## Після плану

- Cross-review PR (`detent cross-review --author claude`), PR на `main` з описом: перевірка, оновлена документація (`docs/waitlist.md`, `manual.md`; сайт не змінюється — тексти в PR 2), маркер.
- Після злиття: власник — міграція, `deploy`, процедура S16. Потім рев'ю ядра цілком і окремий план PR 2 (сайт).
