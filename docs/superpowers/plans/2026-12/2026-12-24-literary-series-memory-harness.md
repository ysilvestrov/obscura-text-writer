# Пам'ять серії для літературного редактора, обв'язка — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** чат читає записи попередніх книг, а автор бачить у перегляді й підсумку, чи їх прочитано, і погоджує запуск заново, якщо знімок змінився.

**Architecture:** стан запиту вже записано у `fragments['literary_series']`; план, крок запуску й діалог лише передають його далі. ID знімка закріплюється в контрольній точці поряд із `executor`.

**Tech Stack:** Python 3.12, FastAPI, vanilla JS, pytest, node, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-literary-series-memory-design.md`

Спосіб виконання: `executing-plans` у цій сесії.

## Global Constraints

- Книга без знімка: завдання чату, його інструкції й відбиток ті самі.
- Контрольна точка без `series_start` (запуск старішої версії) знімка не звіряє.
- Тексти інтерфейсу — обома мовами в `i18n.json`.

## Review Focus

- Знімок оновлено, поки запуск у черзі; після відновлення він іде далі (Task 2).
- Знімок зник: книга вийшла із серії (Task 2).
- «Лише повтори» знімка не звіряє (Task 2).
- Матеріал чату понад одну частину складається без втрат (Task 1).
- Підсумок запуску старішої версії без поля `series` (Task 3).

---

### Task 1: Чат

**Files:** Modify `generation/literary_context.py`, `application/chat_literary.py`; Test `tests/series/test_literary_series.py`.

**Interfaces — Produces:** `chat_material(story, target, notes, series=None)`, `chat_instructions(view, story, settings, series=None)`; `series` — `SeriesBlock | None`.

- [x] Тести: матеріал починається з блоку; рядок інструкцій є лише з блоком; оновлення знімка робить завдання застарілим; частини складаються в ціле.
- [x] Реалізація. Коміт.

### Task 2: Перегляд, контрольна точка, підсумок

**Files:** Modify `generation/literary_plan.py`, `generation/literary_run.py`, `generation/worker.py`; Test `tests/series/test_literary_series.py`, наявні тести з точним словником плану.

**Interfaces — Produces:** `series: 'block' | 'memory' | 'left_out' | None` у рядках `scenes`, в `overview`, у плані (лише «Вся книга за раз») і в рядку підсумку кроку; `checkpoint['series_start']`; `SERIES_CHANGED = 'Знімок серії змінено після вашої згоди; відновіть запуск, щоб погодити новий'`.

- [x] Тести: поле в кожному з місць; зміна знімка в черзі зупиняє без виклику, відновлення йде далі; стара контрольна точка; «Лише повтори».
- [x] Реалізація. Коміт.

### Task 3: Діалог

**Files:** Modify `web/static/literary-run.js`, `web/static/i18n.json`; Test `tests/web/js/literary_run.mjs`, `tests/web/test_literary_run_ui.py`, `tests/web/browser/literary-editor.spec.mjs`.

- [x] Тести: рядки для `block`, `memory`, `left_out`, книги по сценах, «Вся книга за раз», огляду й підсумку; відсутнє поле нічого не додає.
- [x] Реалізація. Коміт.

### Task 4: Документація

**Files:** `docs/spec-sections/LITERARY-EDITOR.md`, `docs/spec-sections/SERIES-001.md`, traceability обох, `docs/site/{uk,en}/{series,mcp,writing-tools}.md`.

- [x] Сценарії SERIES-S19 (записи в запиті) і LITERARY-EDITOR-S16 (перегляд, черга, чат). `scripts/check_docs.py`. Коміт.
