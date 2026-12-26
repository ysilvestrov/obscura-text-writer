# Сторінка «Локації», частина 1, PR 2: рішення

> Виконавець — `superpowers:executing-plans` у цій самій сесії, без окремих погоджень (`detent-pr-slicing`).

**Мета:** розбіжність злитих карток можна вирішити; вкладені місця з однаковою назвою зливаються разом; пропозиція пошуку каже наслідок кожного вибору, вирішує розбіжності на місці й пам'ятає відмови.

**Спека:** [2026-12-26-locations-page-look-design.md](../../specs/2026-12/2026-12-26-locations-page-look-design.md), §4 (злиття), §5, §6. База — гілка PR 1.

## Обмеження

- Старі виклики без `nested`, `resolutions`, `declined` поводяться як зараз; порожні `settled` і `declined` у картку не пишуться.
- Правила запиту сцени (`merge_disagreements`, `current_entries`) не змінюються.
- Публічний репозиторій: у тестах лише вигадані назви.

## Завдання

### 1. Вкладені злиття
- `locations.py::nested_pairs(cards, a, b, dismissed) -> [(з, у)]`: діти після злиттів з рівною останньою частиною `key`, по одній з кожного боку, рекурсивно; відхилені й повторні пропущено. `merge_location(..., nested=False)`.
- Вигляд: `locations[].key`, `dismissed`. Сторінка називає вкладені місця тією самою функцією в JS і для пари, і для ручного вибору.
- Тести: рівні й різні назви, два однакові з одного боку, відхилена пара, глибина 2, предок і нащадок, відкат.

### 2. Розбіжність злиття
- `StoryLocation.settled: dict[aspect, Settled(others, entry_id, text, before)]`; `settle_disagreement(db, story_id, card_id, aspect, text)`; `POST …/disagreements/{aspect}/settle`; `split_location` повертає `before`.
- Вигляд: `disagreements[].options[].start_scene_id`, `both_start_scene_id` (відколи діятиме вибір), `settled: [aspect]`.
- Тести: §8 спеки, рядок «Сховище» і «Запит сцени».

### 3. Пропозиція: сервер
- `location_entries.py::says_nothing(aspect, text)`; `StoryLocation.declined`; відсів у `propose_entries` (`not_offered`, `entries_declined`), `declined` у `_apply` як повтор; `add_entry` знімає пару.
- `conflicts[].actions`; `AcceptRequest.resolutions`, `.declined`; MCP з тими самими полями.
- Тести: кожна дія, дві на одну відомість, відмова однієї, 400 на кожне зайве, пробний прогін нічого не пише.

### 4. Сторінка
- Блок «злиті картки кажуть різне» з кнопками; злиття називає вкладені місця; діалог пропозиції з наслідком під рядком і підсумком. Сторінка персонажів не змінюється.
- Тести: `locations.mjs`, `character_extract` (node), `locations.spec.mjs`, `character-extract.spec.mjs`.

### 5. Вимоги й документація
- `MEMORY-LOCATIONS`, `LOCATION-ENTRIES`, трасування, `docs/site/{uk,en}/{memory,mcp}.md`, знімки.
