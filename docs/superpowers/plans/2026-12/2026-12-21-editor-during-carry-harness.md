# Редактор під час переносу пам'яті: обв'язка

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Автор бачить згоду редактора в застосунку й запускає його, чат і MCP кажуть правду про перенос, а специфікація й довідка описують нову поведінку.

**Architecture:** Ядро вже повертає `can_confirm`, `memory_review`, `carry_blocked_scene` і `reason_code`. Обв'язка передає згоду із `runs.js`, показує власний текст діалогу, розводить режими редактора в чаті й панелі контексту та додає розділ EDITOR-CARRY.

**Tech Stack:** Python 3.12, FastAPI, ванільний JS, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-21-editor-during-carry-design.md` (§2 «Чат», §6, §9)

## Global Constraints

- Тексти uk, дослівно; en — точний переклад того самого змісту. Апостроф у рядках — `’`.
  - Згода: «Перенос пам’яті зупинився на сцені «{p0}». Редактор візьме стару пам’ять сцени {p1}: зміни в ранніх сценах він може не врахувати. Версії джерел відрізняються: {p2}. Тексти справді змінено: {p3}.»
  - Порядок: «Редагуйте від останньої сцени до першої: прийняті правки роблять чернетки пізніших сцен застарілими.»
  - Відмова через застарілу чернетку за зупинкою: «Чернетка застаріла, а нову не створити, поки перенос пам’яті стоїть на сцені «{p0}». Створіть нову пам’ять тієї сцени. Надалі редагуйте від останньої сцени до першої.»
  - MCP: «Перенос пам’яті зупинився на сцені «{p0}», і редактор потребує згоди автора на стару пам’ять: запустіть редактора цієї сцени в Obscura».
- Діалог етапу пам'яті не змінюється. Продовження ніколи не питає згоди.
- Тести: точні твердження, без умов; без `skip`, `xfail`, ретраїв. Коміти українською, з рядком `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Автор підтвердив, а пам'ять тим часом змінилася: 409/422 з «Дані змінилися…», сторінка перечитує готовність і питає знову, а не запускає з новим відбитком (задача 2).
- Англійський інтерфейс: жодного українського речення в діалозі й відмовах (задачі 1, 2).
- Чат бере завдання `prose` за зупинкою: відмова одразу, до роботи чату (задача 1).
- Застаріла чернетка без переносу: текст відмови той самий, що був (задача 1).
- Головна дія й кнопка панелі запусків ведуть до одного діалогу (задача 2).

---

### Task 1: Чат, MCP, панель контексту й тексти сервера

**Files:** `application/chat_stages.py`, `memory/carry.py`, `mcp/bridge.py`, `application/statistics.py`, `generation/editor_loop.py`, `generation/readiness.py`, `run_models.py`, `generation/context.py`, `web/static/i18n.json`; тести — `tests/memory/test_editor_during_carry.py`, `tests/mcp/test_bridge_runs.py`, наявні тести чату й статистики.

**Interfaces:**
- Consumes: `readiness._editor_waits`, `carry.blocked_scene_title`, `carry.carry_refusal`, `reuse.editor_memory_review`.
- Produces: правило чату «`edit` без пам'яті не чекає» — одна функція для `get_stage_task` і `save_stage_result`; режим — `chat_role_settings` разом з `editor_settings_for`.
- Produces: перегляд MCP `start_run` має `carry_blocked_scene` (None, якщо немає).

- [ ] Тести: чат `diff` за зупинкою бере завдання й зберігає результат; чат `prose` відмовляє текстом `carry_refusal` і в завданні, і в збереженні; `brief` і чернетка чату — без змін.
- [ ] Тести: перегляд і підтвердження MCP для редактора зі згодою — текст із Global Constraints; для етапу пам'яті `MEMORY_APPROVAL` лишається.
- [ ] Тести: панель контексту сцени, якій досить згоди, рахує запит за старою пам'яттю й не показує «дочекайтеся завершення переносу».
- [ ] Тести: застаріла чернетка за зупинкою — новий текст в обох способах запуску й усіх режимах; без зупинки — старий.
- [ ] Реалізація. `CARRY_BLOCKED` і текст валідатора `memory_approval` виправити: редактор за зупинкою не чекає, а згода дозволена етапу пам'яті й редакторові. Усі нові й змінені тексти сервера — у `i18n.json` uk/en.
- [ ] `tests/memory tests/generation tests/mcp tests/web tests/application` → зелено. Коміт `feat(editor): чат, MCP і тексти редактора за зупиненим переносом`.

### Task 2: Діалог і запуск у застосунку

**Files:** `web/static/run-readiness.js`, `web/static/runs.js`, `web/static/i18n.json`; тести — `tests/web/js/`, `tests/web/browser/editor-during-carry.spec.mjs`.

- [ ] JS-тести `confirmationText`: з `carry_blocked_scene` — згода й порядок із Global Constraints, без `memory.confirm_risk`/`confirm_identical`; без нього — як було. uk і en.
- [ ] JS-тест `runs.js`: `edit_loop` з `memory_review` шле `memory_approval` з відбитком показаного перегляду; без `memory_review` поля немає; `scene` і `remaining` його не шлють.
- [ ] Реалізація.
- [ ] Браузерний тест на справжньому сервері зі зупиненим переносом і заглушеним провайдером: діалог називає сцену; «Скасувати» не шле POST; згода йде в запиті, цикл завершується, прийняті правки стають прозою; потім та сама дія в наступній сцені показує відмову про порядок. Другий тест: пам'ять змінилася, поки діалог відкрито, — причина на екрані, повторне натискання питає знову.
- [ ] Сусідні браузерні набори (`run-auto-retry`, `memory-*`, `*run*`, `editor*`) → зелено. Коміт `feat(web): згода редактора за зупиненим переносом`.

### Task 3: Специфікація, матриця, довідка

**Files:** `SPEC.MD`, `docs/spec-sections/EDITOR-CARRY.md` (новий), `VALID-MEMORY.md`, `EDIT-LOOP.md`, `MEMORY-REUSE.md`, `MCP-BRIDGE.md`, `RUN-AUTO-RETRY.md`, відповідні `docs/verification/traceability/*.json`, `docs/verification/manual.md`, `docs/site/{uk,en}/{memory,troubleshooting,workspace,mcp}.md`, `docs/site/sync.json`; маркери в тестах.

- [ ] Розділ EDITOR-CARRY зі сценаріями: `diff`/`patches` не чекають; згода; згода недійсна; продовження; свіжість чернетки; збереження трьома шляхами; точка злиття; сцена після зупинки; чат і MCP; порядок редагування.
- [ ] Речення інших розділів, які стали неправдою (модельні етапи чекають, `memory_approval` лише для пам'яті), виправити.
- [ ] `pytest.mark.req("EDITOR-CARRY-Sxx")` на тестах і рядки матриці.
- [ ] Довідка uk і en: що робити, коли перенос зупинився, що означає згода, порядок редагування.
- [ ] `python scripts/check_docs.py` → зелено. Коміт `docs(spec): EDITOR-CARRY — редактор за зупиненим переносом`.
