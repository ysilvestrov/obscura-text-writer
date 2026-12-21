# Відмова після наміру автора називає причину — план

> **Для агентів:** обов'язковий підскіл — superpowers:executing-plans. Кроки — чекбокси (`- [ ]`).

**Мета:** кожна відмова після дії чи «Підтвердити» називає причину; запізнілі фонові відповіді відкидаються мовчки.

**Архітектура:** модуль `action-refusal.js` без DOM захоплює стан і повертає ключ причини; місця дій показують `notice(msg(key),'warning')`. `confirmUnsaved` перевіряє причину після згоди й більше не відкидає чернетку ядра: це робить місце дії перед заміною матеріалу.

**Стек:** ванільні ES-модулі, Node-тести через pytest-обгортки, Playwright.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-21-named-refusals-design.md` (затверджено 2026-12-21).

**Нарізка:** одна гілка, один PR, три задачі. **Виконання:** inline, бо задачі ділять ті самі файли й один інтерфейс; незалежне рев'ю — перед PR.

## Global Constraints

- Новий ключ `action.material_changed`: «Матеріал змінився, поки дія готувалася. Дію не виконано.» / «The material changed while the action was being prepared. The action was not performed.»
- Новий ключ `ghost.link_no_scene`: «сцени з посилання немає серед сцен твору.» / «the scene from the link is not among the scenes of the book.»
- Наявні ключі: `m_cbac60d6d919` збереження, `m_9fafcde1c64a` запуск, `m_185b792f5bf8` незбережені правки, `m_1705600b6470` операція.
- П'ять дій PR 572 не змінюються. Дія після відмови сама не повторюється.
- Повний гейт і Playwright — по одному на машину; порт 8976 спільний.

## Review Focus

1. Програмне перезавантаження вкладки (`story-refreshed`) без питання авторові мовчить, але не затирає прапорця, зміненого під час читання. Тест — задача 2.
2. Зовнішня зміна лише плану під час відкриття Ghost Mode не заважає йому. Тест — задача 3.
3. Автор пішов на іншу вкладку й повернувся: старий запит Ghost Mode нічого не відкриває. Тест — задача 3.
4. Відмова у видаленні сцени стається до скасування зупинених запусків. Тест — задача 3.
5. Чернетка ядра лишається після відмови й зникає після справжнього переходу. Тести — задачі 1 і 3.

---

### Task 1: Спільна перевірка й `confirmUnsaved`

**Files:** Create `src/storygen/web/static/action-refusal.js`, `tests/web/js/action_refusal.mjs`, `tests/web/test_action_refusal.py`. Modify `core-review.js`, `memory-table.js` (лічильник `state.edits`), `i18n.json`, `tests/web/js/core_review.mjs`.

**Interfaces (Produces):**
- `captureState(state)` → `{sceneId, epoch, mode, choice, edits}` (відсутні лічильники — 0).
- `refusalReason(state, captured, {fields=['sceneId','epoch','mode'], unsaved, running=false, changed=false}={})` → ключ або `null`.
- `newEdits(state, captured)` → `true`, якщо незбережене з'явилося після захоплення.
- `choseOther(state, captured)`, `countChoice(state)`, `countEdit(state)`.
- `confirmUnsaved(state, ask, message, {refuse, notice}={})` → `boolean`; чернетки ядра не відкидає.
- `discardCoreDraft(state)` у `core-review.js`: відкидає чернетку ядра, якщо вона є.

- [ ] Тест `action_refusal.mjs`: порядок причин (інша сцена → збереження → запуск → незбережене → зміна), кожна окремо; `unsaved:'agreed'` пропускає старі правки й ловить нові (епоха або `edits`); порівнюються лише названі `fields`; незмінний стан → `null`; `choseOther` бачить лічильник, а не вкладку.
- [ ] Тест `core_review.mjs`: `refuse` з причиною → `false`, одне попередження, чернетка лишається; без причини → `true`, чернетка лишається; `discardCoreDraft` її прибирає; відмова автора в діалозі `refuse` не викликає.
- [ ] Запустити: падіння. Реалізувати. Запустити: зелено. Коміт.

### Task 2: Дії робочого простору

**Files:** Modify `versions.js`, `editor.js`, `trash.js`, `memory-table.js`, `ghost-mode.js`, `characters.js`, `publication.js`; тести `tests/web/js/memory-table.mjs`.

**Interfaces (Consumes):** усе із задачі 1. `show(mode, onlyIfChanged=false, chosen=false)`; `chosen` передають лише клік і клавіші вкладок.

- [ ] Умови — рядок у рядок за таблицею §3 спеки.
- [ ] Node-тести таблиці пам'яті: прапорець, змінений під час «Оновити таблицю», лишається, показано `m_185b792f5bf8`; зміна за діалогом перемикача — `action.material_changed`.
- [ ] Вибіркові Node- й pytest-тести `tests/web` зелені. Коміт.

### Task 3: Браузерні сценарії й специфікація

**Files:** Create `tests/web/browser/named-refusals.spec.mjs`. Modify `docs/spec-sections/{UI-APP-DIALOGS,SCENE-OUTLINE,MCP-BRIDGE}.md`, `docs/verification/traceability/*.json`, `docs/verification/manual.md`.

- [ ] П1–П8, П10 та Review Focus 2–5 як тести: точний текст повідомлення, відсутність запиту, що змінює дані; картки персонажів і публікація — зміна за діалогом.
- [ ] Тести падають на коді до задачі 2 (перевірити на `d2db3398` для П1–П8) і зелені після неї.
- [ ] Розділи специфікації, сценарій `UI-APP-DIALOGS-S02`, `python scripts/check_docs.py`. Коміт.
