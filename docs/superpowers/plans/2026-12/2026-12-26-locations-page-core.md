# Локації, PR 1: серверне ядро

> **Для виконавця:** `superpowers:executing-plans` (усе в цій сесії: завдання тісно зв'язані одним виглядом). Кроки — `- [ ]`.

**Мета.** Вигляд локацій каже, звідки кожна відомість, які місця поза планом, які пари справді дублікати й що зараз отримує Белетрист.

**Спека:** [2026-12-26-locations-page-look-design.md](../../specs/2026-12/2026-12-26-locations-page-look-design.md) §2, §3, §4 (без `nested`), вигляд `disagreements` з §5.

**Будова.** Нові поля моделі пишуть копіювання й імпорт; виведення для старих відомостей — новий модуль `storage/location_sources.py`, лише читання; правило дублікатів — чиста функція в `locations.py`, перенесена з проби. План сторінки пишеться після наскрізного читання ядра.

## Загальні обмеження

- Старий payload картки лишається байт у байт: нові поля з `exclude_if`.
- Виведене не зберігається й має `likely: true`.
- У репозиторії лише вигадані місця.
- Межі з PR 2: вигляд `disagreements[]` тут, дія `settle` там; діалог і рядок «Переглянути пропозицію» — разом із §6 у PR 2, до того пропозиція стоїть на сторінці, як зараз; `nested` і `dismissed` — PR 2.

## На що дивитися

- Відомість є і в знімку, і в файлі: обидва джерела.
- Книгу-джерело видалено: `title: null`, вигляд не падає.
- Старий знімок без `given`: джерела немає, картка видима.
- Злита картка в книзі-джерелі: книга все одно знайдена.
- «Прийняти обидва» на відомості з 20 джерелами: межа моделі не порушена.

### Завдання 1. `given` і його запис

**Файли:** `location_entries.py`, `locations_import.py`, `storage/series_locations.py`, `storage/locations.py::import_entries`, `storage/import_store.py`; тести `tests/test_location_entries.py`, `tests/series/test_series_locations.py`, `tests/web/test_location_import.py` (або чинний файл імпорту).

**Дає:** `EntryGiven{kind:'book'|'file', story_id|name}`; `LocationEntry.given`, `LocationConflict.given: EntryGiven | None`; елемент `offered` у `merge_items` має необов'язковий четвертий член `given`; `import_entries(db, story_id, markdown, name=None)`.

- [ ] Тести: `given` лише для `imported`/`author`; `book` вимагає `story_id`, `file` — `name`; dump без `given` не має ключа; копія з книги 1 через книгу 2 у книгу 3 має `story_id` книги 1; розбіжність знімка має книгу; імпорт файлу `місця.md` дає `file`/`місця.md` і відомості, і розбіжності; повтор не змінює `given`.
- [ ] Реалізація, тести зелені, коміт.

### Завдання 2. Джерела прийнятого

**Файли:** `storage/locations.py::resolve_conflict`, `edit_entry`; `tests/web/test_location_entries_api.py`.

- [ ] Тести: `replace` — джерела (сцена й цитата) або `given` розбіжності, старих немає; `from_scene` — джерела розбіжності; `both` — наявні плюс розбіжності, без повтору сцени, не більше 20; `edit_entry` лишає обидва. Повторний етап сцени авторську відомість із джерелом цієї сцени не змінює.
- [ ] Реалізація через `location_setting.conflict_sources(conflict) -> list[EntrySource]` (для `imported` — порожньо). Чинний тест «Замінити лишає джерела» змінюється свідомо (спека §2). Коміт.

### Завдання 3. Дублікати

**Файли:** `locations.py`, `storage/locations.py::suggestions`; `tests/memory/test_locations_parse.py`, `tests/storage/test_story_locations.py`.

**Дає:** `alike(a, b) -> bool`, `duplicate_pairs(cards: Mapping[str, Card]) -> list[tuple[str, str]]` (правило `new_pairs` проби без відхилених).

- [ ] Таблиця випадків: спільний батько й схожі назви; «Кімната 1»/«Кімната 2» — ні; «Коридор» двох різних будинків — ні, двох схожих — так; коренева й одна вкладена — так, дві вкладені — ні; предок — ні; батьки, злиті один в одного — як спільний.
- [ ] Реалізація, коміт.

### Завдання 4. Вигляд

**Файли:** створити `storage/location_sources.py`; `storage/locations.py::locations_view`, `_entry_view`; `tests/web/test_locations_api.py`, `tests/series/test_series_locations.py`.

**Дає** (для сторінки):
- `entries[].given: [{kind, title|name, likely}]`, `entries[].sources: [{scene_id, scene_title, position, quote, kind}]`, `conflicts[].given`;
- `locations[].outside_plan: bool`;
- `disagreements: [{aspect, current_entry_id, options: [{entry_id, card_id, text}]}]`;
- `suggestions[].lost: 'a'|'b'|null`, пари з `lost` першими.

- [ ] Тести: точні значення кожного поля; усі рядки «На що дивитися»; кожна умова `outside_plan` окремим випадком; `cards_digest` і `entries_value` не змінюються від `given`.
- [ ] Реалізація. Виведення читає знімок і файли лише тоді, коли є `imported` без `given`; розбір файлу кешується за текстом.
- [ ] Проба на базі власника через нові функції: 58→11, 5, 40/9. Коміт.

### Після ядра

Наскрізне читання diff від `origin/main`, запис знахідок, тоді `2026-12-26-locations-page-harness.md`.
