# Автоповтор на сцену — план обв'язки

**Спека:** `docs/superpowers/specs/2026-12/2026-12-20-stage-auto-retry-design.md` (затверджено 2026-12-20, поправка 1).
**Ядро:** `2026-12-20-stage-auto-retry-core.md` — виконано, перенесено на `main` з межею вартості (BUDGET-001).

**Виконання:** субагент на кожну задачу, рев'ю після кожної, один PR разом із ядром.

## Global Constraints

- Межа вартості з повторами — справжня верхня межа: повтор цілі оцінюється за найдорожчим етапом, який для неї може повторитися, за справжнім тарифом.
- Набір цілей для ціни повтору той самий, що для `auto_retries`: етапи `RETRIED_STAGES`, без циклу редактури, без `place_setting`, у `pending_preview` ще й без `run.auto_retried`.
- Пряме обчислення сум у клієнті заборонене: текст показує рядки сервера.
- Відсутній `auto_retries` у відповіді означає 0.
- Тексти — лише через `i18n.json`, українською й англійською.
- Опитування переносу: 3 с, не більше 40 разів на запуск, лише для `reason_code==='carry_pending'`.
- Тести: точні очікування літералами, без розгалужень, без повторення формули. `skip`, `xfail`, `serial`, ретраї й послаблені твердження заборонені.

## Review Focus

1. `confirmationText`/`planConfirmationText` порівнюються в `resumeRun` до й після діалогу: для однакового перегляду текст однаковий.
2. Тик опитування не скидає `pendingReadiness` і `continuation`, не обриває відкритий діалог згоди й не блимає підказкою.
3. Рядок «Повтор після збою» зникає після `auto_retry`, паузи, скасування й зміни запуску.

## Задача 1: ціна повтору й залишки ядра (сервер)

**Файли:** `generation/audit_cost.py`, `generation/readiness.py`, `generation/worker.py`, `docs/spec-sections/BUDGET-001.md`, `RUN-AUTO-RETRY.md`, traceability обох; тести нижче.

- `audit_cost.plan_bound(repo, calls, retries=())`: `retries` — послідовність груп `list[PlannedCall]`, по групі на ціль. Кожна група додає до `total_usd` один виклик за найбільшою справжньою ціною хмарного кандидата групи; місцеві кандидати — 0. Кандидат без чинного тарифу дає `total_usd: null` з причиною, як звичайний виклик. Порожня група нічого не додає.
- `preview`: для `RETRIED_MODES` групи — етапи `scene_stages(target)` кожної цілі (`prepare` — один кандидат). У циклі редактури етап `edit` кандидатом не є. Спершу перевірити, що `edit` у режимах `scene`/`remaining` з `edit_workflow='loop'` справді має `editor_loop`, а без нього — ні, і рахувати відповідно.
- `pending_preview`: групи з тих самих завдань, що й `auto_retries`.
- Звірка: продовження `rebuild_memory` для цілей без витраченого повтору дає ту саму суму, що `memory_cost` для тих самих сцен; з витраченим — на один виклик пам'яті менше.
- `pending_preview`: ранні повернення теж мають `auto_retries` (0).
- R-1 (`core-rereview.md`): `self.retrying=None`, щойно наданий повтор закінчився `completed`, до збереження наступного курсора; тест, у якому збереження після вдалого повтору кидає виняток, а текст не каже, що повтор не вдався.
- Оновити очікування 21 тесту ціни (`test_run_preview_cost.py`, `test_readiness_resume_cost.py`, `test_continuation_and_evaluation_cost.py`, `test_preview_refreshes_tariff.py`) один раз, літералами, з обчисленням у коментарі; назви тестів на кшталт «is_one_call» виправити, якщо вони стали неправдою.
- Новий тест: сцена з етапами різної ціни — сума містить повтор за найдорожчим етапом, який не є першим і не є останнім; група з місцевих і хмарних кандидатів; кандидат без тарифу.
- Тести `carry_blocked` для `pending_preview`, `rewrite` й `edit_loop`. `test_readiness.py:287`: прибрати випадковий `calls==4`, якщо факт тесту інший.
- BUDGET-001: речення про повтори в межі, сценарій S07 і рядок traceability. RUN-AUTO-RETRY «Межа викликів»: речення про ціну повтору.

## Задача 2: тексти (клієнт і локалізація)

**Файли:** `web/static/run-readiness.js`, `memory-build.js`, `i18n.js`, `i18n.json`, `web/localization.py`; тести `tests/web/js/run_readiness.mjs`, `localization.mjs`, тест `localization.py`.

- `confirmationText`: при `auto_retries>0` перший рядок «Заплановано до {N} модельних викликів, з них до {K} автоматичних повторів після збою.» / «Up to {N} model calls planned, including up to {K} automatic retries after a failure.»; інакше як зараз.
- Те саме «з них до {K} автоматичних повторів після збою» для `planConfirmationText` (запуск і продовження `rebuild_memory` ідуть цією гілкою через `plan_fingerprint`) і для підсумку `memory-build.js` (`memory_build.ui.summary`: «до N викликів»).
- Суфікс «Повтор після паузи теж не вдався.» / «The retry after a pause failed too.» — обидва розбирачі (`localization.py::diagnostic`, `i18n.js::diagnostic`), зокрема з префіксом `HTTP NNN: `; основна частина перекладається окремо.
- Вставка «; повтор після паузи теж не вдався» перекладається для кожного тексту, який має «; автоматичного повтору немає» і може потрапити в `Run.error`, зокрема для загального тексту зупинки (`i18n.json`, поруч із наявним записом).
- Текст уже показаної межі в рядку запуску (`workspace.run_plan`) уже каже «до»; не змінювати.

## Задача 3: картка запуску й чат

**Файли:** `web/static/runs.js`, `web/routes_runs.py`, `mcp/bridge.py`, `i18n.json`; тести `tests/web/js/runs_follow.mjs` (чи новий файл поруч), `tests/web/test_runs.py`, `tests/mcp/test_bridge_runs.py`.

- `GET /api/runs/{id}`: поле `auto_retry_pending` `{scene_id, stage}` — лише коли запуск `running` і остання подія серед `auto_retry_wait`, `auto_retry`, `stage_started`, `state` — `auto_retry_wait`; інакше `null`.
- MCP `get_run` передає `auto_retry_pending`; опис інструмента каже, що `failed` спроба в цей час не є зупинкою. MCP `start_run`: `auto_retries` у перегляді.
- `runs.js`: рядок «Повтор після збою: {етап}, сцена {n}» під час очікування (для `prepare` — без сцени), з події `auto_retry_wait` і з `auto_retry_pending` після перезавантаження сторінки; прибирається після `auto_retry`, `stage_started`, `state` й зміни запуску. Назва етапу — наявні ключі `run_progress.stage_*`.
- `runs.js`: поки `pendingReadiness.reason_code==='carry_pending'`, тихе перечитування готовності через 3 с, не більше 40 на запуск. Тик лишає попередні `pendingReadiness` і `continuation`, доки не прийде відповідь; будь-який інший `loadPending`, новий активний запуск чи інший код скасовує таймер; лічильник скидається за іншого коду чи запуску. Під час `resumeRun` чи «Продовжити після прийнятого етапу» тик не спрацьовує.
- Тести опитування з підставними таймерами: розблокування без `scene-selected`, `carry_blocked` без опитування, зупинка на 40, зміна запуску, тик не скидає готовність.

## Задача 4: браузерні тести, спека, довідка

- Браузер (`run-cost.spec.mjs` чи новий поруч): картка з `carry_pending` → кнопка «Повторити перерваний етап» доступна сама; діалог із K; рядок очікування. Синхронізація — за станом сторінки, не за часом.
- `RUN-AUTO-RETRY.md`: сценарії S08 (згода), S09 (кнопка після переносу), S10 (очікування на картці й у чаті), рядки заявка → доказ, traceability. VALID-MEMORY: речення про картку запуску. MCP-BRIDGE: `auto_retry_pending`, `auto_retries`.
- Сайт uk+en: `troubleshooting.md` (рядок про невдалий етап і повтор; рядок «Модель відмовилася» лишається правдою, бо відмови не повторюються — перевірити), `workspace.md` і `mcp.md`, де описано межу викликів; `sync.json` за правилом сайту.
- `docs/verification/manual.md` — ручна перевірка кнопки, якщо такий перелік ведеться для подібних змін.
