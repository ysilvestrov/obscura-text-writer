# Підпис постійних полів героя — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** таблиця пам'яті й останній крок майстра показують «Анна · одяг: Халат» замість «Халат» (#751).

**Architecture:** `memory_view_from_view` додає до рядка код поля й ім'я власника; новий модуль `memory-slot-label.js` складає з них підпис мовою інтерфейсу для таблиці та майстра. Журнал і запити не змінюються.

**Tech Stack:** Python, браузерний JavaScript, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-26-memory-slot-label-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; два завдання, друге спирається на поля першого.

## Global Constraints

- Назви полів: одяг / clothing, при собі / carried, місце / location, тілесний стан / body, з ким / company.
- Формат: «{ім'я} · {поле}: {текст}»; без імені — «{поле}: {текст}»; без слота — «{текст}».
- `slot`, `fact_rows`, `MEMORY_FIELDS`, журнал і `fingerprint` не змінюються.

## Review Focus

- Ім'я героя з розміткою (`<img>`) вставляється як текст.
- Мову перемкнено, коли в пошуку є слово: результат відповідає новій мові.
- Герой іншої арки: підпис є, а в «Типі» лишається меню вибору.
- Картку власника видалено: «одяг: …», без «null».
- Незбережений вибір «Передавати далі» переживає пошук за підписом.

### Task 1: Поля рядка

**Files:** Modify `src/storygen/memory/forwarding.py`; Test `tests/memory/test_scene_core_slots.py`

**Produces:** у кожному `rows[]`: `slot_name: str | None`, `slot_owner: str | None`.

- [ ] Тести, що падають (фікстура `arcs_book`): сцена Анни — `(slot, slot_name, slot_owner) == (True, 'clothing', 'Анна')`; сцена Бориса — `(False, 'clothing', 'Анна')`; після публікації карток без Анни — `(False, 'clothing', None)`; запис без слота — `(False, None, None)`; відомість «Інше ім'я: Ганна» від сцени 2 — `slot_owner == 'Ганна'` у сцені 2 і `'Анна'` у сцені 1; `scene_text(material='memory')` має рівно ключі `MEMORY_FIELDS`.
- [ ] `pytest tests/memory/test_scene_core_slots.py -q` — нові падають з `KeyError: 'slot_name'`.
- [ ] Додати поля в `memory_view_from_view`: власник — `names.get(event.character_ids[0])`, лише коли є `event.slot`.
- [ ] Той самий запуск і `pytest tests/memory tests/generation/test_memory_kind.py -q` — зелені. Коміт.

### Task 2: Підпис у таблиці й майстрі

**Files:** Create `src/storygen/web/static/memory-slot-label.js`, `tests/web/js/memory-slot-label.mjs`; Modify `memory-table.js`, `welcome-first.js`, `i18n.json` (обидві мови), `tests/web/test_memory_table_ui.py`, `tests/web/js/memory-table.mjs`, `tests/web/browser/memory-kind.spec.mjs`, `tests/web/browser/welcome.spec.mjs`, `tests/web/browser/server.py`, `docs/spec-sections/MEMORY-SELECT.md`, `docs/spec-sections/ONBOARDING-WIZARD.md`, `docs/site/{uk,en}/memory.md`

**Produces:** `slotLabel(row): string` («Анна · одяг», «одяг» або `''`) і `entryText(row): string` (повний текст запису).

- [ ] JS-тест, що падає: `slotLabel` і `entryText` для рядка з іменем, без імені, без слота; п'ять назв полів обома мовами — точними рядками.
- [ ] Модуль і ключі `memory.slot.{clothing,carried,location,body,company}`; `memory.kind_slot` вилучити.
- [ ] `memory-table.mjs`: рядок зі слотом має `<strong>` «Анна · одяг:», текст і назву прапорця «Передавати далі: Анна · одяг: Халат»; пошук «одяг» лишає його одного; вибір прапорця переживає пошук; ім'я `<img>` лишається текстом.
- [ ] Таблиця: `entryText` у прапорці, меню типу й пошуку; рядок `slot: true` показує `memory.kind_core`.
- [ ] Майстер: `memory_row` отримує `entryText(row)`. Фікстура `result` не має слота (`current_memory` пише лише факт): додати до пам'яті сцени 1 запис `clothing` героя картки, у тесті перевірити точний рядок списку.
- [ ] Браузер, `/test-core-review`: рядок «Анна · одяг: Халат», тип «Ядро»; пошук «при собі» лишає «Ключ», «анна» — обидва; після перемикання мови — «Анна · clothing: Халат».
- [ ] Сценарій MEMORY-SELECT-S09, посилання в ONBOARDING-WIZARD-S10, речення в довідці — текст зі специфікації. `python scripts/check_docs.py` — без помилок. Коміт.

### Завершення

- [ ] Перебазувати на `origin/main`, повний гейт із `detent.json` і браузерний набір по черзі — нуль падінь.
- [ ] Перехресне рев'ю PR, PR із `Closes #751`, зняти `in-progress`.
