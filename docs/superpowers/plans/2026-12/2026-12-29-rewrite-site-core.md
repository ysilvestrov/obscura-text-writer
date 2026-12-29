# Ghost Rewrite, PR 1: сторінка — план

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Виконання — у цій сесії: чотири залежні задачі зі спільними інтерфейсами.

**Мета:** сторінка `rewrite.obscurawriter.com`, готова до публікації однією командою.

**Архітектура:** статичні файли в `workers/rewrite/src` і спільні `ghost-session.js`, `ghost-blocks.js`, `site.js` збираються Python-скриптом у `workers/rewrite/dist`; Cloudflare Worker без коду віддає `dist` із заголовками `_headers`.

**Стек:** JS-модулі без залежностей, Python stdlib, Playwright, wrangler 4.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-29-rewrite-site-design.md`

Мітка каналу (PR 2) і посилання з довідки (PR 3) мають окремі короткі плани після цього PR.

## Обмеження для всіх задач

- Спільні файли Obscura не змінюються, копій у репозиторії немає.
- Поріг довгого абзацу 400, найменша частина 160 кодових точок.
- CSP дослівно зі спеки; без вбудованих скриптів і стилів; текст користувача лише через `value`/`textContent`.
- Сторінка не згадує детекторів ШІ.
- Назва «Ghost Rewrite»; «Перепишіть текст своїми словами» / “Rewrite it in your own words”.

## На що дивитися під час рев'ю

- Сховище заповнилося посеред роботи: попередження один раз, робота триває (задача 3).
- Повторне Ctrl+Enter від затиснутої клавіші не перестрибує блоків (задача 3).
- Розділювач або заголовок усередині довгого абзацу без порожніх рядків (задача 1).
- Збережений запис чужої форми не ламає старту (задачі 1, 3).
- Текст лише з розділювачів: пояснення замість порожнього режиму (задача 3).

## Задача 1: поділ, склеювання, збіг

**Файли:** `workers/rewrite/src/prepare.js`, `workers/rewrite/src/overlap.js`, `tests/fixtures/ghost_overlap.json`, `tests/web/js/rewrite_site.mjs`, `tests/authoring/test_ghost.py`, `tests/test_rewrite_site.py`.

**Дає:**
- `prepare(text) -> {text, pieces: string[], joins: string[]}`; `joins[i]` — чим частина `i` відділена від попередньої: `'\n\n' | '\n' | ' '`.
- `createRewrite(text) -> session`: сеанс `createSession` плюс `input`, `joins` (по одному на блок), `done: false`.
- `resultText(session) -> string`, `saveRewrite(storage, session) -> boolean`, `loadRewrite(storage) -> session | null`, `dropRewrite(storage)`, `storageWorks(storage) -> boolean`.
- `overlap4gram(author, draft) -> number | null`.

- [ ] Тести: п'ять форм із проби 1 з точними довжинами; склеювання без змін дає вхідний текст; розділювач і заголовок у довгому абзаці; пропуск між двома блоками бере найсильніше з'єднання; `null`-сховище → `storageWorks === false`; зіпсовані `joins` → `null`.
- [ ] Спільні вектори збігу: коротший за 4 токени → `null`; короткий оригінал → 0; повний збіг → 1; 1 із 3 → 0.3333; апострофи `’`/`ʼ`/`'` рівні.
- [ ] Переконатися, що тести падають; реалізувати; прогнати; закомітити.

## Задача 2: збірка й конфіг

**Файли:** `scripts/build_rewrite.py`, `workers/rewrite/wrangler.toml`, `workers/rewrite/src/{page.html,404.html,strings.json,_headers,rewrite.css}`, `tests/test_rewrite_site.py`.

**Дає:** `build(root: Path, out: Path) -> list[str]`; CLI `python scripts/build_rewrite.py [--out DIR]`, типово `workers/rewrite/dist`; згенерований `strings.js` (`export default {uk, en}`).

- [ ] Тести: спільні файли побайтово дорівнюють джерелам; дві збірки однакові; різні ключі мов — `ValueError`; невідомий ключ шаблону — `ValueError`; зайвий файл у `dist` — `ValueError` з його назвою (збірка нічого не видаляє); CSP дорівнює рядку зі спеки; немає вбудованих скриптів і стилів; canonical і hreflang; конфіг без `main`.
- [ ] Реалізувати; прогнати; `wrangler deploy --dry-run`; закомітити.

## Задача 3: екрани

**Файли:** `workers/rewrite/src/rewrite.js`, `frontend/playwright.rewrite.config.mjs`, `tests/web/rewrite/server.mjs`, `tests/web/rewrite/rewrite.spec.mjs`.

**Споживає:** усе із задач 1–2 і `ghost-session.js`. Тестовий сервер віддає зібраний `dist` із заголовками з `_headers`.

- [ ] Тести: повний прохід і точний результат та статистика; проблиск клавішею, кнопкою й перерваний `blur` за керованим годинником; дві заблоковані вставки; пропуск із підтвердженням; перезавантаження посередині й на результаті; заміна незавершеного; скасування повертає текст; немає сховища; повне сховище; буфер недоступний; 360 px без горизонтального прокручування; жодного запиту після завантаження; англійська сторінка.
- [ ] Реалізувати; прогнати desktop і mobile; переглянути знімки; закомітити.

## Задача 4: SPEC і документація

**Файли:** `docs/spec-sections/REWRITE-SITE.md`, `SPEC.MD`, `docs/verification/traceability/REWRITE-SITE.json`, `docs/verification/manual.md`, `docs/rewrite-site.md`, `PLAN.md`.

- [ ] Розділ SPEC зі сценаріями, трасування, процедура браузерних тестів і перевірки наживо, інструкція публікації, рядок O-27.
- [ ] `check_docs.py`; повний гейт; перевірка іншою моделлю; PR.
