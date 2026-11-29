# Проба Sonnet 5.5 для пам'яті — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Відповісти «так / частково / ні» на два питання: чи V0 на Sonnet 5.5 сам записує побіжні сталі факти, і чи прохід «сталі факти» на Sonnet закриває пропуски проходу Haiku.

**Architecture:** Скрипт `sonnet_probe.py` у додатку імпортує `pass_probe.py` PR #373 за шляхом (а через нього `probe.py` PR #370). Записи Haiku відтворюються з кешу офлайн і звіряються з `results.jsonl` PR #373; Sonnet — платні виклики з тим самим запитом, іншим провайдером. Один пакет судді на набір містить записи всіх джерел без позначки, звіт рахує частки по джерелах і вердикти за правилами §4 спеки.

**Tech Stack:** Python 3.12 (`.venv`), `scripts/continuity_bench` (mirror, transport, ledger), agy CLI.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-29-memory-sonnet-probe-design.md`

## Global Constraints

- Продукт, вбудовані промпти, `scripts/continuity_bench`, SPEC.MD не змінюються; `pass_probe.py`, `pass.txt`, `judge-task.md` PR #373 — лише імпорт і читання.
- Джерело `C:\tmp\continuity-bench` лише читається; `heldout` не відкривати.
- Робоча копія — `scratchpad/work` PR #370/#373; маркер витрат `sonnet-start.json`; межа $4.5 приросту `spend.json`.
- Модель `claude-sonnet-5-5`, effort `medium`; Haiku — `claude-haiku-5-5` без effort, лише з кешу (Offline), некешований виклик — SystemExit.
- Солі: V0 Haiku `probe:V0:rep{r}`, прохід Haiku `pass:7e947b99ce99:rep{r}`, V0 Sonnet `sonnet:V0:rep{r}`, прохід Sonnet `sonnet:pass:7e947b99ce99:rep{r}`; 3 повтори.
- Сцени: латки anne1-002, anne1-004, anne1-007, anne1-012, anne1-025 (лише V0); новий контроль anne1-011, anne1-018, anne1-027, anne2-003, anne2-012, anne2-030 (V0 і прохід).
- Порядок платних викликів — за повтором (усі 17 пар повтору 0, потім 1, потім 2).
- `output_limit` — рядок з `error`, виміряний; інші `TransportError` зупиняють скрипт.
- Суддя agy `gemini-4-argon`, запасний `gemini-3.8-flash` на обидва пакети; завдання судді — `judge-task.md` PR #373 без змін.
- Правила відповіді (§4): Δ = частка контролю Sonnet − Haiku того самого джерела; Q1: Δ < 0.10 → «ні»; ≥ 4/5 латок і ≥ 2/3 контролю → «так»; інакше «частково». Q2: Δ < 0.10 → «ні»; ≥ 2/3 і 0 записів проходу Sonnet без підтримки → «так»; інакше «частково». Лише повні повтори; латка — ≥ ⌈2n/3⌉ повторів.

## Review Focus

- Межа бюджету спрацювала посеред повтору: мірка бере лише повні повтори, база Haiku обрізана до тих самих n, звіт називає n.
- Обрізана відповідь Sonnet (`output_limit`): рядок з `error`, повторний запуск її не оплачує.
- Латка, вже присутня в пам'яті перед сценою (`already_in_memory`): не рахується в мірці, як у PR #373.
- Записи Haiku з кешу відрізняються від `results.jsonl` PR #373: `--check` падає з назвою сцени й повтору.
- Суддя пропустив повтор чи дав чужий id запису: `ingest` падає (перевикористовується `pass_probe.ingest`).

---

### Task 1: Виклики й перевірка

**Files:**
- Create: `docs/superpowers/specs/2026-11/2026-11-29-memory-sonnet-probe/sonnet_probe.py`
- Create: `docs/superpowers/specs/2026-11/2026-11-29-memory-sonnet-probe/test_sonnet_probe.py`

**Interfaces:**
- Consumes: `pass_probe` (імпорт за шляхом): `probe`, `targets(scope, corp)`, `pass_system(base)`, `pass_id()`, `pass_limit()`, `split_records(...)`, `RESULTS` (results.jsonl PR #373, лише читання), `transport_mod`, `mirror`, `Ledger`.
- Produces:
  - `SOURCES = ('haiku_v0', 'haiku_pass', 'sonnet_v0', 'sonnet_pass')`; `pairs() -> list[tuple[str, str, str]]` — (scope, scene, source) для 5 латок × V0 обох моделей і 6 сцен контролю × 4 джерела.
  - `rep_major(items: list, repeats: int) -> list[tuple[item, int]]` — усі items повтору 0, потім 1, …
  - `cmd_check(work)`, `cmd_paid(work, paid: bool)`.
  - `results.jsonl` рядки `{scope, source, scene, rep, records:[{category, operation, text}], dropped, error?, prompt_tokens, completion_tokens, usd, cached}`; Haiku-рядки пишуться `--check` з кешу (usd 0, cached true).

- [ ] **Step 1: тести чистих функцій** у `test_sonnet_probe.py`: `rep_major(['a','b'], 3) == [('a',0),('b',0),('a',1),('b',1),('a',2),('b',2)]`; `len(pairs()) == 5*2 + 6*4`.
- [ ] **Step 2:** Запустити `.venv/Scripts/python -m pytest <тека>/test_sonnet_probe.py -q` → FAIL (модуля немає).
- [ ] **Step 3:** Реалізувати `pairs`, `rep_major`, транспорти: Haiku — `Transport(HAIKU, …, probe.Offline())`, Sonnet — `Transport('claude-sonnet-5-5', …, effort='medium')`; роль кожного джерела — `probe.role_for(transport)`.
- [ ] **Step 4:** Тест → PASS.
- [ ] **Step 5: `--check`** (без мережі): для кожної сцени тіло запиту Sonnet дорівнює тілу Haiku того самого виду (V0 / прохід), якщо прибрати поле моделі; усі 33+18 відповідей Haiku відтворюються з кешу, їхні записи (через `parse_answer`, `pass_limit`, `split_records`) рівні записам `RESULTS` PR #373 (`kind` v0 / pass `7e947b99ce99`) — інакше SystemExit з назвою сцени й повтору; Haiku-рядки дописуються в `results.jsonl` додатка. Перевірка з навмисно зміненою сіллю Haiku → `UNCACHED CALL`.
- [ ] **Step 6: `--plan` / `--paid`:** `rep_major` по 17 платних парах; пропуск уже виміряних (source, scene, rep); маркер `sonnet-start.json`; `spent + estimate > 4.5` → `BUDGET STOP`; `TransportError` з `category == 'output_limit'` → рядок з `error` і оплаченими токенами з `transport.last`; інші — зупинка. `--plan` друкує кількість викликів і кошторис.
- [ ] **Step 7:** Запустити `--check` і `--plan` на робочій копії; очікування: `check: ok`, 51 платний виклик, кошторис ≤ ~$6.2 за оцінкою транспорту.
- [ ] **Step 8:** Commit `feat(probe): Sonnet 5.5 — виклики й перевірка кешу Haiku`.

### Task 2: Суддя й звіт

**Files:**
- Modify: `sonnet_probe.py` (режими `--pack-judge`, `--ingest`, `--report`), `test_sonnet_probe.py`

**Interfaces:**
- Consumes: `pass_probe.ingest`-логіка (мапа джерел, сувора перевірка), `probe.has_rule`, `probe.MEASURE`.
- Produces:
  - `complete_reps(rows: dict, pairs) -> int` — кількість повних повторів (усі пари мають рядок, зокрема з `error`).
  - `share(verdicts, source, n) -> float` — частка фактоповторів контролю (без `already_in_memory`) у повторах `< n`.
  - `verdict_q1(delta, patches_passed: int, control: float) -> str`, `verdict_q2(delta, control: float, unsupported: int) -> str` — `'ні' | 'так' | 'частково'`.
  - Пакети `judge/<scope>-sonnet-map.json`, вердикти `judge/<scope>-sonnet-verdicts.jsonl`.

- [ ] **Step 1: тести:** `verdict_q1(0.05, 5, 0.9) == 'ні'`; `verdict_q1(0.6, 4, 0.7) == 'так'`; `verdict_q1(0.2, 2, 0.3) == 'частково'`; `verdict_q2(0.09, 0.8, 0) == 'ні'`; `verdict_q2(0.3, 0.7, 1) == 'частково'`; `verdict_q2(0.3, 0.7, 0) == 'так'`; `complete_reps` з відсутнім одним рядком повтору 2 → 2; `share` рахує лише повтори `< n`.
- [ ] **Step 2:** Тести → FAIL; реалізувати; тести → PASS.
- [ ] **Step 3: `--pack-judge`:** як `pass_probe.cmd_pack_judge`, але пул повтору — записи всіх джерел набору (латки: haiku_v0, sonnet_v0; контроль: усі 4), seed `scene:rep`, мапа id → source; `TASK.md` = `judge-task.md` PR #373.
- [ ] **Step 4: `--ingest`:** та сама сувора перевірка, що `pass_probe.ingest` (пропущений повтор, чужі ключі, не булеві значення → SystemExit); тест на пропущений повтор → SystemExit із назвою сцени.
- [ ] **Step 5: `--report`:** n; по джерелах — частка контролю, латки мірки (≥ ⌈2n/3⌉), середнє `facts.add` на відповідь, без підтримки, дублікати до пам'яті, помилки (окремо `output_limit`); Δ і вердикти Q1, Q2; об'єднання V0+прохід кожної моделі проти порогу; d05; правило ключових слів; токени й USD Sonnet; база Haiku проти чисел PR #373 (V0: латки 1 з 5, контроль 0.099; прохід: контроль 0.469).
- [ ] **Step 6:** Commit `feat(probe): суддя й звіт проби Sonnet`.

### Task 3: Прогін і звіт

- [ ] **Step 1:** `--paid` (бюджет погоджено власником у спеці: $4.5).
- [ ] **Step 2:** `--pack-judge` для латок і контролю, `agy/run_agy.py` PR #373 по разу на пакет, відповіді в `judge/`, `--ingest`.
- [ ] **Step 3:** `--report` обох наборів; README додатка: відповіді на питання 1 і 2 з числами, таблиці по джерелах, ціна виклику Sonnet, витрати від маркера, спірні вердикти судді, як відтворити.
- [ ] **Step 4:** Commit `docs(probe): результати проби Sonnet`.

### Task 4: Перевірка й PR

- [ ] **Step 1:** `python scripts/check_docs.py`; `scripts/verify.py` з `C:/tmp/<коротка>` (detached worktree, junction на `.venv` і `frontend/node_modules`, прибрати через `cmd /c rmdir`).
- [ ] **Step 2:** Крос-рев'ю PR (`--author claude`), правки.
- [ ] **Step 3:** PR до main (залежить від PR #373; користувацька документація не змінюється — проба без продукту), посилання; оновити основну теку без `reset --hard`/`clean`.
