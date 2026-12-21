# План: картки книг у списку

> **Для виконавця:** `superpowers:executing-plans`; кроки позначено `- [ ]`.

**Мета:** список книг показує слова, обкладинку й стан кожної книги.
**Підхід:** сторінка одразу має назву, обкладинку й «опублікована»; слова, «завершена» й «валідна» приходять одним
запитом `GET /api/library/cards`. Один PR, ядро без окремої обв'язки (3 задачі), виконання в цій сесії: задачі
залежать одна від одної й невеликі.
**Спека:** `docs/superpowers/specs/2026-12/2026-12-21-library-cards-design.md`

## Спільні обмеження
- Нічого не зберігається й не мігрує; моделі не викликаються.
- Тексти `uk` і `en`, зміна мови без перезавантаження; кольори лише з токенів.
- Стилі не зачіпають `/series`.

## На що дивитися на рев'ю
- Твір без сцен: не «завершена» й не «валідна» (задача 1).
- Слів більше за ціль: смуга 100 %, текст каже справжні числа (задача 2).
- Пошкоджений файл прози однієї книги: решта карток порахована (задача 1).
- Файл обкладинки відсутній: картка без обкладинки, без битої картинки (задача 2).
- Довга назва не заходить під кошик (задача 2).

### Задача 1: порядок і дані
**Файли:** змінити `src/storygen/book/library.py`, `web/routes_stories.py`, `web/routes_library.py`; створити
`src/storygen/application/library_cards.py`; тести `tests/series/test_series_library.py`,
`tests/application/test_library_cards.py`.
**Дає:** `LibraryEntry(series: Series | None, books: list[Story])`; `card_facts(repo) -> dict[str, CardFacts]` з
`CardFacts(cover_id: str | None, published: bool)`; `library_cards(repo) -> list[dict]`; `GET /api/library/cards`.
- [ ] Тести: книги без серії — один останній запис; межі `complete`/`valid` (без сцен, частина прози, уся проза з
  неперевіреним зв'язком, усе валідне); `words` дорівнює `story_totals`; пошкоджений твір дає `error`, решта рахується;
  кошик пропускається; знімок відкритого твору лишається в `repo.snapshots`; нечитабельний запис публікації — `False`.
- [ ] Побачити червоне, реалізувати, побачити зелене, коміт.

### Задача 2: картка
**Файли:** `templates/library.html`, `static/app.css`, `static/i18n.json`, `static/icons/{book-open,flag,circle-check}.svg`,
створити `static/library-cards.js`; тести `tests/web/test_library_cards_ui.py`, `tests/web/browser/library-cards.spec.mjs`.
**Дає:** `installLibraryCards({api, document, window})`.
- [ ] Тести розмітки (pytest) і поведінки (Playwright, desktop і mobile) за розділом «Картка» спеки.
- [ ] Побачити червоне, реалізувати, побачити зелене, переглянути знімки очима, коміт.

### Задача 3: специфікація
**Файли:** `docs/spec-sections/LIBRARY-CARDS.md`, `SPEC.MD`, `SERIES-001.md`, `docs/verification/traceability/*.json`,
`docs/verification/manual.md`, `DESIGN.md`, знімки бібліотеки.
- [ ] Вимога LIBRARY-CARDS зі сценаріями S01–S05, SERIES-S12 за новим порядком, простежуваність.
- [ ] `python scripts/check_docs.py` зелений, коміт; далі повний гейт, рев'ю, PR.
