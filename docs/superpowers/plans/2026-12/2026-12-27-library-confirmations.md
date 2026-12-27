# Підтвердження для бібліотеки — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** галочки 16+ і 18+ у блоці «Бібліотека Obscura» переживають закриття сторінки, доки підтверджене не змінилося.

**Architecture:** запис публікації отримує `confirmed`; стан віддає `cover_key` і чинність підтверджень для поточного знімка; `POST` повертає ключ, який бачив автор. Блок бере галочки зі стану, коли змінився ключ чи оцінка.

**Tech Stack:** Python, браузерний JavaScript, pytest, Node.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-27-library-confirmations-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; друге завдання спирається на поля першого.

## Global Constraints

- `cover_key` = sha256 JSON-масиву `[age_rating, title, annotation, sha256(cover)]`, `ensure_ascii=False`, UTF-8; `null` поза 16+/18+ або без обкладинки.
- Підпис: «Назва, обкладинка й анотація без вікових обмежень» / «The title, cover and synopsis have no age restrictions».
- Повідомлення: «Підтвердьте, що назва, обкладинка й анотація без вікових обмежень» / «Confirm that the title, cover and synopsis have no age restrictions».
- Невдала публікація лишає запис байт у байт.

## Review Focus

- Запис старішої версії або з пошкодженим `confirmed`: галочки порожні, помилки немає.
- Знімок зробити не вдалося: ключ `null`, обидві галочки хибні.
- Картку змінено в іншій вкладці: 422, нічого не надіслано.
- Автор зняв збережену галочку, стан перечитано: вона лишається знятою.
- 18+ → 16+ → 18+ без публікації: обидва підтвердження знову чинні.

### Task 1: Сервер

**Files:** `src/storygen/library/package.py`, `src/storygen/library/service.py`, `src/storygen/web/routes_library.py`; тести `tests/library/test_library_service.py`, `tests/library/test_package.py`, `tests/web/test_routes_library.py`.

**Interfaces — Produces:** `package.cover_key(book) -> str | None`; `Confirmations.cover_key: str | None = None`; стан із полями `cover_key` і `confirmed: {age_neutral_cover, not_erotica}`; `PublishRequest.cover_key: str | None = None`.

- [ ] Тести серверної частини розділу 4 спеки й Review Focus; прогін — падають.
- [ ] Реалізація; ключ звіряє `service._publish` на тому самому знімку, який надсилає.
- [ ] `pytest tests/library tests/web/test_routes_library.py` — зелено; коміт.

### Task 2: Блок, тексти, специфікація

**Files:** `src/storygen/web/static/library.js`, `src/storygen/web/static/i18n.json`, `docs/spec-sections/LIBRARY-PUBLISH.md`, `docs/verification/traceability/LIBRARY-PUBLISH.json`, `docs/site/{uk,en}/library.md`; тести `tests/web/js/library.mjs`, `tests/web/test_library_ui.py`.

**Interfaces — Consumes:** поля стану й `POST` із Task 1.

- [ ] Сценарії блоку з розділу 4 спеки; прогін — падають.
- [ ] Правила розділу 2 у `show`; `POST` надсилає `cover_key` показаного стану.
- [ ] Вимога, сценарій S13, трасування, довідка двома мовами.
- [ ] `pytest tests/web/test_library_ui.py` і `python scripts/check_docs.py` — зелено; коміт.
