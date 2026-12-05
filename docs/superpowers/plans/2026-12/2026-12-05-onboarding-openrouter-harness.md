# Перший запуск, частина 1 — обв'язка (майстер `/welcome`): план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Людина після встановлення проходить майстер `/welcome`: дорога → ключ → комплект → режим → рукопис і рейтинг → персонажі й пам'ять перших розділів → результат. Бібліотека веде на майстер або запрошує до нього, а документація сайту uk/en описує цей шлях.

**Architecture:** Сторінка майстра лише показує кроки. Що робити далі, вирішує сервер: `GET /api/onboarding/state` виводить крок і наступну дію ланцюжка кроку 6 з фактів (дорога, ключ, твір, запуски, картки, вік, згода, пам'ять діапазону). Запис `app_settings['onboarding']` — лише підказка й номери запусків. Імпорт іде через наявний діалог імпорту, винесений у спільний шаблон. Пошук персонажів, прийняття й побудова пам'яті — через наявні API з діапазоном ядра.

**Tech Stack:** FastAPI, Jinja, ES-модулі без збирання, `i18n.json` uk/en, pytest, node-скрипти `tests/web/js/*.mjs`, Playwright `tests/web/browser/*.spec.mjs`.

**Spec:** [docs/superpowers/specs/2026-12/2026-12-05-onboarding-openrouter-design.md](../../specs/2026-12/2026-12-05-onboarding-openrouter-design.md), розд. 4 (402, інструкція ключа), 5 (вибір перших розділів), 6 (майстер), 7–8. Ядро — [план ядра](2026-12-05-onboarding-openrouter-core.md), PR #418. Знахідки рев'ю ядра: розділ «Відкладені дрібниці» журналу ядра; обв'язка закриває ті, що стосуються її коду (задачі 2 і 11).

**PR:**
- **PR A** — задача 1: діалог імпорту в спільний шаблон, без зміни поведінки.
- **PR B** — задачі 2–6: серверна частина майстра.
- **PR C** — задачі 7–12: сторінка, бібліотека, документація.

Кожен PR — на `main` після злиття попереднього, а PR A — після злиття #418.

## Global Constraints

- Тести запускати з теки worktree інтерпретатором `C:\Projects\text-generator\.venv\Scripts\python.exe` з `PYTHONUTF8=1`; `scripts/verify.py` — ще й з `PYTHONIOENCODING=utf-8`.
- Playwright у worktree:
  - `frontend/playwright.config.mjs` бере `<root>/.venv` і `frontend/node_modules`, яких у worktree немає. Перед першим прогоном створіть junction-и `.venv` → `C:\Projects\text-generator\.venv` і `frontend\node_modules` → `C:\Projects\text-generator\frontend\node_modules` (обидва шляхи ігнорує git; перевірте `git check-ignore`). Після плану видаліть їх без `-Recurse`: `cmd /c rmdir`.
  - Команда: `cd frontend && npx playwright test welcome --project desktop`.
  - `verify.py` Playwright не запускає: результат прогону пишіть у журнал окремо.
- Кожна архітектурна зміна — у SPEC.MD того самого коміту. Кожен новий Scenario має ID і запис у `docs/verification/traceability.json`; для Playwright — запис `manual` з тим самим формулюванням причини, що в наявних записах («check_docs.py індексує лише pytest; Playwright cases … виконуються окремим runner…»). Перевірка: `PYTHONIOENCODING=utf-8 python scripts/check_docs.py`.
- Мова:
  - тексти сервера — українською;
  - кожен рядок інтерфейсу — ключ у `i18n.json` в `uk` і `en`;
  - нових залежностей немає.
- Межі «перших розділів» — `onboarding.first_scenes.first_scenes(view)` ядра; не дублювати.
- Типовий бюджет — $5 на твір і $1 на запуск (рішення власника 2026-12-05). Майстер показує й дозволяє змінити.
- Запобіжники рейтингу не послаблюються:
  - майстер лише показує наявну згоду MODEL-003 і просить вік;
  - рейтинг 0 сам не підставляє (крім вбудованого зразка, де він 0/0/0 за спекою).
- Видання Store: рівні рейтингу в майстрі — ті, що дозволяє `max_rating` видання (`/api/app-info`). Частин книги майстер не просить; пробного періоду довгої прози не витрачає.
- Ключ ніколи не потрапляє у відповідь, журнал чи `app_settings`.
- Знімки для сайту: лише вбудований зразок і нейтральні дані.

## Review Focus

1. **Порожня бібліотека тепер перенаправляє на `/welcome`.** Наявні тести, що відкривають `/` на порожньому сховищі (14 файлів pytest, 11 Playwright), мають і далі бачити бібліотеку: фікстура позначає майстер закритим. Людина, що закрила майстер, на `/welcome` більше не потрапляє. Тест у задачі 7.
2. **Вікно закрито посеред кроку 6** (пропозицію не прийнято, побудова на паузі, запуск іде). Повторне відкриття показує ту саму дію з фактів, а не збережений крок. Тести `next` у задачі 2.
3. **402 від OpenRouter на пошуку чи побудові** → `next = 'topup'`, а після поповнення «Повторити» продовжує той самий запуск (`resume`). Тести в задачах 2 і 10.
4. **Твір майстра в кошику чи видалений** → стан вважає твору немає, крок `manuscript`, без 500. Тест у задачі 2.
5. **Учасник молодший за 18 або сцена діапазону без складу** за сексуального змісту ≥ 1 → побудова не стартує. Майстер показує ці сцени й наявні дії: зняти зі складу або знизити рейтинг сцени. Тести в задачах 3 і 10.

---

### Task 1 (PR A): Діалог імпорту рукопису — спільний шаблон

Like-for-like: поведінка й тести не змінюються, щоб майстер (задача 9) підключив той самий діалог.

**Files:**
- Create: `src/storygen/web/templates/_manuscript_import_dialog.html` (увесь `<dialog id="manuscript-import-dialog">…</dialog>` з `library.html`)
- Modify: `src/storygen/web/templates/library.html` (`{% include "_manuscript_import_dialog.html" %}` на місці діалогу)

**Interfaces:**
- Produces: шаблон `_manuscript_import_dialog.html`. Він потребує в контексті тих самих функцій `t`, `series_screen`, `edition`, що й `library.html`.

- [ ] **Step 1:** Зафіксувати еталон: зберегти HTML `GET /` порожнього й непорожнього сховища (TestClient, як у `tests/web/test_manuscript_import_ui.py`, якщо він є; інакше одноразовим скриптом у `C:\tmp\scratch\`).
- [ ] **Step 2:** Винести діалог у include.
- [ ] **Step 3:** Порівняти HTML з еталоном: відрізнятися можуть лише пробіли на межах include. Запустити `python -m pytest tests/web -q -k "manuscript or library"` → PASS без змін у тестах.
- [ ] **Step 4:** SPEC не змінюється: структура шаблонів — не архітектура. У PR зазначити «документація не потрібна: поведінка не змінилася».
- [ ] **Step 5: Commit** `refactor(web): діалог імпорту рукопису в спільному шаблоні`. PR A на `main`.

### Task 2: Стан майстра і наступна дія з фактів

**Files:**
- Create: `src/storygen/onboarding/wizard.py`
- Modify: `src/storygen/storage/onboarding_store.py` (дії `state_get`, `state_put`), `src/storygen/web/routes_onboarding.py`, `src/storygen/web/long_prose_guard.py` (ALLOWED: `PUT /api/onboarding/state` з причиною)
- Test: `tests/onboarding/test_wizard_state.py`
- SPEC: нова `### Requirement: ONBOARDING-WIZARD` (стан, кроки, хто бачить, наступна дія), Scenario `ONBOARDING-WIZARD-S01…`

**Interfaces:**
- Consumes:
  - `load_route` (ядро);
  - `providers.secrets.key_source('OPENROUTER_API_KEY')`;
  - `first_scenes(view)`;
  - `memory_build_target(view, until_scene_id=…)`;
  - `characters.extract_accept.current_proposal`;
  - `repo.list_runs(story_id)`, `repo.list_attempts(story_id, run_id)`;
  - `range_ages` (задача 3), `consent_missing` (задача 4), `expected_usd` (задача 5).
- Produces:
  ```python
  STEPS = ('way', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result')
  NEXT = ('consent', 'wait', 'topup', 'resume', 'review', 'extract', 'ages', 'build', 'done')
  class WizardRecord(DomainModel):
      revision: int = 0
      step: Literal[*STEPS] | None = None          # підказка, не джерело правди
      route_kind: Literal['openrouter'] | None = None
      story_id: str | None = None
      extract_run_id: str | None = None
      memory_run_id: str | None = None
      dismissed_at: datetime | None = None
  def load_record(repo) -> WizardRecord
  def save_record(repo, record: WizardRecord, expected_revision: int | None) -> WizardRecord  # CAS, як route_put
  def entry(repo) -> Literal['welcome', 'invite'] | None
  def wizard_state(repo) -> dict
  def quota_stopped(repo, run) -> bool
  ```
  - `GET /api/onboarding/state` → `wizard_state`.
  - `PUT /api/onboarding/state {expected_revision, step?, route_kind?, story_id?, extract_run_id?, memory_run_id?, dismissed?: bool}` → `WizardRecord`. `story_id` має бути наявним активним твором, `*_run_id` — запуском цього твору, інакше 400.

`wizard_state` повертає:
```
{record, step, key: {present, source}, route, story: {id, title, content_rating, writing_mode} | None,
 first: {scene_ids, titles, words, until_scene_id, consent_missing, extract, memory, proposal_pending, cards_count,
         ages, memory_current, expected_usd: {extract, memory}, next} | None,
 rest: {from_scene_id, scene_count, words, expected_usd: {extract, memory}} | None}
```
- `extract` і `memory` мають вигляд `{run_id, state, quota}`.

**Правила кроку:**
- `route is None` і `record.step in (None, 'way')` → `way`.
- Ключа немає → `key`.
- `route is None` → `bundle`.
- Твору немає, він у кошику або видалений → `manuscript`.
- `first.memory_current` → `result`.
- Інакше → `first`.

**Правила `next`, у цьому порядку:**
1. `consent_missing` → `consent`.
2. Запуск майстра (пошук або побудова) у `queued`, `running`, `pause_requested` чи `cancellation_requested` → `wait`.
3. Останній запуск майстра зупинено з `quota_stopped` → `topup`.
4. `memory_current` → `done`.
5. Пошук не `completed` (пауза, збій, перервано), а `cards_count == 0` → `resume`.
6. `proposal_pending` → `review`.
7. Немає завершеного пошуку майстра і `cards_count == 0` → `extract`.
8. `ages` має `missing`, `minors` або `empty_cast` → `ages`.
9. Побудова на паузі чи збійна → `resume`.
10. Інакше → `build`.

`quota_stopped`: остання спроба запуску має `context['generation_failure']['category'] == 'quota'` (402 і коди квоти, `evaluation/failures.py:75`).

`entry`:
- `dismissed_at` задано або дорога є → `None`;
- активних творів немає → `welcome`;
- інакше → `invite`.

- [ ] **Step 1: Написати падаючі тести** (фікстура `secret_store`; запуски — записи `repo` напряму, як у `tests/generation/test_extract_range_run.py`; дорога — `save_route`):
  - `test_step_way_then_key_then_bundle`: порожнє сховище → `way`. Після `step='key'` → `key`. Ключ є → `bundle`. Ключ є і дорога є → `manuscript`.
  - `test_trashed_story_is_absent`: `story_id` твору в кошику → `manuscript`, `story is None`. Видалений назавжди → те саме, без винятку.
  - `test_first_range_is_first_scenes`: імпортований твір із 5 сценами по 3 000 слів → `first.scene_ids` — перші 3, `until_scene_id` — третя, `words == 9000`.
  - `test_next_order`: параметризований прохід правил 1–10. Кожен випадок будує мінімальні факти й перевіряє рівно одне значення `next`.
  - `test_reopened_mid_chain`: пошук `completed`, пропозицію не прийнято, `record.step='result'` → `step == 'first'`, `next == 'review'`.
  - `test_quota_stop`: спроба з `generation_failure {'category': 'quota', 'http_status': 402}` у збійному запуску побудови → `next == 'topup'`. Інша категорія → `resume`.
  - `test_memory_current_is_result`: пам'ять усіх сцен діапазону чинна → `step == 'result'`, `next == 'done'`, `rest.from_scene_id` — четверта сцена.
  - `test_entry`: без творів → `welcome`; з твором → `invite`; `dismissed` → `None`; з дорогою → `None`.
  - `test_state_put_cas_and_checks`: застаріла ревізія → 409; `story_id` чужий чи в кошику → 400; `extract_run_id` іншого твору → 400.
- [ ] **Step 2:** `python -m pytest tests/onboarding/test_wizard_state.py -q` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Реалізувати** `onboarding_store` (ключ `onboarding`, BEGIN IMMEDIATE, CAS, `revision + 1`, текст конфлікту `'Стан майстра вже змінено'`), `wizard.py` і два маршрути. Задачі 3–5 ще не готові, тож на цьому кроці `range_ages`, `consent_missing` і `expected_usd` — імпорти з модулів задач 3–5. Порядок у PR B: задачі 3, 4, 5, потім 2 (див. Pre-flight).
- [ ] **Step 4:** тести → PASS. `tests/storage/test_storage_boundaries.py` → PASS (SQL лише в `storage/`).
- [ ] **Step 5: SPEC + traceability.** Абзаци «Стан» і «Хто веде ланцюжок» розд. 6 спеки переносяться у вимогу як чинна поведінка, з порядком `next`.
- [ ] **Step 6: Commit** `feat(onboarding): стан майстра й наступна дія з фактів`.

### Task 3: Вік і склад сцен діапазону

**Files:**
- Create: `src/storygen/onboarding/ages.py`
- Modify: `src/storygen/web/routes_onboarding.py`, `src/storygen/web/long_prose_guard.py` (ALLOWED: `POST /api/stories/{id}/onboarding/ages`)
- Test: `tests/onboarding/test_ages.py`
- SPEC: `ONBOARDING-WIZARD` (крок віку), Scenario

**Interfaces:**
- Consumes: `characters.age.scene_ages`, `rating.levels.effective_rating`, `characters.load_characters`, наявне збереження карток (той самий шлях, що `PUT /api/stories/{id}/characters`, з перевіркою версії).
- Produces:
  ```python
  def range_ages(view, story, scene_ids: list[str]) -> dict | None
      # None, якщо жодна сцена діапазону не має effective_rating.sexual >= 1;
      # інакше {'missing': [{'card_id','name'}], 'minors': [{'card_id','name','scene_ids'}], 'empty_cast': [scene_id]}
  def write_ages(repo, story_id: str, characters_version_id: str, ages: dict[str, str]) -> str  # нова версія карток
  ```
  - `POST /api/stories/{id}/onboarding/ages {characters_version_id, ages: {card_id: text}}` → `{characters_version_id, ages: range_ages(...)}`.
  - Застаріла версія карток → 409.
  - Порожній текст чи текст понад 40 символів → 400 «Вкажіть вік або «дорослий»».

- [ ] **Step 1: Написати падаючі тести:**
  - `test_no_adult_scenes_none`: рейтинг 0/0/0 → `None`.
  - `test_missing_and_minor`: сексуальний зміст 1, у сцені Оля без «Вік:» і Петро «Вік: 16» → `missing == [Оля]`, `minors == [Петро зі сценою]`.
  - `test_empty_cast`: сцена діапазону з порожнім складом → в `empty_cast`.
  - `test_write_ages_appends_line`: `write_ages(..., {'olya': 'дорослий'})` → у картці Олі рядок `Вік: дорослий`; решта тексту картки не змінена; `range_ages` після цього без Олі.
  - `test_write_ages_stale_version`: стара `characters_version_id` → 409.
  - `test_scene_rating_override`: твір 1, сцена знижена до сексуального змісту 0 → сцена не впливає на `missing`.
- [ ] **Step 2:** запуск → FAIL.
- [ ] **Step 3: Реалізувати.** Вердикти `scene_ages` (`adult`, `minor`, `unknown`) перекладаються в `missing` і `minors`. Рядок вставляється одразу після заголовка картки `## Ім'я` у тому форматі, який читає `characters/age.py`.
- [ ] **Step 4:** тести → PASS.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): вік і склад сцен перших розділів`.

### Task 4: Згода MODEL-003 для моделей комплекту

**Files:**
- Create: `src/storygen/onboarding/consent.py`
- Modify: `src/storygen/web/routes_onboarding.py`, `long_prose_guard.py` (ALLOWED: `POST /api/onboarding/consent`)
- Test: `tests/onboarding/test_consent.py`
- SPEC: `ONBOARDING-WIZARD` (згода), Scenario

**Interfaces:**
- Consumes: `repo.role_profiles('read', …)` для пресета дороги; `providers.policy.needs_consent`; `repo.model_policy('get_consent'|'set_consent', role=, provider=, base_url=, model=)`; `providers.endpoint`.
- Produces:
  ```python
  def consent_missing(repo, story) -> list[str]   # ролі пресета дороги без згоди; [] якщо всі осі рейтингу твору 0 або дороги немає
  def grant_route_consent(repo) -> list[str]      # ставить згоду для 4 ролей пресета дороги; повертає ролі
  ```
  - `POST /api/onboarding/consent` → `{roles}`; 400, якщо дороги немає.

- [ ] **Step 1: Написати падаючі тести:**
  - `test_zero_rating_needs_none`: 0/0/0 → `[]`.
  - `test_any_axis_needs_all_four`: насильство 1, згод немає → чотири ролі `planner`, `writer`, `editor`, `memory`.
  - `test_grant_then_none`: `grant_route_consent` → `consent_missing == []`; згоди записано саме для провайдера, адреси й моделі пресета (читає `repo.model_policy('get_consent', …)`).
  - `test_no_route_400`: маршрут без дороги → 400.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): згода на моделі комплекту одним кроком`.

### Task 5: Очікувана ціна поруч із верхньою межею

**Files:**
- Create: `src/storygen/onboarding/estimate.py`
- Test: `tests/onboarding/test_estimate.py`
- SPEC: `ONBOARDING-WIZARD` (дві ціни)

**Interfaces:**
- Consumes: `generation.audit_cost.current_tariff(repo, settings)`, `characters.extract_plan.DEFAULT_GROUP_WORDS`.
- Produces:
  ```python
  TOKENS_PER_WORD = Decimal('1.4')
  PROMPT_TOKENS = 2000          # системний промпт і обв'язка одного виклику
  OUTPUT_RATIO = Decimal('0.25')  # вихід як частка входу прози
  def expected_usd(repo, role, words: int, calls: int) -> str | None  # None без тарифу; округлення вгору до цента
  def extract_calls(words: int) -> int   # 2 * ceil(words / DEFAULT_GROUP_WORDS) + 2, як calls_bound
  ```

- [ ] **Step 1: Тести:**
  - `test_formula`: тариф 1 / 2 $ за 1 млн, `words=10000`, `calls=4`:
    - вхід = 10000 × 1.4 + 2000 × 4 = 22 000 токенів;
    - вихід = 10000 × 1.4 × 0.25 = 3 500;
    - ціна = 0.022 + 0.007 = 0.029 → `'0.03'`.
  - `test_no_tariff_none`.
  - `test_extract_calls`: 8 000 слів → 4; 12 000 → 8.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat(onboarding): очікувана ціна за кількістю слів`. Абзац SPEC іде разом із задачею 2, де ціну видно у стані.

### Task 6: Вбудований зразок «У мене немає рукопису»

**Files:**
- Create: `src/storygen/onboarding/resources/sample_uk.md`, `src/storygen/onboarding/resources/sample_en.md`, `src/storygen/onboarding/sample.py`
- Modify: `pyproject.toml` (package-data `storygen.onboarding`: додати `resources/*.md`), `routes_onboarding.py`, `long_prose_guard.py` (ALLOWED: `POST /api/onboarding/sample`)
- Test: `tests/onboarding/test_sample.py`
- SPEC: `ONBOARDING-WIZARD` (зразок), Scenario

**Interfaces:**
- Consumes: `application.manuscript_import.preview`, `apply_import`, `ManuscriptApply`, `ParseSettings`.
- Produces:
  - `import_sample(repo, language: Literal['uk','en']) -> dict` — відповідь `apply_import`;
  - `POST /api/onboarding/sample {language}`.

- [ ] **Step 1: Тести:**
  - `test_sample_files`:
    - кожен файл має 5–7 розділів із маркерами «Розділ N» / «Chapter N»;
    - загалом 5 500–6 500 слів;
    - українська версія без латиниці в прозі, англійська — без кирилиці.
  - `test_import_sample`:
    - мова `uk` → твір із рейтингом 0/0/0 і режимом дороги;
    - сцени з назвами розділів;
    - `first_scenes` бере ≥ 2 сцени;
    - тимчасового файла імпорту після виклику не лишилося.
  - `test_sample_store_edition`: у виданні Store (`build_edition` store, як у `tests/application` для імпорту) зразок імпортується без пробного періоду.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3: Написати тексти.**
  - Оригінальне коротке оповідання на ~6 тис. слів, окремо uk і en (en — переклад тієї самої історії).
  - Нейтральний сюжет без дорослого змісту, насильства й лайки, 3–4 персонажі з іменами, кілька місць. Так пошук персонажів і пам'ять мають що показати.
  - Не уривок і не переказ чужого твору.
- [ ] **Step 4:** `sample.py` читає файл через `importlib.resources`, робить `preview` з типовими `ParseSettings` і `apply_import` з `content_rating` 0/0/0, назвою з першого рядка `# …` і сценами з перегляду.
- [ ] **Step 5:** PASS.
- [ ] **Step 6: SPEC + traceability; Commit** `feat(onboarding): вбудований зразок для людини без рукопису`.

**Pre-flight PR B:** порядок виконання — 3, 4, 5, 6, потім 2, бо `wizard_state` споживає `range_ages`, `consent_missing` і `expected_usd`. Нумерацію задач не змінювати: на неї посилаються Review Focus і журнал. Після задачі 2: `verify.py`, рев'ю гілки PR B, PR на `main`.

### Task 7 (PR C): Сторінка `/welcome`, вхід із бібліотеки, меню, форма

**Files:**
- Create: `src/storygen/web/templates/welcome.html` (каркас кроків; діалог імпорту — `{% include "_manuscript_import_dialog.html" %}`), `src/storygen/web/static/welcome.js` (лише `installWelcome`, порожні кроки)
- Modify:
  - `src/storygen/web/routes_onboarding.py` (`GET /welcome`);
  - `src/storygen/web/routes_stories.py` (`library`: 303 на `/welcome` за `entry == 'welcome'`; контекст `invite`, `route_mode`);
  - `templates/library.html` (банер запрошення з «Налаштувати моделі за 2 хвилини» і «Закрити»; `selected` у `writing_mode` за `route_mode`);
  - `templates/base.html` (посилання «Налаштувати моделі» → `/welcome` у верхній панелі);
  - `static/api.js` (форма надсилає вибраний режим як є, без підстановки `'obscura'`);
  - `i18n.json`;
  - тести, що відкривають порожню бібліотеку (див. Review Focus 1).
- Test: `tests/web/test_welcome_page.py`
- SPEC: `ONBOARDING-WIZARD` (хто бачить), `WRITING-MODE` (форма вибирає режим дороги), Scenario

**Interfaces:**
- Consumes: `wizard.entry`, `readable_route`, `save_record`.
- Produces:
  - сторінка `/welcome` з `<main id="welcome" data-step="…">` і секціями `#welcome-way`, `#welcome-key`, `#welcome-bundle`, `#welcome-mode`, `#welcome-manuscript`, `#welcome-first`, `#welcome-result`;
  - банер `#welcome-invite` у бібліотеці;
  - тестова утиліта `tests/onboarding/helpers.py::dismiss_wizard(repo)`.

- [ ] **Step 1: Тести:**
  - `test_empty_library_redirects`: `GET /` порожнього сховища → 303 `/welcome`.
  - `test_dismissed_no_redirect`: після `dismiss_wizard` → 200 бібліотека без банера.
  - `test_invite_with_stories`: твір є, дороги немає → 200, `id="welcome-invite"`. Після `PUT /api/onboarding/state {dismissed: true}` банера немає.
  - `test_form_preselects_route_mode`: дорога з `writing_mode='author'` → у формі `<option value="author" selected`. Без дороги — `obscura`, як зараз.
  - `test_menu_link`: верхня панель бібліотеки, твору й налаштувань містить `href="/welcome"`.
  - `test_welcome_markup`: сім секцій, include діалогу імпорту, усі `data-i18n` ключі сторінки є в `uk` і `en`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати. Тести, що зламалися від перенаправлення (`python -m pytest tests -q -x -k "library or root"` і повний прогін `tests/web`), отримують `dismiss_wizard` у підготовці. Специфікації Playwright, що відкривають `/` на порожньому сховищі, — виклик тестового маршруту `POST /test-dismiss-wizard`, доданого в `tests/web/browser/server.py`.
- [ ] **Step 4:** `python -m pytest tests/web -q` → PASS.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): сторінка /welcome і вхід із бібліотеки`.

### Task 8: Кроки 1–4: дорога, ключ, комплект, режим

**Files:**
- Modify: `static/welcome.js`, `templates/welcome.html`, `i18n.json`, `src/storygen/web/app.py` (`app.state.openrouter_client` — фабрика `httpx.Client` або `None`), `routes_onboarding.py` (маршрути бандлів і ключа беруть клієнт із фабрики), `tests/web/browser/server.py` (фальшивий OpenRouter: `/api/v1/key` і `/api/v1/models` через `httpx.MockTransport` з моделями файлу комплектів; маршрути `/test-welcome?…` для підготовки станів)
- Create: `static/welcome-state.js` (чисті функції), `tests/web/js/welcome_state.mjs`, `tests/web/test_welcome_state_js.py` (запуск node, як `tests/web/test_budget_format_ui.py`), `tests/web/browser/welcome.spec.mjs`
- SPEC: `ONBOARDING-WIZARD` (кроки 1–4), Scenario

**Interfaces:**
- Consumes:
  - `GET`/`PUT /api/onboarding/state`;
  - `POST /api/onboarding/openrouter/key`;
  - `GET /api/onboarding/bundles`;
  - `GET`/`PUT /api/onboarding/route`;
  - `POST /api/onboarding/route/apply-all/preview`, `/apply-all`.
- Produces:
  ```js
  // welcome-state.js
  export function keyMessage(check)          // i18n-ключ за KeyCheck.reason / is_free_tier / source
  export function bundleCards(options,locale) // [{id,name,description,price,available,reason}]
  export function budgetBody(bundleId,budget,run,mode,revision) // тіло PUT /api/onboarding/route
  export function validUsd(text)              // та сама форма, що _usd ядра: ^[0-9]{1,10}(\.[0-9]{1,9})?$ і > 0
  ```

Поведінка кроків:
1. **Дорога.** Картка OpenRouter активна. Картки Claude і ChatGPT мають позначку «скоро» й не натискаються.
2. **Ключ.**
   - Поле, «Перевірити», коротка інструкція з посиланнями на сторінки ключів і поповнення OpenRouter (зображень на сторінці немає: знімки — на сайті).
   - Ключ уже є: «Ключ уже збережено», кнопки «Перевірити» (без `value`) і «Замінити».
   - `source = env`: кнопки «Замінити» немає, є пояснення про `.env`.
   - `is_free_tier`: порада поповнити рахунок на $5–10.
3. **Комплект.**
   - Три картки з ціною за 10 тис. слів; недоступна картка — з причиною, без вибору.
   - Під картками два поля бюджету (5 і 1) з перевіркою `validUsd` і умовою «на запуск ≤ на твір».
   - Вибір тримається на сторінці до кроку 4.
4. **Режим.** «Пишу сам» → `author`, «Пишу з ШІ» → `obscura`. «Далі» робить один `PUT /api/onboarding/route` з комплектом, бюджетом і режимом, потім `PUT /api/onboarding/state {step: 'manuscript'}`.
   - Помилка каталогу (немає зв'язку, поганий ключ) — текст сервера і «Спробувати ще».
   - Якщо творів уже є, під кнопкою стоїть «Застосувати й до наявних творів» з переглядом apply-all: застосовані, «змінено вручну, пропущено». Застосування — після підтвердження `confirmDialog`.

Повернення до пройдених кроків — кнопками кроків угорі. Відкриття сторінки бере крок зі `state.step`.

- [ ] **Step 1: Тести:**
  - `welcome_state.mjs`: `keyMessage` для `invalid`, `network`, `key_limit`, `env_set` і free tier; `validUsd('5')`, `validUsd('0.5')`, `validUsd('0')`, `validUsd('1e3')`, `validUsd('-1')`; `budgetBody` дає рівно поля `RouteUpdate`.
  - `welcome.spec.mjs`:
    - `'порожнє сховище → / веде на /welcome, крок дороги, Claude і ChatGPT «скоро»'`;
    - `'хибний ключ → «Ключ не підходить», ключ не збережено; правильний → крок комплекту'`;
    - `'ключ із .env → немає «Замінити»'`;
    - `'комплект + бюджет 3/0.5 + «Пишу сам» → дорога з author, крок рукопису'` (перевіряє тіло PUT);
    - `'бюджет на запуск більший за бюджет твору → «Далі» недоступна з поясненням'`;
    - `'є твори → перегляд «застосувати до наявних» показує пропущений вручну змінений твір'`;
    - без горизонтальної прокрутки на `mobile`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** `python -m pytest tests/web/test_welcome_state_js.py tests/web/test_welcome_page.py -q`, Playwright `welcome` (desktop і mobile) → PASS.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): кроки дороги, ключа, комплекту й режиму`.

### Task 9: Крок 5: рукопис, рейтинг, згода, зразок

**Files:**
- Modify:
  - `static/manuscript-import.js`: необов'язковий параметр `onImported(result)` в `installManuscriptImport`. Без нього поведінка та сама; з ним діалог після імпорту закривається й викликає функцію замість показу посилань.
  - `static/welcome.js`, `templates/welcome.html`, `i18n.json`, `tests/web/browser/welcome.spec.mjs`.
- Test: `tests/web/js/manuscript_import_callback.mjs` (+ запуск у pytest), Playwright
- SPEC: `ONBOARDING-WIZARD` (крок 5), `MANUSCRIPT-IMPORT` (діалог викликається й з майстра), Scenario

**Interfaces:**
- Consumes: діалог імпорту (задача 1); `POST /api/onboarding/sample`; `POST /api/onboarding/consent`; `GET /api/app-info` (`max_rating`); `PUT /api/onboarding/state {story_id}`.

Поведінка:
- **Імпорт.**
  - «Вибрати рукопис» відкриває той самий діалог.
  - Над полями рейтингу діалогу на сторінці майстра — пояснення простими словами («Чи є в книжці насильство / сцени для дорослих / лайка чи важкі теми?»). Рівні вище за `max_rating` видання недоступні.
  - Рейтинг обов'язковий: без нього «Імпортувати» недоступна з поясненням. Це лише на сторінці майстра; у бібліотеці рейтинг лишається необов'язковим, як зараз.
  - Include отримує `wizard=True`, тож рядків пробного періоду, серії й маркерів частин у майстрі немає. Якщо перегляд знайшов частини (`preview.parts` непорожній), під списком сцен стоїть рядок «Частини книги стануть звичайними розділами», і тіло імпорту йде без частин (спека, розд. 6, крок 5).
  - Після `onImported` — `PUT /api/onboarding/state {story_id}`.
- **«У мене немає рукопису»** → `POST /api/onboarding/sample {language: мова інтерфейсу}` → той самий `PUT`.
- **Згода.**
  - Якщо `first.consent_missing` непорожній, показати чинний текст згоди MODEL-003 (той самий ключ i18n, що в `model-policy.js`), список моделей комплекту й кнопку «Погоджуюся».
  - Кнопка викликає `POST /api/onboarding/consent`.
  - Без згоди перехід до кроку 6 недоступний, з поясненням.

- [ ] **Step 1: Тести:**
  - `manuscript_import_callback.mjs`: фальшивий DOM. Без `onImported` після імпорту показано `#manuscript-import-build-memory`, з ним — колбек отримав `result.story_id`, діалог закрито.
  - Playwright:
    - `'«У мене немає рукопису» → твір зразка, крок пам'яті перших розділів'`;
    - `'імпорт файла без рейтингу → «Імпортувати» недоступна; з рейтингом 0/1/0 → блок згоди; «Погоджуюся» → крок 6'`;
    - `'у Store-виданні рівень 2 сексуального змісту недоступний'`;
    - `'рукопис із частинами → рядок «стануть звичайними розділами», твір без частин'`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** PASS, плюс наявні `tests/web` для імпорту без змін.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): рукопис, рейтинг і згода в майстрі`.

### Task 10: Крок 6: персонажі, вік і пам'ять перших розділів

**Files:**
- Modify: `static/welcome.js`, `static/welcome-state.js`, `templates/welcome.html`, `i18n.json`, `tests/web/js/welcome_state.mjs`, `tests/web/browser/welcome.spec.mjs`, `tests/web/browser/server.py` (стани: пошук завершено, пропозиція, потрібен вік, побудова на паузі, 402)
- SPEC: `ONBOARDING-WIZARD` (крок 6, 402), Scenario

**Interfaces:**
- Consumes:
  - `wizard_state().first`;
  - `POST /api/stories/{id}/character-extract/preview {group_words, from_scene_id, until_scene_id}`;
  - `POST /api/runs` (`character_extract` з `extract_from_scene_id`/`extract_until_scene_id` і `extract_plan_fingerprint`; `rebuild_memory` з `scene_id`, `memory_until_scene_id`, `memory_plan_fingerprint`);
  - `GET /api/stories/{id}/readiness?scene_id=…&operation=rebuild_memory&memory_until_scene_id=…`;
  - прийняття пропозиції (той самий маршрут і тіло, що `character-extract.js`: `acceptBody`, `defaultSelection` — імпортувати звідти, не копіювати);
  - `POST /api/stories/{id}/scene-cast/infer` (як у `memory-build.js` перед побудовою);
  - `POST /api/stories/{id}/onboarding/ages`;
  - `POST /api/runs/{id}/resume`; `GET /api/runs/{id}`; `PUT /api/onboarding/state {extract_run_id | memory_run_id}`.
- Produces:
  ```js
  export function firstAction(first)  // {kind: first.next, label: i18n-ключ, cost: {upper, expected}} — рендер однієї дії
  export function progressLine(first) // один рядок прогресу двох запусків
  ```

Поведінка: сторінка показує перелік розділів діапазону і одну дію за `first.next`:
- `extract`: перегляд пошуку в діапазоні показує «до X $» (верхня межа перегляду) і «очікувано ~Y $» (`expected_usd.extract`). «Знайти персонажів» запускає пошук і записує `extract_run_id`.
- `review`: картки з цитатами, інші імена, головний герой, склад сцен, місця, усе позначене; зняти позначку можна. «Прийняти все» — прийняття з `confirm`.
- `ages`:
  - `missing`: поле «вік або «дорослий»» біля кожного; «Зберегти» викликає `onboarding/ages`.
  - `minors` і `empty_cast`: пояснення й посилання на сцену в робочому просторі (`/stories/{id}?scene=…`), де є наявні дії «зняти зі складу» і «рейтинг сцени».
- `build`: перегляд побудови з двома цінами. «Побудувати пам'ять» запускає побудову й записує `memory_run_id`.
- `wait`: рядок прогресу (опитування `GET /api/runs/{id}` раз на 2 с, як `run-progress.js`), потім знову `GET state`.
- `resume`: текст збою запуску й «Продовжити» (`resume`).
- `topup`: «Рахунок OpenRouter порожній або ліміт ключа вичерпано», посилання на поповнення й «Повторити» (`resume`).
- `consent`: блок задачі 9.
- `done`: перехід до кроку 7.

- [ ] **Step 1: Тести:**
  - `welcome_state.mjs`: `firstAction` для кожного значення `NEXT` дає свій ключ і бере ціни з полів стану; `progressLine` для двох запусків.
  - Playwright (стани з `server.py`, моделей не викликає):
    - `'next=extract: дві ціни; «Знайти персонажів» шле запуск із діапазоном і відбитком'`;
    - `'next=review: «Прийняти все» шле прийняття з усіма позиціями; зняту позначку не шле'`;
    - `'next=ages: вік «дорослий» зберігається, далі — побудова'`;
    - `'next=ages з minors: пояснення й посилання на сцену, кнопки побудови немає'`;
    - `'next=topup: текст про рахунок, «Повторити» викликає resume того самого запуску'`;
    - `'перезавантаження посеред review повертає review'`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** PASS (js, Playwright desktop і mobile).
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): персонажі й пам'ять перших розділів у майстрі`.

### Task 11: Крок 7 і рядок «Типові моделі не застосовано»

**Files:**
- Create: `static/route-status.js`
- Modify:
  - `static/welcome.js`, `templates/welcome.html`;
  - `templates/settings.html` і `templates/story.html` (рядок `#route-status` з «Застосувати ще раз»);
  - `src/storygen/onboarding/route.py`: дрібниці рев'ю ядра, що видні людині тут. Сирий текст `JSONDecodeError` у причині заміняється на «Пресет комплекту пошкоджено»; при остаточному видаленні твору видаляється маркер `route_failed:<story>` (функція `route_failure_clear(repo, story_id)` із виклику очищення твору в `storage/`).
  - `i18n.json`.
- Test: `tests/onboarding/test_route_status_text.py`, `tests/web/test_route_status_ui.py`, Playwright `welcome.spec.mjs`
- SPEC: `ONBOARDING-WIZARD` (результат), `ONBOARDING-ROUTE` (рядок у налаштуваннях і робочому просторі; маркер зникає з твором; відоме обмеження з пошкодженим пресетом знято), Scenario

Поведінка кроку 7:
- Персонажі з цитатою (перша згадка) і записи пам'яті сцен діапазону.
- «Відкрити книгу» → `/stories/{id}`.
- «Дообробити решту (до X $, очікувано ~Y $)» (є лише за `state.rest`) відкриває той самий перегляд пошуку з діапазоном `rest.from_scene_id` … остання сцена. Після прийняття — побудова від `rest.from_scene_id` без межі, з наявним переглядом і згодою.
- Обидва запуски поза майстром видно в рядках запусків твору, як зараз.

- [ ] **Step 1: Тести:**
  - `test_route_status_text`: пошкоджений JSON пресета → причина «Пресет комплекту пошкоджено», без `Expecting value`. Остаточне видалення твору прибирає `route_failed:<id>`.
  - `test_route_status_ui`: сторінки налаштувань і твору містять `#route-status` з ключами i18n.
  - Playwright:
    - `'route-status показує причину; «Застосувати ще раз» прибирає рядок'`;
    - `'результат: «Дообробити решту» відкриває перегляд з діапазоном решти книги'`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реалізувати.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: SPEC + traceability; Commit** `feat(onboarding): результат майстра й повторне застосування дороги`.

### Task 12: Документація сайту, знімки, скіл `setup-models`

**Files:**
- Create: `docs/site/uk/first-run.md`, `docs/site/en/first-run.md`
- Modify:
  - `docs/site/site.json` (сторінка `first-run` після `install`);
  - `docs/site/{uk,en}/install.md` («Ключі провайдерів», «Моделі»);
  - `docs/site/{uk,en}/models.md` (вбудовані комплекти, «застосувати до наявних»);
  - `docs/site/{uk,en}/troubleshooting.md` (майстер — перша відповідь на «Генерація не запускається»);
  - `docs/site/{uk,en}/manuscript-import.md` (імпорт з майстра);
  - `scripts/capture_screenshots.py` (знімки майстра);
  - `integrations/claude/obscura/skills/setup-models/SKILL.md` і кожна копія скіла, яку перевіряють `tests/test_skill_bundles.py` / `tests/test_codex_skills.py`.
- Test: `tests/test_docs_site.py`, `tests/test_capture_screenshots.py`, `scripts/check_site.py`

**Знімки.** Зразок, без ключів. Кроки 1, 2, 5, 6 і 7 знімаються зі станів, підготовлених прямо в сховищі знімального сервера. Крок 3 потребує живого каталогу: на сайті його описано текстом, без знімка.

- [ ] **Step 1:** Написати сторінки uk і en. Зміст: що робить майстер; як створити ключ OpenRouter і поповнити рахунок (посилання на сторінки OpenRouter); три комплекти й ціни словами; бюджет $5/$1; рейтинг і згода; що робити з 402.
- [ ] **Step 2:** Зробити знімки: `python scripts/capture_screenshots.py --work-dir C:\tmp\scratch\shots-welcome`. Переглянути кожен знімок на приватні дані.
- [ ] **Step 3:** `SKILL.md`: перед ручним налаштуванням — «Найпростіше: «Налаштувати моделі» у верхній панелі Obscura відкриває майстер».
- [ ] **Step 4:** `python scripts/check_site.py --rehash first-run`, те саме для кожного зміненого slug. Потім `python -m pytest tests/test_docs_site.py tests/test_capture_screenshots.py tests/test_skill_bundles.py tests/test_codex_skills.py -q` і `check_docs.py` → PASS.
- [ ] **Step 5: Commit** `docs(site): перший запуск і майстер налаштування моделей`.

### Завершення

- [ ] `PYTHONUTF8=1 PYTHONIOENCODING=utf-8 C:\Projects\text-generator\.venv\Scripts\python.exe scripts/verify.py` для кожного PR → коміт і passed/failed/errors/skipped в опис PR. Playwright `welcome` (desktop і mobile) → результат в опис PR окремим рядком.
- [ ] Ручна процедура (`docs/verification/manual.md#welcome-live`): живий прогін майстра з ключем власника на зразку.
  - Записати верхню межу й фактичну витрату кроку 6.
  - Записати текст збою за порожнього рахунку (звірка розпізнавання 402) і вигляд кроку 3 з живим каталогом.
  - Причина ручної процедури: потрібні ключ і гроші власника.
- [ ] Наскрізне рев'ю кожного PR, знахідки в журнал.
- [ ] PR на `main` (останній PR серії — без `Closes`, якщо issue немає).
- [ ] Синхронізація основної теки за AGENTS.md.
- [ ] Видалити junction-и `.venv` і `frontend\node_modules` із worktree.
