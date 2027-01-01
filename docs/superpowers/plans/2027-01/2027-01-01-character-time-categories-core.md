# Три категорії відомостей персонажа: ядро — план

> Виконання: `superpowers:executing-plans`, у цій самій сесії.

**Мета:** картки читаються з трьома категоріями, і запит моделі називає кожну своїм заголовком.

**Спека:** [2027-01-01-character-time-categories-design.md](../../specs/2027-01/2027-01-01-character-time-categories-design.md)

**Підхід:** старий стан замінюється у валідаторі `CharacterEntry`, тож решта коду знає лише три нові. Проєкція групує відомості від сцен за позицією сцени.

## На що зважити

- Дві сцени-якорі: групи в порядку сцен, а не карток; після перестановки — нові номери.
- Майбутня сцена не потрапляє навіть у заголовок.
- Знімок серії зі старою сумою картки лишається `fresh`.
- Збереження старої картки без правок не робить її зміненою.
- Готовий етап зі старим текстом запиту виконується заново, другий запуск його пропускає.

## Завдання 1. Модель і суми серії

**Файли:** `characters/models.py`, `book/series.py`; тести `test_character_models.py`, `test_series_card_layers.py`, `test_character_integrity.py`.

**Дає:** `availability: Literal['timeless','book_start','from_scene'] = 'book_start'`; `card_hash` записує `book_start` як `unclassified`.

- [x] Тести: старий стан, відсутній стан і `description` → `book_start`; стара відмітка зі сценою відмовляє; сума картки зі станом `unclassified`, порахована до зміни (літерал), не змінилася; текст відомості, що містить запис стану дослівно, суми не псує; знімок зі старою сумою — `fresh`, зміна категорії — `source_changed`.
- [x] Реалізація; тести зелені.

## Завдання 2. Запит і попередження

**Файли:** `characters/projection.py`, `outside_plan.py`, `service.py`, `generation/context_labels.py`; тести `test_character_projection.py`, `test_outside_plan.py`, `test_character_context.py`, `test_character_availability.py`, `test_localization.py`.

**Дає:** мітки `character_timeless`, `character_book_start`, `character_from_scene(number)`; `unmarked_*` і ключ `unmarked` зникають; твір без карток отримує `RAW_CHARACTER_WARNING`.

- [x] Точний текст uk і en для всіх категорій і двох якорів; перестановка; герой, що з'являється в третій сцені; порожні попередження.
- [x] Повторне використання етапу зі старим відбитком.
- [x] Реалізація; тести зелені.

## Завдання 3. Хто ще записує стан

**Файли:** `onboarding/ages.py`, `storage/series_cards.py::_author_entry`.

- [x] Вік майстра й авторська частина старої копії — `book_start`; решта без змін. Коміт.
