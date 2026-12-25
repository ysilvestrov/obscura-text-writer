# Застарілий стан героя на початку нової книги — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** перша сцена героя в новій книзі серії має секцію «ЗМІНИВСЯ ДЕНЬ» з проміжком від кінця попередньої книги (#707).

**Architecture:** проміжок рахує одна чиста функція `series_gap` над журналом і календарем знімка; етапи письма, MCP, пам'ять і перегляд ядра лише показують його. `day_change` не змінюється.

**Tech Stack:** Python 3.12, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-series-day-change-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; завдання малі й спираються одне на одне.

## Global Constraints

- Запити, межі й залежності без секції — ті самі байт у байт.
- Тексти секцій — дослівно зі специфікації, українською й англійською.
- Промпти, схема відповіді й каталог пам'яті не змінюються.

## Review Focus

- Стани з двох книг, одна з яких закінчилася того самого дня: секції немає.
- Вимкнено всі слоти героя: секції для письма немає, для пам'яті є.
- Запис зі старішого знімка після оновлення: проміжок відомий.
- Недатована сцена, що не перша в книзі: «щонайменше».
- Два протагоністи: своя секція в кожного.

### Task 1: Проміжок

**Files:** Modify `src/storygen/memory/series_calendar.py`; Test `tests/series/test_series_day_change.py` (новий).

**Interfaces:** Produces `SeriesGap(number: int, days: int, at_least: bool)`; `series_gap(reader, story, scenes, scene, character_id, journal, hidden=()) -> SeriesGap | None`; `gap_text(gap, language) -> str` — проміжок із «~» і «щонайменше».

- [x] Тести на кожен рядок першого пункту розділу 4 специфікації, з точними значеннями `SeriesGap`; червоні через відсутній імпорт.
- [x] Реалізація; зелені; коміт.

### Task 2: Етапи письма й MCP

**Files:** Modify `generation/context_labels.py`, `generation/context.py`, `application/writing_context.py`; Test той самий файл.

**Interfaces:** Consumes Task 1. Produces `writer_day_change(scene, scenes, tracked, names, language, story=None, *, reader=None, journal=None, hidden=(), forwarded=())`.

- [x] Тести: точний текст двома мовами; brief, draft, edit, rewrite і MCP; місце після пам'яті; приховані слоти.
- [x] Реалізація; зелені, також `tests/generation/test_writer_day_change.py`; коміт.

### Task 3: Пам'ять, перегляд ядра, залежність

**Files:** Modify `generation/memory_request.py`, `generation/memory_build.py` (`SECTION_CATEGORIES`), `generation/context.py`, `storage/snapshots.py`, `memory/core_review.py`; Test той самий файл і `tests/series/test_series_calendar.py`.

- [x] Тести: точний текст, `bounds.day_change`, звужений каталог, прохід фактів, `core_review` з межами й без; селектор `series_moment` лише із секцією; версія без нього свіжа. `test_the_memory_stage_is_the_same_with_and_without_the_calendar` змінюється за SERIES-S17: календар додає лише секцію межі книг.
- [x] Реалізація; журнал запиту пам'яті передається в `make_context` як `accepted_journal`; коміт.

### Task 4: Документація

- [x] CONTEXT-002, MEMORY-002, MEMORY-003, SERIES-S17, MCP-BRIDGE, MEMORY-CONFIRM; простежуваність; довідка сайту двома мовами з `check_site.py --rehash`; `check_docs.py`; коміт.
