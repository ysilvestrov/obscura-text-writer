# Матриця трасування файлами вимог — ядро (PR 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `check_docs.py` приймає матрицю і монолітом, і каталогом `docs/verification/traceability/<ID>.json`, а `scripts/split_traceability.py` детерміновано розкладає моноліт.

**Architecture:** `load_matrix(root, requirements)` у `check_docs.py` читає одну з двох розкладок і повертає пари «джерело, рядок»; перевірка рядків у `check()` лишається тією самою. Скрипт розкладання перевіряє весь вхід до запису.

**Tech Stack:** Python 3.12, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-08-traceability-split-design.md`

## Global Constraints

- Розкладку визначає наявність каталогу `docs/verification/traceability/`; каталог разом із `docs/verification/traceability.json` — помилка.
- Файл каталогу: `{"version": 1, "scenarios": [...]}`, рядки тієї самої схеми, що в моноліті; ім'я файла дорівнює полю `requirement` кожного рядка.
- Запис файлів: `json.dumps(..., ensure_ascii=False, indent=2) + '\n'`, UTF-8, LF.
- Повідомлення про помилки рядка з каталогу починаються зі шляху файла; повідомлення для моноліту не змінюються.
- Тести не закріплюють кількість вимог чи сценаріїв репозиторію (правило 5); асерти на помилки — точні рядки.

## Review Focus

1. Каталог разом із монолітом після невдалого злиття гілки: помилка, а не тихе читання одного з них.
2. Файл каталогу з рядком іншої вимоги (рядок скопіювали не в той файл): помилка з назвою файла й ID.
3. Імена вимог, що різняться лише регістром, на Windows: скрипт відмовляє до запису.
4. `--replace` з файлом каталогу, якого нема в моноліті: файл лишається, скрипт друкує його й повертає 2.
5. Порожній каталог: кожен сценарій SPEC — «немає сценарію», а не успіх.

---

### Task 1: Текст DOCS-TRACE і SPEC-SECTIONS

**Files:**
- Modify: `docs/spec-sections/DOCS-TRACE.md`, `docs/spec-sections/SPEC-SECTIONS.md`, `pyproject.toml` (опис marker `req`), `.github/workflows/ci.yml` (коментар рядка 2 — без зміни).

- [ ] Замінити речення про матрицю в DOCS-TRACE текстом зі спеки §5 і додати речення про помилки розкладки (§2 спеки).
- [ ] SPEC-SECTIONS: останнє речення — «Матриця посилається на ID, а не на файли SPEC, тому від розкладки SPEC не залежить.»
- [ ] `pyproject.toml`: «звіряється з матрицею docs/verification/traceability».
- [ ] Run: `python scripts/check_docs.py` → успіх. Commit.

### Task 2: Розкладка каталогу в `check_docs.py` (DOCS-TRACE-S03)

**Files:**
- Modify: `scripts/check_docs.py`, `docs/spec-sections/DOCS-TRACE.md` (сценарій S03), `docs/verification/traceability.json` (рядок S03)
- Test: `tests/test_spec_traceability.py`

**Interfaces:**
- Produces: `MATRIX='docs/verification/traceability.json'`, `MATRIX_DIR='docs/verification/traceability'`, `load_matrix(root, requirements) -> tuple[list[tuple[str, object]], list[str], bool]` (рядки, помилки, `fatal`: чи зупинити перевірку).

- [ ] **Тести (спершу, червоні):** у `tests/test_spec_traceability.py` хелпер `write_dir(root, files: dict[str, object])`. Тести з точними помилками:
  - `test_directory_layout_is_valid` — фікстура, моноліт видалено, `DEMO-001.json` з тим самим рядком → `[]`.
  - `test_directory_layout_fault_is_error[...]` (`@pytest.mark.req('DOCS-TRACE')`), параметри й очікувана помилка:
    - `both` — моноліт і каталог → `docs/verification/traceability.json і docs/verification/traceability/: дозволена лише одна розкладка матриці`;
    - `not_json_suffix` — додатково `notes.txt` → `docs/verification/traceability/notes.txt: у каталозі матриці дозволені лише файли .json`;
    - `bad_json` → починається з `docs/verification/traceability/DEMO-001.json: не JSON`;
    - `bad_schema` (`[]`) → `docs/verification/traceability/DEMO-001.json: некоректна схема матриці`;
    - `empty` (`scenarios: []`) → `docs/verification/traceability/DEMO-001.json: файл без сценаріїв`;
    - `foreign_row` — рядок DEMO-001 у файлі `DEMO-002.json` при SPEC з DEMO-002 → `docs/verification/traceability/DEMO-002.json: сценарій DEMO-001-S01 належить вимозі DEMO-001, а не DEMO-002`;
    - `unknown_requirement` — `OTHER-001.json` → `docs/verification/traceability/OTHER-001.json: невідома вимога OTHER-001`.
  - `test_directory_row_error_names_file` — неіснуючий тест у `DEMO-001.json` → помилка `docs/verification/traceability/DEMO-001.json: DEMO-001-S01: конкретний тест не існує: tests/test_demo.py::test_absent`.
  - `test_empty_directory_reports_missing_scenarios` → `['Матриця: немає сценарію DEMO-001-S01']`.
  - `test_no_matrix_is_error` → `['Не вдалося прочитати матрицю: немає ні docs/verification/traceability.json, ні docs/verification/traceability/']`.
- [ ] Run: `pytest tests/test_spec_traceability.py -q` → нові тести FAIL.
- [ ] **Код:** `load_matrix` за таблицею §2 спеки; `check()` бере рядки з неї, за `fatal` повертає помилки одразу, помилки рядка з каталогу префіксує шляхом.
- [ ] Сценарій DOCS-TRACE-S03 у SPEC (текст §5 спеки) і рядок матриці на `test_directory_layout_fault_is_error`.
- [ ] Run: `pytest tests/test_spec_traceability.py tests/test_spec_sections.py tests/test_docs_site.py -q` і `python scripts/check_docs.py` → PASS. Commit.

### Task 3: `scripts/split_traceability.py` (DOCS-TRACE-S04)

**Files:**
- Create: `scripts/split_traceability.py`, `tests/test_split_traceability.py`
- Modify: `docs/spec-sections/DOCS-TRACE.md` (S04), `docs/verification/traceability.json` (рядок S04)

**Interfaces:**
- Consumes: `ID`, `MATRIX`, `MATRIX_DIR` з `check_docs.py`.
- Produces: `SplitError(Exception)`; `load_monolith(text: str) -> list[dict]` (перевірка схеми, `ID`, збігу без регістру); `group(rows) -> dict[str, list[dict]]` (порядок першої появи); `render(rows) -> str`; `split(root, *, replace=False) -> list[str]` (повертає зайві файли); `verify(root, ref) -> str` (підсумок або `SplitError`); `main(argv=None) -> int` (0, 1 — помилка без запису, 2 — є зайві файли).

- [ ] **Тести (спершу, червоні),** `tests/test_split_traceability.py`:
  - `test_split_groups_by_requirement_keeping_order` (`req('DOCS-TRACE')`) — моноліт A-S01, B-S01, A-S02, рядок `STORE-MCP-S01` вимоги `STORE-MCP-001` → файли `A-001.json` = [A-S01, A-S02], `B-001.json`, `STORE-MCP-001.json`; моноліту немає; вміст файла дорівнює `render`.
  - `test_split_is_deterministic` — два корені, однаковий вхід → однакові байти всіх файлів.
  - `test_invalid_input_writes_nothing[...]` — `requirement` `'../escape'`, `''`, `'a/b'`, не текст; `DEMO-001` і `demo-001`; `version: 2`; рядок не об'єкт → `main` повертає 1, каталогу немає, моноліт на місці.
  - `test_refuses_existing_directory_without_replace` → 1, файли каталогу не змінені.
  - `test_replace_overwrites_and_reports_stale` — каталог зі `STALE-001.json` → 2, `STALE-001.json` на місці, вивід містить його шлях, моноліт видалено.
  - `test_verify_matches_and_detects_difference` — git-репозиторій у `tmp_path`: коміт з монолітом, `split`, `verify(root,'HEAD')` → рядок підсумку; змінений `scope` у файлі → `SplitError` з ID сценарію.
  - `test_split_output_passes_check_docs` — фікстура з SPEC і тестом, `split`, `check(root, documents=['SPEC.MD']) == []`.
- [ ] Run: `pytest tests/test_split_traceability.py -q` → FAIL (модуля немає).
- [ ] **Код** за §3 спеки; docstring несе процедуру перенесення гілки з §4 спеки.
- [ ] Сценарій DOCS-TRACE-S04 у SPEC і рядок матриці на тести цієї задачі.
- [ ] Run: `pytest tests/test_split_traceability.py tests/test_spec_traceability.py -q`, `python scripts/check_docs.py` і пробний запуск на копії репозиторію: `split` + `verify(HEAD)` + `check()` → PASS. Commit.
