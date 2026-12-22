# Літературний редактор, PR 1: перевірка однієї сцени — план основи

> **Для агентів:** обов'язковий підскіл — superpowers:executing-plans. Кроки — чекбокси (`- [ ]`).

**Мета:** роль «Літературний редактор» читає сцену разом з усіма попередніми й лишає зауваги коментарями чернетки.

**Архітектура:** чисті модулі (робочий текст, розбір відповіді, прив'язка) окремо від запису й запуску. Запис — одна транзакція поверх `save_draft_with_comments`. Запуск — режим `literary` зі своїм циклом, зразок — `place_setting`; діалог — зразок `fact-run.js`.

**Стек:** Python/Pydantic/SQLite, ванільні ES-модулі, pytest, Node-тести через pytest, Playwright.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-22-literary-editor-design.md` (затверджено 2026-12-22).

**Нарізка:** PR 1 із трьох (§11 спеки). Обв'язка — окремі плани після наскрізного рев'ю цієї основи: PR 2 (повтори, книга, «Вся книга за раз», огляд), PR 3 (MCP).

**Виконання:** inline (`executing-plans`): кожна задача стоїть на типах попередньої; незалежне рев'ю всієї гілки — перед PR.

## Що свідомо лишається для PR 2

- `kind='repeat'`, `literary_scope='repeats'`, `literary_overview`, `scene_id=None`: схема позначок уже їх описує, а `RunRequest` у PR 1 приймає лише сцену й `literary_scope='all'`.
- Прибирання зауваг сцени X **з інших сцен** (§6, перший рядок таблиці): у PR 1 запуск пише лише в X, тож прибирати там нічого.
- `literary_book_{uk,en}_v1.txt` і вибір способу читання в налаштуваннях: поле `literary_reading` з'являється разом зі способом «Вся книга за раз», щоб не показувати перемикача, який нічого не робить.

## Global Constraints

- Назви: `literary` — «Літературний редактор» / «Literary editor». Роль шоста, остання в `ROLES`.
- Похідна роль: провайдер і температура Белетриста без `low_rating_variant`; `context_tokens` — вікно каталогу або Белетриста; `max_output_tokens = min(32768, межа виводу моделі, context_tokens // 2)`; `max_input_chars = max(500000, Белетрист)`.
- Відповідь: `{notes: [{title ≤ 200, comment ≤ 4000, quotes: [{scene, text ≤ 2000}] 1–8}] ≤ 400}`. Порожній список чинний. Автоматичного повтору немає.
- Коментар: `Літературний редактор: {title}`, новий рядок, пояснення; інші цитати — `Порівняйте: сцена 5 — „…“`, до 200 символів кожна. Розділювач частин — рядок `———`.
- Редактор ніколи не пише в загальний коментар і не змінює прози. Коментарі автора ніколи не відкидаються.
- Нові поля `VersionRef`, `Comment`, `CommentSet`, `RunRequest` не серіалізуються, поки порожні.
- Тексти інтерфейсу — `uk` і `en` в `i18n.json`; повідомлення сервера проходять через каталог локалізації, як сусідні.
- Повний гейт `detent.json` — один на машину, звичайною командою (черга — хук).

## Review Focus

1. Автор зберіг чернетку, поки модель думала: нічого не записано, текст зауваг лишився у спробі, підсумок каже «сцену змінено під час перевірки». Тест — задача 4.
2. Проза з CRLF, `\*`, `&nbsp;` чи курсивом усередині цитати: межі коментаря потрапляють у текст, `validate_comment_set` приймає. Тест — задача 3.
3. Автор змінив текст позначеного коментаря й зберіг: повторна перевірка його не чіпає. Тест — задача 3.
4. У сцені є чернетка, старша за прозу, з десятками коментарів автора: після перевірки всі вони в новій чернетці. Тест — задача 3.
5. Модель назвала номер сцени, якої немає, або 0: цитата шукається в інших сценах запиту, запуск не падає. Тест — задача 3.

---

### Task 1: Роль і похідні налаштування

**Files:**
- Create: `src/storygen/generation/literary_settings.py`, `src/storygen/generation/prompts/literary_{uk,en}_v1.txt` (тека й формат — як у `audit_prose`), `tests/generation/test_literary_settings.py`
- Modify: `roles.py`, `static/roles.js`, `domain.py` (`PromptContract.stage`), `prompt_contracts.py`, `language.py`, `generation/prompts.py`, `providers/policy.py`, `authoring/blueprints.py`, `role_profiles.py`, `storage/role_profile_store.py`, `application/workspace_bench.py`, `billing/stale_refresh.py`, `web/routes_settings.py`, `mcp/bridge.py`, `static/{settings,settings-workspace,role-profiles,workspace-navigation}.js`, `templates/settings.html`, `i18n.json`
- Test: `tests/test_roles.py`, `tests/test_role_profiles_auditor.py`

**Interfaces (Produces):**
- `ModelLimits(context_tokens: int | None, max_output_tokens: int | None)`
- `resolve_literary(roles: dict[str, RoleSettings], limits: ModelLimits | None = None) -> RoleSettings | None`
- `literary_role(repo, story_id: str) -> RoleSettings | None` — читає ролі й збережені межі, без мережі.
- `refresh_model_limits(repo, provider: ProviderSettings, client_factory) -> None` — читає каталог, зберігає межі в `app_settings['model_limits:<provider>:<model>']`; збій мовчки лишає попереднє. Кличуть лише маршрути перегляду й налаштувань.
- `NO_ROLE = 'Роль не налаштовано: Літературний редактор'`

- [ ] Тести `test_literary_settings.py`:

```python
def writer(**k): return RoleSettings(provider=ProviderSettings(provider='openrouter', model='z/glm'), temperature=0.6, **k)

def test_derived_role_takes_the_writer_with_its_own_limits():
    got = resolve_literary({'writer': writer()}, ModelLimits(200_000, 131_072))
    assert (got.provider.model, got.temperature) == ('z/glm', 0.6)
    assert (got.context_tokens, got.max_output_tokens, got.max_input_chars) == (200_000, 32_768, 500_000)

def test_unknown_window_falls_back_to_the_writer():
    got = resolve_literary({'writer': writer()}, None)
    assert (got.context_tokens, got.max_output_tokens) == (16_384, 8_192)

def test_small_output_cap_and_larger_writer_input_win():
    got = resolve_literary({'writer': writer(max_input_chars=900_000)}, ModelLimits(128_000, 16_000))
    assert (got.max_output_tokens, got.max_input_chars) == (16_000, 900_000)

def test_low_rating_variant_and_custom_prompt_are_not_borrowed(): ...   # low_rating_variant is None, prompt_version_id is None
def test_own_row_wins_and_no_writer_means_no_role(): ...
def test_shared_provider_skips_a_derived_literary_editor(tmp_path): ...  # 'literary' not in rows; з власним рядком — оновлено
def test_failed_catalog_read_keeps_the_stored_limits(tmp_path): ...
```

- [ ] `test_roles.py`: `ROLES[4]=='auditor'`, `ROLES[-1]=='literary'`, `ROLE_STAGE['literary']=='literary'`, `ROLE_STAGES['literary']==('literary',)`.
- [ ] Пресети: без Літературного редактора схема й документ ті самі, що тепер (1/2/3); з його рядком — схема 4, Ревізор у ній необов'язковий; схема 3 без Ревізора відхиляється; застосування схеми 1–3 не чіпає рядка `literary`.
- [ ] API налаштувань: похідна роль повертається з `derived: true`, власний промпт зберігається з контрактом `literary/json/1`; міст ховає похідну роль так само, як похідного Ревізора.
- [ ] Запустити — падає; реалізувати; `python -m pytest tests/test_roles.py tests/test_role_profiles_auditor.py tests/generation/test_literary_settings.py tests/authoring tests/onboarding tests/mcp tests/web -q -n auto` — зелено.
- [ ] Коміт `feat(literary): роль «Літературний редактор» з похідними налаштуваннями`.

Промпт — вказівка проби (§1.1) без згадки жанру й мови конкретної книги; додати: зауваги писати мовою твору; не повторювати відхилених; перевіряти лише останню сцену, попередні — для зіставлення; номер сцени — з заголовка.

### Task 2: Робочий текст, запит і розбір відповіді

**Files:**
- Create: `src/storygen/generation/literary_material.py`, `literary_context.py`, `literary_output.py`; `tests/generation/test_literary_{material,context,output}.py`
- Modify: `providers/requests.py` (схема), `generation/broken_text.py` (`REJECT`), `generation/stages.py` (збій і завершення етапу), `providers/policy.py` (`MULTI_SCENE_STAGES`)

**Interfaces (Produces):**
- `WorkingText(scene_id, number: int, title: str, head: Literal['draft','prose'], version_id, content_format, source: str)`; `number = position + 1`.
- `working_text(view, scene, source: Literal['draft','prose'] | None = None) -> WorkingText | None`; `skip_reason(view, scene, source=None) -> str | None`: `OUTLINE = 'Чинна чернетка — конспект'`, `NO_TEXT = 'Сцена не має тексту'`, `PENDING = 'Спершу вирішіть пропозицію правок цієї сцени'`.
- `build_literary_context(repo, scene_id, settings, *, source=None, view=None) -> ContextBundle`; `fragments`: `literary_texts` (JSON `[[scene_id, number, version_id]]`), `literary_dropped` (кількість вилучених), `literary_target` (scene_id).
- `LiteraryNote`, `LiteraryQuote`, `LiteraryResponse`; `parse_literary(raw: str) -> LiteraryResponse`.
- Завершена спроба: `attempt.context['literary_response']`; збій: `attempt.context['literary_failure'] = {category, message}`.

- [ ] Матеріал: пізніша з голів; рівний час — проза; явний вибір; новіший конспект → `OUTLINE`, старіший поступається прозі; попередня сцена з конспектом дає прозу або нічого; кошик не рахується; `needs_review` правок, переписування й імпорту → `PENDING`.
- [ ] Запит: порядок «попередні → відхилені → сцена для перевірки», початок запиту сцени 3 збігається з початком запиту сцени 4 до другої сцени включно; не вміщується → зникають найдавніші сцени цілком, на їх місці проєкція пам'яті станом на останню вилучену або рядок «Пропущено сцен: N»; сама сцена завелика → `ContextOverflow`; рейтинг запиту — найвищий із рейтингів усіх сцен запиту.
- [ ] Розбір: порожній список чинний; огорожа ```` ```json ````; 401 заувага, 9 цитат, порожня цитата, обірваний JSON — `ValueError`.
- [ ] Етап: обірвана відповідь (`finish_reason='length'`) → `failed`, `category='output_limit'`; відмова → `refusal_*` і запис у політиці моделей; у режимі «Пишу сам» етап дозволено.
- [ ] Коміт `feat(literary): запит по сценах і розбір зауваг`.

### Task 3: Прив'язка, позначки, запис і відхилення

**Files:**
- Create: `src/storygen/authoring/literary_notes.py` (чисте), `src/storygen/storage/literary_store.py`; `tests/authoring/test_literary_notes.py`, `tests/storage/test_literary_store.py`
- Modify: `authoring/comments.py`, `domain.py` (`VersionRef.literary_copy_of`), `storage/{comment_store,rewrite_store,comment_checks,integrity,repository}.py`, `web/routes_versions.py`

**Interfaces (Produces):**
- `NoteMark(kind, key, quote, title, origin_scene_id, reading)`; `DismissedNote(kind, key, quote, title)`; `Comment.marks: list[NoteMark]`; `CommentSet.dismissed: list[DismissedNote]`. `InputComment` позначок не має: прислане клієнтом поле відкидається, а не дає 422.
- `quote_key(quote: str) -> str` — SHA-256 згорнутої цитати.
- `place_notes(target: WorkingText, texts: list[WorkingText], notes: list[LiteraryNote], author: list[Comment], dismissed: list[DismissedNote], general: str) -> Placement(comments: list[Comment], unplaced: list[Unplaced], dropped: int)`; `Unplaced(title, comment, quotes, reason: Literal['not_found','occupied','dismissed','source_changed'])`.
- `apply_review(repo, target: WorkingText, texts, notes, *, scene_revision, head_ids: dict, comments_revision) -> ReviewResult(scene, version_id, placed: int, unplaced, dropped, created_draft: bool)`; розбіжність — `RevisionConflict('Сцену змінено під час перевірки')`.
- `save_draft_with_comments(..., literary=None, author_save=False)`: `literary` несе позначки, нову чернетку-копію й перевірку голови `prose` у транзакції; `author_save=True` передає лише `POST …/draft` без позначки моста.

Рішення, яких не видно з підписів:
- Згортання — один знак на один: `«»„“”"` → `"`, `’ʼ‘'` + зворотний апостроф → `'`, `–—−‑` → `-`, нерозривні й вузькі пробіли та перенос рядка → пробіл. Крапки `…` не чіпаємо: вони змінили б довжину. Пошук іде в видимому тексті одного абзацу; межі повертаються через `Paragraph.source_units`. Непрозорі абзаци не коментуються.
- Цитата через абзац: береться частина до першого переносу абзацу.
- Об'єднання — за діапазонами зауваг, що перетинаються: діапазон — об'єднання, частини в порядку зауваг. Частина з номером `i` належить позначці `i`; кількість частин тексту після поділу за `\n———\n` мусить дорівнювати кількості позначок, інакше коментар вважається авторським.
- «Автор змінив текст» — `instruction` відрізняється від попередньої ревізії з тим самим `id`; тоді позначки зникають.

- [ ] Прив'язка (`test_literary_notes.py`): лапки й апострофи різних видів; `**жир**`, `\*`, `&amp;`, CRLF; два входження й дві зауваги → перше й друге; неіснуючий номер сцени й 0; збіг лише в одній іншій сцені; збіг у двох інших → `not_found`; цитата через абзац.
- [ ] Тексти: точний текст коментаря з «Порівняйте»; цитата понад 200 символів обрізана з `…`; дві зауваги до однієї цитати → один коментар, дві позначки, `———`.
- [ ] Перетин з автором: лишається найдовша вільна частина; вільної немає → `occupied`; коментар автора незмінний.
- [ ] Межі: 98 авторських + 5 зауваг → 100 коментарів, `dropped == 3`; сума 50 000 і 8 000 на об'єднаний коментар — так само.
- [ ] Запис: чернетка новіша → нова ревізія без нової версії; проза новіша → нова чернетка з тими самими байтами, форматом і SHA, `literary_copy_of` = версія прози, `draft_form is None`; нуль зауваг і нічого прибирати → ні версії, ні ревізії; `material_status` усіх сцен до й після однаковий; нерозв'язана пропозиція, змінена голова прози, змінена ревізія коментарів → `RevisionConflict`, запису й файлу-сироти немає.
- [ ] Перенос коментарів автора в копію: одне входження → `valid`; два або жодного → `needs_review` з `origin.version_id` старої чернетки.
- [ ] Повторна перевірка: старі `note` з `origin_scene_id` цієї сцени замінено; змінений автором текст лишився; об'єднаний коментар втратив лише свою частину; заувага з походженням іншої сцени лишилася.
- [ ] Відхилення: ручне збереження без позначеного коментаря й з тією самою цитатою → запис; цитату змінено → немає; збереження мостом, переписування, імпорт редакції — нових записів немає, наявні перенесено; 301 запис зберігся; запис зникає разом із цитатою; усі цитати зауваги відхилено → `dismissed` у підсумку.
- [ ] Процитована інша сцена змінилася після запиту → `source_changed`, коментаря немає.
- [ ] fsck: `literary_copy_of` на чужу сцену, на неіснуючу версію чи з іншим SHA — помилка; старий `CommentSet` без нових полів серіалізується байт у байт як раніше.
- [ ] Коміт `feat(literary): зауваги коментарями чернетки, відхилені зауваги`.

### Task 4: Запуск, діалог, специфікація

**Files:**
- Create: `src/storygen/generation/literary_plan.py`, `literary_run.py`, `src/storygen/web/routes_literary.py`, `static/literary-run.js`, `docs/spec-sections/LITERARY-EDITOR.md`; `tests/generation/test_literary_{plan,run}.py`, `tests/web/test_literary_api.py`, `tests/web/js/literary_run.mjs`, `tests/web/browser/literary-editor.spec.mjs`
- Modify: `run_models.py`, `writing_mode.py`, `generation/{worker,readiness,run_progress}.py`, `web/{app,localization}.py`, `static/{run-progress,run-summary,run-readiness,runs,story-menu}.js`, `templates/story.html`, `i18n.json`; розділи MODEL-001, R23-COMMENTS, R23-SAVE, ROLE-PROFILES, WRITING-MODE; зміст `SPEC.MD`, матриця трасування

**Interfaces:**
- `RunRequest`: `mode='literary'`, `scene_id` обов'язковий, `literary_scope: 'all' | None`, `literary_source: 'draft'|'prose'|None`, `literary_plan_fingerprint` обов'язковий (64 hex).
- `literary_plan(repo, request, view=None) -> dict`: `ready, reason, scenes: [{scene_id, source, dropped}], skipped: [{scene_id, reason}], model, calls, cost: {total_usd, typical_usd, reason}, plan_fingerprint`. Верхня вартість — формула резерву (`body_bytes + 256` входу, `max_output_tokens` виходу); звичайна — оцінка входу й 20 000 виходу, не більше за межу. Відбиток: робочі версії всіх сцен запиту, ревізія коментарів, виконавець, тариф, ліміт бюджету.
- `GET /api/stories/{id}/literary-review/preview?scene_id=&scope=all&source=`: спершу `refresh_model_limits` і `refresh_for_request`.
- `execute(coordinator, run_id)`; checkpoint: `{pending: [scene_id], results: [{scene_id, placed, dropped, unplaced: [...], skipped: str|None}], phase: 'reading'|'done'}`.
- `installLiteraryRun({api, json, notice, refresh, document, state})`; `previewLines(plan)`, `resultLines(checkpoint)` — чисті.

Рішення:
- Контекст збирається в запуску наново; якщо робочі версії вже не ті, що в плані, сцена не перевіряється й виклику немає.
- Збій відповіді (`protocol`, `output_limit`, `empty_output`, `degenerate_output`) і `RevisionConflict` — рядок підсумку, запуск `completed`. Провайдер, бюджет, політика — `failed`, сцена лишається в `pending`, відновлення питає знову.
- Кнопка — у меню твору поруч із «Перевіркою фактів», діє на відкриту сцену. Незбережене (`state.dirty || state.saving`) → кнопка запуску неактивна з причиною в діалозі. Після завершення — підсумок у рядку запуску з посиланням `?scene={id}&material=draft`.

- [ ] План: без ролі, без тексту, з `PENDING`, без ліміту бюджету (хмара) → `ready=False` з точним `reason`; локальна модель без USD; відбиток змінюється від правки попередньої сцени й не змінюється від сторонньої.
- [ ] Запуск: успіх; порожній список; невідповідна відповідь; сцена змінилася під час виклику (нічого не записано, `literary_response` у спробі є); збій провайдера → відновлення; скасування під час виклику; застарілий відбиток → 409 без виклику; другий активний запуск → 409; твір «Пишу сам» дозволено; рестарт процесу посередині.
- [ ] `test_every_run_mode_has_a_prose_decision` — `'literary': False`.
- [ ] Node: рядки перегляду (вартість, вилучені сцени, пропущена сцена) і підсумку (усі чотири причини `unplaced`).
- [ ] Браузер: відкрити діалог, побачити вартість, запустити з тестовим шлюзом, перейти в чернетку, видалити заувагу, зберегти, запустити знову — заувага не повернулася; незбережене блокує запуск; 390 px без горизонтальної прокрутки; клавіатура й повернення фокуса.
- [ ] Специфікація: вимоги `LITERARY-EDITOR-S01…` з наявними тестами в матриці; `python scripts/check_docs.py` — «узгоджені».
- [ ] Повний гейт — нуль падінь. Коміт `feat(literary): перевірка сцени з діалогу`.

## Після задач

- [ ] Одна справжня перевірка на **копії** бази автора: сцена 23, похідна роль. Платний виклик ≈ $0,09; дозвіл автора спитати окремо.
- [ ] Наскрізне рев'ю гілки, `detent cross-review`, перебазування, гейт, PR; рядок O-15 у `PLAN.md`.
