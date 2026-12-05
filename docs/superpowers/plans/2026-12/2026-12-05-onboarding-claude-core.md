# Дорога Claude, ядро (PR 1) — план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** пошук персонажів і пам'ять діапазону може виконати будь-який чат-клієнт (Claude Desktop через MCP) без ключа й без майстра.

**Architecture:** план пошуку отримує виконавця `chat` (без ролі, бюджету й політики). Сесія чату в `app_settings['chat_extract:<story>']` тримає той самий checkpoint, що й запуск, і по групі приймає відповіді чату через `parse_extract` → `apply_group`; після останньої групи `publish` створює завершений запуск `character_extract`, тож прийняття пропозиції не змінюється. Пам'ять діапазону: межа в `app_settings['chat_memory:<story>']`, наступна сцена обчислюється `memory_build_target`.

**Tech Stack:** Python 3.12, FastAPI, pydantic, SQLite (`app_settings`, `runs`), FastMCP (`mcp/bridge.py`), pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-05-onboarding-claude-design.md` (§3, §3а, §5, §6, §7 п. 1).

## Global Constraints

- Мова повідомлень користувачу й документації — українська; маркери OpenSpec англійські.
- Нічого не викликає провайдера й нічого не рахує в бюджеті; ціна й тариф у плані чату відсутні.
- Сесію відкривають у будь-якому режимі твору (`chat`, `author`, `obscura`): пошук не пише тексту твору.
- Одна сесія на твір; повторне відкриття того самого діапазону з тим самим відбитком плану продовжує незавершену сесію.
- Завершена сесія лишається з `done: true` і `run_id`; 404 — лише коли сесії не було.
- Межа завдань сесії — `calls_bound` плану; група, що не вміщується, ділиться навпіл або пропускається, як у запуску.
- Кожна задача, що змінює архітектуру, комітить свою частину SPEC.MD і `docs/verification/traceability.json` разом з кодом (сценарії — задача 6, список ID); `PYTHONIOENCODING=utf-8 python scripts/check_docs.py` зелений після кожного коміту.
- `cost_usd` пропозиції чату — `None`: споживачі — лише `get_run` у bridge (рядок 1605, показ як є); сторінка персонажів його не читає.
- Тести: `PYTHONUTF8=1 C:/Projects/text-generator/.venv/Scripts/python.exe -m pytest <шлях> -q -p no:cacheprovider`.

## Review Focus

1. Дві вкладки Claude надсилають відповідь на ту саму групу одночасно — `save_session` робить CAS за `revision` у `BEGIN IMMEDIATE`, друга отримує 409, група не застосовується двічі (тест у задачі 3 з двома потоками).
2. Автор змінив прозу сцени, ще не прочитаної сесією — `chat-task` і `chat-result` порівнюють голову прози з закріпленою в `source` (як `unread_prose_changed`) і відповідають 409 `EXTRACT_PROSE_CHANGED` з порадою відкрити пошук заново (`restart`); сесія незмінна (задача 3).
3. Паралельно запущено пошук моделлю Obscura, і він завершився пізніше — пропозиція чату вже не поточна; `chat-result` все одно публікує новий запуск, і перемагає остання пропозиція (рішення §8; тест у задачі 3).
4. Після прийняття персонажів склад сцен ще не заповнено — `memory_build_target` повертав би ту саму сцену після збереженої пам'яті; `set_memory_limit`/`PUT chat-memory` заповнює склад (`apply_cast(propose_cast)`), а `memory_task` для сцени, недійсної лише через склад, відповідає 409 з порадою заповнити склад (задача 4).
6. Наступна сцена пам'яті не має завершеної прози — 400 з причиною, а не 500 (задача 4).
7. Твір у режимі `obscura` — завдання пам'яті з чату не видається (`guard_scene_write` для знайденої сцени), як для маршруту сцени (задача 4).
5. Межа пам'яті вказує на сцену в кошику або з іншого твору — запис межі відхиляється 400 (задача 4).

---

### Task 1: Виконавець `chat` у плані пошуку

**Files:**
- Modify: `src/storygen/characters/extract_plan.py`
- Test: `tests/characters/test_extract_plan_chat.py`

**Interfaces:**
- Produces: `extract_plan(repo, story_id, group_words=DEFAULT_GROUP_WORDS, view=None, scene_range=None, executor: Literal['model','chat']='model') -> dict` — той самий словник; для `chat`: `cost` = `{'per_call_usd': None, 'total_usd': None, 'reason': None}`, без `NO_MEMORY_ROLE`, `NO_BUDGET_LIMIT`, `_check_model_policy`.
- Produces: `chat_extractor(repo, story_id) -> RoleSettings` у тому самому модулі — `resolve_extractor(get_role_settings(...))` або, без ролі, `chat_role_settings(repo, story_id, 'memory')` з `temperature=EXTRACT_TEMPERATURE`.

- [ ] **Step 1: Тести**

```python
def test_chat_plan_ready_without_memory_role(book_without_roles):
    plan = extract_plan(repo, story_id, executor='chat')
    assert plan['ready'] and plan['groups'] and plan['reason'] is None
    assert plan['cost'] == {'per_call_usd': None, 'total_usd': None, 'reason': None}

def test_chat_plan_ignores_budget_limit(book_with_cloud_role_no_limit):
    assert extract_plan(repo, story_id)['reason'] == NO_BUDGET_LIMIT
    assert extract_plan(repo, story_id, executor='chat')['ready']

def test_chat_fingerprint_ignores_executor_and_cost(book_with_cloud_role):
    before = extract_plan(repo, story_id, executor='chat')['plan_fingerprint']
    change_memory_model(repo, story_id, model='other/model')        # той самий max_input_chars
    assert extract_plan(repo, story_id, executor='chat')['plan_fingerprint'] == before

def test_chat_fingerprint_follows_prose(book_without_roles):
    before = extract_plan(repo, story_id, executor='chat')['plan_fingerprint']
    save_manual_prose(repo, first_scene_id, 'Інший текст.')
    assert extract_plan(repo, story_id, executor='chat')['plan_fingerprint'] != before

def test_chat_plan_keeps_range_reasons(book_without_roles):
    trash(repo, last_scene_id)
    assert extract_plan(repo, story_id, scene_range=(first_scene_id, last_scene_id), executor='chat')['reason'] == RANGE_TRASHED
```

Фікстури будуйте з `tests/onboarding/helpers.py::imported_book` (книга без ролей) і наявних хелперів `tests/characters/test_extract_plan.py`.

- [ ] **Step 2: Запустити — FAIL** (`unexpected keyword argument 'executor'`).
- [ ] **Step 3: Реалізація.** Для `chat` замініть `extractor` на `chat_extractor`, пропустіть `upper_bound`, перевірку ліміту й `_check_model_policy`; у payload відбитка для `chat` приберіть `executor`, `tariff`, `budget_limit_nanos`, `cost` і додайте `'executor_kind': 'chat'`, щоб відбиток чату ніколи не збігся з відбитком моделі. `max_input_chars` у відбиток не йде, але впливає на групи, які в ньому є.
- [ ] **Step 4: Запустити — PASS**; також `tests/characters/test_extract_plan.py tests/characters/test_extract_range.py` без змін.
- [ ] **Step 5: SPEC + commit.** CHARACTER-EXTRACT: абзац «Виконавець чату» (план), сценарій S16 і traceability; `check_docs`; commit `feat(extract): план пошуку персонажів для виконавця чату`.

### Task 2: Сесія пошуку в чаті — відкриття

**Files:**
- Create: `src/storygen/application/chat_extract.py`
- Create: `src/storygen/web/routes_chat_extract.py`; Modify: `src/storygen/web/app.py` (підключити router біля `memory_entities_router`)
- Test: `tests/application/test_chat_extract_session.py`

**Interfaces:**
- Consumes: `extract_plan(..., executor='chat')`, `chat_extractor` (задача 1); `extract_run._start`-подібне складання checkpoint.
- Produces (application):
  - `SESSION_KEY = 'chat_extract:'` + story_id; модель `ChatExtractSession(DomainModel)`: `id: str, revision: int, from_scene_id: str|None, until_scene_id: str|None, group_words: int, plan_fingerprint: str, checkpoint: dict, done: bool=False, run_id: str|None=None, rejected_in_row: int=0`.
  - `load_session(db, story_id) -> ChatExtractSession | None`, `save_session(db, session)` (на `repo.write_transaction()`; `revision` +1 при кожному записі).
  - `open_session(repo, story_id, *, from_scene_id=None, until_scene_id=None, group_words=None, plan_fingerprint: str, restart=False) -> dict` → `{'session_id', 'continued': bool, 'groups_total', 'groups_left', 'done', 'run_id'}`.
  - `NO_SESSION = 'Сесії пошуку персонажів у чаті ще не відкрито'`.
- Produces (HTTP): `POST /api/stories/{story_id}/character-extract/chat-session` з тілом `{from_scene_id?, until_scene_id?, group_words? (1000–20000), extract_plan_fingerprint (64 hex), restart: bool=False}`; 400 з причиною неготового плану; 409 `EXTRACT_PLAN_CHANGED`.
- Checkpoint сесії: `{'phase': 'reading', 'state', 'pending', 'retried': False, 'source', 'start_cards_version_id', 'group_words', 'start_locations', 'calls_bound'}` — як `_start`, без `cost_nanos` і `per_call_usd`. Винесіть спільне складання з `_start` у `extract_run.reading_checkpoint(repo, story_id, view, plan, group_words) -> dict` і викликайте його з обох місць (`_start` додає `cost_nanos`/`per_call_usd`).

- [ ] **Step 1: Тести**

```python
def test_open_creates_session(book):          # будь-який режим, зокрема 'author'
    plan = extract_plan(repo, story_id, executor='chat')
    opened = open_session(repo, story_id, plan_fingerprint=plan['plan_fingerprint'])
    assert opened['continued'] is False and opened['groups_left'] == len(plan['groups'])

def test_reopen_same_range_continues(book_with_two_groups):   # одна група вже прийнята (через chat_result з задачі 3 або прямим записом checkpoint)
    again = open_session(repo, story_id, plan_fingerprint=fp)
    assert again['continued'] is True and again['groups_left'] == 1

def test_restart_replaces(book_with_two_groups):
    assert open_session(repo, story_id, plan_fingerprint=fp, restart=True)['groups_left'] == 2

def test_other_range_replaces(...)             # інший until_scene_id → нова сесія, continued False
def test_done_session_replaced_on_open(...)    # done=True → нова сесія
def test_changed_plan_409(...)                 # fingerprint старого плану → RevisionConflict(EXTRACT_PLAN_CHANGED)
def test_not_ready_plan_400(...)               # книга без прози → ValueError(NO_PROSE); маршрут дає 400
def test_route_opens_session(client, ...)      # POST …/chat-session → 200, тіло з session_id
```

Для «продовження» порівнюйте відбиток **збереженої** сесії з поточним планом над тим самим діапазоном і `group_words`: план змінився (нова проза) — нова сесія лише якщо переданий `plan_fingerprint` відповідає поточному плану; інакше 409.

- [ ] **Step 2: FAIL** (модуля немає).
- [ ] **Step 3: Реалізація** `open_session` і маршруту; `reading_checkpoint` винести з `_start` like-for-like (тести `tests/generation/test_extract_run*.py` мають лишитися зеленими без змін).
- [ ] **Step 4: PASS** + `tests/generation -k extract` зелені.
- [ ] **Step 5: SPEC + commit.** CHARACTER-EXTRACT: «Сесія чату» (ключ, продовження/заміна, маршрут), S17; commit `feat(extract): сесія пошуку персонажів у чаті`.

### Task 3: Завдання групи, відповідь чату й публікація пропозиції

**Files:**
- Modify: `src/storygen/application/chat_extract.py`, `src/storygen/web/routes_chat_extract.py`
- Modify: `src/storygen/run_models.py` (`RunRequest.external_origin: ExternalOrigin | None = Field(default=None, exclude_if=lambda v: v is None)`)
- Modify: `src/storygen/storage/run_store.py` + `repository.py` (`insert_run_in_transaction(db, run)` — `INSERT INTO runs VALUES(?,?,?,?,?)` після `_active_story`)
- Modify: `src/storygen/generation/extract_run.py::publish` (`cost_usd = usd(checkpoint['cost_nanos']) if 'cost_nanos' in checkpoint else None`)
- Test: `tests/application/test_chat_extract_task.py`, `tests/web/test_chat_extract_routes.py`

**Interfaces:**
- Consumes: `ChatExtractSession`, `load_session`, `save_session` (задача 2); `chat_extractor` (задача 1); `build_extract_context`, `parse_extract`, `apply_group`, `short_ids`, `publish`, `_halve`, `_skip` з наявних модулів.
- Produces:
  - `extract_task(repo, story_id, offset=0, max_chars=20000) -> dict`: незавершена сесія → `{'story_id', 'stage': 'character_extract', 'session_id', 'group': <номер з 1>, 'groups_total', 'scene_ids', 'task_fingerprint', 'instructions', 'material', 'offset', 'next_offset', 'total_chars', 'content_sha256', 'result_format': 'json', 'done': False}`; завершена → `{'done': True, 'run_id'}`; немає сесії → `LookupError(NO_SESSION)` (маршрут 404).
  - `extract_result(repo, story_id, expected_fingerprint, text, external_origin) -> dict`: прийнято → `{'done': False, 'group', 'groups_total', 'groups_left'}` або `{'done': True, 'run_id'}`; помилка розбору → `ChatStageRejected(msg, {'violations': [...]})` (маршрут 422) і `rejected_in_row` +1 (сесія інакше незмінна); застаріло → `RevisionConflict(STALE_TASK)`.
  - `task_fingerprint` = sha256 від `{session_id, кількість уже прийнятих груп, pending[0], source групи, api_request}`.
  - Зміна прози: перед видачею й перед прийняттям — `prose_moved(view, checkpoint) -> bool` (голова прози будь-якої сцени з `pending` ≠ `source[sid]['sha256']`, як `extract_run.unread_prose_changed`) → `RevisionConflict(EXTRACT_PROSE_CHANGED)`; вихід — `open_session(..., restart=True)`.
  - Конкурентність: `extract_result` читає сесію, будує контекст і `publish` поза транзакцією, потім у `write_transaction` перечитує сесію й записує лише якщо `revision` не змінився (інакше `RevisionConflict(STALE_TASK)`); запуск вставляється в ту саму транзакцію.
- Перед видачею завдання: якщо група не вміщується (`build_extract_context` повернув рядок) — `_halve`/`_skip` і зберегти, як `execute`; якщо `state.calls >= calls_bound` — публікація з `exhausted=True`. `state.calls` +1 за кожну прийняту або відхилену відповідь.
- Публікація: у **одній** `write_transaction` — `Run(id=new_id(), story_id, request_id=<uuid>, request=RunRequest(story_id, mode='character_extract', extract_from_scene_id, extract_until_scene_id, group_words, external_origin), state='completed', tasks=[], checkpoint=publish(...))`, `insert_run_in_transaction`, сесія `done=True, run_id`.
- Повторний `chat-result` після завершення з тим самим відбитком останньої групи → `{'done': True, 'run_id'}` (зберігайте `last_fingerprint` у сесії).

- [ ] **Step 1: Тести**

```python
def test_task_describes_first_group(open_two_groups):
    task = extract_task(repo, story_id)
    assert task['group'] == 1 and task['groups_total'] == 2 and task['result_format'] == 'json'
    assert task['instructions'] and task['material']

def test_good_answer_moves_to_next_group(open_two_groups):
    task = extract_task(repo, story_id)
    out = extract_result(repo, story_id, task['task_fingerprint'], valid_answer(task), ORIGIN)
    assert out == {'done': False, 'group': 2, 'groups_total': 2, 'groups_left': 1}

def test_bad_answer_422_counts_rejection(open_two_groups):
    with pytest.raises(ChatStageRejected) as exc:
        extract_result(repo, story_id, fp, '{"nope": 1}', ORIGIN)
    assert exc.value.details['violations']
    assert load_session_of(repo, story_id).rejected_in_row == 1 and groups_left(repo, story_id) == 2

def test_accepted_answer_resets_rejections(...)
def test_same_group_twice_409(...)                 # Review Focus 1
def test_prose_changed_409(...)                    # Review Focus 2: save_manual_prose між task і result; і task після зміни теж 409
def test_concurrent_results_one_wins(...)          # Review Focus 1: два потоки з тим самим відбитком → одна відповідь прийнята, друга 409
def test_last_group_publishes_completed_run(open_one_group):
    out = extract_result(...)
    run = repo.get_run(out['run_id'])
    assert run.state == 'completed' and run.request.mode == 'character_extract'
    assert run.checkpoint['phase'] == 'done' and run.request.external_origin.client == ORIGIN.client
    assert current_proposal(repo, story_id)['run_id'] == run.id
    assert extract_task(repo, story_id) == {'done': True, 'run_id': run.id}

def test_repeat_last_result_returns_done(...)      # загублена відповідь останнього POST
def test_proposal_accepts_like_model(...)          # accept_proposal(dry_run=True) над запуском чату — без помилок
def test_later_model_run_supersedes_chat(...)      # Review Focus 3: новіший запуск character_extract → current_proposal інший
def test_unfit_group_halved_before_task(...)       # chat_extractor з малим max_input_chars
def test_calls_bound_publishes_partial(...)        # calls_bound вичерпано → proposal['partial'] is True
def test_routes_404_422_409(client, ...)           # GET без сесії 404; POST погана відповідь 422; застаріла 409
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Реалізація** (`extract_task`, `extract_result`, маршрути `GET …/character-extract/chat-task`, `POST …/character-extract/chat-result` з тілом як `MemoryEntitiesChatResult` без `after`).
- [ ] **Step 4: PASS** + `tests/characters/test_extract_accept*.py tests/generation -k extract tests/web/test_character_extract_routes.py`.
- [ ] **Step 5: SPEC + commit.** CHARACTER-EXTRACT: «Завдання й відповіді чату», `RunRequest.external_origin`, S18; commit `feat(extract): завдання й відповіді чату складають пропозицію персонажів`.

### Task 4: Пам'ять діапазону в чаті

**Files:**
- Create: `src/storygen/application/chat_memory.py`
- Modify: `src/storygen/web/routes_chat_extract.py` (маршрути пам'яті), `src/storygen/web/routes_versions.py::chat_stage_result` (лічильник відмов для `memory`)
- Test: `tests/application/test_chat_memory.py`

**Interfaces:**
- Produces:
  - `LIMIT_KEY = 'chat_memory:'` + story_id; `ChatMemoryLimit(DomainModel)`: `until_scene_id: str|None, revision: int, rejected_in_row: int = 0`.
  - `set_limit(repo, story_id, until_scene_id: str|None, expected_revision: int|None) -> dict` — сцена в кошику (`RANGE_TRASHED`) або чужа (`RANGE_STRANGER`) → `ValueError` (400); невідповідна ревізія → `RevisionConflict`. Після запису межі заповнює склад сцен, як `POST /scene-cast/infer` (`apply_cast(repo, story_id, propose_cast(view, view_cards(view)), story.revision)`), і повертає `{until_scene_id, revision, cast_changed: [...]}`.
  - `CAST_FIRST = 'Склад сцен ще не заповнено: задайте межу пам\'яті ще раз (set_memory_limit) або заповніть склад в Obscura'`.
  - `memory_task(repo, story_id, offset=0, max_chars=20000) -> dict`: `target, remaining = memory_build_target(view, until_scene_id=limit)`; `total` — кількість активних сцен від першої до межі; `target is None` → `{'story_id', 'stage': 'memory', 'done': True, 'remaining': 0, 'total': total}`; сцена недійсна лише через `propose_cast` ≠ склад → `RevisionConflict(CAST_FIRST)`; інакше `guard_scene_write`-перевірка режиму для `target`, потім `stage_task(repo, target, 'memory', offset, max_chars) | {'story_id', 'done': False, 'remaining': remaining, 'total': total}`.
  - `note_memory_answer(repo, story_id, accepted: bool) -> None` — лише коли запис межі є: прийнята відповідь скидає `rejected_in_row`, `ChatStageRejected` додає 1.
- HTTP: `PUT /api/stories/{id}/chat-memory {until_scene_id: str|null, expected_revision: int|null}`; `GET /api/stories/{id}/chat-memory` → запис або `{'until_scene_id': None, 'revision': 0, 'rejected_in_row': 0}`; `GET /api/stories/{id}/memory/chat-task?offset&max_chars`.

- [ ] **Step 1: Тести**

```python
def test_next_task_is_first_scene_without_memory(book_three_scenes_first_has_memory):
    task = memory_task(repo, story_id)
    assert task['scene_id'] == second_id and task['done'] is False and task['remaining'] == 2

def test_limit_stops_at_until(book_three_scenes):
    set_limit(repo, story_id, second_id, None)
    keep_memory(second_id); keep_memory(first_id)
    assert memory_task(repo, story_id) == {'story_id': story_id, 'stage': 'memory', 'done': True, 'remaining': 0, 'total': 2}

def test_answer_saved_by_scene_route_moves_target(client, ...)  # save via POST /api/scenes/{id}/chat-result/memory → наступний scene_id
def test_target_advances_after_accept(...)     # Review Focus 4: картки прийнято, імена в прозі, склад не застосовано → set_limit заповнює склад; збережена пам'ять → наступна сцена
def test_cast_mismatch_409(...)                # склад змінився після set_limit → CAST_FIRST
def test_scene_without_prose_400(...)          # Review Focus 6
def test_obscura_mode_refused(client, ...)     # Review Focus 7
def test_trashed_limit_rejected(...)           # Review Focus 5
def test_limit_counts_rejections(client, ...)  # 422 з /chat-result/memory двічі → rejected_in_row == 2; прийнята → 0
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Реалізація.** Перевірку режиму маршруту сцени (`web/bridge_marker.guard_scene_write(request, scene_id, stage)`) викличте в маршруті `GET …/memory/chat-task` для знайденої сцени (application повертає `scene_id`, маршрут перевіряє до відповіді). У `chat_stage_result` для `stage == 'memory'` викликайте `note_memory_answer` після результату (успіх і 422); помилка лічильника не змінює відповіді.
- [ ] **Step 4: PASS** + `tests/web/test_chat_stage_routes.py`.
- [ ] **Step 5: SPEC + commit.** Абзац «Пам'ять діапазону в чаті» (там, де SPEC описує етапи чату MCP-BRIDGE S40–S44), S19; commit `feat(memory): наступне завдання пам'яті діапазону для чату`.

### Task 5: MCP — етап `character_extract`, пам'ять без `scene_id`, відкриття сесії

**Files:**
- Modify: `src/storygen/web/routes_characters.py` (поле `executor` перегляду)
- Modify: `src/storygen/mcp/bridge.py` (`STAGES`, `stage_scope`, `get_stage_task`, `save_stage_result`, інструкції сервера, нові інструменти)
- Test: `tests/mcp/test_bridge_chat_extract.py` (за зразком тестів `memory_entities` у `tests/mcp/`)

**Interfaces:**
- Consumes: маршрути задач 2–4.
- Produces:
  - `STAGES = ('brief', 'edit', 'memory', 'memory_entities', 'character_extract')`; `character_extract` — область твору (`story_id`, без `scene_id` і `after`); `memory` — зі `scene_id` як раніше **або** зі `story_id` без `scene_id` (наступне завдання діапазону, `GET …/memory/chat-task`). Збереження відповіді пам'яті завжди зі `scene_id` із завдання.
  - `open_character_search(story_id, from_scene_id=None, until_scene_id=None, group_words=None, restart=False, plan_fingerprint=None, confirm=False)`: без `confirm` — перегляд плану чату (`POST …/character-extract/preview` з `executor='chat'`; групи, пропуски, `plan_fingerprint`, наявна сесія) з проханням показати авторові; з `confirm=True` потрібен `plan_fingerprint`, далі `POST …/chat-session`.
  - `set_memory_limit(story_id, until_scene_id=None, confirm=False)`: без `confirm` — поточна межа й кількість сцен до неї; з `confirm=True` — `PUT …/chat-memory` з ревізією з прочитаного.
- Тексти інструкцій (`_INSTRUCTIONS` у bridge) доповнюються одним реченням: «Пошук персонажів самим чатом: open_character_search (перегляд, згода автора, confirm=true) → get_stage_task(stage=character_extract, story_id) → save_stage_result(stage=character_extract, story_id, task_fingerprint), доки done не стане true; далі пропозиція — як після start_run. Пам'ять до межі: get_stage_task(stage=memory, story_id) → save_stage_result(stage=memory, scene_id із завдання), доки done не стане true.»

- [ ] **Step 1: Тести** — `character_extract` без `story_id` → ToolError; зі `scene_id` → ToolError; `get_stage_task(stage='memory', story_id=…)` іде на `/memory/chat-task`; `save_stage_result(stage='character_extract')` іде на `/character-extract/chat-result`, 422 показує `violations`; `open_character_search` без `confirm` нічого не відкриває, з `confirm` без `plan_fingerprint` — ToolError; `set_memory_limit` пише межу лише з `confirm=True`.
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Реалізація.** Перегляд плану чату: тіло наявного `POST /api/stories/{id}/character-extract/preview` (`web/routes_characters.py:72`) отримує `executor: Literal['model','chat'] = 'model'`, яке передається в `extract_plan`; додайте до відповіді `chat_session` (`{session_id, groups_left, done, run_id}` або `None`) лише для `executor='chat'`.
- [ ] **Step 4: PASS** + `tests/mcp` повністю.
- [ ] **Step 5: SPEC + commit.** MCP-BRIDGE: етап `character_extract`, `memory` зі `story_id`, два інструменти, S59–S60; перевірте переліки інструментів/етапів у `tests/mcp/test_bridge.py` і скіл-бандлах (`skill_bundles.py`, плагін); commit `feat(mcp): пошук персонажів і пам'ять діапазону самим чатом`.

### Task 6: Документація й повна перевірка

**Files:**
- Modify: `SPEC.MD` — лише відомі обмеження: `rejected_in_row` рахує тільки відповіді, що дійшли до Obscura
- Modify: `docs/site/uk/mcp.md`, `docs/site/en/mcp.md` (розділ «Пошук персонажів і пам'ять самим чатом»), потім `python scripts/check_site.py --rehash mcp`

Сценарії, які записують задачі 1–5 (ID сталі):
- CHARACTER-EXTRACT-S16 — План чату без ролі й бюджету → `tests/characters/test_extract_plan_chat.py`
- CHARACTER-EXTRACT-S17 — Сесія чату: продовження, заміна, 409 → `tests/application/test_chat_extract_session.py`
- CHARACTER-EXTRACT-S18 — Відповіді чату складають завершений запуск з пропозицією → `tests/application/test_chat_extract_task.py`
- CHARACTER-EXTRACT-S19 — Пам'ять діапазону для чату й лічильник відмов → `tests/application/test_chat_memory.py`
- MCP-BRIDGE-S59 — Пошук персонажів самим чатом → `tests/mcp/test_bridge_chat_extract.py`
- MCP-BRIDGE-S60 — Пам'ять до межі самим чатом → `tests/mcp/test_bridge_chat_extract.py`

- [ ] **Step 1:** (до задачі 1) перевірте вільні номери (`grep "Scenario: CHARACTER-EXTRACT-S\|Scenario: MCP-BRIDGE-S" SPEC.MD`); зайняті — беріть наступні вільні й виправте цей список.
- [ ] **Step 2:** Відомі обмеження в SPEC, `mcp.md` uk/en, rehash.
- [ ] **Step 3:** `python scripts/check_docs.py` → `OK`.
- [ ] **Step 4:** `C:/Projects/text-generator/.venv/Scripts/python.exe scripts/verify.py` (у фоні) → `state: passed`; `git checkout -- docs/STATUS.md`.
- [ ] **Step 5: Commit** `docs(mcp): пошук персонажів і пам'ять самим чатом` (повідомлення називає оновлені `mcp.md` uk/en).
