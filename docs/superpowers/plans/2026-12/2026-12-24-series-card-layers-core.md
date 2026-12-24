# Шари картки, ядро — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** картка з попередньої книги — незмінна основа, а відомості автора замінюють її поля в кожному запиті.

**Architecture:** відомість має необов'язкову позначку `inherited`. `characters/layers.py` дає чинну картку для сцени; проєкція, знайомства, вік, імена й експорт читають її. `storage/series_cards.py` копіює, оновлює й переводить картки.

**Tech Stack:** Python 3.12, SQLite, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-card-layers-design.md`

Спосіб виконання: `executing-plans` у цій сесії. Сторінка, стан, запис знайомств і документація — план обв'язки після наскрізного огляду ядра, у тому самому PR.

## Global Constraints

- Картка без `inherited`: ті самі байти збереження, `card_hash` і запиту.
- «Інше ім'я» й «Знайомий з» об'єднуються, решта полів замінюється.
- `revealed` разом із `later` у запит не йде й нічого не замінює.
- Оновлення без змін не створює нової версії карток.
- У тестах, коді й документації немає імен із творів власника.

## Review Focus

- Власна відомість «від сцени N»: до N діє старе поле (Task 1).
- Два `revealed` віку одного шару (Task 1).
- Копія, яку автор обмежив сценою: старий текст не відкривається раніше (Task 3).
- Книга після приквела бачить те, що в приквелі сховано (Task 3).
- Підробка `inherited` клієнтом (Task 4).

---

### Task 1: Позначка й чинна картка

**Files:** Create `characters/layers.py`; Modify `characters/{models,projection,acquaintance,age,names}.py`, `application/plan_export.py`; Test `tests/characters/test_card_layers.py`.

**Produces:** `EntryLayer(story_id, number, revealed, later)`; `CharacterEntry.inherited: EntryLayer | None` (None не записується); `split_fields(text) -> list[Block(key, label, text, empty)]`; `effective_card(card, active=None, scene=None) -> CharacterRecord` (та сама картка, якщо шарів немає).

- [ ] Тести: межі поля; заміна; `from_scene`; порожнє значення; об'єднання; два шари; два `revealed`; сховане майбутнє; вік; протагоніст; знайомства; імена; експорт; байти без шарів.
- [ ] Реалізація. Коміт.

### Task 2: Заголовки шарів у запиті

**Files:** Modify `characters/{projection,context,service}.py`, `generation/{context_labels,audit_context}.py`, `memory/series_calendar.py`; Test `tests/series/test_series_card_layers.py`.

**Produces:** `project_characters(cards, scenes, scene_id, language='uk', calendar=None)`; `SeriesCalendar.book_elapsed(story_id) -> int | None`.

- [ ] Тести: заголовки обома мовами, з давністю й без; приквел; біблія; Ревізор; без шарів байт у байт.
- [ ] Реалізація. Коміт.

### Task 3: Копіювання, оновлення, перехід

**Files:** Create `storage/series_cards.py`; Modify `storage/series.py`; Test той самий файл.

**Produces:** `inherit_cards(repo, story, source_ids) -> CardsResult(version_id, clash, updated, restored, kept, renamed)`.

- [ ] Тести: позначки першої копії; два шари; порядок за віссю; `later` заново; оновлення; усі випадки переходу; повтор без змін; джерело без переходу.
- [ ] Реалізація. Коміт.

### Task 4: Захист від правки

**Files:** Modify `characters/service.py`, `onboarding/ages.py`, `mcp/character_changes.py`; Test той самий файл.

- [ ] Тести: зміна, видалення, підробка; видалення картки; книга без знімка; вік; перейменування через MCP.
- [ ] Реалізація. Коміт.
