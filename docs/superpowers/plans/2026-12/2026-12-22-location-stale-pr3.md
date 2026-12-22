# «Прийняти обидва» й два правила повтору, PR 3

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** «На озері є і трава, і гравій» більше не змушує вибирати одне: дві ділянки з однієї сцени стають однією відомістю, коротша частина — повтором, а автор може прийняти обидва тексти.

**Architecture:** Правила живуть у чистому `_apply` (`location_setting.py`) і діють лише для етапу. `EntrySource.partial` позначає сцену, що підтверджує частину тексту. «Обидва» — ще одна дія `resolve_conflict`, яка лишає сліди `kept`.

**Tech Stack:** Python 3.12, FastAPI, vanilla JS, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-22-location-stale-setting-design.md`, §5, §6, §8 «Назва».

Виконання: у цій сесії. Гілка стоїть на гілці PR 2. План один: чотири задачі поверх наявних правил.

## Global Constraints

- Лише `SINGLE_ASPECTS`, лише етап `place_setting`; прохід по місцях працює, як досі.
- Тексти промптів не змінюються.
- І3: та сама відповідь вдруге не змінює карток.
- Текст відомості — один рядок до 300 знаків.

## Review Focus

1. Об'єднану відомість підтвердила цілком ще одна сцена; перша проходить етап знову — її джерело лишається повним (задача 1).
2. Об'єднаний текст із запереченням («плитка без візерунка; дошки»): повтор за частиною не діє, але та сама відповідь оживляє той самий запис (задача 1).
3. Пішла остання сцена з повним текстом: відомість зникає, сцени часткових джерел чекають (задача 1).
4. Наявна відомість на злитій картці: поле «обидва» має її текст, а не порожнє місце (задачі 2, 3).
5. Чернетка поля «обидва» переживає перемальовування й відмову сервера (задача 3).

### Task 1: правила

**Files:** `src/storygen/location_entries.py`, `src/storygen/location_setting.py`; `tests/test_location_setting.py`, `tests/test_location_entries.py`.

**Produces:** `EntrySource.partial: bool`; `is_part(part, whole) -> bool`; `covers(parts, whole) -> bool`.

- [ ] Тести об'єднання, межі 300, `kept`, повтору за частиною, заперечень, часткового джерела, оживлення, І3.
- [ ] Реалізація; коміт.

Записи відповіді на одне місце й аспект, які разом дають увесь текст відомості (кожен — частина й разом усі слова, або їхнє об'єднання дає той самий текст), — повне джерело: і для відомості без джерел, і для чинної. Це потрібно для І3.

### Task 2: дія `both`

**Files:** `storage/locations.py`, `web/routes_locations.py`; `tests/web/test_location_entries_api.py`.

**Produces:** `resolve_conflict(..., action, text=None)`; `actions` має `both` після `replace` для кожної розбіжності з наявною відомістю.

- [ ] Тести: id, джерела, автор, якір, сліди, інші розбіжності, відмови без запису, злита картка, повторний етап.
- [ ] Реалізація; коміт.

### Task 3: сторінка й назва

**Files:** `web/static/{locations.js,locations-panel.js,i18n.json}`, `web/static/templates/locations{,-en}.md`, `location_entries.py`, `locations_import.py`; тести node, Playwright, імпорт.

- [ ] Поле з «наявне; нове», збереження, скасування, чернетка. Підпис `floor`: «покриття» / «floor or ground»; імпорт читає й старі підписи.

### Task 4: вимога, сайт, трасування

**Files:** `docs/spec-sections/LOCATION-ENTRIES.md`, трасування, `docs/verification/manual.md`, `docs/site/{uk,en}/memory.md`, `PLAN.md`, оцінка у специфікації.

- [ ] `check_docs.py`, повний гейт, Playwright.
