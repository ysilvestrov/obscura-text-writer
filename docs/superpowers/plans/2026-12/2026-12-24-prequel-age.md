# Вік героя в приквелі — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** запобіжник щодо неповнолітніх не приймає вік, який герой має лише в пізнішій книзі серії.

**Architecture:** `memory/series_calendar.py` рахує відстань від сцени до книг, з яких прийшов вік; чиста `characters/age.py` віднімає роки; запобіжник і майстер передають одне одному.

**Tech Stack:** Python 3.12, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-prequel-age-design.md`

Спосіб виконання: `executing-plans` у цій сесії; три малі задачі, кожна спирається на попередню.

## Global Constraints

- Роки = `ceil(days / 365.25)`, без допуску.
- Вік із біблії світу й власний вік автора не перераховуються.
- Книга без успадкованого віку календаря не читає; її вердикти ті самі.
- Тексти обома мовами в `i18n.json`; пункт починається з «вік персонажа «».

## Review Focus

- Датований спогад після початку книги з невідомим кінцем (Task 1).
- Книга, що вийшла із серії: шари є, календаря немає (Task 1).
- Сцена приквела вже після початку пізнішої книги: вік як записано (Task 1).
- Друга причина блокування поруч із перерахунком: повідомлення «не має вказаного віку» (Task 2).
- Герой у складі сцени без успадкованого віку поруч із героєм із ним (Task 2).

---

### Task 1: Відстань і вердикт

**Files:** Modify `characters/age.py`, `memory/series_calendar.py`; Test `tests/characters/test_character_age.py`, `tests/series/test_series_prequel_age.py` (новий).

**Interfaces — Produces:** `days_before(reader, story, scenes, scene, story_ids) -> dict[str, tuple[int | None, int | None]]`; `age_distances(reader, story, scenes, scene, cards)` — те саме для книг з успадкованим віком, `{}` без них; `scene_ages(cards, scenes, scene_id, before=None)`; `recounted_ages(cards, scenes, scene_id, before) -> dict[str, EntryLayer]` — учасники, невідомі лише через перерахунок.

- [x] Тести: таблиця вердиктів, 365/366/1096 днів, вік від сцени, спогади, відстані.
- [x] Реалізація. Коміт.

### Task 2: Запобіжник, повідомлення, майстер

**Files:** Modify `rating/guard.py`, `onboarding/ages.py`, `web/static/i18n.json`; Test `tests/series/test_series_prequel_age.py`.

- [x] Тести: блокування `build_context`, номер книги, переклад, перелік з іншою причиною, сексуальний зміст 0, майстер до й після відповіді, календар не читається без успадкованого віку.
- [x] Реалізація. Коміт.

### Task 3: Документація

**Files:** `docs/spec-sections/RATING-002.md` (S04), `docs/verification/traceability/RATING-002.json`, `docs/site/{uk,en}/content-rating.md`, `series.md`, `docs/site/sync.json`.

- [x] S04, посилання зі S02, довідка двома мовами. Коміт. Гейт, cross-review, PR з `Closes #694`.
