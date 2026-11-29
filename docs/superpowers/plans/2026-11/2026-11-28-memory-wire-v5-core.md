# Wire v5 пам’яті — план ядра

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Мета:** етап пам’яті відповідає у wire v5, схема якого має сталу структуру за будь-якої кількості ліній, карток і локацій. Сервер перекладає v5 у v4 і далі працює наявний конвеєр.

**Архітектура:** новий модуль `memory/wire_v5.py` (схема, перекладач у v4-форму, мітки порушень у шляхах v5). Розбір, повтор, перегляд ядра й запит розгалужуються на `'5'` поряд з `'4'`. Вбудований промпт і контракт переходять на `/5`; власні `/4` лишаються робочими.

**Стек:** Python 3.12, pydantic, pytest; ванільний JS налаштувань (`src/storygen/web/static`), node-тести `tests/web/js/*.mjs`.

**Специфікація:** [2026-11-28-memory-wire-v5-design.md](../../specs/2026-11/2026-11-28-memory-wire-v5-design.md) — §2 формат, §3 підключення, §4 перевірка, §5 SPEC.MD.

## Глобальні обмеження

- Межі не змінюються: v5 використовує `schema_bounds_v4` як є. Ключі fragments — ті самі (`memory_schema_bounds`, `memory_tracked`), змінюється лише `memory_wire_version='5'`.
- Журнал лишається `schema_version=3`. Відповідь v5 дає побайтово той самий журнал, що й еквівалентна відповідь v4.
- Ключові слова схеми — лише `type`, `properties`, `required`, `additionalProperties`, `items`, `enum`, `minItems`, `maxItems`. Порожній `enum` недопустимий: без кандидатів поле — `{type: string}`, масив — `maxItems: 0`.
- Ніякого повтору виклику й прихованого запасного шляху після помилки (MODEL-002).
- Розбір v2–v4 збережених спроб не змінюється.
- Документація українською; маркери OpenSpec англійською.
- Перевірка: `PYTHONIOENCODING=utf-8 .venv/Scripts/python scripts/check_docs.py` і повний pytest з короткого шляху `C:/tmp/<коротка-назва>` (AGENTS.md, WinError 206).

## Фокус рев’ю

1. **Модель дає рішення v5 з невідомим `character_id`/`slot`/`claim_id` у режимі «JSON за промптом»** (там немає `enum`). Очікується `schema` з міткою `core[i]`/`threads[i]`, а не виняток. Тест — задача 1.
2. **`entity_ids` містить ID, що є і серед персонажів сцени, і серед учасників.** Для станів — персонаж, для решти — учасник. Тест — задача 1.
3. **Склеєні ID доказів у рішеннях v5 (`"f000014_f000019"`) у режимі «JSON за промптом».** Розділяються, як у v4, з тим самим попередженням. Тест — задача 2.
4. **Збережена спроба v4 після оновлення** (повтор, перегляд ядра) читається як раніше, а не як v5. Тест — задача 2.
5. **Автор правує й зберігає власний промпт `/4`.** Контракт лишається `/4` і на сервері, і в мітці клієнта; без прапорця переходу виклики йдуть шляхом v4. Тести — задача 4.

---

### Задача 1: модуль wire v5 — схема й перекладач

**Файли:**
- Створити: `src/storygen/memory/wire_v5.py`
- Змінити: `src/storygen/memory/violations.py` (`_label` для шляхів v5)
- Тест: `tests/memory/test_wire_v5.py`; допоміжне `v5_response(...)` у `tests/memory/wire_helpers.py`

**Інтерфейси:**
- Споживає: `schema_bounds_v4`, `check_v4`, `split_joined_evidence`, `wire_v4_events`, `MemoryWireV4`, `USED`, `FLASHBACK_FACT_LIMIT`, `_object` (з `wire_v3`).
- Створює:
  - `memory_wire_v5_schema(bounds: dict) -> dict`;
  - `wire_v5_to_v4(data, bounds: dict) -> tuple[dict, list[Violation], dict[str, str]]` — v4-форма, порушення перекладу, відображення міток v4 → шляхи v5;
  - `check_v5(data, previous, bounds) -> tuple[list[Violation], bool]` — переклад, `split_joined_evidence`, `check_v4`, мітки перекладено у v5; друге значення — чи було розділення склеєних ID;
  - `wire_v5_events(data, previous, prose_id, prose, bounds, *, scene_id=None) -> MemoryJournal`.

- [ ] **Крок 1: тести схеми.** У `test_wire_v5.py`, межі будуються синтетично, як у `docs/superpowers/specs/2026-11/2026-11-28-memory-wire-v5-probe/probe_v5.py::bounds`:
  - `test_schema_structure_constant` — `metrics(schema)` (кількість об’єктів, масивів, властивостей) для `bounds(0,0,10,0,0,0)` і `bounds(20,11,41,5,30,10)` однакові за ключами `objects`, `arrays`, `props`;
  - `test_schema_shape` — верхні ключі рівно `schema_version, core, threads, add, change`; `schema_version.enum == [5]`; `add.items.properties.category.enum == ['facts','character_states','open_threads','timeline']`; `entity_ids.items.enum` = персонажі ∪ учасники ∪ локації без повторів, у цьому порядку; `core.minItems == core.maxItems == 5·T`; `threads.minItems == threads.maxItems == N`; `add.maxItems == 12`;
  - `test_schema_introduced_only_with_unestablished` — `introduced` у `core.items.status.enum` лише коли в `bounds.unestablished` є слот;
  - `test_schema_without_candidates` — без фрагментів: статуси з доказами зникають, `add`/`change` мають `maxItems: 0`; без ліній `threads.maxItems == 0` і `claim_id` — `{type: string}`; без станів `change.maxItems == 0`;
  - `test_schema_flashback` — `category.enum == ['facts']`, `add.maxItems == fact_limit` (6 без `fact_limit`), `core`/`threads`/`change` мають `maxItems: 0`;
  - `test_schema_keywords` — жодних ключових слів поза списком із глобальних обмежень.

- [ ] **Крок 2: тести перекладу**, на фікстурах `test_wire_v4.py` (`PREV`, `BOUNDS`, `PROSE`, `SOURCES`, `T1`, `T2`, `MOOD`):
  - `test_v5_journal_equals_v4` — для кількох наборів рішень (`changed` у слоті, `unknown`, `introduced`, лінія `closed`, додавання всіх категорій, `update`/`retire`) `wire_v5_events(v5)` дорівнює `wire_v4_events(v4)` подія в подію; порядок `add` у v5 перемішано між категоріями, а журнал той самий;
  - `test_v5_duplicate_decision` — дві однакові пари (персонаж, слот) → `('core[5]','schema')`; повтор лінії → `('threads[1]','schema')`;
  - `test_v5_missing_decision` — пропущений слот → `('core.h.clothing','schema')`; пропущена лінія → `(f'threads.{T1.claim_id}','schema')`;
  - `test_v5_unknown_ids` — невідомий `character_id`, `slot`, `claim_id`, `category`, `action` → `schema` з міткою елемента v5, без винятку;
  - `test_v5_entity_split` — межі з `participant_ids=['h','x']` і `location_ids=['loc1']`: `add` стану з `entity_ids=['h','loc1']` → `character_ids=['h']`, `location_ids=['loc1']`; факт з `['h','loc1']` → `participant_ids=['h']`, `location_ids=['loc1']`; факт з ID поза учасниками → `('add[0]','participant_unknown')`; стан з ID поза персонажами → `('add[0]','scope_unknown')`;
  - `test_v5_labels_mapped` — `add_limit` лишає мітку v4 `<категорія>.add` (наприклад `facts.add`), `evidence_unknown` у третьому додаванні → `add[2]`, у другій зміні → `change[1]`, `target_twice` лишається `$`;
  - `test_v5_flashback_only_facts` — у межах flashback елемент `add` іншої категорії → `('$','flashback_only_facts')`;
  - `test_v5_wrong_version` — `schema_version: 4` → `('$','wire_version')`.

- [ ] **Крок 3: запустити тести й побачити падіння.** `pytest tests/memory/test_wire_v5.py -q` → помилка імпорту `wire_v5`.

- [ ] **Крок 4: реалізувати `wire_v5.py`** за специфікацією §2:
  - `wire_v5_to_v4` не мутує вхід. Конверт v5 (відсутній ключ, не список, не об’єкт, інший `schema_version`) → порушення рівня `$` або секції (`core`, `threads`, `add`, `change`), як `_envelope` у v3/v4.
  - Елементи розкладаються в порядку відповіді; `core` → `{cid: {slot: рішення}}`, `threads` → `{claim_id: рішення}`. Поля `character_id`/`slot`/`claim_id` прибираються з рішення до v4.
  - Порядок перевірок: переклад → `split_joined_evidence` → `check_v4` → перекладені мітки.
  - Мітки: `{category}.add[k]` → `add[i]`, `character_states.update|retire[k]` → `change[i]`, `core.<cid>.<slot>` → `core[i]` і `threads.<id>` → `threads[i]`, якщо рішення є у відповіді; інакше мітка v4 лишається (каже, чого бракує).
- [ ] **Крок 5: `violations._label`** перетворює `add[i]`, `change[i]`, `core[i]`, `threads[i]` на «Додавання i+1», «Зміна i+1», «Рішення ядра i+1», «Рішення лінії i+1». Тест у `test_wire_v5.py::test_v5_label_text`.
- [ ] **Крок 6: тести проходять.** `pytest tests/memory/test_wire_v5.py tests/memory/test_wire_v4.py -q` → PASS.
- [ ] **Крок 7: коміт.** `feat(memory): wire v5 — схема й перекладач у v4 (#365)`

### Задача 2: розбір, повтор, перегляд ядра й запит для `'5'`

**Файли:**
- Змінити: `src/storygen/memory/journal.py:347` (`_parse_memory_data`), `src/storygen/memory/replay.py:55–65`, `src/storygen/memory/core_review.py:30` і `captured_wire`, `src/storygen/generation/stages.py:333–334`, `src/storygen/providers/requests.py:96–112`, `scripts/continuity_bench/mirror.py:205` (та сама умова `== '4'`, що й у `stages.py`; стенд бере `memory_wire_version(None)` і після задачі 3 отримає `'5'`), `scripts/continuity_bench/inputs.py:59` (додати `memory/wire_v5.py` у перелік файлів продукту)
- Тест: `tests/generation/test_memory_v5_pipeline.py`, доповнення `tests/memory/test_core_review.py`

**Інтерфейси:**
- Споживає: `check_v5`, `wire_v5_events`, `memory_wire_v5_schema`, `JOINED_EVIDENCE_WARNING` з задачі 1.
- Створює: `parse_memory_result(..., wire_version=5, bounds=...)`.

- [ ] **Крок 1: тести.**
  - `test_parse_v5_publishes` — `parse_memory_result(v5_raw, PREV, 'p2', PROSE, 'evidence_delta', ['h'], wire_version=5, bounds=BOUNDS)` дає той самий журнал, що й v4;
  - `test_parse_v5_without_bounds` → `ValueError` з тим самим текстом, що й для v4 («…потрібні зафіксовані межі схеми»), але про v5;
  - `test_parse_v5_joined_evidence` — склеєний рядок у рішенні лінії → журнал і попередження `JOINED_EVIDENCE_WARNING`;
  - `test_parse_v5_violations_payload` — `MemoryViolations.payload()` має мітки v5;
  - `test_request_v5_schema` — `generation_request('memory', settings_json_schema, …, fragments={'memory_wire_version':'5','memory_schema_bounds':…})` кладе `memory_wire_v5_schema(bounds)` у `response_format`; для `'4'` — як і раніше `memory_wire_v4_schema`;
  - `test_stage_passes_bounds_v5` — `execute_stage` для спроби з `'5'` публікує журнал (bounds доходять до розбору);
  - `test_replay_v5` і `test_core_review_v5` — офлайн-повтор і `captured_wire` читають збережену відповідь v5; спроба `'4'` читається як раніше.
- [ ] **Крок 2: тести падають.** `pytest tests/generation/test_memory_v5_pipeline.py -q` → FAIL.
- [ ] **Крок 3: реалізувати.** У `_parse_memory_data` гілка `wire_version==5` поряд з 4: ті самі вимоги до меж, `check_v5`, `MemoryViolations`, попередження, `wire_v5_events`. `stages.py` передає межі для `'4'` і `'5'`. `replay.py` і `core_review` приймають обидві версії (`core_review` для v5 бере v4-форму з `wire_v5_to_v4` і далі як є). `requests.py`: `wire == '5'` → `memory_wire_v5_schema`.
- [ ] **Крок 4: тести проходять.** `pytest tests/generation/test_memory_v5_pipeline.py tests/generation/test_memory_v4_pipeline.py tests/memory -q` → PASS.
- [ ] **Крок 5: коміт.** `feat(memory): розбір і запит wire v5`

### Задача 3: контракт `/5`, промпти й контекст

**Файли:**
- Змінити: `src/storygen/domain.py:186`, `src/storygen/prompt_contracts.py:49–58`, `src/storygen/generation/prompts.py:9,18`, `src/storygen/language.py:20`, `src/storygen/self_check.py:20`, `src/storygen/generation/context.py:422–488`, `src/storygen/generation/memory_build.py:95`
- Створити: `src/storygen/generation/resources/memory_delta_uk_v5.txt`, `memory_delta_en_v5.txt`
- Видалити: `memory_delta_uk_v4.txt`, `memory_delta_en_v4.txt` (рішення власника 2: відкату на вбудований v4 немає)
- Тест: `tests/generation/test_prompt_contracts.py`, `tests/generation/test_memory_v5_pipeline.py`

**Інтерфейси:**
- Споживає: задачі 1–2.
- Створює: `expected_contract('memory', evidence_delta).schema_version == 5`; `compatible_contract(expected, actual)` — `True` також для `actual == memory/evidence_delta/4`, коли очікується `/5`.

- [ ] **Крок 1: тести.**
  - `test_expected_memory_contract_v5` — `memory/evidence_delta/5`;
  - `test_custom_v4_compatible` — `/4` сумісний з очікуваним `/5`, `/2` і `/3` — ні; `memory_wire_version(ref /4) == 4`, `memory_wire_version(None) == 5`;
  - `test_builtin_prompt_v5` — вбудований промпт uk і en містить `"schema_version":5`, `"category"`, `"entity_ids"`, `"change"`; правило знятого одягу є в обох (оновлений MEMORY-002-S13);
  - `test_context_wire_v5` (оновлений MEMORY-002-S09) — `build_context` зі стандартним промптом пише `memory_wire_version='5'`, межі тієї самої форми; з власним `/4` — `'4'`;
  - наявні `tests/generation/test_memory_build.py::test_prose_memory_request_is_the_stage_request` і `tests/continuity_bench/test_cb_inputs.py::test_first_scene_request_is_prose_memory_request` проходять з `'5'`; режим відповіді стенду (`prompt_json`, `test_memory_role_is_product_default_with_stand_provider`) у ядрі не змінюється — це периферія.
- [ ] **Крок 2: тести падають.**
- [ ] **Крок 3: реалізувати.**
  - `PromptContract.schema_version: Literal[1, 2, 3, 4, 5]`.
  - Промпт v5 — переклад правил v4 на нову форму, без нових правил. Перший рядок прикладу: `{"schema_version":5,"core":[],"threads":[],"add":[],"change":[]}`. Опис полів: `core` — по одному елементу на кожну пару персонаж/слот з «ЯДРА СТАНУ»; `threads` — по одному на кожну лінію з «АКТИВНИХ ЛІНІЙ»; `add.category`; `entity_ids` — для `character_states` персонажі, чий це стан, і локація; для решти — учасники й локація; `change` — `update`/`retire` лише для `claim_id` з `mutable`. Ліміти: до 3 `add` на категорію, до 12 загалом.
  - `projection_version` у `memory_metrics` лишається `memory-catalog-v4` для wire 5, бо каталог той самий (рядок у `context.py:482,488` рахується від версії каталогу, не wire).
- [ ] **Крок 4: тести проходять.** `pytest tests/generation tests/memory -q` → PASS.
- [ ] **Крок 5: коміт.** `feat(memory): вбудований промпт і контракт /5`

### Задача 4: налаштування — `/4` зберігається, перехід веде на `/5`

**Файли:**
- Змінити: `src/storygen/web/routes_settings.py:124–170` (`upgrade_memory_wire`, `_custom_contract`), `src/storygen/role_profiles.py:64–72`, `src/storygen/web/static/settings.js:82`, `src/storygen/web/static/settings-state.js:28–33`, `src/storygen/web/static/i18n.json` (`memory.prompt.upgrade_v4`, `memory.prompt.upgrade_v4_help`, uk і en)
- Тест: `tests/web/test_evidence_settings.py` (або поряд із чинними тестами `upgrade_memory_wire`), `tests/web/js/prompt_contract_label.mjs`

**Інтерфейси:**
- Споживає: `compatible_contract`, `expected_contract` із задачі 3.

- [ ] **Крок 1: тести.**
  - `test_edit_custom_v4_keeps_v4` — збереження зміненого тексту власного `/4` без `upgrade_memory_wire` лишає `prompt_contract` `/4`;
  - `test_upgrade_to_v5` — `upgrade_memory_wire=True` для `/2`, `/3` і `/4` дає `/5`; текст помилки для іншої ролі не згадує «v4»;
  - `test_profile_import_v4` — профіль ролі пам’яті з `/4` імпортується;
  - JS (`prompt_contract_label.mjs`): `expectedPromptContract('memory','evidence_delta',{…schema_version:4},'id','текст',false) === 'memory/evidence_delta/4'`; з `upgrade=true` → `/5`; порожній текст → `/5`; прапорець переходу видимий для `/4`.
- [ ] **Крок 2: тести падають.**
- [ ] **Крок 3: реалізувати.** Сервер: `_custom_contract` зберігає наявний контракт для `/2`, `/3`, `/4`; коментар і текст помилки без номера версії. Клієнт: `[2,3]` → `[2,3,4]` в обох файлах, очікуване `4` → `5`, коментар «standard v4 prompt» → v5. i18n: тексти переходу кажуть «на поточний формат пам’яті», без номера; ключі не перейменовувати.
- [ ] **Крок 4: тести проходять.** `pytest tests/web -q` і `node tests/web/js/prompt_contract_label.mjs` → PASS.
- [ ] **Крок 5: коміт.** `feat(settings): власний промпт пам’яті /4 лишається робочим`

### Задача 5: SPEC.MD і traceability

**Файли:**
- Змінити: `SPEC.MD` (MEMORY-002, MEMORY-003 «Сумісність», PROMPT-CONTRACT), `docs/verification/traceability.json`

- [ ] **Крок 1: SPEC.MD** за специфікацією §5:
  - абзац «Wire v5» у MEMORY-002 після абзацу v4: формат, схема, перекладач, мітки, розкладання `entity_ids`, запас межі Anthropic з посиланням на додаток зонду;
  - вступ MEMORY-002: «кожен новий виклик SHALL використовувати wire v5»; v4 — для збережених спроб і власних `/4`;
  - абзац «`enum` фрагментів лишається… Усунене відхилення: розмір схеми ріс з кожною лінією» переписати: прибраний `enum` зменшив розмір, але об’єкт рішення на лінію лишався й упирався в межу Anthropic; нове усунене відхилення — #365 (6 ліній або будь-яка картка → HTTP 400 «compiled grammar is too large»);
  - «Відомі обмеження»: межа граматики Anthropic не задокументована, виміряний запас v5; власний `/4` зі строгою схемою на Anthropic упирається в межу; переліки ростуть з книжкою (OpenAI — 1000 значень);
  - PROMPT-CONTRACT: `memory/evidence_delta/5`, сумісність `/4`; MEMORY-003: старіша версія не прочитає спробу wire v5;
  - Scenario MEMORY-002-S15…S19 (назви — специфікація §5), оновлені S09 і S13; кожен з `<a id>`.
- [ ] **Крок 2: traceability.** Записи S15–S19 з тестами задач 1–4; S09 і S13 вказують на нові тести.
- [ ] **Крок 3: перевірка.** `PYTHONIOENCODING=utf-8 .venv/Scripts/python scripts/check_docs.py` → «…узгоджені».
- [ ] **Крок 4: коміт.** `docs(spec): MEMORY-002 wire v5`

### Після ядра

- Повний гейт із короткого шляху: detached worktree `C:/tmp/wv5` на коміт гілки, junction на `.venv` і `frontend/node_modules`, `python scripts/verify.py`.
- Наскрізне рев’ю гілки (фінальне рев’ю subagent-driven).
- Окремий план периферії, від ядра як воно є: стенд узгодженості на v5 і `json_schema`, жива проба справжнього тіла (Haiku, Sonnet), прогін якості за критеріями специфікації §4. Бюджет — окрема згода власника. Злиття PR — лише після периферії (рішення власника 2).
