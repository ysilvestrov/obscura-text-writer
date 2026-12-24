# Локації у знімку серії — план ядра

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** знімок серії копіює картки локацій з обстановкою і зберігає відповідність місць, завдяки якій успадкована пам'ять підбирається за місцем.

**Architecture:** новий модуль `storage/series_locations.py` готує місця джерел і пише картки в одній транзакції зі знімком. Журнал не змінюється: `places` знімка читає `ContextView.location_aliases`, а споживачі додають його до карти об'єднань. Правила додавання спільні з імпортом `locations.md`.

**Tech Stack:** Python 3.12, SQLite, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-locations-design.md`

Спосіб виконання: `executing-plans` у цій сесії, бо задачі спираються на інтерфейси одна одної. Обв'язка (API, кнопка, тексти, сайт, SPEC) — окремий план після наскрізного рев'ю ядра.

## Global Constraints

- `SERIES_START_SCHEMA` лишається 1, міграції немає; поля `places` і `given` пишуться лише непорожніми.
- `location_ids` у журналі не змінюються ніколи.
- Поведінка імпорту `locations.md` не змінюється; його тести проходять без правок.
- Книга без `places` дає ті самі селектори, запити й відбитки.
- Картки, `given` і `series_start_version_id` — одна транзакція.

## Review Focus

- У книзі-джерелі знімок старий, а журнал несе місця ще давнішої книги: місце має знайтися (Task 3).
- Книга вже має картку з назвою об'єднаної картки джерела: пам'ять і обстановка йдуть на головну (Task 3).
- Автор видалив відомість, а потім об'єднав картки: оновлення її не повертає (Task 2).
- Картка повна: знімок є, відомість додається пізніше (Task 2).
- Збій посеред запису: ні карток, ні версії, ні файлу (Task 2).

---

### Task 1: Правила додавання приймають готові місця

**Files:** Modify `src/storygen/locations_import.py`; Test `tests/series/test_series_locations.py` (новий).

**Interfaces — Produces:**
`merge_items(cards, items, positions=None) -> ItemsMerge(entries, conflicts, skipped_repeats, dropped)`; `items: list[tuple[str, str, list[tuple[str, str, str]]]]` — (ID картки, шлях, [(аспект, текст, цитата)]); `dropped: list[tuple[str, str, str]]` — (ID з `items`, аспект, текст). `positions=None` — правила імпорту, понад 200 відомостей дає `LocationImportError`. `positions` (позиції активних сцен) — правила знімка: покриття, стіни, стеля порівнюються з найранішою відомістю групи, зайві відомості йдуть у `dropped`.

- [ ] Тести: стіни «чорні» від початку й «білі» від сцени 2, входять «білі» → одна розбіжність на «чорні»; «білі», потім «чорні», входять «білі» → нічого; лише відомість від сцени в кошику → додано; 200 відомостей і одна нова → `dropped` з нею, без винятку.
- [ ] `merge_places` переходить на `merge_items`; тести імпорту зелені без правок.
- [ ] Коміт.

### Task 2: Копіювання карток і обстановки в транзакції знімка

**Files:** Create `src/storygen/storage/series_locations.py`; Modify `src/storygen/storage/series.py`, `src/storygen/storage/repository.py` (`save_version_in_transaction`: JSON для `series_start`); Test `tests/series/test_series_locations.py`.

**Interfaces — Produces:**
- `source_places(repo, sources: list[dict]) -> list[SourcePlaces]`; `SourcePlaces(story_id, cards, entries, aliases)` — `entries` за ID головної картки на позиції останньої активної сцени.
- `copy_locations(db, story_id, sources, given) -> Copied(given, summary, full)`; `summary = {'cards', 'entries', 'conflicts', 'scenes'}`, `full` — шляхи повних карток.
- `refresh_book(repo, story_id, expected_revision) -> Refreshed(story, warnings, locations)`; `refresh_snapshot` повертає його `(story, warnings)`.
- `_save_start(repo, story_id, expected_revision, build)`, `build(db) -> str`.

- [ ] Тести зі специфікації: вкладені й об'єднані картки; чинні стіни; кошик; однойменне місце; видалене не повертається (власна копія, розбіжна стіна, після об'єднання в книзі й у джерелі); нове додається; старий знімок `fresh`; межа 200 з повторною спробою; `scenes` без порожньої вкладеної картки; `CARD_NAME_CLASH` без карток; збій запису без слідів; `save_decisions` зберігає поля.
- [ ] Реалізація; усі `tests/series` зелені без правок.
- [ ] Коміт.

### Task 3: Пам'ять за місцем

**Files:** Modify `src/storygen/storage/series_locations.py`, `storage/context_view.py`, `storage/locations.py` (`scene_neighbourhood(cards, location_ids, aliases=None)`), `storage/snapshots.py`, `storage/memory_entities.py`, `memory/forwarding.py`, `generation/context.py`; Test `tests/series/test_series_locations.py`, `tests/series/test_series_invariance.py`.

**Interfaces — Produces:** `correspondence(db, story, sources, journal) -> dict[str, str]`; `ContextView.location_aliases -> Mapping[str, str]`.

- [ ] Тести: запис джерела в околиці скопійованого місця, вкладеного, після об'єднання в книзі; об'єднана в джерелі А і своя А в книзі; ланцюжок 1 → 2 → 3 зі старим знімком книги 2; назва місця в таблиці пам'яті; вихід із серії й повернення; зміна успадкованого запису з місцем проходить `carry_step` після оновлення; чернетка пізнішої сцени застаріває, прийнята проза й пам'ять — ні; книга без місць має ті самі поля й селектори.
- [ ] Реалізація.
- [ ] Коміт.

### Task 4: Наскрізне рев'ю ядра

- [ ] `tests/series`, `tests/memory`, `tests/storage`, `tests/authoring` зелені.
- [ ] Прогін на копії бази власника: 51 картка, 184 відомості, записи за місцем 15 / 2 / 1.
- [ ] Незалежне рев'ю гілки свіжим агентом; знахідки записати на початку плану обв'язки.
