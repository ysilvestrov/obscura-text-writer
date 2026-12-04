# A/B-тест ціни: сайт (PR 2, обв'язка) — план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Сторінка `paid` (uk/en) показує одну з двох запланованих цін, обрану випадково при кожному завантаженні, і надсилає Worker'у варіант і мітку посилання; тексти `paid` і «Приватність» — нова редакція.

**Architecture:** Збирач (`scripts/build_site.py`) за розділом маніфесту `price_test` малює блок ціни й приховані поля форми та підключає власний скрипт `docs/site/price-test.js`; без розділу сайт побайтово той самий. Worker уже приймає `variant` і `source` (PR 1, злито в #409).

**Tech Stack:** Python-збирач сайту, ванільний JS без залежностей, `node` для тесту скрипта, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-04-paid-price-ab-test-design.md` (розділи «Сайт (PR 2)», «Аналіз», «Специфікація й перевірка»). Ядро: PR 1 / #409, фінальне рев'ю без Critical/Important.

## Global Constraints

- Ціни: `{"uk": {"low": "$19", "high": "$29"}, "en": {"low": "$39", "high": "$49"}}`.
- Текст ціни: uk «Запланована ціна: {price} разово. Може змінитися до релізу.», en «Planned price: {price} one-time. May change before release.»; без скрипта: uk «Ціну буде оголошено.», en «The price will be announced.».
- Варіант — `crypto.getRandomValues(new Uint8Array(1))[0] & 1` (0 → `low`, 1 → `high`); нічого не зберігати (ні cookies, ні `localStorage`, ні `sessionStorage`) і нічого не надсилати, крім полів форми.
- На хеші `#waitlist-ok` блок ціни повністю прихований і поля не заповнені; на будь-якому іншому (зокрема `#waitlist-invalid|captcha|error`) — новий вибір.
- `source` ← `utm_source` з `location.search`, до 32 символів.
- Без розділу `price_test` HTML і набір файлів збірки побайтово ті самі, що до цієї зміни; сторонній скрипт на сайті, як і раніше, лише Turnstile.
- На сторінці `paid` на час тесту немає пункту про відвертий рівень 2 (рішення власника 04.12.2026); функції R-47…R-49 (імпорт, проба 15 днів, «Пишу сам») — з позначкою «у розробці»; без вигаданих відгуків і чисел.
- Документація українською, маркери OpenSpec англійською; змінена пара сторінок сайту підтверджується `python scripts/check_site.py --rehash <slug>`.
- Інтерпретатор — `C:\Projects\text-generator\.venv\Scripts\python.exe`; вивід `check_docs.py` — з `PYTHONIOENCODING=utf-8`.

## Review Focus

1. Відвідувач без `crypto.getRandomValues` (старий браузер) → лишається «Ціну буде оголошено», поля порожні, форма працює. — Task 1, тест `S15: without crypto nothing is shown and the fields stay empty`.
2. `utm_source` довший за 32 символи чи з `<`/`&` → у поле йде лише перші 32 символи як текст, без розмітки (Worker однаково зведе до `other`). — Task 1, тест `S15: a long utm_source is cut to 32 characters`.
3. Сторінка без блоку ціни чи без полів (інша сторінка, де скрипт випадково підключено) → скрипт не падає. — Task 1, тест `S15: a page without the price block is left alone`.
4. Неповний чи хибний `price_test` (немає мови, немає `high`, порожня ціна, `<` у ціні, розділ без сторінки з `form`) → збірка зупиняється зрозумілим повідомленням. — Task 2, параметризований тест `test_s14_bad_price_test_stops_the_build`.
5. Повернення з Worker на `#waitlist-ok` після перезавантаження → іншої ціни людина не бачить. — Task 1, тест `S15: after a sign-up no price is shown`.

---

### Task 1: Скрипт `price-test.js` (S15)

**Files:**
- Create: `docs/site/price-test.js`, `tests/web/js/site_price_test.mjs`
- Modify: `tests/test_site_waitlist.py`, `SPEC.MD` (WAITLIST-001), `docs/verification/traceability.json`

**Interfaces:**
- Produces: `docs/site/price-test.js` — IIFE; якщо визначено `module`, експортує `{ pick(byte: number): 'low' | 'high', setup(doc, loc, cryptoObj): 'low' | 'high' | null }`, інакше викликає `setup(document, location, window.crypto)`. `setup` повертає показаний варіант або `null`. Розмітка, яку скрипт шукає (її малює Task 2): `[data-price-none]`, `[data-price-variant="low"]`, `[data-price-variant="high"]` (атрибут `hidden`), `input[name="variant"]`, `input[name="source"]`.

- [ ] **Step 1: Failing test** `tests/web/js/site_price_test.mjs` (за зразком `site_consent.mjs`: `vm`, фейковий `document` з `querySelector` по чотирьох селекторах вище, елементи з полем `hidden` і `value`; аргумент — корінь репозиторію). Кожен випадок — `test('S15: …')` з `node:test`:
  - `S15: one random byte shows one variant and fills its field` — байт 0 → видно `low`, `high` і `none` приховані, `variant.value === 'low'`; байт 1 → `high`;
  - `S15: the shown block and the field come from one draw` — фейковий `crypto` віддає 0, потім 1: показаний блок і поле збігаються, `getRandomValues` викликано рівно раз;
  - `S15: low and high are split evenly` — 20 000 викликів `setup` зі справжнім `globalThis.crypto`: частка `low` у межах `0.5 ± 0.015`;
  - `S15: after a sign-up no price is shown` — хеш `#waitlist-ok`: усі три блоки приховані, поля порожні, `getRandomValues` не викликано;
  - `S15: a failed sign-up draws again` — хеш `#waitlist-captcha`: показано варіант, поле заповнене;
  - `S15: utm_source goes to the source field` — `?utm_source=reddit&x=1` → `source.value === 'reddit'`; без параметра — `''`;
  - `S15: a long utm_source is cut to 32 characters` — 40 символів `a` → 32; `<b>&` → `'<b>&'` (як текст значення поля);
  - `S15: without crypto nothing is shown and the fields stay empty` — `cryptoObj` `undefined`: видно лише `none`, поля порожні, повернено `null`;
  - `S15: a page without the price block is left alone` — `querySelector` повертає `null` для всього: без винятку, повернено `null`;
  - `S15: the script keeps nothing on the device` — у контексті `vm` немає `localStorage`, `sessionStorage`, `document.cookie`, `fetch`; запуск без `module` (гілка браузера) з фейковими `document`/`location`/`window.crypto` не кидає.
- [ ] **Step 2:** `node --test tests/web/js/site_price_test.mjs C:\Projects\text-generator\.claude\worktrees\ab-price-site` → падає (файлу скрипта немає).
- [ ] **Step 3: Код** `docs/site/price-test.js`: коментар-шапка `// #408 (WAITLIST-001-S15): …` про те, що скрипт нічого не зберігає й не надсилає. Порядок у `setup`: знайти елементи; якщо `loc.hash === '#waitlist-ok'` — сховати всі три й повернути `null`; якщо немає `cryptoObj?.getRandomValues` чи блоків — повернути `null`; інакше один виклик, показати блок, сховати `none`, заповнити `variant` і `source` (`new URLSearchParams(loc.search).get('utm_source')`, `.slice(0, 32)`).
- [ ] **Step 4: pytest** у `tests/test_site_waitlist.py`: `test_s15_price_script` — `node` обов'язковий (`pytest.fail`, як у `tests/test_waitlist_worker.py`), `subprocess.run([node, '--test', str(ROOT/'tests/web/js/site_price_test.mjs'), str(ROOT)], timeout=60)`, `returncode == 0` з виводом у повідомленні.
- [ ] **Step 5: SPEC.MD** — WAITLIST-001: абзац про скрипт (вибір, хеш, `utm_source`, без збереження); Scenario `WAITLIST-001-S15 — Скрипт вибору ціни` з якорем `waitlist-001-s15`; traceability → `tests/test_site_waitlist.py::test_s15_price_script`.
- [ ] **Step 6:** `node --test …` → PASS; `… -m pytest -q tests/test_site_waitlist.py` → PASS; `check_docs.py` → «узгоджені».
- [ ] **Step 7: Commit** `feat(site): скрипт вибору запланованої ціни (#408)`.

### Task 2: Блок ціни в збирачі (S14)

**Files:**
- Modify: `scripts/build_site.py` (`waitlist_form`, `build`, новий `price_test_settings`), `docs/site/site.css`, `tests/test_site_waitlist.py`, `SPEC.MD` (WAITLIST-001, DOCS-SITE), `docs/verification/traceability.json`

**Interfaces:**
- Consumes: розмітка й ім'я файлу з Task 1.
- Produces: `price_test_settings(manifest) -> dict | None`; `PRICE_TEXT = {'uk': {'price': 'Запланована ціна: {price} разово. Може змінитися до релізу.', 'none': 'Ціну буде оголошено.'}, 'en': {'price': 'Planned price: {price} one-time. May change before release.', 'none': 'The price will be announced.'}}`; `price_block(manifest, lang) -> str`; `waitlist_form(manifest, lang)` з прихованими `variant` і `source` лише за `price_test`.

- [ ] **Step 1: Failing tests** у `tests/test_site_waitlist.py` (`waitlist_site(..., price_test=...)` додає розділ у маніфест і копіює `docs/site/price-test.js` у тимчасовий сайт):
  - `test_s14_price_block_on_the_form_page` — для `uk`/`en`: у `paid.html` є `<p data-price-none>Ціну буде оголошено.</p>` / `The price will be announced.`, `<p data-price-variant="low" hidden>Запланована ціна: $19 разово. Може змінитися до релізу.</p>` і `high` з `$29` (en — `$39`/`$49`), блок стоїть перед `<section class="waitlist"`, у формі `<input type="hidden" name="variant" value="">` і `<input type="hidden" name="source" value="">`, `<script src="price-test.js" defer></script>` (en — `../price-test.js`); `out/price-test.js` побайтово дорівнює `docs/site/price-test.js`; `install.html` без `price-test` і `data-price`;
  - `test_s14_without_price_test_the_site_is_unchanged` — збірки з розділом і без: усі сторінки, крім `paid.html` обома мовами, побайтово однакові; без розділу `paid.html` не містить `data-price`, `name="variant"`, `price-test.js`, і файлу `price-test.js` у збірці немає;
  - `test_s14_bad_price_test_stops_the_build` (параметризований, `pytest.raises(ValueError, match='price_test')`): не об'єкт; немає мови `en`; немає `high`; `low` порожній; `low` = `'<b>19'`; `low` = `'безкоштовно'` (без цифри); довше за 16 символів; розділ є, а сторінки з `form` немає.
- [ ] **Step 2:** `… -m pytest -q tests/test_site_waitlist.py -k s14` → FAIL.
- [ ] **Step 3: Код.** `price_test_settings`: `None` без розділу; інакше для кожної мови маніфесту — `low` і `high`, рядки 1–16 символів з цифрою, без `<>&"`, інакше `ValueError('site.json: price_test …')`; розділ без сторінки з `form` — теж `ValueError`. `price_block` — `<div class="price-test">` з трьома `<p>` (тексти з `PRICE_TEXT`, ціни через `html.escape`). У `build`: на сторінці з `form` і `price_test` — `content += price_block(...) + waitlist_form(...)`, `scripts = TURNSTILE_SCRIPT + '\n' + f'<script src="{base}price-test.js" defer></script>\n'`; `price-test.js` копіюється лише з `price_test`. `site.css`: `.price-test { margin-top: 24px; font-weight: 600; }`.
- [ ] **Step 4:** `… -m pytest -q tests/test_site_waitlist.py tests/test_docs_site.py tests/test_site_ads.py` → PASS (S07 не змінюються: без `price_test` форма та сама).
- [ ] **Step 5: SPEC.MD** — WAITLIST-001: розділ `price_test` (формат, помилки, розмітка, поля, скрипт лише з розділом); DOCS-SITE: «єдина форма й єдиний сторонній скрипт (Turnstile) — на сторінці `paid`; з `price_test` там же власний `price-test.js`»; Scenario `WAITLIST-001-S14 — Блок ціни на сайті` + traceability (три тести вище).
- [ ] **Step 6:** pytest → PASS; `check_docs.py` → «узгоджені».
- [ ] **Step 7: Commit** `feat(site): блок запланованої ціни на сторінці paid (#408)`.

### Task 3: Тексти `paid`, «Приватність», маніфест і перехід редакцій

**Files:**
- Modify: `docs/site/{uk,en}/paid.md`, `docs/site/{uk,en}/privacy.md`, `docs/site/site.json` (`price_test`), `docs/site/sync.json` (через `--rehash`), `workers/waitlist/wrangler.toml` (`PRIVACY_EDITION`), `docs/waitlist.md`, `docs/verification/manual.md`, `docs/superpowers/plans/2026-10-20-remediation-progress.md`

**Interfaces:**
- Consumes: `price_test` (Task 2), скрипт (Task 1).

- [ ] **Step 1: `paid.md` uk/en** під позиціонування A з `founder/marketing.md` §1 (uk-варіант формулювання там є): пам'ять усієї серії з власних книжок — хто що знає і з якого розділу, кожне слово лишається авторським. Наявні можливості (частини й арки, серії зі знімком пам'яті, проба в Store) — з посиланнями, як зараз; імпорт рукопису як джерело пам'яті, проба 15 днів і «Пишу сам» у Series Edition — «у розробці». Пункту про відвертий рівень 2 немає. Рядок «Ціни й дати виходу ще немає» замінити на «Дати виходу ще немає». Розділ про пробу й абзац про лист — без змін за змістом. `python scripts/check_site.py --rehash paid`.
- [ ] **Step 2: `privacy.md` uk/en** — нова редакція з датою дня коміту («Редакція від ДД.ММ.РРРР» / «Version of DD.MM.YYYY»). Розділ «Цей сайт»: на сторінці «Платна версія» власний скрипт показує одну з двох запланованих цін, нічого не зберігає на пристрої. Розділ «Список очікування»: разом із записом зберігається, яку з двох цін людина бачила; мітка посилання, за яким людина прийшла (`utm_source`), рахується лише в загальному лічильнику без адреси й дати; IP, user agent і мітки реклами з записом не зберігаються. `--rehash privacy`. `PRIVACY_EDITION` у `wrangler.toml` = та сама дата (`test_privacy_edition_matches_site` звіряє).
- [ ] **Step 3: `site.json`** — `"price_test": {"uk": {"low": "$19", "high": "$29"}, "en": {"low": "$39", "high": "$49"}}`.
- [ ] **Step 4: `docs/waitlist.md`**, розділ «A/B-тест ціни (#408)»:
  - «Перевірка наживо до злиття PR сайту» — посилання на нову процедуру;
  - «Після злиття PR сайту», по черзі: дочекатися публікації сайту (workflow `site`) → `npx wrangler deploy` з `main` (нова `PRIVACY_EDITION`) → `UPDATE waitlist SET privacy_edition = '<нова>' WHERE variant IS NOT NULL AND privacy_edition = '<стара>';` → «Старт тесту» (наявний підрозділ). Пояснити: Worker з новою датою не розгортається раніше за сайт, бо `privacy_edition` — редакція, з якою людина погодилася; рядки вікна точно відомі, бо `variant` заповнює лише нова сторінка.
  - вступ розділу: «WAITLIST-001-S11…S16».
- [ ] **Step 5: `docs/verification/manual.md`** — процедура з якорем `waitlist-price-live` (за зразком `waitlist-live`, але **з основної теки на `main`**, щоб Worker мав стару дату редакції): тимчасово `ALLOWED_ORIGINS` з `http://localhost:8000`, `wrangler deploy`; збірка сайту з гілки PR у `C:\tmp\wl-site`, `python -m http.server 8000`; відкрити `http://localhost:8000/paid.html?utm_source=reddit` кілька разів — видно то `$19`, то `$29`, ніколи обидві й ніколи «Ціну буде оголошено»; записатися → `#waitlist-ok` без ціни; у D1 рядок з `variant` тієї ціни, що була на екрані, `signup_counts` `reddit | <варіант> | uk` +1; те саме на `en/paid.html` з `$39`/`$49`; з вимкненим JavaScript — «Ціну буде оголошено»; прибрати тестові рядки й зменшити лічильники; `git restore workers/waitlist/wrangler.toml`, `wrangler deploy`. Це повтор WAITLIST-001-S08 для сторінки з ціною, тому нового сценарію немає: процедуру `waitlist-price-live` додати підрозділом у кінці розділу `waitlist-live` (власний якір), `traceability.json` S08 не змінюється.
- [ ] **Step 6: Журнал виконання** — рядок про PR 2 під записом 04.12.2026 про #408.
- [ ] **Step 7:** `python scripts/check_site.py` → без помилок; `check_docs.py` → «узгоджені»; `python scripts/build_site.py --out C:\tmp\scratch\site-408` і перегляд `paid.html` обома мовами в браузері (текст, без рівня 2, блок ціни з однією видимою ціною).
- [ ] **Step 8: Commit** `docs(site): сторінка paid під позиціонування A і нова редакція «Приватності» (#408)`.

### Task 4: Прогін і передача

- [ ] **Step 1:** `C:\Projects\text-generator\.venv\Scripts\python.exe scripts/verify.py` на чистому дереві (нічого не комітити під час прогону) → `passed`; записати коміт і passed/failed/errors/skipped для опису PR, `docs/STATUS.md` не комітити.
- [ ] **Step 2:** Фінальне рев'ю гілки, cross-review (`detent cross-review --author claude`), PR на `main` з «Closes #408», маркером, кроками власника (перевірка `waitlist-price-live` до злиття; після злиття — `deploy` з `main`, `UPDATE` вікна, старт тесту) і оновленими сторінками сайту uk/en.
