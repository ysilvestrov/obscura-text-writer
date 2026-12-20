# План: порожній слот ядра в пам'яті (A+B)

Спека: `docs/superpowers/specs/2026-12/2026-12-20-empty-core-slot-design.md` (затверджено 2026-12-20).
Один PR. Виконання — inline (`superpowers:executing-plans`): розмір S, кожна задача — до двох файлів коду плюс тести,
нових рішень поза спекою немає.

## Задача 1 — `fill_empty_slots` і розбір відповіді

`memory/wire_v4.py`: `EMPTY_SLOT_TEXT`, `EMPTY_SLOT_WARNING`, `fill_empty_slots(data, bounds, language) -> (data, filled)`,
`empty_slot_warnings(filled, language)`. `memory/wire_v5.py`: `check_v5(..., language, filled)` і
`wire_v5_events(..., language)` заповнюють на шляху етапу (`trimmed` / `trim`). `memory/journal.py`: аргумент
`language` у `parse_memory_result`, заповнення v4 і v5 після `fill_retire_text`, попередження після попереджень ліміту.
`generation/stages.py` передає мову твору. Ключ `memory.empty_slot_filled` у `i18n.json` (uk, en).

Тести (`tests/memory/test_empty_core_slot.py`): заповнення `carried`/`company` uk і en, вхід не мутується;
пробільний текст; інші слоти, статуси, нерядковий текст лишаються; v4 і v5 через `parse_memory_result` — журнал і
точні попередження; порожній `clothing` — `schema`; без доказів — `evidence_count`; суворі `check_v4`/`check_v5`;
`diagnostic(..., 'en')`; етап пам'яті `execute_stage` — `completed`.

## Задача 2 — перегляд ядра

`memory/core_review.py::captured_wire`: те саме правило з мовою твору. Тест у `tests/memory/test_core_review.py`.

## Задача 3 — промпт і MEMORY-002

Речення в `memory_delta_{uk,en}_v5.txt`; абзаци й сценарії S22, S23 у `docs/spec-sections/MEMORY-002.md`, довжина промпту
у відомих обмеженнях; `@pytest.mark.req('MEMORY-002')`. Платна проба промпту (дозвіл власника). Гейт, cross-review, PR.
