# Паралельний запуск повного набору тестів — план

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (усі задачі малі, виконуються в сесії). Кроки — чекбокси.

**Мета:** гейт і `verify.py` без аргументів запускають набір через pytest-xdist (`-n auto`), а чотири дефекти ізоляції тестів виправлено.

**Архітектура:** плагін xdist у залежностях розробки й lock-файлі. `verify.py` підставляє `-n auto` лише за порожніх аргументів і без плагіна відмовляє до pytest. Тести, що ламаються в паралельному прогоні, виправлено на місці.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-18-parallel-tests-design.md` (затверджено 2026-12-18).

**Нарізка:** одна PR. Рефакторингу немає. Ядро й обв'язка не розділяються: S, 4 задачі.

## Глобальні обмеження

- Команда повного запуску `verify.py`: `[sys.executable, '-m', 'pytest', '-q', '-n', 'auto', '--junitxml=…']`. Явні аргументи — як є.
- Гейт: `python scripts/check_docs.py && python -m pytest -q -n auto`.
- `-n auto` не додається в `addopts`.
- Lock: `pytest-xdist==3.9.0`, `execnet==2.1.2` (версії з проби).
- Тести без умовної логіки, з точними значеннями (CLAUDE.md, правило 5).

## Фокус рев'ю

1. Сесія зі старим `.venv` запускає `verify.py` без аргументів: код 2, зрозуміле повідомлення, `docs/STATUS.md` не переписано (задача 2).
2. `verify.py -- tests/x.py`: без `-n auto`, і перевірки плагіна немає (задача 2).
3. Тест пише в `os.environ` напряму (не через `monkeypatch`): наступний тест цього значення не бачить (задача 1).
4. Тест, що видаляє змінну середовища, яка була до нього: після тесту вона повертається (задача 1).
5. Повний паралельний прогін тричі поспіль зелений (задача 4).

---

### Задача 1: середовище не протікає між тестами

**Файли:** `tests/conftest.py`, `tests/providers/test_secret_consumers.py`, новий `tests/test_environ_isolation.py`.

- [ ] Тест через `pytester` (плагін `pytester` підключити в цьому файлі: `pytest_plugins=['pytester']`). Внутрішній файл підключає `conftest` проєкту: скопіювати `tests/conftest.py` у `pytester.path`. Код внутрішнього файлу:
  - `test_a` пише `os.environ['DETENT_ENV_PROBE']='leak'` і видаляє `os.environ['DETENT_ENV_KEEP']`;
  - `test_b` перевіряє `'DETENT_ENV_PROBE' not in os.environ and os.environ['DETENT_ENV_KEEP']=='kept'`.
  
  Зовнішній тест виставляє `monkeypatch.setenv('DETENT_ENV_KEEP','kept')`, запускає `pytester.runpytest_inprocess('-p','no:cacheprovider')` і перевіряє `result.assert_outcomes(passed=2)`. Ім'я: `test_environment_written_by_a_test_is_restored`, `@pytest.mark.req('DOCS-STATUS')`.
- [ ] Запустити: падає (`passed=1, failed=1`).
- [ ] У `tests/conftest.py` — автофікстура `restore_environ`: `saved=dict(os.environ)`; після `yield` — `os.environ.clear(); os.environ.update(saved)`. Коментар-посилання на спеку.
- [ ] `test_evaluator_gateway_takes_the_key_from_the_store`: додати параметр `tmp_path, monkeypatch` і `monkeypatch.chdir(tmp_path)` першим рядком.
- [ ] Перевірка: `pytest -q -p no:cacheprovider tests/providers/test_secret_consumers.py tests/providers/test_secrets.py tests/test_environ_isolation.py` — усі зелені (раніше два падали).
- [ ] Коміт.

### Задача 2: xdist і `verify.py`

**Файли:** `pyproject.toml`, `requirements-lock.txt`, `scripts/verify.py`, `detent.json`, `tests/test_verification_report.py`, `tests/test_requirements_lock.py`, `docs/spec-sections/DOCS-STATUS.md`, `docs/verification/traceability/DOCS-STATUS.json`, `CONTRIBUTING.md`, `docs/verification/README.md`.

- [ ] Тести в `test_verification_report.py`. Runner, як в існуючих тестах, пише мінімальний XML.
  - `test_full_run_is_parallel`: `run_verification(tmp_path,[],runner=…,identity=…,xdist_available=lambda:True)` → `seen['command'][1:6]==['-m','pytest','-q','-n','auto']`.
  - `test_explicit_args_are_kept_as_given`: аргументи `['tests/synthetic.py']` → `seen['command'][1:4]==['-m','pytest','tests/synthetic.py']`, і `'-n' not in seen['command']`.
  - `test_full_run_without_xdist_is_refused`: `pytest.raises(MissingPlugin, match='pip install -r requirements-lock.txt')`; `calls==[]`; `not (tmp_path/'docs/STATUS.md').exists()`.
  - `test_main_reports_missing_xdist_with_exit_2`: `monkeypatch.setattr(verify,'_xdist_available',lambda:False)` → `verify.main([])==2`; `capsys` stderr містить `pip install --no-deps -e ".[web,dev]"`.
  
  Останні два тести — `@pytest.mark.req('DOCS-STATUS')`.
- [ ] Тест у `test_requirements_lock.py`: `test_lock_pins_xdist_for_the_parallel_gate` — `{'pytest-xdist','execnet'} <= _locked()`.
- [ ] Запустити: падають.
- [ ] `verify.py`:
  - `class MissingPlugin(ValueError)`;
  - `_xdist_available()` — `importlib.util.find_spec('xdist') is not None`;
  - `run_verification(root,args,*,runner=…,identity=None,xdist_available=_xdist_available)`: за порожніх `args` спершу `if not xdist_available(): raise MissingPlugin(…)` — до `source_identity` і `mkdtemp`. Тоді `args=['-q','-n','auto']`.
  
  Повідомлення: `'Повний запуск паралельний (-n auto), а pytest-xdist не встановлено. Оновіть середовище: pip install -r requirements-lock.txt, потім pip install --no-deps -e ".[web,dev]"'`. `main` уже ловить `ValueError` і повертає 2. Параметр за замовчуванням має читати `verify._xdist_available` під час виклику, щоб `monkeypatch` діяв: `xdist_available=None` → `xdist_available or _xdist_available`.
- [ ] `pyproject.toml` dev: `"pytest-xdist>=3.9,<4"`. Lock: `pytest-xdist==3.9.0`, `execnet==2.1.2` (за абеткою, як інші рядки). Поставити в спільний `.venv`: `../../../.venv/Scripts/python -m pip install -r requirements-lock.txt`.
- [ ] `detent.json` gate — з глобальних обмежень.
- [ ] DOCS-STATUS:
  - речення: «Без аргументів `verify.py` запускає повний набір паралельно (`-q -n auto`, pytest-xdist); явно передані аргументи йдуть у pytest як є.»;
  - Scenario DOCS-STATUS-S05 «Повний запуск без xdist»: GIVEN pytest-xdist не встановлено, WHEN `verify.py` запускається без аргументів, THEN код 2 і підказка оновити середовище до запуску pytest AND `docs/STATUS.md` не змінюється.
  
  Трасування S05 → два тести відмови.
- [ ] `CONTRIBUTING.md`, `docs/verification/README.md`: повний прогін `pytest -q -n auto`; послідовний повтор упалого тесту — `-n 0`.
- [ ] Перевірка: `pytest -q -p no:cacheprovider tests/test_verification_report.py tests/test_requirements_lock.py tests/test_spec_traceability.py` і `python scripts/check_docs.py`.
- [ ] Коміт.

### Задача 3 (поправка 1): тести бюджетів — окремим послідовним проходом

**Файли:** `scripts/verify.py`, `tests/test_verification_report.py`, `tests/conftest.py`, `tests/storage/test_location_glue.py`, `detent.json`, `docs/spec-sections/DOCS-STATUS.md`, `docs/verification/traceability/DOCS-STATUS.json`, `docs/verification/README.md`, `CONTRIBUTING.md`. Гонку виконавців уже виправлено окремим комітом.

- [ ] Тести:
  - `test_full_run_is_parallel` → дві команди: `['-q','-n','auto','-m','not serial']` і `['-q','-m','serial']` у такому порядку;
  - `test_full_run_sums_both_passes`: два XML по одному тесту, лічильник `passed==2`, `state=='passed'`, у STATUS обидва argv;
  - `test_failed_serial_pass_fails_the_run` (S06): другий прохід повертає код 1 із `<failure/>` → `state=='failed'`, `exit_code==1`;
  - `test_empty_serial_pass_is_not_passed` (S06): другий прохід з кодом 5 і `<testsuite tests="0"/>` → не `passed`;
  - `test_status_names_snapshot_command_and_actual_execution`: дані з `commands`.
- [ ] `verify.py`:
  - `FULL_RUN=[['-q','-n','auto','-m','not serial'],['-q','-m','serial']]`; явні аргументи — `[args]`;
  - XML для повного запуску: `junit-parallel.xml` і `junit-serial.xml`, для явних аргументів — `junit.xml`; лог дописується;
  - `combine(results)`: лічильники — сума, якщо всі відомі, інакше `None`; стан `failed`, якщо хоч один `failed`; `passed` — лише коли всі `passed`; інакше `unconfirmed`;
  - `exit_code` — перший ненульовий; у даних `commands` (список argv); STATUS друкує кожен argv.
- [ ] `conftest.py`: позначка `serial` — «тест міряє настінний час; повний запуск виконує його окремим послідовним проходом». `test_location_glue.py`: `@pytest.mark.serial` на двох тестах склейок.
- [ ] Гейт: `python scripts/check_docs.py && python -m pytest -q -n auto -m "not serial" && python -m pytest -q -m serial`. DOCS-STATUS: речення про два проходи й Scenario S06, трасування S06. Документація.
- [ ] Перевірка: `pytest tests/test_verification_report.py tests/test_spec_traceability.py`, `check_docs.py`; `pytest -n auto -m "not serial" tests/storage tests/generation` і `pytest -m serial tests/storage` зелені.
- [ ] Коміт.

### Задача 4: стабільність

- [ ] Тричі поспіль `python scripts/verify.py` (без аргументів, у фоні): у кожному `state: passed`, `failed: 0`, `errors: 0`. Падіння розбирається як дефект ізоляції (спека, «Рішення автора спеки»).
- [ ] Гейт з `detent.json`.
