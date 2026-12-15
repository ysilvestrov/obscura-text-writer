# Подання у flight — обв'язка: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** `upload --run`, `create-flight`, SPEC PACKAGING-001-S10, трасування, `docs/packaging.md`.

**Architecture:** Будується на ядрі як воно є (`scripts/submit_flight.py`, коміт `ecb1ff8d`). Огляд ядра: 1 критична і 4 важливі вади виправлено в `ecb1ff8d`; дрібні — у PR як відкладені. `gh` викликається через той самий тип виконавця, що й `msstore` (`run(args)`), щоб тести не ходили в мережу.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-09-store-flight-submit-design.md`

## Global Constraints

- Ті самі, що в плані ядра; плюс: `create-flight` з непорожнім `flight_id` не викликає CLI.
- `--run` приймає лише `workflowName == 'store-build'` і `conclusion == 'success'`; тека — порожня або відсутня; `BUILD-OK.json` є, `BUILD-FAILED.txt` немає, рівно один `*.msix` на будь-якій глибині.

## Review Focus

- `gh` відсутній або не автентифікований: відмова з текстом gh, без трасування (задача 1).
- Тека `--into` існує, але порожня: дозволено (задача 1).
- `flights create` повертає JSON без `FlightId`: відмова, конфіг не змінено (задача 2).

---

### Task 1: `upload --run`

**Produces:** `fetch_run(gh, run_id: str, into: Path) -> Path` (шлях до `.msix`); `class Gh` (`GH` або `shutil.which('gh')`, тайм-аут 900 с); `main` приймає `upload (--msix F | --run ID) [--into DIR]`, за замовчуванням `C:\work\obscura-acceptance\run-<ID>`.

Виклики: `gh run view ID --json workflowName,conclusion` (JSON), потім `gh run download ID -n store-build-reports -D <into>`.

- [ ] Тести: `test_fetch_run_refuses_other_workflow`, `..._failed_run` (`conclusion: failure`), `..._non_empty_folder` (жодного виклику `gh`), `..._build_failed_marker`, `..._missing_build_ok`, `..._two_packages`, `..._no_package`; `test_fetch_run_returns_the_single_package` (тека з `BUILD-OK.json` і `x/Obscura-1.0.4.0.msix`, підставний `gh` створює файли в `download`); `test_fetch_run_accepts_existing_empty_folder`; `test_main_upload_requires_msix_or_run` (`SystemExit(2)`).
- [ ] RED → GREEN → коміт.

### Task 2: `create-flight`

**Produces:** `create_flight(cli, config_path, out) -> int`; підкоманда `create-flight`.

- [ ] Тести: `test_create_flight_refuses_filled_flight_id_without_cli`; `test_create_flight_records_flight_id` (фікстур `flights_create.json` → конфіг `flight_id == FLIGHT`, виклик `['flights','create',PRODUCT,'Codex acceptance','--group-ids',GROUP]`); `test_create_flight_refuses_answer_without_flight_id` (конфіг без змін).
- [ ] RED → GREEN → коміт.

### Task 3: SPEC, трасування, документація

- [ ] `docs/spec-sections/PACKAGING-001.md`: сценарій S10 (GIVEN/WHEN/THEN за специфікацією: перевірки до CLI, стан замість коду виходу, чернетка з пакетом — відмова, `commit` лише для `last_upload`, без `-v`, приховування `sig=`) і абзац «Подання у flight» у технічному описі; S09 — посилання на S10.
- [ ] `docs/verification/traceability/PACKAGING-001.json`: S10 з усіма тестами `tests/test_submit_flight.py`.
- [ ] `docs/packaging.md`: розділ «Подання у flight».
- [ ] `python scripts/check_docs.py` → OK; коміт SPEC разом із трасуванням.
