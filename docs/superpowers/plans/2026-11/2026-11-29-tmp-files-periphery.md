# Схема тимчасових файлів — периферія: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Стенди з обліком витрат беруть корінь із `C:\work\bench` (налаштовується), тимчасові теки браузерних тестів і знімків ідуть у контейнери скрипта прибирання, правила й документація описують нову схему.

**Architecture:** Спільний модуль `scripts/bench_paths.py` дає корінь стендів і відмовляє, якщо налаштований корінь лежить у `C:\tmp`. Стенди беруть `ROOT` звідти; тести, як і раніше, підміняють `ROOT` на `tmp_path`. Браузерний сервер і `capture_screenshots.py` за замовчуванням пишуть у `C:\tmp\browser` і `C:\tmp\shots`.

**Tech Stack:** Python 3.12, pytest 9.1.1, Windows.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-29-tmp-files-scheme-design.md` (затверджено 2026-11-29), розділи «Проєкт змін» 2, 3, 5. Ядро вже на гілці: `scripts/sweep_tmp.py`, вимога `DEV-TMP` (S01–S05), `tests/conftest.py` з `SHORT_TEMPROOT`.

## Global Constraints

- Корінь стендів за замовчуванням — `C:\work\bench`; змінна — `OBSCURA_BENCH_DIR`; імена тек — `continuity-bench`, `editor-bench`, `rag-bench`.
- Стенд відмовляє (`ValueError`), якщо налаштований корінь (змінна або значення за замовчуванням) лежить у `C:\tmp` або дорівнює йому.
- Тимчасові корені: браузерні тести — `C:\tmp\browser`, знімки — `C:\tmp\shots`; `OBSCURA_BROWSER_TEST_ROOT` і `--work-dir` лишаються.
- Історичні журнали, звіти й завершені плани зі старими шляхами `C:\tmp\...` не переписуються.
- Мова документації — українська; маркери OpenSpec англійські; новий Scenario — з якорем і записом у traceability; `PYTHONUTF8=1 python scripts/check_docs.py` зелений.

## Review Focus

- `OBSCURA_BENCH_DIR=C:\tmp\x` або `C:\TMP` (інший регістр) → стенд відмовляє (тест у Task 1).
- Тести стендів підміняють `ROOT` на `tmp_path` під `C:\tmp\pt` → не падають (наявні тести стендів мають пройти без змін).
- `C:\tmp` не вдається створити → набір тестів не падає на імпорті conftest, а бере системний TEMP (Task 2).
- Користувач задав `PYTEST_DEBUG_TEMPROOT` → conftest його не перекриває (тест у Task 2).
- `capture_screenshots.py` без `--work-dir` на машині без `C:\tmp\shots` → тека створюється (Task 2).

---

### Task 1: Корінь стендів

**Files:**
- Create: `scripts/bench_paths.py`
- Modify: `scripts/continuity_bench/corpus.py:14`, `scripts/editor_bench/stand.py:13,20` (docstring), `scripts/editor_bench/run.py:9` (docstring)
- Modify: `docs/research/2026-11-08-memory-scaling-retrieval.md:536-559` (інструкції повторного запуску rag-bench: `C:/tmp/rag-bench` → `C:/work/bench/rag-bench`)
- Modify: `SPEC.MD` (DEV-TMP: речення про корінь стендів; новий `DEV-TMP-S06 — Корінь стендів поза C:\tmp`), `docs/verification/traceability.json`
- Test: `tests/test_bench_paths.py`

**Interfaces:**
- Produces (`scripts/bench_paths.py`, лише stdlib):
  - `DEFAULT_ROOT = Path(r'C:\work\bench')`, `ENV = 'OBSCURA_BENCH_DIR'`, `TMP = Path(r'C:\tmp')`
  - `bench_root() -> Path` — `Path(os.environ[ENV])`, якщо задано й непорожнє, інакше `DEFAULT_ROOT`; абсолютний шлях; якщо `resolve()` дорівнює `TMP.resolve()` або лежить під ним → `ValueError` з поясненням українською.
  - `bench_dir(name: str) -> Path` — `bench_root() / name`.
- `corpus.ROOT = bench_dir('continuity-bench')`, `stand.ROOT = bench_dir('editor-bench')` — обчислюються при імпорті (тести й далі підміняють `ROOT`).

- [ ] **Step 1: Failing tests** (`@pytest.mark.req('DEV-TMP')`):
  - `test_default_root_is_work_bench` — без змінної (`monkeypatch.delenv`) → `bench_root() == Path(r'C:\work\bench')`, `bench_dir('editor-bench') == Path(r'C:\work\bench\editor-bench')`.
  - `test_env_overrides_root` — `OBSCURA_BENCH_DIR=<tmp_path поза C:\tmp>` → корінь дорівнює йому. (tmp_path лежить у `C:\tmp\pt`, тож для цього тесту взяти `Path.home()/'bench-test-not-created'` — тека не створюється, `bench_root` її не створює.)
  - `test_root_inside_tmp_is_refused` — `C:\tmp`, `C:\tmp\bench`, `C:\TMP\Bench` → `ValueError`.
  - `test_stands_use_bench_root` — `corpus.ROOT == bench_dir('continuity-bench')` і `stand.ROOT == bench_dir('editor-bench')` при чистому середовищі (імпорт модулів — як у наявних тестах стендів).
- [ ] **Step 2: Run, expect FAIL** `python -m pytest tests/test_bench_paths.py -q`.
- [ ] **Step 3: Implement** модуль і зміни `ROOT`; запобіжник `editor_bench.stand.isolated` лишається як є (порівнює з `ROOT`).
- [ ] **Step 4: Run, expect PASS** `python -m pytest tests/test_bench_paths.py tests/continuity_bench tests/editor_bench -q`.
- [ ] **Step 5: SPEC і матриця.** У переліку дій журналу DEV-TMP (`delete`, `would-delete`, `skip-worktree`, `blocked`, `report`) додати `skip-fresh`. DEV-TMP: «Дані стендів з обліком витрат лежать у корені стендів (`OBSCURA_BENCH_DIR`, типово `C:\work\bench`); стенд відмовляє, якщо корінь у `C:\tmp`». `DEV-TMP-S06`: GIVEN `OBSCURA_BENCH_DIR` вказує в `C:\tmp`; WHEN стенд визначає свій корінь; THEN він відмовляє до будь-якого запису → `test_root_inside_tmp_is_refused`, `test_default_root_is_work_bench`, `test_env_overrides_root`, `test_stands_use_bench_root`. `check_docs.py` → 0.
- [ ] **Step 6: Commit** `feat(bench): корінь стендів C:\work\bench поза зоною прибирання`.

### Task 2: Тимчасові корені тестів, браузера й знімків

**Files:**
- Modify: `tests/conftest.py` (блок `SHORT_TEMPROOT`)
- Modify: `tests/test_tmp_root.py`
- Modify: `tests/web/browser/server.py:109` (`Path('C:/tmp')` → `Path(r'C:\tmp\browser')`)
- Modify: `scripts/capture_screenshots.py:7,446,449` (типово `C:\tmp\shots`, створити з `parents=True`)

**Interfaces:**
- Consumes: `SHORT_TEMPROOT` з ядра.
- Produces: функція в `tests/conftest.py` `_short_temproot(env: dict, is_windows: bool, mkdir) -> str | None` — повертає значення для `PYTEST_DEBUG_TEMPROOT` або `None` (не ставити): `None`, якщо не Windows або змінна вже задана; якщо `mkdir(SHORT_TEMPROOT)` кидає `OSError` → `None` (системний TEMP). Модульний код викликає її й ставить змінну лише для не-`None`.

- [ ] **Step 1: Failing tests** у `tests/test_tmp_root.py` (`@pytest.mark.req('DOCS-STATUS')`):
  - `test_explicit_temproot_is_not_overridden` — `_short_temproot({'PYTEST_DEBUG_TEMPROOT': 'X:\\a'}, True, mkdir)` → `None`, `mkdir` не викликано.
  - `test_unwritable_short_root_falls_back` — `mkdir`, що кидає `OSError` → `None`.
  - `test_short_root_on_windows` — порожнє env, `mkdir` без помилки → `r'C:\tmp\pt'`; не Windows → `None`.
  - Змінити `test_basetemp_is_short_and_outside_checkout`: межу `<= 60` перевіряти лише коли `PYTEST_DEBUG_TEMPROOT == r'C:\tmp\pt'` (гілка Windows за замовчуванням); перевірку «поза checkout» лишити безумовною.
  - Map нові тести в `DOCS-STATUS-S04`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `_short_temproot` і заміну модульного коду; дефолти браузерного сервера й знімків (у `capture_screenshots.py`: `base = Path(r'C:\tmp\shots')`; `base.mkdir(parents=True, exist_ok=True)` у `try`, при `OSError` — `dir=None`).
- [ ] **Step 4: Run, expect PASS** `python -m pytest tests/test_tmp_root.py -q`; `check_docs.py` → 0.
- [ ] **Step 5: Commit** `feat(tests): стійкий тимчасовий корінь; браузер і знімки в контейнерах прибирання`.

### Task 3: Правила й документація (лише текст; виконується інлайн контролером)

**Files:**
- Modify: `AGENTS.md:13` — замінити правило на:
  `- Windows: тимчасові теки pytest — у \`C:\tmp\pt\` (ротація pytest, ставить \`tests/conftest.py\`), тож \`scripts/verify.py\` і повний pytest запускайте прямо з будь-якого checkout, зокрема \`.claude/worktrees/...\`; detached worktree і junction для цього не потрібні. \`C:\tmp\` — одноразова зона: \`scripts/sweep_tmp.py\` щодня видаляє там одиниці, старші за 7 днів, тому нічого цінного туди не кладіть. Тимчасові файли моделей — у теку сесії, а без неї — у \`C:\tmp\scratch\`. Дані стендів з обліком витрат — у корені стендів (\`OBSCURA_BENCH_DIR\`, типово \`C:\work\bench\`). Моделі не запускають \`sweep_tmp.py --apply\` і не реєструють завдання Планувальника без явної згоди власника.`
- Modify: `CONTRIBUTING.md:28` — «Тимчасові тестові дані pytest створює поза checkout: на Windows у `C:\tmp\pt` (ротація, 3 останні сесії), інакше в системному TEMP.»
- Modify: `docs/verification/manual.md:514` — «(Windows: C:/tmp)» → «(Windows: C:/tmp/browser)».
- Commit: `docs: правила тимчасових файлів, корінь стендів і прибирання`; у повідомленні — «Користувацька документація сайту не змінюється: внутрішній процес розробки».

## Після периферії

1. Повний `PYTHONUTF8=1 python scripts/verify.py` прямо з `.claude/worktrees/tmp-scheme` (перевірка заявки «verify з довгого шляху»); результат — в опис PR.
2. Фінальне рев'ю периферії → cross-review гілки → PR на `main`.
3. Поза репозиторієм, після злиття: оновити пам'ять Claude (`scratch-dirs-under-tmp`, `worktrees-inside-repo`, `official-python-for-builds`); перенести стенди `Move-Item` у `C:\work\bench` і перевірити `spend.json`; сухий прогін `sweep_tmp.py` показати власнику; реєстрація завдання — лише з його згоди (команда з `--install-task`, у cmd.exe; згадати, що `/ST 12:00` не надолужує пропущений день).
