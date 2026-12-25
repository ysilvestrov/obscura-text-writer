# Повторний вибір у пропозиції Белетриста — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** автор змінює вибір у вже розглянутій пропозиції, доки чернетка й коментарі ті самі.

**Architecture:** правило «чи можна» живе в `rewriting.py::ensure_current`, запис — у `rewrite_store.py::publish_rewrite_selection`. Обидва рахують стан з наявних записів, тож міграції немає. Панель змінюється лише для `adapter.kind==='rewrite'`.

**Tech Stack:** Python 3.12, SQLite, pydantic, FastAPI, ванільний JS, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-rewrite-reselect-design.md`

Спосіб виконання: `executing-plans` у цій сесії; чотири залежні задачі, один PR.

## Global Constraints

- Конфлікт: «Цю пропозицію вже розглянуто, а чернетку чи коментарі відтоді змінено».
- Застаріле джерело: «Початкова чернетка застаріла; поверніть її з історії версій або запустіть переписування знову».
- Той самий вибір — «Цей вибір уже застосовано»; підказка — «Перегляд завершено. Вибір можна змінити, доки чернетку й коментарі не змінено.»
- Рішення лише додаються. Перше рішення поводиться як зараз.
- Панель редакторських правок не змінюється. Тексти обома мовами.

## Review Focus

- Коментар із позначками Літературного редактора: повторний вибір відкритий, а після повернення позначки на місці (Task 2).
- Дві пропозиції до однієї чернетки: стара прийнята, нова закрита (Task 2).
- Подвійне надсилання того самого вибору не дублює рішення (Task 2).
- Подвійне повернення: частина → порожній → частина → порожній (Task 2).
- Відкрита сторінка після повернення показує початковий текст і вказівки без перезавантаження (Task 3).

---

### Task 1: Коли вибір можна змінити

**Files:** Modify `src/storygen/rewriting.py`, `src/storygen/generation/rewrite_review.py`; Test `tests/storage/test_rewrite_reselect.py` (новий).

**Interfaces — Produces:** `decision_result(decision, source_id) -> str`; `last_result(attempt, source_id) -> str`; `ensure_current(...)` з тим самим підписом; `rewrite_preview()['expected_comments_revision']` — чинна ревізія для пропозиції з рішеннями.

- [ ] Тести: відкрито після порожнього й часткового вибору; закрито після ручної правки, правки з поверненням тексту, нового коментаря до прийнятого тексту, зміненого після порожнього вибору, зміненої залежності; доданий і прибраний коментар не закриває.
- [ ] Реалізація. Тести зелені. Коміт.

### Task 2: Запис повторного рішення

**Files:** Modify `src/storygen/storage/rewrite_store.py`; Test `tests/storage/test_rewrite_reselect.py`, `tests/storage/test_rewrite_apply.py`.

**Interfaces — Consumes:** `last_result`. **Produces:** `selection_effect(...) -> 'same'|'keep'|'return'|'new'`, рахується до транзакції й перевіряється в ній; рішення з `outline_mode_before` на переході від початкової версії до нової. Результат функції має ті самі ключі; `version` — лише нова версія.

- [ ] Тести: кожен рядок таблиці §4, ревізії голови, сцени й коментарів, `dismissed`, позначки, `outline_mode` з полем і без нього, застаріла початкова версія, застаріла ревізія коментарів, відкат, застарівання матеріалів, `result_version_id`, події запуску.
- [ ] Замінити `test_partial_apply_and_second_application_is_blocked` двома тестами.
- [ ] Реалізація. Тести зелені. Коміт.

### Task 3: Панель

**Files:** Modify `change-review.js`, `assisted-writing.js`, `i18n.json`; Test `tests/web/js/copyedit_review.mjs`, `tests/web/browser/rewrite-review.spec.mjs`, `tests/web/test_rewrite_review_api.py`.

- [ ] Тести Node: неактивна кнопка з поясненням, зміна лише розділення не потребує перегляду тексту, схована «Оновити перегляд», підказка.
- [ ] Playwright: прийняти частину → зняти позначки → застосувати → початковий текст і вказівка в редакторі; збережений коментар закриває вибір, а його видалення відкриває.
- [ ] Реалізація. Тести зелені. Коміт.

### Task 4: Документи

**Files:** Modify `docs/spec-sections/R23-APPLY.md`, `R23-REVIEW.md`, `docs/verification/traceability/R23-APPLY.json`, `R23-REVIEW.json`, `docs/verification/manual.md`, `docs/site/{uk,en}/writing-tools.md`.

- [ ] Оновити; `python scripts/check_docs.py` без помилок. Коміт.
- [ ] Перебазування, повний гейт, рецензія, PR.
