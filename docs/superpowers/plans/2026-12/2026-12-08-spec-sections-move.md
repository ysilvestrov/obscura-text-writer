# Специфікація розділами — план перенесення (PR 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Мета:** розрізати `SPEC.MD` на `main` скриптом з PR 1 і поправити формулювання про місце специфікації. PR 2 змінює лише документацію.

**Архітектура:** перший коміт — чистий вихід `scripts/split_spec.py`, перевірюваний повторним запуском; другий — ручні правки тексту.

**Стек:** Python 3.12, git.

**Спека:** [2026-12-08-spec-sections-design.md](../../specs/2026-12/2026-12-08-spec-sections-design.md), §5–6. Ядро — [2026-12-08-spec-sections-core.md](2026-12-08-spec-sections-core.md).

## Глобальні обмеження

- Починати лише після злиття PR 1 у `main`; гілка від свіжого `main`.
- Перший коміт не містить жодної ручної правки.
- Жодних змін коду, тестів, `ci.yml` чи `traceability.json`: якщо гейт їх вимагає, це дефект PR 1, а не PR 2.

## Фокус рев'ю

1. Відкриті гілки, що змінюють моноліт після `<M>`: опис PR 2 перелічує їх за станом на день злиття.
2. Посилання з текстом «SPEC.MD», які тепер ведуть у файл розділу (`docs/waitlist.md`, ADR): текст посилання відповідає цілі.
3. Рядок навігації старого «Змісту» (перевірки, STATUS, ADR) повернуто в індекс.

---

### Задача 4: коміт виходу скрипта

- [ ] **Крок 1:** `git switch -c claude/spec-sections-move main`; `python scripts/split_spec.py --check` → exit 0, у виводі 211 (або більше, якщо в `main` додалися вимоги) файлів розділів, `інших документів зі зміненими посиланнями: 6` або більше.
- [ ] **Крок 2:** `python scripts/split_spec.py` → той самий вивід; `python scripts/check_docs.py` → `Структура SPEC (розділи: N файлів) …`, exit 0.
- [ ] **Крок 3:** `sha256sum SPEC.MD` для `git show HEAD:SPEC.MD` (вхід) записати для опису PR.
- [ ] **Крок 4:** коміт `docs(spec): розбити SPEC.MD на індекс і docs/spec-sections (вихід split_spec.py)`.

### Задача 5: ручні правки

- [ ] **Крок 1:** індекс: речення Purpose «На запит власника всі можливості й технічні рішення зібрані в одному кореневому файлі» → опис розкладки (індекс + `docs/spec-sections/`, вимога SPEC-SECTIONS); абзац «як читати й додавати вимоги» замість `<!-- split_spec: правила розкладки -->` (новий файл `<ID>.md` + рядок змісту; процедура перенесення гілки — докстринг `scripts/split_spec.py`); рядок навігації старого «Змісту».
- [ ] **Крок 2:** `AGENTS.md`, `CONTRIBUTING.md`, `README.md`, `PRODUCT.md`, `DESIGN.md`: де йдеться про місце правил — «у специфікації (`SPEC.MD` і `docs/spec-sections/`)»; посилання лишаються на `SPEC.MD`. `docs/waitlist.md`, ADR: текст посилань «SPEC.MD» → ID вимоги.
- [ ] **Крок 3:** гейт `python scripts/check_docs.py && python -m pytest -q` → exit 0.
- [ ] **Крок 4:** коміт `docs: описати розкладку специфікації розділами`.
- [ ] **Крок 5:** PR проти `main`: `Cross-review: skipped (docs-only)`, вивід `--check`, хеш входу, команда перевірки першого коміту (`git checkout <M> && python scripts/split_spec.py && git diff --stat <перший коміт>` → порожньо), перелік відкритих гілок з монолітом, `Closes #N`, якщо є issue.
