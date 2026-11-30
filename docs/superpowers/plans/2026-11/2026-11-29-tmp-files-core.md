# Схема тимчасових файлів — ядро: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** pytest і `verify.py` пишуть тимчасові теки в короткий корінь `C:\tmp\pt` з ротацією, а перевірений скрипт `scripts/sweep_tmp.py` прибирає в `C:\tmp` одиниці, старші за 7 днів, не заходячи в junctions і не чіпаючи worktree та стенди.

**Architecture:** `--basetemp` зникає з `pyproject.toml` і `verify.py`; `tests/conftest.py` на Windows ставить `PYTEST_DEBUG_TEMPROOT=C:\tmp\pt`, і pytest сам тримає 3 останні сесії. Скрипт прибирання — один модуль stdlib: план (що видалити, що пропустити, що блокує) окремо від виконання; виконання — обхід `os.scandir` знизу вгору без переходу за reparse point.

**Tech Stack:** Python 3.12 stdlib, pytest 9.1.1, Windows (junction — `mklink /J` у тестах).

**Spec:** `docs/superpowers/specs/2026-11/2026-11-29-tmp-files-scheme-design.md` (затверджено 2026-11-29). Цей план — ядро (розділи «Проєкт змін» 1 і 4). Периферія (розділи 2, 3, 5: браузерні тести й знімки, корінь стендів `C:\work\bench`, AGENTS.md, пам'ять, документація) — окремий план після рев'ю ядра; усе — один PR.

## Global Constraints

- Корінь прибирання — константа `C:\tmp`; поріг — 7 діб; контейнери — `pt`, `browser`, `shots`, `scratch`; службова тека — `_sweep`; імена стендів — `continuity-bench`, `editor-bench`, `rag-bench`.
- Тимчасовий корінь pytest на Windows — `C:\tmp\pt`; задане користувачем `PYTEST_DEBUG_TEMPROOT` не перекривається.
- Скрипт: лише stdlib; ніякого `shutil.rmtree`; без `--apply` нічого не змінює.
- Хук `block-recursive-delete.js` блокує в командах оболонки рядки `rmtree(`, `Directory.Delete`, `rm -r` тощо — не вживати їх у командах; у коді скрипта вони й не потрібні.
- Мова документації — українська; маркери OpenSpec англійські; кожен новий Scenario — у `docs/verification/traceability.json` з конкретним тестом; `python scripts/check_docs.py` зелений.
- Тести запускати `C:\Projects\text-generator\.venv\Scripts\python.exe -m pytest` з кореня worktree.

## Review Focus

- Junction усередині старої одиниці вказує на теку поза коренем → посилання знято, ціль із вмістом ціла (тест у Task 2).
- Одиниця, у якій старі лише верхні теки, а глибоко є свіжий файл → не видаляється (вік за найсвіжішим mtime у дереві, Task 2).
- Файл «лише читання» в одиниці → видаляється після зняття атрибута; файл, заблокований іншим процесом → одиниця лишається, помилка в журналі, решта одиниць обробляється (Task 2).
- `--root` вказує на корінь диска або шлях, що сам є junction → відмова до будь-якої дії (Task 2).
- Скрипт запущено, поки в `C:\tmp` лежить стенд або worktree → стенд блокує весь `--apply`, worktree пропускається (Task 2).

---

### Task 1: Короткий тимчасовий корінь pytest і verify

**Files:**
- Modify: `pyproject.toml:49` (прибрати `--basetemp=.pytest-tmp` з `addopts`; якщо інших опцій немає — прибрати рядок)
- Modify: `tests/conftest.py` (після блоку `_SRC`)
- Modify: `scripts/verify.py:104` (без `--basetemp`)
- Modify: `SPEC.MD` — `PUB-001-S02`, `DOCS-STATUS`, новий Scenario `DOCS-STATUS-S04`
- Modify: `docs/verification/traceability.json`
- Test: `tests/test_tmp_root.py` (новий), `tests/test_verification_report.py`

**Interfaces:**
- Produces: `tests/conftest.py` — константа `SHORT_TEMPROOT = Path(r'C:\tmp\pt')`; на `os.name == 'nt'` і без `PYTEST_DEBUG_TEMPROOT` у середовищі — `os.environ['PYTEST_DEBUG_TEMPROOT'] = str(SHORT_TEMPROOT)` і `SHORT_TEMPROOT.mkdir(parents=True, exist_ok=True)` на рівні модуля (до першого `tmp_path`).

- [ ] **Step 1: Failing tests.** У `tests/test_tmp_root.py`:

```python
@pytest.mark.req('DOCS-STATUS')
def test_basetemp_is_short_and_outside_checkout(tmp_path_factory):
    base = tmp_path_factory.getbasetemp().resolve()
    repo = Path(__file__).resolve().parents[1]
    assert not base.is_relative_to(repo)
    if os.name == 'nt' and os.environ.get('PYTEST_DEBUG_TEMPROOT') == r'C:\tmp\pt':
        assert base.is_relative_to(Path(r'C:\tmp\pt'))
    assert len(str(base)) <= 60   # тести додають до 173 символів; межа 259

@pytest.mark.req('DOCS-STATUS')
def test_pyproject_does_not_pin_basetemp():
    text = (Path(__file__).resolve().parents[1]/'pyproject.toml').read_text(encoding='utf-8')
    assert '--basetemp' not in text
```

У `tests/test_verification_report.py` — `test_verify_does_not_pass_basetemp`: викликати `run_verification` з фальшивим `runner`, який запам'ятовує `command` і пише мінімальний валідний junit XML за шляхом з `--junitxml=`; перевірити `not any(a.startswith('--basetemp') for a in command)`. Узяти за зразок наявні тести файлу з фальшивим runner.

- [ ] **Step 2: Run, expect FAIL.** `python -m pytest tests/test_tmp_root.py tests/test_verification_report.py -q` → 3 failed (basetemp у checkout; `--basetemp` у pyproject; `--basetemp` у команді verify).
- [ ] **Step 3: Implement** зміни в `pyproject.toml`, `tests/conftest.py`, `scripts/verify.py` (лише прибрати аргумент `--basetemp`; `artifacts/verification-*/` з `junit.xml`, `pytest.log`, `result.json` лишаються; виключення `.pytest-tmp/` зі знімка лишається для старих тек).
- [ ] **Step 4: Run, expect PASS.** Та сама команда → passed.
- [ ] **Step 5: SPEC і матриця.**
  - `PUB-001-S02`: THEN «pytest створює тимчасові теки поза checkout (на Windows — `C:\tmp\pt`, інакше системний TEMP) без попередньо створених тек»; рядок «Усунене відхилення» доповнити: `.pytest-tmp` у checkout давав шляхи до ~254 символів у `.claude/worktrees`, `verify.py` — понад 259.
  - `DOCS-STATUS`: verify не задає `--basetemp`; тимчасові теки pytest — у ротації pytest; запуск з будь-якого checkout.
  - Новий `DOCS-STATUS-S04 — Перевірка з довгого шляху worktree`: GIVEN checkout у `.claude/worktrees/<назва>`; WHEN запускається pytest або verify.py; THEN тимчасові теки лежать у короткому корені поза checkout і їхня база не довша за 60 символів.
  - Матриця: `PUB-001-S02` → `tests/test_tmp_root.py::test_pyproject_does_not_pin_basetemp`; `DOCS-STATUS-S04` → `tests/test_tmp_root.py::test_basetemp_is_short_and_outside_checkout`, `tests/test_verification_report.py::test_verify_does_not_pass_basetemp`.
  - Run: `python scripts/check_docs.py` → exit 0.
- [ ] **Step 6: Commit** `feat(verify): тимчасові теки pytest у короткому корені поза checkout`.

### Task 2: Скрипт прибирання — план і безпечне видалення

**Files:**
- Create: `scripts/sweep_tmp.py`
- Test: `tests/test_sweep_tmp.py`

**Interfaces:**
- Produces (у `scripts/sweep_tmp.py`):
  - `ROOT = Path(r'C:\tmp')`, `CONTAINERS = ('pt', 'browser', 'shots', 'scratch')`, `SERVICE = '_sweep'`, `BENCH_NAMES = ('continuity-bench', 'editor-bench', 'rag-bench')`, `DEFAULT_DAYS = 7`
  - `class SweepRefused(Exception)`
  - `check_root(root: Path) -> Path` — абсолютний, існує, не корінь диска (`root.resolve().parent == root.resolve()` → відмова), сам не reparse point; повертає `root.resolve()`.
  - `is_reparse(path: Path) -> bool` — `os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT` на Windows; інакше `path.is_symlink()`.
  - `units(root: Path) -> list[Path]` — записи кореня, крім `SERVICE` і `CONTAINERS`; для кожного наявного контейнера — його діти; для `pt` діти `pytest-of-*` замінюються їхніми дітьми.
  - `newest_mtime(path: Path) -> float` — максимум `lstat().st_mtime` по дереву без переходу за reparse point.
  - `has_git(path: Path) -> bool` — у дереві (без переходу за reparse point) є запис `.git`.
  - `bench_blockers(root: Path) -> list[Path]` — записи кореня з іменем із `BENCH_NAMES` плюс будь-який `spend.json` на 1-му чи 2-му рівні під записами кореня.
  - `@dataclass Plan: delete: list[Path]; skipped: list[tuple[Path, str]]; blockers: list[Path]`
  - `plan_sweep(root: Path, *, now: float, days: int, registered: set[Path]) -> Plan` — одиниця в `skipped` з причиною `'worktree'` (якщо `has_git` або `resolve()` у `registered`) чи `'fresh'`; у `delete` — якщо `now - newest_mtime > days*86400`.
  - `delete_unit(path: Path, root: Path) -> list[str]` — повертає список помилок (порожній = успіх). Перед кожною операцією `path.resolve(strict=False)` (для reparse — батьківська тека) має бути під `root`, інакше помилка без дії.
- Consumes: нічого з Task 1.

`delete_unit` — алгоритм, який сигнатура не визначає:

```python
def delete_unit(path, root):
    errors = []
    def remove(p):
        try:
            if is_reparse(p):
                (os.rmdir if p.is_dir() else os.unlink)(p)   # лише посилання
            elif p.is_dir():
                for child in list(os.scandir(p)):
                    remove(Path(child.path))
                os.rmdir(p)
            else:
                os.chmod(p, stat.S_IWRITE)
                os.unlink(p)
        except OSError as exc:
            errors.append(f'{p}: {exc}')
    # перевірка «під root» — перед remove(path) і в remove() для кожного p
    remove(path)
    return errors
```

- [ ] **Step 1: Failing tests** (`tests/test_sweep_tmp.py`; фікстура `root` = `tmp_path/'r'` з одиницями; старість — `os.utime` на всі об'єкти одиниці; `NOW = time.time()`; junction — `subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)], check=True)`, тест пропускається не на Windows):
  - `test_old_unit_is_planned_and_fresh_is_skipped` — `old/` (10 діб) у `delete`, `new/` (1 доба) у `skipped` з `'fresh'`.
  - `test_deep_fresh_file_keeps_unit` — `old/a/b/c.txt` свіжий, решта стара → `skipped` `'fresh'`.
  - `test_containers_are_swept_one_level_down` — `pt/pytest-of-u/pytest-1` старий, `pt/pytest-of-u/pytest-2` свіжий, `browser/x` старий → `delete == {pytest-1, browser/x}`; самі `pt`, `browser` у плані відсутні.
  - `test_service_dir_is_never_planned` — старий `_sweep/` ні в `delete`, ні в `skipped`.
  - `test_worktree_is_skipped` — старий `wt/` з файлом `.git` → `skipped` `'worktree'`; старий `reg/` без `.git`, але в `registered` → `'worktree'`.
  - `test_bench_names_and_spend_json_block` — `continuity-bench/` → у `blockers`; `x/y/spend.json` → у `blockers`.
  - `test_junction_is_unlinked_not_followed` — `outside/keep.txt` поза root; стара одиниця `old/link` → junction на `outside`; `delete_unit(old, root) == []`; `old` не існує; `outside/keep.txt` існує.
  - `test_readonly_file_is_removed` — файл з `S_IREAD` → `delete_unit` повертає `[]`, одиниці немає.
  - `test_locked_file_reports_error_and_keeps_unit` — тримати файл відкритим (`open(p,'rb')` без спільного видалення на Windows) → помилки непорожні, одиниця існує.
  - `test_check_root_refuses_drive_root_and_reparse` — `check_root(Path('C:/'))` і `check_root(<junction>)` → `SweepRefused`.
  - `test_path_outside_root_is_refused` — `delete_unit(tmp_path/'elsewhere', root)` → помилка, тека ціла.
- [ ] **Step 2: Run, expect FAIL** `python -m pytest tests/test_sweep_tmp.py -q` → ImportError/failed.
- [ ] **Step 3: Implement** інтерфейси вище в `scripts/sweep_tmp.py` (імпорт у тестах — як у наявних тестах скриптів, через `sys.path` до `scripts/`; подивитися, як `tests/` імпортує `scripts/verify.py`).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(sweep): план і безпечне видалення одиниць C:\tmp`.

### Task 3: Скрипт прибирання — запуск, журнал, звіт про worktree, SPEC

**Files:**
- Modify: `scripts/sweep_tmp.py`
- Modify: `SPEC.MD` — новий `Requirement: DEV-TMP` у розділі «Перевірність специфікації та стан перевірок» після `DOCS-STATUS` (+ рядок у змісті, якщо `check_docs.py` вимагає)
- Modify: `docs/verification/traceability.json`
- Test: `tests/test_sweep_tmp.py`

**Interfaces:**
- Consumes: усе з Task 2.
- Produces:
  - `REPO = Path(r'C:\Projects\text-generator')`; `PYTHON = r'C:\Users\yuriy\AppData\Local\Programs\Python\Python312\python.exe'`
  - `registered_worktrees(repo: Path) -> set[Path]` — `git -C <repo> worktree list --porcelain`, рядки `worktree <path>`; помилка git → порожня множина й рядок у журналі.
  - `worktree_report(repo: Path, registered: set[Path]) -> list[str]` — теки в `repo/.claude/worktrees`, яких немає в `registered` (`'orphan dir: <path>'`), і зареєстровані шляхи, яких немає на диску (`'missing dir: <path>'`).
  - `run(root: Path, *, apply: bool, days: int, now: float, registered: set[Path], log_dir: Path, report: list[str]) -> int` — коди: `0` успіх; `2` є `blockers` (при `apply` нічого не видаляється); `1` були помилки видалення.
  - `main(argv: list[str] | None = None) -> int` — `--apply`, `--days N` (ціле ≥ 1), `--root PATH` (за замовчуванням `ROOT`; іде через `check_root`), `--install-task` (друкує команду й виходить з 0, нічого не реєструючи).
- Журнал: `log_dir/f'sweep-{YYYY-MM}.log'`, UTF-8, дописування; рядок на подію: `<ISO-час UTC>\t<dry-run|apply>\t<дія>\t<шлях>\t<вік у днях, 1 знак>\t<розмір у байтах>\t<ok|error: …>`; дії: `delete`, `would-delete`, `skip-worktree`, `blocked`, `report`. `log_dir` за замовчуванням — `root/SERVICE`. Рядок пишеться після операції з її фактичним результатом.
- Команда `--install-task` (точний текст):
  `schtasks /Create /SC DAILY /TN ObscuraSweepTmp /ST 12:00 /TR "\"<PYTHON>\" \"<REPO>\scripts\sweep_tmp.py\" --apply"`

- [ ] **Step 1: Failing tests:**
  - `test_dry_run_changes_nothing_and_logs_would_delete` — стара одиниця лишається; у журналі рядок `would-delete` з її шляхом; код 0.
  - `test_apply_deletes_and_log_matches_filesystem` — дві старі одиниці, одна свіжа; після `run(apply=True)` старих немає, свіжа є; кожен рядок `delete … ok` відповідає відсутньому шляху.
  - `test_blocker_stops_apply` — стара одиниця + `editor-bench/`; `run(apply=True)` → 2; стара одиниця на місці; рядок `blocked`.
  - `test_worktree_report_lists_orphans_and_missing` — фальшивий `repo/.claude/worktrees/{a,b}`, `registered = {a, <неіснуючий c>}` → `['orphan dir: …b', 'missing dir: …c']` (порядок за шляхом).
  - `test_install_task_prints_command_only` — `main(['--install-task'])` → 0; stdout містить `schtasks /Create /SC DAILY /TN ObscuraSweepTmp`; `subprocess.run` не викликано (monkeypatch, що падає при виклику).
  - `test_main_refuses_drive_root` — `main(['--root','C:/'])` → ненульовий код, нічого не видалено.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.** Далі сухий прогін на справжньому корені: `python scripts/sweep_tmp.py` → код 0 або 2 (якщо стенди ще в `C:\tmp` — так і має бути до периферії); показати вивід власнику не потрібно до кроку увімкнення.
- [ ] **Step 5: SPEC і матриця.** `Requirement: DEV-TMP — Тимчасові файли розробки й щоденне прибирання`: короткий корінь, межі скрипта (корінь, контейнери, поріг, без обходу reparse point, worktree і стенди), журнал, реєстрація лише власником або з його згоди. Scenarios (ID → тести):
  - `DEV-TMP-S01 — Стара одноразова одиниця` → `test_old_unit_is_planned_and_fresh_is_skipped`, `test_deep_fresh_file_keeps_unit`, `test_containers_are_swept_one_level_down`, `test_apply_deletes_and_log_matches_filesystem`
  - `DEV-TMP-S02 — Junction не обходиться` → `test_junction_is_unlinked_not_followed`
  - `DEV-TMP-S03 — Worktree і стенди не видаляються` → `test_worktree_is_skipped`, `test_bench_names_and_spend_json_block`, `test_blocker_stops_apply`
  - `DEV-TMP-S04 — Відмова поза коренем` → `test_check_root_refuses_drive_root_and_reparse`, `test_path_outside_root_is_refused`, `test_main_refuses_drive_root`
  - `DEV-TMP-S05 — Сухий прогін і журнал` → `test_dry_run_changes_nothing_and_logs_would_delete`, `test_install_task_prints_command_only`, `test_worktree_report_lists_orphans_and_missing`
  - Позначити тести `@pytest.mark.req('DEV-TMP')`. Run: `python scripts/check_docs.py` → exit 0.
- [ ] **Step 6: Commit** `feat(sweep): запуск, журнал і звіт про worktree; вимога DEV-TMP`.

## Після ядра

Наскрізне рев'ю гілки (фінальне рев'ю subagent-driven-development) → записати знахідки → план периферії `docs/superpowers/plans/2026-11/2026-11-29-tmp-files-periphery.md` (корінь стендів, браузер і знімки, AGENTS.md, пам'ять, документація, повний `verify.py` із `.claude/worktrees`).
