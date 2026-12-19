# Відомості місця — PR 3, ядро: прохід лише по місцях

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** запуск `character_extract` зі `scope='places'` читає прозу й плани сцен і пропонує відомості місць і розбіжності, які автор приймає поштучно; окремий запуск `place_setting` записує обстановку сцен, що чекають на неї (рішення власника 2026-12-19, «Окрема дія»).

**Architecture:** правило §4.2 (`location_setting.py::_apply`) параметризується походженням (`memory`|`model`) і текстом-джерелом (проза чи план), а джерело відомості пам'ятає `by` і `kind`. Пропозиція рахується цим правилом на копії карток у порядку сцен (`extract_run.publish`), прийняття — ще раз на свіжому стані в транзакції (`extract_accept`). Режим `places` іде тим самим конвеєром `character_extract` (план, контекст, виконання, публікація), з іншою схемою відповіді й промптом.

**Tech Stack:** Python 3.12, pydantic strict (`DomainModel`), SQLite `BEGIN IMMEDIATE`, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md` (§2 джерела, §4.2, §5, поправка PR 3).

## Global Constraints

- Аспекти: `layout, floor, walls, ceiling, windows, doors, furniture, appliances, lighting, finish, smell_sound, general`; однозначні — `floor, walls, ceiling`; модель не дає `general`.
- Текст відомості ≤ 300 знаків, без розриву рядка; до 200 відомостей на картку; до 20 джерел на відомість, одне на сцену.
- Цитата — підрядок прози чи плану сцени після `location_entries.norm` (одна нормалізація для всіх відомостей).
- Відомість з проходу: `origin='model'`, `availability='from_scene'`, якір — сцена; джерело `by='model'`, `kind='prose'|'plan'`. Типові `by='memory'` і `kind='prose'` не пишуться в payload.
- Повторний запуск `place_setting` знімає лише джерела `by='memory'`.
- Ліміт виходу для `places` — 16 000 токенів; для `all` лишається 24 000.
- Відомості з плану пропонуються невибраними; з прози — вибраними.
- Прийняття понад межу 200 на картку — 400 з назвою картки, нічого не записується.
- `scope='all'` поводиться й дає відбитки плану точно як до зміни (старі запуски читаються).
- Мова повідомлень — українська з ключами каталогу `i18n.json` (uk/en), як у сусідніх модулях.
- Тести — правило 5 CLAUDE.md: точні твердження, без умов у тестах, межі й помилки.

## Review Focus

1. Відомість, прийнята з цитатою з плану, переживає повторний `place_setting` тієї сцени з іншою відповіддю моделі (Task 1).
2. Розбіжність у пропозиції проти відомості, запропонованої тут же, прийнята без неї — пропуск із причиною, а не відомість чи 500 (Task 4).
3. Між публікацією й прийняттям автор змінив чинну відомість — запропонована розбіжність стала додаванням чи повтором: пропуск із причиною (Task 4).
4. Сцена лише з планом (без прози) і сцена лише з прозою (без плану) обидві читаються в `places`; сцена без обох — у пропущених (Task 2).
5. Сцена, що чекає на обстановку, але стала флешбеком між переглядом і запуском — запуск `place_setting` її пропускає без виклику й іде далі (Task 5).

---

### Task 1: Джерело пам'ятає `by` і `kind`; правило з походженням

**Files:**
- Modify: `src/storygen/location_entries.py` (`EntrySource`)
- Modify: `src/storygen/location_setting.py` (`_retract`, `_usable`, `_apply`, нова `propose_setting`, `PlaceItem`)
- Test: `tests/test_location_entries.py`, `tests/test_location_setting.py` (або чинний файл правила — знайди, де тести `rerun_setting`)

**Interfaces:**
- Produces:
  - `EntrySource(scene_id: str, quote: str, by: Literal['memory','model']='memory', kind: Literal['prose','plan']='prose')`; `by`/`kind` з типовими значеннями не серіалізуються (`exclude_if`, як поля `RunRequest`).
  - `PlaceItem(SettingItem)` з `scene: str` і `source: Literal['prose','plan']='prose'` — запис відповіді проходу.
  - `propose_setting(cards, scene_id, positions, texts: Mapping[str,str], places, refs, items: Sequence[PlaceItem], new_id) -> SettingOutcome` — правило `_apply` з `origin='model'`; `texts` — `{'prose': …, 'plan': …}` (порожній рядок для відсутнього); цитата перевіряється в тексті свого `source`; нова відомість і повтор пишуть джерело `by='model'`, `kind=item.source`; розбіжність — `origin='model'`.
  - `SettingOutcome` додає `added_ids: list[str]` і `conflict_ids: list[str]` (нові id у порядку записів; для повернутої з повтором розбіжності — її id) — щоб публікація й прийняття знали рішення по кожному запису.

- [ ] **Step 1: Тести** (кожен — один факт):
  - `test_entry_source_defaults_are_not_written`: `EntrySource(scene_id='s1',quote='q').model_dump(mode='json')=={'scene_id':'s1','quote':'q'}`; з `by='model',kind='plan'` — обидва поля в дампі.
  - `test_rerun_keeps_model_sources`: відомість `origin='model'` із джерелом `by='model',kind='plan'` сцени s1; `rerun_setting` для s1 з порожнім `items` → відомість лишається з тим самим id і джерелом; `reopened_scene_ids==[]`.
  - `test_rerun_drops_memory_source_on_model_entry`: та сама відомість має ще джерело `by='memory'` сцени s2; `rerun_setting` s2 з порожнім `items` → лишається лише `by='model'` джерело.
  - `test_propose_plan_quote_adds_model_entry`: `texts={'prose':'','plan':'Кухня: плитка на підлозі'}`, item `source='plan'`, quote `плитка на підлозі` → `added==1`, відомість `origin='model'`, джерело `EntrySource(scene_id='s1',quote='плитка на підлозі',by='model',kind='plan')`.
  - `test_propose_plan_quote_not_in_prose_is_dropped_for_prose_source`: та сама цитата з `source='prose'` → `dropped==1`.
  - `test_propose_conflict_has_model_origin`: чинна `memory` «плитка», item floor «лінолеум» → `conflicts==1`, `LocationConflict.origin=='model'`, `conflict_ids` — її id.
  - `test_apply_setting_unchanged_by_origin_parameter`: чинний тест повтору/розбіжності для `apply_setting` лишається зеленим без змін (не новий тест — перевір, що старі проходять).
- [ ] **Step 2:** запусти — падають.
- [ ] **Step 3:** реалізуй: `_retract` знімає лише `s.by=='memory'`; `_apply(..., origin, texts)` (нормалізуй кожен текст один раз); `_usable` перевіряє цитату в `texts[item.source]` (для `SettingItem` без `source` — `'prose'`); `apply_setting`/`rerun_setting` викликають з `origin='memory'`, `texts={'prose':prose,'plan':''}`. Додай `added_ids`/`conflict_ids` у `SettingOutcome` (типові `[]` через `Field`-безпечний спосіб NamedTuple: передавай явно скрізь).
- [ ] **Step 4:** `pytest -q tests/test_location_entries.py tests/ -k "setting or location_entries"` — зелене; повний `tests/generation/test_place_setting_*` і `tests/storage/test_location_setting_store.py` — без змін зелені.
- [ ] **Step 5:** commit `feat: відомості місця — джерело пам'ятає by і kind, правило з походженням model`.

### Task 2: План проходу `scope='places'`: сцени, план, відбиток, ліміт

**Files:**
- Modify: `src/storygen/run_models.py` (`RunRequest.extract_scope`)
- Modify: `src/storygen/characters/extract_plan.py` (`extract_plan`, `readiness`, `request_range`-подібне читання scope)
- Modify: `src/storygen/characters/extract.py` (`SceneProse` → додати план)
- Modify: `src/storygen/generation/extract_context.py` (`EXTRACT_PLACES_OUTPUT_TOKENS = 16000`, `resolve_extractor(roles, scope='all')`)
- Modify: `src/storygen/web/routes_characters.py` (`ExtractPreview.scope`)
- Test: `tests/characters/test_extract_plan.py`, `tests/web/test_character_extract_routes.py`

**Interfaces:**
- Produces:
  - `RunRequest.extract_scope: Literal['all','places'] = 'all'` (не пишеться, коли `'all'`; заборонене поза `character_extract`, як інші `extract_*`).
  - `extract_plan(repo, story_id, group_words=…, view=None, scene_range=None, executor='model', scope='all') -> dict`.
  - `SceneProse(scene_id, version_id, text, plan_version_id=None, plan='')` — для `all` план порожній.
- Рішення:
  - `places` читає сцену, якщо є готова проза (як зараз, `PROSE_KINDS`) **або** непорожній текст голови `plan`; сцена без обох — `skipped` з `NO_FINISHED_PROSE`. `version_id` прози може бути `None` для сцени лише з планом.
  - Відбиток (`_digest(payload)`) для `places` додає `scope` і `plan_version_id` кожної сцени; для `all` payload не змінюється (тест: відбиток `all` дорівнює зафіксованому значенню до зміни — візьми його з чинного тесту або обчисли один раз і пінни).
  - Ліміт виходу `places` — `EXTRACT_PLACES_OUTPUT_TOKENS`; потрапляє у відбиток через `max_output_tokens`, як зараз.

- [ ] **Step 1: Тести:**
  - `test_places_plan_reads_plan_only_scene`: сцена з планом без прози й сцена з прозою без плану → обидві в групах; сцена без обох — у `skipped` з `NO_FINISHED_PROSE`.
  - `test_places_fingerprint_changes_with_plan_head`: нова версія плану → інший `plan_fingerprint`; для `all` — той самий.
  - `test_all_fingerprint_unchanged`: відбиток `all` на фікстурі дорівнює пінованому рядку — значення обчисли на базовому коміті 0e5d5bf7 (до змін), не на зміненому коді.
  - `test_places_output_limit`: `resolve_extractor(roles,'places').max_output_tokens == 16000`, `'all'` — 24000 (якщо роль дає більше — мінімум, як зараз).
  - `test_preview_route_accepts_scope` / `test_preview_route_rejects_unknown_scope` (422/400 за чинним стилем).
  - `test_run_request_scope_only_for_extract`: `RunRequest(mode='memory', extract_scope='places')` → помилка валідації; `extract_scope='all'` не в `model_dump(mode='json')`.
- [ ] **Step 2–4:** червоне → реалізація → `pytest -q tests/characters tests/web/test_character_extract_routes.py tests/test_run_models*.py` зелене.
- [ ] **Step 5:** commit `feat: прохід по місцях — план, відбиток і ліміт для scope=places`.

### Task 3: Контекст, промпт і схема відповіді `places`

**Files:**
- Create: `src/storygen/generation/resources/character_places_uk.txt`, `character_places_en.txt`
- Modify: `src/storygen/generation/extract_context.py` (`build_extract_context(..., scope='all')`, `_user_text`)
- Modify: `src/storygen/characters/extract.py` (`PlacesResponse`, `parse_places`, `apply_group` для `places`)
- Modify: `src/storygen/providers/requests.py` (схема для `places`)
- Modify: `src/storygen/generation/stages.py` (розбір відповіді за scope: `attempt.context['extract_response']`)
- Test: `tests/generation/test_extract_context.py`, `tests/characters/test_extract.py`

**Interfaces:**
- Consumes: `PlaceItem` (Task 1), `SceneProse.plan` (Task 2).
- Produces:
  - `PlacesResponse(scenes: list[SceneCast] (лише `scene` і `locations`; `participants` порожній), entries: list[PlaceItem] (≤ 120))`; `parse_places(text) -> PlacesResponse` з тим самим текстом помилки, що `parse_extract`.
  - `ExtractState` тримає для `places` `entries: list[dict]` — записи відповіді з `scene` (уже як `scene_id`), `place` (уже як card id), `aspect`, `text`, `quote`, `source`, `same_as` (уже як entry id чи `None`) — у порядку надходження; `apply_group` перекладає короткі `s<N>`/`l<N>`/`e<N>` у id і відкидає записи з невідомими ключами (рахує в `dropped`).
- Рішення:
  - Користувацький текст `places`: «Каталог локацій:» з `l<N>: шлях` і під кожною чинні відомості групи (`e<N>: <аспект>: <текст>`, усі, не лише чинні для сцени) та відомості, уже запропоновані попередніми групами цього запуску; далі «Сцени:» з `[s<N>]`, «Проза:» і «План:» (порожні розділи опускаються). Каталогу персонажів немає.
  - Промпт — з `probe3b.py` (той самий, що етап `place_setting`, `generation/resources/place_setting_*`), доповнений: багато сцен, поле `scene`, `source` (`prose`|`plan`), цитата дослівно з тексту свого джерела, місця сцен як у `character_extract_v2` (лише рядок `locations` на сцену).
  - Політика ролі — `memory`, `stage='character_extract'`, як зараз.

- [ ] **Step 1: Тести:**
  - `test_places_context_shows_plan_and_entries`: точний текст користувацької частини для однієї сцени з прозою й планом і картки з однією відомістю (пінни рядок).
  - `test_places_context_has_no_character_catalogue`.
  - `test_parse_places_rejects_extra_and_bad_json` / `test_parse_places_accepts_minimal`.
  - `test_apply_group_places_maps_short_ids`: `s1`/`l1`/`e1` → id; невідомий `l9` → `dropped`.
  - `test_places_prompt_files_exist_uk_en` (завантаження `load_prompt('character_places', lang)`).
- [ ] **Step 2–4:** червоне → реалізація → `pytest -q tests/generation/test_extract_context.py tests/characters/test_extract.py tests/providers` зелене.
- [ ] **Step 5:** commit `feat: прохід по місцях — контекст, промпт і схема відповіді`.

### Task 4: Пропозиція й прийняття відомостей і розбіжностей

**Files:**
- Modify: `src/storygen/characters/extract.py` (`finalize(..., scope)`)
- Modify: `src/storygen/generation/extract_run.py` (`publish`, `reading_checkpoint` — пін версій плану, `unread_prose_changed` — і план)
- Modify: `src/storygen/characters/extract_accept.py` (`AcceptRequest.entries`, `.conflicts`, `_accept`)
- Modify: `src/storygen/storage/locations.py` (запис карток у транзакції: повторно використай запис `apply_scene_setting`/`change_locations`; `dependent_scene_ids` як там)
- Test: `tests/characters/test_extract_accept_entries.py` (новий), `tests/generation/test_extract_run.py`

**Interfaces:**
- Consumes: `propose_setting` (Task 1), `ExtractState.entries` (Task 3).
- Produces — форма пропозиції для `places` (для `all` нових полів немає):
  - `cards=[]`, `name_updates=[]`, `protagonist=None`, `casts=[]`, `locations` як зараз;
  - `entries: [{id:'pe<N>', scene_id, card_id, path, aspect, text, quote, source, selected: source=='prose'}]`;
  - `conflicts: [{id:'pc<N>', scene_id, card_id, path, aspect, text, quote, source, against: {entry_id, text} | {proposal_entry: 'pe<N>'}, selected: source=='prose'}]`.
  - `AcceptRequest.entries: list[str] = []`, `AcceptRequest.conflicts: list[str] = []` (id пропозиції); невідомий id → 400, як `_choice`.
  - Результат прийняття додає `changed_location_ids` (вже є) і пропуски `{item:{kind:'entry'|'conflict', id}, reason}`.
- Рішення:
  - **Публікація:** записи `ExtractState.entries`, згруповані за сценою в порядку сцен, проходять `propose_setting` по черзі на копії поточних карток (кожна сцена бачить попередні); `added_ids` дають `entries`, `conflict_ids` — `conflicts`; `against` — `proposal_entry`, коли розбіжність на відомість, додану тут же. Повтори й відкинуті не пропонуються (лише лічильники в `calls`-подібному підсумку: `entries_repeats`, `entries_dropped`).
  - **Прийняття:** у тій самій транзакції, що картки й місця: вибрані записи (у порядку пропозиції, за сценами) ще раз проходять `propose_setting` на свіжих картках; запис приймається, лише коли дає той самий вид (відомість → `added`, розбіжність → розбіжність проти тієї самої відомості, де `proposal_entry` замінюється id щойно доданої); інакше — пропуск із причиною `SKIP_ENTRY_CHANGED` («Відомість чи розбіжність змінилась після пошуку»). Розбіжність, чия `proposal_entry` не вибрана, — пропуск `SKIP_CONFLICT_WITHOUT_ENTRY` («Розбіжність приймається лише разом із запропонованою відомістю»). Сцена в кошику чи вилучена — пропуск як для `locations`.
  - Понад 200 відомостей на канонічній картці → `ValueError` з назвою картки (400), нічого не записано (`over_cap` правила > 0 при прийнятті = відмова, не пропуск).
  - Ревізія книги росте на 1, лише коли змінилась картка; `dry_run` відкочує, як зараз.

- [ ] **Step 1: Тести** (у новому файлі, фікстури — з `test_extract_accept_locations.py`):
  - `test_publish_places_proposal_entries_and_conflict` — точна пропозиція для двох сцен (плитка s1 з прози, лінолеум s3 з прози → `entries` з pe1, `conflicts` з pc1 проти `proposal_entry: 'pe1'`).
  - `test_publish_plan_entry_unselected`.
  - `test_accept_entry_writes_model_entry` — точна відомість на картці (`origin='model'`, джерело `by='model'`).
  - `test_accept_conflict_without_its_entry_is_skipped`.
  - `test_accept_conflict_with_its_entry` — розбіжність на id щойно доданої відомості.
  - `test_accept_skips_changed_entry` — між публікацією й прийняттям автор додав ту саму відомість → пропуск `SKIP_ENTRY_CHANGED`, ревізія не росте.
  - `test_accept_over_cap_refuses_whole_request` — 200 відомостей → 400 з назвою картки, картки й місця не змінені.
  - `test_accept_all_scope_unchanged` — чинні тести прийняття `all` зелені без змін.
- [ ] **Step 2–4:** червоне → реалізація → `pytest -q tests/characters tests/generation/test_extract_run.py` зелене.
- [ ] **Step 5:** commit `feat: прохід по місцях — пропозиція й прийняття відомостей і розбіжностей`.

### Task 5: Окремий запуск `place_setting` для сцен, що чекають на обстановку

**Files:**
- Modify: `src/storygen/run_models.py` (режим `place_setting`, `RunRequest.setting_plan_fingerprint`)
- Create: `src/storygen/generation/setting_plan.py` (`setting_plan`, `readiness`)
- Modify: `src/storygen/generation/readiness.py` (`pending_preview` / перегляд для режиму)
- Modify: `src/storygen/generation/worker.py` (винеси виконання одного `place_setting` сцени — той код, що зараз після memory, ~рядки 960–1030 — у функцію, яку викликають і конвеєр пам'яті, і новий режим; виконання режиму, зупинка й відновлення)
- Modify: `src/storygen/generation/run_progress.py` (прогрес: `stage_place_setting`)
- Modify: `src/storygen/web/routes_locations.py` чи де маршрути локацій (`POST /api/stories/{id}/place-setting/preview`)
- Test: `tests/generation/test_place_setting_batch.py` (новий), `tests/web/test_place_setting_batch_routes.py` (новий)

**Interfaces:**
- Produces:
  - `setting_plan(repo, story_id, view=None) -> dict` з `scene_ids: list[str]` (сцени, для яких `storage.location_setting.setting_skip(view, story, scene) is None`, у порядку сцен), `calls`, `cost` (`memory_build.memory_cost(repo, settings, [], setting_calls=len(scene_ids))`), `ready`, `reason`, `plan_fingerprint` (sha256 від списку `(scene_id, setting_key(scene))` і налаштувань ролі «Пам'ять», як відбитки сусідніх планів).
  - `run_place_setting(coordinator, run, scene_id) -> str | None` (у worker; повертає попередження «Сцена «…»: …» або `None`) — одна реалізація для конвеєра пам'яті й нового режиму.
  - `RunRequest(mode='place_setting', setting_plan_fingerprint=<64 hex>)`; поле заборонене поза режимом.
- Рішення:
  - Режим дозволений у будь-якому режимі твору (не пише тексту твору); роль «Пам'ять»; хмарний провайдер вимагає бюджету (`NO_BUDGET_LIMIT`, як у `character_extract`); один активний запуск на книгу, як сусідні.
  - Постановка: свіжий `setting_plan`, відбиток інший → `RevisionConflict` (409) з повідомленням у стилі `EXTRACT_PLAN_CHANGED`; `scene_ids` пінуються в чекпоінті (`{'pending':[…]}`); відновлення продовжує з першої необробленої, нового плану не рахує.
  - Перед кожною сценою `setting_skip` перевіряється знову: сцена, яка вже не потребує етапу (флешбек, без місць, той самий ключ), пропускається без виклику.
  - Збій етапу сцени — попередження в `run.warning` (формат PR 2), запуск іде далі; помилка провайдера чи бюджету зупиняє запуск `failed`.
  - Порожній список → `ready=False` з причиною «Немає сцен, що чекають на обстановку».

- [ ] **Step 1: Тести:**
  - `test_setting_plan_lists_waiting_scenes`: сцена з місцями й прозою без ключа — у списку; з ключем, що дорівнює `setting_key` — ні; флешбек — ні; без прози — ні; порядок — порядок сцен.
  - `test_setting_plan_fingerprint_changes_with_key`.
  - `test_place_setting_run_calls_each_scene_in_order` — фейковий провайдер: виклики `s1`, `s2`; картки містять відомості `memory`; ключі записано.
  - `test_place_setting_run_skips_scene_that_became_flashback` — без виклику.
  - `test_place_setting_run_failure_warns_and_continues` — точний `run.warning`.
  - `test_place_setting_run_resume_uses_pinned_list` — через справжній шлях відновлення.
  - `test_place_setting_run_stale_fingerprint_409`.
  - `test_place_setting_preview_route` — точний перегляд (`scene_ids`, `calls`).
  - чинні `tests/generation/test_place_setting_run.py` зелені без змін.
- [ ] **Step 2–4:** червоне → реалізація → `pytest -q tests/generation tests/web` зелене.
- [ ] **Step 5:** commit `feat: відомості місця — окремий запуск обстановки сцен, що чекають`.

---

Обв'язка (окремий план після рев'ю ядра): веб-сторінки «Персонажі» й «Локації» (вибір режиму, показ пропозиції, кнопка «Записати обстановку сцен (N)»), MCP `start_run(action=place_setting)`, MCP `start_run`/`open_character_search` зі `scope`, чат-сесія проходу з `place_setting_scene_ids`, підказка чату для сцен із ключем, що пропускають етап (`no_places`, `flashback`, `bible`), `merge_disagreements` без власних відомостей цілі з якорем у кошику, `actions` розбіжності з сервера, англійські тексти «Вичерпано ліміт відповіді» й «Модель не дала відповіді», SPEC (LOCATION-ENTRIES S07–S08, CHARACTER-EXTRACT S12), сайт uk/en, PLAN.md.
