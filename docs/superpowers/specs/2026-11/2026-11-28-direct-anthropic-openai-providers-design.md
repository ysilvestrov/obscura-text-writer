# Прямі провайдери Anthropic та OpenAI (R-53, #357)

Дата: 2026-11-28
Статус: затверджено 2026-11-28
Spec-review: codex/gpt-6.1-sol @ 87b60ff (author: claude) — 5 findings: 5 fixed, 0 rejected

## Для власника

**Мета.** Автор із власним ключем Anthropic або OpenAI вибирає в налаштуваннях ролі чи спільного підключення провайдера «Anthropic» або «OpenAI», вставляє ключ і викликає модель напряму, без OpenRouter: без націнки посередника, з каталогом моделей самого провайдера. Стенд доказу узгодженості серії (PR #355) іде на Claude тим самим продуктовим шляхом.

**Що зміниться для тебе.**
- У списку провайдерів з'являться «Anthropic» і «OpenAI». Ключ зберігається так само, як ключі OpenRouter і Venice: у сховищі ключів Windows або змінною середовища `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`. Змінна середовища має перевагу.
- **Тариф кожної моделі доведеться задати вручну один раз**: у налаштуваннях твору, розділ «Бюджет» → «Тариф моделі». Каталоги Anthropic і OpenAI цін не віддають, тож без ручного тарифу (ставки за 1M токенів, джерело, строк) виклик блокується, як зараз для OpenRouter, коли каталог недоступний. Кнопка «Оновити з каталогу» для цих провайдерів неактивна. Ліміт бюджету твору теж обов'язковий.
- **Поле «Температура» для цих двох провайдерів не діє**: у запит її не надсилаємо. Форма показує це підказкою. Глибину міркувань задаєш полем «Effort» (лише для моделей, які його підтримують), або воно лишається типовим для моделі.
- **Claude Sonnet 5.5 і Opus 5.5 міркують завжди, і міркування витрачає той самий ліміт відповіді ролі.** Із типовими 2048 токенами відповіді модель може вичерпати ліміт і не повернути тексту. Тоді спроба завершується чинним повідомленням «вичерпано вихідний ліміт… на reasoning», і застосунок нічого не повторює. Для Claude збільш ліміт відповіді або постав Effort `low`/`medium`. Форма ролі показує цю підказку, коли вибрано `anthropic`.
- Згода на модель для дорослого змісту діє, як для OpenRouter: позначки Uncensored ці каталоги не мають, тож для сцен із рейтингом вище 0 потрібна твоя явна згода для пари «роль + модель».
- Відмова Claude (`stop_reason: refusal`) завершує спробу помилкою «Відповідь відхилено моделлю» і ставить позначку блокування (MODEL-004). На іншу модель Claude автоматично не перемикається.
- Оцінювач і калібрування цих провайдерів не отримують: оцінювач вимагає `uncensored=true`, а ці каталоги такої позначки не мають.
- Незворотне:
  - у пакет додається нова залежність `anthropic` (разом із `httpx2`, `jiter`, `docstring-parser` та іншими), її треба тримати в lock і в збірці Store;
  - щойно ти збережеш роль чи підключення з провайдером `anthropic` або `openai`, попередня версія застосунку цих налаштувань уже не прочитає. Відкат версії тоді вимагає спершу повернути такі ролі на інший провайдер.
- Стенд доказу узгодженості, як і продукт, проходить бюджетний захист: виклик без ліміту бюджету й тарифу не надсилається.

**На чому стоїть рішення.**
- Провайдери `anthropic` і `openai` з прямими ключами; MCP-етапи й режим «chat» не змінюються; інші прямі провайдери (Google тощо) поза обсягом. `[вимога власника]` (#357)
- Claude викликаємо через офіційну бібліотеку `anthropic`, а не через сумісний з OpenAI вхід Anthropic. Сайт uk/en входить у цю зміну. `[вимога власника]` (28.11.2026)
- Без прихованого перемикання моделі й без автоповтору SDK (MODEL-002). `[вимога власника]` (SPEC MODEL-002)
- SDK `anthropic` 2.14.0 надсилає `anthropic-version: 2026-10-21`. `[проба]` (П2)
- На цій версії API `temperature`/`top_p`/`top_k` дають HTTP 400 на кожній моделі Claude, навіть із типовим значенням. Моделі Claude від 4.7 і так приймають лише типові значення. `[проба]` (П5: посібник міграції версії API, розділ «Sampling parameters are removed»; живим викликом не підтверджено, див. П1)
- SDK 2.x приймає лише клієнт `httpx2` (`Requires-Dist: httpx2<3,>=2.0.0`; у lock уже є `httpx2==2.14.0`), а `httpx.Client` відкидає з `TypeError`. `[проба]` (П2)
- Потік SDK віддає usage так: `input_tokens`, `cache_creation_input_tokens` і `cache_read_input_tokens` у `message_start`, `output_tokens` у `message_delta`, а `output_tokens_details.thinking_tokens` показує, скільки з них пішло на міркування. `stop_reason: refusal` приходить із `stop_details.category`. `[проба]` (П2, типи `Usage`/`MessageDeltaUsage`)
- Каталог Anthropic (`GET /v1/models`) дає `max_input_tokens`, `max_tokens`, `capabilities.structured_outputs`, `capabilities.effort.*`, `lifecycle` і `retires_at`, але не ціну. `[проба]` (П3, тип `ModelInfo` у SDK)
- Каталог OpenAI (`GET /v1/models`) не дає ні цін, ні лімітів, ні можливостей: тип `openai.types.Model` у встановленому `openai` 2.54.0 має лише `id`, `created`, `object`, `owned_by`. `[проба]` (П6)
- JSON Schema Anthropic не підтримує `minLength`/`maxLength`, `minimum`/`maximum` і складні обмеження масивів. Наші схеми їх використовують (`edit`, `audit`, `extract`, `classify`, `prepare`, `publication_suggest`, пам'ять v4). Публічна `anthropic.transform_schema` прибирає такі обмеження з усіх восьми схем етапів, переносить їх у `description` і не падає; рекурсивних схем немає. `[проба]` (П4; обмежену схему пам'яті v4 з даними сцени офлайн не зібрано, її перевіряє тест плану)
- Усі структуровані відповіді застосунок і так перевіряє локально (pydantic, `check_v4`, MODEL-JSON), тож послаблена схема на боці провайдера не пропускає неправильних даних. `[виведення]`
- У довіднику OpenAI Chat Completions `max_tokens` позначено як застаріле на користь `max_completion_tokens` і несумісне з o-series. `max_completion_tokens` охоплює й видимий вихід, і reasoning-токени. Повну usage в потоці дає лише `stream_options.include_usage`. `reasoning_effort` приймає `none|minimal|low|medium|high|xhigh|max`, але не кожна модель підтримує кожне значення. `[проба]` (П8)
- Пропущена `temperature` завжди дає типову вибірку і помилки не викликає. Чи відхиляють reasoning-моделі OpenAI нетипову температуру, довідник прямо не каже: це в посібнику з reasoning, який не перевірявся. `[виведення]`
- Ключ `ANTHROPIC_API_KEY` у `.env` основної теки API відхиляє (HTTP 401 `invalid x-api-key`). Застосунок завантажує `.env` у середовище, а середовище має перевагу над сховищем ключів. `[проба]` (П1)

**Ключові рішення.**
1. **Окремий шлюз Anthropic на офіційному SDK.** `AnthropicGenerationGateway` переводить наш запит (`generation_request`) у виклик `messages.stream(...)` і повертає ті самі `GenerationEvent`, що й шлюз OpenAI. Провайдер `openai` іде чинним шлюзом OpenAI SDK з власним endpoint. Розглянуто стандартне: сумісний з OpenAI endpoint Anthropic через чинний клієнт — відкинуто, бо власник вибрав SDK, а сумісний вхід не дає `stop_details` відмови, явного кешування й Batch API.
2. **Температуру для `anthropic` і `openai` не надсилаємо; натомість є поля `anthropic_effort` / `openai_reasoning_effort`** (порожнє значення нічого не надсилає). Відкинуто: надсилати температуру ролі. Для Claude це 400 на чинній версії API. Для OpenAI пропуск температури ніколи не дає помилки, а надсилання нетипового значення reasoning-моделі ризиковане. Відкинуто й визначення «чи приймає модель температуру» з каталогу: OpenAI цього не повідомляє.
3. **Тарифи — лише ручні знімки** (чинний механізм `kind='manual'` з джерелом і строком). Бюджетний захист такий самий, як для OpenRouter і Venice. Відкинуто: вбудована таблиця цін у коді. Вона застаріває без сигналу й порушує правило «невідоме не вигадуємо» (BUDGET-001, MODEL-METADATA).
4. **Кешування промптів і Batch API в продукт зараз не входять.** Продукт не надсилає `cache_control`, тож лічильники кешу Anthropic лишаються нулями. Автоматичне кешування OpenAI, якщо воно спрацює, рахуємо за повною ставкою входу, тобто з запасом. Відкинуто автоматичний `cache_control`: запис у кеш коштує 1,25× входу, тож потрібні окремі ставки в `Tariff`, у резерві й у звірці, а виграш на наших промптах не виміряно (стабільність префікса системного промпту + контексту сцени невідома). Batch API відкинуто: відповідь приходить через хвилини чи години, що несумісно з потоковою чергою, скасуванням і живим текстом. Стенд може виміряти кешування чи Batch окремо й прийти з даними.
5. **Відмова Claude — звичайна відмова MODEL-004, без серверних `fallbacks`.** Будь-яка категорія `stop_details` (`cyber`, `bio`, `frontier_llm`, `reasoning_extraction`, `general_harms`, `null`) ставить позначку `refusal_unknown` за рейтингом запиту, як чинна `terminal.refusal`. Категорію записуємо в спробу для діагностики. Відкинуто: опція API `fallbacks: "default"`, бо вона тихо перемикає модель і прямо суперечить MODEL-002. Відкинуто й позначку лише для «змістових» категорій: категорія не каже, чи повторний запит із тим самим рейтингом пройде, а позначку автор знімає одним кліком.

**Що стане гірше.**
- Нова пряма залежність `anthropic` і транзитивні `httpx2`, `jiter`, `docstring-parser`, `opentelemetry-api`, `truststore`. Більший пакет Store, ще одна бібліотека для оновлень і ліцензійних приміток.
- Два HTTP-стеки поруч (`httpx` для OpenAI SDK, `httpx2` для Anthropic SDK). Тести шлюзу Anthropic підставляють `httpx2.MockTransport`.
- Для Claude обмеження довжин і кількостей у JSON Schema стають підказкою в описі, а не жорстким правилом декодера. Модель може частіше порушувати межі, і такі відповіді відхиляються локальною перевіркою без автоповтору.
- Автор сам вносить і оновлює тарифи; прострочений ручний тариф блокує виклики. Тариф плаский: для моделей зі ставкою, що залежить від довжини промпту (Claude Haiku 5.5 дорожчий понад 100K токенів), розрахунок великих запитів занижений. Резерв перед викликом теж рахується за пласкою ставкою.
- Міркування Claude витрачає ліміт відповіді: на типових лімітах ролей частина спроб може завершитися без тексту, доки автор не підніме ліміт чи не знизить Effort.
- OpenAI: каталог без лімітів і без підтримки JSON Schema (`supports_schema = null`). Перевірки MODEL-005 і MODEL-METADATA-S02 для `openai` нічого не блокують, і сумісність моделі з режимом відповіді лишається на авторові. Без температури втрачається керування нею й для не-reasoning моделей на кшталт GPT-4.1.
- Живу пробу Anthropic до коду не виконано (ключ недійсний), а OpenAI не пробувався зовсім. Поведінку API підтверджують документація й офлайн-проба SDK. Живий димовий виклик обох провайдерів — окрема задача плану перед злиттям.

**Оцінка.**
- Власник: M.
- Автор: M. Розподіл роботи: шлюз Anthropic і переклад запиту ~35%; спільний набір хмарних провайдерів (~15 місць зі списком `{'venice','openrouter'}`) і запит `openai` ~15%; каталог, ліміти, виведення моделей і ручні тарифи ~15%; UI налаштувань, ключі й i18n uk/en ~15%; SPEC.MD, traceability, сайт uk/en ~15%; залежність, lock, перевірка збірки Store ~5%.
- Дешевший варіант: лише `anthropic`, без `openai`. Економить ~15% і втрачає прямий OpenAI, але на стенді OpenAI не потрібен.

**Питання до власника.**
1. Ключ Anthropic у `C:\Projects\text-generator\.env` API відхиляє (401). Онови його до стенду, бо змінна з `.env` переважає ключ зі сховища. Чи можу я тоді зробити живий димовий виклик (менше $0,05) перед злиттям?
2. Для живого димового виклику OpenAI в `.env` є `OPENAI_API_KEY`. Чи можна витратити на нього до $0,05, чи лишаємо OpenAI перевіреним лише тестами з підставленими відповідями?

## Технічний опис

### Межі зміни

| Компонент | Зміна |
|---|---|
| `providers/models.py` | `ProviderSettings.provider: Literal['local','openrouter','venice','anthropic','openai']`; endpoint `anthropic` → `https://api.anthropic.com`, `openai` → `https://api.openai.com/v1`; типові `key_env` → `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`; нові поля `anthropic_effort: Literal['low','medium','high','xhigh','max'] \| None` і `openai_reasoning_effort: Literal['none','minimal','low','medium','high','xhigh'] \| None`. Обидва поля відкидаються з дампу, коли `None` (як `openrouter_reasoning_effort`, OPENROUTER-REASONING-S03), і валідуються лише для свого провайдера. Таблицю endpoint і ключів виносимо в одну константу модуля. |
| `providers/cloud.py` (новий, малий) | `CLOUD_PROVIDERS = frozenset({'venice','openrouter','anthropic','openai'})` і `ENDPOINTS`. Усі чинні перевірки `in {'venice','openrouter'}` у `generation/*`, `storage/billing_checks.py`, `providers/accounting.py`, `evaluation/cli.py`, `generation/worker.py` переходять на цю константу. Окремий рефакторинг-коміт без зміни поведінки йде перед додаванням провайдерів. |
| `billing/models.py`, `billing/pricing.py`, `web/routes_budget.py` | `Tariff.provider` і перевірка endpoint беруть `ENDPOINTS` з `cloud.py`. Для `anthropic`/`openai` `refresh` не звертається до каталогу й одразу дає чинну помилку «задайте ручний тариф…». Маршрут ручного тарифу приймає нові провайдери. |
| `providers/anthropic_gateway.py` (новий) | `build_anthropic_client(settings, http_client: httpx2.Client \| None)` (`max_retries=0`, timeout із налаштувань); `messages_arguments(body, settings) -> dict`; `anthropic_usage(usage) -> dict`; `AnthropicGenerationGateway` з тим самим протоколом `GenerationGateway`. |
| `providers/streaming.py` | `build_generation_gateway` вибирає шлюз за `settings.provider`. Це єдина точка: усі продуктові виклики моделі йдуть через `gateway_factory` = `build_generation_gateway` (`worker.py`, `pipeline.py`, `editor_loop.py`, `audit_run.py`, `extract_run.py`). Інші шляхи до провайдера: discovery (`providers/discovery.py`), оновлення тарифу з каталогу (`routes_budget.py`) і оцінювач (`evaluation/gateway.py`, поза обсягом). Шлюз Anthropic має `bind_accounting`, `accounting` і `retirement`, як шлюз OpenAI: їх читають `stages.py`, `run_warnings.py`, `extract_run._Announced`. |
| `providers/requests.py` | `generation_request` для `openai` пише `max_completion_tokens` замість `max_tokens`, не пише `temperature`, за `openai_reasoning_effort` додає верхньорівневе `reasoning_effort` і завжди пише `stream_options: {include_usage: true}`, незалежно від `ProviderSettings.include_usage`. Без цього завершений потоковий виклик не має usage, і резерв лишається unresolved (`billing_store.py:152`). Для `anthropic` тіло лишається OpenAI-подібним (воно є ідентичністю для бюджету, `measure` і `api_request` у контексті), а переклад робить `messages_arguments`. Температуру для `anthropic` не пишемо вже на рівні `generation_request`, щоб збережений `api_request` відповідав надісланому. |
| `providers/catalog.py`, `discovery.py`, `retirement.py`, `schema_support.py` | Discovery для `anthropic` іде через `client.models.list()` SDK: `context_tokens=max_input_tokens`, `max_output_tokens=max_tokens`, `supports_schema=capabilities.structured_outputs.supported`, `reasoning.efforts` з `capabilities.effort`, `retirement` з `retires_at`. Моделі з `lifecycle='retired'` не показуємо. Для `openai`: усі моделі каталогу, ліміти й схема `None`. `catalog_check` працює для `anthropic` (ліміти, схема, виведення) і пропускає `openai` (нічого не відомо). |
| `mcp/bridge.py` | `DEFAULT_KEYS` додає `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`. |
| `web/static/settings-connection.js`, `settings.js`, `provider-key.js`, `model-picker.js`, `i18n.json` | Варіанти провайдера, блок ключа (SECURITY-002-S06/S07), поле Effort для кожного провайдера, підказка «температура не діє», неактивне поле температури, підказка про міркування й ліміт відповіді для `anthropic`. Тексти uk/en. |
| `web/static/budget.js` | Форма «Тариф моделі» отримує варіанти «Anthropic» і «OpenAI»; «Оновити з каталогу» для них неактивна з поясненням. |
| `pyproject.toml`, `requirements-lock.txt` | `anthropic>=2.14,<3` в основних залежностях; `httpx2` переходить з extra `browser` в основні; lock оновлюється. |
| SPEC.MD, traceability, `docs/site/{uk,en}` | Див. «Документація». |

### Переклад запиту для Anthropic (`messages_arguments`)

| Наше тіло | Anthropic |
|---|---|
| `messages[role=system].content` | `system` (рядок) |
| `messages[role=user]` | `messages=[{'role':'user','content':…}]` |
| `max_tokens` | `max_tokens` |
| `temperature` | не надсилається (у тілі його вже немає) |
| `stop` | `stop_sequences` |
| `response_format.json_schema.schema` | `output_config.format = {'type':'json_schema','schema': anthropic.transform_schema(schema)}` |
| `anthropic_effort` | `output_config.effort` |
| `stream`, `stream_options` | не потрібні: завжди `messages.stream(...)` |

Тіло без `system` чи з кількома user-повідомленнями `messages_arguments` відхиляє помилкою конфігурації. Нинішні етапи завжди дають одну пару system + user.

### Потік і завершення (`AnthropicGenerationGateway.stream`)

Порядок той самий, що в шлюзі OpenAI для OpenRouter: `require_accounting` → клієнт → тіло → перевірка каталогу (ліміти, виведення) → `accounting.before` → потік → `accounting.finish` у `finally`. Згоду MODEL-003 і блок MODEL-004 шлюз не перевіряє: їх перевіряє `execute_stage` (`stages.py`) до шлюзу для всіх провайдерів, крім Venice (`check_consent(…, uncensored=None)`). Готовність запуску (`readiness.py`) робить ту саму перевірку офлайн. Позначку відмови пише `stages.py`, коли `terminal.refusal` істинне.

| Подія SDK | `GenerationEvent` |
|---|---|
| `content_block_delta` з `text_delta` | `delta(text)`; захист від пробільного зациклення для структурованих етапів, як у шлюзі OpenAI |
| блоки `thinking` | ігноруються (display типовий, тексту немає) |
| `message_start.usage`, `message_delta.usage` | накопичуються; `anthropic_usage` дає `prompt_tokens = input + cache_creation + cache_read`, `completion_tokens = output`, `prompt_tokens_details.cached_tokens = cache_read`, `completion_tokens_details.reasoning_tokens = output_tokens_details.thinking_tokens`, тож чинні `output_limit_message` і `empty_output_message` пояснюють витрату на міркування |
| `stop_reason` `end_turn` / `stop_sequence` | `finish='stop'` → `terminal` або чинна помилка порожньої відповіді |
| `stop_reason` `max_tokens` | `finish='length'` → чинний `output_limit_message` |
| `stop_reason` `refusal` | `error(refusal=True, message='Відповідь відхилено моделлю', failure={'category':'refusal_unknown','provider_category': stop_details.category})` → `stages.py` пише позначку MODEL-004 (`refusal_unknown`) |
| інший `stop_reason` | чинна помилка «Немає повної відповіді…» |
| скасування | закрити потік, `cancelled`; облік закривається з наявною usage і `complete=False` (BUDGET-002: резерв лишається counted) |
| `anthropic.APIStatusError` / `APIConnectionError` / `APITimeoutError` | безпечна `FailureDetail` через `api_failure`. Адаптер (`evaluation/failures.py`) розширюємо: зараз гілки timeout і connection розпізнають лише класи `openai`, тож він має розпізнавати й класи `anthropic` (тайм-аут → `timeout`, з'єднання → їхня чинна категорія). Тіло й заголовки не серіалізуються, ключ вичищається (SECURITY-002) |

Шлюз Anthropic не має безпотокового режиму: проблема Venice з розірваними літерами (BROKEN-TEXT) його не стосується, і `requests.streams()` для `anthropic` повертає `True`.

### Інтерфейс для стенду (задача 3 плану PR #355)

Стенд викликає Claude продуктовим шляхом одним із двох способів, і обидва проходять бюджетний захист:
- повний шлях: `build_generation_gateway(ProviderSettings(provider='anthropic', model=…), accounting=CallAccounting(…)).stream(context, cancel)`;
- без контексту сцени: `body = generation_request(stage, settings, system, user, fragments)`, потім `anthropic_complete(settings, body, accounting: CallAccounting, cancel) -> (text, stop_reason, usage)` з `anthropic_gateway.py`. Функція сама викликає `require_accounting`, `accounting.before` (ліміт, тариф, резерв) і `accounting.finish`. Сирий `client.messages.stream` без обліку стенд не викликає.

Функції `prices(models)` з каталогу для `anthropic` не буде: цін каталог не віддає. Стенд бере ручний тариф (`repo.billing('tariff_get', …)`) або власну таблицю з джерелом. Це треба виправити в задачі 3 плану стенду.

### Сумісність і міграції

- Збережені ролі без нових полів читаються без змін. Нові поля в `None` у дамп не потрапляють, тож відбитки контексту сцен і штампи маніфестів не змінюються.
- Зворотного кроку немає: роль із провайдером `anthropic` попередня версія застосунку не прочитає (`Literal`). Це звичайно для нового значення.
- Схема БД не змінюється; тарифи лежать у чинному сховищі білінгу з новими значеннями `provider`.

### Документація

- SPEC.MD:
  - MODEL-002: Anthropic без серверних fallbacks.
  - MODEL-003: згода для `anthropic`/`openai`.
  - MODEL-004: відмова `stop_reason: refusal`.
  - MODEL-005, MODEL-METADATA: поля каталогу Anthropic, OpenAI без полів, ручні тарифи.
  - MODEL-RETIREMENT: `retires_at` Anthropic.
  - BUDGET-001: ручні тарифи для двох провайдерів.
  - SECURITY-002: нові назви ключів.
  - Новий Requirement `DIRECT-PROVIDERS` зі сценаріями S01–S06 (див. нижче).
  - Розділ залежностей і пакування: `anthropic`, `httpx2`.
- Нові ID в `docs/verification/traceability.json`; перевірка — `python scripts/check_docs.py`.
- Сайт: сторінка налаштувань моделей uk/en (провайдери, ключ, ручний тариф, температура/Effort); пару підтверджує `python scripts/check_site.py --rehash <slug>`.

### Сценарії (чернетка для SPEC.MD)

- **DIRECT-PROVIDERS-S01 — Вибір провайдера й ключ.** Автор вибирає `anthropic`/`openai`, бачить офіційний endpoint і назву змінної ключа; ключ записується в сховище й діє без перезапуску; endpoint, відмінний від офіційного, відхиляється.
- **DIRECT-PROVIDERS-S02 — Запит Claude.** Тіло перекладається в `system`/`messages`/`max_tokens`/`stop_sequences`/`output_config`; `temperature` не надсилається; SDK створено з `max_retries=0`.
- **DIRECT-PROVIDERS-S03 — Структурована відповідь Claude.** У режимі `json_schema` схема йде через `transform_schema`; відповідь проходить чинну локальну перевірку й обгортку MODEL-JSON; порушення меж відхиляється без повтору.
- **DIRECT-PROVIDERS-S04 — Usage і бюджет.** Без ручного тарифу виклик блокується до POST; з тарифом резерв закривається розрахунком за `prompt_tokens`/`completion_tokens`, кешовані токени входять у `prompt_tokens`.
- **DIRECT-PROVIDERS-S05 — Відмова Claude.** `stop_reason: refusal` дає помилку з `refusal=True`, позначку MODEL-004 і жодного виклику іншої моделі.
- **DIRECT-PROVIDERS-S06 — Запит OpenAI.** `max_completion_tokens` замість `max_tokens`, без `temperature`, `reasoning_effort` лише за налаштуванням, `stream_options.include_usage` завжди; завершений виклик закриває резерв за usage; каталог без лімітів не блокує збереження.

## Проби

**П1 — живий виклик Anthropic.** Скрипт `C:\tmp\r53probe\probe_anthropic.py` з ключем з `.env` основної теки. Першим кроком `models.list` дав `anthropic.AuthenticationError: Error code: 401 … 'invalid x-api-key'`. Далі пробу не вели; сам ключ не розглядався. Живу перевірку температури, схем і кешу перенесено в задачу плану «димовий виклик».

**П2 — SDK офлайн.** Скрипт `C:\tmp\r53probe\probe_offline.py`: `anthropic==2.14.0` (встановлено в окрему теку `C:\tmp\r53probe\lib`, `.venv` не змінено), `httpx2.MockTransport` з SSE-відповіддю.

```
delta usage {'output_tokens': 7} stop refusal RefusalStopDetails(category='cyber', explanation='x', type='refusal')
final usage {'cache_creation_input_tokens': 5, 'cache_read_input_tokens': 100, 'input_tokens': 10, 'output_tokens': 7} refusal …
headers {'x-stainless-retry-count': '0', 'anthropic-version': '2026-10-21'}
body keys ['cache_control', 'max_tokens', 'messages', 'model', 'output_config', 'stream', 'system']
httpx client rejected: TypeError Invalid `http_client` argument; `httpx.Client` is from the `httpx` package, but this SDK uses `httpx2`.
```

Транзитивні залежності встановленого SDK: `httpx2 2.16.2`, `httpcore2`, `jiter`, `docstring_parser`, `opentelemetry-api`, `truststore`, `anyio`, `sniffio`. У lock зараз `httpx2==2.14.0` (extra `browser`).

**П3 — тип каталогу.** `anthropic/types/model_info.py`: `id`, `display_name`, `capabilities` (`structured_outputs`, `effort{low,medium,high,xhigh?,max}`, `thinking`, `batch`, …), `lifecycle` (`active|deprecated|retired`), `max_input_tokens`, `max_tokens`, `retires_at`, `deprecated_at`. Поля ціни немає.

**П4 — ключові слова наших схем.** `C:\tmp\r53probe\dump_schemas.py` над `strict_schema(...)` етапів:

```
brief   anyOf, minItems 1
prepare $ref, anyOf, maxLength 200/300, minItems 1, minLength 1, minimum 0/1
edit    $ref, maxItems 80, maxLength 160/240, minLength 1
audit   $ref, anyOf, maxItems 20, maxLength 2000, maximum 100, minimum 0
extract $ref, maxItems 10/2/3, maxLength 300/80, maximum 1, minLength 1, minimum 0
memory_v4 $ref, const 4, minLength 1   (обмежена схема v4 додає minItems/maxItems)
classify $ref, maxItems 400, maxLength 500, minLength 1, minimum 0
pubsug  anyOf, maxItems 10/30, maxLength 12000/300
```

Скрипт `C:\tmp\r53probe\probe_transform.py`: після `transform_schema` у жодній із восьми схем не лишилося непідтримуваних ключів; рекурсивних `$defs` немає.

```
prepare before ['maxLength', 'minLength', 'minimum'] after [] recursive []
edit    before ['maxItems', 'maxLength', 'minLength'] after [] recursive []
audit   before ['maxItems', 'maxLength', 'maximum', 'minimum'] after [] recursive []
extract before ['maxItems', 'maxLength', 'maximum', 'minLength', 'minimum'] after [] recursive []
```

Окремий приклад: `anthropic.transform_schema` на `{'a': array minItems 2 maxItems 3 of string maxLength 5, 'n': integer minimum 1}` повертає ту саму структуру без цих ключів, з `description: "{maxItems: 3, minItems: 2}"`, `"{maxLength: 5}"`, `"{minimum: 1}"`.

**П5 — версія API і температура.** Посібник міграції версії API зі скіла claude-api (`shared/api-version-migration.md`, розділ «1. Sampling parameters are removed»): на `2026-10-21` запит із `temperature`, `top_p` чи `top_k` дає 400 на кожній моделі, навіть із типовим значенням. Моделі від Claude 4.7 приймали лише типові значення й раніше, тож якість на них не змінюється.

**П6 — каталог OpenAI.** `openai.types.Model.model_fields` у `openai` 2.54.0 дає `['id', 'created', 'object', 'owned_by']`. Живий `models.list()` не викликали.

**П7 — шляхи виклику й політика.** `grep build_generation_gateway|gateway_factory|chat.completions|build_openai_client` по `src`. Генерація йде лише через `gateway_factory` воркера. Згоду перевіряє `stages.execute_stage` для не-Venice з `uncensored=None` (`stages.py:33`, офлайн `readiness.py:20`). Позначку відмови пише `stages.py:149` за `terminal.refusal`. Ручний тариф: `POST /api/stories/{id}/budget/prices` (`PriceChange.provider: Literal['venice','openrouter']`), форма `budget.js`.

**П8 — довідник OpenAI Chat Completions** (`developers.openai.com/api/reference/resources/chat`, дослівна частина сторінки):
- про `max_tokens`: «deprecated in favor of `max_completion_tokens`, and is not compatible with o-series models»;
- про `include_usage`: без опції поле `usage` в усіх фрагментах потоку дорівнює null;
- значення `reasoning_effort`: `none`…`max`.

Про температуру reasoning-моделей сторінка відсилає до посібника з reasoning, який не перевірявся.

## Заявка → доказ

| Заявка | Де записано | Що доводить | Сила |
|---|---|---|---|
| Вартість виклику Claude/OpenAI | `billing` settle: `counted_nanos`, `cost_source='priced_usage_estimate'` | usage з відповіді провайдера (`message_start`/`message_delta`, `usage` OpenAI) × ручний тариф автора з джерелом | середня: тариф вводить автор; кеш Anthropic не вмикається (нулі), кеш OpenAI за повною ставкою дає завищення; ступінчасті ставки за довжиною промпту (Haiku 5.5 понад 100K) дають заниження |
| Ліміти моделі Anthropic | `ModelOption.context_tokens`/`max_output_tokens`, перевірка MODEL-METADATA-S02 | поля `max_input_tokens`/`max_tokens` каталогу (П3) | сильна для схеми полів; значення не перевірені живою пробою |
| Підтримка JSON Schema Anthropic | `ModelOption.supports_schema` | `capabilities.structured_outputs.supported` (П3) | сильна для полів |
| Ліміти й схема OpenAI | — (`None`) | нічого не заявляємо | — |
| Відмова моделі | `model_refusal:<role>:anthropic:…` (MODEL-004) | `stop_reason == 'refusal'` у фінальному повідомленні (П2) | сильна |
| Виведення моделі | `ModelOption.retirement` | `retires_at` / `lifecycle` каталогу (П3) | сильна для полів |
| Температура не надсилається | тіло `api_request`, тест S02 | тест на тіло запиту | сильна |

## Поправки

**2026-11-28, після затвердження (жива проба з оновленими ключами).** Рішень і оцінки поправка не змінює; передумови з позначкою `[виведення]` тепер підтверджено пробою.
- Anthropic (`claude-haiku-5-5`, `claude-sonnet-5-5`): `temperature` через `extra_body` дає 400 `temperature: Extra inputs are not permitted`; SDK 2.14 узагалі не має аргументу `temperature`. Каталог: усі три моделі 5.5 мають `max_input_tokens=1000000`, `max_tokens=128000`, `structured_outputs.supported=true`.
- Сирі схеми етапів Claude відхиляє (наприклад, `For 'integer' type, property 'minimum' is not supported`, `For 'array' type, property 'maxItems' is not supported`, `'additionalProperties: object' is not supported`). Після `anthropic.transform_schema` усі вісім схем приймаються.
- `message_delta.usage` повторює накопичені `input_tokens`/`cache_*`, тож `anthropic_usage` бере останнє ненульове значення кожного поля.
- OpenAI (`gpt-5-mini`): `max_tokens` → 400 «Use 'max_completion_tokens' instead»; `temperature=0.7` → 400 «Only the default (1) value is supported»; `reasoning_effort='low'` працює; без `stream_options.include_usage` потік usage не віддає. Сирі строгі схеми `prepare`/`audit`/`edit` OpenAI приймає; необмежену схему пам'яті v4 відхиляє, як і через OpenRouter (продукт надсилає обмежену).
- Каталог OpenAI має ще поле `shutdown_date`: `ModelOption.retirement` для `openai` береться з нього (MODEL-RETIREMENT), без заміни.

**2026-11-28, під час реалізації.** Рішень і оцінки поправка не змінює; уточнює інтерфейси за кодом.
- `openai_reasoning_effort` приймає й `max`: так визначено `ReasoningEffort` у SDK `openai` 2.54 (П8); таблиця «Межі зміни» вище його пропускала.
- `anthropic_complete(settings, body, accounting, cancel=None, *, stage, http_client)` повертає чотири значення: `(text, finish_reason, usage, error_event_or_None)`. Переданий ззовні `http_client` шлюз не закриває.
- Каталог описує окремий Scenario DIRECT-PROVIDERS-S07; форма тарифу для Anthropic і OpenAI замість неактивної кнопки «Оновити з каталогу» показує пояснення про ручний тариф.
- MCP `update_settings` приймає обидва поля Effort і скидає їх зі зміною провайдера; окрема модель письменника пропонує Anthropic і OpenAI без поля Effort.
- Жива проба продуктовим шляхом (`execute_stage`, справжній `CallAccounting`, тимчасова тека даних): `claude-haiku-5-5` і `gpt-5-mini` завершили чернетку, облік закрито за usage. Haiku витратив 732 thinking-токени без запиту на міркування, тож підказка про резерв відповіді потрібна й без Effort.

## Рев'ю спеки

| # | Перевірка | Рішення | Причина / що змінилося |
|---|---|---|---|
| 1 | Обхідний шлях стенду без бюджетного захисту | виправлено | Замість сирого `client.messages.stream` стенд отримує `anthropic_complete(settings, body, accounting, cancel)` з `require_accounting`/`before`/`finish`; у розділі для власника сказано, що стенд проходить бюджетний захист |
| 2 | OpenAI без `include_usage` не закриває резерв | виправлено | Для `openai` `stream_options.include_usage` надсилається завжди; сценарій S06 це перевіряє |
| 3 | Обмеження відкату збережених налаштувань не в розділі для власника | виправлено | Додано до «Незворотне» для обох провайдерів |
| 4 | `api_failure` не розпізнає тайм-аут і з'єднання Anthropic | виправлено | Адаптер розширюється класами `anthropic` |
| 5 | Параметри OpenAI позначено виведенням без джерела | виправлено | Довідник OpenAI (П8) для `max_tokens`/`max_completion_tokens`/`include_usage`/`reasoning_effort`; температура лишається `[виведення]` з обґрунтуванням «пропуск завжди безпечний» |
