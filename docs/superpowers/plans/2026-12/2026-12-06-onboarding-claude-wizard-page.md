# Дорога Claude: сторінка майстра й документація — план реалізації (PR 3 з 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** людина проходить майстер `/welcome` дорогою Claude: підключає Claude Desktop, вибирає режим, імпортує рукопис, а персонажів і пам'ять перших розділів (і решти) будує Claude за кнопками «Відкрити в Claude».

**Architecture:** сервер уже дає все потрібне (PR #433): `state.kind`, крок `claude`, `first.executor/chat/next='chat'`, `rest.chat`, `POST /api/onboarding/claude/open`. Сторінка додає крок `claude` (виклики наявних `/api/connect/claude-desktop*`), гілку режиму з `PUT route {kind:'claude_chat'}`, попередження рейтингу на кроці 5 і гілку виконавця `chat` у `welcome-first.js` (кроки 6–7). Чисті функції — у `welcome-state.js` (node-тести), поведінка — Playwright з підміною `claude/open` через `page.route` (сервер тестів не відкриває справжнього Claude).

**Tech Stack:** ванільний JS-модуль, Jinja-шаблон, `static/i18n.json`, Playwright (`pnpm --dir frontend exec playwright test`), pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-05-onboarding-claude-design.md` (§4 «Сторінка», §5, §6, §7 п. 3).

## Global Constraints

- SPEC.MD і `docs/verification/traceability.json` — у тому самому коміті, що й код; `check_docs.py` зелений. Playwright-сценарії в traceability — як ручна процедура з причиною (як ONBOARDING-ROUTE-S05): `check_docs.py` індексує лише pytest.
- Користувацька документація: `docs/site/{uk,en}/first-run.md` обидві мови разом, потім `python scripts/check_site.py --rehash first-run`; знімки — лише нейтральні приклади (книга про пірс).
- Тексти сторінки — ключі `static/i18n.json` uk і en; серверні тексти — через `diagnostic()`.
- Майстер не каже «Claude підключено» — лише «налаштування записано» (STORE-MCP-001); не обіцяє безкоштовний план Claude.
- Сторінка ніколи не будує посилання `claude://` сама: лише показує `query` з відповіді сервера (кнопка «Копіювати»).
- Playwright і сервер знімків не мають відкривати справжній Claude Desktop чи змінювати його налаштування: ізоляція — на рівні сервера тестів (задача 1, крок 0), а не підмін у кожному тесті.
- Playwright із worktree: junction-и `.venv` → `C:\Projects\text-generator\.venv` і `frontend\node_modules` → `C:\Projects\text-generator\frontend\node_modules` (перевірити `git check-ignore`), команда `cd frontend && npx playwright test welcome --reporter=line` (обидва spec `welcome*`); після плану junction-и прибрати `cmd /c rmdir` (без `-Recurse`).
- SPEC — у коміті кожної задачі: задача 1 оновлює S07 (картка Claude більше не «скоро») і додає S16 (кроки 1–5 дороги Claude), задача 2 додає S17 (кроки 6–7); задача 3 — лише сайт, знімки й ручна процедура живого прогону.

## Review Focus

1. **Повернення з Claude на OpenRouter посеред майстра** («Перейти на OpenRouter» після трьох відмов, або кнопка кроку 1): сторінка показує кроки ключа й комплекту, ховає крок Claude, і `PUT state {route_kind:'openrouter'}` веде на ключ. Тест — задача 1.
2. **Claude Desktop не встановлено (409 `claude_missing`)**: сторінка показує запит у полі лише для читання, «Копіювати» й посилання на завантаження, а не загальну помилку; інші 409 (змінена межа) — звичайним рядком помилки. Тест — задача 2.
3. **Опитування стану поки Claude працює** зупиняється, коли людина йде з кроку 6, і не перемикає крок саме (як полиш #27), але переходить до перегляду, щойно сервер дав `review`. Тест — задача 2.
4. **Книга в режимі «пише Obscura» на дорозі Claude** (`first.chat.memory_writable=false`): на кроці пам'яті — причина з порадою змінити режим, без кнопки. Тест — задача 2.
5. **Нумерація кроків угорі** на дорозі Claude не має дірок («1. Дорога, 2. Claude Desktop, 3. Режим…»), а на OpenRouter лишається як була. Тест — задача 1.

---

### Задача 1: кроки 1–5 дороги Claude

**Files:**
- Modify: `src/storygen/web/templates/welcome.html` (картка Claude активна; кнопка навігації `data-goto="claude"`; секція `#welcome-claude`; картка режиму `chat`; `#welcome-claude-adult` на кроці 5)
- Modify: `src/storygen/web/static/welcome.js`, `src/storygen/web/static/welcome-state.js`, `src/storygen/web/static/i18n.json`, `src/storygen/web/static/app.css` (за потреби)
- Modify: `tests/web/browser/server.py` (`/test-welcome` не падає на дорозі Claude: згоди скидаються лише для пресета OpenRouter; ізоляція Claude — крок 0)
- Modify: `tests/web/browser/welcome.spec.mjs:26` (картка Claude активна, «скоро» лише в ChatGPT), `SPEC.MD` S07 і новий S16, `docs/verification/manual.md` (S07-текст і `#welcome-claude-browser`), traceability
- Test: `tests/web/js/welcome_state.mjs` + `tests/web/test_welcome_state_js.py`; `tests/web/browser/welcome-claude.spec.mjs`

**Interfaces:**
- Consumes: `GET /api/onboarding/state` → `kind`, `step ∈ …|'claude'`; `PUT /api/onboarding/route {kind:'claude_chat', writing_mode:'chat'|'author', expected_revision}`; `POST /api/connect/claude-desktop` (`{result, path}`; 404 з `fallback`), `…/restart` (`{started}`), `…/bundle` (`{path}`).
- Produces (у `welcome-state.js`):
  - `STEP_ORDER = ['way','claude','key','bundle','mode','manuscript','first','result']`;
  - `routeKind(state) -> 'openrouter'|'claude_chat'|null` = `state.record.route_kind ?? state.kind ?? null`;
  - `visibleSteps(kind) -> string[]` — без `key`/`bundle` для `claude_chat`, без `claude` інакше;
  - `claudeRouteBody(mode, revision) -> {kind:'claude_chat', writing_mode:mode, expected_revision:revision??null}`;
  - `adultWarning(state) -> boolean` — дорога Claude і `story.content_rating.sexual >= 1`.
- Сторінка: `#welcome-way-claude` → `putState({step:'claude', route_kind:'claude_chat'})` → `show('claude')`; навігація показує лише `visibleSteps` і перенумеровує видимі кнопки (`.welcome-step-number` = «N.»).
- Крок `claude`: `#welcome-claude-connect` («Записати Obscura в Claude Desktop») → результат `connect.desktop_added|unchanged` з шляхом + «Перезапустити Claude зараз» (`confirmDialog(connect.restart_warning)`) / «Перезапущу сам» (`connect.restart_self_help`); 404 з `fallback` → «Підготувати obscura.mcpb» → `connect.fallback_steps`. Посилання `https://claude.ai/download`. Примітка: Claude Desktop потрібен, на безкоштовному плані Claude може не бачити Obscura (тоді — підписка Claude або OpenRouter). `#welcome-claude-next` → `show('mode')` (активна завжди: Obscura не бачить живого з'єднання).
- Крок `mode` на дорозі Claude: картки «Пише Claude» (`chat`, наперед вибрана) і «Пишу сам» (`author`); картка `obscura` прихована; «Далі» → `PUT route claudeRouteBody` → без «застосувати до наявних» → `finish()`.
- `modeChoice(kind, savedRoute) -> 'chat'|'author'|'obscura'` (чиста функція): збережений режим береться, лише коли вид збереженої дороги = `kind` і режим допустимий для виду; інакше `chat` для Claude, `obscura` для OpenRouter. `drawMode` ставить `checked` саме цій картці й знімає з прихованої; обробник читає `:checked` лише серед видимих карток.
- `loadBundles` копіює бюджет і комплект зі `state.route` лише для дороги `openrouter` (на дорозі Claude полів немає).
- Крок 5: `#welcome-claude-adult` видно, коли `adultWarning(state)`; імпорт не блокується; згоди на дорозі Claude немає.

- [ ] **Step 0: Ізоляція сервера тестів.** У `server.py` (і в сервері `capture_screenshots.py`, якщо він окремий): `claude_open.claude_registered` → перемикач (типово `True`), `claude_open.open_link` → запис у список; `POST /test-claude-open {registered?}` ставить перемикач і повертає `{opened:[url…]}` (і чистить список); `routes_connect._roots` → `Roots` у тимчасовій теці сервера (немає `claude_desktop_config.json` → 404 `fallback`; файл, створений фікстурою, — `added`); `claude_connect.restart_desktop` → `{started: true}` без процесів. Перевірка: pytest не потрібен; Playwright-тест кроку `claude` без `page.route` пише лише в тимчасову теку.

- [ ] **Step 1: Node-тести, що падають** (`tests/web/js/welcome_state.mjs`):

```js
assert.deepEqual(visibleSteps('claude_chat'), ['way','claude','mode','manuscript','first','result']);
assert.deepEqual(visibleSteps('openrouter'), ['way','key','bundle','mode','manuscript','first','result']);
assert.equal(routeKind({record:{route_kind:'openrouter'}, kind:'claude_chat'}), 'openrouter');
assert.equal(routeKind({record:{route_kind:null}, kind:'claude_chat'}), 'claude_chat');
assert.deepEqual(claudeRouteBody('author', 3), {kind:'claude_chat', writing_mode:'author', expected_revision:3});
assert.equal(adultWarning({kind:'claude_chat', record:{}, story:{content_rating:{sexual:1}}}), true);
assert.equal(adultWarning({kind:'openrouter', record:{}, story:{content_rating:{sexual:2}}}), false);
assert.equal(navAllowed('mode', {step:'claude', story:null}, 'claude'), false);   // the mode opens after the step shows it
assert.equal(navAllowed('claude', {step:'manuscript', story:null}), true);
```

Run: `PYTHONUTF8=1 …/python.exe -m pytest tests/web/test_welcome_state_js.py -q -p no:cacheprovider`. Expected: FAIL (`visibleSteps` не експортовано).

- [ ] **Step 2: Реалізувати функції** у `welcome-state.js`; Run → PASS.

- [ ] **Step 3: Playwright, що падає** (`tests/web/browser/welcome-claude.spec.mjs`, підміна `/api/connect/claude-desktop*` як у `claude-connect.spec.mjs`):
  - `the Claude way: connect, restart choice, mode «Пише Claude», a claude_chat route` — картка Claude активна; навігація «1. Дорога 2. Claude Desktop 3. Режим 4. Рукопис…», кнопок ключа й комплекту немає; «Записати…» показує шлях і не містить «підключено»; «Перезапущу сам» показує допомогу; «Далі» → режим без картки «Пише Obscura»; «Далі» → `GET /api/onboarding/route` = `{kind:'claude_chat', writing_mode:'chat'}`; крок `manuscript`.
  - `no Desktop config → the obscura.mcpb fallback` — 404 `fallback` → кнопка й кроки `.mcpb`.
  - `back to OpenRouter from the way, and back to Claude` (Review Focus 1, 5) — зберегти дорогу Claude (режим `author`), натиснути «1.», вибрати OpenRouter → крок ключа (у навігації «2. Ключ», немає «Claude Desktop»), комплект із бюджетом 5/1 (не «undefined»), режим «Пише Obscura» → збережено `openrouter`/`obscura`; потім знову Claude → режим «Пише Claude» вибрано → збережено `claude_chat`/`chat` (жодного 422).
  - `an adult book on the Claude way: the soft warning, import not blocked` — дорога Claude + зразок через `/test-welcome-first {"state":"extract","route":"claude","rating":1}` → крок 5 показує `#welcome-claude-adult`, кнопка «Далі» видима, згоди немає.

Run: `pnpm --dir frontend exec playwright test welcome-claude.spec.mjs`. Expected: FAIL.

- [ ] **Step 4: Реалізувати** шаблон, `welcome.js`, i18n, фікстуру `server.py` (`route: 'claude'` у `/test-welcome-first` зберігає дорогу Claude замість очікування збереженої; `rating`); `welcome.spec.mjs:26` — Claude активна. Run `welcome*` → PASS.
- [ ] **Step 4a: SPEC S07 + S16, manual.md, traceability;** `check_docs.py` зелений.

- [ ] **Step 5: Коміт** `feat(welcome): дорога Claude — кроки 1–5`.

### Задача 2: кроки 6–7 дороги Claude

**Files:**
- Modify: `src/storygen/web/static/welcome-first.js`, `src/storygen/web/static/welcome-state.js`, `src/storygen/web/static/i18n.json`, `src/storygen/web/templates/welcome.html` (контейнер кнопок кроку 7)
- Modify: `tests/web/browser/server.py` (`/test-welcome-first` стани дороги Claude), `SPEC.MD` S17, `docs/verification/manual.md`, traceability
- Test: `tests/web/js/welcome_state.mjs`, `tests/web/browser/welcome-claude.spec.mjs`

**Interfaces:**
- Consumes: `first.executor`, `first.next ∈ …|'chat'`, `first.chat = {extract:{done,total,stale}|null, memory:{done,total}, memory_writable, rejected}`, `rest.chat` тієї самої форми; `POST /api/onboarding/claude/open {action, story_id, restart?}` → 200 `{opened, query, url, session|limit}` або 409 `{reason:'claude_missing', query, detail}`.
- Produces (у `welcome-state.js`):
  - `chatProgress(chat) -> {key, params}` — `extract` незавершений → `welcome.claude.progress_extract {p0:done+1 (не більше total), p1:total}`; інакше `welcome.claude.progress_memory {p0:memory.done, p1:memory.total}`;
  - `chatAction(first) -> 'extract'|'memory'|null` — що відкриває «Відкрити Claude ще раз» на `next='chat'`: `extract`, коли `chat.extract` незавершений, інакше `memory`;
  - `REJECTED_LIMIT = 3`.
- Поведінка `welcome-first.js` за `first.executor === 'chat'`:
  - `extract`: «Завдання виконає Claude у межах вашої підписки» + «Натисніть «Надіслати» в Claude»; `chat.extract?.stale` → пояснення «Текст змінився — пошук почнеться заново»; кнопка «Знайти персонажів у Claude» → `claude/open {action:'extract'}` → `again()`.
  - `build`: `memory_writable === false` → причина (`diagnostic` тексту `CHAT_MEMORY_OBSCURA`), без кнопки; інакше «Побудувати пам'ять у Claude» → `claude/open {action:'memory'}`.
  - `chat`: рядок `chatProgress`, «Відкрити Claude ще раз» (дія `chatAction`), завжди підказка «Claude відмовився чи зупинився? …» з кнопкою «Перейти на OpenRouter» (`show('way')`); `rejected >= 3` → явне пояснення над кнопками. Опитування `refresh()` кожні 3 с, перемальовування, коли `first.next` чи поступ змінився; `stop()` його зупиняє.
  - 409 `claude_missing` будь-якої дії → блок `#welcome-claude-missing`: пояснення, `<textarea readonly>` з `query`, «Копіювати» (`navigator.clipboard.writeText`), посилання `https://claude.ai/download`. Інші помилки → `failed(error)`.
  - `review`, `ages` — як зараз; ціни на дорозі Claude не показуються.
  - `#welcome-first-progress` на дорозі Claude — рядок `chatProgress(first.chat)` замість рядка запусків.
  - Останній запит після 409 `claude_missing` (`lastQuery`) зберігається в замиканні й показується блоком «Копіювати» й на панелі `chat` після оновлення стану (робота вже підготовлена, тож `extract` стає `chat`).
- Крок 7 на дорозі Claude (`state.first.executor === 'chat'`), правило з фактів — `restChatAction(state) -> {kind, reason?}`:
  - `rest.chat.extract` немає або `stale` → `rest_extract` («Знайти персонажів решти в Claude»; для `stale` — пояснення «текст змінився»);
  - пошук незавершений → `rest_wait` (поступ груп, «Відкрити Claude ще раз» = `rest_extract`);
  - завершений, але `first.proposal_pending` → `rest_review` (посилання на сторінку персонажів, без кнопки пам'яті);
  - `rest.ages` має `missing`/`minors`/`empty_cast` → `rest_ages` (пояснення й посилання на сторінку персонажів: запобіжник рейтингу відхилить такі завдання, і вони не рахуються як відмови);
  - `rest.chat.memory_writable === false` → причина режиму;
  - `rest.chat.memory.done < total` → `rest_memory` («Побудувати пам'ять решти в Claude», поступ сцен);
  - інакше `rest_done`.
  Крок 7 опитує стан кожні 5 с, поки дія `rest_wait` або після натискання `rest_memory` пам'ять решти неповна; `stop()` зупиняє.

- [ ] **Step 1: Node-тести, що падають:**

```js
assert.deepEqual(chatProgress({extract:{done:1,total:3,stale:false}, memory:{done:0,total:2}}), {key:'welcome.claude.progress_extract', params:{p0:2,p1:3}});
assert.deepEqual(chatProgress({extract:{done:3,total:3,stale:false}, memory:{done:1,total:2}}), {key:'welcome.claude.progress_memory', params:{p0:1,p1:2}});
assert.deepEqual(chatProgress({extract:null, memory:{done:0,total:2}}), {key:'welcome.claude.progress_memory', params:{p0:0,p1:2}});
assert.equal(chatAction({chat:{extract:{done:0,total:2}}}), 'extract');
assert.equal(chatAction({chat:{extract:{done:2,total:2}}}), 'memory');
```

Плюс `restChatAction` для кожної гілки правила вище й `modeChoice` (задача 1). Run → FAIL; реалізувати; Run → PASS.

- [ ] **Step 2: Фікстура:** `/test-welcome-first {"route":"claude", "state": "extract"|"chat"|"build"|"rejected"|"obscura_mode"|"result"}` — `chat`: відкрита сесія над першими розділами (`claude_open.prepare(repo, id, 'extract')`); `build`: картки й склад; `rejected`: `build` + межа + три `note_memory_answer(False)`; `obscura_mode`: `build` + режим твору `obscura`; `result`: пам'ять перших розділів чинна, є решта.

- [ ] **Step 3: Playwright, що падає:**
  - `Claude step 6: «Знайти персонажів у Claude» opens Claude, then «Claude працює» with the group line` — підміна `claude/open` записує тіло й відповідає 200; тіло `{action:'extract', story_id}`; після цього (стан `chat` з фікстури) — рядок «група 1 з N» і «Відкрити Claude ще раз»; цін немає.
  - `no Claude Desktop → the request to copy` (Review Focus 2) — `/test-claude-open {registered:false}`, справжній `claude/open` → 409 `claude_missing` → `textarea` з запитом, «Копіювати» (дозвіл `clipboard-read/write` у контексті тесту, перевірити вміст буфера); після оновлення стану (`chat`) блок лишається; 409 без `reason` (підміна `page.route`) → рядок помилки, без `textarea`.
  - `three refusals → the explanation and «Перейти на OpenRouter»` — стан `rejected` → текст пояснення; кнопка веде на крок 1.
  - `an «Obscura writes» book: the reason instead of «Побудувати пам'ять у Claude»` (Review Focus 4).
  - `leaving step 6 stops the polling` (Review Focus 3) — стан `chat`, перейти на «5.», лічильник запитів `/api/onboarding/state` не росте 7 с.
  - `step 7 on Claude: the rest in Claude` — стан `result` → «Знайти персонажів решти в Claude» шле `rest_extract`.

- [ ] **Step 4: Реалізувати;** Run `welcome*` → PASS.
- [ ] **Step 4a: Вартість опитування.** Заміряти `wizard_state` на дорозі Claude для книги з ~300 сцен (скрипт у `C:\tmp\scratch\`); якщо понад ~300 мс — один `propose_cast` на виклик (передати пропозицію в `_chat_progress`/`current_memory_count`/`memory_build_target`) або інтервал 5 с; результат — у журнал.
- [ ] **Step 4b: SPEC S17, manual.md, traceability;** `check_docs.py` зелений.

- [ ] **Step 5: Коміт** `feat(welcome): дорога Claude — кроки 6–7`.

### Задача 3: SPEC, документація, знімки

**Files:**
- Modify: `docs/verification/manual.md` (`#welcome-claude-live`), `docs/verification/traceability.json`
- Modify: `docs/site/uk/first-run.md`, `docs/site/en/first-run.md` (розділ «Дорога Claude»; абзац «Дорога» — Claude доступна, ChatGPT «скоро»; знімок кроку 1 оновлено)
- Modify: `scripts/capture_screenshots.py` (кроки `claude` і 6 дороги Claude; оновлений крок 1), нові `docs/images/site/{uk,en}/welcome-claude-*-desktop.png`
- Test: `python scripts/check_site.py --rehash first-run`, `check_docs.py`

- [ ] **Step 1:** manual.md `#welcome-claude-live` (живий прогін на справжньому Claude Desktop із книгою-зразком: підключення, «Надіслати», пошук до `done`, перегляд, пам'ять до `done`); traceability S17 посилається на неї; `check_docs.py` → зелений.
- [ ] **Step 1a: Живий прогін** — попросити власника пройти дорогу Claude на зразку (підключення з цієї збірки допише `mcpServers.obscura` у його налаштування Claude Desktop з командою мосту worktree — пояснити це заздалегідь); до виконання PR пише «живий прогін: не виконано».
- [ ] **Step 2:** first-run.md uk/en: як підключити Claude Desktop (запис налаштувань, перезапуск, `.mcpb`), що натискати «Надіслати» в Claude, «Claude працює», «Відкрити Claude ще раз», відмови й дорога OpenRouter, відвертий зміст, крок 7 у Claude, що на безкоштовному плані може не працювати.
- [ ] **Step 3:** знімки (сервер знімків, нейтральна книга), `check_site.py --rehash first-run` → OK.
- [ ] **Step 4: Коміт** `docs(welcome): дорога Claude у першому запуску`.

### Після задач

- [ ] `scripts/verify.py` у фоні; Playwright `welcome.spec.mjs welcome-claude.spec.mjs claude-connect.spec.mjs` — результат в опис PR.
- [ ] Фінальне рев'ю, cross-review, PR на `main`; в описі — що `mcp.md` оновлено в #432; «Фактично» в специфікацію зміни — після злиття.
