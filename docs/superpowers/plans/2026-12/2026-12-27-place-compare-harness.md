# Звірка обстановки: запуск, вартість, чат, сторінка — план

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Кроки — у порядку RED → GREEN → коміт.

**Мета:** звірка (`place_compare`) іде сама після запису обстановки, окремим запуском і з чату, з вартістю до згоди.

**Підхід:** `place_compare` повторює шлях `place_setting`; спільні частини отримують параметр `stage`, а не другу копію.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-26-locations-contradictions-design.md`, §5, §7, §8. Ядро: `2026-12-27-place-compare-core.md`.

## Обмеження

- Жодного виклику моделі, якого немає в показаній межі; окремий запуск — лише зі згодою на показаний план.
- Збій звірки — попередження «Сцена «…»: …»; обстановка й пам'ять лишаються.
- Тексти помилок — з каталогу i18n (uk, en); проза в них не потрапляє.
- Один активний запуск обстановки **або** звірки на книгу: обидва пишуть ті самі картки.

## Review Focus

- Відповідь `stale` в окремому запуску: сцену не питають більше разів, ніж показано в плані.
- Сцена з 9+ новими: стільки викликів, скільки груп; збій групи не купує ту саму групу ще раз.
- Продовження після паузи, зупинки чи оновлення застосунку: старий запуск без задач звірки доходить кінця.
- Сцена чекає і на обстановку, і на звірку: кнопка звірки її не рахує, доки обстановку не записано.
- Книга без моделі Архіваріуса: причина з посиланням на роль, без виклику.

## Задача 1. План, вартість, готовність

**Файли:** `storage/place_compare.py`, `generation/setting_plan.py`, `memory_build.py`, `readiness.py`, `run_models.py`, `writing_mode.py`; тести `tests/generation/test_place_compare_run.py`.

**Дає:** `compare_pairs(view, story, scene_ids=None) -> dict[str, list[Newer]]`; `compare_plan(repo, story_id, view=None, pending=None, scene_id=None)` — поля `setting_plan` і `pending` (ID сцени стільки разів, скільки в неї груп); `memory_cost(..., setting_calls, compare_calls)`; режим `place_compare` із `compare_plan_fingerprint`.

- [ ] Тести: сцени й групи 1/8/9 нових; відбиток змінює новий текст, ціна й роль; немає ролі, межі бюджету чи пар — точна причина; межа пам'яті й окремого запису — по виклику звірки на кожен запис; поля запиту.
- [ ] Код, зелений прогін, коміт.

## Задача 2. Виконання

**Файли:** `generation/worker.py`, `generation/audit_cost.py` (якщо межа потребує), `generation/run_progress.py`; тести — там само й `test_place_setting_run.py`, `test_place_setting_batch.py`.

**Дає:** `run_place_setting(coordinator, run, scene_id, stage='place_setting')`; задача `place_compare` після кожної `place_setting` сцени з місцями; `execute_setting_run` для обох режимів: після вдалого запису — звірка тієї самої сцени.

- [ ] Тести: порядок задач; суперечність записано запуском пам'яті; збій — попередження, запуск завершено; окремий запуск — черга, пропуск, пауза, скасування, зупинка на провайдері й бюджеті, продовження, `stale`, 9 нових; паралельний запуск відхилено; прогрес.
- [ ] Код, зелений прогін, коміт.

## Задача 3. Маршрути, чат, MCP

**Файли:** `web/routes_locations.py`, `web/routes_versions.py`, `web/bridge_marker.py`, `storage/locations.py` (`waiting_compare_scene_ids`), `application/chat_stages.py`, `chat_memory.py`, `mcp/bridge.py`; тести `tests/web/`, `tests/mcp/`, `tests/application/`.

- [ ] Тести: перегляд; відбиток обов'язковий із чату; завдання, пропуск із причиною, запис, застаріле завдання; `start_run` без згоди й зі згодою; `next_steps` у «obscura» і «chat».
- [ ] Код, зелений прогін, коміт.

## Задача 4. Сторінка, тексти, документація

**Файли:** `locations.js`, `locations-panel.js`, `locations.html`, `run-progress.js`, `role-settings-link.js`, `i18n.json`, `localization.py`; `LOCATION-ENTRIES.md`, `MCP-BRIDGE.md`, `BUDGET-001.md`, `RUN-AUTO-RETRY.md`, `WRITING-MODE.md`, `manual.md`, матриця, сайт, `PLAN.md`.

**Дає:** кнопка «Звірити обстановку (N)…» біля запису обстановки; той самий діалог із текстами звірки.

- [ ] Тести: JS-правила, Playwright (перегляд, запуск, застарілий план, фокус, вузьке вікно), переклад відмов.
- [ ] Код, документація, зелений прогін, коміт.
