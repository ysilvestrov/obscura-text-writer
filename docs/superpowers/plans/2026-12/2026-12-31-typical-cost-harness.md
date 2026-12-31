# Орієнтовна ціна запуску: периферія — план

> Виконання: `superpowers:executing-plans`, у цій самій сесії.

**Мета:** автор бачить обидві суми в кожному вікні згоди й у чаті, а спека й довідка пояснюють різницю.

**Спека:** [2026-12-31-typical-cost-design.md](../../specs/2026-12/2026-12-31-typical-cost-design.md)

**Ядро:** [2026-12-31-typical-cost-core.md](2026-12-31-typical-cost-core.md), виконано.

## Наскрізний перегляд ядра

- Відбитки планів беруть `agreed_cost`; `memory_build.plan_fingerprint` і раніше вибирав ключі. Для побудови
  пам'яті тесту бракує — додати в завданні 1.
- Етап спроби задається лише в конструкторі `StageAttempt`; присвоєнь `.stage` у коді немає.
- Журнал автора: перше читання після старту 0,8 с (одного разу 3,4 с на холодному диску), далі 1–4 мс.
- Змін у ядрі перегляд не потребує.

## Завдання 1. Діалоги

**Файли:** `static/amounts.js`, `run-readiness.js`, `runs.js`, `link-fix.js`, `memory-build.js`, `character-extract.js`,
`locations-panel.js`, `i18n.json`; тести `tests/web/js/typical_cost.mjs` (новий), наявні `.mjs`, `tests/web/browser/run-cost.spec.mjs`.

**Дає:** `bothSums(cost) -> string|null` (`amounts.js`): «Орієнтовно ${typical_usd}, не більше ${total_usd}.», якщо
обидві суми придатні; `withoutTypical(operation)` (`run-readiness.js`): перегляд без орієнтовної суми, також у `after_acceptance`.

- [x] Тести трьох рядків таблиці текстів для `costLine`, `callsAndCostText` і трьох власних панелей, uk і en.
- [x] Тест: `confirmationText(withoutTypical(op))` однаковий за різних `typical_usd` і різний за різних `total_usd`; те саме для `continuationText`.
- [x] Браузерні тести: зміна лише `typical_usd`, поки вікно відкрите, не заважає продовженню; зміна межі відмовляє.
- [x] Реалізація; коміт.

## Завдання 2. MCP

- [x] `start_run`: опис називає `typical_usd` орієнтовною сумою, `total_usd` — межею, і просить показати обидві; тест `audit` має `typical_usd` хмарного Ревізора.

## Завдання 3. Спека й довідка

- [x] `docs/spec-sections/TYPICAL-COST.md`, матриця, рядок у `SPEC.MD`; позначки `req('TYPICAL-COST')` у тестах.
- [x] Уточнення BUDGET-001, CALLS-AND-COSTS, MANUSCRIPT-IMPORT, CHARACTER-EXTRACT, MCP-BRIDGE, VALID-RUN.
- [x] Довідка uk/en там, де йдеться про межу; `sync.json`; `check_docs.py` зелений; коміт.
