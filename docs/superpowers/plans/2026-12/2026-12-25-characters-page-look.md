# Сторінка «Персонажі»: вигляд і фільтр — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** сторінка «Персонажі» має вигляд погодженого мокапа й типово ховає успадковані картки, яких немає в плані книги.

**Architecture:** сервер рахує, які картки поза планом (`characters/outside_plan.py`, чиста функція), сторінка вирішує, які з них сховати (`characters-state.js`). `characters.js` будує нову розмітку; стилі обмежені `#characters-page`, бо файл спільний із «Локаціями».

**Tech Stack:** Python 3.12, pydantic, FastAPI, ванільний JS, pytest, Node, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-characters-page-look-design.md`

Спосіб виконання: `executing-plans` у цій сесії; чотири залежні завдання, один PR.

## Global Constraints

- Палітра й шрифти чинні; нові лише токени `--warning-soft` і `--warning-border` в обох темах.
- Контраст тексту ≥ 4.5:1; область натискання 42px; видимий фокус.
- Тексти обома мовами. Тексти `warnings` і відповідь чату не змінюються.
- «Локації» змінюються лише лапками в заголовку.
- 390px без горизонтального прокручування.

## Review Focus

- Прибрана, але не збережена картка в банері: ім'я стає текстом (Task 2).
- Правка схованої картки, знайденої пошуком: після очищення пошуку вона видима (Task 2).
- Герой, названий лише рядком «Оповідач:» плану, не ховається (Task 1).
- Сцена в кошику не тримає картку «в плані» (Task 1).
- Поле з кількома рядками тексту й блок без назви в таблиці (Task 3).

---

### Task 1: Сервер

**Files:** Create `src/storygen/characters/outside_plan.py`; Modify `src/storygen/characters/service.py`; Test `tests/characters/test_outside_plan.py`.

**Interfaces — Produces:** `outside_plan(story, cards, scenes) -> list[str]`; `unmarked_ids(cards) -> list[str]`; поля `outside_plan` і `unmarked` у `read_character_material`.

- [x] Тести: склад; оповідач із поля й з рядка плану; протагоніст арки; сцена в кошику; книга без складу; картка без успадкованого; тезка; порядок карток; поля у відповіді читання й збереження; чат їх не отримує.
- [x] Реалізація. Тести зелені. Коміт.

### Task 2: Фільтр, панель, банер

**Files:** Modify `characters-state.js`, `characters.js`, `characters-page.css`, `characters.html`, `locations.html`, `i18n.json`, `app.css`; Test `tests/web/js/characters_filter.mjs`, `tests/web/test_characters_find.py`, `tests/web/browser/characters-page.spec.mjs`, `tests/web/browser/server.py` (стенд із картками поза планом).

**Interfaces — Consumes:** поля Task 1. **Produces:** `outsideCards(cards, loaded, outsideIds) -> Set<id>`; `namesakes(cards) -> Set<card>`.

- [x] Тести Node: своя відомість, незбережена правка, нова картка, тезки з різним регістром і крапкою.
- [x] Playwright: сховано й число; перемикач; пошук; своя відомість; незбережена правка; банер відкриває сховану, а після прибирання — текст; порожнє поле схованої; збереження всіх; перемикач вимкнено після перезавантаження сторінки.
- [x] Реалізація. Тести зелені. Коміт.

### Task 3: Картка, таблиця, хронологія

**Files:** Modify `characters.js`, `characters-page.css`, `i18n.json`; Test `tests/web/browser/characters-page.spec.mjs`, `tests/web/browser/series.spec.mjs`.

- [x] Playwright: рядок «назва, текст, дія»; «замінено»; блок без назви; записи без дужок; ідентифікатор лише в тезок; «Розділити за абзацами» лише за двох абзаців; однакові краї блоків; без горизонтального прокручування.
- [x] Реалізація. Тести зелені. Коміт.

### Task 4: Документи

**Files:** Modify `docs/spec-sections/CHARACTER-TIME.md`, `docs/verification/traceability/CHARACTER-TIME.json`, `docs/verification/manual.md`, `docs/site/{uk,en}/{characters,series}.md`, `DESIGN.md`; знімки `docs/images/site/`.

- [x] `CHARACTER-TIME-S05`, доповнення S04, трасування, сайт, токени й контраст, знімки. `check_docs` зелений. Коміт.
- [x] Гейт, рев'ю, PR.
