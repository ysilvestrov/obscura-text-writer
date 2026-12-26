# Підпис полів героя в запитах і в чаті — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** рядок стану зі слотом поза ядром має вигляд «— Анна · одяг: Синій халат», а таблиця пам'яті для чату — `slot_name` і `slot_owner` (#752).

**Architecture:** підпис складає `memory/projection.py::memory_items`, єдине місце, з якого беруть рядки всі запити. Чат отримує поля, які рядки `memory_view` уже мають (#751).

**Tech Stack:** Python, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-26-memory-slot-prompt-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR.

## Global Constraints

- Формат: `— {позначка серії}{ім'я} · {поле}: {текст}{суфікс}`; без імені — `{поле}: {текст}`; ID героя в текст не потрапляє.
- Назви полів — `SlotDef.label_uk` / `label_en`.
- `MemoryItem.text`, ядро, записи без слота, `projection_version`, журнал не змінюються.

## Review Focus

- Книга без жодної картки: підпис без імені й без ID.
- Порожня назва картки не дає « · одяг».
- Прихований автором запис поля не з'являється.
- Стан відсутнього героя поза місцем сцени й далі відфільтровано.
- Запис із позначкою «ядро» від автора має підпис і у відібраному запиті.

### Task 1: Рядок запиту

**Files:** Modify `src/storygen/memory/projection.py`; Test `tests/memory/test_core_projection.py`, `tests/memory/test_scene_core_slots.py`, `tests/memory/test_flashback_memory.py`, `tests/series/test_series_calendar.py`

- [ ] Тести 1–10 специфікації; очікування `test_slotted_states_not_duplicated_in_current_states` стає `— одяг: Синій халат`. Запуск: нові падають на рядку без підпису.
- [ ] `_slot_prefix(event, names, language) -> str` і виклик у рядку звичайного запису після позначки серії.
- [ ] `pytest tests/memory tests/series tests/generation -q` — зелені. Коміт.

### Task 2: Таблиця для чату, специфікація, довідка

**Files:** Modify `src/storygen/application/writing_context.py`, `src/storygen/mcp/bridge.py`, `tests/memory/test_scene_core_slots.py`, `tests/web/test_scene_text.py`, `docs/spec-sections/{MEMORY-SELECT,BOOK-LINEAGE,MCP-BRIDGE,architecture-a6}.md`, `docs/verification/traceability/MEMORY-SELECT.json`, `docs/site/{uk,en}/memory.md`, `docs/site/sync.json`

- [ ] Тести 11–12: `scene_text` дає `('clothing', 'Анна')` в обох сценах і `(None, None)` без слота; `test_memory_rows_match_the_memory_table` має 11 полів. Запуск: падають.
- [ ] `MEMORY_FIELDS` + `slot_name`, `slot_owner`; речення в описі `get_scene_text`.
- [ ] MEMORY-SELECT-S10 і решта правок зі специфікації; `python scripts/check_docs.py` — без помилок. Коміт.

### Завершення

- [ ] Рев'ю гілки, перебазування, повний гейт, крос-рев'ю, PR із `Closes #752`, зняти `in-progress`.
