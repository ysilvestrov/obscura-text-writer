# Подання у flight — ядро: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `scripts/submit_flight.py` з командами `upload --msix`, `commit`, `status` поверх `msstore`.

**Architecture:** Один скрипт, лише стандартна бібліотека плюс `storygen.packaging.package_version`. Усі виклики CLI йдуть через об'єкт-виконавець `Msstore` з методом `run(args) -> (code, stdout, stderr)`. Тести підставляють замість нього клас-таблицю з відповідями з `tests/fixtures/msstore/`. Команди повертають код 0 або 1; відмова — це виняток `Refused` з повідомленням.

**Tech Stack:** Python 3.12, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-09-store-flight-submit-design.md`

## Global Constraints

- Ключ `-v` / `--verbose` у викликах CLI заборонено.
- Текст CLI, що виходить назовні, проходить через `redact`: `sig=<будь-що до & чи пробілу>` → `sig=<приховано>`.
- Успіх визначається за станом подання, код виходу 0 нічого не доводить.
- Конфіг: `store_flight.local.json` (поля `product_id`, `identity_name`, `publisher` з `CN=`, `flight_name`, `group_ids`, `flight_id`, необов'язкове `last_upload`).
- `commit` не викликає `flights submission publish`, якщо будь-яка перевірка не пройшла.

## Review Focus

- Конфіг з `flight_id` порожнім: `upload` має відмовити до виклику CLI з порадою виконати `create-flight` (тест у задачі 3).
- JSON із додатковим текстом у stdout або порожній stdout із кодом 0: відмова «несподівана відповідь CLI» (тест у задачі 1).
- `Version` у поданні застосунку `null` або відсутня: пропускається, а не падає (тест у задачі 2).
- Перерване завантаження (тайм-аут subprocess): відмова з назвою команди, без трасування (задача 1, `subprocess.TimeoutExpired` → `Refused`).
- `last_upload` від іншого flight-у: `commit` відмовляє (задача 4, `last_upload.flight_id`).

---

### Task 1: Конфіг і виконавець CLI

**Files:** Create `scripts/submit_flight.py`, `tests/test_submit_flight.py`.

**Interfaces — Produces:**
- `class Refused(Exception)`
- `load_config(path: Path) -> dict` — відмова, якщо файла немає, бракує поля, `publisher` без `CN=`, `group_ids` не непорожній список рядків.
- `save_config(path: Path, config: dict) -> None` — UTF-8, відступ 2, LF.
- `redact(text: str) -> str`
- `class Msstore: run(args: list[str]) -> tuple[int, str, str]` (справжній: `MSSTORE` або `shutil.which('msstore')`, `subprocess.run`, тайм-аут 2400 с).
- `cli_json(cli, args: list[str]) -> dict` — відмова на `-v`/`--verbose` в args, ненульовому коді (останні 5 рядків stderr через `redact`), тексті, що не є JSON-об'єктом.

- [ ] Тести: `test_config_refuses_missing_field`, `test_config_refuses_publisher_without_cn`, `test_config_refuses_absent_file`, `test_redact_hides_sas_signature` (`'...&sig=abc%2F&se=1'` → `'...&sig=<приховано>&se=1'`), `test_cli_json_refuses_nonzero_exit_with_redacted_stderr` (код 127, stderr `'💥 Error!\nsig=XYZ'` → повідомлення містить `'💥 Error!'` і `'sig=<приховано>'`, не містить `'XYZ'`), `test_cli_json_refuses_text_instead_of_json` (код 0, stdout `'Done\n'`), `test_cli_json_refuses_verbose_flag`, `test_cli_json_reads_flight_fixture` (повертає `FlightId` з `flights_get_published.json`), `test_real_runner_timeout_is_refused`.
- [ ] RED → реалізація → GREEN → коміт.

### Task 2: Маніфест пакета і версії

**Interfaces — Produces:**
- `read_identity(msix: Path) -> dict` — `{'name','publisher','version','architecture'}` з `AppxManifest.xml` (простір імен `http://schemas.microsoft.com/appx/manifest/foundation/windows10`); відмова, якщо файл не zip чи немає `Identity`.
- `check_identity(identity: dict, config: dict) -> tuple[int, ...]` — відмова з назвою поля при розбіжності `name`/`publisher`, `architecture != 'x64'`, версії не з чотирьох частин чи `package_version(v) != v`; повертає кортеж версії.
- `submitted_versions(app_submission: dict, flight_submission: dict) -> list[tuple[int, ...]]` — з `ApplicationPackages` і `FlightPackages`, `null`/відсутні пропускаються.
- `check_newer(version, submitted) -> None` — відмова, якщо версія ≤ будь-якої поданої (повідомлення називає більшу).

- [ ] Тести (zip у `tmp_path`): `test_identity_matches_config_returns_version` → `(1, 0, 3, 0)`; `test_identity_refuses_other_name`, `..._other_publisher`, `..._arm64`, `..._version_with_revision` (`1.0.3.1`), `..._version_out_of_range` (`1.0.65536.0`), `..._leading_zero` (`1.0.03.0`), `..._three_parts` (`1.0.3`); `test_submitted_versions_skip_null` (published app 1.0.2.0 + pending flight з `null` → `[(1,0,2,0)]`); `test_check_newer_refuses_equal_version`, `test_check_newer_refuses_older_version`, `test_check_newer_accepts_newer`; `test_read_identity_refuses_non_zip`.
- [ ] RED → реалізація → GREEN → коміт.

### Task 3: `upload --msix`

**Interfaces — Consumes:** задачі 1–2. **Produces:** `upload(cli, config_path: Path, msix: Path, out) -> int`; `sha256_of(path) -> str`.

Послідовність — специфікація, кроки 2–7. Виклики CLI: `flights get P F`, `submission get P`, `flights submission get P F`, `publish <msix> -id P -f F --noCommit --replacePackages --uploadTimeout 1800`, знову `flights get P F` і `flights submission get P F`. `publish` читається як текст (не JSON): його код ≠ 0 — відмова, код 0 — нічого не доводить. `last_upload = {'flight_id','submission_id','file_name','sha256'}` записується лише після успішної перевірки.

- [ ] Тести (підставний виконавець, фікстури зі зміною одного поля):
  - `test_upload_refuses_empty_flight_id_before_cli` (жодного виклику);
  - `test_upload_refuses_group_mismatch`;
  - `test_upload_refuses_draft_with_package` (виклику `publish` немає);
  - `test_upload_after_published_flight_compares_with_published_version` (опублікований flight 1.0.3.0, пакет 1.0.3.0 → відмова з `1.0.3.0`);
  - `test_upload_refuses_when_publish_exits_zero_but_no_draft_appears` (П1);
  - `test_upload_refuses_when_draft_holds_other_file`;
  - `test_upload_refuses_draft_with_errors`;
  - `test_upload_records_last_upload_and_prints_commit_command` (1.0.4.0 → `last_upload` з ID чернетки, назвою, sha256; вивід містить `commit --submission <id> --sha256 <12 знаків>`);
  - `test_upload_never_passes_verbose` (усі записані args).
- [ ] RED → реалізація → GREEN → коміт.

### Task 4: `commit` і `status`

**Interfaces — Produces:** `commit(cli, config_path, submission_id: str, sha_prefix: str, out, *, sleep=time.sleep, interval=30, limit=1800) -> int`; `status(cli, config_path, out) -> int`; `main(argv) -> int` з підкомандами `upload`, `commit`, `status`.

- [ ] Тести:
  - `test_commit_refuses_without_last_upload`, `..._other_submission`, `..._sha_mismatch`, `..._short_sha` (< 12), `..._last_upload_of_other_flight`, `..._draft_id_differs`, `..._two_packages` — у жодному немає виклику `flights submission publish`;
  - `test_commit_waits_through_commit_started_and_returns_0` (`CommitStarted`, `CommitStarted`, `PreProcessing` → 0, два `sleep(30)`);
  - `test_commit_failed_state_returns_1` (`CommitFailed`);
  - `test_commit_timeout_returns_1`;
  - `test_status_prints_state_packages_and_warnings` (опублікований фікстур → рядки `Published`, `Obscura-1.0.3.0.msix 1.0.3.0 x64`);
  - `test_help_runs_without_cli` (`main(['--help'])` → `SystemExit(0)`, жодного виклику).
- [ ] RED → реалізація → GREEN → коміт.

Після задачі 4 — огляд ядра цілком і план обв'язки: `--run`, `create-flight`, SPEC PACKAGING-001-S10, трасування, `docs/packaging.md`, `.gitignore`.
