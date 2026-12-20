# Межа вартості в кожному діалозі запуску — план ядра

**Спека:** `docs/superpowers/specs/2026-12/2026-12-20-resume-cost-design.md` (затверджено 2026-12-20, поправка 1 затверджена 2026-12-20).

**Межі ядра:** лише сервер. Ядро — це функція межі, `cost` у `preview` і `pending_preview`, оновлення застарілого тарифу на маршрутах перегляду та речення спеки. Діалоги (`run-readiness.js`, `runs.js`, `timeline-summaries-panel.js`, i18n), опис MCP `start_run` і сайт ідуть окремим планом обв'язки. Його пишемо після рев'ю ядра й після злиття роботи над кнопкою «Повторити перерваний етап» в основній сесії. Ядро цих файлів не торкається.

**Нарізка:** один PR ядра, без окремого рефакторингу. Нинішні `upper_bound` і `memory_cost` лишаються як є (поправка 1), а нова функція лише додається поруч, тож очікування наявних тестів не змінюються.

**Виконання:** субагенти (`superpowers:subagent-driven-development`). Задача 1 мала (повний код у плані, два файли плюс тест, без нового рішення), тож її роблю inline, і вона входить у пакет рев'ю задачі 2. Решту задач — субагентам.

## Global Constraints

- Формула межі одного виклику — лише `tariff.price(max_input_chars·4 + 256, output_tokens)` (поправка 1). Інших формул не вводимо.
- `current_tariff` і будь-який `preview`/`pending_preview` мережі не торкаються. Мережа — лише в `refresh_stale_tariffs`, яку викликають маршрути перегляду (задача 4), поза `BEGIN IMMEDIATE` і поза `coordinator.condition`.
- Режими з власною межею (`audit`, `character_extract`, `memory_entities`, `memory_facts`, `fact_check`, перший перегляд `rebuild_memory`) свого `cost` не змінюють. Продовження `character_extract`, `memory_entities` і `memory_facts` лишає ціну з `checkpoint` (ключове рішення 3).
- Ручний тариф (`kind == 'manual'`) і провайдери `MANUAL_TARIFF_ONLY` сам перегляд не оновлює ніколи.
- Ключ `cost` перегляду має форму `{'per_call_usd', 'total_usd', 'reason'}`, як в `audit_cost.empty()`.
- Повний гейт `detent.json` зелений після кожної задачі. Червоні тести поза зміною — окрема задача, без `skip`/`xfail`.

## Review Focus

1. Межа рахує ті самі виклики, що й `calls`. Розбіжність між `cost` і `calls` (пропущені сцени конспекту, `place_setting`, редакторський цикл, оцінювач) — головний ризик.
2. Роль виклику: варіант Белетриста для сцен 0–1 (`settings_for`) і редактор сцени в режимі конспекту (`editor_settings_for`) мають власні ліміти й моделі.
3. Повтор із курсором посередині рахує лише задачі від курсора.
4. Оновлення тарифу: жодної мережі під замком, тайм-аут, негативний кеш, ручний тариф недоторканий, `plan_fingerprint` побудови пам'яті стабільний після оновлення з тими самими цінами.

## Задача 1: `plan_bound` (inline)

**Файли:** `src/storygen/generation/audit_cost.py`, `tests/generation/test_audit_cost.py`.

- [ ] Тести в `tests/generation/test_audit_cost.py` (наявні не змінюються; `cloud()` і `tariff()` звідти; тариф $1/M вхід, $2/M вихід):
  - `test_plan_bound_sums_each_call_at_its_role_limits`: `plan_bound(repo, [role_calls(cloud(), 3), role_calls(cloud(max_output_tokens=2000), 1)])` → `{'per_call_usd': '0.0083', 'total_usd': '0.0271', 'reason': None}`. Розрахунок у коментарі тесту: (4256·$1 + 1000·$2)/10⁶ = $0.006256 × 3 = $0.018768; (4256 + 2000·2)/10⁶ = $0.008256; разом $0.027024, `usd` округлює вгору до '0.0271'; найдорожчий виклик $0.008256 → '0.0083'.
  - `test_plan_bound_output_override_prices_place_setting_output`: `role_calls(cloud(), 1, output_tokens=500)` → total '0.0053' ((4256 + 1000)/10⁶ = 0.005256).
  - `test_plan_bound_local_calls_cost_nothing_and_give_no_reason`: лише локальна роль (`ProviderSettings(provider='local', model='m')`) → `{'per_call_usd': None, 'total_usd': None, 'reason': None}`.
  - `test_plan_bound_mixed_local_and_cloud_sums_only_cloud`: 2 локальні + 1 хмарний → total '0.0063'.
  - `test_plan_bound_unknown_cloud_price_names_the_reason`: хмарна роль без тарифу → total `None`, reason `NO_PRICE`; із застарілим тарифом (зсув `utcnow` на 2 доби, як у наявному тесті) → `STALE_PRICE`.
  - `test_plan_bound_no_calls_is_zero`: `plan_bound(repo, [])` і `[role_calls(cloud(), 0)]` → total '0.0000', reason `None`.
  - `test_evaluator_calls_use_the_provider_endpoint`: `evaluator_calls(EvaluatorConfig(provider='openrouter', model='cloud-model', max_input_chars=1000, max_output_tokens=1000), 2)` → total '0.0126'; `provider='codex_cli'` → total `None`, reason `None`.
- [ ] Запустити — падають з `ImportError`.
- [ ] Додати в `audit_cost.py`:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class PlannedCall:
    """One kind of model call a run may make: the endpoint priced, the input limit and the output cap of the request."""
    provider: str
    model: str
    base_url: str | None
    max_input_chars: int
    output_tokens: int
    count: int


def role_calls(settings, count: int, output_tokens: int | None = None) -> PlannedCall:
    """`count` calls of a role (`RoleSettings`, `RoleVariant`, `ClassificationSettings`); `output_tokens` replaces the
    role's own output cap for a stage that sends another one (`place_setting`)."""
    provider = settings.provider
    return PlannedCall(provider.provider, provider.model, provider.base_url, settings.max_input_chars,
                       settings.max_output_tokens if output_tokens is None else output_tokens, count)


def evaluator_calls(config, count: int) -> PlannedCall:
    from ..providers.cloud import ENDPOINTS
    return PlannedCall(config.provider, config.model or '', config.base_url or ENDPOINTS.get(config.provider),
                       config.max_input_chars, config.max_output_tokens, count)


def _stored_tariff(repo, provider: str, model: str, base_url: str | None):
    from ..billing.models import Tariff
    try:
        raw = repo.billing('tariff_get', provider=provider, model=model, base_url=base_url)
        if not raw:
            return None, NO_PRICE
        tariff = Tariff.model_validate(raw)
        return (tariff, None) if tariff.current() else (None, STALE_PRICE)
    except Exception:  # a broken stored row is an unknown price, not a refused preview
        return None, NO_PRICE


def plan_bound(repo, calls: list[PlannedCall]) -> dict:
    """SPEC BUDGET-001 (design 2026-12-20 resume-cost, amendment 1): the upper bound of the calls a run plans, each priced
    at `tariff.price(max_input_chars·4 + 256, output_tokens)` of its own endpoint. Local calls cost nothing; with no cloud
    call there is no USD and no reason; one cloud call without a current price leaves the total None with its reason."""
    result = empty()
    calls = [call for call in calls if call.count > 0]
    if not calls:
        result['total_usd'] = usd(0)
        return result
    cloud = [call for call in calls if call.provider in CLOUD]
    if not cloud:
        return result
    total, highest = 0, 0
    for call in cloud:
        tariff, reason = _stored_tariff(repo, call.provider, call.model, call.base_url)
        if tariff is None:
            result['reason'] = reason
            return result
        try:
            price = tariff.price(call.max_input_chars * CHARS_TO_TOKENS + INPUT_OVERHEAD, call.output_tokens)
        except Exception:
            result['reason'] = NO_PRICE
            return result
        total += price * call.count
        highest = max(highest, price)
    result.update(per_call_usd=usd(highest), total_usd=usd(total))
    return result
```

  `current_tariff` переписати через `_stored_tariff(repo, provider.provider, provider.model, provider.base_url)` з тим самим результатом. Наявні тести `test_audit_cost.py` проходять без змін.
- [ ] Запустити тести файлу, потім повний гейт. Закомітити `feat(cost): межа запланованих викликів plan_bound`. Записати базовий коміт до задачі для пакета рев'ю задачі 2.

## Задача 2: `cost` у першому перегляді запусків без власної ціни

**Файли:** `src/storygen/generation/readiness.py`, `src/storygen/generation/editor_loop.py`, `src/storygen/generation/assisted_writing.py`, `src/storygen/generation/publication_metadata.py`, `src/storygen/generation/timeline_summary.py`, `src/storygen/generation/edit_classification.py`, тести в `tests/generation/`.

- [ ] `readiness.preview` для `stage`, `scene`, `remaining`, `prepare` (а для `rebuild_memory` нічого не змінювати) після того, як пораховано `calls`, будує список `PlannedCall` з тих самих задач:
  - кожна ціль × `scene_stages(target)`: роль `settings_for(settings[STAGE_ROLES[stage]], role, rated_story, scene)`. Для `edit` — `editor_settings_for(scene, settings['editor'])`, як `reads_cards`;
  - `place_setting`: `role_calls(settings['memory'], setting_calls, output_tokens=PLACE_SETTING_OUTPUT_TOKENS)`;
  - редакторський цикл (`edit_workflow == 'loop'`): ще `(edit_pass_limit − 1) × len(targets)` викликів редактора;
  - оцінювач: `evaluator_calls(evaluation.config, len(evaluated))`, коли `result['evaluator']` поставлено.
  Сума кількостей у списку дорівнює `result['calls']` — це пише в коді `assert`, а тест перевіряє явно. `result['cost'] = plan_bound(repo, calls)` ставиться перед перевіркою бюджету, як у `rebuild_memory`, щоб відмова за бюджетом теж показувала ціну.
- [ ] `editor_loop.readiness`, `assisted_writing.readiness`, `publication_metadata.readiness`, `timeline_summary.readiness`, `edit_classification.readiness`: `cost = plan_bound(repo, [role_calls(<роль виклику>, result['calls'])])` для готового й неготового результату, де роль відома.
- [ ] Тести з точними сумами (тариф $1/M + $2/M, ліміти ролей 1000/1000, тож один виклик = $0.006256):
  - `stage` `memory` → `cost == {'per_call_usd': '0.0063', 'total_usd': '0.0063', 'reason': None}`;
  - `scene` з усіма чотирма етапами й сценою з місцем → 5 викликів; ролі з різними `max_output_tokens` дають суму, пораховану вручну в коментарі тесту;
  - `scene` зі сценою тексту автора (бриф і чернетку пропущено) → лише `edit` і `memory`;
  - `scene` з `edit_workflow='loop'`, `edit_pass_limit=3` → три виклики редактора;
  - Белетрист із варіантом для сцени з рейтингом 0 → ціна варіанта, а не основної моделі;
  - локальні ролі → `total_usd None`, `reason None`; без тарифу → `NO_PRICE`;
  - `timeline_summary`, `publication_suggest` — по одній точній сумі.

## Задача 3: `cost` у перегляді повтору й продовження

**Файли:** `src/storygen/generation/readiness.py`, `tests/generation/test_readiness_resume_cost.py` (новий).

- [ ] Загальний хвіст `pending_preview` (за `run.tasks[run.cursor:]`) додає `cost` з тих самих `tasks`, що рахують `calls`:
  - задача `brief`/`draft`/`edit`/`memory`/`prepare` → роль як у задачі 2 (зокрема `settings_for` для сцени задачі);
  - `place_setting` → роль пам'яті з `PLACE_SETTING_OUTPUT_TOKENS`, лише для сцен, які `setting_scene_ids` ще вважає такими, що потребують виклику (як `calls`);
  - `editor_loop` → `max(0, edit_pass_limit − len(model_attempts))` для першої задачі, `edit_pass_limit` для решти;
  - `evaluate` → `evaluator_calls`.
  Відмова з `ValueError` лишає `cost` відсутнім, як і зараз.
- [ ] Гілки `rewrite`, `publication_suggest`, `timeline_summary`, `edit_loop`, `classify` у `pending_preview` уже кличуть `readiness` режиму, тож `cost` дає задача 2. Тест на одну з них.
- [ ] Тести:
  - повтор невдалого `rebuild_memory` на 3 сцени з курсором на другій задачі → `cost.total_usd` — рівно межа двох викликів пам'яті (і `place_setting`, якщо в сцени є місце);
  - продовження `scene` з курсором на `edit` → `edit` + `memory`;
  - `character_extract` з `checkpoint['per_call_usd']` після подорожчання тарифу → давня ціна (`checkpoint`), як і досі;
  - запуск, у якого всі задачі виконано → відмова «Усі етапи запуску завершено» без `cost`.
- [ ] Проба на 8760 після злиття до гілки (не в тестах): `GET /api/runs/a07d95be…/readiness` має `cost` із сумою.

## Задача 4: оновлення застарілого тарифу на маршрутах перегляду

**Файли:** `src/storygen/billing/stale_refresh.py` (новий), `src/storygen/web/app.py` (стан застосунку), маршрути: `routes_runs.py` (`/readiness`, `/audit/preview`, `/api/runs/{id}/readiness`), `routes_characters.py` (`/character-extract/preview`), `routes_fact_check.py`, `routes_locations.py` (`/place-setting/preview`), `routes_memory_entities.py`, `routes_memory_facts.py`, `routes_publication.py` (`/suggestions/readiness`), `routes_timeline_summaries.py` (`/readiness`); тести `tests/billing/test_stale_refresh.py`, `tests/web/test_preview_refreshes_tariff.py`.

- [ ] `stale_refresh.refresh_stale_tariffs(repo, story_id, *, client_factory=build_openai_client, now=time.monotonic, cache)`:
  - бере ролі твору (`get_role_settings`), варіант Белетриста, ефективного Ревізора (`resolve_auditor`) і оцінювача (`runtime_evaluation_settings`, якщо ввімкнено);
  - для кожної унікальної трійки (provider, model, base_url) хмарного провайдера не з `MANUAL_TARIFF_ONLY`, де збереженого тарифу немає або він застарів, і збережений тариф не `manual`, викликає `pricing.refresh` з клієнтом, побудованим з копії `ProviderSettings` з `timeout=10`;
  - будь-який виняток (немає ключа, мережа, модель зникла з каталогу) записує трійку в негативний кеш на 600 с і нічого не змінює. Трійку з кешу не пробує до спливу;
  - `cache` — словник на `app.state` (`app.state.tariff_refresh_misses`), лише в пам'яті;
  - ніколи не викликається під `coordinator.condition` чи всередині транзакції: маршрут кличе її до виклику `coordinator.readiness` / `run_readiness` / `preview`.
- [ ] Кожен маршрут зі списку кличе `refresh_stale_tariffs(request.app.state.repo, story_id, cache=request.app.state.tariff_refresh_misses, client_factory=request.app.state.catalog_client_factory)`, де фабрика за замовчуванням — `build_openai_client` (тести її підміняють). `/api/runs/{id}/readiness` бере `story_id` із запуску.
- [ ] Докстринг `audit_cost`: замість «A read-only preview never fetches a catalog» — «Pricing here never fetches a catalog; the preview routes refresh a stale official tariff first (`billing/stale_refresh.py`)».
- [ ] Тести (`tests/billing/test_stale_refresh.py`, підроблений клієнт з `models.list()`, що повертає рядок OpenRouter з `pricing`):
  - застарілий офіційний тариф → новий з цінами каталогу й `expires_at` = зараз + 24 год; клієнт викликано один раз;
  - чинний тариф → клієнта не викликано;
  - ручний застарілий тариф → не змінено, клієнта не викликано;
  - `anthropic` → не викликано;
  - клієнт кидає виняток → тариф той самий, друга спроба в межах 600 с клієнта не кличе, після 600 с (підмінений `now`) — кличе;
  - тайм-аут клієнта — 10 с (перевірити `timeout` переданих фабриці налаштувань);
  - дві ролі з однією моделлю → один виклик каталогу.
- [ ] `tests/web/test_preview_refreshes_tariff.py`: `GET /api/stories/{id}/readiness?operation=memory` із застарілим тарифом і підробленою фабрикою → `cost.total_usd` — точна сума; без фабрики (кидає) → `cost.reason == STALE_PRICE`. Ще: `plan_fingerprint` `rebuild_memory` до й після оновлення з тими самими цінами однаковий.

## Задача 5: спека

**Файли:** `docs/spec-sections/BUDGET-001.md`, `docs/spec-sections/VALID-RUN.md` (речення «перегляд не читає каталог», якщо є), `docs/spec-sections/MANUSCRIPT-IMPORT.md` (повтор побудови), `docs/verification/traceability.json`.

- [ ] BUDGET-001: речення про `cost` кожного перегляду запуску з моделлю (формула поправки 1, місцеві виклики без USD, причина для невідомого тарифу), про повтор і продовження від курсора з винятком трьох режимів і про оновлення застарілого офіційного тарифу маршрутами перегляду (10 с, негативний кеш 600 с, ручний тариф недоторканий).
- [ ] Сценарії `BUDGET-001-S…`: (1) перегляд етапу й пакета має межу; (2) повтор рахує решту від курсора; (3) застарілий тариф оновлюється на перегляді, без мережі — причина. Рядки traceability на тести задач 1–4.
- [ ] `python scripts/check_docs.py` зелений.

## Після ядра

Рев'ю всієї гілки ядра (кінцеве рев'ю `subagent-driven-development`), потім план обв'язки: діалоги, i18n, MCP-опис, сайт, браузерні тести. Пишемо від ядра, як воно є, і від знахідок рев'ю.
