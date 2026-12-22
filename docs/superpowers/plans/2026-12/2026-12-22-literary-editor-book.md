# Літературний редактор, PR 2: повтори, книга, огляд — план обв'язки

> **Для агентів:** обов'язковий підскіл — superpowers:executing-plans. Кроки — чекбокси (`- [ ]`).

**Мета:** повтори фраз у кожній перевірці й окремою безкоштовною дією; перевірка всієї книги «По сценах» або «Вся книга за раз»; огляд книги після останньої сцени.

**Архітектура:** `authoring/repeats.py` — чистий пошук повторів. `place_notes` вчиться додавати повтори й повертати долю кожної зауваги, щоб запис у кілька сцен складав один підсумок. Запуск лишається циклом PR 1, але `pending` — кроки: сцени й, за потреби, один крок на книгу.

**Стек:** як у PR 1. **Спека:** `docs/superpowers/specs/2026-12/2026-12-22-literary-editor-design.md` (§3–8, затверджено 2026-12-22). **Основа:** PR https://github.com/ysilvestrov/obscura-text-writer/pull/621; гілка стоїть поверх нього.

**Виконання:** inline (`executing-plans`): задачі ділять ті самі модулі.

## Рішення плану

- `RunRequest.literary_reading: 'scenes'|'book'|None` — спосіб, вибраний у діалозі книги (None — «По сценах» для сцени). Спека називає вибір у діалозі, але не поле.
- Запуск на книгу закріплює версію **кожної** сцени. Змінена автором сцена пропускається, коли до неї доходить черга; попередні сцени читаються такими, які вони є. Версію, яку створив сам запуск (копія прози), він дописує в закріплені. Для однієї сцени лишається правило PR 1: змінилося будь-що з прочитаного — виклику немає.
- Спроба на всю книгу належить останній за позицією прочитаній сцені (`execute_stage` вимагає сцени; так робить `character_extract`).
- Повтори рахуються на текстах у мить запису сцени, а не перегляду.
- «Лише повтори» — той самий режим `literary` без ролі, спроб і вартості.

## Global Constraints

- Повтор: фраза 3–12 слів у межах речення; ≥ 2 змістовні слова в ≥ 4 сценах або ≥ 3 змістовні в ≥ 2 сценах. Основа слова: нижній регістр; довше за 4 літери — без двох останніх, не коротше 4. Імена карток (усі форми) і службові слова змістовними не є. Довша фраза поглинає коротшу на тому самому місці. Перша поява в книзі не коментується. До 10 на сцену: за кількістю сцен, далі змістовних слів. Лише `uk` та `en`.
- Текст: `Повтор: „сіла на край ліжка“ — ще в сценах 2, 8, 12` / `Repeat: “…” — also in scenes 2, 8, 12`.
- Відхилений повтор не коментується в тій самій сцені; у лічбі сцен вона лишається.
- Межі коментарів відкидають спершу повтори, потім останні зауваги; коментарі автора — ніколи.
- Заміна — таблиця §6 спеки. Перевірка, що закінчилася збоєм, нічого не прибирає.
- Нові поля не серіалізуються, поки типові. Тексти — `uk` і `en`.

## Review Focus

1. Книга з самої прози: крок сцени 1 створює чернетку-копію, і крок сцени 2 не вважає сцену 1 зміненою автором. Тест — задача 3.
2. Автор править сцену 7, поки запуск читає сцену 3: сцену 7 пропущено з причиною, 8–23 перевірено. Тест — задача 3.
3. Заувага сцени 10 із цитатою сцени 3 під час запуску на книгу стоїть в обох сценах, не рахується двічі, а нова перевірка сцени 10 прибирає обидві. Тест — задача 2.
4. Огляд не вміщується або падає: зауваги «По сценах» уже записано й лишаються. Тест — задача 3.
5. Ім'я героя в іншому відмінку чи подвійне ім'я не робить фразу повтором. Тест — задача 1.

---

### Task 1: Повтори

**Files:** Create `src/storygen/authoring/repeats.py`, `tests/authoring/test_repeats.py`; Modify `authoring/literary_notes.py`, `tests/authoring/test_literary_notes.py`.

**Interfaces (Produces):**
- `Repeat(start: int, end: int, phrase: str, key: str, scenes: tuple[int, ...])` — межі в джерелі сцени, видимий текст, SHA-256 основ, номери інших сцен.
- `find_repeats(texts: list[WorkingText], names: Iterable[str], language: str, dismissed: dict[str, set[str]]) -> dict[str, Repeats]`, `Repeats(items: list[Repeat], dropped: int)`; інша мова → `{}`; `LANGUAGES = ('uk', 'en')`.
- `place_notes(..., repeats: Repeats | None = None, reading='scene', origin: dict[int, str] | None = None) -> Placement`; `Placement` + `fates: list[str]` (на кожну заувагу: `placed`, `dropped`, `elsewhere` або причина `Unplaced`), `repeats: int`, `repeats_dropped: int`.

- [ ] Тести порогів: рівно 2 змістовні в 4 сценах — є, у 3 — немає; 3 змістовні у 2 — є; 12 і 13 слів; межа речення; форми слова («край ліжка» / «краю ліжка»); імена; поглинання; перша поява; 11 повторів → 10 і `dropped == 1` з правильним порядком; відхилений ключ; `de` → `{}`; порожній список і одна сцена → нічого.
- [ ] Тести об'єднання: повтор на заувазі моделі — один коментар із двома позначками; на коментарі автора — вільна частина або нічого; межа 100 відкидає повтори перед зауваги.
- [ ] Побачити падіння; реалізувати; комiт `feat(literary): повтори фраз`.

### Task 2: Запис у кілька сцен

**Files:** Modify `generation/literary_review.py`, `authoring/literary_notes.py` (`without_scene_notes` → `without_marks(comments, drop: Callable[[NoteMark], bool])`), `storage/literary_store.py`; Test `tests/generation/test_literary_review.py`, новий `tests/generation/test_literary_book.py`.

**Interfaces (Produces):**
- `apply_review(repo, target, texts, notes, *, scene_revision, comments_revision, spread=False) -> ReviewResult` — перевірювана сцена, потім інші: цитати (лише `spread`) і прибирання старих `note` з походженням цієї сцени (завжди). `ReviewResult` + `repeats`, `repeats_dropped`, `versions: dict[str, str]` (створені чернетки).
- `apply_book(repo, texts, notes, *, pins: dict[str, tuple[int, int]], repeats: bool) -> list[ReviewResult]` — кожна сцена окремо; змінена не отримує нічого.
- `apply_repeats(repo, story_id, scene_id) -> ReviewResult`.

- [ ] Тести таблиці §6 порядково; Review Focus 3; процитована сцена з пропозицією лишає цитату в тексті; змінена процитована сцена → `source_changed`; повтори без змін не створюють ревізії; `material_status` інших сцен незмінний; fsck чистий.
- [ ] Падіння → код → комiт `feat(literary): запис зауваг у кілька сцен`.

### Task 3: Запит на книгу, перегляд, запуск

**Files:** Modify `generation/literary_context.py` (`build_book_context(repo, story_id, settings, *, known=False, view=None)`), `literary_plan.py`, `literary_run.py`, `run_models.py`, `providers/models.py`, `authoring/blueprints.py`, `role_profiles.py`, `prompts.py`, `readiness.py`, `worker.py`, `web/routes_literary.py`; Create `resources/literary_book_{uk,en}_v1.txt`; Test `test_literary_context.py`, `test_literary_run.py`, `test_literary_book.py`, `test_literary_api.py`, `test_literary_settings.py`.

**Interfaces (Produces):**
- `RunRequest`: `scene_id: None` дозволено для `literary`; `literary_scope: 'all'|'repeats'='all'`; `literary_reading: 'scenes'|'book'|None`; `literary_overview: bool=False`. Несумісні поєднання відхиляються: спосіб чи джерело не для свого обсягу, огляд із «за раз» чи «лише повтори».
- `RoleSettings.literary_reading: 'scenes'|'book'='scenes'`, для іншої ролі відхиляється.
- `literary_plan(repo, story_id, scene_id=None, source=None, *, scope='all', reading=None, overview=False, view=None)`; поля + `reading`, `overview: {offered, reason}`, `repeats: {scenes, places, language}`; `calls` і вартість — сума кроків.
- checkpoint: `{phase, executor, pending: [scene_id | 'book'], versions: {scene_id: version_id}, results, texts?}`; рядок підсумку + `repeats`, `repeats_dropped`, `step: 'scene'|'book'`.

- [ ] Тести: ціна книги — сума; пропущені з причинами; огляд пропонується лише на останній сцені завершеної книги; не вміщується «за раз» → причина; «Лише повтори» без ролі, бюджету й спроб; Review Focus 1, 2, 4; збій посередині й відновлення питають лише решту; скасування між сценами; обірвана відповідь на книгу нічого не пише; старий запис без нових полів читається.
- [ ] Падіння → код → комiт `feat(literary): перевірка книги й огляд`.

### Task 4: Інтерфейс і специфікація

**Files:** Modify `templates/{story,settings}.html`, `static/{literary-run,settings,run-summary}.js`, `app.css`, `i18n.json`, `tests/web/js/literary_run.mjs`, `tests/web/browser/{server.py,literary-editor.spec.mjs}`, `docs/spec-sections/{LITERARY-EDITOR,ROLE-PROFILES,MODEL-001}.md`, матриця, `docs/verification/manual.md`, `PLAN.md`.

- [ ] Другий пункт меню «Літературний редактор: уся книга…»; у діалозі — «З моделлю / Лише повтори», спосіб читання (книга, початково з налаштувань), прапорець огляду з причиною недоступності; підсумок по сценах із назвами й посиланнями; спосіб читання в налаштуваннях ролі.
- [ ] Node-тести, Playwright (книга, лише повтори, 390 px), знімки переглянути очима; сценарії S10–S13; комiт `feat(literary): діалог книги`.
- [ ] Наскрізне рев'ю, cross-review, гейт, PR.
