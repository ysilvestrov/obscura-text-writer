# Орієнтовна ціна запуску: основа

> Виконання: superpowers:executing-plans у цій сесії, одне завдання за раз. Периферія (діалоги, MCP, вимога, довідка) — окремим планом після наскрізного рев'ю основи.

**Мета:** `cost` кожного перегляду BUDGET-001 має `typical_usd` за історією викликів або таблицею.
**Підхід:** історія читається з журналу обліку й тримається в пам'яті процесу; `PlannedCall` дістає `stage` і `expected`, тож `plan_bound` рахує обидві суми з одного списку.
**Спека:** `docs/superpowers/specs/2026-12/2026-12-31-typical-cost-design.md`

## Обмеження

- `total_usd`, `per_call_usd`, `reason`, резерв і відбитки планів — побайтно ті самі.
- Історія: до 20 найновіших викликів `(stage, provider, model, base_url)`, щонайменше 3; далі таблиця; далі `None`.
- Ціна — `Tariff.price`; округлення вгору до цента, менше цента — до 0.0001; показана сума не більша за `total_usd`.
- Помилка історії чи тарифу не блокує перегляду.

## На що дивитися

- Виклик, що завершився між двома переглядами, видно одразу, а відбиток плану не змінюється.
- Один хмарний етап без даних прибирає всю орієнтовну суму, а не занижує її.
- Продовження циклу редактури, де три проходи вже зроблено, очікує ще один.
- Пошкоджений рядок обліку чи спроба, якої немає, не ламає перегляду.
- Місцева модель поруч із хмарною: рахується лише хмарна.

### Завдання 1. Історія викликів

**Файли:** `src/storygen/storage/call_history.py`; тест `tests/billing/test_call_history.py`.
**Дає:** `recent_usage(repo) -> dict[(stage, provider, model, base_url), list[(вхід, вихід)]]`, `RECENT = 20`.

- [x] Тести: порядок і межа 20; відсіяні `unresolved`, `unpriced`, без usage, без спроби, пошкоджений рядок; новий виклик видно; без змін обліку журнал не перечитується.
- [x] Реалізація; коміт разом із завданням 2.

### Завдання 2. Розрахунок

**Файли:** `src/storygen/generation/typical_cost.py`; `audit_cost.py` (`PlannedCall.stage/expected`, `role_calls`, `evaluator_calls`, `empty`, `agreed_cost`, `plan_bound`, `upper_bound(…, expected=None)`); `onboarding/estimate.py` (спільне округлення); тест `tests/generation/test_typical_cost.py`.
**Дає:** `typical_usd(repo, calls: list[PlannedCall], total_usd) -> str | None`; `expected_passes(limit, left) -> int`; `rounded_usd(amount) -> str`; `TYPICAL_TOKENS`; `agreed_cost(cost) -> dict` без `typical_usd`.

- [x] Тести: точні суми за історією, за таблицею, 2 проти 3 викликів, `output_cap`, межа й округлення `0.0140`, етап без даних, місцеві, змішані; `expected_passes`.
- [x] Реалізація; коміт.

### Завдання 3. Перегляди

**Файли:** `readiness.py` (`planned_call`, `_preview`, `_pending_preview`), `editor_loop.py`, `memory_build.py` (`memory_cost`), `setting_plan.py`, `audit_run.py`, `characters/extract_plan.py`, `entities_plan.py`, `draft_chain_plan.py`, `link_fix.py`, `assisted_writing.py`, `edit_classification.py`, `publication_metadata.py`, `timeline_summary.py`, `web/routes_evaluation.py`; тест `tests/generation/test_typical_cost_previews.py`.

- [x] Тести: очікувана сума кожного рядка таблиці «Скільки викликів очікувати»; відбиток шести планів не змінюється після нового виклику.
- [x] Підключення; наявні тести, що порівнюють увесь `cost`, дістають `typical_usd`.
- [x] Вибіркові тести зелені; коміт.
