# Локації у знімку серії — план обв'язки

> Виконання: сам, послідовно, той самий PR, що й ядро.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-locations-design.md`, розділи «Стан, кнопка, повідомлення», «Документація».

**Огляд ядра** (увесь diff, проби, копія бази власника). Критичного немає; чотири важливі знахідки виправлено з тестами й записано в «Поправках» специфікації. Знахідки для обв'язки: маршрут оновлення губить підсумок локацій, а `notice` має одне поле, тож друге повідомлення затирає перше.

## Завдання 1. Відповідь API

`POST /api/stories/{id}/series/refresh` → `{story, warnings, locations: {cards, entries, conflicts, scenes}}`.

- [x] Тест маршруту: точні числа підсумку.

## Завдання 2. Кнопка й повідомлення

- `series-status.js`: `canRefresh(status) -> bool` для `source_changed`, `source_finished`, `fresh`; його беруть `series-settings.js` і `series-page.js`.
- `refreshBook` показує одне повідомлення: «Знімок… оновлено», рядок локацій (лише коли щось додано), попередження; за попередження вид `error`.
- `i18n.json`, uk і en: `series.refresh_confirm`, `series.refreshed_locations`, `series.msg.places_full`.

- [x] Браузерний тест: кнопка для `fresh` у налаштуваннях і на екрані серії, немає для першої книги; повний текст повідомлення; повторне оновлення без рядка локацій.
- [x] Тест перекладу попередження про повне місце.

## Завдання 3. Специфікація й сайт

- `SERIES-001.md`: вимога, технічний опис, SERIES-S13 і SERIES-S14; матриця; `manual.md`; речення в `MEMORY-LOCATIONS.md`.
- `docs/site/{uk,en}/series.md`, `check_site.py --rehash series`.

- [x] `check_docs.py` і `check_site.py` зелені.
