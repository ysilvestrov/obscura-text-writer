# Кількість викликів і суми на екрані — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** інтерфейс не показує нуля запланованих викликів і непридатних чисел (від'ємних, NaN, порожніх).

**Architecture:** чистий модуль `static/amounts.js` вирішує, чи придатне число, і складає рядок «виклики й ціна» для вікон згоди. Решта модулів питає його перед виводом. Сервер не змінюється.

**Tech Stack:** браузерний JavaScript, `i18n.json`, Node через pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-27-shown-calls-and-costs-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR поверх PR 782; усі завдання спираються на модуль першого.

## Global Constraints

- Кількість придатна, якщо це ціле число ≥ 0; сума — скінченне число ≥ 0 або непорожній рядок із ним.
- Тексти: «Модельних викликів не буде.» / «No model calls will be made.»; «Кількість викликів невідома.» / «The number of calls is unknown.»; «Вартість невідома.» / «The cost is unknown.»
- Придатна межа виводиться рядком сервера без обчислень.
- Наявні твердження тестів не змінюються; міняються лише списки імпортів у завантажувачах.

## Review Focus

- OpenRouter дає ціну `-1` для моделей-маршрутизаторів: у таблиці моделей «—», а не від'ємна ціна.
- Одна сцена історії має суму −1, інша додатну: підсумок «$—», а не їхня різниця.
- Продовження перенесення пам'яті не має ні `cost`, ні ролей: лише «Модельних викликів не буде.» і питання.
- Від'ємна кількість автоматичних повторів не показується.
- Перемикання мови перемальовує нові рядки.

### Task 1: Спільна перевірка й вікна згоди

**Files:** Create `static/amounts.js`, `tests/web/js/amounts.mjs`, `tests/web/test_amounts_ui.py`. Modify `run-readiness.js`, `fact-run.js`, `link-fix.js`, `literary-run.js`, `link-actions.js`, `i18n.json`; завантажувачі `run_readiness.mjs`, `run_readiness_auto_retry.mjs`.

**Produces:**
- `callCount(value): number|null`, `moneyValue(value): number|null`, `rateText(value): value|'—'`;
- `callsNote(value): string` — `''` для кількості більшої за нуль, інакше один із двох перших текстів;
- `callsAndCostText(calls, cost, free): string` — таблиця розділу 2 для текстів `fact_run.ui.cost*`.

- [ ] Тести S01–S03: перегляди `memory_carry`, `memory_entities`, `edit_loop`; кількості −2, 1.5, NaN, '2', null, відсутня; суми '-20', 'NaN', 'Infinity', ''. Запустити: падають.
- [ ] Реалізація; `node tests/web/js/amounts.mjs` і суміжні тести проходять. Коміт.

### Task 2: Панелі перегляду, картка моделі, рядок «План»

**Files:** Modify `memory-build.js`, `character-extract.js`, `locations-panel.js`, `welcome-first.js`, `welcome.js`, `workspace-route.js`, `runs.js`, `i18n.json`; завантажувач `workspace_controller.mjs`; браузерні тести двох панелей.

- [ ] Тести: `costText` двох модулів, `memoryBuildSummary` за 0 і −2; рядок «План» через чисту `runPlanText(plan, request)` у `run-summary.js`.
- [ ] Реалізація, тести, коміт.

### Task 3: Прогрес, бюджет, історія, тарифи

**Files:** Modify `run-progress.js`, `run-summary.js`, `budget-format.js`, `budget-history-format.js`, `budget-history.js`, `budget.js`, `model-catalog.js`, `model-picker.js`.

**Produces:** `columnTotal(rows, name)` у `budget-history-format.js`: сума колонки, `NaN`, якщо хоч одне значення непридатне.

- [ ] Тести S04–S05 і тарифи. Реалізація, тести, коміт.

### Task 4: Специфікація

**Files:** Create `docs/spec-sections/CALLS-AND-COSTS.md`, `docs/verification/traceability/CALLS-AND-COSTS.json`. Modify `SPEC.MD`, `BUDGET-001`, `VALID-LINKS`, `VALID-RUN`, `R20-WORKSPACE`, `CHARACTER-EXTRACT`, `MANUSCRIPT-IMPORT`, `RUN-AUTO-RETRY`.

- [ ] Вимога зі сценаріями S01–S05, `python scripts/check_docs.py` проходить. Коміт.
- [ ] Гейт `detent.json`, потім Playwright, крос-рев'ю, PR.
