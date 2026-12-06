# Дорога Claude: запис дороги й сервер майстра — план реалізації (PR 2 з 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** сервер знає дорогу `claude_chat`, стан майстра веде нею, а `POST /api/onboarding/claude/open` відкриває Claude Desktop із готовим запитом.

**Architecture:** запис дороги стає розрізненим за `kind` об'єднанням `RouteRecord = OpenRouterRoute | ClaudeChatRoute`; `DefaultRoute` лишається назвою моделі OpenRouter, бо наявні тести її конструюють (рефакторинг без зміни тестів). `wizard_state` бере вид дороги із запису майстра чи дороги й на дорозі Claude рахує кроки, `first.executor`, `first.chat` і `first.next` з сесії пошуку (`chat_extract`) і межі пам'яті (`chat_memory`) PR #432. Новий модуль `onboarding/claude_open.py` відкриває сесію чи ставить межу, складає запит із шаблону ресурсів і відкриває посилання `claude://` через систему.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, pytest; Windows `shlwapi.AssocQueryStringW` і `os.startfile`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-05-onboarding-claude-design.md` (§2, §3а, §4, §5, §7 п. 2).

## Global Constraints

- SPEC.MD (ONBOARDING-ROUTE, ONBOARDING-WIZARD) і `docs/verification/traceability.json` змінюються в тому самому коміті, що й код. Кожен новий тест має `@pytest.mark.req(...)` на функції. Перевірка: `PYTHONIOENCODING=utf-8 C:/Projects/text-generator/.venv/Scripts/python.exe scripts/check_docs.py`.
- Тести: `PYTHONUTF8=1 C:/Projects/text-generator/.venv/Scripts/python.exe -m pytest <paths> -q -p no:cacheprovider`. Маршрути тестують через `TestClient(..., base_url='http://127.0.0.1:8765')`.
- Виробничий код поза `storage/` не викликає `.execute`, `repo.db` чи `repo._*` (`tests/storage/test_storage_boundaries.py`).
- `claude_chat` = `{kind, revision, writing_mode: Literal['chat','author']}`; жодних `profile_*`, `bundle_*`, лімітів. Наявні записи `openrouter` читаються без міграції.
- Запит до Claude несе лише назву книги, ідентифікатор твору й дію. Шаблони лежать у ресурсах uk і en. Посилання: `claude://claude.ai/new?q=<запит>`.
- Міст (`X-Obscura-Client: mcp`) не відкриває Claude: `claude/open` з мосту відхиляється так само, як `/api/connect/*` (STORE-MCP-001 S11).
- Користувацька документація: сторінки майстра ця PR не змінює (крок 2, 6, 7 — PR 3). `first-run.md` оновлюється в PR 3. Це треба вказати в описі PR.

## Review Focus

1. **Перехід між дорогами.** Людина пройшла Claude до `mode`, повернулася й вибрала OpenRouter (запис майстра `route_kind='openrouter'`, дорога ще `claude_chat`). Стан має вести на `key`/`bundle`, а не на `manuscript`. Тест — у задачі 2.
2. **Повторне «Відкрити Claude» посеред пошуку.** Другий виклик `extract` без `restart` продовжує ту саму сесію (`continued: true`) і не скидає прийнятих груп. Тест — у задачі 3.
3. **Claude Desktop не встановлено, або ОС не Windows.** Відповідь 409, сесія чи межа вже записані, а тіло несе `query` для «Копіювати». Тест — у задачі 3.
4. **Старий запис дороги без нових полів і запис невідомого виду.** `openrouter` читається як раніше. Невідомий `kind` дає `readable_route` → `None`. Тест — у задачі 1.
6. **Зупинений запуск моделі з часів OpenRouter.** Людина отримала 402 чи збій пошуку на OpenRouter, потім перейшла на Claude з тією самою книгою: майстер не показує `topup`/`resume` (вони перезапустили б платну модель), а веде до `extract`/`build`/`chat`; активний запуск і далі дає `wait`. Тест — у задачі 2.
5. **Дорога Claude з власними ролями твору.** `consent_missing` порожнє, бо на цій дорозі Obscura моделей не викликає. «Застосувати до всіх творів» відповідає 400 з поясненням, а не 500 на `_preset_roles`. Тест — у задачі 1.

---

### Задача 1: вид дороги `claude_chat`

**Files:**
- Modify: `src/storygen/onboarding/route.py` (моделі, `apply_route`, `own_roles`, `_plan`)
- Modify: `src/storygen/onboarding/consent.py` (`_preset`)
- Modify: `src/storygen/web/routes_onboarding.py` (`RouteUpdate`, `put_route`)
- Modify: `src/storygen/web/templates/library.html` (форма нового твору наперед вибирає `chat` за `route_mode == 'chat'`)
- Modify: `src/storygen/web/static/i18n.json` (uk/en нових серверних текстів, як `onboarding.server.*`)
- Modify: `SPEC.MD` (ONBOARDING-ROUTE: технічний опис + S06), `docs/verification/traceability.json`
- Test: `tests/onboarding/test_route_claude.py`

**Interfaces:**
- Produces:
  - `DefaultRoute` — модель OpenRouter без змін (наявні тести конструюють її й читають `model_fields`);
  - `ClaudeChatRoute(kind: Literal['claude_chat'], revision: int >= 0, writing_mode: Literal['chat','author'] = 'chat')`;
  - `RouteRecord = Annotated[DefaultRoute | ClaudeChatRoute, Field(discriminator='kind')]`;
  - `parse_route(raw: dict) -> DefaultRoute | ClaudeChatRoute` (через `TypeAdapter`); `load_route`/`save_route` приймають і повертають `RouteRecord`;
  - `CLAUDE_NO_APPLY_ALL = 'На дорозі Claude моделі Obscura не застосовуються до творів'`.
- `RouteUpdate` отримує `kind: Literal['openrouter','claude_chat'] = 'openrouter'`, `bundle_id: … | None = None` і `writing_mode: Literal['author','obscura','chat']`. Невідповідність виду (`claude_chat` з `obscura`, `openrouter` без `bundle_id` чи з `chat`) дає 422 через валідатор моделі.

- [ ] **Step 1: Написати тести, що падають**

```python
@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_saved_without_preset(client):   # PUT kind=claude_chat, writing_mode=author, expected_revision=None
    # → 200, тіло == {'kind': 'claude_chat', 'revision': 1, 'writing_mode': 'author'}; materialize не викликано
    # (monkeypatch routes_onboarding.materialize, щоб підняти AssertionError)

@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_overwrites_openrouter_with_revision(client):   # with_route → PUT claude_chat із revision 1 → 200, revision 2;
    # повтор із revision 1 → 409; GET /api/onboarding/route → kind claude_chat

@pytest.mark.req('ONBOARDING-ROUTE')
@pytest.mark.parametrize('body', [{'kind': 'claude_chat', 'writing_mode': 'obscura'},
                                  {'kind': 'openrouter', 'writing_mode': 'author'},
                                  {'kind': 'openrouter', 'bundle_id': 'cheap', 'writing_mode': 'chat'}])
def test_route_body_must_match_kind(client, body):   # → 422, запису немає

@pytest.mark.req('ONBOARDING-ROUTE')
def test_new_story_on_claude_route_gets_mode_only(client):   # дорога claude_chat(author); POST /api/stories без writing_mode
    # → writing_mode 'author', read_role_settings == {}, бюджету 'story:<id>' немає, failure_get → None,
    # GET route-status → {'failed': None}; GET / (майстер закрито) → option chat selected

@pytest.mark.req('ONBOARDING-ROUTE')
def test_old_failure_marker_hidden_on_claude_route(client):   # маркер збою від openrouter, потім дорога claude_chat
    # → route_failure None, route-status {'failed': None}

@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_has_no_consent_and_no_apply_all(client):   # твір із власною роллю memory (openrouter) і рейтингом 1/0/0
    # consent_missing == [], consent_models(..., ['memory']) == [], own_roles → True;
    # POST /api/onboarding/route/apply-all/preview → 400 з CLAUDE_NO_APPLY_ALL

@pytest.mark.req('ONBOARDING-ROUTE')
def test_old_and_unknown_route_records(tmp_path):   # сирий запис openrouter, як його писала частина 1 → load_route → OpenRouterRoute;
    # запис {'kind': 'mystery', 'revision': 1} → readable_route None, створення твору не падає
```

Допоміжні `client` і `with_route` взяти з `tests/onboarding/test_route_apply.py`.

- [ ] **Step 2: Запустити, побачити падіння.** Run: `pytest tests/onboarding/test_route_claude.py`. Expected: FAIL, бо 422 на `kind`/`bundle_id`.

- [ ] **Step 3: Реалізувати.**
  - `route.py`: моделі й `parse_route`, а `load_route` — через нього.
  - `apply_route`: дорога `ClaudeChatRoute` → `return None` до будь-якого запису (режим уже дає `creation_mode`).
  - `route_failure`: на дорозі Claude → `None` (рядка «застосувати ще раз» там немає, тож старий маркер його не показує).
  - `own_roles`: дорога Claude → `bool(roles)`.
  - `_plan`: дорога Claude → `ValueError(CLAUDE_NO_APPLY_ALL)`.
  - `consent._preset`: дорога Claude → `None`.
  - `consent_missing` / `consent_models`: на дорозі Claude → `[]`, навіть із власними ролями твору (§2: на дорозі Claude Obscura моделей не викликає). Перевірку ставимо першим рядком, за `isinstance(readable_route(repo), ClaudeChatRoute)`.
  - `put_route`: гілка `claude_chat` зберігає `ClaudeChatRoute(kind, revision=0, writing_mode)` після тієї самої перевірки ревізії, без `materialize`.
  - `DefaultRoute.model_validate` у `put_route` лишається для гілки OpenRouter.

- [ ] **Step 4: Прогнати.** Run: `pytest tests/onboarding/`. Expected: PASS (нові й наявні).

- [ ] **Step 5: SPEC і traceability.**
  - Технічний опис ONBOARDING-ROUTE: дописати вид `claude_chat`, застосування без ролей, бюджету й маркера, відмову «застосувати до всіх» і порожню згоду.
  - Новий Scenario `ONBOARDING-ROUTE-S06 — Дорога Claude без моделей Obscura` (GIVEN/WHEN/THEN про запис, новий твір, згоду й відмову apply-all).
  - Запис у traceability з тестами файла.
  - Запустити `check_docs.py`.

- [ ] **Step 6: Коміт** `feat(onboarding): дорога claude_chat без пресета й бюджету`.

### Задача 2: стан майстра на дорозі Claude

**Files:**
- Modify: `src/storygen/onboarding/wizard.py`
- Modify: `src/storygen/web/routes_onboarding.py` (`StateUpdate`)
- Modify: `SPEC.MD` (ONBOARDING-WIZARD: технічний опис стану + S14), traceability
- Test: `tests/onboarding/test_wizard_claude.py`

**Interfaces:**
- Consumes:
  - `ClaudeChatRoute` (задача 1);
  - `chat_extract.read_session(repo, story_id) -> ChatExtractSession | None` (поля `from_scene_id`, `until_scene_id`, `groups_done`, `checkpoint['pending']`, `done`, `rejected_in_row`);
  - `chat_memory.load_limit(repo, story_id) -> ChatMemoryLimit` (`until_scene_id`, `revision`, `rejected_in_row`).
- Produces:
  - `STEPS` отримує `'claude'` (після `'way'`); `NEXT` отримує `'chat'`;
  - `WizardRecord.step` і `StateUpdate.step` приймають `'claude'`;
  - `route_kind`: `Literal['openrouter','claude_chat'] | None`;
  - `wizard_state(repo)['kind'] -> 'openrouter' | 'claude_chat' | None`;
  - `first['executor'] -> 'model' | 'chat'`;
  - `first['chat'] -> {'extract': {'done': int, 'total': int} | None, 'memory': {'done': int, 'total': int}, 'rejected': int} | None` (None на OpenRouter);
  - `rest['chat']` — та сама форма над рештою книги (для кроку 7 у PR 3);
  - `next_action(facts)` приймає `facts['chat']: {'extract_open': bool, 'memory_open': bool} | None`.

Правила (рішення будівника в межах §4):
- **Вид дороги:** `record.route_kind`, якщо він заданий, інакше `route.kind`, інакше `None`.
- **Кроки:**
  - `way` — коли дороги немає, а `record.step in (None, 'way')`.
  - Вид `claude_chat`:
    - дороги немає або дорога іншого виду → `claude`;
    - далі — як зараз: `manuscript`, `result`, `first`;
    - ключ не перевіряється.
  - Вид `openrouter`:
    - як зараз, але дорога іншого виду дає `bundle` (після перевірки ключа).
- **`extract_open`:** сесія є, `not done`, а її `(from_scene_id, until_scene_id)` збігається з діапазоном перших розділів `(chosen[0], chosen[-1])`.
- **`memory_open`:** `limit.revision > 0` і `limit.until_scene_id in (chosen[-1], None)`.
- **`first.chat.extract`:** `{done: groups_done, total: groups_done + len(pending)}` для сесії перших розділів, інакше `None`.
- **`first.chat.memory`:** `{done: total - remaining, total: len(chosen)}`, де `remaining = memory_build_target(view, until_scene_id=chosen[-1])[1]`.
- **`rejected`:** `max` двох `rejected_in_row`.
- **Згода:** на дорозі Claude `consent_missing` і `consent_models` порожні (див. задачу 1).
- **Запуски моделей на дорозі Claude:** факти `extract`/`memory` із зупиненим (STOPPED) запуском відкидаються до `next_action` (як скасований); активний лишається й дає `wait`.
- **`next_action`:** порядок OpenRouter зберігається. На дорозі Claude змінюються дві гілки:
  - там, де було б `extract` (карток 0, пошук не завершено), — `chat`, якщо `extract_open`;
  - там, де було б `build`, — `chat`, якщо `memory_open`.

- [ ] **Step 1: Написати тести, що падають**

```python
@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_steps_skip_key(client):   # без ключа OpenRouter (monkeypatch key_source → None)
    # PUT state route_kind=claude_chat, step=claude → step 'claude'; PUT route claude_chat → step 'manuscript';
    # imported_book → step 'first', first['executor'] == 'chat', first['consent_missing'] == []

@pytest.mark.req('ONBOARDING-WIZARD')
def test_switching_back_to_openrouter(client):   # дорога claude_chat збережена; PUT state route_kind=openrouter, step=key
    # без ключа → 'key'; з ключем → 'bundle' (Review Focus 1)

@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_first_progress_and_next(client):   # дорога claude_chat, книга з 3 сцен (chapters)
    # next 'extract', chat.extract None; open_session над (chosen[0], chosen[-1]) → next 'chat',
    # chat.extract == {'done': 0, 'total': N}; proposal_run + accept → 'build' (або 'ages');
    # set_limit(chosen[-1]) → 'chat', chat.memory.done 0; current_memory першої сцени → chat.memory.done 1;
    # пам'ять усіх → step 'result', next 'done'

@pytest.mark.req('ONBOARDING-WIZARD')
def test_stopped_model_run_ignored_on_claude_route(client):   # stopped_run(rebuild_memory, quota) і stopped_run(character_extract)
    # з test_wizard_state, дорога claude_chat → next 'extract' (не 'topup'/'resume'); активний запуск → 'wait' (Review Focus 6)

@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_rejections_counted(client):   # note_memory_answer(accepted=False) ×3 після set_limit → first.chat.rejected == 3

@pytest.mark.req('ONBOARDING-WIZARD')
def test_openrouter_state_unchanged(client):   # дорога openrouter: first['executor'] == 'model', first['chat'] is None, state['kind'] == 'openrouter'
```

- [ ] **Step 2: Запустити, побачити падіння.** Run: `pytest tests/onboarding/test_wizard_claude.py`. Expected: FAIL (`'claude'` не приймається, ключа `executor` немає).

- [ ] **Step 3: Реалізувати** в `wizard.py`: `_route_kind`, `_chat_progress(repo, view, story, scene_ids)`, гілки `_first` і `wizard_state`, `next_action`. Сесію читати через `chat_extract.read_session`, межу — через `chat_memory.load_limit`.

- [ ] **Step 4: Прогнати.** Run: `pytest tests/onboarding/ tests/application/test_chat_extract_session.py tests/application/test_chat_memory.py`. Expected: PASS. Наявний `test_next_order` проходить без змін: там `facts['chat']` відсутній, і `next_action` бере його через `facts.get('chat')`.

- [ ] **Step 5: SPEC і traceability.**
  - Технічний опис стану (S04): `claude`, `kind`, `executor`, `chat`, `next='chat'`.
  - Новий Scenario `ONBOARDING-WIZARD-S14 — Дорога Claude: кроки й поступ із фактів`.
  - Traceability; запустити `check_docs.py`.

- [ ] **Step 6: Коміт** `feat(onboarding): стан майстра на дорозі Claude`.

### Задача 3: відкриття Claude

**Files:**
- Create: `src/storygen/onboarding/claude_open.py`
- Create: `src/storygen/onboarding/resources/claude_queries.json`
- Modify: `src/storygen/web/routes_onboarding.py` (маршрут), `src/storygen/web/app.py` (відмова мосту)
- Modify: `SPEC.MD` (ONBOARDING-WIZARD: технічний опис + S15), traceability
- Test: `tests/onboarding/test_claude_open.py`

**Interfaces:**
- Consumes:
  - `chat_extract.open_session(repo, story_id, *, from_scene_id, until_scene_id, group_words=None, plan_fingerprint, restart) -> dict`;
  - `extract_plan(repo, story_id, words, view, range, executor='chat') -> dict` (`ready`, `reason`, `plan_fingerprint`);
  - `chat_memory.set_limit(repo, story_id, until, expected_revision) -> dict`, `load_limit`;
  - `first_scenes(view) -> list[str]`.
- Produces:
  - `prepare(repo, story_id, action, restart=False) -> dict`. Повертає `{'session': …}` для `extract`/`rest_extract` або `{'limit': …}` для `memory`/`rest_memory`.
  - `query(story, action, locale) -> str` — запит із шаблону.
  - `link(text) -> str` — `'claude://claude.ai/new?q=' + urllib.parse.quote(text, safe='')`.
  - `claude_registered(assoc=None, platform=sys.platform) -> bool` — Windows: `AssocQueryStringW(ASSOCF_IS_PROTOCOL=0x1000, ASSOCSTR_FRIENDLYAPPNAME=4, 'claude', …) == 0` (проба 06.12.2026: Store-збірка Claude дає `0` і «Claude», невідома схема — `0x80070483`); `assoc` — підмінна функція для тестів, як у `claude_connect`; інша ОС: False.
  - `TITLE_LIMIT = 120` — назва в запиті обрізається до 120 символів з «…»; посилання з uk-шаблоном і кириличною назвою має бути ≤ 2 000 символів (`ShellExecute` ненадійний для довших URL протоколу).
  - `open_link(url) -> None` — `os.startfile(url)`.
  - Тексти: `NO_REST = 'Після перших розділів у книзі немає сцен'`, `CLAUDE_MISSING = 'Claude Desktop не знайдено: встановіть його з claude.ai/download або скопіюйте запит'`, `CLAUDE_OPEN_OWNER_ONLY = 'Відкрити Claude може лише автор в Obscura'`.
  - `POST /api/onboarding/claude/open {action, story_id, restart=False}`. Відповідь 200: `{opened: true, query, url, session | limit}`. Без Claude: 409 `{detail: CLAUDE_MISSING, reason: 'claude_missing', query, url, session | limit}` — `reason` відрізняє його від інших 409 (`LIMIT_CHANGED`, `EXTRACT_PLAN_CHANGED`, ревізія складу), які запиту не несуть.
- **Дії:**
  - `extract` — діапазон `(chosen[0], chosen[-1])`.
  - `rest_extract` — діапазон `(rest[0], last_active)`; решти немає → 400 `NO_REST`.
  - Обидві: план чату (не готовий → 400 з його причиною), потім `open_session(plan_fingerprint=plan['plan_fingerprint'])`.
  - `memory` — `set_limit(until=chosen[-1], expected_revision=load_limit().revision)`.
  - `rest_memory` — `set_limit(until=None, …)`.
- **Шаблони:** `claude_queries.json` = `{uk: {character_extract, memory}, en: {…}}`, підстановки `{title}` і `{story_id}`. Дії `rest_*` беруть шаблон свого етапу. Текст вказує інструменти (`get_stage_task` / `save_stage_result`, етап, `story_id`) і просить працювати, доки завдання не дасть `done`. Він прямо забороняє приймати пропозицію персонажів (`accept_character_proposal`) і змінювати межу пам'яті, а після `done` просить повернути людину в Obscura (підхід A: перегляд і вік — екрани майстра). Мова — `request_locale(request)`.
- **Лічильник відмов:** `set_limit` із тією самою межею зберігає `rejected_in_row` (повторне «Відкрити Claude» не обнуляє його, як і сесія пошуку); інша межа — нуль. Тест у `tests/application/test_chat_memory.py`.

- [ ] **Step 1: Написати тести, що падають**

```python
@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_extract_opens_or_continues(client, monkeypatch):   # opened = [] ; monkeypatch claude_open.claude_registered → True,
    # claude_open.open_link → opened.append; POST extract → 200, session['continued'] False, opened == [url],
    # url.startswith('claude://claude.ai/new?q='), unquote(url) містить назву книги й story_id; повтор → continued True
    # (Review Focus 2); restart=True → continued False

@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_memory_sets_limit_and_cast(client, monkeypatch):   # with_cards('Марко'); POST memory → limit.until_scene_id == chosen[-1],
    # склад першої сцени заповнено; POST rest_memory → until None, revision +1

@pytest.mark.req('CHARACTER-EXTRACT')
def test_same_limit_keeps_rejections(tmp_path):   # у test_chat_memory.py: set_limit(X), note ×2, set_limit(X) → 2; set_limit(None) → 0

@pytest.mark.req('ONBOARDING-WIZARD')
def test_query_template_contract(client):   # обидві мови, обидва етапи: є get_stage_task, save_stage_result, story_id,
    # accept_character_proposal названо як заборонене; назва 300 кириличних символів → len(link(query)) <= 2000

@pytest.mark.req('ONBOARDING-WIZARD')
def test_open_rest_extract_ranges(client, monkeypatch):   # книга з решти → session з from == rest[0];
    # книга, де перші розділи — уся книга → 400 NO_REST

@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_missing_is_409_with_query(client, monkeypatch):   # claude_registered → False → 409, detail CLAUDE_MISSING,
    # тіло має reason 'claude_missing', query й url, сесію вже відкрито (read_session не None), open_link не викликано (Review Focus 3)

@pytest.mark.req('ONBOARDING-WIZARD')
def test_query_language_and_bridge_refusal(client, monkeypatch):   # cookie obscura_locale=en → англійський шаблон;
    # з BRIDGE_HEADER mcp → 403 CLAUDE_OPEN_OWNER_ONLY, нічого не записано; невідома дія → 422; невідомий твір → 404

@pytest.mark.req('ONBOARDING-WIZARD')
def test_claude_registered_reads_the_protocol(monkeypatch):   # sys.platform != 'win32' → False;
    # на win32 з підміненим AssocQueryStringW, що повертає 0x80070483 → False, 0 → True
```

- [ ] **Step 2: Запустити, побачити падіння.** Run: `pytest tests/onboarding/test_claude_open.py`. Expected: FAIL (404 маршруту, немає модуля).

- [ ] **Step 3: Реалізувати.**
  - Модуль, ресурс і маршрут.
  - `app.py`: міст із шляхом, що починається з `/api/onboarding/claude/`, → `BridgeForbidden(CLAUDE_OPEN_OWNER_ONLY)`, поруч із гілкою `/api/connect/`.
  - Порядок у маршруті: `prepare` → `query`/`link` → `claude_registered()`: False дає 409 із тілом, True — `open_link`. `OSError` з `open_link` теж дає 409.
  - Живий доказ форми посилання (у цій PR, бо форма посилання входить у неї): один `open_link(link(query(...)))` на цій машині з нейтральною книгою — Claude Desktop відкриває нову розмову з вписаним, не надісланим запитом; результат записати в журнал і опис PR.

- [ ] **Step 4: Прогнати.** Run: `pytest tests/onboarding/ tests/mcp/test_bridge_chat_extract.py`. Expected: PASS.

- [ ] **Step 5: SPEC і traceability.**
  - Технічний опис «Відкриття Claude».
  - Новий Scenario `ONBOARDING-WIZARD-S15 — Відкрити Claude з готовим запитом`.
  - Traceability; запустити `check_docs.py`.
  - Живий прогін із Claude Desktop — ручна процедура, яка додається в PR 3 разом зі сторінкою.

- [ ] **Step 6: Коміт** `feat(onboarding): відкриття Claude Desktop із запитом майстра`.

### Після задач

- [ ] `scripts/verify.py` у фоні; результат (коміт, passed/failed/errors/skipped) — в опис PR; `docs/STATUS.md` не комітити.
- [ ] Фінальне рев'ю гілки (свіжий рецензент), cross-review `detent --author claude`, PR на `main` із наслідками для документації: «сторінки майстра й `first-run.md` — у PR 3».
