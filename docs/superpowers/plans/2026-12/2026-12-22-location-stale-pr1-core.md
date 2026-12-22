# Застаріла обстановка, PR 1: ядро

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Записи сцени зникають із карток місць, до яких вона більше не належить; розбіжність без цитати не показується; прибрана розбіжність не змушує перечитувати інші сцени.

**Architecture:** Чисті правила — у `location_setting.py`, транзакції — у `storage/location_setting.py`. Місця, що зберігають нові `location_ids`, викликають прибирання після всіх збережень своєї транзакції.

**Tech Stack:** Python 3.12, Pydantic, SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-22-location-stale-setting-design.md`, §2–§4.

Виконання: у цій сесії (`superpowers:executing-plans`), бо задачі ділять один модуль правил.

## Global Constraints

- Прибирання не викликає моделей і не міняє відомостей `author`/`imported`, джерел `by='model'` і розбіжностей `kept`.
- `also` тримає до 20 джерел; `None` — хто повторив, невідомо.
- GET нічого не пише.
- Повторний етап з тією самою відповіддю не змінює карток.

## Review Focus

1. Місце сцени змінено й повернуто без перечитування: сцена має чекати (задача 3).
2. Склеювання назви міняє місця кількох сцен одразу: скинутий ключ не перезаписує старий об'єкт сцени (задача 3).
3. Розбіжність показано за сценою з `also`, бо в першої цитати вже немає: «Змінилось зі сцени» береться від показаної (задача 4).
4. Сцена розбіжності в кошику: розбіжність показується, як досі (задача 4).
5. 21-ша сцена підтверджує розбіжність: `also` стає `None`, старе обнулення ключів працює (задача 1).

### Task 1: `LocationConflict.also`

**Files:** `src/storygen/location_entries.py`, `src/storygen/location_setting.py`, `src/storygen/locations_import.py`; тести `tests/test_location_setting.py`, `tests/test_location_entries.py`.

**Produces:** `LocationConflict.also: list[EntrySource] | None = None` (не пишеться, коли `None`); `CONFLICT_SOURCES = 20`; `_confirm(conflict, source, positions)`; `_leave(conflict, scene_id, origins, positions) -> LocationConflict | None`.

- [ ] Тести:
  - нова розбіжність етапу має `also==[]`; payload розбіжності без `also` не змінюється;
  - `s5` повторює відкриту розбіжність `s3` → `also==[s5]`; повтор тієї самої сцени й повтор `kept` нічого не додають;
  - перша — завжди найраніша сцена: `s2` повторює розбіжність `s3` → `scene_id=='s2'`, `also==[s3]`;
  - 21-ша інша сцена → `also is None`;
  - повторний етап `s3` без цієї розбіжності при `also==[s5]` → веде `s5`, `reopened_scene_ids==[]`;
  - те саме при `also==[]` → розбіжність зникла, `reopened_scene_ids==[]`; при `None` — як досі;
  - зникла відомість → ключі втрачають сцена розбіжності й усі з `also`;
  - однакова повторна відповідь сцени, що веде, і сцени з `also` лишає картки рівними.
- [ ] Реалізація. Інваріант: перша сцена найраніша серед активних, `also` — за позицією. Повтори записує лише етап (`origin='memory'`).
- [ ] `pytest tests/test_location_setting.py tests/test_location_entries.py -q` → зелено; коміт.

### Task 2: чисті правила прибирання

**Files:** `src/storygen/location_setting.py`; тест `tests/test_location_setting.py`.

**Produces:**
- `leave_places(cards, scene_id, positions, kept: set[str], *, watchers) -> tuple[list[StoryLocation], list[str]]` — картки без слідів сцени на картках, чиєї канонічної немає в `kept`, і сцени, чиї ключі скинути;
- `live_conflicts(cards, positions, says: Callable[[str, str], bool], *, watchers) -> tuple[list[StoryLocation], list[str]]` — картки без відкритих розбіжностей, яких не підтверджує жодна сцена.

- [ ] Тести `leave_places`: відомість без інших джерел зникає; з іншим джерелом лишається й переякорюється; `author`, `imported`, джерело `by='model'` і `kept` лишаються; відкрита розбіжність `origin='model'` зникає; картка, злита в `kept`, не чіпається; порожній `kept` знімає все.
- [ ] Тести `live_conflicts`: без живих зникає; веде наступна жива; `imported` лишається; `kept` лишається.
- [ ] Реалізація; тести зелені; коміт.

### Task 3: прибирання під час зміни місць

**Files:** `src/storygen/storage/location_setting.py`, `storage/authoring.py`, `storage/locations.py`, `storage/scene_metadata.py`; тест `tests/storage/test_location_setting_store.py`.

**Produces:** `leave_moved_places(repo, db, story_id, scene_ids) -> list[str]` — читає свіжий стан, пише змінені картки, ставить `place_setting_key=None` сценам, із яких щось знято (їх повертає), і сценам, які правило назвало. Ревізії книги не піднімає: її піднімає викликач.

- [ ] Тести через `repo.update_scene_plan`, `remove_scene_place`, `glue_location`:
  - «Дім / Вітальня» → «Ліс»: відомості сцени зникли з «Дім / Вітальня», ключ `None`;
  - «Дім / Вітальня» → «Дім / Кухня»: відомості лишилися, ключ лишився;
  - туди й назад без перечитування: `setting_skip` дає `None`;
  - зміна плану без зміни місць нічого не прибирає;
  - вилучене місце моделі: записи зникли;
  - склеювання міняє дві сцени, одна скидає ключ іншої: в обох у базі `None`.
- [ ] Реалізація: виклик після всіх `_save_scene` транзакції, лише коли `location_ids` змінилися. `sync_story_cast` — так само для сцен, які він зберіг.
- [ ] Тести зелені; коміт.

### Task 4: розбіжність без цитати

**Files:** `src/storygen/storage/location_setting.py`, `storage/locations.py`, `web/routes_locations.py`; тести `tests/storage/test_location_setting_store.py`, `tests/web/test_location_entries_api.py`.

**Consumes:** `live_conflicts` (задача 2), `entries_material_in_transaction`.

- [ ] Тести:
  - нова проза без цитати: `GET …/locations` не показує розбіжності, у базі вона є;
  - цитата лише в плані: показує;
  - сцена в кошику: показує;
  - цитата зникла в першої сцени, є в `also`: показано другу, `from_scene` починає відомість від неї;
  - розв'язання прихованої розбіжності: 404 з наявним текстом;
  - `apply_scene_setting` іншої сцени з тим самим текстом пише нову розбіжність, а не повтор прихованої.
- [ ] Реалізація. `says` істинне для сцени без прози й плану, неактивної, і (в `apply_scene_setting`) для самої сцени етапу: її розбіжності знімає повторний етап і має впізнати за текстом.
- [ ] Тести зелені; коміт.

Далі — наскрізне рев'ю ядра й окремий план обв'язки: вимога LOCATION-ENTRIES, трасування, сайт uk/en.
