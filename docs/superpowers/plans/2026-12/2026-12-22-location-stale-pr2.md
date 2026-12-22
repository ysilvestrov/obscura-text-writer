# «Перечитати сцену» й звірка місця, PR 2

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Автор перечитує одну сцену зі сторінки «Локації» чи з чату; сторінка називає сцени, що чекають, і сцени вкладених місць; пошук обстановки не пише на місце, якого сцена не має.

**Architecture:** Запуск `place_setting` дістає `scene_id`, решта його плану не міняється. Подання карток додає `waiting_scene_ids` і `nested_scenes`. Пошук звіряє картку запису з піддеревом сцени в пропозиції й під час прийняття.

**Tech Stack:** Python 3.12, FastAPI, vanilla JS, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-22-location-stale-setting-design.md`, §7, §8 (без назви аспекту: вона в PR 3).

Виконання: у цій сесії. Гілка стоїть на гілці PR 1. План один: чотири задачі, механізм запуску вже є.

## Global Constraints

- Запуск без `scene_id` поводиться, як досі; один активний запуск на книгу.
- Нічого платного без перегляду й згоди.
- Нові тексти сторінки — в обох мовах каталогу.

## Review Focus

1. Сцена перестала чекати між сторінкою й переглядом: перегляд не готовий, причина «Немає сцен, що чекають на обстановку» (задача 1).
2. Сцена іншої книги в `scene_id`: так само не готовий (задача 1).
3. Нове місце пропозиції під наявним верхнім місцем: відомість на сусідній кімнаті лишається; злита картка дає місця своєї цілі, а не старого батька (задача 3).
4. Автор прийняв відомість, але не місце сцени: сцена без місць не звіряється (задача 3).
5. Кнопка перечитування під час активного запуску вимкнена (задача 4).

### Task 1: запуск для однієї сцени

**Files:** `generation/setting_plan.py`, `run_models.py`, `web/routes_locations.py`, `mcp/bridge.py`, `web/static/i18n.json`; тести `tests/generation/test_place_setting_batch.py`, `tests/web/test_place_setting_batch_routes.py`, `tests/mcp/test_bridge_place_setting.py`.

**Produces:** `setting_plan(repo, story_id, view=None, pending=None, scene_id=None)`; `POST …/place-setting/preview` з необов'язковим `{"scene_id": …}`; `SETTING_WHOLE_BOOK` вилучено.

- [x] Тести: план і запуск однієї з двох сцен беруть лише її, друга чекає далі; сцена, що не чекає, чи чужа — `NO_WAITING`; відбиток плану сцени відрізняється від плану книги з двох сцен, і запуск із чужим відбитком дає `SETTING_PLAN_CHANGED`; MCP: перегляд і запуск зі `scene_id`.
- [x] Реалізація; тести зелені; коміт.

### Task 2: подання карток

**Files:** `storage/locations.py`; тест `tests/storage/test_location_setting_store.py`.

**Produces:** `entries[].waiting_scene_ids`, `conflicts[].waiting_scene_ids`, `locations[].nested_scenes: [{id, position, title, path}]`.

- [x] Тести: відомість етапу називає сцену, що чекає, і не називає перечитаної; авторська з тим самим джерелом і джерело `by='model'` — порожньо; розбіжність — показана сцена; `nested_scenes` верхнього місця без власних сцен картки, через злиття.
- [x] Реалізація; тести зелені; коміт.

### Task 3: звірка місця в пошуку

**Files:** `characters/extract.py`, `characters/extract_accept.py`, `generation/extract_run.py`, `storage/location_setting.py`; тест `tests/characters/test_extract_accept_entries.py`.

**Produces:** `propose_entries(..., allowed: Mapping[str, set[str] | None] = {})`; `scene_subtree(cards, location_ids) -> set[str] | None` (`None` — звіряти нема з чим).

- [x] Тести: запис на чуже місце йде в `entries_dropped`; місце, яке пропонує та сама пропозиція, дозволяє; після зміни плану між пропозицією й прийняттям — `SKIP_ENTRY_CHANGED`; сцена без місць — як досі.
- [x] Реалізація; тести зелені; коміт.

### Task 4: сторінка, вимога, сайт

**Files:** `web/static/locations.js`, `locations-panel.js`, `i18n.json`; `tests/web/js/locations.mjs`, `tests/web/browser/locations.spec.mjs`; `docs/spec-sections/LOCATION-ENTRIES.md`, трасування, `docs/verification/manual.md`, `docs/site/{uk,en}/{memory,mcp}.md`.

- [x] Рядок «Сцени вкладених місць: …»; позначка «сцена N чекає на повторний запис» на відомості й розбіжності; одна кнопка «Перечитати сцену N» на сцену в картці, яка відкриває наявний діалог для цієї сцени.
- [x] Тести node і Playwright; `check_docs.py`; повний гейт; коміт.
