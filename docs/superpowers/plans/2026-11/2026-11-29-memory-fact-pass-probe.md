# Проба окремого проходу «сталі факти» — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Виміряти, чи окремий виклик Haiku «лише сталі факти» разом з основним V0 проходить поріг власника на латках і новому контролі.

**Architecture:** Скрипт `pass_probe.py` у додатку імпортує відтворення, захист джерела й мірку з `probe.py` PR #370. Прохід — системний текст V0 з доданою головою `pass.txt` і двома заміненими рядками. Суддя agy отримує пакет на раунд, відповідь розбирається у звіт.

**Tech Stack:** Python 3.12 (`.venv`), `scripts/continuity_bench` (mirror, transport, ledger), agy CLI.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-29-memory-fact-pass-probe-design.md`

## Global Constraints

- Продукт, вбудовані промпти, `scripts/continuity_bench`, SPEC.MD не змінюються.
- Джерело `C:\tmp\continuity-bench` лише читається; `heldout` не відкривати.
- Робоча копія — `scratchpad/work` PR #370; маркер витрат `pass-start.json`; межа $0.75.
- V0 для латок і старого контролю — лише з кешу (сіль `probe:V0:rep{r}`, мітка `probe-facts:V0:{scene}`); некешований — SystemExit.
- Прохід: до 8 `facts.add`; `core` — `unchanged`; `threads` — `open`; інші записи відкидаються й рахуються як порушення.
- Сіль проходу `pass:{variant_id}:rep{r}`; 3 повтори.
- Суддя — agy `gemini-4-argon`, без перемикання; завдання судді без тексту проходу й без очікувань автора.
- Поріг: об'єднання ≥ 2/3 повторів для ≥ 4 з 5 (d01, d13, d23, d24, d27); новий контроль ≥ 2/3 фактів; записів проходу без підтримки — 0.
- Контроль не запускається, якщо латки після останнього раунду не пройшли.

## Review Focus

- Відповідь проходу, яку відхилив `parse_answer` (наприклад, `threads` не `open`): рядок з `error`, повтор без фактів, а не падіння.
- Сцена латки без активних ліній чи без трекінгових персонажів: системний текст і перевірка однаково працюють.
- Суддя повернув неповний JSON або пропустив повтор: розбір падає з назвою сцени/повтору, а не мовчки рахує «немає».
- Повторний запуск раунду: уже виміряні `(scope, variant_id, scene, rep)` не оплачуються вдруге.
- Сцена латки з двома фактами (anne1-007: d01 і d05): обидва ключі оцінюються з одного повтору.

---

### Task 1: Прохід і відтворення V0

**Files:**
- Create: `docs/superpowers/specs/2026-11/2026-11-29-memory-fact-pass-probe/pass_probe.py`, `.../pass.txt`

**Interfaces:**
- Consumes: `probe.py` (імпорт за шляхом): `prepare_work`, `capture`, `offline_transport`, `corpus`, `fact_scenes`, `patch_rules`, `control_facts`, `request_for`, `role_for`, `has_rule`, `HAIKU`, `PATCH_BUILD`, `CONTROL_BUILD`, `V1_ANCHOR`, `V2_ANCHOR`.
- Produces: `pass_system(base: str) -> str`; `pass_id() -> str`; `cmd_check(work)`; `cmd_paid(work, scope, round_no, paid)`; `results.jsonl` рядки `{round, scope, kind: 'v0'|'pass', variant_id, scene, rep, records:[{category, operation, text}], dropped, error?, prompt_tokens, completion_tokens, usd, cached}`.

- [ ] **Step 1:** `--check`: для 8 сцен латок `pass_system(base)` ≠ base, а відкат (зняти голову `pass.txt`, повернути `V1_ANCHOR` і `V2_ANCHOR`) дає base побайтово; user і fragments рівні базовим. Запустити з навмисно зламаним `pass_system` (без відкатного рядка) → assertion.
- [ ] **Step 2:** Реалізувати `pass_system`: `pass.txt` + `\n\n` + base з рядком `V1_ANCHOR` → «Add only category facts: …» і `V2_ANCHOR` → «Up to 8 add, all in facts;». `--check` → `check: ok`.
- [ ] **Step 3:** `--plan --scope patches`: друкує число викликів і кошторис; V0 з Offline-транспортом відтворюється з кешу для всіх 8×3 (жодного SystemExit).
- [ ] **Step 4:** `--paid`: прохід з підміною `add_limit` для `facts.add` до 8; записи не `facts.add` → `dropped`; відмова розбору → `error`; пропуск уже виміряних; BUDGET STOP.
- [ ] **Step 5:** Commit `feat(probe): окремий прохід «сталі факти» — відтворення й виклики`.

### Task 2: Суддя

**Files:**
- Create: `.../judge-task.md`, режими `--pack-judge`, `--ingest-judge`, `--report` у `pass_probe.py`

**Interfaces:**
- Produces: пакет `<out>/scenes/<scene>.json` = `{scene, text, memory:[{id:'m001', text}], facts:[{key, fact, quote}], reps:[{rep, records:[{id:'r01', text}]}]}`; записи V0 і проходу перемішані детерміновано (seed = scene+rep), мапа джерел — локально в `judge-map-r{N}.json`. Відповідь: `{"judgements":[{scene, rep, facts:{key:{present, record}}, records:{id:{supported, duplicate_of}}}]}` → `judge.jsonl`.
- Факти латок: `fact` = `note`, `quote` = `fact_quote`; завдання каже оцінювати лише факт, встановлений цитатою, і що факт записано лише тоді, коли запис стверджує весь зв'язок, а не лише назви.

- [ ] **Step 1:** `--ingest-judge` на штучній відповіді з пропущеним повтором → SystemExit з назвою сцени й повтору.
- [ ] **Step 2:** Реалізувати пакет, розбір і `--report`: на раунд — за суддею об'єднання і «лише прохід» по ключах (x/3), правило ключових слів окремою колонкою, записів проходу/сцену, дублікати (до пам'яті / до V0), без підтримки, токени, USD.
- [ ] **Step 3:** Commit `feat(probe): суддя agy для окремого проходу`.

### Task 3: Підгонка на латках

- [ ] **Step 1:** Раунд 1 `--paid --scope patches --round 1`, пакет судді, agy (`run_agy.py`), ingest, report.
- [ ] **Step 2:** До двох раундів правок `pass.txt` лише за латками; кожен — paid, суддя, report.
- [ ] **Step 3:** Зафіксувати текст (sha256) у README; якщо поріг латок не пройдено — Task 4 лише звіт без контролю.
- [ ] **Step 4:** Commit `docs(probe): раунди окремого проходу на латках`.

### Task 4: Контроль і звіт

- [ ] **Step 1:** agy крок 1 і 2 (завдання PR #370, виключено 8 сцен фактів і 6 старого контролю), відповіді без правок, SHA256SUMS.
- [ ] **Step 2:** Новий контроль: V0 (платно) і прохід; старий контроль: прохід; суддя на обидва.
- [ ] **Step 3:** README: вердикт за порогом, таблиці, ціна, витрати від маркера, спірні рішення судді.
- [ ] **Step 4:** Commit, verify.py з `C:/tmp/<коротка>`, крос-рев'ю PR, PR до main.
