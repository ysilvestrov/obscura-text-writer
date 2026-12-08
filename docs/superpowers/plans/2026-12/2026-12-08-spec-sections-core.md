# Специфікація розділами — план ядра (PR 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Мета:** `check_docs.py` розуміє розкладку `docs/spec-sections/`, а `scripts/split_spec.py` детерміновано й без втрат ріже моноліт `SPEC.MD`. Сам моноліт у цьому PR не ріжеться.

**Архітектура:** розбір заголовків і якорів лишається в `check_docs.py` (`markdown_lines`, нова `text_anchors`); скрипт розбиття імпортує їх звідти, тож правило код-блоків і slug одне на обидва інструменти. Розкладку `check_docs.py` обирає наявність каталогу.

**Стек:** Python 3.12, stdlib, pytest. `git` — лише в тесті S05.

**Спека:** [2026-12-08-spec-sections-design.md](../../specs/2026-12/2026-12-08-spec-sections-design.md)

## Глобальні обмеження

- Каталог розділів — `docs/spec-sections/`; файл вимоги — `<ID>.md`, ID за `check_docs.ID`; прозовий файл — ASCII малими літерами.
- Межі шматків (поза код-блоками): `## `, `### Requirement:`, `### A<n>. `; рядок `<a id|name="…"></a>` безпосередньо над межею належить шматку межі.
- Скрипт нічого не видаляє; без `--into-existing` відмовляє, якщо каталог є.
- Запис — бінарний, без зміни закінчень рядків.
- Історичні каталоги, де посилання не переписуються: `docs/superpowers/`, `docs/specs/`, `docs/research/`, `docs/diagnostics/`; а також `tests/`.

## Фокус рев'ю

1. Заголовок `##`/`### Requirement` усередині код-блока (шаблон SCENE-PLAN-TEMPLATE) — не межа. Тест `test_cut_ignores_headings_in_fences`.
2. Дубльований заголовок (`#### Технічний опис і сумісність`) у різних вимогах — посилання `#…-1` веде у правильний файл з новим slug. Тест `test_anchor_map_renumbers_duplicate_slugs`.
3. Відносне посилання зі спеки на `docs/verification/README.md` після перенесення в `docs/spec-sections/` стає `../verification/README.md`. Тест `test_rewrite_rebases_relative_paths`.
4. Посилання `SPEC.MD#групи` з ADR лишається на індекс. Тест `test_rewrite_keeps_group_anchor_in_index`.
5. Вимога без якоря над заголовком — шматок починається з заголовка, порожні рядки над ним лишаються в попередньому шматку. Тест `test_cut_requirement_without_anchor`.

---

### Задача 1: розкладка розділів у `check_docs.py`

**Файли:**
- Змінити: `scripts/check_docs.py`
- Створити: `tests/test_spec_sections.py`

**Інтерфейси:**
- Створює: `SECTIONS_DIR = 'docs/spec-sections'`;
  `text_anchors(text: str) -> list[str]` (якорі в порядку появи, правило `anchors()`; `anchors(path)` стає `set(text_anchors(...))`);
  `spec_files(root: Path) -> list[str]` (`['SPEC.MD']` для моноліту; `['SPEC.MD', *sorted(docs/spec-sections/*.md)]` для розділів; posix-шляхи від кореня);
  `spec_index_files(files: list[tuple[str, str]]) -> tuple[dict, dict, list[str]]` (`current` скидається на кожному файлі, `all_ids` спільний, помилки з префіксом шляху файла); `spec_index(text)` лишається обгорткою `spec_index_files([('SPEC.MD', text)])` з тими самими текстами помилок.
  `layout_errors(root: Path) -> list[str]` — правила §2.2–2.4 спеки, порожній список для моноліту.

- [ ] **Крок 1: падаючі тести** у `tests/test_spec_sections.py`. Фікстура `sections(root)`: `SPEC.MD` = `'# Spec\n\n## Група\n\n- [DEMO-001](docs/spec-sections/DEMO-001.md)\n- [вступ](docs/spec-sections/intro.md)\n'`; `docs/spec-sections/DEMO-001.md` — вимога DEMO-001 зі сценарієм DEMO-001-S01; `intro.md` — `'Прозовий вступ.\n'`; матриця й тест як у `tests/test_spec_traceability.py::fixture`.
  - `test_sections_layout_is_valid`: `check(root, documents=spec_files(root)) == []`.
  - `@pytest.mark.req('SPEC-SECTIONS') test_sections_layout_fault_is_error`, параметри й очікувані підрядки помилки:
    `orphan` (додати `docs/spec-sections/EXTRA-001.md` з вимогою EXTRA-001 і сценарієм) → `'розділ поза змістом: docs/spec-sections/EXTRA-001.md'`;
    `name` (перейменувати `DEMO-001.md` → `DEMO-002.md` і посилання) → `'docs/spec-sections/DEMO-002.md: файл має містити вимогу DEMO-002'`;
    `two` (дописати в `DEMO-001.md` вимогу DEMO-003 зі сценарієм) → `'docs/spec-sections/DEMO-001.md: файл має містити рівно одну вимогу'`;
    `prose_req` (вимогу DEMO-004 зі сценарієм дописати в `intro.md`) → `'docs/spec-sections/intro.md: прозовий розділ не містить вимог'`;
    `index_req` (дописати вимогу DEMO-005 зі сценарієм у `SPEC.MD`) → `'SPEC.MD: індекс не містить вимог'`;
    `dangling` (посилання на `docs/spec-sections/GONE-001.md` у `SPEC.MD`) → `'файл не існує'`;
    `dup` (`docs/spec-sections/COPY-001.md` з вимогою COPY-001 і сценарієм DEMO-001-S01, посилання в змісті) → `'повторний ID DEMO-001-S01'`.
    Кожен параметр — `assert any(expected in e for e in check(root, documents=spec_files(root)))`, без розгалужень у тілі: параметр — пара (функція-мутатор, очікуваний підрядок).
  - `test_scenario_does_not_cross_files`: `DEMO-001.md` без сценарію, сценарій DEMO-001-S01 — на початку `intro.md` → помилки містять `'docs/spec-sections/intro.md: сценарій DEMO-001-S01 без Requirement'` і `'вимога DEMO-001 без Scenario'`.
  - `test_spec_files_monolith`: без каталогу → `['SPEC.MD']`; `test_spec_files_sections` → `['SPEC.MD', 'docs/spec-sections/DEMO-001.md', 'docs/spec-sections/intro.md']`.
- [ ] **Крок 2:** `python -m pytest -q tests/test_spec_sections.py` → FAIL (`ImportError: spec_files`).
- [ ] **Крок 3: реалізація.** `check()` бере вимоги з `spec_index_files` над `spec_files(root)` у розкладці розділів, додає `layout_errors(root)`, а в `docs` за замовчуванням ставить `spec_files(root)` замість `'SPEC.MD'`. Повідомлення успіху в `main()` для розділів: `f'Структура SPEC (розділи: {n} файлів), матриця, …'` — решта тексту без змін. «Розділ поза змістом» = файл каталогу, на який немає посилання `](…)` з `SPEC.MD` після нормалізації шляху (`inside()` + `unquote`, без фрагмента).
- [ ] **Крок 4:** `python -m pytest -q tests/test_spec_sections.py tests/test_spec_traceability.py` → PASS; `python scripts/check_docs.py` → exit 0 (моноліт).
- [ ] **Крок 5: коміт** `feat(docs): check_docs розуміє розкладку docs/spec-sections`.

### Задача 2: `scripts/split_spec.py`

**Файли:**
- Створити: `scripts/split_spec.py`, `tests/fixtures/spec_split/SPEC.MD` (+ `docs/verification/README.md`, `docs/adr/001-x.md` фікстури)
- Тест: `tests/test_spec_sections.py`

**Інтерфейси:**
- Споживає: `markdown_lines`-правило код-блоків (через спільну `fence_states(lines) -> list[bool]`, яку ця задача виносить у `check_docs.py` і на яку переходить `markdown_lines`), `text_anchors`, `SECTIONS_DIR`, `ID`.
- Створює:
  `Block = NamedTuple(kind: Literal['head','group','req','prose'], heading: str, text: str)`;
  `cut(text: str) -> list[Block]` — `''.join(b.text for b in blocks) == text`, інакше `SplitError`;
  `PROSE_NAMES: dict[str, str]` — заголовок (`'### A1. …'`, `'## Known limitations and deviations'`, …) → ім'я файла; вступ групи — ключ `'intro:' + heading`;
  `layout(blocks, names=PROSE_NAMES) -> tuple[str, dict[str, str]]` — текст індексу й `{posix-шлях: текст}`; невідома проза → `SplitError(f'немає імені для: {heading}')`;
  `anchor_map(text: str, files: dict[str, str], index: str) -> dict[str, tuple[str, str]]` — старий якір `SPEC.MD` → (новий файл, новий якір);
  `rewrite_links(text: str, old_path: str, new_path: str, amap) -> str` — переписує лише цілі `](…)`; ціль на `SPEC.MD#x` без `x` у карті → `SplitError(f'неперенесене посилання: {target}')`;
  `blank_targets(text: str) -> str` — `re.sub(r'\]\([^)\s]*\)', ']()', …)`;
  `split(root: Path, source: Path | None = None, into_existing: bool = False) -> dict[str, bytes]` — усі файли для запису (індекс, розділи, переписані документи), обидві самоперевірки спеки §3; нічого не пише;
  `main(argv: list[str] | None = None) -> int` — `--check` (друк плану: кількість файлів, найбільший файл у байтах, розмір індексу; exit 0/1), `--from FILE`, `--into-existing`; без `--check` пише `split(...)` і друкує файли без вимоги в джерелі.
  Індекс: рядки голови до `## Зміст` без змін, далі абзац-заглушка `<!-- split_spec: правила розкладки -->` (ручний текст — у PR 2), потім кожна група `## …` з тим самим текстом і список `- [<heading без ###>](docs/spec-sections/<file>)` у порядку тексту. Старий розділ `## Зміст` замінює зміст за групами.

- [ ] **Крок 1: фікстура** `tests/fixtures/spec_split/SPEC.MD` — мінімум, що покриває «Фокус рев'ю»: голова з `## Purpose` і `## Зміст`; група `## Requirements` з вимогою `A-001` (якір над заголовком, `### Захист`-підзаголовок усередині, сценарій, `#### Технічний опис і сумісність`), вимогою `B-001` без якоря, з код-блоком, у якому `## Сцена N: Назва` і `### Requirement: FAKE`, і другим `#### Технічний опис і сумісність`; група `## Architecture` з `### A1. Межі` (проза з посиланням `[A](#a-001)` і `[дод.](docs/verification/README.md)`) і вимогою `C-001` (`### Scenario:` третього рівня, посилання `[x](#технічний-опис-і-сумісність-1)`); група `## Known limitations and deviations` (лише проза). Фікстурний ADR посилається на `../../SPEC.MD#a-001` і `../../SPEC.MD#architecture`. Тести передають `names=` власну таблицю фікстури.
- [ ] **Крок 2: падаючі тести** (усі `@pytest.mark.req('SPEC-SECTIONS')`, крім допоміжних):
  - `test_cut_is_lossless` — `''.join(...) == text` фікстури і `[b.kind for b in cut(text)] == ['head','group','req','req','group','prose','req','group']`; груповий шматок — лише рядок `## …` з порожніми рядками.
  - `test_cut_ignores_headings_in_fences` — у шматку B-001 є рядки `## Сцена N: Назва` і `### Requirement: FAKE`.
  - `test_cut_requirement_without_anchor` — `blocks[3].text.startswith('### Requirement: B-001')`, а `blocks[2].text.endswith('\n\n')`.
  - `test_layout_files` — `sorted(files) == ['docs/spec-sections/A-001.md','docs/spec-sections/B-001.md','docs/spec-sections/C-001.md','docs/spec-sections/architecture-a1.md','docs/spec-sections/known-limitations.md']`; індекс містить `'## Architecture\n'` і `'- [A1. Межі](docs/spec-sections/architecture-a1.md)'`.
  - `test_anchor_map_renumbers_duplicate_slugs` — `amap['технічний-опис-і-сумісність-1'] == ('docs/spec-sections/B-001.md', 'технічний-опис-і-сумісність')`.
  - `test_rewrite_rebases_relative_paths` — у `architecture-a1.md`: `'[дод.](../verification/README.md)'` і `'[A](A-001.md#a-001)'`.
  - `test_rewrite_keeps_group_anchor_in_index` — переписаний ADR містить `'../spec-sections/A-001.md#a-001'` і `'../../SPEC.MD#architecture'`.
  - `test_unmapped_link_fails_without_writing` (S03) — у копії фікстури в `tmp_path` посилання `[z](#absent)`; `main(['--check'])` == 1 і `pytest.raises(SplitError, match='неперенесене посилання: #absent')` для `split`; каталог `docs/spec-sections` не створено.
  - `test_split_is_deterministic` (S04) — два `split(tmp)` на копіях → однакові `dict[str, bytes]`.
  - `test_refuses_existing_dir` — каталог є, `split(root)` → `SplitError('docs/spec-sections уже існує; --into-existing')`.
  - `test_split_output_passes_check_docs` — записати вихід `split` у `tmp_path` разом з матрицею фікстури → `check(tmp, documents=spec_files(tmp)) == []`.
  - `test_branch_transfer_procedure` (S05) — `git init` у `tmp_path`; коміт M = фікстура; гілка `b` змінює абзац у A-001; на `main` коміт S = запис `split`; на гілці: `git merge main~0^` (M, no-op), `git merge --no-commit main` → конфлікт лише в `SPEC.MD` (`git diff --name-only --diff-filter=U` == `'SPEC.MD\n'`); `git show :2:SPEC.MD` у файл, `main(['--from', f, '--into-existing'])`, `git add -A`, коміт; потім `main` змінює C-001.md і `git merge main` на гілці — exit 0 без конфліктів, `A-001.md` містить зміну гілки, `C-001.md` — зміну main. Git викликається з `-c user.name=t -c user.email=t@t -c commit.gpgsign=false`.
- [ ] **Крок 3:** `python -m pytest -q tests/test_spec_sections.py -k split or cut or anchor or rewrite or branch or refuses or unmapped` → FAIL (`ModuleNotFoundError: scripts.split_spec`).
- [ ] **Крок 4: реалізація** `scripts/split_spec.py` за інтерфейсами. Докстринг містить процедуру перенесення гілки (спека §5) дослівно за кроками 1–3. `PROSE_NAMES` заповнюється з поточного `SPEC.MD` (`python scripts/split_spec.py --check` до зеленого: кожна невідома проза дає `немає імені для: …`). Імена: `architecture-a1`…`a9`, `known-limitations`, `source-map`, `references`, `r05-matrix`, вступи груп — `<коротка-назва-групи>-intro`.
- [ ] **Крок 5:** `python -m pytest -q tests/test_spec_sections.py` → PASS; `python scripts/split_spec.py --check` на справжньому `SPEC.MD` → exit 0, друк: `212 файлів`, найбільший `docs/spec-sections/MCP-BRIDGE.md`, індекс ≤ 25 КБ. Робоче дерево після `--check` без змін (`git status --short` порожній).
- [ ] **Крок 6: коміт** `feat(docs): split_spec.py ріже SPEC.MD на індекс і розділи`.

### Задача 3: контракт, матриця, CI, сайт, ліцензія

**Файли:**
- Змінити: `SPEC.MD` (нова вимога SPEC-SECTIONS у групі «Перевірність специфікації та стан перевірок» одразу після DOCS-TRACE + рядок у змісті; DOCS-TRACE; CI-SMOKE; DOCS-SITE), `docs/verification/traceability.json`, `.github/workflows/ci.yml`, `tests/test_ci_workflow.py`, `scripts/check_site.py`, `tests/test_licensing.py`.

- [ ] **Крок 1:** текст SPEC-SECTIONS (якір `spec-sections`) і сценарії S01–S05 — за спекою §4, `GIVEN/WHEN/THEN`. DOCS-TRACE: перше речення → «Специфікація (індекс `SPEC.MD` і файли `docs/spec-sections/`, [SPEC-SECTIONS](#spec-sections)) SHALL мати зміст…»; речення про охоплення перевірки посилань доповнити «файли розділів». CI-SMOKE: у перелік шляхів додати `docs/spec-sections/**`. DOCS-SITE: до переліку внутрішніх матеріалів додати `docs/spec-sections/`.
- [ ] **Крок 2:** матриця — п'ять рядків `SPEC-SECTIONS-S01…S05` з тестами задач 1–2 (S01 → `test_sections_layout_fault_is_error`, `test_scenario_does_not_cross_files`; S02 → `test_cut_is_lossless`, `test_layout_files`, `test_anchor_map_renumbers_duplicate_slugs`, `test_rewrite_rebases_relative_paths`, `test_rewrite_keeps_group_anchor_in_index`, `test_split_output_passes_check_docs`; S03 → `test_unmapped_link_fails_without_writing`; S04 → `test_split_is_deterministic`, `test_refuses_existing_dir`; S05 → `test_branch_transfer_procedure`), `scope` — одне речення меж.
- [ ] **Крок 3:** `ci.yml` — `- 'docs/spec-sections/**'` після `- 'SPEC.MD'`; у `test_ci_runs_on_a_code_push_to_any_branch` додати шлях у кортеж. `check_site.INTERNAL` += `'docs/spec-sections/'`; у `tests/test_docs_site.py` параметр внутрішніх посилань += `'../../spec-sections/A-001.md'`.
- [ ] **Крок 4:** `tests/test_licensing.py` — `PUBLIC_DESCRIPTIONS` без `'SPEC.MD'`; новий тест читає `spec_files(ROOT)` разом і перевіряє ті самі `STALE_CLAIMS` і ті самі позитивні формулювання, що й старий рядок для `SPEC.MD`.
- [ ] **Крок 5:** гейт: `python scripts/check_docs.py && python -m pytest -q` → exit 0.
- [ ] **Крок 6: коміт** `docs(spec): SPEC-SECTIONS, DOCS-TRACE, CI-SMOKE і DOCS-SITE для розділів`.

---

Далі: рев'ю ядра цілком (кінцеве рев'ю гілки), потім план PR 2 (`2026-12-08-spec-sections-move.md`) від ядра як воно є, потім PR 1 за `finishing-a-development-branch` з `cross-review`.
