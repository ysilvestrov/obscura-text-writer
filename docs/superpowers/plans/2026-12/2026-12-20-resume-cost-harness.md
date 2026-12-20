# Межа вартості в кожному діалозі запуску — план обв'язки

**Спека:** `docs/superpowers/specs/2026-12/2026-12-20-resume-cost-design.md` (затверджено 2026-12-20, поправка 1).
**Ядро:** `2026-12-20-resume-cost-core.md` — виконано. Сервер уже віддає `cost` у переглядах запуску й повтору.

**Межі:** діалоги (`run-readiness.js`, `timeline-summaries-panel.js`, тексти `i18n.json`), перегляд `start_run` у мості MCP, речення спеки, сайт, браузерні тести. Обчислення ціни на сервері не змінюється.

**Порядок:** сесія кнопки «Повторити перерваний етап» підтвердила, що ціна зливається першою разом із діалогами, а її гілка `runs.js` і `run-readiness.js` не чіпає.

**Виконання:** субагент на задачі 1–2 і окремий на задачу 3; рев'ю після кожного. Один PR разом із ядром.

## Що показало ядро

- `preview` без відомих викликів (рання відмова) ключа `cost` не має. Такий перегляд не `ready`, тож діалогу згоди не буде, але `confirmationText` має витримати відсутній `cost`: рядка ціни немає, а «без оплати» не стверджується.
- Міст MCP збирає `preview` сам (`mcp/bridge.py::start_run`) і ключа `cost` для етапів та `publication_suggest` не передає. Речення §6 спеки «`cost` з'явиться там сам» неточне: потрібна правка моста. Обіцянка власнику не змінюється.
- MCP-BRIDGE і сайт (`mcp.md`) прямо кажуть, що суму етапів наперед не оцінюють. Це стає неправдою.

## Global Constraints

- Сума — рядок сервера `total_usd` без обчислень у JS.
- Порядок рядка ціни: `total_usd` → `reason` (через `diagnostic`) → «без оплати провайдеру». Відсутній `cost` рядка не дає.
- Тексти — лише через `i18n.json`, українською й англійською.
- `auditConfirmationText`, `planConfirmationText` і `factConfirmationText` свого тексту не змінюють.
- У тестах немає розгалужень; очікування точні. Гейт `detent.json` зелений.

## Review Focus

1. Жоден діалог не каже «без оплати» для хмарної моделі без ціни.
2. `resumeRun` порівнює текст згоди до й після діалогу (`consent()!==shown`): рядок ціни має бути однаковим для однакового перегляду.
3. Ключа `m_03d8a244e7c2` не лишається ні в коді, ні в `i18n.json`.

## Задача 1: рядок ціни в діалогах

**Файли:** `src/storygen/web/static/run-readiness.js`, `timeline-summaries-panel.js`, `i18n.json`; тести `tests/web/js/run_readiness.mjs`, `tests/web/js/book_validation.mjs`.

- [ ] Тести в `run_readiness.mjs` (`base={calls:2,roles:{memory:{provider:'openrouter',model:'m'}}}`), точний текст через `assert.equal`:
  - `cost:{per_call_usd:'0.0403',total_usd:'0.0806',reason:null}` → `'Заплановано до 2 модельних викликів.\nmemory: openrouter / m\nВартість: до $0.0806 (верхня межа).\nЗапустити?'`;
  - `cost:{per_call_usd:null,total_usd:null,reason:'Ціна моделі застаріла; оновіть ціни в налаштуваннях'}` → третій рядок `'Суму не пораховано: Ціна моделі застаріла; оновіть ціни в налаштуваннях'`;
  - усі три поля `null` → третій рядок `'Без оплати провайдеру за виклики.'`;
  - без `cost` → рядка ціни немає: `'Заплановано до 2 модельних викликів.\nmemory: openrouter / m\nЗапустити?'`;
  - той самий виклик англійською: `'Cost: up to $0.0806 (upper bound).'` (як інші тести перемикають мову).
  - наявне твердження про «ядром» перед «Вартість»: додати в перегляд `cost` з сумою; зміст перевірки не послаблювати.
- [ ] `book_validation.mjs:68` фіксує стару фразу. Замінити точною перевіркою рядка «Без оплати провайдеру за виклики.» для локальної моделі.
- [ ] Реалізація:

```js
// BUDGET-001-S06: the server's rounded-up bound as is; else its reason; a run with no cloud call costs nothing. A preview
// refused before its calls are known has no `cost`, and then nothing is claimed about the price.
export function costLine(cost){
  if(!cost)return '';
  if(cost.total_usd!=null)return t('audit.cost_total',{p0:cost.total_usd});
  return cost.reason?t('audit.cost_unknown',{p0:diagnostic(cost.reason)}):t('run.cost_free');
}
```

  `confirmationText`: `consent+[t('run.confirm_calls',{p0:operation.calls}),...roles,…попередження, unconfirmed…,costLine(operation.cost),t('run.confirm_start')]` з відкинутими порожніми рядками, з'єднані `\n`. Ключ `m_03d8a244e7c2` видалити з обох мов. Нові ключі:
  - `run.confirm_calls`: «Заплановано до {p0} модельних викликів.» / «Up to {p0} model calls planned.»
  - `run.cost_free`: «Без оплати провайдеру за виклики.» / «No provider charge for these calls.»
  - `run.confirm_start`: «Запустити?» / «Start?»
- [ ] `timeline-summaries-panel.js::start`: текст діалогу — `summaries.confirm`, тоді рядок `costLine(ready.cost)`, тоді питання. Для цього `summaries.confirm` втрачає «Виклик платний і йде в бюджет твору. Продовжити?» (для локальної моделі це неправда) і лишає «Підсумок напише модель Архіваріуса ({p0}), приблизно {p1} токенів входу.»; питання — новий ключ `summaries.confirm_start`: «Продовжити?» / «Continue?».
- [ ] Гейт, коміт.

## Задача 2: `cost` у перегляді `start_run` і спека

**Файли:** `src/storygen/mcp/bridge.py`, `tests/mcp/test_bridge_runs.py`, `docs/spec-sections/BUDGET-001.md`, `docs/spec-sections/MCP-BRIDGE.md`, `docs/verification/traceability/*.json`.

- [ ] Тести: перегляд етапу й `publication_suggest` передає `cost` сервера без змін; перегляд без `cost` (рання відмова) дає `cost: null`. Форма `cost` у `audit` і `rebuild_memory` не змінюється.
- [ ] `bridge.py`: `'cost': ready.get('cost')` у спільному `preview`; повтор у гілці `rebuild_memory` прибрати. Опис інструмента: перегляд етапів і пропозиції картки теж має `cost` — верхню межу (`total_usd`, інакше `cost.reason`; обидва порожні — без оплати провайдеру).
- [ ] MCP-BRIDGE: вимога й «Відомі обмеження» (рядок 24) — `cost` мають усі перегляди; S47 згадує `cost`. Трасування S47 — новий тест.
- [ ] BUDGET-001: речення про діалог і сценарій S06 «Діалог згоди називає межу»: сума, інакше причина, інакше «без оплати провайдеру»; без `cost` рядка немає. Трасування S06 — pytest, що запускає `run_readiness.mjs`, і браузерний тест задачі 3 (додати там, якщо формат трасування приймає лише наявні тести).
- [ ] §6 затвердженої спеки не переписувати: уточнення про міст записано в цьому плані.
- [ ] Гейт, коміт.

## Задача 3: браузерні тести й сайт

**Файли:** `tests/web/browser/run-cost.spec.mjs` (новий), `tests/web/browser/timeline-summaries.spec.mjs`, `docs/site/{uk,en}/{mcp,models}.md`, `docs/site/sync.json`.

- [ ] Браузерні тести (перегляд підмінено через `page.route`, запуск не надсилається):
  - кнопка етапу → діалог містить «Вартість: до $0.0403 (верхня межа).»;
  - «Повторити перерваний етап» для невдалого запуску пам'яті → діалог містить «Вартість: до $0.4030 (верхня межа).» і не містить «оцінки ціни немає»; скасування не шле `resume`;
  - причина замість суми: «Суму не пораховано: …»;
  - підсумок хронології → діалог із сумою й «Продовжити?».
- [ ] Сайт `mcp.md` (uk/en): замінити «Для етапів наперед суму Obscura не оцінює…» на верхню межу в перегляді. `models.md`, «Бюджет викликів»: тариф каталогу діє 24 години, і перегляд запуску сам його оновлює; діалог показує верхню межу, зазвичай значно більшу за фактичну витрату. Оновити `sync.json` скриптом проєкту.
- [ ] Гейт разом із браузерними тестами, коміт.

## Після задач

Фінальне рев'ю всієї гілки, rebase на `origin/main`, гейт, крос-рев'ю, PR. Зливає власник.
