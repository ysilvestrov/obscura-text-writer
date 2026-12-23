# Межа ціни OpenRouter: перегляди, інтерфейс, специфікація

> Виконання: сам, послідовно, той самий PR, що й ядро.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-23-openrouter-price-ceiling-design.md`, розділи 4–6.

**Огляд ядра.** Зауважень, що змінюють рішення, немає. Маркер `req` приймає лише ID вимоги, тож нові сценарії й матриці йдуть одним комітом з ядром.

## Завдання 1. Перегляди

`Tariff.bound` замість `price`: `audit_cost._per_call_nanos` і `_call_price`, `memory_build.memory_cost`, `facts_plan.call_price`, `fact_check_plan.stage_prices`, межі в `literary_plan`. Типові й очікувані суми лишаються на `price`.

- [x] Тест на кожне місце: межа за межею ціни, типова за ціною каталогу.

## Завдання 2. Відбитки

`characters/extract_plan._tariff` і `memory_build.plan_fingerprint` містять `ceiling`.

- [x] Тест: зміна лише межі змінює відбиток.

## Завдання 3. Інтерфейс і переклад

`budget.js`: рядок ціни з межею, коли поля є. Ключі uk і en для рядка й тексту відмови.

- [x] Браузерний тест рядка з межею й без неї; переклад тексту відмови.

## Завдання 4. Специфікація продукту

`BUDGET-001`, `BUDGET-002`, `VALID-RUN`, `architecture-a4.md`; сценарії BUDGET-001-S08…S10, BUDGET-002-S05; матриці.
