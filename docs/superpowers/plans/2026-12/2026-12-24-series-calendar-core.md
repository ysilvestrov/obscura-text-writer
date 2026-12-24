# Календар серії, ядро — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** запити книги серії показують, скільки часу минуло від подій попередніх книг.

**Architecture:** знімок серії зберігає `times` (книга й зсув кожної події) та `calendar` (місця книг на осі). `memory/series_calendar.py` рахує давність відносно сцени; `memory_projection` додає позначки до рядків і блок календаря до проєкції, тож усі чотири читачі беруть їх з одного місця.

**Tech Stack:** Python 3.12, SQLite, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-calendar-design.md`

Спосіб виконання: `executing-plans` у цій сесії. Обв'язка (стан, підказка, «майбутнє» приквела, документація, браузер) — окремий план після наскрізного огляду ядра.

## Global Constraints

- `SERIES_START_SCHEMA` лишається 1, міграції немає; `times` і `calendar` необов'язкові.
- Без `calendar` у поточному знімку запити й відбитки ті самі байт у байт; етап пам'яті не змінюється ніколи.
- Давність: до 59 днів — дні, далі місяці по 30,4375 дня; завжди «~».
- У запиті немає назв книг, лише номери.
- `links.py` не змінюється.

## Review Focus

- Книга, у якій перша сцена не має позначки: усе «час невідомий», а не нуль (Task 1).
- Недійсна дата на зразок `31.02.2024` не валить запит (Task 1).
- Журнал сцени, який ще вказує на старий знімок (Task 2).
- Спогад у книзі серії (Task 2).
- Запит, який не вміщається: позначки й блок лишаються після добору пам'яті (Task 3).

---

### Task 1: Час у знімку

**Files:** Create `memory/series_calendar.py`; Modify `book/series.py`, `storage/series.py`; Test `tests/series/test_series_calendar.py` (новий).

**Interfaces — Produces:**
- `days(moment_key) -> float`, `scene_offset(first, scene) -> int | None`, `first_scene(scenes)`, `elapsed_text(days: int, language) -> str`;
- `book.series.event_times(repo, story, journal) -> dict[str, list]`, `book.series.series_calendar(stories, story, times, ends, numbers) -> dict`;
- поля `times`, `calendar` знімка; `save_decisions` їх переносить.

- [ ] Тести: межі `elapsed_text` обома мовами; `scene_offset` (спогад першим, `Рік 5`, дати, різні види, недійсна дата, без позначки); `times` і `calendar` знімка трьох книг; ланцюжок зі знімком джерела з `times` і без; недоступна версія; біблія без часу; `save_decisions`.
- [ ] Реалізація. Коміт.

### Task 2: Позначки біля записів

**Files:** Modify `memory/series_calendar.py`, `memory/projection.py`, `generation/context.py`, `generation/context_labels.py`; Test той самий файл.

**Interfaces — Produces:** `SeriesCalendar.read(repo, story, scenes, now) -> SeriesCalendar | None`, `.mark(event, language) -> str`; параметр `calendar=None` у `memory_items` і `project_memory`.

- [ ] Тести: рядки всіх категорій і ядра; пізніша сцена; невідомий час; книга поза віссю; старий журнал після оновлення; «минуле», пізніше за сцену; спогад.
- [ ] Реалізація. Коміт.

### Task 3: Блок календаря в чотирьох запитах

**Files:** Modify `memory/series_calendar.py`, `memory/projection.py` (`MemoryProjection.calendar`), `generation/context.py`, `generation/audit_context.py`, `generation/literary_context.py`, `application/writing_context.py`; Test той самий файл.

**Interfaces — Produces:** `.block(language) -> str`; `memory_projection(…, now=None)`.

- [ ] Тести: повний блок обома мовами; місце секції; чат; Ревізор; літературний редактор датує від рецензованої сцени; добір пам'яті; етап пам'яті байт у байт; інваріантність.
- [ ] Реалізація. Коміт.

### Task 4: Залежність від першої сцени

**Files:** Modify `dependency_models.py`, `storage/snapshots.py`; Test той самий файл.

- [ ] Тести: селектор є лише з календарем; правка першої сцени робить застарілою чернетку сцени 3, а завдання й проза чинні; версія без селектора лишається чинною.
- [ ] Реалізація. Коміт.
