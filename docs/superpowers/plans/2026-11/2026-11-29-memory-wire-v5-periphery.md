# Wire v5: периферія — план

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (задачі малі, платні кроки виконує контролер у межах погодженого бюджету).

**Goal:** перевести стенд узгодженості на wire v5 у `json_schema`, підтвердити живою пробою, що Anthropic приймає справжнє тіло запиту v5, і прогоном якості — що v5 не гірший за v4.

**Architecture:** після злиття ядра стенд уже будує запит v5 (`memory_wire_version(None)` = 5), але в режимі `prompt_json`. Периферія вмикає `json_schema` (схема з `generation_request`), записує ключ збірки в статистику прогону, а проба й порівняння лежать у додатку специфікації, не в коді продукту.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-design.md` (§3 «Стенд узгодженості», §4 «Периферія»).

## Global Constraints

- Бюджет платних викликів — до $2.00 (погоджено власником 29.11.2026), рахується за приростом `C:\tmp\continuity-bench\spend.json`.
- Базовий прогін — `pilot-haiku-pj-diag2` (Haiku 5.5, v4 у `prompt_json`, `--set dev --subset head-55k-each`, char_budget 80000).
- Критерії (§4): частка валідних відповідей пам’яті не нижча; знахідок `check.py` на тих самих сценах не більше; обсяг подій пам’яті (додавання, зміни, закриті лінії, змінені слоти) порівнянний.
- Запуски `verify.py`/pytest — з `C:/tmp/wv5`.

## Review Focus

- Кеш стенду: збірка v5 не має підхопити збірку v4 (ключ містить роль із `response_mode` і код).
- Зіставлення збірки базового прогону: якщо однозначно не знаходиться, порівняння подій пам’яті позначається як неповне, а не підбирається.

---

### Задача 1 (inline): стенд на `json_schema`

- `scripts/continuity_bench/mirror.py`: `MEMORY_RESPONSE_MODE = 'json_schema'`, коментар про #365 оновити.
- `scripts/continuity_bench/inputs.py`: ключ збірки (`<серія>-<конфіг>-<digest>`) записати в `stats['built']`, щоб прогін називав свою збірку.
- `tests/continuity_bench/test_cb_inputs.py::test_memory_role_is_product_default_with_stand_provider`: очікує `json_schema`; тест на `stats['built']`.
- Гейт: `tests/continuity_bench` + `check_docs.py`.

### Задача 2 (платна, контролер): прогін якості K2 на Haiku

- `run.py --plan --set dev --subset head-55k-each --configs K2 --model claude-haiku-5-5`, потім `--paid --label v5-haiku-k2`, `--report`.
- K2 (картки й склад) покриває рішення ядра, лінії, `entity_ids` і локації; кожен запит пам’яті — жива проба справжнього тіла на Haiku.
- K1 — лише якщо після K2 і проби Sonnet лишається бюджет на оцінку `--plan`.

### Задача 3 (платна, контролер): жива проба Sonnet

- Скрипт у додатку `docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-quality/`: відтворює збірку K2 з кешу Haiku, перехоплює тіла запитів пам’яті, бере сцену з найбільшою схемою (найбільше рядків `core` і значень переліків) і надсилає те саме тіло на Sonnet 5.5 з `max_tokens` 64 через продуктовий `anthropic_complete`.

### Задача 4: порівняння й висновок

- Скрипт у тому ж додатку: події пам’яті за видами з журналів збірок (`built/*.pkl`) обох прогонів, частка валідних відповідей (`memory_calls`, `memory_retries`), знахідки `check.py` з `results.json`.
- README додатка з таблицею, витратами й висновком; рядок у специфікації §4 і відоме обмеження SPEC.MD про живу пробу оновити за результатом.
