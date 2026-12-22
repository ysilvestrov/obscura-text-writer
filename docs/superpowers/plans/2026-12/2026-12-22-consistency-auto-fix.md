# «Виправити автоматично»: план

> **Для виконавця:** REQUIRED SUB-SKILL: superpowers:executing-plans. Завдання виконує одна сесія по черзі, бо кожне спирається на інтерфейси попереднього.

**Мета:** з панелі «Узгодженість сцени» автор запускає виправлення прози або завдання за зауваженнями Ревізора.

**Підхід:** перегляд і запуск — окремі маршрути зв'язку. Проза: транзакція «копія прози + коментарі», далі наявний `rewrite`. Завдання: наявний `stage/brief` з додатковими розділами, результат завжди чекає на автора.

**Технології:** Python, FastAPI, pydantic, SQLite; інтерфейс — JS без фреймворку, Playwright.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-22-consistency-auto-fix-design.md`

## Загальні обмеження

- Запити без `fix_verdict_id` не змінюються байт у байт. Нові поля не записуються, доки порожні.
- Межі коментарів: 100 штук, 8000 на вказівку, 12000 загальна, 50000 разом. Нічого не обрізається.
- Префікс вказівки: `Ревізор: `. Міст MCP: 403.
- Серверні тексти — українською з перекладом в `i18n.json`; інтерфейс uk і en.
- Кожен новий тест має `req('CONSISTENCY-FIX')` на самій функції й місце в матриці.

## Review Focus

1. Подвійне натискання й повтор `request_id`: один запис, один запуск.
2. Автор змінив чернетку, коментарі чи завдання між переглядом і запуском: 409, нічого не записано.
3. Повторний запуск після відмови черги: копія й коментарі не подвоюються, раніше додане йде в запит.
4. Ревізія зауваження з цитатою, що частково накриває коментар автора: зауваження йде в загальну вказівку, коментар автора незмінний.
5. Відновлення запуску завдання після того, як зв'язок перевірили наново: виклику немає.

### Завдання 1: виправлення прози на сервері

**Файли:** створити `src/storygen/authoring/fix_notes.py`, `src/storygen/generation/link_fix.py`, `src/storygen/application/link_fix.py`, `src/storygen/web/routes_link_fix.py`; змінити `run_models.py`, `generation/assisted_writing.py`, `web/app.py`, `web/static/i18n.json`; тести `tests/authoring/test_fix_notes.py`, `tests/application/test_link_fix_prose.py`, `tests/web/test_link_fix_api.py`.

**Дає:**
- `fix_notes.place_findings(source, content_format, findings, comments, general) -> FixNotes(comments, general, places)`; `places[i]` — `comment` або `general`; `fix_notes.over_limits(notes) -> bool`.
- `link_fix.fix_plan(repo, scene_id, link) -> dict` (поля §2 спеки); `link_fix.require_verdict(view, scene_id, link, verdict_id) -> LinkVerdict`.
- `application.link_fix.start_fix(repo, coordinator, scene_id, link, *, request_id, plan_fingerprint, selected, drop_lost_comments) -> Run`.
- `RunRequest.fix_verdict_id: str | None`, `RunRequest.fix_items: list[int]`; дозволені лише для `rewrite` і `stage/brief`, `fix_items` — лише для `stage/brief` і там обов'язкові.

- [ ] Тести `place_findings`: одне місце → коментар; два зауваження з одним місцем → один коментар із роздільником; без цитати, незнайдена, двічі в тексті, на коментарі автора → загальна вказівка з цитатою; повтор на власному результаті нічого не додає; межі.
- [ ] Реалізація, зелені.
- [ ] Тести плану й запуску: копія прози; готовий текст чернетки без другої версії; втрачені коментарі зі згодою і без; усі відмови §2; застарілий план; порожній вибір; повтор `request_id`; відмова черги після запису й повтор; завдання в запиті та його селектор; звичайний `rewrite` з тим самим відбитком, що до зміни; маршрути 200, 403, 409, 422.
- [ ] Реалізація, зелені. Коміт.

### Завдання 2: виправлення завдання на сервері

**Файли:** змінити `generation/link_fix.py`, `generation/context.py`, `generation/readiness.py`, `generation/worker.py`, `generation/stages.py`, `generation/context_labels.py`, `domain.py`, `storage/repository.py`, `storage/links.py`, `web/routes_versions.py`; тести `tests/application/test_link_fix_brief.py`, `tests/web/test_link_fix_api.py`.

**Дає:**
- `build_context(..., extra_sections: Callable[[view], list[str]] | None)`; `link_fix.brief_sections(view, request) -> list[str]`.
- `VersionRef.brief_fix: str | None` (id висновку, лише `brief`).
- `link_fix.pending_brief_fix(repo, scene) -> str | None` (id версії); поле `pending_brief_fix` у відповіді `/versions`.
- `POST /api/scenes/{id}/reject-brief {version_id, expected_revision}`.

- [ ] Тести: розділи запиту й незмінність звичайного; завжди `needs_review`; рівне завдання → `completed` без версії; після прийняття зв'язки `brief` і `prose` — `unchecked`, після затвердження `brief` — `valid` і завдання свіже; відхилення й повторне відхилення; друге виправлення під час очікування; відновлення зі зміненим висновком без виклику; автор змінив завдання вручну — виправлення більше не чекає.
- [ ] Реалізація, зелені. Коміт.

### Завдання 3: інтерфейс

**Файли:** створити `web/static/link-fix.js`, `web/static/brief-changes.js`; змінити `link-actions.js`, `link-decision.js`, `brief-material.js`, `brief-proposal.js`, `templates/story.html`, `i18n.json`; тести `tests/web/link_fix.mjs` з обгорткою, браузерний `consistency-fix`.

**Дає:** дія `{type:'fix', link}`; `briefChanges(before, after) -> [{field, kind, before, after}]`.

- [ ] Чисті функції з тестами node: дія лише за розбіжності Ревізора, без прози в «Пишу сам»; рядки вікна; порівняння завдань (зміна, додавання, вилучення, переставлення).
- [ ] Вікно: прапорці, згода на втрату, попередження `draft_newer`, 409 → новий перегляд, фокус повертається.
- [ ] Панель пропозиції: зміни, «Відхилити».
- [ ] Playwright: проза й завдання від кнопки до результату, uk і en, вузький екран. Коміт.

### Завдання 4: документація

- [ ] `docs/spec-sections/CONSISTENCY-FIX.md` зі сценаріями й матрицею; посилання з VALID-LINKS, R23-REWRITE, R20-BRIEF-REVIEW, WRITING-MODE; сторінки сайту uk і en; `PLAN.md`. `check_docs`. Коміт.
