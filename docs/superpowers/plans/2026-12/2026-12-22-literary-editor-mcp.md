# Літературний редактор, PR 3: MCP — план

> **Для агентів:** обов'язковий підскіл — superpowers:executing-plans. Кроки — чекбокси (`- [ ]`).

**Мета:** чат запускає перевірку моделлю Obscura за згодою автора або перевіряє сцени сам, без провайдера й витрат.

**Архітектура:** `application/chat_literary.py` дає завдання й приймає відповідь; запис — той самий `apply_review` з `spread=False`. Міст додає дію `literary` до `start_run`, блок до `get_run` і етап `literary` до інструментів етапів.

**Стек:** як у PR 1–2. **Спека:** `docs/superpowers/specs/2026-12/2026-12-22-literary-editor-design.md` (§9, §12, затверджено 2026-12-22). **Основа:** PR https://github.com/ysilvestrov/obscura-text-writer/pull/623; гілка стоїть поверх нього.

**Виконання:** inline (`executing-plans`): дві залежні задачі.

## Рішення плану

- Відповідь чату не створює спроби: провайдера немає, а версія-копія — ті самі байти прози. `external_origin` приймається й не зберігається, як у `memory_entities`.
- Тексти для звірки цитат — робочі тексти **всіх** сцен на мить збереження: чат міг прочитати й пізніші.
- Завдання має ще `earlier_scenes: [{scene_id, number, title, material}]`: без цього чат не знає, чернетку чи прозу попередньої сцени читати, і його цитати не знайшлися б.
- Сцена, яку не перевіряють, дає `skipped` і `message`, як `place_setting`, щоб обхід книги не зупинявся.
- `start_run` має ще `reading` (типово — з налаштувань ролі) і `overview` (типово true, як у діалозі): огляд — окремий платний виклик, і автор мусить мати змогу від нього відмовитися.
- Під час перенесення пам'яті збереження чекає (409), як кожен `chat-result`.

## Global Constraints

- `literary` дозволено в режимах `chat`, `obscura`, `author`; `edit` і `draft` — без змін.
- Без `confirm` нічого не стає в чергу; запуск — лише з `plan_fingerprint` показаного перегляду, сервер відмовляє мосту без нього.
- Матеріал: відхилені зауваги, номер, назва й робочий текст сцени; тексту попередніх сцен немає.
- `task_fingerprint` — версія, ревізія коментарів, інструкції й матеріал; інший — 409 без запису.
- Тексти сервера — `uk` і `en`.

## Review Focus

1. Чат надсилає виправлену заувагу окремо, без решти: перші зауваги зникнуть. Інструкція й опис інструмента кажуть надсилати повний список. Тест — задача 1.
2. Перше збереження нічого не розмістило: відбиток той самий, повтор приймається. Тест — задача 1.
3. Автор видалив заувагу між завданням і відповіддю: 409. Тест — задача 1.
4. Заувага цитує лише іншу сцену: коментаря немає ніде, вона повертається чатові. Тест — задача 1.
5. `scope='repeats'` без налаштованої ролі: перегляд готовий, вартості немає. Тест — задача 2.

---

### Task 1: Завдання й відповідь чату

**Files:** Create `src/storygen/application/chat_literary.py`, `tests/application/test_chat_literary.py`; Modify `generation/literary_context.py`, `generation/literary_output.py`, `web/routes_versions.py`, `web/bridge_marker.py`; Test `tests/web/test_literary_api.py`.

**Interfaces (Produces):**
- `literary_context.chat_material(repo, view, scene, target) -> str`; `literary_context.chat_instructions(view, story, settings) -> str` — промпт ролі й доповнення `LABELS[...]['chat']`.
- `literary_output.literary_violations(raw: str) -> list[str]` — порушення схеми з місцем (`notes.0.quotes: …`), `[]` для чинної відповіді.
- `chat_literary.literary_task(repo, scene_id, offset=0, max_chars=20000) -> dict`; `literary_result(repo, scene_id, expected_fingerprint, text) -> dict` з ключами `state, version_id, created_draft, revision, placed, dropped, repeats, repeats_dropped, unplaced`.

- [ ] Тести: матеріал без тексту попередніх сцен; `earlier_scenes` називає голову; відхилена заувага в матеріалі; частини; власний промпт; роль не налаштована; причини пропуску; застаріле завдання після зміни тексту, коментаря й повторного збереження; повна заміна; повтор; цитата іншої сцени лише в тексті коментаря; порушення схеми; режими твору через маршрут; перенос пам'яті.
- [ ] Побачити падіння; реалізувати; коміт `feat(literary): перевірка сцени самим чатом`.

### Task 2: Інструменти моста й довідка

**Files:** Modify `mcp/bridge.py`, `web/bridge_marker.py`, `static/i18n.json`; `docs/spec-sections/{LITERARY-EDITOR,MCP-BRIDGE,WRITING-MODE}.md`, `docs/site/{uk,en}/mcp.md`, матриці, `PLAN.md`; Create `tests/mcp/test_bridge_literary.py`; Modify `tests/web/test_literary_api.py` (міст тепер запускає, але лише з відбитком).

**Interfaces:** `start_run(..., scope: 'all'|'places'|'repeats', reading: 'scenes'|'book'|None, overview: bool|None)`; `get_run(...)['literary'] = {phase, reading, steps_pending, results}`; `LITERARY_PLAN_REQUIRED` у `bridge_marker`.

- [ ] Тести: перегляд і запуск у трьох режимах; без відбитка, зі старим, прямий запит моста без відбитка; `scope='repeats'` без ролі; `reading`/`overview`/`scope` не для своєї дії — відмова до запиту; підсумок у `get_run`; завдання й відповідь через міст; `next_steps` у трьох режимах лише для сцени з прозою; переклад нового тексту.
- [ ] Побачити падіння; реалізувати; документація; коміт `feat(literary): літературний редактор через MCP`.
