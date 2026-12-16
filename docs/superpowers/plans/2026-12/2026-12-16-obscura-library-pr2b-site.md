# Бібліотека Obscura, PR 2б — сайт для читачів: план реалізації

> **Для агентних виконавців:** ОБОВ'ЯЗКОВИЙ ПІДСКІЛ: superpowers:subagent-driven-development (рекомендовано) або superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** obscurabooks.com показує читачам каталог із фільтрами й пошуком, сторінки авторів, серій, жанрів і книжок, читалку розділів, віддає EPUB/PDF і обкладинки, тримає 16+/18+ за віковими воротами й індексується пошуковиками. Кожна сторінка підписана «Написано в Obscura».

**Архітектура:** сторінки рендерить той самий процес Hono через Hono JSX, який екранує текст за замовчуванням. Дані беруться з таблиць ядра (PR 2а). Запити зібрано в `src/site/queries.ts`, маршрути — у `src/site/*.tsx`. Статика (CSS, favicon) лежить у `public/` і копіюється збіркою в `dist/public/`, тож потрапляє в артефакт. Вікові ворота — підписаний HMAC cookie.

**Стек:** Node 24, TypeScript, Hono (JSX), `node:sqlite`, vitest. Нових залежностей немає.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-16-obscura-library-design.md`, «Частина 2» («Маршрути для читачів», «Вікові ворота», «Публічність», «Безпека»), і `spec.md` у `ysilvestrov/obscura-library`. Ядро, на якому стоїть план, — PR 2а (`ysilvestrov/obscura-library#1`, злито). Нотатки наскрізного рев'ю ядра для цього плану враховано нижче.

**Виконання:** subagent-driven. Задачі 2–6 стоять на макеті й запитах задачі 1–2 і мають рев'ю після кожної.

**Робоче місце:** `C:\Projects\obscura-library`, гілка `claude/site` від `main`. PR — проти `main`; після злиття автодеплой сам розгортає сайт.

## Глобальні обмеження

- Маршрути (точно за спекою):
  - `/` — каталог з фільтрами `?author=&genre=&age=&ai=&q=`, по 24 на сторінку;
  - `/authors`, `/authors/{slug}`, `/genres/{code}`;
  - `/series`, `/series/{slug}` і фільтр каталогу `?series=`; пошук `q` знаходить книжку й за назвою серії (поправка спеки 2026-12-16);
  - `/books/{edition_id}`;
  - `/books/{edition_id}/read/{n}`;
  - `/covers/{sha}.{ext}` — завжди відкриті;
  - `/files/{sha}.{ext}` — EPUB/PDF книжок 0+ з `Content-Disposition` за назвою книжки;
  - `/books/{edition_id}/download/{epub|pdf}` — лише з cookie воріт;
  - `/age?next=…`;
  - `/health` — уже є;
  - додатково: `/about`, `/robots.txt`, `/sitemap.xml`, статика `/static/*`.
- Шапка й підвал кожної сторінки містять «Написано в Obscura» з посиланням на `https://obscurawriter.com`. Інтерфейс лише українською. Сайт ніде не згадує магазин застосунків і рівні відвертості.
- Вікові ворота:
  - для книжок `16+`/`18+` сторінки читання й завантаження без cookie `age_ok=16|18` (підписаний HMAC, 1 рік, `SameSite=Lax`, `Secure`) перенаправляють на `/age`;
  - cookie `18` задовольняє і `16+`;
  - для книжки за воротами `/files/{sha}` відповідає 404, навіть якщо такий файл є.
- Кеш:
  - HTML — `Cache-Control: private, no-cache`;
  - обкладинки й `/files/…` — `public, max-age=86400`;
  - завантаження за воротами — `private, no-store`.
- Публічність:
  - `robots.txt` дозволяє каталог і сторінки книжок, а забороняє `/age`, сторінки читання 16+/18+ і завантаження за воротами;
  - `sitemap.xml` перелічує відкриті сторінки;
  - Open Graph: назва, обкладинка, анотація;
  - «Про сайт» має контакт і примітку про приватність: cookie лише для вікових воріт, без аналітики й без даних читачів;
  - каталог і сторінка книжки відкриті всім, і для 16+/18+ там видно позначку рейтингу, обкладинку й анотацію.
- Участь ШІ показується як заява автора: «Участь ШІ (за словами автора): …». Підписи: `manual` → «Власноруч», `assisted` → «З допомогою ШІ», `generated` → «Згенеровано ШІ», `unknown` → «Невідомо».
- Безпека:
  - суворий CSP `default-src 'self'; img-src 'self'; style-src 'self'; script-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'` — без inline-скриптів і inline-стилів;
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`;
  - усе з маніфесту виводиться як текст.
- Вигляд — за `DESIGN.md` Obscura:
  - токени кольорів, Georgia для заголовків і тексту, системний шрифт для керування;
  - бренд-іконка `favicon.svg` з Obscura (`src/storygen/web/static/favicon.svg` репозиторію `obscura-text-writer`);
  - без мережевих шрифтів і зовнішніх ресурсів; адаптивна верстка, читання на телефоні першочергове;
  - темна тема автоматична через `prefers-color-scheme`, як у сайті документації;
  - контраст не нижчий за 4.5:1 для тексту.
- Автори без книжок (ядро їх не видаляє) у списках не показуються; `/authors/{slug}` такого автора дає 404.
- Схема мігрує лише вперед і сумісно: міграція 2 тільки додає колонку `books.cycle_slug` і таблицю `series_search`; попередній реліз продовжує працювати на цій базі.
- Неочікувана помилка — JSON 500 з `app.onError` ядра. Для сторінок сайту — HTML-сторінка 404 і 500 в тому самому макеті.

## Фокус рев'ю

1. **Пошук.** `q` з лапками, `*`, `-`, `NEAR`, дужками, лише пробілами чи 500 символами не дає 500. Порожній запит показує весь каталог, а термін з префіксом знаходить книжку. Тест — у задачі 2.
2. **Екранування.** Назва, автор, анотація й текст розділу з `<script>alert(1)</script>` і `"><img src=x>` виходять екранованими в HTML і в атрибутах Open Graph. Тест — у задачі 4 (сторінка книжки й OG) і задачі 5 (читалка).
3. **Ворота.** Без cookie, з підробленим підписом, з `age_ok=16` для книжки 18+ або з cookie без підпису читання й завантаження перенаправляють на `/age`. `/files/{sha}` книжки 18+ дає 404. Тест — у задачі 5.
4. **Відкритий редирект.** `/age` з `next=//evil.com`, `https://evil.com`, `/\evil.com`, `javascript:…` або порожнім після підтвердження веде на `/`. Тест — у задачі 5.
5. **Спільні байти.** Однаковий файл належить книжці 0+ і книжці 18+: `/files/{sha}` віддає його з назвою книжки 0+. Тест — у задачі 4.
6. **Відкат під час серій.** Книжку опубліковано попереднім релізом (без `cycle_slug` і рядка в `series_search`); після старту нового релізу вона є на `/series/{slug}` і знаходиться пошуком за назвою серії. Тест — у задачі 3.

---

## Структура файлів

```
public/site.css, public/favicon.svg
scripts/copy-public.mjs            копіює public/ → dist/public/ (частина npm run build)
src/site/layout.tsx                Layout({title, description?, og?, noindex?, children})
src/site/headers.ts                middleware заголовків безпеки й кешу HTML
src/site/labels.ts                 AGE_LABELS, AI_LABELS
src/site/queries.ts                ftsQuery, listBooks, listAuthors, getAuthor, listGenres, getBook, getSection, sectionCount, fileOwner
src/site/age-gate.ts               signAge, readAge, safeNext
src/site/catalog.tsx               /, /authors, /authors/:slug, /genres/:code
src/site/series.tsx                /series, /series/:slug
src/storage/series.ts              міграція 2: cycle_slug, series_search; syncSeries(db)
src/site/book.tsx                  /books/:id, OG
src/site/files.ts                  /covers/:name, /files/:name, /books/:id/download/:fmt
src/site/reader.tsx                /books/:id/read/:n, /age
src/site/discovery.ts              /robots.txt, /sitemap.xml
src/site/pages.tsx                 /about, 404, 500
src/site/index.ts                  registerSite(app, deps)
test/site/*.test.ts(x), test/site/fixtures.ts (публікує книжки через API ядра)
```

---

### Задача 1: Макет, статика й заголовки

**Файли:**
- Створити: `public/site.css`, `public/favicon.svg`, `scripts/copy-public.mjs`, `src/site/layout.tsx`, `src/site/headers.ts`, `src/site/labels.ts`, `src/site/pages.tsx`, `src/site/index.ts`
- Змінити:
  - `tsconfig.json` і `tsconfig.build.json`: `"jsx": "react-jsx"`, `"jsxImportSource": "hono/jsx"`;
  - `package.json`: `build` = `tsc -p tsconfig.build.json && node scripts/copy-public.mjs`;
  - `src/app.ts`: викликати `registerSite(app, deps)` після publish-маршрутів;
  - `.github/workflows/ci.yml`: у `release-check` після розпакування `test -f dist/public/site.css && test -f dist/public/favicon.svg`;
  - `spec.md`: новий розділ `SITE-001`, макет і заголовки.
- Тести: `test/site/layout.test.tsx`, `test/site/headers.test.ts`, `test/site/static.test.ts`

**Інтерфейси:**
- `Layout(props: {title: string; description?: string; og?: {image?: string; url: string; type: 'website'|'book'}; noindex?: boolean; children})`. Виводить:
  - `<html lang="uk">`, `<title>{title} — Бібліотека Obscura</title>`;
  - `<link rel="stylesheet" href="/static/site.css">` і `<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">`;
  - шапку з брендом «Бібліотека Obscura» (посилання на `/`) і навігацією «Каталог», «Автори», «Серії», «Про сайт»;
  - підвал зі «Написано в Obscura» → `https://obscurawriter.com`;
  - `<meta name="robots" content="noindex">`, якщо `noindex`.
- `siteHeaders(): MiddlewareHandler` — додає CSP, `nosniff` і `Referrer-Policy` до всіх відповідей сайту, а `Cache-Control: private, no-cache` — до тих, що мають `Content-Type: text/html`.
- `AGE_LABELS = {'0+': '0+', '16+': '16+', '18+': '18+'}`, `AI_LABELS` — за глобальними обмеженнями.
- `GET /static/:name` віддає лише `site.css` і `favicon.svg` з `dist/public` (білий список, `public, max-age=86400`). Інші імена дають 404.
- `/about`: контакт `mailto:` із `CONTACT_EMAIL` (необов'язкова змінна в `Config`; без неї рядка контакту немає) і примітка про приватність дослівно: «Сайт використовує один cookie — лише щоб запам'ятати підтвердження віку. Аналітики немає, даних читачів не збираємо.»
- 404 і 500 сайту — HTML у `Layout` («Сторінку не знайдено» / «Щось пішло не так»). JSON-відповіді `/api/*` і `/health` лишаються як є.
- CSS — токени `DESIGN.md` як CSS-змінні в `:root`, темні значення в `@media (prefers-color-scheme: dark)`. Сітка карток `repeat(auto-fill, minmax(180px, 1fr))`; читалка — колонка до `42rem` шрифтом `writing`. Жодного `style=` в розмітці.

- [ ] **Крок 1: напиши тести, що падають.**
  - Рендер `Layout` з `title='<b>x</b>'` містить `&lt;b&gt;x&lt;/b&gt;` і не містить `<b>x</b>`.
  - Підвал має рівно одне посилання з текстом «Написано в Obscura» і `href="https://obscurawriter.com"`.
  - `GET /about` дає 200 з точними заголовками `Content-Security-Policy` (рядок з обмежень) і `Cache-Control: private, no-cache`, а тіло містить речення про приватність.
  - `GET /static/site.css` дає 200, `text/css` і `public, max-age=86400`. `GET /static/../package.json` і `GET /static/x.js` дають 404.
  - `GET /nope` — HTML 404 з «Сторінку не знайдено». `GET /health` усе ще JSON без CSP-залежних змін тіла.
  - Тест, що в `src/site/**` немає `style=` і `<script`: читання файлів з диска, точний порожній результат.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація. `favicon.svg` скопіюй байт у байт з `C:\Projects\text-generator\src\storygen\web\static\favicon.svg`.
- [ ] **Крок 4:** `npm test && npm run typecheck && npm run build`; `dist/public/site.css` існує.
- [ ] **Крок 5: коміт.** `feat(site): макет, статика, заголовки безпеки, «Про сайт»`

---

### Задача 2: Запити й каталог

**Файли:**
- Створити: `src/site/queries.ts`, `src/site/catalog.tsx`, `test/site/fixtures.ts`
- Тести: `test/site/queries.test.ts`, `test/site/catalog.test.tsx`

**Інтерфейси:**
- `ftsQuery(q: string): string | null`:
  - виділяє слова регулярним виразом `/[\p{L}\p{N}]+/gu`, бере перші 8, обрізає кожне до 40 символів;
  - повертає їх як `"слово"*`, з'єднані пробілом (AND у FTS5);
  - без слів повертає `null`.
- `BookCard = {editionId, title, authors: {slug, name}[], ageRating, aiInvolvement, coverUrl}`, де `coverUrl = /covers/<sha>.<ext>`.
- `listBooks(db, f: {author?: string; genre?: string; age?: '0+'|'16+'|'18+'; ai?: AiInvolvement; q?: string; page: number}): {items: BookCard[]; total: number}`:
  - порядок: з `q` — `bm25(search)`, без `q` — `published_at desc, edition_id`;
  - 24 на сторінку;
  - автори кожної книжки — у порядку `book_authors.position`.
  - Перевір, що `group_concat(... order by ...)` працює на SQLite з Node 24, або збирай авторів окремим запитом.
- `listAuthors(db): {slug, name, books: number}[]` — лише з ≥1 книжкою, за `name`.
- `getAuthor(db, slug)`: `{slug, name} | null` — `null`, якщо книжок немає.
- `listGenres(db): {code, label: string, books: number}[]`, де `label` — це `label_uk`.
- Фікстури `test/site/fixtures.ts`: `publish(app, overrides)` публікує через `PUT /api/books/:id` ядра з мінімальними EPUB/PDF/обкладинкою з `test/fixtures/` і повертає `editionId`. Тести сайту не пишуть у таблиці напряму.
- Маршрути:
  - `/`: форма фільтрів (GET; селекти автора, жанру, рейтингу, участі ШІ; поле пошуку), сітка карток, пагінація «← Попередня / Наступна →»;
  - невідомі значення `age`/`ai` ігноруються; `page` не ціле ≥1 → 400; `page` за межами (`> ceil(total/24)`, коли `total > 0`) → 404;
  - `/authors` — список з кількістю книжок;
  - `/authors/:slug` — книжки автора, 404 для невідомого чи автора без книжок;
  - `/genres/:code` — книжки жанру, 404 для порожнього; посилання на жанр кодується `encodeURIComponent`.

- [ ] **Крок 1: напиши тести, що падають.**
  - `ftsQuery('відьма "міст*" -NEAR(')` повертає `'"відьма"* "міст"* "NEAR"*'`; `ftsQuery('  ')` — `null`; з 10 слів лишаються перші 8; слово з 50 літер обрізається до 40.
  - **(Фокус 1)** `GET /?q=` з кожним із `'"'`, `'*'`, `'-'`, `'NEAR('`, `'(('`, `'a'.repeat(500)` дає 200. `q=відь` знаходить опубліковану «Відьму»; `q=відьма місто` знаходить лише книжку з обома словами.
  - 25 книжок: сторінка 1 має 24 картки й посилання «Наступна →» на `/?page=2`, сторінка 2 — 1 картку, `/?page=3` дає 404, `/?page=0` — 400.
  - `?age=18%2B` показує лише 18+, `?ai=generated` — лише `generated`; `?age=99` ігнорується (усі книжки).
  - Автор двох книжок має `books: 2`. Після зняття обох книжок `/authors` його не показує, а `/authors/<slug>` дає 404.
  - Картка книжки 18+ показує бейдж «18+».
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(site): каталог, пошук, фільтри, автори, жанри`

---

### Задача 3: Серії й пошук за серіями

**Файли:**
- Створити: `src/storage/series.ts`, `src/site/series.tsx`
- Змінити:
  - `src/storage/db.ts`: міграція 2;
  - `src/storage/books.ts`: `replaceBook` і `deleteBook` ведуть `cycle_slug` і `series_search`;
  - `src/index.ts`: `syncSeries(db)` після `openDb`;
  - `src/site/queries.ts`: фільтр `series`, `q` також за `series_search`; `listSeries`, `getSeries`;
  - `src/site/catalog.tsx`: селект «Серія» у формі фільтрів;
  - `spec.md`: SERVER-001 (міграція 2) і SITE-розділ серій.
- Тести: `test/storage/series.test.ts`, `test/site/series.test.tsx`; доповнити `test/storage/db.test.ts` (єдиний тест, що фіксує список міграцій, тепер `[1, 2]`)

**Інтерфейси:**
- Міграція 2 (лише додавання):
  ```sql
  alter table books add column cycle_slug text;
  create index books_cycle_slug on books (cycle_slug);
  create virtual table series_search using fts5 (cycle_title, edition_id unindexed, tokenize = 'unicode61 remove_diacritics 2');
  ```
- `seriesSlug(title: string): string` — та сама транслітерація, що `authorSlug` ядра, але без суфіксів `-2`, `-3`: однакова назва дає ту саму серію. Порожній результат дає `series`.
- `syncSeries(db): {updated: number}` — в одній транзакції:
  - для кожної книжки з `cycle_title` ставить `cycle_slug = seriesSlug(cycle_title)`, а без `cycle_title` — `null`;
  - перебудовує `series_search` з `books`.
  Повертає кількість змінених `cycle_slug`.
- `replaceBook` і `deleteBook` оновлюють `cycle_slug` і `series_search` у тій самій транзакції.
- `listSeries(db): {slug, title, authors: {slug, name}[], books: number}[]` — за `title`. `title` — назва з найраніше опублікованої книжки серії. Автори — об'єднання авторів книжок серії в порядку першої появи.
- `getSeries(db, slug) → {slug, title, books: (BookCard & {number: number | null})[]} | null`. Книжки за `cycle_number` (`null` в кінці), далі `published_at`.
- `listBooks` приймає `series?: string` (slug). `q` знаходить книжку, якщо `ftsQuery` збігається з `search` **або** з `series_search`. Порядок: спершу збіги в `search` за `bm25`, потім лише серійні за `published_at desc`.
- Маршрути:
  - `/series` — список серій з авторами й кількістю книжок;
  - `/series/:slug` — назва серії й книжки з номером («Книга 2»); невідомий slug → 404;
  - картка книжки в каталозі показує «Серія: <назва>, книга N», якщо серію задано.

- [ ] **Крок 1: напиши тести, що падають.**
  - `seriesSlug('Відьми Міста')` дорівнює `'vidmy-mista'`, а `seriesSlug('Відьми Міста')` для двох книжок — той самий slug (без суфікса). Значення записане вручну за КМУ-2010.
  - Міграція: після `openDb` у `books` є колонка `cycle_slug`, а таблиця `series_search` існує. Список міграцій `[1, 2]` фіксує лише `db.test.ts`.
  - **(Фокус 6)** Книжку вставлено так, як це робить попередній реліз: `replaceBook` з `cycle_slug` і `series_search`, очищеними після вставки, що імітує старий код. `syncSeries` повертає `{updated: 1}`, після чого книжка є в `getSeries` і знаходиться через `?q=` за словом із назви серії.
  - Три книжки серії «Відьми Міста» з номерами 2, 1 і без номера: `/series/vidmy-mista` показує їх у порядку 1, 2, без номера.
  - `/?series=vidmy-mista` показує лише книжки серії. `/?q=міста` знаходить книжку, в назві й тексті якої немає «міста», але є в назві серії.
  - Після зняття всіх книжок серії `/series/vidmy-mista` дає 404, а `/series` серію не показує.
  - **(Фокус 2)** Назва серії `<i>x</i>` екранується на `/series` і на картці.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(site): серії, сторінки серій і пошук за назвою серії`

---

### Задача 4: Сторінка книжки, обкладинки й файли

**Файли:**
- Створити: `src/site/book.tsx`, `src/site/files.ts`
- Змінити: `src/site/queries.ts` (`getBook`, `fileOwner`)
- Тести: `test/site/book.test.tsx`, `test/site/files.test.ts`

**Інтерфейси:**
- `getBook(db, id) → BookPage | null`. Поля:
  - картка;
  - `annotation`, `language`, `cycle`, `wordCount`, `genres`, `publishedAt`, `updatedAt`;
  - `epub {sha}`, `pdf {sha}`, `cover {sha, ext}`;
  - `toc: {position, title, partTitle?: string}[]`, де `partTitle` стоїть лише на першому розділі частини з назвою.
- `fileOwner(db, sha, kind: 'epub'|'pdf'): {title: string} | null`: назва книжки **0+**, що посилається на цей sha як на `epub_sha` чи `pdf_sha`; з кількох — найраніше опублікована. Книжки 16+/18+ не враховуються.
- `/books/:id`:
  - `id` у верхньому регістрі → 301 на нижній; невідомий → 404;
  - на сторінці: обкладинка (`alt` = назва), назва, автори (посилання), серія «Серія: <назва>, книга N» (посилання на `/series/<slug>`), жанри (посилання), бейдж рейтингу, «Участь ШІ (за словами автора): …», кількість слів, анотація (абзаци за `\n`), кнопка «Читати» на `/books/:id/read/1`, зміст;
  - EPUB і PDF: для 0+ — `/files/<sha>.epub|pdf`, для 16+/18+ — `/books/:id/download/epub|pdf`;
  - Open Graph: `og:title`, `og:description` (анотація, обрізана до 200 символів по межі слова з `…`), `og:image` = `<PUBLIC_BASE_URL>/covers/<sha>.<ext>`, `og:url`, `og:type=book`; плюс `<meta name="description">`.
- `/covers/:name`:
  - `name` = `<64 hex>.<jpg|png>`, інакше 404;
  - віддається, лише якщо обкладинка належить якійсь книжці;
  - `public, max-age=86400`, `image/jpeg|png`.
- `/files/:name`:
  - `<64 hex>.<epub|pdf>`;
  - віддається, лише якщо `fileOwner` не `null`, інакше 404 (**Фокус 5** і половина **Фокусу 3**);
  - `Content-Disposition: attachment; filename="<ASCII-заміна>.<ext>"; filename*=UTF-8''<percent-encoded назва>.<ext>`;
  - `public, max-age=86400`; `application/epub+zip` або `application/pdf`.
- `/books/:id/download/:fmt`:
  - для 0+ — 302 на `/files/<sha>.<ext>`;
  - для 16+/18+ ворота — заглушка `requireAge(c, rating)` з задачі 5. Тут поки завжди перенаправляє на `/age?next=…`; задача 5 замінює її справжньою перевіркою;
  - відповідь з файлом — `private, no-store` з тим самим `Content-Disposition`.
- Файли читаються з диска потоком (`createReadStream` → `Response`), а не цілком у пам'ять.

- [ ] **Крок 1: напиши тести, що падають.**
  - Сторінка книжки 0+ має `href="/files/<epub_sha>.epub"`; книжка 18+ — `href="/books/<id>/download/epub"` і не містить `/files/`.
  - **(Фокус 2)** Книжка з назвою `<script>alert(1)</script>` і анотацією `"><img src=x>`:
    - тіло не містить `<script>alert(1)</script>` і `<img src=x>`, натомість має їхні екрановані форми;
    - атрибут `content` у `og:title` має `&lt;script&gt;`.
  - Анотація з 300 символів дає `og:description` рівно до межі слова в межах 200 символів з `…` в кінці. Очікуване значення в тесті записане вручну.
  - `/books/<ID У ВЕРХНЬОМУ>` дає 301 з `Location` у нижньому регістрі; невідомий UUID — 404.
  - `/covers/<sha>.jpg` дає 200, точні байти фікстури й `public, max-age=86400`; `/covers/<інший sha>.jpg` — 404; `/covers/../x` — 404.
  - **(Фокус 5)** Книжки 0+ і 18+ з тими самими байтами EPUB: `/files/<sha>.epub` дає 200, а `filename*` містить закодовану назву книжки 0+. Після зняття книжки 0+ — 404.
  - `/files/<sha>.epub` для файла лише книжки 18+ дає 404.
  - Назва `Відьма: «Місто»` дає `filename*=UTF-8''%D0%92%D1%96%D0%B4%D1%8C%D0%BC%D0%B0%3A%20%C2%AB%D0%9C%D1%96%D1%81%D1%82%D0%BE%C2%BB.epub`. Очікуване значення записане вручну.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(site): сторінка книжки, Open Graph, обкладинки й файли`

---

### Задача 5: Вікові ворота й читалка

**Файли:**
- Створити: `src/site/age-gate.ts`, `src/site/reader.tsx`
- Змінити: `src/site/files.ts` (справжній `requireAge`), `src/site/queries.ts` (`getSection`, `sectionCount`)
- Тести: `test/site/age-gate.test.ts`, `test/site/reader.test.tsx`

**Інтерфейси:**
- `signAge(secret: string, level: 16|18): string` → `<level>.<hex HMAC-SHA256(secret, 'age_ok:' + level)>`.
- `readAge(secret, cookieValue: string | undefined): 0|16|18` — порівняння за сталий час. Будь-яке відхилення дає 0.
- `safeNext(next: string | undefined): string`:
  - приймає лише шлях, що починається з одного `/`, без `//` на початку, без `\`, без керівних символів і не довший за 512 символів;
  - інакше повертає `/`.
- `requireAge(c, rating): Response | null` — `null`, якщо `readAge ≥ потрібного` (16+ → 16, 18+ → 18); інакше 302 на `/age?next=<encodeURIComponent(шлях+query)>`.
- `GET /age`:
  - `noindex`; текст про вміст для дорослих;
  - дві форми `POST /age` з прихованими `level` (16 чи 18) і `next`, кнопки «Мені є 16» і «Мені є 18», посилання «Повернутися до каталогу».
- `POST /age`:
  - `level` ∈ {16, 18}, інакше 400;
  - ставить `Set-Cookie: age_ok=<signAge>; Max-Age=31536000; Path=/; HttpOnly; Secure; SameSite=Lax`;
  - 303 на `safeNext(next)`.
- `/books/:id/read/:n`:
  - `n` ціле в `1..sectionCount`, інакше 404;
  - для 16+/18+ спершу `requireAge`;
  - для 16+/18+ — `noindex`;
  - назва частини (`h2`) над першим розділом частини з назвою, назва розділу (`h3`);
  - абзаци `<p>` з ранами: `bold` → `<strong>`, `italic` → `<em>`, обидва — вкладені;
  - навігація «← Попередній», «Зміст» (на `/books/:id#toc`), «Наступний →» — без посилань за межами;
  - `<title>`: «<розділ> — <книжка>».

- [ ] **Крок 1: напиши тести, що падають.**
  - `signAge('s'.repeat(32), 16)` дорівнює значенню, записаному в тесті як константа. Обчисли його один раз `openssl dgst -sha256 -hmac` і встав.
  - **(Фокус 3)** Для книжки 18+ без cookie `/books/<id>/read/1` дає 302 на `/age?next=%2Fbooks%2F<id>%2Fread%2F1`. Перенаправлення є і з cookie `age_ok=18.<підпис іншим секретом>`, `age_ok=16.<правильний підпис 16>` і `age_ok=18` без підпису. З `age_ok=<signAge 18>` — 200. Для книжки 16+ cookie 16 дає 200.
  - `/books/<id>/download/epub` для 18+ з правильним cookie дає 200, `private, no-store` і точні байти. Без cookie — 302.
  - **(Фокус 4)** `POST /age` з `level=18` і `next` кожного з `//evil.com`, `https://evil.com`, `/\evil.com`, `javascript:alert(1)`, `''` дає 303 з `Location: /`. З `next=/books/<id>/read/2?x=1` — `Location` саме цей шлях. `level=17` дає 400.
  - `Set-Cookie` з POST дорівнює точному рядку з атрибутами.
  - Читалка книжки з двома частинами (друга — «Частина друга»): розділ 3 (перший у другій частині) має `<h2>Частина друга</h2>`, розділ 4 — не має. Ран `{text:'жирний', bold:true, italic:true}` рендериться як `<strong><em>жирний</em></strong>`.
  - **(Фокус 2)** Текст розділу `<script>x</script>` екранується.
  - `/read/0`, `/read/5` (при 4 розділах) і `/read/abc` дають 404. На `/read/1` немає «← Попередній», на `/read/4` немає «Наступний →».
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація.
- [ ] **Крок 4:** гейт зелений.
- [ ] **Крок 5: коміт.** `feat(site): вікові ворота з підписаним cookie й читалка розділів`

---

### Задача 6: robots, sitemap, наскрізна перевірка й спека

**Файли:**
- Створити: `src/site/discovery.ts`, `test/site/e2e.test.ts`
- Змінити: `spec.md` (розділи `SITE-001..SITE-004` для макета, каталогу, книжки й файлів, воріт і читалки, публічності; рядки «Заявка → доказ»)
- Тести: `test/site/discovery.test.ts`, `test/site/e2e.test.ts`

**Інтерфейси:**
- `/robots.txt` (`text/plain`, `public, max-age=3600`):
  ```
  User-agent: *
  Allow: /
  Disallow: /age
  Disallow: /books/*/download/
  Disallow: /books/<id>/read/     (рядок на кожну книжку 16+/18+, у порядку edition_id)
  Sitemap: <PUBLIC_BASE_URL>/sitemap.xml
  ```
- `/sitemap.xml` (`application/xml`):
  - `<url><loc>` для `/`, `/about`, `/authors`, `/series`, кожного автора з книжками, кожної серії, кожного жанру, кожної книжки (`<lastmod>` = дата `updated_at`), кожного розділу книжок 0+;
  - абсолютні адреси від `PUBLIC_BASE_URL`, XML-екранування.
- Рядки «Заявка → доказ» у `spec.md`:
  - «Читач підтвердив вік» — cookie з HMAC; доводить лише натискання кнопки; сила свідомо слабка (позначка, а не захист);
  - «Файл книжки за воротами не віддається відкрито» — `fileOwner` враховує лише 0+; кеш Cloudflare до доби після підвищення рейтингу;
  - «Участь ШІ» — показується як заява автора.

- [ ] **Крок 1: напиши тести, що падають.**
  - `robots.txt` з книжками 0+ і 18+ дорівнює точному тексту (`Disallow` для 18+ і лише для неї).
  - `sitemap.xml` для двох книжок (0+ з 4 розділами, 18+ з 2) містить рівно очікувану множину `<loc>`: 18+ без розділів, автори, серії й жанри.
  - **Наскрізний тест** (`e2e.test.ts`):
    - публікує 3 книжки через API (0+, 16+, 18+);
    - для кожної `<loc>` з `sitemap.xml` (без хоста) `GET` дає 200 з `Content-Type: text/html`;
    - кожен `href`, що починається з `/`, на сторінках `/` і `/books/<0+>` дає не 404 і не 500 (302 на `/age` допустимий лише для шляхів книжок 16+/18+; перевіряється точною множиною очікуваних 302);
    - після `DELETE` книжки 0+ її сторінка, читалка й `/files/<sha>.epub` дають 404.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація; оновлення `spec.md`.
- [ ] **Крок 4:** гейт зелений; `npm run build` і `node dist/index.js` локально з тимчасовим `DATA_DIR`. Ручна перевірка в браузері: `/`, сторінка книжки, читалка й `/age` на ширині 375 px і 1280 px, без помилок CSP у консолі. Скріншоти — у звіті, не в репозиторії.
- [ ] **Крок 5: коміт.** `feat(site): robots, sitemap, наскрізна перевірка, спека сайту`

---

## Після плану

- Фінальне рев'ю гілки, перехресне рев'ю `npx -y @ysilvestrov/detent cross-review --author claude`, PR проти `main`; зливає власник після зеленого CI.
- Після злиття таймер сам розгортає сайт. Перевірка — `https://obscurabooks.com/` у браузері.
- Далі — план PR 3 (кнопка «Опублікувати в бібліотеці» в Obscura). Вимоги до клієнта, які ядро вже зафіксувало:
  - `manifest` надсилається як файл-частина `application/json`;
  - `package_sha256` — sha256 її байтів;
  - необов'язкові поля без значення не надсилаються взагалі (не `null`);
  - 429 несе `Retry-After`.
