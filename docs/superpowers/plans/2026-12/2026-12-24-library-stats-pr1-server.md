# Статистика бібліотеки, PR 1 — сервер: план реалізації

> **Для агентних виконавців:** ОБОВ'ЯЗКОВИЙ ПІДСКІЛ: superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** obscurabooks.com рахує відкриття книжок і глав та завантаження за днями й джерелами й віддає підсумки за токеном публікації.

**Архітектура:** чисті правила джерела (`src/stats/source.ts`), запис лічильника (`src/stats/count.ts`), підсумки (`src/stats/queries.ts`) і маршрути (`src/stats/routes.ts`). Обробники сайту викликають лічильник після готової відповіді. Перевірка токена виноситься з `publish/routes.ts` у `src/publish/token.ts`, щоб вікно невдалих спроб було одне.

**Стек:** Node 24, TypeScript, Hono, `node:sqlite`, vitest. Нова залежність — `isbot` ^5.2.6.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-24-library-stats-design.md`, розділ «Сервер».

**Виконання:** executing-plans, у цій сесії: задачі послідовні й спираються на типи одна одної.

**Робоче місце:** `C:\Projects\obscura-library-stats`, гілка `claude/stats` від `origin/main`. Гейт: `npm test && npm run typecheck && npm run build`.

## Глобальні обмеження

- Міграція 3 лише додає; зовнішнього ключа в `daily_counts` немає; день — UTC.
- Мітки: `source` `^[a-z0-9][a-z0-9._-]{0,31}$`, `campaign` так само до 64 символів; хост `^[a-z0-9.-]{1,64}$`.
- Межа: 5000 рядків на день, далі `via=other` без джерела й кампанії.
- Помилка лічильника не змінює відповіді; у лозі лише `{event: 'count_failed', error}`.
- User-Agent, IP і повний Referer не зберігаються й не логуються.

## Увага рев'ю

1. Файл 0+ зник із диска: 404 без лічильника (задача 2).
2. База заблокована чи таблиці немає: сторінка відкривається (задача 2).
3. `utm_source` великими літерами або з кирилицею: перше нормалізується, друге дає `other` (задача 1).
4. Читач проходить вікові ворота з міткою: мітка доходить до EPUB (задача 2).
5. Вичерпаний ліміт читань не блокує публікації (задача 3).

### Задача 1: міграція, правила джерела й лічильник

**Файли:** змінити `src/storage/db.ts`, `package.json`; створити `src/stats/source.ts`, `src/stats/count.ts`; тести `test/storage/db.test.ts`, `test/stats/source.test.ts`, `test/stats/count.test.ts`.

**Інтерфейси, які дає:**
- `interface Label { source: string; campaign: string }`
- `type Via = 'utm' | 'ref' | 'site' | 'direct' | 'other'`; `interface Origin extends Label { via: Via }`
- `readOrigin(q: { source?: string; campaign?: string }, referer: string | undefined, siteOrigin: string): Origin`
- `labelQuery(o: Origin): string` — `''` або `?utm_source=…[&utm_campaign=…]`
- `type CountEvent = 'book' | 'chapter' | 'epub' | 'pdf'`; `DAILY_ROW_LIMIT = 5000`
- `addCount(db, day: string, editionId: string, event: CountEvent, section: number, o: Origin): void`
- `isCounted(method: string, header: (name: string) => string | undefined): boolean`

- [ ] Тести правил джерела (кожен рядок спеки), фільтра запитів і межі рядків; переконатися, що падають
- [ ] Реалізація; `npx vitest run test/stats test/storage` зелений
- [ ] Коміт

### Задача 2: сайт рахує, переносить мітки й веде завантаження через сервер

**Файли:** змінити `src/site/{book,reader,files,layout,pages,index}.ts(x)`; створити `src/site/visit.ts`; тести `test/site/stats.test.ts` і наявні `book`, `files`, `reader`, `headers`, `e2e`.

**Інтерфейси, які дає:** `createVisits(deps): Visits`, де `Visits = { origin(c): Origin; query(c): string; canonical(c): string | undefined; count(c, event, editionId, section?): void }`; `editionIdGate` додає мітки до адреси 301.

- [ ] Тести: що рахується й що ні, мітки в посиланнях, canonical, 302 `private, no-store`, помилка запису, шлях через ворота; переконатися, що падають
- [ ] Реалізація й новий `PRIVACY_NOTE` дослівно за спекою; наявні тести оновлено лише там, де спека змінює адреси чи текст
- [ ] Коміт

### Задача 3: API статистики

**Файли:** створити `src/publish/token.ts`, `src/stats/queries.ts`, `src/stats/routes.ts`; змінити `src/publish/routes.ts`, `src/app.ts`; тест `test/stats/routes.test.ts`.

**Інтерфейси, які дає:** `createTokenCheck(deps): (c) => Response | null`; `libraryStats(db, from, to)`, `bookStats(db, id, from, to)`; `registerStatsRoutes(app, deps, checkToken)`.

- [ ] Тести: точні відповіді обох маршрутів, 400 `range` і `edition_id`, 401, 429 і незалежність вікон, знята книжка, глава поза змістом, 100 джерел і `sources_omitted`; переконатися, що падають
- [ ] Реалізація; наявні тести публікації проходять без змін
- [ ] Коміт

### Задача 4: спека сервера й гейт

**Файли:** `spec.md`.

- [ ] `STATS-001` у переліку вимог і окремий розділ; рядок таблиць і міграції 3; `SITE-001`…`SITE-004`; рядки «Заявка → доказ»
- [ ] Гейт, коміт, рев'ю за `detent-cross-review`, PR
