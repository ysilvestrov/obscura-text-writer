# Перехід між сценами й вкладками без вікна завантаження — план ядра

> **Для агентів:** обов'язковий підскіл — superpowers:subagent-driven-development (рекомендовано) або superpowers:executing-plans. Кроки — чекбокси (`- [ ]`).

**Мета:** один перехід «сцена + вкладка» зі станом «Завантаження…», правило вкладки при ручному виборі сцени і явні перевірки після «Підтвердити» в п'яти діях.

**Архітектура:** новий модуль `workspace-transition.js` володіє переходом (стан, `token`, завантаження, перевірка свіжості, збій); `show` у `versions.js` і `selectScene` в `editor.js` стають його тонкими обгортками. Чисте правило вкладки й причина «матеріал завантажується» — чисті функції з Node-тестами. Діалоги дій перевіряються браузерними тестами.

**Стек:** ванільні ES-модулі вебінтерфейсу (`src/storygen/web/static`), Node-тести через pytest-обгортки (`tests/web/js/*.mjs` + `tests/web/test_*.py`), Playwright (`tests/web/browser/*.spec.mjs`).

**Спека:** `docs/superpowers/specs/2026-12/2026-12-20-material-load-window-design.md` (затверджено 2026-12-21).

**Межі ядра:** механізм переходу, правило вкладки, недоступність дій, перевірки п'яти дій, розділи специфікації. **Обв'язка** (окремий план після рев'ю ядра): новий `workspace-transition.spec.mjs` з повним набором сценаріїв спеки §6 на desktop і mobile, переписування наявних браузерних тестів (бар'єр `aria-selected` → `aria-busy`, кліки по сцені, що чекали План), вимір зсуву й рядок у відомих обмеженнях, якщо зсув лишиться.

**Нарізка:** одна гілка, один PR після плану обв'язки (спека: M, один PR). Окремого рефакторингу немає: `show` і `selectScene` змінюють поведінку (немає плану перед матеріалом), тож like-for-like PR не вийде. Браузерні тести поза гейтом `detent.json`; наявні браузерні тести, які зламає ядро, лагодить план обв'язки в тому самому PR — до PR їх ламаний стан не доходить.

**Виконання:** субагенти. Задача 1 мала (повний код, один модуль + тест, без рішень) — inline, входить у пакет рев'ю задачі 2. Решта — субагентам.

## Global Constraints

- Порядок вкладок для «найдальшої заповненої»: `plan, brief, draft, prose, memory`. `review` не рахується.
- Нові ключі локалізації (uk/en у `i18n.json`): `workspace.loading` «Завантаження…» / «Loading…»; `workspace.loading_reason` «Матеріал завантажується» / «The material is loading»; `workspace.load_failed` «Матеріал не завантажено» / «The material did not load»; `workspace.load_retry` «Спробувати ще» / «Try again»; `workspace.changed_behind_dialog` «Матеріал змінився, поки діалог був відкритий. Нічого не застосовано.» / «The material changed while the dialog was open. Nothing was applied.».
- Ознака «матеріал у редакторі»: `#workspace-material[aria-busy="false"]` (спека §2 і §6 кажуть `#editor`; на вкладках прози й чернетки `#editor` прихований візуальним редактором, П3 — тому атрибут на `#workspace-material`; поправка тіла спеки в задачі 6, розділ «Для власника» не змінюється).
- URL і `obscura.workspace.v1.{story}` пишуться лише в `loadBuffer` з `origin==='current'` (як зараз); стан завантаження й збою їх не чіпає.
- Повний гейт `detent.json` зелений після кожної задачі. Червоний тест поза зміною — окрема задача, без `skip`/`xfail`/ретраїв.

## Review Focus

1. Обробник, що захопив `{scene, epoch, mode}` до переходу і завершився під час «Завантаження…» (асистоване письмо, `copyedits-workspace`, прийняття, відновлення версії), не перезаписує стан завантаження. Тест — задача 2 (`bufferEpoch` росте на початку переходу).
2. Подвійний клік по тій самій вкладці / сцені не дає двох `loadBuffer` і не лишає `aria-busy="true"`. Тест — задача 2.
3. Сцена, видалена ззовні під час завантаження (404 на `GET /api/versions/{id}`), дає стан збою з «Спробувати ще», а не вічне «Завантаження…». Тест — задача 2 (збій).
4. `story-refreshed` під час завантаження не стартує другого переходу через `show(state.mode,true)` чи `reloadIfClean`. Тест — задача 3.
5. Незбережений буфер: перехід на іншу сцену питає `confirmUnsaved` рівно один раз. Тест — задача 3.

---

## Задача 1: `sceneSwitchMaterial` (inline)

**Файли:** `src/storygen/web/static/workspace-position.js`, `tests/web/js/workspace-position.mjs`.

**Інтерфейси:** produces `sceneSwitchMaterial(source: string|null, scene: {heads: object}) -> 'plan'|'brief'|'draft'|'prose'|'memory'`.

- [ ] Дописати в `tests/web/js/workspace-position.mjs` (імпорт `sceneSwitchMaterial`):

```js
const heads=h=>({heads:h});
assert.equal(sceneSwitchMaterial('draft',heads({draft:'d2',prose:'p2'})),'draft');
assert.equal(sceneSwitchMaterial('draft',heads({prose:'p2',memory:'m2'})),'memory');      // приклад власника
assert.equal(sceneSwitchMaterial('draft',heads({brief:'b2'})),'brief');
assert.equal(sceneSwitchMaterial('memory',heads({})),'plan');                           // лише План
assert.equal(sceneSwitchMaterial('plan',heads({draft:'d2',memory:'m2'})),'plan');       // План заповнений завжди
assert.equal(sceneSwitchMaterial(null,heads({draft:'d2',memory:'m2'})),'plan');         // review/blueprint/history без вкладки
assert.equal(sceneSwitchMaterial('review',heads({prose:'p2'})),'plan');
assert.equal(sceneSwitchMaterial('prose',heads({review:'r2',prose:null,draft:'d2'})),'draft'); // review у heads не рахується
```

- [ ] Запустити `python -m pytest tests/web/test_workspace_position.py -q` — падає (немає експорту).
- [ ] Додати в `workspace-position.js`:

```js
// WORKSPACE-TRANSITION: a manual scene choice keeps the material tab when the new scene has it, else the furthest filled.
const SWITCH_ORDER=['plan','brief','draft','prose','memory'];
export function sceneSwitchMaterial(source,scene){
  const filled=mode=>mode==='plan'||!!scene?.heads?.[mode];
  if(!SWITCH_ORDER.includes(source))return 'plan';
  if(filled(source))return source;
  return [...SWITCH_ORDER].reverse().find(filled);
}
```

- [ ] Тест зелений, повний гейт зелений. Коміт `feat(workspace): правило вкладки при ручному виборі сцени`. Записати базовий коміт для пакета рев'ю задачі 2.

## Задача 2: модуль переходу

**Файли:** створити `src/storygen/web/static/workspace-transition.js`; змінити `src/storygen/web/static/versions.js` (`show`), `src/storygen/web/static/editor.js` (`loadBuffer`, `state`), `src/storygen/web/static/i18n.json`; тест `tests/web/js/workspace_transition.mjs` + `tests/web/test_workspace_transition.py`.

**Інтерфейси:**
- Consumes: `loadBuffer`, `state`, `textEditor` з `editor.js`; `loadBriefMaterial` з `brief-material.js`; `newerScene` з `scene-sync.js`; `api` з `api.js`.
- Produces (у `workspace-transition.js`):
  - `createTransition(deps) -> {open(scene, mode): Promise<boolean>, retry(): Promise<boolean>}` — фабрика з залежностями (`state`, `api`, `loadBuffer`, `textEditor`, `loadBriefMaterial`, `render(state)`) для Node-тестів; модуль експортує й готовий екземпляр `openMaterial(scene, mode)` / `retryMaterial()` поверх справжніх залежностей. `open` повертає `true`, якщо саме цей перехід поклав матеріал у редактор.
  - Поля `state`: `loading: {token:number, sceneId:string, mode:string}|null`, `loadFailed: {sceneId, mode, reason:string}|null`; `bufferOrigin` отримує значення `'loading'` і `'failed'`.
- `loadBuffer` (editor.js): на початку ставить `state.loading=null; state.loadFailed=null` — будь-який інший запис у буфер скасовує незавершений перехід.

- [ ] Node-тест `tests/web/js/workspace_transition.mjs` із підставними `api` (керовані проміси) і `loadBuffer`-шпигуном, що пише в `state` як справжній (`scene`, `mode`, `bufferEpoch++`, `loading=null`, `loadFailed=null`):
  - `open(s2,'prose')` до відповіді: `state.scene.id==='s2'`, `state.mode==='prose'`, `state.bufferOrigin==='loading'`, `state.dirty===false`, `bufferEpoch` на 1 більший, ніж до виклику, `state.loading.mode==='prose'`, `render` викликано з `aria-busy` `true`; після відповіді — рівно один `loadBuffer(s2,'prose','текст','current',ref)`, `state.loading===null`, `render` з `aria-busy` `false`;
  - два `open` поспіль (s2 потім s3), перша відповідь приходить другою: `loadBuffer` викликано один раз, для s3;
  - `open` двічі на ту саму ціль: один `loadBuffer`;
  - `api` відхиляє з `Error('404')`: `loadBuffer` не викликано, `state.loadFailed` = `{sceneId:'s2',mode:'prose',reason:'404'}`, `state.bufferOrigin==='failed'`, `state.loading===null`, `aria-busy` `false`; `retry()` з успішною відповіддю → `loadBuffer` один раз, `state.loadFailed===null`;
  - свіжість: під час очікування `state.view.scenes` отримує для s2 `heads.prose='p3'`, а відповідь — версія `p2` → ще один `GET /api/versions/p3`, `loadBuffer` один раз із `ref.id==='p3'`;
  - `plan` і `review`: без `api`-запиту, `loadBuffer` з `scene.beats` / `''`;
  - `brief`: через `loadBriefMaterial`, сцена з її результату;
  - сторонній `loadBuffer` під час очікування (`state.loading=null`) → відповідь переходу відкидається, `open` повертає `false`.
- [ ] Запустити — падає (немає модуля).
- [ ] Реалізувати `workspace-transition.js`:
  - `open(scene, mode)`: `token=++counter`; `scene=newerScene(view copy, scene)`; ставить стан з тесту (`textEditor.write('')`, `textEditor.readOnly(true)`, підказка `workspace.loading`, `#workspace-material` `aria-busy="true"`, `scene-selected`, якщо змінилась сцена, `editor-state-changed`); завантажує тим самим кодом, що й нинішній `show` (рядки `versions.js` 52–55); після кожного `await` — вихід, якщо `state.loading?.token!==token`; перевірка свіжості — порівняти `ref.id` з `heads[mode]` найновішої копії сцени в `state.view` і повторити завантаження, доки збігається (не більше 3 спроб, далі — збій із причиною `workspace.load_failed`); успіх — `loadBuffer(...)`, `setMaterialLabel`, `#save-state`, `aria-busy="false"`.
  - збій: стан із тесту, редактор показує `error.message` і кнопку `workspace.load_retry` (у `#workspace-material`, прибирається наступним `render`), `#save-text` вимкнене.
- [ ] `versions.js` `show(mode, onlyIfChanged)`: лишає перевірки `saving` і `confirmUnsaved`; `onlyIfChanged` порівнює `heads[mode]` найновішої копії з `textEditor.identity().version_id` і виходить без переходу, якщо збігаються; далі — `openMaterial(state.scene, mode)` і `setMaterialLabel` після успіху. Нинішнє тіло завантаження переїжджає в модуль переходу.
- [ ] Тести зелені, повний гейт зелений, коміт `feat(workspace): перехід сцена+вкладка зі станом завантаження`.

## Задача 3: хто йде через перехід

**Файли:** `src/storygen/web/static/editor.js` (`selectScene`, `loadView`), `src/storygen/web/static/workspace-navigation.js` (`restorePosition`), `src/storygen/web/static/versions.js` (обробник `story-refreshed`), `src/storygen/web/static/scene-sync-workspace.js`, `src/storygen/web/static/scene-sync.js` (`cleanBuffer`), `src/storygen/web/static/memory-table.js`, `src/storygen/web/static/brief-editor.js`, `src/storygen/web/static/workspace-route.js` (видимість обв'язки вкладки); тести `tests/web/js/workspace_navigation.mjs`, `tests/web/browser/workspace-position.spec.mjs`.

**Інтерфейси:**
- Consumes: `openMaterial(scene, mode)` (задача 2), `sceneSwitchMaterial(source, scene)` (задача 1).
- Produces: `selectScene(scene, {material='plan'}={}) -> Promise<boolean>` — один `confirmUnsaved`, потім `openMaterial(scene, material)`; `chooseScene(scene) -> Promise<boolean>` в `editor.js` — ручний вибір: `selectScene(scene,{material:sceneSwitchMaterial(source, scene)})`, де `source` — `state.mode` для матеріалу, матеріал історичної версії (`state.bufferOrigin==='history'`: вид версії `state.scene`-буфера за тим самим відображенням, що в `viewVersion`), інакше `null`.

- [ ] Тести:
  - Node (`workspace_navigation.mjs`): `cleanBuffer` хибне для `bufferOrigin` `'loading'` і `'failed'`;
  - браузер (`workspace-position.spec.mjs`, desktop+mobile): відкриття `?scene=…&material=prose` при утриманому `GET /api/versions/*` → `#mode-tabs [data-mode=prose][aria-selected=true]`, `#workspace-material[aria-busy=true]`, у редакторі жодного разу не з'являвся текст плану (спостерігач `MutationObserver`/`input` на `#editor` записує значення; список значень `['']` до відпускання); клік по сцені з Чернетки → Чернетка; на сцену без чернетки з прозою й пам'яттю → Пам'ять; «→ Наступна сцена» з Пам'яті → План; брудний буфер + клік по сцені → рівно один діалог незбереженого.
- [ ] Запустити — падають.
- [ ] Реалізувати:
  - рядки списку сцен і `#scene-select-mobile` кличуть `chooseScene`; програмні виклики (`book-validation.js`, `brief-link.js`, `editor-import.js`, `link-decision.js`, `memory-merge-panel.js`, `workspace-route.js`) лишаються на `selectScene(scene)` — План, як зараз;
  - `loadView` при першому відкритті: `const pos=resolveWorkspacePosition(...)` → `selectScene(pos.scene,{material:pos.material})`; `restorePosition` і його виклики з `workspace-navigation.js` видалити;
  - `versions.js` на `story-refreshed`: `show(state.mode,true)` не викликається, поки `state.loading`;
  - `memory-table.js`, `brief-editor.js` і обв'язка вкладки, яку малює `workspace-route.js` (`textEditor.visible`, `#workspace-edit-prose`, режим Стиліста), не показують панелі матеріалу поверх порожнього буфера, поки `state.loading` чи `state.loadFailed`; обв'язка, що залежить лише від `state.mode`, малюється одразу.
- [ ] Тести зелені, повний гейт зелений, коміт `feat(workspace): вибір сцени й відкриття сторінки одним переходом`.

## Задача 4: дії недоступні під час завантаження

**Файли:** `src/storygen/web/static/run-readiness.js`, `src/storygen/web/static/runs.js` (`updateControls`, виклики `operationReason`), `src/storygen/web/static/workspace-route.js` (причина основної дії), `src/storygen/web/static/versions.js` (історія), `src/storygen/web/static/evaluation.js` (кнопки); тест `tests/web/js/run_readiness.mjs`.

**Інтерфейси:**
- Produces: `materialLoadReason(state, name?: string) -> string` у `run-readiness.js`; `SCENE_OPERATIONS = new Set(['brief','draft','memory','edit_loop','scene','remaining','audit','rebuild_memory','primary','evaluate'])`. `operationReason(state, operation, name?)` повертає `materialLoadReason(state,name)` першим, якщо він непорожній.

- [ ] Тести в `run_readiness.mjs`:
  - `materialLoadReason({loading:{token:1}}, 'prepare')` → текст `workspace.loading_reason`; з `undefined` → те саме;
  - `materialLoadReason({loadFailed:{reason:'x'}}, 'draft')` → `workspace.load_failed`; `(…,'prepare')`, `(…,'resume')`, `(…,undefined)` → `''`;
  - `materialLoadReason({}, 'draft')` → `''`;
  - `operationReason({loading:{token:1}}, {ready:true}, 'draft')` → `workspace.loading_reason`.
- [ ] Запустити — падають.
- [ ] Реалізувати; у `runs.js` `updateControls` передає `item.operation` третім аргументом, `resumeRun` — `'resume'`, продовження — `'accepted'`; `workspace-route.js` додає `materialLoadReason(state,'primary')` у ланцюжок причини основної дії; історія версій (`updateHistory`) і кнопки оцінювача вимкнені з тією самою причиною; `updateControls` викликається на `editor-state-changed` (перевірити, що вже підписаний).
- [ ] Тести зелені, повний гейт зелений, коміт `feat(workspace): дії недоступні, поки матеріал завантажується`.

## Задача 5: перевірки після «Підтвердити»

**Файли:** `src/storygen/web/static/runs.js` (`resumeRun`, обробник `accepted`, застосування структури), `src/storygen/web/static/evaluation.js`, `src/storygen/web/static/i18n.json`; тест `tests/web/browser/run-cost.spec.mjs`.

**Інтерфейси:** без нових експортів.

- [ ] Браузерні тести в `run-cost.spec.mjs` (desktop+mobile; помічники `stoppedRun`, `acceptedRun`, `watchStarts` звідти):
  - `an external change behind the open resume dialog still starts the run`: П1 зі спеки — діалог «Продовжити», `POST /api/scenes/{id}/prose`, `focus`, редактор показує новий текст, «Підтвердити» → `starts` дорівнює `['/api/runs/cost-run/resume']`;
  - те саме для «Продовжити після прийнятого етапу» → `['/api/runs/accepted-run/continue-after-acceptance']`;
  - `an evaluator preview that changes behind the open dialog is said aloud and starts nothing`: `**/evaluate/readiness*` спершу `cost.total_usd '0.0100'`, після відкриття діалогу — `'0.9000'`; «Підтвердити» → `#notice .notice-message` = `Перегляд змінився, поки діалог був відкритий. Перевірте його ще раз.`, `starts` порожній;
  - `a blueprint proposal edited behind the open dialog is said aloud and applies nothing`: діалог застосування, у редакторі змінено текст пропозиції (через `page.evaluate` над `textEditor`), «Підтвердити» → повідомлення `workspace.changed_behind_dialog`, `POST …/blueprint/apply` не надіслано.
- [ ] Запустити — перші три падають (тиша / немає повідомлення), четвертий падає (немає повідомлення).
- [ ] Реалізувати за таблицею спеки §4:
  - `resumeRun`: прибрати `scene`/`bufferEpoch`/`mode` з перевірки після діалогу; кожен вихід після діалогу — `notice(..., 'warning')`: інший `active.id` чи змінена згода → `run.preview_changed`, непорожній `operationReason(state,pendingReadiness,'resume')` → ця причина;
  - обробник `accepted`: так само;
  - `evaluation.js`: після діалогу `dirty`/`saving` → та сама причина, що до діалогу (`m_185b792f5bf8` / `m_cbac60d6d919`); повторно прочитати `/evaluator` і `/evaluate/readiness` для захопленої сцени, зібрати текст згоди тим самим кодом і порівняти з показаним, розбіжність → `run.preview_changed`; `scene_id` у `POST` — захоплений;
  - застосування структури: нинішні перевірки лишаються, вихід → `notice(msg('workspace.changed_behind_dialog'),'warning')`.
- [ ] Тести зелені (`playwright test -c frontend/playwright.config.mjs run-cost`; порт 8976 спільний з іншими сесіями — за зайнятого порту запускати з окремим конфігом на вільному порту), повний гейт зелений, коміт `fix(runs): згода не скасовується мовчки після зовнішнього оновлення`.

## Задача 6: розділи специфікації

**Файли:** створити `docs/spec-sections/WORKSPACE-TRANSITION.md`; змінити `SPEC.MD` (посилання після R20-POSITION), `docs/spec-sections/R20-POSITION.md`, `docs/spec-sections/UI-APP-DIALOGS.md`, `docs/spec-sections/UI-001.md`, `docs/spec-sections/UI-002.md`, `docs/verification/traceability.json`, тіло спеки дизайну (`#editor` → `#workspace-material` у §2 п. 2 і §6, з приміткою «поправка тіла 2026-12-21, власницький розділ без змін»).

- [ ] Текст — за спекою §5: WORKSPACE-TRANSITION нормативно §2–§3 і сценарії S01–S05; R20-POSITION без `bufferEpoch=1`/`mode=plan`, «перша сцена відкривається одразу на відновленій вкладці одним переходом»; UI-APP-DIALOGS — «перевіряється стан, який дія використовує; скасування після підтвердження завжди названо»; UI-001 — недоступність під час завантаження; UI-002 — «Завантаження…» не є підказкою матеріалу й не змінює `dirty`/CAS.
- [ ] `traceability.json`: S01–S05 → тести задач 1–5 (Node і браузерні, за точними назвами); сценарії без тесту ядра позначити тестами плану обв'язки лише після нього — до того рядок посилається на наявний тест ядра.
- [ ] `python scripts/check_docs.py` — OK; повний гейт зелений; коміт `docs(spec): WORKSPACE-TRANSITION і уточнення R20-POSITION, UI-APP-DIALOGS, UI-001, UI-002`.

## Після ядра

Наскрізне рев'ю ядра (фінальне рев'ю гілки за subagent-driven-development) — знахідки записати; потім план обв'язки `docs/superpowers/plans/2026-12/<дата>-material-load-window-harness.md` від ядра як воно є.
