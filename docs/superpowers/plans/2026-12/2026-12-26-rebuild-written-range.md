# Перебудова пам'яті в недописаній книзі — план

**Мета:** «Перебудувати пам'ять» зі сторінки сцени охоплює сцени підряд до першої без готової прози, а підписи кнопок називають охоплення.

**Підхід:** сервер рахує діапазон у readiness (`memory_range`), сторінка показує його у вікні згоди й передає наявними `memory_until_scene_id` і `memory_plan_fingerprint`.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-26-rebuild-written-range-design.md` (затверджено 2026-12-26).

**Виконання:** inline (`superpowers:executing-plans`): три залежні задачі, наприкінці рев'ю іншою моделлю.

## Global Constraints

- `preview`, воркер, `RunRequest`, запуск без межі, MCP, пункт меню й майстер не змінюються.
- Без `memory_written_range` відповідь readiness така сама, як зараз, без ключа `memory_range`.
- Усі тексти — uk і en.

## Review Focus

1. Початкова сцена без прози: `memory_range` = `null`, відмова називає саме її.
2. Сцена в кошику не розриває діапазон і не рахується.
3. У діапазон після згоди вставлено сцену без прози: причина сервера й перечитаний readiness, запуску немає.
4. План змінився після згоди: 409 і перечитаний readiness.
5. Дописана книга: `stops_before` = `null`, вікно не говорить про зупинку.

### Задача 1: діапазон на сервері

**Файли:** `generation/memory_build.py`, `generation/worker.py`, `web/routes_runs.py`; тести `tests/generation/test_memory_build_range.py`, `tests/memory/test_memory_carry.py`; `docs/spec-sections/MANUSCRIPT-IMPORT.md`.

**Дає:** `written_range(view, scenes, start) -> dict | None` з ключами `until_scene_id, first, last, stops_before, later_written`; `RunCoordinator.readiness(..., memory_written_range=False)`; параметр запиту `memory_written_range`.

- [ ] Тести: повна книга; пропуск із написаною сценою після нього; початкова сцена без прози; кошик; без параметра ключа немає; обидва параметри → 422; перебудова від сцени зупинки до кінця діапазону.
- [ ] Тести падають → реалізація → тести проходять → коміт.

### Задача 2: сторінка

**Файли:** `static/runs.js`, `static/run-readiness.js`, `static/link-actions.js`, `static/i18n.json`; тести `tests/web/js/run_readiness.mjs`, `tests/web/js/link_decision.mjs`, `tests/web/browser/link-decision.spec.mjs`, фікстура `tests/web/browser/server.py`.

- [ ] JS-тести: рядки вікна для кількох сцен, однієї сцени, пропуску з написаними після нього; підписи `carry_failed` і `carry_pending` зі сценою зупинки.
- [ ] Тести браузера: вікно з діапазоном і тіло запиту; дві відмови після згоди.
- [ ] Реалізація → тести проходять → коміт.

### Задача 3: спека й довідка

**Файли:** `docs/spec-sections/VALID-MEMORY.md` (речення, S08, новий S10), `docs/verification/traceability/VALID-MEMORY.json`, `docs/site/{uk,en}/{memory,workspace}.md`.

- [ ] Тексти, `check_site.py --rehash` для пар, `check_docs.py`, `check_site.py` → коміт.
