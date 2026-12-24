# Вибір книг-джерел у серії — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** автор вибирає, з яких попередніх книг серії починається книга, або робить її незалежною.

**Architecture:** вибір — поле `Story.series_sources`; `start_sources` стає єдиним місцем, де він діє. Знімок позначає `chosen`, а стан обчислюється під час читання, як і зараз.

**Tech Stack:** Python 3.12, SQLite, pydantic, FastAPI, ванільний JS, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-source-choice-design.md`

Спосіб виконання: `executing-plans` у цій сесії; чотири задачі, кожна спирається на інтерфейс попередньої.

## Global Constraints

- `None` — автоматично й не серіалізується; `[]` — жодної.
- Без вибору джерела, переможець, знімок, запити й відбитки ті самі.
- `SERIES_START_SCHEMA` лишається 1, міграції немає.
- Наявні картки книги не перезаписуються.
- Тексти обома мовами в `i18n.json`.

## Review Focus

- Серія без жодного `Початок`: пізнішою є книга з більшим номером (Task 2).
- Недоступна вибрана книга поруч із біблією: оновлення відмовляє (Task 2).
- Збереження номера з недоступною книгою у виборі (Task 1, Task 3).
- Знімок, узятий автоматично з розв'язаною суперечністю, і той самий набір у виборі (Task 2).
- Прихована група не надсилає поля (Task 3).

---

### Task 1: Поле вибору, перевірки, HTTP

**Files:** Modify `domain.py`, `storage/series.py`, `storage/series_checks.py`, `web/routes_series.py`, `mcp/bridge.py`; Test `tests/series/test_series_source_choice.py` (новий).

**Interfaces — Produces:** `Story.series_sources: list[str] | None`; `set_story_series(…, sources=KEEP)`; `PATCH …/series` з необов'язковим `sources`; блок `series` і рядок екрана з `sources`, `automatic`; у блоці ще `source_numbers` для MCP.

- [ ] Тести: збереження, `KEEP`, скидання, відмови, стара недоступна книга, цілісність, HTTP, MCP.
- [ ] Реалізація. Коміт.

### Task 2: Джерела, переможець, стан, знімок

**Files:** Modify `book/series.py`, `storage/series.py`; Test той самий файл і `test_series_invariance.py`.

**Interfaces — Produces:** `automatic_sources(stories, story)`, `unavailable_sources(stories, story) -> [{id, title, number, reason}]`; `SeriesStatus` + `sources_differ`, `unavailable`, `taken_numbers`, `current_numbers`, `clears` (оновлення прибере знімок); стани `independent`, `sources_unavailable`; `chosen` у знімку.

- [ ] Тести зі специфікації. Реалізація. Коміт.

### Task 3: Панель, екран, тексти

**Files:** Modify `templates/settings.html`, `static/series-settings.js`, `series-status.js`, `series-page.js`, `story-series.js`, `app.css`, `i18n.json`; Test `series.spec.mjs`.

- [ ] Група за моком; тексти станів; підтвердження для прибирання знімка; рядок «Джерела» для однієї вибраної книги.
- [ ] Браузерні тести. Коміт.

### Task 4: Документація

**Files:** `docs/spec-sections/SERIES-001.md`, `docs/verification/traceability/SERIES-001.json`, `docs/site/{uk,en}/series.md`.

- [ ] SERIES-S15, SERIES-S16; сайт; `check_docs.py`, `check_site.py --rehash series`. Коміт.
