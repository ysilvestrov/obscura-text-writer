# Лічильник відкриттів сайту: план

> **Для виконавців:** ОБОВ'ЯЗКОВА ПІДНАВИЧКА: superpowers:executing-plans. Кроки позначено прапорцями (`- [ ]`).

**Мета:** рахувати відкриття головної й «Платної версії», показ форми й надсилання за каналом, без cookies та ідентифікаторів.

**Будова:** Worker списку очікування отримує `POST /visit` і дві таблиці D1. Новий `docs/site/visits.js` надсилає відкриття й ставить мітку каналу віджету Turnstile. Збирач підключає його на двох сторінках і пише у форму редакцію «Приватності».

**Технології:** Cloudflare Worker (ES-модуль без npm), D1, Python-збирач, `node --test`, pytest.

**Спека:** `docs/superpowers/specs/2027-01/2027-01-02-site-visit-counts-design.md`

Один план: три залежні задачі. Виконання — в одній сесії, бо інтерфейси задач тісно пов'язані; наприкінці крос-рев'ю гілки.

## Загальні обмеження

- Кроки відкриттів: `home`, `paid`, `form`. Стани надсилання: `ok`, `invalid`, `captcha`, `error`.
- Дата є лише у `visit_counts` (UTC, `YYYY-MM-DD`); у `submit_counts` її немає.
- Мітка для Turnstile — лише `^[a-z0-9_-]{1,32}$`.
- Ключ вимикача: `obscura.site.visits` = `off`.
- IP, `User-Agent` і `Referer` Worker у `/visit` не читає.
- Тексти «Приватності» — дослівно зі спеки.

## На що зважати

1. Мітка з пробілом чи кирилицею в адресі: форма має працювати (задача 2, `data-action = other`).
2. Сховище браузера недоступне: скрипт не падає, відкриття рахується (задача 2).
3. Лічильник у D1 лежить: запис у список однаково вдається (задача 1).
4. Стара відкрита сторінка надсилає форму без `edition`: стара редакція (задача 1).
5. Повернення з помилкою форми не рахується як нове відкриття (задача 2).

### Задача 1: Worker

**Файли:** `workers/waitlist/src/index.js`, `schema.sql`, `migrations/2027-01-visit-counts.sql` (новий), `wrangler.toml`; тести `workers/waitlist/test/index.test.mjs`, `tests/test_waitlist_worker.py`.

**Дає:** `POST /visit` з полями `step`, `lang`, `source` → 204; поля форми `edition`, `visits`; `normalizeEdition(raw, env)`, `normalizeVisitSource(raw, env)`; змінну `PRIVACY_EDITIONS`.

- [ ] Тести S22: кожен крок дає рядок `[day, step, source, lang]`; `site` лишається `site`, у формі `site` → `other`; невідомий крок → 400; відмови ті самі, що для `/`; збій D1 → 204 і `{visit:'error', error:'Error'}`; успіх не логується; Turnstile не викликано.
- [ ] Тести S23: чотири стани; повторна адреса → ще один `ok`; `visits=off` → нічого; відхилений запит → нічого; збій не змінює відповіді.
- [ ] Тести S26: значення зі списку; без поля, порожнє, невідоме → перша дата.
- [ ] Тест схеми: міграція й `schema.sql` дають ті самі таблиці; міграцію можна запустити двічі; SQL лічильників працює в SQLite.
- [ ] Реалізація; `python -m pytest -q tests/test_waitlist_worker.py` зелений; коміт.

### Задача 2: сайт

**Файли:** `docs/site/visits.js` (новий), `scripts/build_site.py`; тести `tests/web/js/site_visits.mjs` (новий), `tests/test_site_waitlist.py`.

**Бере:** `/visit`, `edition`, `visits` із задачі 1. **Дає:** `build_site.privacy_edition(root, manifest)`, `visits_script(manifest, lang, step)`.

- [ ] Тести S24 для кожної гілки `visits.js` за спекою.
- [ ] Тести S25: тег із `data-step="home"` на `index`, `data-step="paid"` на сторінці з формою; порядок `visits.js`, `waitlist.js`, `api.js` без `async`; на решті сторінок і без форми скрипта немає.
- [ ] Тести S26: поле `edition`; розбіжність дат або відсутня дата зупиняє збірку.
- [ ] Реалізація; `python -m pytest -q tests/test_site_waitlist.py tests/test_docs_site.py` зелений; коміт.

### Задача 3: «Приватність» і документація

**Файли:** `docs/site/{uk,en}/privacy.md`, `docs/site/sync.json`, `docs/spec-sections/WAITLIST-001.md`, `docs/spec-sections/DOCS-SITE.md`, `docs/verification/traceability/WAITLIST-001.json`, `docs/waitlist.md`, `docs/verification/manual.md`, `PLAN.md`.

- [ ] Нова редакція з текстами спеки; остання дата `PRIVACY_EDITIONS` дорівнює їй.
- [ ] Сценарії S22–S26, правки S03–S05; матриця; розгортання, запити, вимикач, жива перевірка.
- [ ] `python scripts/check_docs.py` і `python scripts/check_site.py` зелені; коміт.

Далі: справжня сторінка в браузері, гейт `detent.json`, крос-рев'ю гілки, PR.
