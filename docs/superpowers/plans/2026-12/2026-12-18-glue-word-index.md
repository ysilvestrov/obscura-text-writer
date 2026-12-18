# План: індекс слів склеєних назв (#505)

Спека: [2026-12-18-glue-word-index-design.md](../../specs/2026-12/2026-12-18-glue-word-index-design.md).
Один PR. Рефакторингу без зміни поведінки окремо немає: наявні тести не змінюються, нова згортка змінює розбір лише
для пар символів, які `re.IGNORECASE` уже вважав рівними. Виконання — inline (`executing-plans`): обидві задачі малі.

## Задача 1. Індекс і згортка в `src/storygen/locations.py` + тести

- `_glue_pattern(phrase)` → лише вираз; `_glue_char`/`_glue_fold` — посимвольна згортка `NFKD(c.upper().casefold())`
  без комбінованих знаків; `_glue_words(phrase)`; `_glue_index(glued)` (кеш 64); `glue_rules_in(line, glued)`;
  `_glued_spans` пробує лише `glue_rules_in`. Код — як у пробі `505-locations-with-glue-fold.py` (нотатки сесії).
- Тести в `tests/memory/test_locations_parse.py`: точний перелік правил для 500 правил `місце N, двір`; рядок без слів
  правил → `[]`; правило з самої пунктуації пробується; слово-префікс (`кава`/`кавою`); `long, ı` у `long, I` склеєно.

## Задача 2. Речення MEMORY-LOCATIONS і гейт

- `docs/spec-sections/MEMORY-LOCATIONS.md`: речення про відбір — як у розділі «Зміна» спеки.
- `PYTHONIOENCODING=utf-8 python scripts/verify.py` — повністю зелений.
