# Поля героя в перевірці фактів і розмітці учасників — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** поле героя йде в перевірку фактів і розмітку учасників з підписом «Анна · одяг: Халат» і порівнюється з іншими фактами про героя (#760).

**Architecture:** `CheckRecord` знає код поля й ім'я картки. Запити беруть підпис із `Record.label`, а герой додається до сутностей під час читання розмітки. Збережені рядки не змінюються.

**Tech Stack:** Python, pytest, ES-модулі з node-тестами.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-27-fact-slot-label-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR.

## Global Constraints

- Підпис: `{ім'я} · {поле}: ` або `{поле}: ` без картки; ім'я — `card.name`; ID героя в текст не потрапляє.
- `key`, `records_sha`, ключ знахідки, `FactSide`, рядки `fact_tags` і `prompt_id` не змінюються.
- Вхід перевірки читає лише через `peek_*`: жодна залежність не записується.

## Review Focus

- Твір без карток або з видаленою карткою: лише назва поля, жодної нової сутності.
- Два герої з однаковим текстом і цитатою: кожна знахідка має свого героя.
- Рішення судді про звичайні факти лишаються чинними й не оплачуються вдруге.
- Модель відповіла текстом факту замість номера: з підписом і без нього.
- Контрольні точки, збережені до зміни, читаються.

### Task 1: Перевірка фактів

**Files:** Modify `src/storygen/memory/projection.py`, `src/storygen/factcheck/{models,tagging,buckets,judging}.py`, `src/storygen/generation/fact_check_{input,run,view}.py`; Test `tests/factcheck/test_logic.py`, `tests/generation/test_fact_check_{input,run,view}.py`

**Produces:**
- `projection.slot_label(slot: str | None, owner: str | None, language) -> str`; `projection.slot_of(event, names) -> tuple[str | None, str | None]`
- `Record.label: str = ''`, `Record.line`; `tagging.with_owners(tags, owners: dict[str, str]) -> dict[str, Tag]`
- `CheckRecord.slot`, `CheckRecord.owner`; `fact_check_input.find_fact(records, side, source=None) -> CheckRecord | None`
- `fact_check_view.judged_sha(prose, slots) -> str`, `judge_valid(view, finding, slots)`, `is_pending(view, finding, threshold, slots)`

- [ ] Тести 1–12 специфікації; запуск: нові падають.
- [ ] Код; `pytest tests/factcheck tests/generation -k "fact" tests/memory` — зелені. Коміт.

### Task 2: Розмітка учасників

**Files:** Modify `src/storygen/memory/entity_marking.py`, `src/storygen/storage/memory_entities.py`; Test `tests/memory/test_entity_marking.py`, `tests/generation/test_entities_plan.py`

- [ ] Тести 14–15; запуск: падають.
- [ ] `EntityRecord.slot`, `EntityRecord.owner` (типово `None`), підпис у `records_text`, заповнення в `entity_targets`. Коміт.

### Task 3: Панель, чат, специфікація, довідка

**Files:** Modify `src/storygen/web/static/facts-panel.js`, `src/storygen/mcp/bridge.py`, `docs/spec-sections/{FACT-CHECK,MEMORY-ENTITIES,MCP-BRIDGE}.md`, `docs/verification/traceability/`, `docs/site/{uk,en}/fact-check.md`, `docs/site/sync.json`; Test `tests/web/js/facts_panel.mjs`, `tests/mcp/test_bridge_fact_check.py`

- [ ] Тест 13 і поля в `get_fact_findings`; запуск: падають.
- [ ] Код, FACT-CHECK-S13, решта правок зі специфікації; `python scripts/check_docs.py` — без помилок. Коміт.

### Завершення

- [ ] Рев'ю гілки, перебазування, повний гейт, крос-рев'ю, PR із `Closes #760`, зняти `in-progress`.
