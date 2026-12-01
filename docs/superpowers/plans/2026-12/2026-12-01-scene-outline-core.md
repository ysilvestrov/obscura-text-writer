# Конспект сцени — план ядра

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Белетрист пише конспект сцени як версію чернетки з `draft_form='outline'`; сцена отримує режим `outline_mode`, а конспект ніде не стає прозою.

**Architecture:** Ядро має три частини: два нових поля моделі; одна функція переходу режиму в усіх шести транзакціях зміни голови чернетки; одна перевірка `is_outline` у шести місцях, де чернетка стає прозою або йде до Стиліста. Запуск конспекту — той самий етап `draft` з іншим системним текстом.

**Tech Stack:** Python 3.12, pydantic (`DomainModel`, `extra='forbid'`, strict), FastAPI, SQLite (payload JSON), pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-01-scene-outline-design.md` (затверджено 2026-12-01).

**Межі цього плану (core first, `detent-pr-slicing`).** Тут лише ядро (§1, §2, §3 і §1.2 специфікації). Окремий план обв’язки пишеться після наскрізного рев’ю ядра:
- «лише помилки» (§4.1);
- пакетний запуск (§4.2);
- інтерфейс і «Це вже мій текст» в інтерфейсі (§5);
- блоки Ghost Mode по абзацу;
- MCP (§6);
- сайт.

Ядро й частина обв’язки з §4 ідуть першим PR, інтерфейс, MCP і документація — другим. Ендпоінт «Це вже мій текст» серверний і лежить у задачі 3, бо це шлях зміни голови чернетки.

## Global Constraints

- Нові поля серіалізуються лише з незначенням за замовчуванням: `Field(default=None, exclude_if=lambda v: v is None)` для `draft_form`, `Field(default=False, exclude_if=lambda v: v is False)` для `outline_mode` (§0.8).
- `draft_form` дозволено лише для `kind='draft'`.
- `OUTLINE_BEATS_PER_1000_WORDS = 20`, `N = round(target_words × 20 / 1000)`, діапазон `N±20 %`, не менше 3 (§2).
- Варіант `'outline'` лише з `mode=='stage' and stage=='draft'`.
- Для конспекту — вбудований промпт `outliner_v1` (uk/en), без `markdown_preservation` і без `tone_sample`; `output_content_format='markdown'`.
- Будь-яка архітектурна зміна йде в `SPEC.MD` (нова Requirement `SCENE-OUTLINE`) і `docs/verification/traceability.json` у тому ж коміті (AGENTS.md); перевірка `python scripts/check_docs.py`.
- Тести на Windows: інтерпретатор `C:\Projects\text-generator\.venv\Scripts\python.exe`, запуск прямо з worktree; `PYTHONIOENCODING=utf-8`.
- Повідомлення комітів закінчуються рядком `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Старий твір без нових полів** читається, а його payload після збереження не отримує `draft_form`/`outline_mode` (байт-у-байт той самий JSON для звичайних версій). Тест — у задачі 1.
2. **Веб-збереження конспекту з коментарями** (`comment_set`) лишає конспект конспектом. Це головний шлях браузера, а `save_manual_draft` його не бачить. Тест — у задачі 3.
3. **Конспект у голові чернетки, а проза сцени вже є від попереднього тексту автора.** Стиліст на прозі працює, а з конспектом як джерелом (`prefer_draft`, явне `source_head='draft'`) відмовляє. Тест — у задачі 4.
4. **Сцена без `target_words`** все одно отримує число пунктів, не менше 3. Тест — у задачі 2.
5. **Конфлікт ревізії під час збереження над конспектом** (застаріла `expected_revision`) не змінює `outline_mode`: транзакція відкочується цілком. Тест — у задачі 3.

---

### Task 1: Поля моделі, `is_outline`, функція переходу режиму, Requirement у SPEC

**Files:**
- Modify: `src/storygen/domain.py` (`VersionRef` ~244-275, `Scene` ~145-177)
- Modify: `src/storygen/storage/repository.py:485` (`save_version`)
- Create: `src/storygen/storage/outline.py`
- Modify: `SPEC.MD` (нова Requirement `SCENE-OUTLINE` одразу після `GHOST-REWRITE`; DATA-003 і розділ сумісності)
- Modify: `docs/verification/traceability.json`
- Test: `tests/storage/test_outline_marker.py`

**Interfaces:**
- Produces:
  - `VersionRef.draft_form: Literal['outline'] | None`;
  - `Scene.outline_mode: bool`;
  - `Repository.save_version(..., draft_form: Literal['outline'] | None = None)`;
  - `storage.outline.is_outline(ref: VersionRef) -> bool`;
  - `storage.outline.outline_mode_after(scene: Scene, new_head: VersionRef, path: Literal['stage','manual','comments','docx','accept','rewrite','unmark']) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_plain_versions_serialize_without_new_fields(tmp_path):
    # a draft and a scene with defaults: 'draft_form' and 'outline_mode' are absent from the stored payload JSON
def test_outline_draft_round_trips(tmp_path):
    # save_version(..., 'draft', ..., draft_form='outline') → get_version(id).draft_form == 'outline'; is_outline(ref) is True
def test_draft_form_only_on_drafts():
    # VersionRef(kind='edited', draft_form='outline', ...) raises ValidationError
def test_outline_mode_after_table():
    # parametrized over spec §1.2:
    # outline head on any path → True
    # path='stage' with a prose draft (source_run_id set, draft_form None) → False
    # path='manual' with external_origin → False; path='rewrite' → False
    # path='accept' with a model prose draft → False; path='accept' with an author draft (author_lineage set) → unchanged
    # path in {'manual','comments','docx','unmark'} with an author draft → unchanged (True stays True, False stays False)
```

- [ ] **Step 2: Run, expect FAIL**

Run: `C:\Projects\text-generator\.venv\Scripts\python.exe -m pytest tests/storage/test_outline_marker.py -q`
Expected: FAIL (`draft_form` unknown / `storage.outline` missing).

- [ ] **Step 3: Implement the fields, `save_version` pass-through, `is_outline`, `outline_mode_after`**

«Модельна прозова чернетка» для `accept`: `source_run_id` є, `draft_form` немає, немає `author_lineage`, `ghost_rewrite` і `external_origin`. Чернетка чату (`external_origin`) на шляху `manual` скидає режим.

- [ ] **Step 4: Run, expect PASS; the existing `tests/storage` and `tests/web/test_versions.py` stay green**

Run: `...python.exe -m pytest tests/storage tests/web/test_versions.py -q`
Expected: PASS.

- [ ] **Step 5: SPEC і traceability**

- Requirement `SCENE-OUTLINE` з технічним описом полів, таблицею §1.2 і інваріантами:
  - І1: `draft_form` лише в `draft`;
  - І2: звичайні версії й сцени серіалізуються без нових полів;
  - І3: конспект ніколи не стає прозою.
- Сценарії `SCENE-OUTLINE-S02` (поле) і `-S10` (сумісність і даунгрейд) з тестами цієї задачі в `traceability.json`; решту сценаріїв додають наступні задачі.
- DATA-003 згадує поле; «Сумісність» згадує, що твір із конспектом старіша збірка не відкриває.

Run: `...python.exe scripts/check_docs.py`
Expected: «…узгоджені».

- [ ] **Step 6: Commit** `feat(outline): draft_form і outline_mode у моделі (SCENE-OUTLINE)`

---

### Task 2: Запуск конспекту — запит, промпт, контекст, збереження

**Files:**
- Modify: `src/storygen/run_models.py:63` (`RunRequest`, `valid()`)
- Modify: `src/storygen/generation/context.py:150` (`stage_system_text`), `:375` (`build_context`), гілка `tone_sample` ~508
- Modify: `src/storygen/generation/prompts.py` (`default_prompt` allowlist)
- Modify: `src/storygen/language.py` (`PROMPTS['outliner_v1']`, BOTH)
- Create: `src/storygen/generation/resources/outliner_uk_v1.txt`, `outliner_en_v1.txt`
- Create: `src/storygen/generation/outline_beats.py`
- Modify: `src/storygen/generation/worker.py:729` (передати `draft_variant`), `src/storygen/generation/readiness.py:192`
- Modify: `src/storygen/generation/stages.py:419-430` (`draft_form` у `save_version`)
- Modify: `src/storygen/storage/repository.py:686` (`commit_stage_result` викликає `outline_mode_after(..., path='stage')`)
- Modify: `SPEC.MD`, `docs/verification/traceability.json` (S01, серверна частина)
- Test: `tests/generation/test_outline_stage.py`

**Interfaces:**
- Consumes: Task 1 (`draft_form`, `outline_mode_after`).
- Produces:
  - `RunRequest.draft_variant: Literal['prose','outline'] | None`;
  - `build_context(..., draft_variant: Literal['prose','outline'] | None = None)`, яка кладе `fragments['draft_variant']`;
  - `outline_beats.beat_range(target_words: int | None, default_words: int) -> tuple[int,int,int]` (min, N, max).

- [ ] **Step 1: Write the failing tests**

```python
def test_variant_only_for_stage_draft():
    # RunRequest(mode='scene', stage=None, draft_variant='outline') → ValidationError; mode='stage', stage='edit' → ValidationError
def test_beat_range_scales_with_words():
    # beat_range(1250, 1000) == (20, 25, 30); beat_range(100, 1000) == (3, 3, 3)
    # beat_range(None, 1000) == (16, 20, 24)  # falls back to the story default
def test_outline_system_text(tmp_path):
    # build_context(..., 'draft', settings, draft_variant='outline'):
    #   system contains the outliner prompt and '25' for target_words=1250; no markdown_preservation text;
    #   no tone_sample section even when the style has one; fragments['output_content_format']=='markdown'
def test_custom_writer_prompt_ignored_for_outline(tmp_path):
    # a story with a valid custom writer prompt: the outline system text has no custom text; context_warnings names it
def test_outline_and_prose_fingerprints_differ(tmp_path)
def test_stage_saves_outline_and_sets_mode(tmp_path):
    # a fake provider runs mode='stage', stage='draft', draft_variant='outline' →
    # head draft has draft_form=='outline', scene.outline_mode is True;
    # a following prose draft run → draft_form None, outline_mode False
def test_readiness_previews_outline(tmp_path):
    # readiness for the outline request validates the built-in prompt (no custom-prompt error) and counts outline tokens
```

- [ ] **Step 2: Run, expect FAIL**

Run: `...python.exe -m pytest tests/generation/test_outline_stage.py -q`

- [ ] **Step 3: Implement**

- **Промпти.** Зміст — за §2 «Промпт конспекту»; число пунктів підставляє `stage_system_text` одним рядком після промпту (мовою твору).
- **`default_words`.** Значення твору за замовчуванням для цільового обсягу сцени — те саме, що вже бере створення сцени; знайти й перевикористати, не вводити нове.
- **Гілка `draft_variant=='outline'`** у `stage_system_text` іде до `validate_role_prompt` і минає його.
- **Провайдер для тесту.** Фейковий провайдер — той, яким користуються наявні тести етапів (`tests/generation/test_model_policy_stages.py`).

- [ ] **Step 4: Run, expect PASS; `tests/generation` stays green**

Run: `...python.exe -m pytest tests/generation -q`

- [ ] **Step 5: SPEC (S01: запуск конспекту, кількість пунктів, відбиток) і traceability; `check_docs.py`**

- [ ] **Step 6: Commit** `feat(outline): Белетрист пише конспект за draft_variant`

---

### Task 3: Шість шляхів зміни голови чернетки й збереження автора над конспектом

**Files:**
- Modify: `src/storygen/storage/repository.py:558` (`set_head`, голова `draft`: `path='accept'`)
- Modify: `src/storygen/generation/dependencies.py:40-72` (`save_manual_draft`: успадкування `draft_form`, `path='manual'`; новий kwarg `restored_from_version_id`)
- Modify: `src/storygen/storage/comment_store.py:97-160` (`draft_form` від `expected_source_version_id`, `path='comments'`; DOCX-імпорт викликає з `path='docx'` і завжди `draft_form=None`)
- Modify: `src/storygen/application/editor_import.py:536` (передати `path='docx'`)
- Modify: `src/storygen/storage/rewrite_store.py:25-43` (`path='rewrite'`, `draft_form=None`)
- Modify: `src/storygen/web/routes_versions.py` (тіло `POST /draft`: `restored_from_version_id`; новий `POST /api/scenes/{id}/draft/unmark-outline`)
- Modify: `SPEC.MD`, `docs/verification/traceability.json` (S05, S08 серверна частина)
- Test: `tests/storage/test_outline_mode_transitions.py`, `tests/web/test_outline_author_saves.py`, `tests/storage/test_outline_guard_coverage.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `save_manual_draft(..., restored_from_version_id: str | None = None)`;
  - `POST /api/scenes/{id}/draft/unmark-outline` з тілом `{version_id, expected_revision}`, відповідь `{version, scene}`; 400, якщо версія не конспект цієї сцени; 409 за ревізією.

- [ ] **Step 1: Write the failing tests**

```python
# test_outline_author_saves.py (web)
def test_comment_save_over_outline_keeps_outline(tmp_path):
    # outline head; POST /draft with comment_set and expected_source_version_id=outline → new head draft_form=='outline'
def test_manual_save_over_outline_keeps_outline(tmp_path)
def test_restore_takes_form_of_restored_version(tmp_path):
    # head = author draft (None); POST /draft with restored_from_version_id=<older outline> → 'outline'
    # head = outline; restored_from=<older prose draft> → None
def test_ghost_chat_docx_rewrite_write_prose(tmp_path):
    # ghost-rewrite from outline, external_origin save, editor import, R23 → draft_form None
def test_unmark_outline(tmp_path):
    # creates a version with the same text, draft_form None, author_lineage.parent_version_id == outline.id; outline_mode stays True
    # a non-outline version → 400

# test_outline_mode_transitions.py
def test_mode_follows_spec_table(tmp_path):
    # through the real paths: outline stage → True; ghost save → True; docx import → True; chat save → False
def test_revision_conflict_leaves_mode(tmp_path):
    # save over outline with stale expected_revision → RevisionConflict; scene.outline_mode and heads unchanged

# test_outline_guard_coverage.py
def test_every_draft_head_writer_calls_outline_mode_after():
    # scan src/storygen for `heads['draft']=` / `heads["draft"]=` and `set_head(`…`'draft'` / commit_stage_result;
    # the set of files equals the known six and each contains 'outline_mode_after'
```

- [ ] **Step 2: Run, expect FAIL**

- [ ] **Step 3: Implement**

`outline_mode_after` викликається в тій самій транзакції перед `_save_scene`, поруч із наявним `scene.revision+=1`. Окремого запису сцени немає.

- [ ] **Step 4: Run, expect PASS; `tests/web tests/storage tests/generation/test_assisted_writing.py` stay green**

- [ ] **Step 5: SPEC (S05: таблиця переходів і шляхи; S08: серверна частина «Це вже мій текст»; S02: правило збережень автора) і traceability; `check_docs.py`**

- [ ] **Step 6: Commit** `feat(outline): режим сцени в усіх шляхах зміни чернетки`

---

### Task 4: Конспект ніде не стає прозою

**Files:**
- Modify: `src/storygen/generation/editor_loop.py:45-64` (`source()`)
- Modify: `src/storygen/generation/context.py:493-498`, `:623-628` (edit)
- Modify: `src/storygen/web/routes_versions.py:147` і `generation/dependencies.py:12` (`source_version_id` у `POST /prose`)
- Modify: `src/storygen/evaluation/story_adapter.py:143-145`
- Modify: `src/storygen/generation/assisted_writing.py:10-23`
- Modify: `src/storygen/storage/links.py:165-199`
- Modify: `SPEC.MD`, `docs/verification/traceability.json` (S04)
- Test: `tests/generation/test_outline_guards.py`

**Interfaces:**
- Consumes: Task 1 (`is_outline`).
- Produces: `OUTLINE_NOT_PROSE = 'Конспект не редагують — напишіть сцену в Ghost Mode'` (`storage/outline.py`), спільне повідомлення відмов.

- [ ] **Step 1: Write the failing tests**

```python
def test_editor_loop_refuses_outline(tmp_path):
    # outline head: source(repo, scene, prefer_draft=True) and source_head='draft' raise ValueError(OUTLINE_NOT_PROSE)
def test_editor_loop_uses_prose_when_outline_is_draft_head(tmp_path):
    # outline head + existing manual prose: source(repo, scene) returns the prose
def test_edit_context_refuses_outline(tmp_path):
    # build_context(..., 'edit', ...) with patches, diff and prose modes → ValueError(OUTLINE_NOT_PROSE); same via chat_stages task
def test_take_as_prose_refuses_outline(tmp_path):
    # POST /prose with source_version_id=outline → 422; without source_version_id → 200 (old clients)
def test_evaluation_skips_outline(tmp_path):
    # edit_pair with an outline draft head → skipped with a reason, no provider call
def test_rewrite_refuses_outline(tmp_path)
def test_outline_never_prose_by_construction(tmp_path):
    # an edited prose chained to an outline is not valid by construction
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement the six checks with `is_outline` and `OUTLINE_NOT_PROSE`**
- [ ] **Step 4: Run, expect PASS; full `python -m pytest -q` green (background run, >2 min)**
- [ ] **Step 5: SPEC (S04 і інваріант І3; R20-WORKSPACE: серверна відмова «Взяти як прозу») і traceability; `check_docs.py`**
- [ ] **Step 6: Commit** `feat(outline): конспект не стає прозою`

---

## Після ядра

1. Наскрізне рев’ю гілки ядра (фінальне рев’ю subagent-driven-development), знахідки записати в журнал виконання.
2. План обв’язки `docs/superpowers/plans/2026-12/2026-12-01-scene-outline-harness.md` від ядра як воно є:
   - «лише помилки»;
   - пакетний запуск;
   - інтерфейс;
   - блоки Ghost Mode по абзацу;
   - MCP;
   - сайт uk/en;
   - `scripts/verify.py`.
