# Бібліотека Obscura, PR 2а — ядро сервера й автодеплой: план реалізації

> **Для агентних виконавців:** ОБОВ'ЯЗКОВИЙ ПІДСКІЛ: superpowers:subagent-driven-development (рекомендовано) або superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** у репозиторії `ysilvestrov/obscura-library` з'являється сервіс на Node 24, що приймає, замінює й знімає пакети публікації та зберігає їх у SQLite з файлами за вмістом. Кожне злиття в `main` CI перетворює на артефакт, а таймер на VPS розгортає його з відкатом.

**Архітектура:** HTTP-сервер на Hono (`@hono/node-server`) слухає `127.0.0.1:8789`. Сховище: `node:sqlite` (WAL, FTS5) і каталог `files/` з іменами `<sha256>.<ext>`. Деплой — перенесення механізму `ysilvestrov/opds-proxy` (артефакт із точним SHA, `releases/<sha>`, симлінк `current`, автомат станів, `PAUSED`, flock, фіксований помічник і sudoers), але без скидання даних під час відкату.

**Стек:** Node 24 (CI фіксує `24.24.0`, як на сервері), TypeScript, Hono, zod, vitest. Нативних модулів немає.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-16-obscura-library-design.md` у репозиторії `ysilvestrov/obscura-text-writer`, розділ «Частина 2». Задача 1 переносить його в `spec.md` сервера як вихідну точку.

**Нарізка.** Частина 2 спеки йде двома планами, як вимагає `detent-pr-slicing`. Цей план — ядро: каркас, сховище, API публікації, CI і деплой. Плану з самим сайтом (каталог, пошук, фільтри, читалка, вікові ворота, robots/sitemap, вигляд) ще немає. Його пишуть після наскрізного рев'ю цього ядра, і він стане PR 2б. Окремий PR 2а потрібен, щоб автодеплой запрацював раніше, як просив власник: після злиття 2а власник виконує `bootstrap.sh`, і наступні злиття вже розгортаються самі.

**Виконання:** subagent-driven. Задачі 2–4 пов'язані інтерфейсами й мають рев'ю після кожної, тож це не inline.

**Робоче місце:** клон `C:\Projects\obscura-library` (окремий репозиторій, не worktree Obscura), гілка `claude/server-core` від `main` (у `main` лише README і `.gitignore` з GitHub). PR — проти `main`.

## Глобальні обмеження

- Слухає лише `127.0.0.1`, порт `8789`.
- Node `>=24 <25`; CI і перевірка в артефакті — Node `24.24.0`; жодних нативних модулів (SQLite — `node:sqlite`).
- Сховище `/var/lib/obscura-library/`: `library.db` (SQLite, WAL) і `files/<sha256>.{epub,pdf,jpg,png}`.
- `PUT /api/books/{edition_id}` — `multipart/form-data`, `Authorization: Bearer <token>`; поля `manifest` (JSON, `schema: 1`), `epub`, `pdf`, `cover`.
- Перевірки: токен за сталий час; `edition_id` як UUID; ліміт тіла 32 МБ; схема маніфесту; sha256 і розмір кожного файлу; EPUB — zip із записом `mimetype` = `application/epub+zip`; PDF починається з `%PDF-`; обкладинка — PNG або JPEG.
- Публікації й зняття проходять під одним замком процесу, строго по черзі. Файли пишуться в тимчасові імена з перейменуванням. Рядки книжки замінюються в одній транзакції. Файли без посилань прибираються після коміту, ще під замком.
- Відповідь: `{url, updated_at, package_sha256}`. Повтор того самого пакета ідемпотентний. `DELETE /api/books/{edition_id}` повертає 204, а для невідомої книжки 404.
- Ендпоінт публікації: 10 запитів на хвилину; невдалі спроби логуються без значення токена.
- Таблиці: `books`, `authors`, `book_authors`, `book_genres`, `sections`, `search` (FTS5, `tokenize='unicode61 remove_diacritics 2'`) — колонки за спекою.
- Майбутнє: `books.publisher_id` (у MVP — `owner`) і `books.state` (у MVP — `published`); маніфест приймає необов'язкове `ai_share` і не відкидає його.
- Схема мігрує лише вперед і сумісно (додавання колонок і таблиць), бо відкат не чистить даних.
- Деплой: CI-завдання `test`, `typecheck`, `build`, `package`; артефакт `obscura-library-release-<sha>`; користувачі `obscura-library` і `obscura-library-deploy`; `/opt/obscura-library/releases/<sha>` і симлінк `current`; `/etc/obscura-library/{runtime,deploy}.env` (0600); `obscura-library.service` (`MemoryHigh=256M`, `MemoryMax=384M`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/obscura-library`), `obscura-library-deploy.service` і `.timer` (5 хв); фіксований помічник керування й sudoers; `bootstrap.sh --dry-run|--apply`; `deploy/README.md`.
- Антиціль: збій чи деплой бібліотеки не зачіпає WBB, OPDS та інші сервіси хоста. `bootstrap.sh` не вмикає й не запускає одиниць і не чіпає тунель.

## Фокус рев'ю

1. Тіло понад 32 МБ або без `Content-Length`: сервер відповідає 413 і не тримає в пам'яті більше за ліміт. Тест — у задачі 3.
2. Дві книжки з однією обкладинкою (той самий sha): зняття однієї не видаляє файл другої. Тест — у задачі 2.
3. Дві паралельні публікації тієї самої книжки: обидві завершуються, у базі лишається рівно один набір рядків, і жоден файл, на який посилаються, не зник. Тест — у задачі 3.
4. Збій посеред публікації (наприклад, sha не збігся з маніфестом): попередня версія книжки лишається цілою, а тимчасових файлів не залишається. Тест — у задачі 3.
5. Відкат після міграції вперед: попередній реліз стартує на базі з новою колонкою. Тест — у задачі 2.

---

## Структура файлів

```
package.json, package-lock.json, tsconfig.json, tsconfig.build.json, vitest.config.ts
AGENTS.md                       правила для агентів (за зразком opds-proxy, коротко)
spec.md                         вимоги сервера (перенесено зі спеки, Частина 2)
src/index.ts                    старт: конфіг → БД → app → serve(127.0.0.1)
src/config.ts                   читання й перевірка env
src/app.ts                      createApp(deps): маршрути /health, /api/books
src/storage/db.ts               openDb(path), міграції, schemaVersion
src/storage/files.ts            FileStore: put(tmp→rename), has, path, gc(referenced)
src/storage/books.ts            replaceBook(tx, manifest, files), deleteBook, referencedShas
src/publish/manifest.ts         zod-схема маніфесту, packageSha256
src/publish/validate-files.ts   перевірки sha/розміру/сигнатур
src/publish/lock.ts             Mutex (один на процес)
src/publish/rate-limit.ts       фіксоване вікно 10/хв
src/publish/routes.ts           PUT/DELETE /api/books/:id
scripts/package-release.mjs, artifact.mjs, autodeploy.mjs, observe.mjs, run-deploy.mjs, safe-extract.py
deploy/obscura-library.service, obscura-library-deploy.service, obscura-library-deploy.timer
deploy/sudoers, deploy/control-helper.sh, deploy/bootstrap.sh
deploy/runtime.env.example, deploy/deploy.env.example, deploy/README.md
.github/workflows/ci.yml
test/**/*.test.ts, test/deploy/*.test.mjs
```

---

### Задача 1: Каркас, конфіг, `/health`, CI і проба FTS5 на Node 24

**Файли:**
- Створити: `package.json`, `tsconfig.json`, `tsconfig.build.json`, `vitest.config.ts`, `AGENTS.md`, `spec.md`, `src/config.ts`, `src/app.ts`, `src/index.ts`, `.github/workflows/ci.yml`, `.env.example`
- Тести: `test/config.test.ts`, `test/health.test.ts`, `test/fts5.test.ts`

**Інтерфейси:**
- Створює:
  - `loadConfig(env: NodeJS.ProcessEnv): Config`, де `Config = {host: '127.0.0.1', port: number, dataDir: string, publishToken: string, ageSecret: string, publicBaseUrl: string, releaseSha: string | null}`;
  - `createApp(deps: AppDeps): Hono`, де `AppDeps = {config: Config, db: DatabaseSync | null, now(): Date}` (задача 2 замінить `db` на обов'язковий);
  - `GET /health` → `200 {status: 'ok', sha: config.releaseSha}`.

- [ ] **Крок 1: напиши тести, що падають.**
  - `test/config.test.ts`:
    - `loadConfig` з повним набором (`PORT=8789`, `DATA_DIR=/var/lib/obscura-library`, `PUBLISH_TOKEN` з 64 hex, `AGE_SECRET` з 64 hex, `PUBLIC_BASE_URL=https://obscurabooks.com`) повертає `host === '127.0.0.1'` і `port === 8789`;
    - без `PUBLISH_TOKEN` кидає `Error('PUBLISH_TOKEN must be at least 32 characters')`; те саме для `AGE_SECRET` з 31 символу;
    - `PORT=abc` кидає `Error('PORT must be an integer 1..65535')`;
    - `HOST` з env ігнорується, хост завжди `127.0.0.1`;
    - `releaseSha` береться з `RELEASE_SHA`, якщо це 40 hex, інакше `null`.
  - `test/health.test.ts`: `app.request('/health')` дає 200 і `{status:'ok', sha:'a'.repeat(40)}` при `releaseSha='a'.repeat(40)`.
  - `test/fts5.test.ts`: `new DatabaseSync(':memory:')`, потім `create virtual table t using fts5(x, tokenize='unicode61 remove_diacritics 2')`, вставка `'Відьма прийшла до міста'`. Тоді `select x from t where t match 'міста'` повертає рівно `[{x:'Відьма прийшла до міста'}]`, а `match 'міс*'` — той самий рядок.

- [ ] **Крок 2:** `npx vitest run` — тести падають, бо модулів ще немає.

- [ ] **Крок 3: реалізація.**
  - `package.json`:
    - `"type": "module"`, `"engines": {"node": ">=24 <25"}`;
    - скрипти `test` (`vitest run`), `typecheck` (`tsc --noEmit`), `build` (`tsc -p tsconfig.build.json`), `start` (`node dist/index.js`);
    - залежності `hono`, `@hono/node-server`, `zod`, `pino`; dev-залежності `typescript`, `vitest`, `@types/node@^24`.
  - `src/index.ts`:
    - `RELEASE_SHA` читає з `release.json` поруч із `dist/`, якщо файл є (його пише package-release);
    - запускає `serve({fetch: app.fetch, hostname: '127.0.0.1', port})`;
    - на SIGTERM закриває сервер і БД.
  - `spec.md`: перенеси «Частину 2» спеки (Ukrainian). У шапку додай посилання на вихідний дизайн і вимоги з ID `SERVER-001` (сховище), `PUBLISH-001` (пакет), `PUBLISH-002` (зняття), `DEPLOY-001` (артефакт), `DEPLOY-002` (автомат станів).
  - `ci.yml` за зразком `opds-proxy/.github/workflows/ci.yml`:
    - `node-version: "24.24.0"`;
    - `on: push` (`main`) і `pull_request`;
    - пакування тільки на push у `main`, ім'я артефакту `obscura-library-release-${{ github.sha }}`;
    - кроки `bash -n` і `systemd-analyze verify` додає задача 4.

- [ ] **Крок 4:** `npm test && npm run typecheck && npm run build` — усе зелене.

- [ ] **Крок 5: коміт.** `feat: каркас сервера бібліотеки, /health, CI, проба FTS5 на Node 24`

---

### Задача 2: Сховище — схема, міграції, файли за вмістом

**Файли:**
- Створити: `src/storage/db.ts`, `src/storage/files.ts`, `src/storage/books.ts`
- Змінити: `src/app.ts` (`db` обов'язковий), `src/index.ts`
- Тести: `test/storage/db.test.ts`, `test/storage/files.test.ts`, `test/storage/books.test.ts`

**Інтерфейси:**
- Використовує: `Config.dataDir` із задачі 1.
- Створює:
  - `openDb(path: string): DatabaseSync` — вмикає `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000` і застосовує міграції;
  - `SCHEMA_VERSION = 1`; таблиця `schema_migrations(version integer primary key, applied_at text)`;
  - `class FileStore(dir)`:
    - `put(bytes: Uint8Array, sha256: string, ext: 'epub'|'pdf'|'jpg'|'png'): Promise<void>` — пише `.<sha>.<rand>.tmp`, робить fsync і `rename`; якщо файл уже є, нічого не робить;
    - `path(sha, ext)`, `has(sha, ext)`;
    - `gc(referenced: Set<string>): Promise<string[]>` — видаляє файли `<sha>.<ext>` поза множиною й осиротілі `*.tmp`, повертає видалені імена;
  - `replaceBook(db, m: Manifest, packageSha: string, now: Date): {publishedAt: string, updatedAt: string}` — в одній транзакції;
  - `deleteBook(db, editionId): boolean`;
  - `referencedFiles(db): Set<string>` — імена `<sha>.<ext>` з `books.{cover_sha, epub_sha, pdf_sha}`.
- Колонки таблиць — точно за спекою («Сховище»). Додатково:
  - `books.cover_ext` (`jpg`/`png`);
  - `book_authors(edition_id, position, author_id)`;
  - `authors(id integer pk, slug unique, display_name)`. `slug` — транслітерація uk→lat за Кабміном-2010 у нижньому регістрі через `-`; при зіткненні додається `-2`, `-3`;
  - `book_genres(edition_id, code, label_uk, label_en)`;
  - `sections(edition_id, part_position, part_title, position, title, body_json)`, де `position` наскрізний по книжці, починаючи з 1;
  - `search` (FTS5 `title, annotation, authors, body`, `edition_id UNINDEXED`).
- `published_at` при заміні не змінюється, `updated_at` — `now`.

- [ ] **Крок 1: напиши тести, що падають.**
  - `db.test.ts`:
    - на новій базі `schema_migrations` містить рівно `[1]`, а `pragma journal_mode` — `'wal'`;
    - повторний `openDb` на тій самій базі не додає рядків;
    - **(Фокус 5)** база, де вручну додано колонку `books.extra text` (імітація майбутньої міграції), відкривається `openDb`; `select edition_id from books` працює, кількість рядків та сама.
  - `files.test.ts`:
    - `put` двічі тих самих байтів лишає рівно один файл `<sha>.pdf`, а в каталозі немає `.tmp`;
    - `gc(new Set(['a…a.pdf']))` видаляє `b…b.pdf` і `.x.tmp` та повертає рівно `['.x.tmp', 'b…b.pdf']` (відсортовано).
  - `books.test.ts` (маніфест-фікстура `test/fixtures/manifest.ts`: 2 автори, 2 жанри, 2 частини по 2 розділи):
    - після `replaceBook` у `sections` рівно 4 рядки з `position` `1..4`; `part_title` частини 2 — `'Частина друга'`; `book_authors` — у порядку маніфесту;
    - повторний `replaceBook` з іншою назвою лишає 4 розділи (не 8), `published_at` перший, `updated_at` новий;
    - пошук `select edition_id from search where search match 'відьм*'` знаходить книжку за словом із тексту розділу;
    - `deleteBook` повертає `true`, після нього `books`, `sections`, `book_authors`, `book_genres`, `search` для книжки порожні; повторний виклик повертає `false`;
    - **(Фокус 2)** дві книжки з тим самим `cover_sha`: після `deleteBook` першої `referencedFiles` усе ще містить `<cover_sha>.jpg`.

- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація. `body_json` — JSON-рядок `paragraphs` з маніфесту як є. Текст для FTS — конкатенація `text` усіх ранів через пробіл, абзаци через `\n`.
- [ ] **Крок 4:** `npm test && npm run typecheck` — зелене.
- [ ] **Крок 5: коміт.** `feat(storage): схема бібліотеки, міграції вперед, файли за вмістом`

---

### Задача 3: API публікації — PUT і DELETE `/api/books/:id`

**Файли:**
- Створити: `src/publish/manifest.ts`, `src/publish/validate-files.ts`, `src/publish/lock.ts`, `src/publish/rate-limit.ts`, `src/publish/routes.ts`
- Змінити: `src/app.ts` (підключити маршрути; `AppDeps` отримує `files: FileStore`)
- Тести: `test/publish/manifest.test.ts`, `test/publish/validate-files.test.ts`, `test/publish/routes.test.ts`, фікстури `test/fixtures/{min.epub,min.pdf,cover.png,cover.jpg}` (найменші валідні, створені скриптом `test/fixtures/make.mjs`, закомічені)

**Інтерфейси:**
- Використовує: `replaceBook`, `deleteBook`, `referencedFiles`, `FileStore` із задачі 2.
- Створює:
  - `ManifestSchema` (zod):
    - `schema: z.literal(1)`, `title` (1..300), `language` (`uk`|`en`|…, BCP47 до 8 символів), `annotation` (≤ 5000);
    - `authors: [{display_name}]` (1..20);
    - `genres: [{code, label_uk, label_en}]` (0..10);
    - `age_rating: '0+'|'16+'|'18+'`, `ai_involvement: 'manual'|'assisted'|'generated'|'unknown'`, `ai_share?: unknown`;
    - `cycle_title?`, `cycle_number?: int ≥1`;
    - `word_count: int ≥0`;
    - `parts: [{title?: string, sections: [{title, paragraphs: [[{text, bold?, italic?}]]}]}]` (≥1 частина, ≥1 розділ загалом);
    - `files: {epub, pdf, cover: {sha256: /^[a-f0-9]{64}$/, size: int >0}}`;
    - невідомі ключі верхнього рівня, крім `ai_share`, відкидаються (`strict`).
  - `packageSha256(manifestBytes: Uint8Array): string` — sha256 байтів поля `manifest`, як їх отримано (маніфест уже містить sha256 усіх файлів, тож покриває пакет). Це канонічне визначення для PR 3: Obscura рахує sha256 тих самих байтів, які надсилає.
  - `fileKind(bytes): 'epub'|'pdf'|'png'|'jpg'|null`:
    - EPUB: перші 4 байти `PK\x03\x04`, ім'я першого запису `mimetype`, вміст `application/epub+zip` (за специфікацією OCF він перший і без стиснення);
    - PDF: `%PDF-`;
    - PNG: сигнатура `89 50 4E 47 0D 0A 1A 0A`;
    - JPEG: `FF D8 FF`.
  - `class Mutex { run<T>(fn: () => Promise<T>): Promise<T> }`.
  - `RateLimit(limit=10, windowMs=60000, now)`: `hit(): boolean` — фіксоване вікно, одне на процес (публікатор один).
- Порядок обробки PUT:
  1. rate-limit → 429;
  2. `Authorization` (`timingSafeEqual` по sha256 обох значень) → 401;
  3. UUID у шляху (`/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/` після `toLowerCase`, в базі — нижній регістр) → 400;
  4. `bodyLimit` 32 МБ (`hono/body-limit`, рахує потік, а не лише `Content-Length`) → 413;
  5. multipart → маніфест → 400 `{error:'manifest', issues}`;
  6. sha і розмір кожного файлу проти маніфесту, `fileKind` (`cover` — `png` або `jpg`) → 422 `{error:'file', field}`;
  7. під Mutex: якщо `books.package_sha256` уже дорівнює обчисленому — 200 з наявними `updated_at`, без запису; інакше `FileStore.put` × 3 → `replaceBook` → `gc(referencedFiles)` → 200.
- Відповідь: `{url: <publicBaseUrl>/books/<id>, updated_at, package_sha256}`. Нова книжка — 201, заміна чи повтор — 200.
- DELETE: rate-limit → токен → UUID → Mutex(`deleteBook` → `gc`) → 204 або 404.
- Невдала автентифікація логується через pino як `{event:'publish_auth_failed', ip: cf-connecting-ip ?? remote}`, без заголовка.

- [ ] **Крок 1: напиши тести, що падають** (`routes.test.ts` через `app.request` з тимчасовим `dataDir`).
  - Нова книжка → 201; тіло дорівнює `{url:'https://obscurabooks.com/books/<id>', updated_at:<now ISO>, package_sha256:<sha256 байтів маніфесту>}`, файли на диску.
  - Той самий пакет удруге → 200, `updated_at` і `published_at` у `books` ті самі, що після першої публікації.
  - Без токена → 401. Хибний токен → 401, і в лозі рядок без значення токена: перевір, що захоплений лог не містить рядка токена.
  - `edition_id` `'not-a-uuid'` → 400. Верхній регістр UUID → 201, у `books` — нижній.
  - Тіло 32 МБ + 1 байт без `Content-Length` (потік) → 413 **(Фокус 1)**.
  - Маніфест з `schema: 2` → 400 з `error:'manifest'`. Маніфест з невідомим ключем `foo` → 400. З `ai_share: {model:0.3}` → 201.
  - sha `epub` не збігся → 422 `{error:'file', field:'epub'}`.
  - **(Фокус 4)** Попередньо опублікована книжка + невдалий пакет (sha `pdf` не збігся): назва в `books` стара, `referencedFiles` незмінні, у `files/` немає `.tmp`.
  - Обкладинка GIF → 422 `{field:'cover'}`.
  - **(Фокус 3)** Дві одночасні публікації однієї книжки з різними назвами (`Promise.all`): обидві 2xx; у `books` 1 рядок; у `sections` рівно стільки рядків, скільки в останньому маніфесті; кожне ім'я з `referencedFiles` існує на диску.
  - Заміна обкладинки (новий sha) → старий файл обкладинки видалено.
  - DELETE відомої → 204, файли книжки зникли. DELETE невідомої → 404.
  - 11-й запит за хвилину → 429; після зсуву `now` на 60 с → знову дозволено.
  - `manifest.test.ts` і `validate-files.test.ts`: межі (`title` 300/301, `authors` 0/1/21, EPUB з першим записом не `mimetype` → `null`, 4 байти `%PDF` без дефіса → `null`).
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** реалізація за порядком вище.
- [ ] **Крок 4:** `npm test && npm run typecheck && npm run build` — зелене.
- [ ] **Крок 5: коміт.** `feat(publish): PUT/DELETE /api/books з перевірками, замком і прибиранням файлів`

---

### Задача 4: Деплой — перенесення механізму opds-proxy

**Файли:**
- Створити: `scripts/{package-release.mjs,artifact.mjs,autodeploy.mjs,observe.mjs,run-deploy.mjs,safe-extract.py}`, `deploy/{obscura-library.service,obscura-library-deploy.service,obscura-library-deploy.timer,sudoers,control-helper.sh,bootstrap.sh,runtime.env.example,deploy.env.example,README.md}`
- Змінити: `.github/workflows/ci.yml` (пакування; `bash -n`; `systemd-analyze verify`; `python3 -m unittest` для `safe-extract`)
- Тести: `test/deploy/autodeploy.test.mjs`, `test/deploy/artifact.test.mjs`, `test/deploy/observe.test.mjs`, `tests/safe_extract_test.py`

**Інтерфейси:**
- Джерело — файли `ysilvestrov/opds-proxy` з тими самими іменами. Читай їх через `gh api repos/ysilvestrov/opds-proxy/contents/<path>` і переноси майже дослівно. Тести для них беруться з `opds-proxy/test` (знайди їх там) і адаптуються.
- Відмінності від джерела (єдині дозволені):
  - Імена: `searchfloor-opds` → `obscura-library`, `searchfloor-deploy` → `obscura-library-deploy`, `/var/lib/searchfloor-opds-deploy` → `/var/lib/obscura-library-deploy`, `/usr/local/lib/obscura-library`, `/usr/local/sbin/obscura-library-control`, `REPO = 'ysilvestrov/obscura-library'`, змінні `LIBRARY_WORKFLOW_ID`, `LIBRARY_GITHUB_TOKEN`.
  - **Без скидання даних.** У `deployCandidate` немає `resetCache`; у помічнику керування лише `restart` і `stop`; у sudoers лише ці дві команди. Рядок у шапці `autodeploy.mjs`: «відкат не чистить даних: схема library.db мігрує лише вперед сумісно».
  - **Перевірка готовності без облікових даних:** `observe` опитує `http://127.0.0.1:8789/health` і вимагає `status === 'ok'` та `sha === <кандидат>`. Тому `run-deploy.mjs` не вимагає `OPDS_USERNAME`/`OPDS_PASSWORD`.
  - `package-release.mjs`:
    - перевіряє рантайм командою `node -e "new (require('node:sqlite').DatabaseSync)(':memory:').exec(\"create virtual table t using fts5(x)\")"`, а не `better-sqlite3`;
    - пише `release.json` з `sha`, `nodeMajor: 24`, `platform`, `arch`, `libc`, `glibcVersion`, `nodeAbi`, `schemaVersion: 1`;
    - `cacheSchemaVersion` прибрати.
  - `obscura-library.service`:
    - `ExecStart=/usr/bin/node /opt/obscura-library/current/dist/index.js`, `EnvironmentFile=/etc/obscura-library/runtime.env`;
    - `ReadWritePaths=/var/lib/obscura-library`;
    - `MemoryHigh=256M`, `MemoryMax=384M`, `CPUQuota=50%`;
    - решта посилень — як у джерелі.
  - `bootstrap.sh`:
    - каталоги `/var/lib/obscura-library` (0700, `obscura-library`) і `/var/lib/obscura-library/files` (0700);
    - без прототипних каталогів і одиниць;
    - як у джерелі, нічого не вмикає й не запускає, тунель не чіпає;
    - наявні env-файли не перезаписує.
  - `runtime.env.example`:
    - `PORT=8789`, `DATA_DIR=/var/lib/obscura-library`, `PUBLIC_BASE_URL=https://obscurabooks.com`;
    - `PUBLISH_TOKEN=REPLACE_WITH_openssl_rand_hex_32`, `AGE_SECRET=REPLACE_WITH_openssl_rand_hex_32`.
  - `deploy.env.example`: `LIBRARY_WORKFLOW_ID=` з коментарем, як його дізнатися (`gh api repos/ysilvestrov/obscura-library/actions/workflows`), і `LIBRARY_GITHUB_TOKEN=` (fine-grained, Actions і Contents read).
- `deploy/README.md` — для власника, українською:
  1. bootstrap (dry-run → apply);
  2. env-файли й генерація секретів;
  3. маршрут тунелю `obscurabooks.com` → `http://127.0.0.1:8789` (Public Hostname у Zero Trust);
  4. перше розгортання (`systemctl start obscura-library-deploy.service`), перевірка `curl https://obscurabooks.com/health`;
  5. увімкнення `obscura-library.service` і таймера;
  6. пауза (`PAUSED`) і ручний відкат;
  7. журнали.

- [ ] **Крок 1:** перенеси тести джерела й адаптуй. Додай:
  - `autodeploy.test.mjs`: успішний деплой не викликає жодного ефекту, крім `stop`/`switchCurrent`/`restart`/`observe`/`prune`/`saveState`/`stage`/`main`/`approved`/`lock`/`unlock`/`paused`/`readState`. Перевіряй точним списком викликів; `resetCache` у залежностях відсутній;
  - для відкату: точна послідовність викликів `['saveState','stop','switchCurrent','restart','observe','saveState','prune']` після невдалого `observe` кандидата;
  - `observe.test.mjs`: `probe` з `sha` іншого релізу → `false`.
- [ ] **Крок 2:** тести падають.
- [ ] **Крок 3:** перенеси скрипти й `deploy/` з відмінностями вище; доповни `ci.yml`.
- [ ] **Крок 4:** `npm test && npm run typecheck && npm run build`, `bash -n deploy/*.sh`, `python3 -m unittest discover -s tests -p '*_test.py'`. `systemd-analyze verify` локально на Windows не запускається, його перевіряє CI. Push гілки, CI зелений.
- [ ] **Крок 5: коміт.** `feat(deploy): автодеплой за зразком opds-proxy без скидання даних`

---

## Після плану

- Наскрізне рев'ю ядра (фінальне рев'ю subagent-driven-development), потім перехресне рев'ю `npx -y @ysilvestrov/detent cross-review --author claude` з цього клону. Задача 1 підключає detent: `npx -y @ysilvestrov/detent install --claude`, потім `detent.json` з `language: uk`, `specFile: spec.md`, `gate: npm test && npm run typecheck && npm run build` і `tmpDir: tmp` (у `.gitignore`). PR проти `main`; зливає власник.
- Після злиття — ручні кроки власника з `deploy/README.md`.
- Далі — план 2б (сайт) від ядра, яким воно є, і висновків рев'ю.
