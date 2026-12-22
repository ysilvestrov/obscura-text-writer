# План: пропущене рішення про лінію (#382)

Спека: `docs/superpowers/specs/2026-12/2026-12-22-missing-thread-decisions-design.md` (затверджено 2026-12-22).
Один PR «Closes #382». Виконання — `superpowers:executing-plans` (inline): задачі послідовні, нових рішень поза спекою немає. Кожна задача: тест → падіння → код → зелено → коміт.

## Задача 1 — правило й розбір відповіді етапу

- `memory/wire_v4.py`: `fill_open_threads(data, bounds) -> (data, count)`, `threads_left_open_warnings(count) -> list[str]`.
- `memory/wire_v5.py`: `check_v5(..., undecided: list | None = None)`, `wire_v5_events(..., open_missing: bool = False)`.
- `memory/journal.py`: гілки v4 і v5, попередження після `empty_slot_warnings`.
- `i18n.json`: `memory.threads_left_open` (uk, en).
- Тести: `tests/memory/test_missing_thread_decisions.py`; оновити тест етапу v4 у `test_wire_v4_empty_sections.py`.

## Задача 2 — перегляд ядра, прохід фактів, чат

- `core_review.captured_wire` (v4 і v5) і `facts_pass.parse_pass_answer`.
- Тести: `test_core_review.py` (голова з пропуском, закриття автором), `test_facts_pass.py`, `test_chat_memory.py`.

## Задача 3 — специфікація й завершення

- `MEMORY-002.md` (абзаци, S14, S17, S24), `MEMORY-FACTS.md`. Гейт, cross-review, PR.

## На що дивитися в рев'ю

- Повтор лінії разом із пропуском іншої — відповідь відхилено, а не «виправлено».
- `closed` без доказів поруч із пропуском — `evidence_count`.
- Сцена без ліній з порожнім `threads` — без попередження.
