# K1f — прохід «сталі факти» на стенді узгодженості: план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Відповісти «так / частково / ні / непереконливо», чи прохід Sonnet у пам'яті стенда (K1f) прибирає втрату підкладених помилок на витяганні й піднімає повноту перевірки.

**Architecture:** Нова конфігурація `K1f` у `scripts/continuity_bench/inputs.py` — накладка на журнал K1, як K4, але записи дає прохід PR #373 на окремому транспорті (Sonnet). `run.py` отримує модель проходу й межу експерименту на спільному обліку. Присутність факту в пам'яті судить agy окремим скриптом у додатку специфікації, без знахідок Ревізора.

**Tech Stack:** Python 3.12 (`.venv` основної теки), `scripts/continuity_bench`, `storygen.memory`, agy CLI.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-30-memory-pass-bench-design.md`

## Global Constraints

- Продукт, вбудовані промпти, SPEC.MD не змінюються (стенд у SPEC.MD описано лише щодо wire-версій; K4 додавали так само).
- Запити K1, K2, K2u, K3, K4 не змінюються; хеші їхніх побудов не змінюються.
- Прохід — байт у байт `pass.txt` PR #373; `pass_id() == '7e947b99ce99'`; ліміт 8 `facts.add`; у накладку — лише `facts.add`, чий текст є серед `add` з `category == 'facts'` відповіді.
- Пам'ять V0 і Ревізор — `claude-haiku-5-5` без effort; прохід — `claude-sonnet-5-5`, effort `medium`.
- Набір `dev`, `--subset head-55k-each`, `--repeats 3`; `heldout` не відкривати. Корінь стендів — `bench_paths` (`C:\work\bench`).
- Межа експерименту $15 приросту `spend.json` від маркера; перевірка перед кожним платним викликом обох транспортів; загальна межа $50 лишається.
- Відмова проходу: до `MEMORY_RETRIES` повторів із сіллю, далі сцена без записів проходу й id у `stats['pass_failed']`; обрізана відповідь — одразу так само.
- Суддя пам'яті: agy `gemini-4-argon` (запасний `gemini-3.8-flash`), лише читання, без знахідок у пакеті.
- Правило відповіді §4 спеки: «непереконливо» → «ні» (`L(K1f) ≥ L(K1)`) → «так» (`L(K1f) = 0`, повнота +0.11, хибні тривоги ≤ K1 + 0.5/10 тис.) → «частково»; `L(K1) = 0` → «не перевірювана».

## Review Focus

- Відповідь проходу з `timeline.add` чи закриттям лінії (wire перекладає в `facts.add` з текстом розв'язки) — у накладку не потрапляє.
- Прохід на першій сцені книжки 2 (минуле — знімок старту накладки) — запит будується від знімка накладки, журнал валідний.
- Повторний запуск після `BUDGET STOP` посеред побудови — маркер старту не переписується, межа рахується від першого старту.
- Помилка, у якої сцена факту = сцена помилки (пам'ять ні до чого) — у пакет судді не йде, у звіті «н/з», в `L` не рахується.
- Суддя пропустив помилку чи дав чужий id запису — `--ingest` падає з назвою помилки.

---

### Task 1: Прохід і конфігурація K1f

**Files:**
- Create: `scripts/continuity_bench/fact_pass.py`, `scripts/continuity_bench/prompts/stable_facts_pass_en_v1.txt` (копія `docs/superpowers/specs/2026-11/2026-11-29-memory-fact-pass-probe/pass.txt` байт у байт)
- Modify: `scripts/continuity_bench/inputs.py`
- Test: `tests/continuity_bench/test_cb_fact_pass.py`; `tests/continuity_bench/test_cb_inputs.py::test_configs`

**Interfaces:**
- Produces (`fact_pass`): `PASS_LINE`, `PASS_LIMIT`, `PASS_FACTS_LIMIT = 8`, `V1_ANCHOR`, `V2_ANCHOR` — рядки з `pass_probe.py` / `probe.py` дослівно; `pass_head() -> str`; `pass_id() -> str`; `pass_system(base: str) -> str` (ValueError, якщо якір не рівно один); `pass_limit()` — контекстний менеджер, як у `pass_probe.py`; `kept_facts(new_events: list[MemoryEvent], reply: str) -> list[MemoryEvent]`.
- Produces (`inputs`): `CONFIGS = ('K1', 'K2', 'K2u', 'K3', 'K4', 'K1f')`; `build_series(..., pass_transport=None)` — для K1f обов'язковий (ValueError без нього); `prompt_hash(..., pass_transport=None)` для K1f містить `pass_transport.model`, `.effort`, `pass_id()`; `BuiltSeries.stats['pass_calls']`, `stats['pass_failed']: list[str]`.

- [ ] **Step 1: тести** у `test_cb_fact_pass.py` (фікстури — як у `test_cb_inputs.py`; фейковий транспорт проходу повертає валідну відповідь wire v5 з двома `facts.add` і одним `timeline.add`):
  - `test_pass_id_matches_pr373`: `pass_id() == '7e947b99ce99'`.
  - `test_k1f_memory_requests_equal_k1`: тексти `user` і `system` запитів етапу `memory` основного транспорту K1f == K1.
  - `test_k1f_overlay_keeps_only_pass_facts`: у журналі кожної сцени K1f є обидва `facts.add` проходу, немає його `timeline.add`; усі записи K1 цієї сцени теж є.
  - `test_k1f_pass_sees_overlay_and_crosses_books`: запит проходу другої сцени містить факт проходу першої; факт першої книжки є в журналі першої сцени книжки 2.
  - `test_k1f_pass_failure_leaves_scene_without_records`: транспорт проходу щоразу повертає зламаний JSON → побудова не падає, `stats['pass_failed'] == [ids усіх сцен]`, журнали K1f == журнали K1 за `claim_id`.
  - `test_k1f_requires_pass_transport`: `build_series(..., 'K1f', t, ...)` без `pass_transport` → ValueError.
  - `test_k1f_hash_covers_pass_model`: два транспорти проходу з різною моделлю → різні `prompt_hash`; хеш K1 не залежить від `pass_transport`.
  - `test_configs` у `test_cb_inputs.py` — новий кортеж.
- [ ] **Step 2:** `C:/Projects/text-generator/.venv/Scripts/python.exe -m pytest tests/continuity_bench/test_cb_fact_pass.py tests/continuity_bench/test_cb_inputs.py -q` → FAIL (немає модуля).
- [ ] **Step 3:** реалізувати `fact_pass.py` (функції — перенесення з `pass_probe.py` без зміни текстів; `pass_head` читає файл у `prompts/`, `.strip()`) і K1f в `_build`: після `_memory` сцени — `_pass(pass_transport, pass_role, state, item, overlay, numbers, text, stats)`: запит `mirror.memory_request(pass_role, state, item, overlay, text, numbers)`, системний `pass_system(request.system)`, виклик `transport.call('memory', ..., label=f'pass:{item.id}', salt=...)`, розбір `mirror.parse_answer(pass_role, request, overlay, overlay_sources, reply, ...)` під `pass_limit()`, `kept_facts(journal.events[len(overlay.events):], reply)`; накладка = `before.events + new_k1 + kept`, `validate_memory_journal`; перехід між книжками — як K4. `pass_role = mirror.memory_role(pass_transport.settings.provider)`.
- [ ] **Step 4:** тести → PASS; увесь `tests/continuity_bench` → PASS (хеші K1–K4 незмінні: наявні тести кешу проходять).
- [ ] **Step 5:** commit `feat(continuity-bench): конфігурація K1f — прохід «сталі факти» накладкою на K1`.

### Task 2: CLI — модель проходу, межа експерименту, план

**Files:**
- Modify: `scripts/continuity_bench/run.py`
- Test: `tests/continuity_bench/test_cb_cli.py`

**Interfaces:**
- Consumes: `build_series(..., pass_transport=)`, `prompt_hash(..., pass_transport=)`, `fact_pass.pass_id`.
- Produces: прапорці `--pass-model`, `--pass-effort`, `--run-cap USD`; `ORDER` з `'K1f'` після `'K4'`; `MEMORY_GROUP['K1f'] = 'plain'`; `PARTNER['K1f'] = 'K1'`; ідентичність прогону містить `pass_model`, `pass_effort`, `pass_id` (лише коли K1f у конфігураціях); маркер `out_dir/'spend-start.json'` `{"spent": "<Decimal>"}`, що пишеться лише якщо його немає.

- [ ] **Step 1: тести** у `test_cb_cli.py`:
  - `test_k1f_refused_without_pass_model`: `--configs K1f` без `--pass-model` → `Refused`.
  - `test_run_cap_stops_before_call`: облік з витратами 10, маркер старту 10, `--run-cap 15`, оцінка виклику 6 → `BudgetExceeded` до виклику клієнта (клієнт-фейк фіксує 0 викликів) для обох транспортів.
  - `test_run_cap_marker_not_rewritten`: другий `execute` з тим самим `out_dir` читає старий маркер.
  - `test_plan_has_pass_line`: `plan()` для K1f має рядок етапу проходу з ціною `--pass-model` (з виміряних викликів, інакше $0.052 за виклик, позначено як припущення).
  - `test_k1f_check_uses_char_budget`: `run_check` для K1f отримує `char_budget` (не None).
- [ ] **Step 2:** FAIL. **Step 3:** реалізувати: другий `Metered(args.pass_model, ledger, ..., effort=args.pass_effort, log_path=out_dir/'calls.jsonl')` з тим самим обʼєктом `Ledger`; `ledger.cap = min(CAP_USD, start + run_cap)`; `build_series(..., pass_transport=pass_t if c == 'K1f' else None)`. **Step 4:** PASS; увесь `tests/continuity_bench` → PASS.
- [ ] **Step 5:** commit `feat(continuity-bench): модель проходу й межа експерименту для K1f`.

### Task 3: Суддя пам'яті

**Files:**
- Create: `docs/superpowers/specs/2026-11/2026-11-30-memory-pass-bench/fact_judge.py`, `.../judge-task.md`, `.../test_fact_judge.py`

**Interfaces:**
- Consumes: `runs/<label>/results.json` (`build_stats[<config>:patched]['built']` → `ROOT/'built'/<stem>.pkl`, `runs[*].inputs_log`, `metrics`), `score._Index`, `score._memory_before`, `score.candidate_events`, `corpus` стенда.
- Produces:
  - `pack(label, out: Path)` → `out/TASK.md` (= `judge-task.md`), `out/patches/<id>.json` `{"id", "fact_quote", "note", "records": [{"id": "r01", "text"}]}` (записи K1, K1f, K4 перед сценою помилки, дублікати за текстом злиті, порядок — `random.Random(patch.id)`), `map.json` `{patch: {"r01": {"configs": [...], "claims": {"K1": "mc_…"}}}}`; помилки з `fact_scene == error_scene` — у `map.json` як `"n/a"`, без файлу.
  - `ingest(answer: dict, mapping: dict) -> dict[str, dict]` — `{patch: {"present": bool, "records": [ids]}}`; SystemExit на пропущену помилку, чужий id, не булеве значення.
  - `extraction_loss(verdicts, mapping, config) -> int`; `in_input(verdicts, mapping, config, inputs_log) -> dict[str, bool]`.
  - `verdict(l_k1, l_k1f, recall_k1, recall_k1f, fa_k1, fa_k1f, inconclusive: bool) -> str` — `'непереконливо' | 'не перевірювана' | 'ні' | 'так' | 'частково'`.
  - `--report LABEL` → `report.json` і таблиця 9 помилок.

- [ ] **Step 1: тести:** пакет без полів `finding`, `error_quote`, `scene` знахідок; записи двох конфігурацій перемішані (не згруповані за джерелом); `ingest` без однієї помилки → SystemExit з її id; `verdict` — по кейсу на кожну гілку в порядку §4; `extraction_loss` рахує помилку, деталь якої є лише в записі K1f, як втрату K1 і не втрату K1f.
- [ ] **Step 2:** FAIL. **Step 3:** реалізувати. **Step 4:** PASS.
- [ ] **Step 5:** commit `feat(probe): суддя пам'яті K1f`.

### Task 4: Прогін і звіт

- [ ] **Step 1:** `run.py --plan --set dev --subset head-55k-each --configs K1,K4,K1f --model claude-haiku-5-5 --pass-model claude-sonnet-5-5 --pass-effort medium --repeats 3` → оцінка ≤ $15 (інакше стоп і питання власникові).
- [ ] **Step 2:** той самий рядок із `--paid --run-cap 15 --label k1f-haiku`.
- [ ] **Step 3:** `fact_judge.py --pack k1f-haiku <тека>`; agy за `agy/run_agy.py` PR #373; `--ingest`; `--report k1f-haiku`.
- [ ] **Step 4:** `README.md` додатка: вердикт, таблиця 9 помилок (пам'ять / вхід / діагноз стенда для K1, K1f, K4), повнота й хибні тривоги, відмови проходу, вартість від маркера, як відтворити. Commit `docs(probe): результати K1f`.

### Task 5: Перевірка й PR

- [ ] **Step 1:** `python scripts/check_docs.py`; `scripts/verify.py` прямо з worktree інтерпретатором основної теки.
- [ ] **Step 2:** крос-рев'ю `--author claude`, правки.
- [ ] **Step 3:** PR на `main` (користувацька документація не змінюється — стенд і проба, продукт без змін), оновити основну теку без `reset --hard`/`clean`.
