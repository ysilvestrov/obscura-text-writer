# Історія викликів за сценами — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** «Історія викликів і звірка» показує витрати за сценами, а в сцені — виклики, і копіюється в Excel.

**Architecture:** новий модуль `storage/billing_history.py` одним знімком читає облік, спроби, стани запусків і сцени твору та повертає проєкцію. Новий `budget-history.js` малює з неї таблицю й список звірки; чисті функції (назви, клітинки, текст для буфера) — у `budget-history-format.js`. `budget.js` лише під'єднує їх.

**Tech Stack:** Python, SQLite, FastAPI; браузерний JavaScript; pytest, Node, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-call-history-table-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR: завдань чотири, і кожне спирається на попереднє.

## Global Constraints

- `GET /budget/calls` і формат обліку не змінюються; міграції немає.
- Історія читається без `BEGIN IMMEDIATE`.
- Сума `actual_nanos + unconfirmed_nanos` за рядками дорівнює `exposure_nanos`.
- Тексти uk та en; дані вставляються як текст.

## Review Focus

- Звірка одного виклику не губить незбереженої форми іншого.
- Виклик, обірваний аварійним завершенням, показує «потребує звірки», а не «виконується».
- Поки запуск триває, форми звірки немає.
- Твір без викликів показує повідомлення, а не порожню таблицю.
- Назва сцени з розміткою чи табуляцією лишається текстом в одній клітинці.

### Task 1: Дані

**Files:** Create `src/storygen/storage/billing_history.py`; Modify `src/storygen/web/routes_budget.py`, `src/storygen/storage/repository.py`; Test `tests/billing/test_history.py`.

**Interfaces:** `history(repo, story_id) -> {'scenes': [...], 'calls': [...]}`; `Repository.billing_history(story_id)`; `GET /api/stories/{id}/budget/history`. Поля — розділ «Сервер» специфікації.

- [ ] Тести: кожен стан обліку; оцінка за каталогом при вищій межі; правила повтору; рядок сцени; «Уся книга»; звірка заборонена за активного запуску; сходження з `exposure_nanos`; порожній твір. Червоні: модуля немає.
- [ ] Реалізація; зелені; коміт.

### Task 2: Таблиця й звірка

**Files:** Create `src/storygen/web/static/budget-history.js`, `budget-history-format.js`; Modify `budget.js`, `app.css`, `i18n.json`; Test `tests/web/js/budget_history.mjs`, `tests/web/test_budget_history_ui.py`, `tests/web/browser/budget-history.spec.mjs`.

**Interfaces:** `stageText(call)`, `roleText(role)`, `actualText(call)`, `ratioText(call)`, `resultText(call)`, `sceneText(row)`; `installHistory(details, {base, perform, reloadBudget})`.

- [ ] Тести назв і станів обома мовами, браузерний сценарій розгортання й звірки; червоні.
- [ ] Реалізація; зелені; знімки екрана desktop і mobile; коміт.

### Task 3: Копіювання

**Files:** Modify `budget-history-format.js`, `budget-history.js`, `i18n.json`; Test `tests/web/js/budget_history.mjs`, `budget-history.spec.mjs`.

**Interfaces:** `historyTsv({scenes, calls}) -> string`.

- [ ] Тести: заголовок, 13 стовпців, обидва десяткові знаки, порожні значення, табуляція й перенос у назві; червоні.
- [ ] Реалізація; зелені; коміт.

### Task 4: Специфікація й довідка

**Files:** Create `docs/spec-sections/BUDGET-HISTORY.md`, `docs/verification/traceability/BUDGET-HISTORY.json`; Modify `SPEC.MD`, `docs/spec-sections/architecture-a4.md`, `docs/provider-budget.md`, `docs/site/{uk,en}/models.md`, `docs/site/{uk,en}/troubleshooting.md`.

- [ ] Вимога зі сценаріями, матриця, довідка; `scripts/check_docs.py` зелений; коміт.
