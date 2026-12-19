# Відомості місця, PR 2 — план обв'язки (чат, розбіжності, документація)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Етап `place_setting` доступний з чату й у «Пишу сам». Автор розв'язує розбіжності на сторінці «Локації»: «Лишити наявне», «Замінити», «Змінилось зі сцени». Запуск підписує етап, специфікація й сайт описують PR 2. Залишки з рецензії ядра закрито.

**Architecture:**
- **Ядро вже є** (план `2026-12-19-location-entries-pr2-core.md`, коміти `c91f5eb4..52e96c2b`):
  - `location_setting.py`: `parse_setting`, `retract_scene`, `apply_setting`, `rerun_setting`, `_retract`/`_purge`;
  - `storage/location_setting.py`: `setting_key`, `setting_skip`, `setting_material`, `apply_scene_setting`;
  - `generation/setting_context.py`;
  - гілка `place_setting` у `execute_stage`;
  - worker `_place_setting`.
- **Чат** — як сценний етап `memory`: `application/chat_stages.py`, маршрути `routes_versions.py:187/197`, міст `mcp/bridge.py`.
- **Розбіжності** — нові функції в `storage/locations.py` поруч з `edit_entry`/`delete_entry`, маршрут у `routes_locations.py` через `entry_change`, кнопки в `locations-panel.js`.

**Tech Stack:** Python 3.12, pydantic (strict), FastAPI, SQLite, vanilla JS; pytest, node-тести `tests/web/js/*.mjs`, Playwright `tests/web/browser/*.spec.mjs`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md`: §4.1 (чат і «Пишу сам», `next_steps`), §4.2 (повторний запуск), §6 (розбіжності на сторінці, API `resolve`), §7 (І4), §8 (PR 2: S04–S06), заявка → доказ. Рішення рецензії ядра — у журналі `.superpowers/sdd/2026-12-19-location-entries-pr2-core/progress.md`.

**Рішення власника 2026-12-19:** однозначний аспект з іншим текстом проти пізніше заякореної відомості `model`/`memory` — розбіжність, бо запису про ремонт немає (задача 8).

## Global Constraints

Повтор, раніша розбіжність і відмови `resolve` уточнено рішеннями 2026-12-19 (журнал виконання); чинне — специфікація LOCATION-ENTRIES і дизайн §4.2, §6.

- **Повтор за текстом не дивиться на якір.** Відомість групи злиття того самого аспекту й `norm(text)` — повтор для будь-якого аспекту, де б не був її якір: до `model`/`memory` додається джерело сцени, і якір стає найранішим серед джерел. Чинна відомість (`current_entries` на позиції сцени) потрібна лише, щоб вирішити між додаванням і розбіжністю для іншого тексту однозначного аспекту.
- **Однаковий повторний запуск нічого не змінює.** Розбіжність цієї сцени, знята на початку повторного запуску й піднята знову з тим самим `aspect`, `norm(text)` і `entry_id`, повертає свій `id`. Картки дорівнюють попереднім, ревізія не рухається, `dependent_scene_ids == []`.
- **Сцена, що втратила місця, стала флешбеком чи сценою біблії** (`setting_skip` дає `no_places`, `flashback` чи `bible`), але має `place_setting_key`: її сліди знімаються, як на початку повторного запуску (джерела, відкриті розбіжності, очищення без джерел). Ключ стає `None`. Без ключа — простий пропуск, як зараз.
- **Чат.** Сценний етап `place_setting`:
  - `GET /api/scenes/{scene_id}/chat-task/place_setting` і `POST …/chat-result/place_setting` — той самий контракт, що `memory`;
  - роль — налаштування «Пам'ять» (`chat_role_settings(..., 'place_setting')` бере роль `memory`);
  - режими: `chat` і `author` — так, `obscura` — `OBSCURA_WRITES`, як `memory`;
  - пропуск (`setting_skip` не `None`): GET дає `{scene_id, stage:'place_setting', skipped:<причина>, message}` без `task_fingerprint`, POST — 409 `STALE_TASK`.
- **Результат чату:** `{state:'completed', revision, added, repeats, conflicts, dropped, over_cap, stale, dependent_scene_ids, warnings}`. Невдала спроба (схема, біті літери) — 422 з `violations: [<текст помилки>]`.
- **`next_steps`** для сцени з місцями, чий `setting_skip` — `None` і `writing_mode` не `obscura`, додає рядок про `get_stage_task(stage='place_setting', scene_id=…)` після рядка про пам'ять. `done` циклу пам'яті не залежить від `place_setting`. Відповідь `done:true` циклу пам'яті (`chat_memory.memory_task`) несе `place_setting_scene_ids` — сцени до межі, для яких `setting_skip` — `None`, у порядку книги.
- **Розв'язання розбіжності** — `POST /api/stories/{id}/locations/{lid}/conflicts/{cid}/resolve {expected_revision, action: 'keep'|'replace'|'from_scene'}`:
  - CAS і 409 — через `change_locations`, відповідь `{**locations_view, dependent_scene_ids}`;
  - `keep` → `status='kept'`;
  - `replace` → текст відомості `entry_id` стає текстом розбіжності, `origin='author'`, розбіжність знімається, як у `edit_entry`;
  - `from_scene` → нова відомість `origin='author'`, аспект і текст розбіжності, `availability='from_scene'`, `available_from_scene_id=<scene_id розбіжності>`; наявна лишається, розбіжність знімається.
- **Відмови `resolve`** (`EntryRefused`, текст у каталозі `locations.error.*`):
  - невідома розбіжність чи вже `kept` — 404 «Розбіжність уже розв'язано або видалено»;
  - `from_scene` для розбіжності без сцени (`imported`) — 400 «Для розбіжності з файлу немає сцени»;
  - `from_scene`, коли сцена розбіжності не пізніша за якір наявної — 400 «Сцена розбіжності не пізніша за наявну відомість»;
  - відомості `entry_id` немає в групі злиття — 404 `locations.error.entry_missing` (наявний текст).
- **Розбіжність на картці з'єднаної групи:** `lid` — картка, у списку `conflicts` якої лежить розбіжність. Відомість `entry_id` шукається в групі злиття цієї картки.
- **Сторінка:**
  - розбіжність показує наявне (текст і сцену якоря або «з початку»), нове (текст, сцену з посиланням, цитату) і кнопки «Лишити наявне», «Замінити», «Змінилось зі сцени»;
  - для `origin='imported'` третьої кнопки немає;
  - `locations_view` віддає для розбіжності ще `scene_id` і `scene_title` (`null` без сцени);
  - рядок `locations.conflict.later` («поки лише для читання») прибирається з каталогу й сторінки.
- **Запуск:**
  - етап підписаний `run_progress.stage_place_setting` (uk «Обстановка місць», en «Place setting»);
  - попередження етапу починається з назви сцени: «Сцена «<назва>»: <текст>» (en «Scene “<title>”: <text>»), як інші попередження сцени, якщо такий формат уже є — знайти й узяти його;
  - перегляд не рахує виклику для сцен-флешбеків і сцен твору-біблії.
- **Тексти uk/en** — лише в `i18n.json`. Серверні тексти відмов — дослівно в каталозі (`test_server_messages_match_the_catalog`).
- **Нуль падінь** повного гейту. Відомі нестабільні тести мають власні задачі; падіння названо в звіті й не обходиться.

## Review Focus

- **Сцена 1 переписана, плитку ще підтверджує сцена 5, модель знову каже «плитка».** Одна відомість з джерелами сцен 1 і 5, якір — сцена 1. Без дубля. Тест у задачі 1.
- **Автор натиснув «Змінилось зі сцени», а сцену розбіжності тим часом перемістили перед якір наявної.** 400 з текстом каталогу, нічого не записано. Тест у задачі 3.
- **Дві вкладки: одна «Лишила наявне», друга тисне «Замінити» з тією самою ревізією.** 409, сторінка перезавантажує стан. Тест у задачі 3 (API) і задачі 4 (Playwright).
- **Чат зберігає відповідь `place_setting`, поки автор правив прозу сцени.** 409 `STALE_TASK`, картки без змін. Тест у задачі 2.
- **Автор прибрав усі місця сцени після етапу.** Наступний запуск знімає її сліди й очищає ключ. Тест у задачі 1.

---

### Task 1: Залишки правила після рецензії ядра

**Files:**
- Modify: `src/storygen/location_setting.py`, `src/storygen/storage/location_setting.py`, `src/storygen/generation/worker.py` (`_place_setting`: виклик зняття для пропуску з ключем)
- Test: `tests/test_location_setting.py`, `tests/storage/test_location_setting_store.py`, `tests/generation/test_place_setting_run.py`, `tests/generation/test_place_setting_stage.py`

**Interfaces:**
- Consumes: `rerun_setting`, `_retract`, `_purge`, `apply_scene_setting`, `setting_skip`.
- Produces:
  - `clear_scene_setting(repo, story_id, scene_id) -> dict{changed, dependent_scene_ids}` — одна транзакція: зняття слідів сцени, очищення, `place_setting_key=None`, ревізія +1 лише коли змінилися картки;
  - `setting_skip(view, story, scene)` — без невживаного `scenes` (рецензія M8).

- [ ] **Step 1: Тести (RED):**
  - `test_rerun_same_text_with_a_later_source_keeps_one_entry` (правило): джерела s1 і s5, `rerun_setting(s1)` з тим самим текстом → одна відомість з тим самим id, джерела `[s1, s5]`, якір s1;
  - `test_same_text_anchored_later_is_a_repeat_for_any_aspect` — параметризовано `floor`, `furniture`;
  - `test_identical_rerun_keeps_own_open_conflict_id` (правило) і `test_identical_rerun_with_own_conflict_keeps_revision` (сховище): ревізія та сама, `dependent_scene_ids == []`, id розбіжності той самий;
  - `test_revival_on_a_full_card` — картка з 200 відомостями, одна з них знята й підтверджена знову → лишається, `over_cap == 0`;
  - `test_revival_across_merge_group` — відомість на з'єднаній картці підтверджена знову;
  - `test_scene_without_places_clears_its_traces` (сховище й worker): сцена мала ключ, місця прибрано → її джерела зняті, відомість без джерел зникла, ключ `None`, ревізія +1; без ключа — `skipped:'no_places'` і нічого не змінено;
  - `tests/generation/test_place_setting_stage.py:234`: точний текст помилки замість `'Архіваріус' in …` (рецензія M7).
- [ ] **Step 2:** `python -m pytest tests/test_location_setting.py tests/storage/test_location_setting_store.py tests/generation/test_place_setting_run.py tests/generation/test_place_setting_stage.py -q` — нові тести FAIL.
- [ ] **Step 3: Реалізація.** Повтор за текстом шукає по всій групі злиття з урахуванням знятих на цьому запуску. Знята розбіжність цієї сцени тримається в `emptied`-подібному наборі до кінця застосування й повертається з тим самим id, якщо піднята знову.
- [ ] **Step 4:** ті самі тести й `tests/generation -n 8` — PASS.
- [ ] **Step 5:** коміт `fix: відомості місця — повтор незалежно від якоря, сліди сцени без місць`.

### Task 2: Етап `place_setting` з чату й у «Пишу сам»

**Files:**
- Modify:
  - `src/storygen/application/chat_stages.py` (`CHAT_STAGES`, `chat_role_settings`, `stage_task`/`stage_result` для етапу без версії);
  - `src/storygen/web/routes_versions.py:187,197` (Literal);
  - `src/storygen/web/long_prose_guard.py:65` (`GENERATIVE_GET`);
  - `src/storygen/web/bridge_marker.py` (лише якщо `guard_scene_write` не пропускає нового етапу в `author`);
  - `src/storygen/application/chat_memory.py` (`place_setting_scene_ids` у `done`);
  - `src/storygen/mcp/bridge.py` (`STAGES`, `stage_scope`, docstrings `get_stage_task`/`save_stage_result`, `next_steps`, `INSTRUCTIONS`).
- Test: `tests/web/test_chat_stage_routes.py`, `tests/mcp/test_bridge_chat_stages.py`, `tests/application/test_chat_memory.py` (або наявний файл тестів циклу пам'яті), `tests/generation/test_author_mode_stages.py`.

**Interfaces:**
- Consumes: `build_context(repo, scene_id, 'place_setting', settings)`, гілка `place_setting` у `execute_stage` (`attempt.context['place_setting']` — лічильники), `setting_skip`.
- Produces: GET/POST контракт із Global Constraints; `next_steps` і `memory_task` — як там.

- [ ] **Step 1: Тести (RED):**
  - `test_place_setting_task_matches_pipeline_context` — `material` чату дорівнює запиту моделі для тієї самої сцени;
  - `test_place_setting_result_applies_entries` — точні лічильники й ревізія, жодної нової версії;
  - `test_place_setting_skipped_scene_has_no_task` — параметризовано `no_places`, `unchanged`;
  - `test_place_setting_stale_result_is_409` — проза змінилася між GET і POST;
  - `test_place_setting_schema_error_is_422_with_violations`;
  - `test_place_setting_modes` — параметризовано `chat` 200, `author` 200, `obscura` 409 `OBSCURA_WRITES`;
  - `test_place_setting_round_trip_through_bridge` і `test_next_steps_suggests_place_setting_after_memory`; для сцени без місць рядка немає;
  - `test_memory_done_lists_place_setting_scenes`.
- [ ] **Step 2:** RED.
- [ ] **Step 3: Реалізація.** `task_fingerprint` — як для інших етапів; `target_cas` для етапу `None`, тож відбиток — від `context.fingerprint`, який уже несе ключ етапу. Ключ на POST береться з відбитка задачі; зміна прози між GET і POST — `stale` від `apply_scene_setting` або відмова відбитка, обидва → 409 `STALE_TASK`.
- [ ] **Step 4:** ті самі тести, `tests/mcp`, `tests/web -k chat` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — етап place_setting з чату`.

### Task 3: Розв'язання розбіжності — сховище й API

**Files:**
- Modify: `src/storygen/storage/locations.py` (`resolve_conflict`, `locations_view` — поля `scene_id`, `scene_title`), `src/storygen/web/routes_locations.py` (модель `Resolve(Change){action}`, маршрут)
- Test: `tests/web/test_location_entries_api.py`

**Interfaces:**
- Consumes: `_entry_card`, `_write`, `change_locations`, `EntryRefused`, `merge_group`, `edit_entry` (поведінка зняття розбіжностей).
- Produces: `resolve_conflict(db, story_id, card_id, conflict_id, action: Literal['keep','replace','from_scene']) -> None`.

- [ ] **Step 1: Тести (RED)** на фікстурі з відкритою розбіжністю (як `test_view_shows_only_open_conflicts`):
  - `test_keep_closes_the_conflict_and_hides_it` — у сховищі `status='kept'`, у view розбіжності немає, ревізія +1;
  - `test_replace_changes_the_entry_text` — текст, `origin='author'`, розбіжність знята, `dependent_scene_ids` — сцени, що бачать місце;
  - `test_from_scene_adds_an_entry_and_keeps_the_existing` — точні два рядки відомостей і якорі;
  - `test_resolve_refusals` — параметризовано: невідомий id і `kept` → 404; `from_scene` для `imported` → 400; `from_scene` при сцені не пізнішій за якір → 400; тексти дослівно;
  - `test_resolve_stale_revision_is_409_and_changes_nothing`;
  - `test_resolve_on_a_merged_group` — відомість на іншій картці групи;
  - `test_view_conflict_names_its_scene` — `scene_id` і `scene_title`; `null` для `imported`.
- [ ] **Step 2:** `python -m pytest tests/web/test_location_entries_api.py -q` — нові FAIL.
- [ ] **Step 3:** реалізація; тексти відмов додати в `i18n.json` (`locations.error.conflict_missing`, `conflict_no_scene`, `conflict_not_later`, uk і en).
- [ ] **Step 4:** `tests/web/test_location_entries_api.py tests/web/test_locations_ui.py tests/storage -q` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — розв'язання розбіжності`.

### Task 4: Розбіжності на сторінці «Локації»

**Files:**
- Modify: `src/storygen/web/static/locations.js` (`conflictRows`: сцена, посилання, `origin`), `src/storygen/web/static/locations-panel.js` (кнопки через `change`), `src/storygen/web/static/i18n.json`, `tests/web/browser/server.py` (фікстура: ще одна розбіжність `imported`)
- Test: `tests/web/js/locations.mjs`, `tests/web/test_locations_ui.py`, `tests/web/browser/locations.spec.mjs`

**Interfaces:**
- Consumes: маршрут задачі 3; `change(path,'POST',{action},'locations.conflict.<action>_done',{ids:[row.id],names:[row.path]})` — та сама обгортка, що для відомостей, з пропозицією залежних сцен.
- Produces: ключі `locations.conflict.keep`, `replace`, `from_scene`, `keep_done`, `replace_done`, `from_scene_done`, `existing_scene`, `existing_start`, `new_scene` (uk, en); без `locations.conflict.later`.

- [ ] **Step 1: Тести (RED):**
  - node: `conflictRows` дає точні рядки з `sceneTitle`, `sceneHref`, `canFromScene` (false для `imported`);
  - `test_both_languages_have_the_texts` — нові ключі, `later` відсутній;
  - Playwright (замість частини «conflict … shown as text»): «Лишити наявне» прибирає розбіжність; «Змінилось зі сцени» додає відомість зі сценою; для розбіжності з файлу кнопки немає; 409 з другої вкладки показує текст каталогу й перезавантажує.
- [ ] **Step 2:** RED (node і Playwright).
- [ ] **Step 3:** реалізація; кнопки мають `aria-label` з текстом розбіжності, як кнопки відомостей.
- [ ] **Step 4:** `python -m pytest tests/web/test_locations_ui.py -q`; `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs tests/web/browser/locations.spec.mjs --reporter=line` — PASS. Після Playwright: `git checkout -- docs/images/import-journal*.png docs/images/writing-target*.png`, якщо їх змінено.
- [ ] **Step 5:** коміт `feat: відомості місця — розбіжності на сторінці`.

### Task 5: Етап у прогресі запуску й перегляді

**Files:**
- Modify: `src/storygen/web/static/run-progress.js:6`, `src/storygen/web/static/i18n.json`, `src/storygen/generation/worker.py` (`_place_setting`: назва сцени в попередженні), `src/storygen/generation/memory_build.py::setting_scene_ids` (без флешбеків і сцен біблії)
- Test: `tests/web/test_run_progress_ui.py`, `tests/web/js/run_progress.mjs`, `tests/generation/test_place_setting_run.py`

- [ ] **Step 1: Тести (RED):** ключ `run_progress.stage_place_setting` в обох мовах і підпис у node-тесті; точний текст попередження з назвою сцени (оновити наявні тести попереджень етапу — причина: новий формат); перегляд твору-біблії й флешбеку не рахує виклику.
- [ ] **Step 2:** RED.
- [ ] **Step 3:** реалізація.
- [ ] **Step 4:** тести задачі й `tests/generation -n 8` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — етап у прогресі запуску`.

### Task 6: Специфікація, трасування, сайт

**Files:**
- Modify:
  - `docs/spec-sections/LOCATION-ENTRIES.md` — технічний опис PR 2 (етап, ключ, повторний запуск з порядком «зняти → застосувати → очистити», повтор незалежно від якоря, `same_as` лише свого аспекту, сцена без місць, чат, `resolve`), сценарії S04 повтор, S05 розбіжність попри `same_as`, S06 повторний запуск і розв'язання; рядки заявка → доказ: `Scene.place_setting_key`, «Розбіжність» (`status='kept'` — рішення автора);
  - `docs/verification/traceability/LOCATION-ENTRIES.json` — S04–S06 з тестами ядра й обв'язки; тести `place_setting`, тимчасово записані в S01, переносяться;
  - `docs/spec-sections/MCP-BRIDGE.md` — сценарій етапу `place_setting` з чату й рядок `next_steps`;
  - `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md` — лише тіло, не розділ власника: §4.2 назва модуля `location_setting.py` і уточнення правила; запис у «Поправки»;
  - `docs/site/uk/memory.md`, `docs/site/en/memory.md` — розбіжності й дії (замість «поки лише для читання»), етап після пам'яті; `docs/site/{uk,en}/mcp.md` — етап `place_setting`; `python scripts/check_site.py --rehash memory`, `--rehash mcp`;
  - `PLAN.md` — рядок O-13: посилання на план обв'язки PR 2, дата «Оновлено».
- [ ] **Step 1:** `python scripts/check_docs.py` і `python scripts/check_site.py` — PASS.
- [ ] **Step 2:** коміт `docs: відомості місця — PR 2 у специфікації й на сайті`.

### Task 8: Ремонт без запису — розбіжність (рішення власника 2026-12-19)

Власник: «Якщо запису про ремонт нема — це протиріччя… автор може додати це руками, починаючи з конкретної сцени». Виконується після задачі 4, до задачі 6 (документація описує й це).

**Files:**
- Modify: `src/storygen/location_setting.py` (гілка однозначного аспекту), `src/storygen/storage/locations.py` (`resolve_conflict` для ранньої розбіжності), `src/storygen/web/static/i18n.json` (якщо змінюються тексти відмов)
- Test: `tests/test_location_setting.py`, `tests/storage/test_location_setting_store.py`, `tests/web/test_location_entries_api.py`

**Правило:**
- Однозначний аспект, повтору немає, чинної відомості на позиції сцени S немає. Якщо найближча відомість `model`/`memory` того аспекту в групі злиття з якорем після S має інший `norm(text)` — пишеться розбіжність проти неї (`scene_id=S`, цитата). Пізніша відомість `author`/`imported` — явний запис початку: запис додається, як зараз.
- Дубль наявної розбіжності (відкритої чи `kept`) того самого аспекту й тексту не пишеться.

**Розв'язання ранньої розбіжності** (сцена розбіжності раніше за якір наявної):
- `from_scene` — нова відомість `author` з аспектом і текстом розбіжності зі сцени розбіжності; наявна стає `author` (ремонт тепер записав автор), якорі не змінюються;
- `replace` — текст наявної стає текстом розбіжності, якір переходить на сцену розбіжності, `origin='author'`;
- `keep` — як зараз;
- 400 «Сцена розбіжності не пізніша за наявну відомість» лишається лише для тієї самої сцени.

- [ ] **Step 1: Тести (RED):** «плитка» зі сцени 1 проти `memory` «лінолеум» зі сцени 4 → розбіжність сцени 1 проти лінолеуму, відомості не додано; той самий випадок проти `author` «лінолеум» зі сцени 4 → додано «плитку» зі сцени 1; повторний запуск з `kept` — без нової розбіжності; три дії ранньої розбіжності на рівні сцени (сцени 1–3 і 4+ бачать точні тексти); та сама сцена → 400.
- [ ] **Step 2:** RED. **Step 3:** реалізація. **Step 4:** тести задачі, `tests/generation -n 8`, `tests/web/test_location_entries_api.py` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — ремонт без запису стає розбіжністю`.

### Task 7: Повний гейт

- [ ] **Step 1:** `python scripts/check_docs.py && python -m pytest -q -n auto -m "not serial" && python -m pytest -q -m serial` — 0 падінь; Playwright `locations.spec.mjs` і `run-progress` — PASS; PNG відновлено.
- [ ] **Step 2:** звіт: числа прогонів, відомі нестабільні тести, якщо впали, з посиланням на їхні задачі.
