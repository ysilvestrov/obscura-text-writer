# Конспект сцени — план обв’язки

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Довести режим «Конспект» до користувача: Стиліст «лише помилки», пакетні запуски, Ghost Mode по абзацу, MCP, інтерфейс і сайт поверх ядра SCENE-OUTLINE.

**Architecture:** Ядро (PR #389) уже дає `draft_form`, `Scene.outline_mode`, `outline_mode_after`, `is_outline`, `draft_variant` і серверні відмови. Обв’язка лише читає ці поля: одна функція перевизначення налаштувань Стиліста, одна функція рішення для пакетного запуску, параметр порогу блоків Ghost Mode, нові поля в API й інтерфейс над ними. Нових полів даних немає.

**Tech Stack:** Python 3.12, FastAPI, pydantic, SQLite; ванільний JS (ES-модулі) у `src/storygen/web/static`; Node-тести `tests/web/js/*.mjs`, Playwright-специфікації `tests/web/browser/*.spec.mjs`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-01-scene-outline-design.md` (§4–§8); SPEC.MD Requirement SCENE-OUTLINE.

**Розбиття на PR:** PR A — задачі 1–4 (сервер, MCP). PR B — задачі 5–6 (інтерфейс, сайт), поверх злитого PR A. Обидва — на `main`.

## Global Constraints

- Документація українською; маркери OpenSpec (`Requirement`, `Scenario`, `GIVEN`, `WHEN`, `THEN`, `SHALL`, `MUST`) англійською.
- Кожна задача оновлює SPEC.MD і `docs/verification/traceability.json` у тому самому коміті; `python scripts/check_docs.py` зелений. Нові сценарії: S03, S06, S07, S09; розширюються S01 (інтерфейс) і S08 (пункт меню).
- Сайт: змінивши `docs/site/uk/…`, оновити `docs/site/en/…` і `python scripts/check_site.py --rehash ghost-mode`.
- Репозиторій публічний: у тестах, специфікаціях і на сайті лише вигадані нейтральні приклади.
- Нові поля API не ламають старих клієнтів: усі параметри необов’язкові, типові значення дають поведінку до зміни.
- Повний pytest — інтерпретатором основної теки `C:\Projects\text-generator\.venv\Scripts\python.exe` з `PYTHONUTF8=1` (інакше тести навичок Codex падають на cp1250), у фоні. `docs/STATUS.md` не комітити.
- PR — лише на `main`.

## Review Focus

1. **Сцена в режимі конспекту зі власним промптом Стиліста** (контракт `edit/prose/1`): «лише помилки» скидає його й не падає на валідації ні в одноразовій редактурі, ні в циклі, ні в завданні чату. Тест — задача 1.
2. **`remaining` по книзі, де сцена 2 — ненаписаний конспект:** сцена 1 проходить, запуск зупиняється `needs_review` перед `brief` сцени 2, сцени 3+ не чіпає. Тест — задача 2.
3. **Продовження зупиненого запуску після того, як автор написав текст:** без окремого схвалення йде рядком «пропуск» (brief і draft пропущено, edit «лише помилки», memory). Тест — задача 2.
4. **Конспект із заголовком і дуже короткими пунктами в Ghost Mode:** кожен абзац — блок, Python і JS дають однакові межі (спільна фікстура). Тест — задача 3.
5. **Сховище браузера недоступне** (приватне вікно): кнопка з меню показує «Чернетка» й запускає звичайну чернетку без помилки. Тест — задача 5.

---

### Task 1: «Лише помилки» в режимі конспекту (S06)

**Files:**
- Create: `src/storygen/generation/outline_edit.py`
- Modify: `src/storygen/generation/context.py` (`build_context` на початку гілки `edit`; `make_context` поруч із `settings_for` ~:140)
- Modify: `SPEC.MD` (SCENE-OUTLINE, S06; примітки в EDIT-LOOP й EDIT-001), `docs/verification/traceability.json`
- Test: `tests/generation/test_outline_edit.py`

**Interfaces:**
- Consumes: `Scene.outline_mode` (ядро).
- Produces: `editor_settings_for(scene: Scene, settings: RoleSettings) -> RoleSettings` — за `scene.outline_mode` повертає `settings.model_copy(update={'edit_mode':'diff','prompt_version_id':None})`, інакше той самий об’єкт. `OUTLINE_ERRORS_ONLY_WARNING = 'Сцену пишуть із конспекту: Стиліст лише виправляє помилки, власний промпт редактури не застосовано'`.

Рішення плану: виклик у `make_context` (для `stage=='edit'`) покриває й `editor_loop.context()`, і `editor_loop.readiness`, бо обидва йдуть через `make_context`; виклик на початку `build_context('edit')` потрібен, бо від `edit_mode` залежить вибір гілки. Функція ідемпотентна. Попередження додається в `make_context`, лише коли перевизначення щось змінило. `readiness.preview` і далі валідує промпт ролі як конфігурацію (роль спільна для сцен); перевизначення діє вже в контексті.

- [ ] **Step 1: Failing tests** у `tests/generation/test_outline_edit.py`:
  - `test_editor_settings_for_outline_mode` — `outline_mode=True`: `edit_mode=='diff'`, `prompt_version_id is None`; `False` → той самий об’єкт.
  - `test_single_edit_in_outline_mode_is_errors_only` (параметризовано `patches`, `prose`): сцена з `outline_mode=True` і авторською чернеткою (Ghost-текст) → `build_context(..., 'edit', role)` має `settings.edit_mode=='diff'`, `OUTLINE_ERRORS_ONLY_WARNING` у `context_warnings`; `execute_stage` з фейковим шлюзом закінчується спробою `needs_review`, голова прози не змінюється.
  - `test_custom_editor_prompt_dropped_in_outline_mode` — власний промпт `edit/prose/1` на ролі: контекст будується, `custom.id not in input_refs`.
  - `test_edit_loop_in_outline_mode_uses_diff` — `editor_loop.context(...)` → `settings.edit_mode=='diff'`.
  - `test_chat_stage_task_in_outline_mode` — `stage_task(repo, scene.id, 'edit')['result_format']=='diff'`.
  - `test_plain_scene_edit_unchanged` — сцена без режиму: `context.settings` дорівнює переданим налаштуванням (`patches` лишається `patches`), `OUTLINE_ERRORS_ONLY_WARNING` немає в `context_warnings`.
- [ ] **Step 2:** `pytest tests/generation/test_outline_edit.py -q` → FAIL (`ModuleNotFoundError: outline_edit`).
- [ ] **Step 3:** Реалізувати `outline_edit.py` і два виклики в `context.py`.
- [ ] **Step 4:** Ті самі тести → PASS; плюс `tests/generation/test_editor_loop*.py tests/generation/test_stages*.py -q` зелені.
- [ ] **Step 5:** SPEC: технічний опис («лише помилки»), Scenario S06 (GIVEN сцена в режимі конспекту з авторським текстом; WHEN будь-яка редактура — одноразова, цикл, пакетна, завдання чату; THEN SHALL diff з вбудованим промптом, перегляд правок, попередження в контексті); примітки в EDIT-LOOP і EDIT-001; traceability S06.
- [ ] **Step 6: Commit** `feat(outline): Стиліст «лише помилки» в режимі конспекту`

### Task 2: Пакетний запуск — зупинка й пропуск (S07)

**Files:**
- Create: `src/storygen/generation/outline_batch.py`
- Modify: `src/storygen/generation/worker.py` (цикл задач, перед `build_context` для `stage=='brief'` у `scene`/`remaining`, ~:725)
- Modify: `src/storygen/generation/readiness.py` (`preview` для `scene`/`remaining`; перевірка продовження ~:285)
- Modify: `SPEC.MD` (SCENE-OUTLINE S07; PIPE-001), traceability
- Test: `tests/generation/test_outline_batch.py`

**Interfaces:**
- Consumes: `is_outline`, `Scene.outline_mode`; Task 1 (edit сам стає «лише помилки»).
- Produces: `batch_decision(repo, scene) -> Literal['run','skip','stop_outline','stop_stale']`; `OUTLINE_BATCH_STOP = 'Напишіть сцену в Ghost Mode з конспекту'`; `AUTHOR_TEXT_STALE_STOP = 'Текст автора застарів після змін попередніх сцен — перегляньте й збережіть його'`.

Таблиця рішень (спека §4.2), порядок перевірки:

| Умова | Рішення |
|---|---|
| голова чернетки — конспект | `stop_outline` |
| `outline_mode` і голова чернетки `stale` | `stop_stale` |
| `outline_mode` | `skip` |
| інакше | `run` |

Рішення плану: «текст автора» — голова чернетки, бо саме її читає edit; голова прози не перевіряється. Зупинка — як `MergeRequired` у `worker.py`: `state='needs_review'`, `error=<повідомлення>`, подія `state` з `scene_id`; курсор лишається на `brief` сцени, тож продовження знову питає `batch_decision`. Пропуск: курсор переходить через задачі `brief` і `draft` цієї сцени, подія `reused` з `{'stage', 'scene_id', 'outline_mode': True}`. `readiness.preview`: зупинка першої сцени запуску → `ready=False`, `reason=<повідомлення>`; зупинка пізнішої сцени → попередження «Запуск зупиниться перед сценою N: …»; пропуск → `calls` менше на 2 за сцену й попередження «Сцена N: текст автора — завдання й чернетку пропущено».

- [ ] **Step 1: Failing tests** у `tests/generation/test_outline_batch.py`:
  - `test_batch_decision_table` — чотири рядки таблиці на вигаданих сценах.
  - `test_remaining_stops_before_unwritten_outline` — три сцени, друга з головою-конспектом, фейкові шлюзи: сцена 1 завершена, запуск `needs_review` з `OUTLINE_BATCH_STOP`, жодної спроби для сцен 2–3.
  - `test_resume_after_author_text_skips_brief_and_draft` — після зупинки автор зберігає Ghost-текст над конспектом; продовження: події `reused` для brief/draft сцени 2, спроба edit з `edit_mode=='diff'` (`needs_review`, як у Task 1).
  - `test_stale_author_text_stops` — голова чернетки в режимі конспекту позначена застарілою → `AUTHOR_TEXT_STALE_STOP`.
  - `test_readiness_reports_stops_and_skips` — `preview` для `remaining`: зупинка першої сцени → `ready False`; пізніша — попередження; пропуск — `calls` на 2 менше.
  - `test_stage_mode_ignores_batch_decision` — `mode='stage'`, `stage='draft'` у сцені з режимом конспекту запускається як звичайно.
- [ ] **Step 2:** → FAIL (`ModuleNotFoundError: outline_batch`).
- [ ] **Step 3:** Реалізувати `outline_batch.py`, виклик у `worker.py`, звіт у `readiness.py`.
- [ ] **Step 4:** → PASS; плюс `tests/generation/test_worker*.py tests/generation/test_readiness*.py tests/generation/test_scene_pipeline.py -q` зелені.
- [ ] **Step 5:** SPEC S07 (дві зупинки, пропуск, продовження без окремого схвалення, звіт readiness) і рядок у PIPE-001; traceability S07.
- [ ] **Step 6: Commit** `feat(outline): пакетний запуск зупиняється перед конспектом і пропускає написане`

### Task 3: Ghost Mode з конспекту — блок на абзац (S03)

**Files:**
- Modify: `src/storygen/authoring/ghost.py:44` (`ghost_blocks`), `:99-113` (`save_ghost_rewrite`)
- Modify: `src/storygen/domain.py:244` (`GhostRewriteStats.min_block_chars`: `ge=0`)
- Modify: `src/storygen/web/static/ghost-blocks.js:34` (`ghostBlocks`), `ghost-mode.js` (передати поріг за `draft_form` джерела)
- Modify: `tests/fixtures/ghost_blocks.json` (нові випадки з `min_chars: 0`)
- Modify: `SPEC.MD` (S03, GHOST-REWRITE), traceability
- Test: `tests/authoring/test_ghost.py`, `tests/web/js/ghost_blocks.mjs`

**Interfaces:**
- Produces: `ghost_blocks(text: str, min_chars: int = GHOST_MIN_BLOCK_CHARS) -> list[GhostBlock]`; JS `ghostBlocks(source, minChars=GHOST_MIN_BLOCK_CHARS)`. Випадок фікстури отримує необов’язкове поле `min_chars` (відсутнє = 160).

Рішення плану: `save_ghost_rewrite` бере `min_chars=0`, коли `is_outline(source)`, і пише це значення в `min_block_chars`. `ghost-mode.js` бере `draft_form` з відповіді `/api/versions/{id}` (поле вже там для конспекту).

- [ ] **Step 1: Failing tests:** у фікстуру — вигаданий конспект із заголовком `# …`, трьома короткими пунктами й порожніми рядками, `min_chars: 0`, очікувано блок на кожен абзац; `test_ghost_vectors` (Python) і `ghost_blocks.mjs` (Node) читають `min_chars`; `test_outline_source_records_zero_min_chars` — `save_ghost_rewrite` над конспектом → `stats.min_block_chars==0`, над прозою → 160.
- [ ] **Step 2:** `pytest tests/authoring/test_ghost.py -q` і `node tests/web/js/ghost_blocks.mjs` → FAIL (параметр не приймається / межі інші).
- [ ] **Step 3:** Реалізувати параметр у Python і JS, `ge=0`, поріг у `save_ghost_rewrite` і `ghost-mode.js`.
- [ ] **Step 4:** → PASS; старі випадки фікстури без змін.
- [ ] **Step 5:** SPEC S03 (GIVEN конспект; WHEN Ghost Mode; THEN SHALL блок на абзац, підглядання звичайне, `min_block_chars=0`, `overlap_4gram` як досі) і рядок у GHOST-REWRITE; traceability S03 (Python і Node).
- [ ] **Step 6: Commit** `feat(outline): Ghost Mode з конспекту — блок на абзац`

### Task 4: API — MCP і готовність запуску (S09, серверна частина S01)

**Files:**
- Modify: `src/storygen/web/routes_runs.py:59-63` (`readiness`: `draft_variant`), coordinator `readiness(...)` (передає в `RunRequest`)
- Modify: `src/storygen/mcp/bridge.py:1365` (`start_run`: `draft_variant`), `:485` (`get_scene_text`: `draft_form`, `outline_mode`)
- Modify: `SPEC.MD` (S09, MCP-BRIDGE; S01 — маршрут готовності), traceability
- Test: `tests/mcp/test_outline_bridge.py`, `tests/web/test_outline_readiness_route.py`

**Interfaces:**
- Produces: `GET /api/stories/{id}/readiness?draft_variant=outline` (необов’язковий, `Literal['prose','outline']`); MCP `start_run(..., draft_variant: str | None = None)` — лише з `action='draft'`, інакше помилка «Варіант конспекту — лише для етапу чернетки»; `get_scene_text` додає `'draft_form'` (для `material='draft'`) і `'outline_mode'`.

- [ ] **Step 1: Failing tests:**
  - `test_readiness_route_passes_draft_variant` — з `draft_variant=outline` і власним промптом прози в попередженнях є рядок про конспект; без параметра — немає.
  - `test_start_run_outline_preview_and_run` — перегляд без `confirm` показує попередження конспекту, запуск із `confirm=True` створює run з `request.draft_variant=='outline'`.
  - `test_start_run_variant_only_for_draft` — `action='edit'` з варіантом → помилка.
  - `test_get_scene_text_shows_outline` — голова-конспект: `draft_form=='outline'`, `outline_mode is True`.
  - `test_chat_save_over_outline_resets_mode` — твір переведено в «chat», `save_draft` → `draft_form is None`, `outline_mode is False`.
  - `test_outline_refused_in_chat_and_author_modes` — `start_run(draft, draft_variant='outline')` у «chat» і «Пишу сам» відхиляється тією самою відмовою, що й звичайна чернетка.
- [ ] **Step 2:** → FAIL (невідомий параметр / відсутні поля).
- [ ] **Step 3:** Реалізувати параметри й поля; докстрінг `start_run` описує варіант одним реченням.
- [ ] **Step 4:** → PASS; `tests/mcp -q` і `tests/web/test_bridge_run_routes.py -q` зелені.
- [ ] **Step 5:** SPEC S09 і MCP-BRIDGE; S01 — маршрут готовності; traceability S09.
- [ ] **Step 6: Commit** `feat(outline): варіант конспекту в MCP і маршруті готовності`

**Після задачі 4:** повний pytest у фоні, `scripts/verify.py`, PR A на `main`.

### Task 5: Інтерфейс (S01, S08, R20-WORKSPACE)

**Files:**
- Modify: шаблон робочого простору (основна дія кроку «Завдання») — кнопка з меню
- Modify: `src/storygen/web/static/workspace-state.js:18-19` (дія `brief` із `draft_variant`), `runs.js:206` (`start`), `:105-111` (`loadReadinessNow`: параметр), `workspace-route.js` (основна дія й приховування для голови-конспекту), `versions.js` (позначка й пункт «Це вже мій текст»), список сцен (статус «конспект»), `i18n.json` (uk/en)
- Modify: `SPEC.MD` (S01 інтерфейс, S08 пункт меню, R20-WORKSPACE), traceability
- Test: `tests/web/browser/scene-outline.spec.mjs`, `tests/web/test_outline_ui.py`

**Interfaces:**
- Consumes: Task 4 (`draft_variant` у готовності), ядро (`POST …/draft/unmark-outline`, `draft_form` у версіях, `outline_mode` у сцені).
- Produces: ключ сховища `obscura.draftVariant.<sceneId>` (`'prose'|'outline'`, читання/запис у `try/catch`, без значення — `'prose'`); ключі i18n `outline.variant_draft` «Чернетка», `outline.variant_outline` «Конспект», `outline.save_and_write` «Зберегти й написати конспект», `outline.badge` «Конспект», `outline.open_ghost` «Відкрити Ghost Mode», `outline.unmark` «Це вже мій текст», `outline.unmark_confirm` «Зняти позначку конспекту? Текст стане звичайною чернеткою автора», `outline.status` «конспект» (en — відповідники).

Рішення плану: доступність меню — як у `story-menu.js` (кнопка `aria-haspopup`, `aria-expanded`, Escape закриває, стрілки переміщують фокус). Приховування «Взяти як прозу» й редактури — лише коли голова чернетки є конспектом; у режимі конспекту з авторським текстом редактура видима (вона «лише помилки», Task 1).

- [ ] **Step 1: Failing tests:** `scene-outline.spec.mjs` (сервер стенда без моделей, як інші специфікації):
  - вибір «Конспект» у меню змінює ярлик основної дії й запит запуску має `draft_variant: 'outline'`, готовність — `draft_variant=outline`;
  - вибір пам’ятається для сцени після перезавантаження; зі сховищем, що кидає виняток, — «Чернетка» й звичайний запуск;
  - голова-конспект: позначка «Конспект», основна дія «Відкрити Ghost Mode», `#workspace-use-draft` і редактура приховані;
  - «Це вже мій текст» після підтвердження викликає `unmark-outline`, позначка зникає.
  `tests/web/test_outline_ui.py`: ключі `outline.*` є в uk і en; шаблон містить кнопку з меню.
- [ ] **Step 2:** `pnpm --dir frontend exec playwright test scene-outline.spec.mjs` і `pytest tests/web/test_outline_ui.py -q` → FAIL.
- [ ] **Step 3:** Реалізувати розмітку, стан, запуск, відображення конспекту й пункт меню.
- [ ] **Step 4:** → PASS; `tests/web -q` зелені; інші специфікації робочого простору (`author-mode.spec.mjs`, `brief-form.spec.mjs`) зелені.
- [ ] **Step 5:** SPEC: S01 (кнопка з меню, пам’ять вибору), S08 (пункт меню), R20-WORKSPACE (основна дія для голови-конспекту); traceability.
- [ ] **Step 6: Commit** `feat(outline): кнопка «Чернетка / Конспект» і робота з конспектом в інтерфейсі`

### Task 6: Сайт і завершення

**Files:**
- Modify: `docs/site/uk/ghost-mode.md`, `docs/site/en/ghost-mode.md` (розділ «Писати з конспекту» / "Writing from an outline")
- Modify: `docs/site/site.json` (через `check_site.py --rehash ghost-mode`)

Рішення плану: розділ текстовий, без нового знімка екрана (знімок — лише з нейтральним вигаданим твором, якщо власник попросить). Зміст: як вибрати «Конспект», що робить Белетрист (пункти без готових речень, кількість від обсягу сцени), письмо в Ghost Mode блок за блоком, «Це вже мій текст», чому Стиліст лише виправляє помилки, як поводиться «Написати всю сцену / решту».

- [ ] **Step 1:** Написати розділ uk і en.
- [ ] **Step 2:** `python scripts/check_site.py --rehash ghost-mode`, `python scripts/check_docs.py` → зелені.
- [ ] **Step 3:** Повний pytest у фоні, `scripts/verify.py`; результат — в опис PR B.
- [ ] **Step 4: Commit** `docs(site): писати з конспекту (uk/en)`; PR B на `main` з `Closes` для issue, якщо його заведено.
