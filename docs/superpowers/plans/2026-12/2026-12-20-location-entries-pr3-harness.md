# Відомості місця — PR 3, обв'язка: сторінки, MCP, чат, документи

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** автор запускає прохід по місцях і окремий запуск обстановки зі сторінок і з чату, бачить і приймає пропозицію відомостей; закриваються пункти після PR 2 (кнопки розбіжності з сервера, злиття з якорем у кошику, підказка чату, англійські тексти); документи й матриця відповідають коду.

**Architecture:** ядро (план `2026-12-19-location-entries-pr3-core.md`, гілка до `HEAD` після фінального рев'ю ядра) дає: `RunRequest.extract_scope`, пропозицію з `scope`, `entries`, `conflicts` (рядки з `sources`, `selected`), `AcceptRequest.entries/conflicts`, режим запуску `place_setting` з переглядом `POST /api/stories/{id}/place-setting/preview` і `setting_plan_fingerprint`. Обв'язка лише показує й передає це далі.

**Tech Stack:** vanilla JS (модулі `web/static`), node-тести `tests/web/js/*.mjs`, Playwright `tests/web/browser/*.spec.mjs`, FastAPI, MCP bridge (`mcp/bridge.py`), docs (`docs/spec-sections`, `docs/site` uk + `docs/site/en`, `docs/verification/traceability`).

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md` (§4.1 «Окремий запуск», §5, §6, «Поправки»).

## Global Constraints

- Підписи — з `i18n.json` (uk/en), ключі за зразком сусідів; жодного рядка інтерфейсу в коді без ключа.
- Окремий запуск і прохід: спершу вартість, потім згода. Сторінка й MCP завжди передають відбиток плану (`setting_plan_fingerprint` / `extract_plan_fingerprint`); без нього MCP відмовляє.
- Відомості з плану — невибрані; рядок вибраний, коли хоч одне джерело — проза (поле `selected` з сервера, сторінка його не перераховує).
- Пропозиція одна на книгу; сторінки й MCP показують і приймають її за `scope`; «Персонажі» не показують груп карток для `scope='places'`.
- Дії розбіжності — лише ті, що в `actions` з сервера.
- `scope='all'` у сторінках, MCP і чаті поводиться як до зміни.
- Тести — правило 5 CLAUDE.md. Після Playwright відновити `docs/images/import-journal*.png docs/images/writing-target*.png` (`git checkout --`).
- Сайт: uk і en парами, `scripts/check_site.py --rehash <slug>` перед комітом (хук запускає `check_docs`).

## Review Focus

1. Пропозиція `places`, відкрита на сторінці «Персонажі», і пропозиція `all`, відкрита на «Локаціях»: кожна сторінка показує зрозуміле повідомлення й посилання, а не порожній діалог (H1).
2. Прийняття за замовчуванням зі сторінки дає те саме, що `defaultSelection` з `selected` сервера, разом із розбіжністю, чия відомість вибрана (H1).
3. Кнопка «Записати обстановку сцен (N)» після запуску, який записав усі сцени: N = 0, кнопки немає (H2).
4. MCP `start_run(action=place_setting)` без `plan_fingerprint` і з `confirm=true` — відмова, нічого не запущено (H3).
5. Чат-сесія `places` після того, як змінився план сцени: відбиток не збігається, сесія відкривається наново, а не продовжує стару (H3).

---

### H1: Сторінки — прохід по місцях і його пропозиція

**Files:** `web/static/character-extract.js`, `web/templates/characters.html`, `web/templates/locations.html`, `web/static/locations.js`, `web/static/i18n.json`; тести `tests/web/js/character_extract.mjs`, `tests/web/js/locations.mjs`, `tests/web/browser/character-extract.spec.mjs`, `tests/web/browser/locations.spec.mjs`.

**Рішення:**
- `installCharacterExtract({…, scope})`: перегляд і запуск передають `scope`; сторінка «Персонажі» — `all`, «Локації» — `places` (кнопка «Шукати обстановку місць», той самий діалог перегляду й запуску).
- `renderProposal` для `places`: групи «Місця сцен» (як зараз), «Обстановка місць» (на місце: аспект, текст, сцена-посилання, цитата, позначка «з плану» для `kind='plan'`, додаткові джерела), «Розбіжності» («Наявне: … · Нове: …», цитата). Чекбокси за `selected`.
- `acceptBody` додає `entries`, `conflicts`; `defaultSelection` бере `selected` з сервера.
- Пропозиція іншого `scope`, ніж сторінка: повідомлення з посиланням на сторінку свого режиму (ключі `character_extract.ui.proposal_other_scope_*`).

- [ ] Тести node: `acceptBody` з `entries/conflicts`; `defaultSelection` за `selected`; рядок «з плану»; повідомлення іншого `scope`.
- [ ] Playwright (мок маршрутів, як чинні специфікації): «Локації» → перегляд → запуск → пропозиція → прийняття вибраного; тіло запиту прийняття точне.
- [ ] Commit `feat: відомості місця — прохід по місцях на сторінках`.

### H2: Сторінка «Локації» — окремий запуск, дії розбіжності, злиття з якорем у кошику

**Files:** `storage/locations.py` (`locations_view`: `actions` розбіжності; `waiting_scenes` — число з `setting_plan`), `location_entries.py` (`merge_disagreements(cards, card_id, positions)`), усі виклики `merge_disagreements`, `web/static/locations-panel.js`, `web/static/locations.js`, `i18n.json`; тести `tests/test_location_entries.py`, `tests/storage/test_story_locations.py`, `tests/web/js/locations.mjs`, `tests/web/browser/locations.spec.mjs`.

**Рішення:**
- `actions` розбіжності — список із `keep|replace|from_scene`, рахується тими самими умовами, що `resolve_conflict` (сцена якоря, кошик чи вилучена, `origin='imported'`); одна функція для обох (не дублюй умов).
- `merge_disagreements(cards, card_id, positions)`: власна відомість цілі злиття з якорем поза активними сценами не рахується (§2); відомості інших карток — як зараз. Пін кута з PR 1: ціль має лише відомість з якорем у кошику, картка B — пізнішу відомість → B видно.
- Кнопка «Записати обстановку сцен (N)» (N з `locations_view`), діалог перегляду (`POST …/place-setting/preview`: сцени, виклики, вартість, причина неготовності), «Запустити» → `POST /api/runs {mode:'place_setting', setting_plan_fingerprint}`; 409 — перегляд наново; прогрес — чинний рядок запусків.

- [ ] Тести Python: `actions` для трьох відмов і для звичайної розбіжності; кут злиття; `waiting_scenes`.
- [ ] Тести node/Playwright: лише дії з `actions`; кнопка з N і без (N=0); тіло запуску точне; 409 → новий перегляд.
- [ ] Commit `feat: відомості місця — окремий запуск і дії розбіжності на сторінці`.

### H3: MCP і чат

**Files:** `mcp/bridge.py` (`start_run`, `open_character_search`, `get_run`, `accept_character_proposal`, `next_steps`, INSTRUCTIONS, `BRIDGE_RUN_MODES`), `application/chat_extract.py`, `web/routes_chat_extract.py`, `onboarding/wizard.py` (за `scope` пропозиції); тести `tests/mcp/test_bridge_*`, `tests/application/test_chat_extract_*`, `tests/onboarding/test_wizard_state.py`.

**Рішення:**
- `start_run(action=character_extract, scope='all'|'places')`, `open_character_search(scope=…)`; `get_run` показує `scope`, `entries`, `conflicts`; `accept_character_proposal(…, entries=None, conflicts=None)` (перегляд без `confirm`, як зараз).
- `start_run(action=place_setting)` — перегляд без `confirm` (сцени, вартість, `plan_fingerprint`), запуск лише з `confirm=true` і `plan_fingerprint`; без відбитку — відмова (`BRIDGE_RUN_MODES` як `memory_entities`). Будь-який режим твору.
- Чат-сесія `places`: `ChatExtractSession.scope`, відкриття продовжує лише за тим самим `scope`; контекст, розбір (`parse_places`), `apply_group(entry_numbers=…)`, публікація — як черговий запуск.
- `next_steps`: сцена з ключем, чий етап пропускається як `no_places`/`flashback`/`bible`, — підказка `get_stage_task(stage='place_setting', scene_id)` (вона знімає сліди); є сцени, що чекають, — підказка `start_run(action=place_setting)` (у режимі «obscura») або завдань `get_stage_task` (чат і «Пишу сам»).
- Майстер: `proposal_pending` лише для `scope='all'`; для `places` — посилання на «Локації».

- [ ] Тести: кожен новий параметр і відмова (точні тексти); сесія `places` від відкриття до публікації; підказки `next_steps` для трьох пропусків і для сцен, що чекають.
- [ ] Commit `feat: відомості місця — MCP і чат для проходу по місцях і окремого запуску`.

### H4: Англійські тексти збоїв етапів (inline, мала задача)

**Files:** `web/static/i18n.json`, тест `tests/web/test_run_progress_ui.py`.

- [ ] Ключі для «Вичерпано ліміт відповіді» і «Модель не дала відповіді» (і решти рядків мап у `generation/stages.py`, що ще не мають en), щоб `diagnostic(…, 'en')` перекладав їх, зокрема з префіксом «Сцена «…»: ».
- [ ] Тест: точний en для кожного рядка.
- [ ] Commit `fix: англійські тексти збоїв етапів`.

### H5: Документи, матриця, сайт, план

**Files:** `docs/spec-sections/LOCATION-ENTRIES.md` (S07 прохід, S08 розбіжність у пропозиції, S09 окремий запуск; рядки «Заявка → доказ» для `by/kind`, прийнятої відомості й розбіжності проходу), `docs/spec-sections/CHARACTER-EXTRACT.md` (S12: `scope`, промпт `character_places_v1`, ліміт 16 000), `docs/spec-sections/MCP-BRIDGE.md`, `docs/verification/traceability/LOCATION-ENTRIES.json` і `CHARACTER-EXTRACT.json` (усі нові тести ядра й обв'язки; `req('LOCATION-ENTRIES')` на тестах ядра), сайт uk/en (`memory.md`, `characters.md`, `mcp.md`, `workspace.md` — що робить прохід, кнопка «Записати обстановку сцен», «з плану»), `PLAN.md` O-13 → «зроблено» після мерджу (зараз — дата й посилання на план обв'язки), спека: рядок «Фактично» — після мерджу, не зараз.

- [ ] `scripts/check_docs.py` і `scripts/check_site.py` зелені.
- [ ] Commit `docs: відомості місця — прохід по місцях і окремий запуск`.

### H6: Перевірка

- [ ] Повні ворота; Playwright `locations`, `character-extract`, `workspace-telemetry`, `run-status-collapse`, `save-and-run` (з'єднання `.venv` і `frontend\node_modules` створити й після прибрати `cmd /c rmdir`); відновити картинки.
