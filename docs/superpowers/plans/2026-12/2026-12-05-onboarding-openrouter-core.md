# Перший запуск, частина 1 — ядро (сервер): план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Серверні механізми, на яких стоїть майстер першого запуску: діапазон сцен у побудові пам'яті й пошуку персонажів, вбудовані комплекти OpenRouter із запасними моделями, типова дорога, яку отримує кожен новий твір, і безкоштовна перевірка ключа.

**Architecture:** Новий пакет `storygen/onboarding/` (комплекти, дорога, ключ) поверх наявних пресетів ролей, бюджету, тарифів і сховища ключів. Дорога — запис `app_settings['default_route']`, що застосовується **після** коміту створення твору. Діапазон — необов'язкові поля `RunRequest`, які звужують цілі наявних запусків.

**Tech Stack:** Python 3.12, FastAPI, pydantic, SQLite (`app_settings`), httpx; тести pytest.

**Spec:** [docs/superpowers/specs/2026-12/2026-12-05-onboarding-openrouter-design.md](../../specs/2026-12/2026-12-05-onboarding-openrouter-design.md) (затверджено 2026-12-05). Цей план — ядро (PR 1). Майстер `/welcome`, стан `onboarding`, форма бібліотеки й документація сайту — окремий план обв'язки після рев'ю ядра.

## Global Constraints

- Тести й `scripts/verify.py` запускати інтерпретатором `C:\Projects\text-generator\.venv\Scripts\python.exe` з теки worktree; `PYTHONIOENCODING=utf-8` для `scripts/check_docs.py`.
- Кожна архітектурна зміна — у SPEC.MD того самого коміту; кожен новий Scenario має сталий ID і запис у `docs/verification/traceability.json`; перевірка — `python scripts/check_docs.py`.
- Тексти помилок і інтерфейсу — українською (сервер), рядки інтерфейсу uk/en — у плані обв'язки.
- Типовий ліміт бюджету: `budget_limit_usd = "5"`, `run_limit_usd = "1"` (рішення власника 2026-12-05).
- Межі «перших розділів»: 8 000 слів, щонайменше 1 сцена, щонайбільше 10 (функцію вибору дає задача 1, використовує обв'язка).
- Назва ключа — лише `OPENROUTER_API_KEY`; сам ключ ніколи не повертається в відповіді й не пишеться в `app_settings`.
- Комплект: 4 основні ролі, `text: None` у промптах, Ревізор похідний (`ProfileDocument.schema_version = 1`).
- Шляхи створення, що **отримують** дорогу: `POST /api/stories`, `apply_import`, `series.create_book`, `series.create_bible`. **Не отримують:** `workspace_bench`, відновлення з резервної копії.
- Режим твору: `StoryCreate.writing_mode` необов'язковий; явний має перевагу, `None` → режим дороги, без дороги → `chat`.
- Нових залежностей немає.

## Review Focus

1. **Пресет дороги видалено або пошкоджено** → твір усе одно створюється, `route_failed:<story>` записано, `GET /api/stories/{id}/route-status` повертає причину (тест у задачі 5).
2. **Ключ заданий у `.env`** → `POST /api/onboarding/openrouter/key` з `value` відмовляє 409 «Ключ задано у файлі .env…», без `value` перевіряє ключ середовища (тест у задачі 7).
3. **Хибний діапазон**: `until` раніше за `from`, сцена з іншого твору, неактивна сцена → 422/400 з поясненням, без постановки в чергу (тести в задачах 1 і 2).
4. **Дві вкладки зберігають дорогу одночасно** → друга отримує 409 за ревізією (тест у задачі 4).
5. **Після підстановки запасних Белетрист = Редактор** → матеріалізація бере наступного кандидата Редактора, а без нього комплект недоступний із причиною (тест у задачі 4).

---

### Task 1: Діапазон побудови пам'яті

**Files:**
- Modify: `src/storygen/run_models.py` (поле й валідатор), `src/storygen/generation/readiness.py:116`, `src/storygen/generation/worker.py:117`, `src/storygen/generation/memory_build.py` (`memory_build_target`, `plan_fingerprint`), маршрут `GET /api/stories/{id}/memory-build` (знайти `memory_build_target` у `src/storygen/web/`), `src/storygen/mcp/bridge.py` (`start_run`)
- Create: `src/storygen/onboarding/__init__.py`, `src/storygen/onboarding/first_scenes.py`
- Test: `tests/generation/test_memory_build_range.py`, `tests/onboarding/test_first_scenes.py`, `tests/mcp/test_bridge_memory_range.py`
- SPEC: абзаци «Побудова пам'яті» в `MANUSCRIPT-IMPORT` (SPEC.MD ~2843–2853), `MCP-BRIDGE` (`start_run`); нові Scenario `MANUSCRIPT-IMPORT-S..`

**Interfaces:**
- Produces: `RunRequest.memory_until_scene_id: str | None` (лише `mode='rebuild_memory'`, `exclude_if None`); `memory_build_target(view, proposal=None, until_scene_id: str | None = None) -> tuple[str | None, int]`; `GET /api/stories/{id}/memory-build?until=<scene_id>`; `first_scenes(view) -> list[str]` (ID сцен перших розділів).

- [ ] **Step 1: Написати падаючі тести** у `tests/generation/test_memory_build_range.py`:
  - `test_range_limits_targets`: книга з 5 завершеними сценами без пам'яті; readiness `rebuild_memory` від сцени 1 з `memory_until_scene_id` = сцена 3 → `tasks` лише для сцен 1–3; без поля — 1–5.
  - `test_range_in_plan_fingerprint`: відбитки плану з `until` = 3 і `until` = 4 різні; без поля відбиток дорівнює теперішньому (той самий, що до зміни).
  - `test_range_refuses_until_before_start`: `until` позиційно раніше за `scene_id` → `ValueError` «Кінець діапазону стоїть раніше за його початок»; сцена іншого твору → «Сцена діапазону не належить цьому твору».
  - `test_range_field_only_for_rebuild`: `RunRequest(mode='stage', stage='memory', memory_until_scene_id=…)` → `ValidationError` «Кінець діапазону дозволений лише для побудови пам’яті».
  - `test_memory_build_endpoint_until`: `GET …/memory-build?until=<сцена 3>` → `{scene_id: сцена 1, count: 3, buildable: true}`.
  - `test_resume_keeps_range`: запуск із діапазоном 1–3 на паузі після сцени 1 → продовження будує лише 2–3.
- [ ] **Step 2:** `C:\Projects\text-generator\.venv\Scripts\python.exe -m pytest tests/generation/test_memory_build_range.py -q` → FAIL.
- [ ] **Step 3: Реалізувати.** Поле й валідатор у `RunRequest` поряд із `memory_plan_fingerprint`; у `readiness.py:116` і `worker.py:117` цілі `rebuild_memory` обрізати `s.position <= until.position`; `memory_build_target` рахує `count` до `until`; `until` входить у payload `plan_fingerprint` лише коли задане (так старі відбитки не змінюються).
- [ ] **Step 4: Тест і реалізація `first_scenes`** у `tests/onboarding/test_first_scenes.py`: сцени по 3 000 слів → перші 3 (сума ≥ 8 000); одна сцена 20 000 слів → `[перша]`; 30 сцен по 100 слів → перші 10; лише активні сцени в порядку читання. Сталі `FIRST_WORDS = 8000`, `FIRST_MIN = 1`, `FIRST_MAX = 10` в `onboarding/first_scenes.py`.
- [ ] **Step 5: MCP.** `start_run(action='rebuild_memory', scene_id, until_scene_id?)` передає `memory_until_scene_id`; тест `tests/mcp/test_bridge_memory_range.py::test_start_run_passes_until` (фальшивий HTTP-клієнт моста бачить поле в тілі `POST /api/runs`).
- [ ] **Step 6: SPEC + traceability.** Оновити абзац «Побудова пам'яті» (поле, обрізання цілей, відбиток, `until` у `GET memory-build`, продовження) і `MCP-BRIDGE`; нові Scenario з ID і тестами кроків 1, 4, 5 у `traceability.json`.
- [ ] **Step 7:** `python -m pytest tests/generation tests/onboarding tests/mcp -q` і `PYTHONIOENCODING=utf-8 python scripts/check_docs.py` → PASS.
- [ ] **Step 8: Commit** `feat(memory): діапазон побудови пам'яті (memory_until_scene_id)`.

### Task 2: Діапазон пошуку персонажів

**Files:**
- Modify: `src/storygen/run_models.py`, `src/storygen/characters/extract_plan.py` (`extract_plan`, `readiness`), `src/storygen/generation/extract_run.py` (контрольна точка), маршрут `POST /api/stories/{id}/character-extract/preview` (у `src/storygen/web/`), `src/storygen/mcp/bridge.py`
- Test: `tests/characters/test_extract_range.py`, `tests/mcp/test_bridge_extract_range.py`
- SPEC: `CHARACTER-EXTRACT` (абзаци «Перегляд і групи», «Відбиток плану», «Запуск»), `MCP-BRIDGE`

**Interfaces:**
- Consumes: —
- Produces: `RunRequest.extract_from_scene_id`, `RunRequest.extract_until_scene_id: str | None` (лише `mode='character_extract'`, обидва або жодне, `exclude_if None`); `extract_plan(repo, story_id, group_words=DEFAULT_GROUP_WORDS, view=None, scene_range: tuple[str, str] | None = None) -> dict`; тіло preview `{group_words, from_scene_id?, until_scene_id?}`.

- [ ] **Step 1: Написати падаючі тести** у `tests/characters/test_extract_range.py`:
  - `test_range_groups_only_range_scenes`: 6 сцен; діапазон 2–4 → групи містять лише ID сцен 2–4, `scenes_count == 3`.
  - `test_range_in_fingerprint`: відбиток із діапазоном ≠ без нього; без діапазону дорівнює теперішньому.
  - `test_range_requires_both_ends`: лише `extract_from_scene_id` → `ValidationError` «Задайте обидві межі діапазону пошуку».
  - `test_range_order_and_story`: `until` раніше за `from` або сцена іншого твору → `ValueError` з тими самими текстами, що в задачі 1.
  - `test_resume_keeps_range`: контрольна точка з діапазоном після першої групи → продовження читає лише решту груп діапазону.
  - `test_second_pass_sees_accepted_cards`: після прийняття пропозиції діапазону 1–2 план для 3–6 має `cards_count > 0` (картки входять у контекст).
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати.** Відбір сцен у `extract_plan` до групування; діапазон у payload відбитка лише коли заданий; `readiness` передає `scene_range` з `RunRequest`; контрольна точка запуску зберігає діапазон.
- [ ] **Step 4: MCP.** `start_run(action='character_extract', from_scene_id?, until_scene_id?)`; тест `test_start_run_passes_range`.
- [ ] **Step 5: SPEC + traceability**, нові Scenario `CHARACTER-EXTRACT-S..`.
- [ ] **Step 6:** `python -m pytest tests/characters tests/mcp -q`, `check_docs.py` → PASS.
- [ ] **Step 7: Commit** `feat(characters): діапазон пошуку персонажів`.

### Task 3: Файл вбудованих комплектів і правила складу

**Files:**
- Create: `src/storygen/onboarding/resources/openrouter_bundles.json`, `src/storygen/onboarding/bundles.py`, `scripts/sync_setup_models_bundles.py`
- Modify: `pyproject.toml` (`[tool.setuptools.package-data]`: `"storygen.onboarding" = ["resources/*.json"]`), `integrations/claude/obscura/skills/setup-models/references/recipes.md` (згенерована секція між маркерами `<!-- bundles:begin -->` / `<!-- bundles:end -->`)
- Test: `tests/onboarding/test_bundles_file.py`
- SPEC: нова `### Requirement: ONBOARDING-BUNDLES` (файл, правила складу, синхронізація зі скілом)

**Interfaces:**
- Produces:
  ```python
  class Candidate(DomainModel):  # onboarding/bundles.py
      model: str
      reasoning: str | None = None
      max_output_tokens: int
      context_tokens: int
  class Bundle(DomainModel):
      id: Literal['cheap','balanced','best']
      name: dict[Literal['uk','en'], str]
      description: dict[Literal['uk','en'], str]
      roles: dict[Literal['planner','writer','editor','memory'], list[Candidate]]
  class BundleFile(DomainModel):
      data_version: int
      checked: date
      bundles: list[Bundle]
  def load_bundles() -> BundleFile
  ```

- [ ] **Step 1: Написати падаючі тести** у `tests/onboarding/test_bundles_file.py`:
  - `test_file_loads`: `load_bundles()` повертає рівно три комплекти з ID `cheap`, `balanced`, `best`.
  - `test_every_role_has_two_candidates`.
  - `test_output_below_context`: для кожного кандидата `max_output_tokens < context_tokens`.
  - `test_memory_output_fits_extract`: кожен кандидат `memory` має `max_output_tokens >= 24000` (`EXTRACT_MIN_OUTPUT_TOKENS`).
  - `test_writer_editor_differ`: для кожного комплекту жодна пара (кандидат writer, кандидат editor) не має однакової `model`.
  - `test_no_glm_editor`: `z-ai/glm-5.3-flash` не серед кандидатів `editor`.
  - `test_skill_table_in_sync`: вивід `scripts/sync_setup_models_bundles.py --check` — код 0 (секція `recipes.md` збігається з файлом).
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Створити файл комплектів.** Перші кандидати — таблиця розд. 3 спеки (П6); запасні — по одному на роль із живого каталогу (`curl -s https://openrouter.ai/api/v1/models`), що проходять правила; `max_output_tokens`/`context_tokens` — з каталогу, обрізані правилами. Запасний Редактор тієї ж якості — `qwen/qwen3.8-flash` (`reasoning: "none"`). `data_version: 1`, `checked: 2026-12-05` або дата живого запиту.
- [ ] **Step 4: `load_bundles()`** читає файл через `importlib.resources` (працює і з `--collect-data storygen` у Store-збірці).
- [ ] **Step 5: Скрипт синхронізації** `scripts/sync_setup_models_bundles.py [--check]`: генерує таблицю Markdown «Комплект | Драматург | Белетрист | Редактор | Пам'ять» (перші кандидати, дата `checked`) між маркерами; `--check` лише порівнює й повертає 1 на розбіжність. Запустити без `--check`, закомітити оновлений `recipes.md`.
- [ ] **Step 6: SPEC + traceability** (`ONBOARDING-BUNDLES-S01…`).
- [ ] **Step 7:** `python -m pytest tests/onboarding -q`, `check_docs.py` → PASS.
- [ ] **Step 8: Commit** `feat(onboarding): вбудовані комплекти OpenRouter і правила складу`.

### Task 4: Матеріалізація комплекту і запис дороги

**Files:**
- Modify: `src/storygen/onboarding/bundles.py`
- Create: `src/storygen/onboarding/route.py`, `src/storygen/web/routes_onboarding.py` (підключити в `web/app.py` поряд з іншими роутерами)
- Test: `tests/onboarding/test_materialize.py`, `tests/onboarding/test_route_record.py`
- SPEC: нова `### Requirement: ONBOARDING-ROUTE` (запис дороги; застосування додасть задача 5), доповнення `ONBOARDING-BUNDLES` (матеріалізація), `ROLE-PROFILES` (вбудовані пресети — звичайні збережені)

**Interfaces:**
- Consumes: `load_bundles()`, `Bundle`, `Candidate` (задача 3); `discover_models(settings, http_client, repo=)` (`providers/discovery.py:8`); `billing.pricing.refresh(repo, settings, client)`; `storage/role_profile_store` (збереження версії пресета); `ProfileDocument` (`role_profiles.py`).
- Produces:
  ```python
  class BundleOption(DomainModel):      # bundles.py
      id: str; available: bool; reason: str | None
      models: dict[str, str]             # роль → вибрана модель
      price_10k_words_usd: str | None    # орієнтовна ціна за тарифами
  def bundle_options(repo, client) -> list[BundleOption]
  def materialize(repo, bundle_id: str, client) -> tuple[str, int]   # (profile_id, version)

  class DefaultRoute(DomainModel):       # route.py
      kind: Literal['openrouter']
      revision: int
      profile_id: str; profile_version: int
      budget_limit_usd: str = '5'; run_limit_usd: str = '1'
      writing_mode: Literal['author','obscura'] = 'obscura'
      bundle_id: str; bundle_data_version: int
  def load_route(repo) -> DefaultRoute | None
  def save_route(repo, route: DefaultRoute, expected_revision: int | None) -> DefaultRoute   # 409 RevisionConflict
  ```
  Маршрути: `GET /api/onboarding/bundles` → `list[BundleOption]`; `GET /api/onboarding/route` → `DefaultRoute | null`; `PUT /api/onboarding/route {bundle_id, budget_limit_usd, run_limit_usd, writing_mode, expected_revision}` → `DefaultRoute` (матеріалізує комплект, оновлює тарифи, пише запис).

- [ ] **Step 1: Написати падаючі тести** (фальшивий каталог через `httpx.MockTransport`):
  - `test_first_available_candidate`: перший кандидат ролі відсутній у каталозі → береться другий; `models` у `BundleOption` показує другий.
  - `test_retiring_candidate_skipped`: перший кандидат з `expiration_date` у майбутньому → пропущено (той самий предикат, що `providers/retirement.py`).
  - `test_writer_editor_collision`: після підстановки writer = editor → editor бере наступного кандидата; немає наступного → `available=False`, `reason` «Немає доступної моделі Редактора, відмінної від Белетриста».
  - `test_limits_from_catalog_or_candidate`: каталог `max_completion_tokens=None` → береться кандидатове; каталожне менше за кандидатове → каталожне; memory-кандидат з каталожним виходом < 24 000 → пропущено.
  - `test_materialize_idempotent`: двічі той самий комплект з тими самими моделями → та сама `(profile_id, version)`.
  - `test_materialize_refreshes_tariffs`: після `materialize` для кожної вибраної моделі є чинний `billing_tariff`.
  - `test_route_cas`: `save_route` з застарілою ревізією → `RevisionConflict`; `PUT /api/onboarding/route` → 409.
  - `test_route_never_stores_key`: payload `app_settings['default_route']` не містить значення ключа (лише поля моделі `DefaultRoute`).
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати** `bundle_options`/`materialize` (назва пресета `«OpenRouter — {name[uk]} (вбудований, дані {data_version})»`, ролі з `provider='openrouter'`, `key_env='OPENROUTER_API_KEY'`) і `route.py` (ключ `app_settings` — `default_route`, ревізія +1 на кожен запис) та маршрути. Без ключа маршрути комплектів відповідають 400 «Спершу збережіть ключ OpenRouter».
- [ ] **Step 4: SPEC + traceability** (`ONBOARDING-ROUTE-S01…`, `ONBOARDING-BUNDLES-S..`, `ROLE-PROFILES` доповнення).
- [ ] **Step 5:** тести й `check_docs.py` → PASS.
- [ ] **Step 6: Commit** `feat(onboarding): матеріалізація комплекту й запис типової дороги`.

### Task 5: Застосування дороги до нових творів

**Files:**
- Modify: `src/storygen/domain.py:69` (`writing_mode: Literal['chat','obscura','author'] | None = None`), `src/storygen/storage/repository.py:457` (`create_story`: `None` → `'chat'` лише як остання межа), `src/storygen/web/routes_stories.py:104`, `src/storygen/application/manuscript_import.py:397` (режим дороги в `StoryCreate`; застосування після `publish_manuscript`, попередження в `warnings`), `src/storygen/storage/series.py:425-443`, `src/storygen/onboarding/route.py`, `src/storygen/web/routes_onboarding.py`
- Test: `tests/onboarding/test_route_apply.py`
- SPEC: `ONBOARDING-ROUTE` (застосування, `route_failed`), `WRITING-MODE` (необов'язковий режим створення), серії (`series.create_book/create_bible`)

**Interfaces:**
- Consumes: `load_route` (задача 4); `role_profiles.apply_profile(repo, story_id, profile_id, version, expected_revision)`; `repo.billing('limit', …)` (як у `PUT /api/stories/{id}/budget`).
- Produces:
  ```python
  def creation_mode(repo, requested: str | None) -> Literal['chat','obscura','author']
  def apply_route(repo, story_id: str) -> str | None   # None — застосовано або дороги немає; текст — причина збою
  ```
  Маршрути: `GET /api/stories/{id}/route-status` → `{failed: str | null}`; `POST /api/stories/{id}/route/apply` → повторне застосування (`409`, якщо твір уже має ролі).

- [ ] **Step 1: Написати падаючі тести:**
  - `test_new_story_gets_route`: з дорогою `POST /api/stories {title}` → у твору 4 ролі пресета, бюджет `5`/`1`, режим дороги; readiness `rebuild_memory` (з рейтингом 0/0/0 і завершеною прозою) не містить «Роль не налаштовано» і «ліміт бюджету».
  - `test_explicit_mode_wins`: `POST /api/stories {title, writing_mode:'chat'}` з дорогою `author` → твір `chat`, але ролі й бюджет дороги є.
  - `test_no_route_unchanged`: без дороги новий твір без ролей, режим `chat` (як до зміни).
  - `test_import_gets_route_and_mode`: `apply_import` з дорогою `author` → твір `author`, ролі й бюджет є.
  - `test_series_book_and_bible_get_route`.
  - `test_bench_and_restore_skip_route`: `workspace_bench` створює твір без ролей дороги.
  - `test_broken_profile_still_creates_story`: пресет дороги видалено → `POST /api/stories` 200, твір без ролей, `GET …/route-status` → `failed` з причиною; `apply_import` додає попередження «Типові моделі не застосовано: …» у `warnings`.
  - `test_retry_apply`: після відновлення пресета `POST …/route/apply` → ролі є, `route-status.failed == null`.
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати.** `apply_route` викликається після повернення з `repo.create_story`/`publish_manuscript`, окремими транзакціями (`apply_profile`, потім бюджет); будь-який виняток → `app_settings['route_failed:<story>'] = {reason, at}`, повертає текст; успіх прибирає маркер. Режим: `creation_mode` у `routes_stories.create_story`, `manuscript_import.py:397`, `series.py`.
- [ ] **Step 4: Перевірити, що MCP `create_story` і далі передає режим явно** (наявні тести `tests/mcp` → PASS без змін).
- [ ] **Step 5: SPEC + traceability** (`ONBOARDING-ROUTE-S..`, `WRITING-MODE-S..`).
- [ ] **Step 6:** `python -m pytest tests/onboarding tests/application tests/mcp tests/web -q`, `check_docs.py` → PASS.
- [ ] **Step 7: Commit** `feat(onboarding): типова дорога для нових і імпортованих творів`.

### Task 6: «Застосувати до всіх творів»

**Files:**
- Modify: `src/storygen/onboarding/route.py`, `src/storygen/web/routes_onboarding.py`
- Test: `tests/onboarding/test_route_apply_all.py`
- SPEC: `ONBOARDING-ROUTE` (кнопка «застосувати до всіх»)

**Interfaces:**
- Consumes: `load_route`, `apply_route`; `role_profiles` preview; `storage/role_profile_store` (попередня версія комплекту дороги).
- Produces: `POST /api/onboarding/route/apply-all/preview` → `{apply: [story_id…], skipped: [{story_id, title, reason}], revision_token}`; `POST /api/onboarding/route/apply-all {revision_token}` → `{applied: [...], skipped: [...]}`.

- [ ] **Step 1: Написати падаючі тести:**
  - `test_applies_to_unconfigured_and_previous_bundle`: твір без ролей і твір із ролями попереднього пресета дороги → у `apply`; твір із ручною роллю → у `skipped` з причиною «змінено вручну».
  - `test_budget_only_filled`: твір з бюджетом `20` лишається з `20`; твір без бюджету отримує `5`/`1`.
  - `test_mode_untouched`: режим твору не змінюється.
  - `test_stale_token_conflict`: між preview і apply змінилися ролі твору → 409, нічого не застосовано.
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати.** `revision_token` — sha256 від (ревізія дороги, пари `story_id:revision` з `apply`).
- [ ] **Step 4: SPEC + traceability.**
- [ ] **Step 5:** тести й `check_docs.py` → PASS.
- [ ] **Step 6: Commit** `feat(onboarding): застосування типового комплекту до наявних творів`.

### Task 7: Безкоштовна перевірка ключа OpenRouter

**Files:**
- Create: `src/storygen/onboarding/key_check.py`
- Modify: `src/storygen/web/routes_onboarding.py`
- Test: `tests/onboarding/test_key_check.py`
- SPEC: нова `### Requirement: ONBOARDING-KEY`

**Interfaces:**
- Consumes: `providers.secrets.resolve_key`, `key_source`, `store_key`, `valid_name`.
- Produces: `check_key(value: str | None, client: httpx.Client) -> KeyCheck` з `KeyCheck(ok: bool, reason: Literal['invalid','network','key_limit','env_set'] | None, key_label: str | None, is_free_tier: bool | None, source: Literal['env','store'] | None)`; `POST /api/onboarding/openrouter/key {value?}` → `KeyCheck`.

- [ ] **Step 1: Написати падаючі тести** (`httpx.MockTransport` на `https://openrouter.ai/api/v1/key`):
  - `test_valid_key_saved`: 200 `{"data":{"label":"x","limit_remaining":null,"is_free_tier":false}}` → `ok=True`, ключ у сховищі (фальшивий бекенд `secrets.set_backend`), у відповіді немає значення ключа.
  - `test_invalid_key_not_saved`: 401 → `ok=False, reason='invalid'`; попередній ключ у сховищі не змінився.
  - `test_network_error`: `httpx.ConnectError` → `reason='network'`, нічого не збережено.
  - `test_key_limit_exhausted`: `limit_remaining: 0` → `reason='key_limit'`, не збережено.
  - `test_free_tier_flag`: `is_free_tier: true` → `ok=True, is_free_tier=True`.
  - `test_env_key_blocks_replace`: `OPENROUTER_API_KEY` у середовищі, запит з `value` → 409 `reason='env_set'`, сховище не змінене; запит без `value` перевіряє ключ середовища, `source='env'`.
  - `test_no_model_call`: транспорт фіксує, що запитів до `/chat/completions` не було.
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати.** Формат — непорожній рядок без пробілів, ≤ 512 символів; заголовок `Authorization: Bearer <value>`; таймаут 10 с.
- [ ] **Step 4: SPEC + traceability**; живий прогін на реальному OpenRouter (200/401) — ручна процедура з причиною «потрібен ключ власника».
- [ ] **Step 5:** тести й `check_docs.py` → PASS.
- [ ] **Step 6: Commit** `feat(onboarding): безкоштовна перевірка ключа OpenRouter`.

### Завершення ядра

- [ ] `C:\Projects\text-generator\.venv\Scripts\python.exe scripts/verify.py` → записати коміт і passed/failed/errors/skipped для опису PR.
- [ ] Користувацька документація: у ядрі видимих змін інтерфейсу немає; сторінки сайту оновлює план обв'язки — зазначити це в описі PR.
- [ ] Наскрізне рев'ю ядра (фінальне рев'ю гілки), знахідки записати в журнал виконання.
- [ ] PR на `main`, синхронізація основної теки за AGENTS.md; далі — план обв'язки.
