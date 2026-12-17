# Бібліотека Obscura: іконки участі ШІ — план

**Spec:** `docs/superpowers/specs/2026-12/2026-12-16-obscura-library-design.md`, поправка «Іконки участі ШІ» (2026-12-17).
**Виконання:** розмір S, два PR, кожен — одна задача субагента з рев'ю; спершу сервер, потім Obscura (порядок розгортання з поправки).

## Global Constraints
- Нове значення — рівно `ai_edited`; підпис uk «ШІ з правками людини», en «AI with human edits».
- Порядок значень усюди: `manual`, `assisted`, `ai_edited`, `generated`, `unknown`.
- Іконки — PNG 64×64 (показ 32 px), файли `ai-manual.png`, `ai-assisted.png`, `ai-ai-edited.png`, `ai-generated.png`, `ai-unknown.png`; фавікон — `favicon.svg` власника, `favicon-32.png`, `apple-touch-icon.png` (180).
- Повний текст «Участь ШІ (за словами автора): …» — у `title` і `alt` іконки.

## Review Focus
1. Пакет Obscura з `ai_edited` приймає лише новий сервер; старий сервер дає 400 — тому сервер злито й розгорнуто першим.
2. Нові статичні файли мають ту саму політику `?v=` / `immutable` / `no-cache`, що й `site.css`; невідоме ім'я під `/static/` — 404.
3. CSP сайту (`img-src`) дозволяє власні іконки без послаблення.
4. Підказка Obscura: `ai_with_author_edits` → `ai_edited`; суміш із ручними сценами лишається `assisted`.
5. Радіокнопки «Участь ШІ» в рядку з підписом на вузькому й широкому вікні.

### Задача 1 (obscura-library): `ai_edited`, іконки, фавікон
- `src/publish/manifest.ts`, `src/storage/manifest-types.ts`, `src/site/labels.ts`, `src/site/catalog.tsx` (AIS) — нове значення й підпис.
- `public/` — 5 іконок і 3 файли фавікона; `src/site/index.ts` — імена, MIME, версії; `scripts/copy-public.mjs` і `release-check` — нові файли.
- `src/site/layout.tsx` — `rel=icon` SVG, `rel=icon` PNG 32, `apple-touch-icon`.
- `src/site/book.tsx`, `src/site/catalog.tsx` — `<img class="ai-icon" src=/static/ai-…png?v= width=32 height=32 alt title>` замість тексту; `site.css` — вирівнювання з бейджем рейтингу.
- `spec.md` — значення, підписи, статичні файли, макет, рядок claim → evidence.
- Тести: маніфест приймає `ai_edited`; кожна іконка й файл фавікона віддаються з версією й кешем; книжка й картка каталогу мають `img` з точними `src`/`alt`/`title`; фільтр пропонує `ai_edited`.

### Задача 2 (text-generator): `ai_edited` і радіокнопки
- `publication_models.py` (`AiInvolvement`), `publication/ai_hint.py` (агрегат `ai_with_author_edits` → `ai_edited`), `mcp/bridge.py` (докстрінги й підказка помилки), `publication.html` (новий варіант між «З допомогою ШІ» і «Згенеровано ШІ»), `i18n.json` uk/en, `app.css` (`#publication-ai-involvement .checkbox` — flex у рядок, `input` width auto).
- Спека R16-META (значення й сценарій), довідка uk/en.
- Тести: модель приймає `ai_edited`; підказка для сцен «модель + правки автора» без ручних → `ai_edited`, із ручною → `assisted`; пакет несе `ai_edited`; шаблон має шість радіокнопок у порядку з Global Constraints.
