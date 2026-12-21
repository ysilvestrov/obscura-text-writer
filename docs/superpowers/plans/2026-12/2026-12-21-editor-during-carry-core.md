# Редактор під час переносу пам'яті: ядро

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Редактор `diff`/`patches` не чекає переносу пам'яті, а `prose` після зупиненого переносу працює за старою пам'яттю зі згодою автора.

**Architecture:** Відмова переносу в готовності стає залежною від чинного режиму редактора. Згода бере наявні `memory_review`/`memory_approval`; окремі функції в `memory/reuse.py` дають редакторові огляд і стару пам'ять. `compare_snapshot` приймає підтверджену пам'ять для `prose_edit` і не вважає чернетку застарілою лише через перенос.

**Tech Stack:** Python 3.12, pydantic, SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-21-editor-during-carry-design.md`

Обв'язка (чат, MCP, діалог і `runs.js`, тексти, розділи SPEC, сайт, браузерні тести) — окремий план після наскрізної рецензії ядра.

## Global Constraints

- Тексти, дослівно: «Дані змінилися після підтвердження пам’яті; перегляньте їх заново»; «Пам’ять попередніх сцен змінилася; запустіть редактора заново»; «Попередня пам’ять потребує авторського підтвердження». Апостроф у рядках коду — `’`, як у сусідніх.
- Режим редактора — завжди `editor_settings_for(scene, settings).edit_mode`.
- `scene`, `remaining`, `brief`, `draft`, `memory`, `rewrite` і виняток `rebuild_memory` не змінюються.
- Згоду пропонує лише код `carry_blocked`; у розпочатому запуску перед викликом звіряється лише відбиток.
- Тести: точні твердження, без умов; без `skip`, `xfail`, ретраїв. Кожен коміт — українською, з рядком `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Python: `/c/Projects/text-generator/.venv/Scripts/python`, `PYTHONIOENCODING=utf-8`, з кореня worktree. Базу `data/` власника не відкривати.

## Review Focus

- Перенос дійшов до сцени між згодою й викликом: виклику немає, текст «Дані змінилися…» (задача 3).
- Новий перенос стає в чергу під час циклу редактури, а пам'ять та сама: другий прохід виконується (задача 4).
- Перша сцена арки позаду зупинки: пам'яті для згоди немає, запуск готовий (задача 3).
- Точка злиття без придатного злиття: лишається `MergeRequired` з `reason_code=memory_merge_required` (задача 3).
- Сцена «Тільки помилки» чи з конспектом у творі з `prose`: йде через `diff` і згоди не питає (задача 2).

---

### Task 1: Свіжість чернетки й прийнята пам'ять редактора

**Files:**
- Modify: `src/storygen/storage/snapshots.py` (`compare_snapshot`)
- Test: `tests/memory/test_editor_during_carry.py` (новий; фікстури — з `tests/memory/test_memory_carry.py`: `failed_book`, `run_carries`, `new_memory`)

**Interfaces:**
- Produces: `compare_snapshot` для `scope=='draft'` не дає `source_stale` для версії `memory`, якщо `link_state(view, ref.scene_id, 'memory').reason in {'carry_pending', 'carry_failed'}`; `approved_memory` діє для `scope in {'memory', 'prose_edit'}`.

- [ ] **Step 1: Тести, що падають**
  - `test_draft_stays_fresh_while_its_memory_waits_for_the_carry`: `failed_book(tmp_path, 4)`, перенос зупинено, зв'язки «Завдання» і «Проза» сцен 2 і 3 затверджено через `decide_link(repo, id, link, 'approve', fingerprint)`; `freshness(view, draft_4).reasons == []`.
  - `test_draft_with_a_changed_input_stays_stale_behind_the_carry`: та сама книга, чернетка сцени 3; причини рівно `['selector_changed']`.
  - `test_draft_goes_stale_when_the_previous_memory_is_new`: сцені 3 записано нову пам'ять (`new_memory`); серед причин чернетки сцени 4 є `selector_changed` селектора `head/memory`.
  - `test_accepted_stale_memory_is_valid_for_a_prose_edit`: знімок `scope='prose_edit'` зі старою пам'яттю в `refs`, `accepted_stale_memory_ids` і `memory_provenance` → `compare_snapshot == []`; без запису в `memory_provenance` → рівно одна зміна `source_stale` цієї версії.
- [ ] **Step 2: Запустити**: `python -m pytest -q tests/memory/test_editor_during_carry.py` → падають перший і четвертий.
- [ ] **Step 3: Змінити `compare_snapshot`** за Interfaces. `link_state` імпортувати всередині гілки, як сусідні імпорти (цикл модулів).
- [ ] **Step 4: Запустити** той самий файл, `tests/memory tests/storage` → зелено.
- [ ] **Step 5: Коміт** `feat(memory): чернетка не застаріває через сам перенос; прийнята пам'ять редактора`.

### Task 2: `diff` і `patches` не чекають переносу

**Files:**
- Modify: `src/storygen/generation/readiness.py` (`preview`, `_pending_preview`)
- Test: `tests/memory/test_editor_during_carry.py`, `tests/memory/test_memory_carry.py` (лише тести, чиї твердження спека змінює: `edit_loop` за `diff`)

**Interfaces:**
- Produces: `readiness._editor_waits(view, request, settings) -> bool` — чи цей запуск редактора (`mode=stage, stage=edit` або `mode=edit_loop`) читає пам'ять, тобто чинний режим `prose`. Для всіх інших запусків — `True`.
- Produces: `_pending_preview` для `edit_loop` має те саме правило й `reason_code`; завдання редактора в `scene`/`remaining` (і `first.get('editor_loop')`, і звичайне) за `carry_blocks` відмовляє через `carry_refused`, хоч би який режим редактора.

- [ ] **Step 1: Тести, що падають**
  - `test_errors_only_editors_ignore_the_carry` — параметри `edit_mode in ('diff', 'patches')` × `stage`/`edit_loop` × перенос у черзі / зупинений; `(preview['ready'], preview.get('reason_code')) == (True, None)`. Сцена 4 після затвердження зв'язків, як у задачі 1.
  - `test_the_prose_editor_still_waits_for_a_moving_carry`: `(False, 'carry_pending')` для обох способів.
  - `test_an_errors_only_scene_of_a_prose_story_ignores_the_carry`: роль `prose`, сцена з `stylist_mode` «Тільки помилки» → `ready is True`.
  - `test_resuming_a_scene_run_at_its_editor_still_waits`: зупинений запуск `scene` з курсором на завданні `edit`, роль `diff` → `(False, 'carry_blocked')`. Окремо для завдання з `editor_loop`.
  - `test_resuming_a_diff_loop_ignores_the_carry`: `edit_loop` без збереженого прогресу → `ready is True`.
- [ ] **Step 2: Запустити** → падають.
- [ ] **Step 3: Реалізувати** за Interfaces. У `preview` перевірка ранньої гілки `{'rewrite','edit_loop'}` лишається для `rewrite`.
- [ ] **Step 4: Запустити** `tests/memory tests/generation` → зелено.
- [ ] **Step 5: Коміт** `feat(readiness): редактор без пам'яті не чекає переносу`.

### Task 3: Згода для окремого етапу `edit`

**Files:**
- Modify: `src/storygen/memory/reuse.py`, `src/storygen/memory/carry.py`, `src/storygen/generation/context.py` (`build_context`), `src/storygen/generation/readiness.py`, `src/storygen/generation/worker.py` (виклик `build_context`), `src/storygen/run_models.py` (валідатор `memory_approval`)
- Test: `tests/memory/test_editor_during_carry.py`

**Interfaces:**
- Consumes: задача 1 (`prose_edit` приймає пам'ять), задача 2 (`_editor_waits`).
- Produces: `carry.blocked_scene_title(view, scene_id) -> str | None` — назва сцени зупинки; `carry_refusal` бере її звідси.
- Produces: `reuse.editor_memory_review(view, scene_id) -> dict | None` — огляд з ключами наявного `review`, але з відбитком редактора; `None`, якщо підтверджувати нічого. `MergeRequired` проходить назовні.
- Produces: `reuse.memory_for_editor(view, scene_id, approval: str) -> tuple[MemoryJournal, dict, list]` — журнал, огляд, provenance разом з оглядом; незбіг або `None`-огляд → `ValueError('Дані змінилися після підтвердження пам’яті; перегляньте їх заново')`.
- Відбиток редактора: SHA-256 від `{'scene_id', 'memory_id', 'memory_sha256', 'sources': [[old_id, old_sha, current_id, current_sha], …]}`, JSON із `sort_keys=True`. Ревізія й голови сцени не входять.
- Produces: `build_context(..., stage='edit', memory_approval=...)` дозволено; у `prose` бере стару пам'ять, пише `memory_provenance` і `accepted_stale_memory_ids`; у `diff`/`patches` зі згодою — той самий `ValueError`.
- Produces: готовність `stage=edit` без згоди за `carry_blocked`: `ready=False`, `can_confirm=True`, `reason='Попередня пам’ять потребує авторського підтвердження'`, `memory_review`, `carry_blocked_scene`, `calls`, `cost`, `auto_retries`.
- Produces: `RunRequest.memory_approval` дозволено для `stage` `memory`/`edit` і для `edit_loop`.

- [ ] **Step 1: Тести, що падають**
  - `test_the_prose_editor_offers_the_old_memory_behind_a_stopped_carry`: `ready`, `can_confirm`, `carry_blocked_scene` (назва сцени 2 чи тієї, де зупинка у фікстурі), `memory_review['memory_id']` (голова пам'яті сцени 3), `calls`.
  - `test_other_refusals_come_before_the_consent`: завдання сцени не перевірено → `'can_confirm' not in preview`, причина — текст про завдання.
  - `test_the_fingerprint_ignores_the_scene_itself_and_follows_earlier_prose`: зміна чернетки сцени — відбиток той самий; нова проза попередньої сцени — інший.
  - `test_an_approved_edit_becomes_the_prose`: запуск `stage=edit` зі згодою через `RunCoordinator` зі скриптовим шлюзом → спроба `completed`, `scene.heads['prose']` дорівнює її результату, `memory_provenance` містить ID старої пам'яті.
  - `test_a_consent_overtaken_by_the_carry_calls_nothing`: після постановки в чергу сцена зупинки отримує нову пам'ять і перенос проходить → запуск `failed` з «Дані змінилися…», шлюз не викликано.
  - `test_a_memory_changed_during_the_call_makes_an_alternative`: спроба `alternative`, голова прози стара.
  - `test_the_first_scene_of_an_arc_needs_no_consent` → `ready is True`; `test_a_missing_merge_is_still_a_refusal` → `reason_code == 'memory_merge_required'`.
  - `test_resume_without_a_matching_consent_refuses_plainly`: `(ready, reason, 'can_confirm' in result) == (False, 'Пам’ять попередніх сцен змінилася; запустіть редактора заново', False)`.
  - `test_memory_approval_is_accepted_for_the_editor_only`: `brief`, `scene`, `remaining` — `ValidationError`; `edit`, `edit_loop`, `memory` — ні.
- [ ] **Step 2: Запустити** → падають.
- [ ] **Step 3: Реалізувати** `carry.py`, `reuse.py`, `run_models.py`. `_candidate` отримує `editor: bool = False`: пропускає лише відмову `carry_pending`/`carry_failed`.
- [ ] **Step 4: Реалізувати** `build_context`: `memory_projection` вже приймає `past`. Перевірити, що жодна інша частина контексту не читає попередню пам'ять через `journal_before` повз згоду.
- [ ] **Step 5: Реалізувати** готовність, продовження й передачу згоди у `worker.py`. Під час постановки в чергу вимагати `carry_blocked`.
- [ ] **Step 6: Запустити** `tests/memory tests/generation tests/storage` → зелено.
- [ ] **Step 7: Коміт** `feat(editor): редактор прози за старою пам'яттю зі згодою автора`.

### Task 4: Згода в циклі редактури

**Files:**
- Modify: `src/storygen/generation/editor_loop.py` (`context`, `readiness`, `initialize`, виклик проходу), `src/storygen/generation/readiness.py`
- Test: `tests/memory/test_editor_during_carry.py`

**Interfaces:**
- Consumes: `reuse.editor_memory_review`, `carry.blocked_scene_title`, `build_context(..., memory_approval=...)` із задачі 3.
- Produces: `editor_loop.context(..., memory_approval: str | None = None)`; `editor_loop.readiness` повертає ті самі поля згоди, що й `stage=edit`, з `auto_retries` 0.

- [ ] **Step 1: Тести, що падають**
  - `test_the_prose_loop_offers_the_old_memory`: поля згоди для обох джерел (`draft`, `prose`).
  - `test_an_approved_loop_ends_as_the_prose_after_acceptance`: цикл зі згодою, правки прийнято через `commit_copyedit_selection` → голова прози — новий текст.
  - `test_an_approved_loop_without_changes_publishes_the_prose` (`publish_unchanged_prose`).
  - `test_a_newly_queued_carry_does_not_stop_the_next_pass`: перенос стає в чергу між проходами, пам'ять та сама → другий прохід викликано.
  - `test_a_carried_scene_stops_the_loop`: крок переносу змінив ревізію сцени → текст `check_base` «Джерело або сцена змінилися під час редактури; збережені проходи не застосовано», для `diff` і `prose`.
  - `test_resuming_an_approved_loop`: пауза після проходу; згода збігається → `ready is True`; проза попередньої сцени змінилася → відмова без `can_confirm`.
- [ ] **Step 2: Запустити** → падають.
- [ ] **Step 3: Реалізувати** за Interfaces.
- [ ] **Step 4: Повний гейт** з `detent.json` → 0 падінь.
- [ ] **Step 5: Коміт** `feat(editor): цикл редактури за старою пам'яттю зі згодою`.
