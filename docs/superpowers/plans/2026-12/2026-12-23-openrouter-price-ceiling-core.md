# Межа ціни OpenRouter: ядро

> Виконання: сам, послідовно (`superpowers:executing-plans`); завдання 2 і 3 спираються на інтерфейс завдання 1.

**Мета:** запит OpenRouter ніколи не йде без межі ціни, резерв зроблено за тією самою межею, а відмова через ціну повертає резерв.

**Архітектура:** межа живе в `Tariff`; `pricing.py` читає її з `/models/{id}/endpoints`; шлюзи додають її до копії тіла з тарифу, яким `reserve` порахував резерв.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-23-openrouter-price-ceiling-design.md`

## Обмеження

- Запит OpenRouter без `max_price` не надсилається; інші провайдери поля не отримують.
- `api_request`, `request_hash` і ідентичність профілю токенів лишаються без межі.
- Без полів межі JSON тарифу не змінюється.
- Python ≥ 3.10; твердження в тестах точні.

## На що дивитися на огляді

- Скасування непотокового виклику, який потім відхилено через ціну: резерв теж повертається (завдання 3).
- Метадані 404 неочікуваної форми: не відмова через ціну, без винятку (завдання 3).
- Тариф змінився між `resolve` і `reserve`: у запит іде межа з резерву (завдання 3).
- Постачальник із ціною-рядком, що не є числом: пропускається (завдання 2).
- Ручний тариф $0: межа 0, а не відсутня (завдання 1).

## Завдання 1. Тариф

**Файли:** `src/storygen/billing/models.py`; тести `tests/billing/test_price_ceiling.py`.

**Інтерфейс:** `Tariff.ceiling_input_per_million`, `.ceiling_output_per_million`, `.ceiling_request_usd: Decimal | None`; `Tariff.bound(input_tokens, output_tokens) -> int`; `Tariff.max_price -> dict | None`; `Tariff.lacks_ceiling -> bool` (офіційний OpenRouter без полів).

- [x] Тести: повний набір полів чи жодного; межа, нижча за ціну, відхиляється; `price` і `bound` з різними числами; `max_price` для OpenRouter, ручного $0 і Venice; JSON без межі не має нових ключів, а з межею читається назад.
- [x] Реалізація, коміт.

## Завдання 2. Звідки межа

**Файли:** `billing/pricing.py`, `billing/stale_refresh.py`; тести там само й у `test_stale_refresh.py`.

**Інтерфейс:** `with_ceiling(tariff, client, *, read=True) -> tuple[Tariff, bool]` — тариф із межею та чи прочитано постачальників.

- [x] Тести: каталог вищий, медіана вища, парна кількість, один постачальник, порожній список, нечитна ціна, помилка; строк 24 години й 1 година; `resolve` з чинним тарифом без межі за живого й мертвого каталогу; прострочений і мертвий каталог блокує; `stale_refresh` — один перелік, запит на модель, після помилки нових немає, ручний недоторканий.
- [x] Реалізація, коміт.

## Завдання 3. Запит, резерв і відмова

**Файли:** новий `providers/price_ceiling.py`; `providers/accounting.py`, `providers/streaming.py`, `evaluation/gateway.py`, `storage/billing_store.py`; тести `tests/providers/test_price_ceiling_request.py`.

**Інтерфейс:** `with_max_price(body, accounting) -> dict`; `refused_by_price(provider, exc) -> bool`; `price_refusal_message(model, max_price) -> str`; `CallAccounting.max_price`; `CallAccounting.finish(..., refused=False)`; дія обліку `refused` (`sent` → `released`, 0, подія `refused_by_price`).

- [x] Тести: обидва шлюзи з потоком і без; `require_parameters` збережено; збережене тіло й `request_hash` без межі; резерв за `bound`; розрахунок за usage за `bound`; дві справжні відповіді 404 з проби; інша 404; пізня відмова після скасування; Venice без поля.
- [x] Реалізація, коміт.

Далі — огляд ядра й окремий план решти (перегляди, відбитки, інтерфейс, переклад, специфікація продукту).
