# План: пам'ять обрізає зайві додавання (#479)

Спека: `docs/superpowers/specs/2026-12/2026-12-18-memory-add-limit-trim-design.md` (затверджено 2026-12-18).
Один PR, `Closes #479`. Виконання — inline (`superpowers:executing-plans`): зміна розміру S, кожна задача — до двох файлів
коду плюс тести, нових рішень поза спекою немає.

## Задача 1 — `trim_adds` і `add_limit_of`

`memory/wire_v4.py`: `add_limit_of(category, bounds)` — `bounds.get('fact_limit', FLASHBACK_FACT_LIMIT)` для фактів
спогаду, інакше 3; `trim_adds(data, bounds) -> (data, dropped)` — копія з першими `limit` елементами `<category>.add`,
`dropped` — `[(category, limit, given)]` у порядку `CATEGORIES`; не-dict, не-dict категорія чи не-список `add` лишаються.
`check_v4` не змінюється. Константа `ADD_LIMIT_WARNING` і `add_limit_warnings(dropped)`.

Тести (`tests/memory/test_add_limit_trim.py`): 5 timeline + 4 facts → перші 3 кожної, `dropped` точний, вхід не
мутований; рівно 3 → `dropped == []`; спогад: `fact_limit` 10 → 10 лишаються, 11 → 10; старі межі без `fact_limit` → 6/7;
не-список `add` без змін; межі `trim_adds` збігаються з `check_v4` (3 без `add_limit`, обрізане 4 → без `add_limit`).

## Задача 2 — розбір відповіді v4/v5 і попередження

`memory/journal.py::_parse_memory_data`: v4 — `trim_adds` після `split_joined_evidence`, перед `check_v4`;
v5 — `check_v5(..., trimmed=list)` і `wire_v5_events(..., trim=True)` у `memory/wire_v5.py`. Попередження — у
`warnings`. Ключ `memory.add_limit_trimmed` у `i18n.json` (uk, en).

Тести: `parse_memory_result` v4 і v5 із 5 `timeline.add` → 3 події з текстами перших трьох, точне попередження;
відкинутий 4-й з порожнім `text` не дає порушення; порушення в лишеному елементі має мітку v5 `add[i]`;
`check_v5` без `trimmed` повертає `add_limit`; дві категорії → два попередження в порядку категорій;
`localization.diagnostic(..., 'en')` перекладає попередження; етап пам'яті (`execute_stage`) — `completed`,
`memory_warnings` точні.

## Задача 3 — перегляд ядра

`memory/core_review.py::captured_wire`: `trim_adds` перед `MemoryWireV4.model_validate`. Тест: v5-відповідь з 5
`timeline.add`, 4-й з порожнім `text` → `captured_wire` не `None`, у `timeline.add` три записи, `has_wire` — `True`.

## Задача 4 — MEMORY-002

Три абзаци й сценарій S20 за спекою (розділ «Зміни MEMORY-002»), `@pytest.mark.req('MEMORY-002')` на тестах S20.
Гейт, cross-review, PR.
