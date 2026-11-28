# R-53: прямі провайдери Anthropic та OpenAI — план ядра

**Специфікація:** [2026-11-28-direct-anthropic-openai-providers-design.md](../../specs/2026-11/2026-11-28-direct-anthropic-openai-providers-design.md) (затверджено 2026-11-28).

**PR.** Рефакторинг без зміни поведінки (`providers/cloud.py`, гілка `claude/r53-cloud-providers-refactor`) іде окремим PR на `main`. Цей план і план периферії йдуть другим PR на `main` поверх нього.

**Ядро.** Задачі 1–3: модель налаштувань, запити, тарифи, шлюз Anthropic і каталог. **Периферію** (UI, i18n, SPEC.MD, traceability, сайт) планую окремо після наскрізного рев'ю ядра.

**Перевірка.** Цільові тести запускаються з worktree з `--basetemp C:/tmp/r53bt`. Повний `scripts/verify.py` запускається з `C:/tmp/r53`.

## Task 1: Налаштування, запити, тарифи

**Файли:**
- `src/storygen/providers/cloud.py`: `ENDPOINTS` додає `anthropic: https://api.anthropic.com` і `openai: https://api.openai.com/v1`; `KEY_ENVS` дає назви змінних ключів.
- `src/storygen/providers/models.py`:
  - `provider` Literal додає `anthropic` і `openai`;
  - endpoint і `key_env` беруться з таблиць `cloud.py`;
  - нові поля `anthropic_effort` і `openai_reasoning_effort`: вони не потрапляють у дамп, коли `None`, і валідуються лише для свого провайдера.
- `src/storygen/providers/requests.py` (`generation_request`):
  - `openai`: `max_completion_tokens`, без `temperature`, `stream_options.include_usage` завжди, `reasoning_effort` лише за налаштуванням;
  - `anthropic`: без `temperature` і без `stream_options`.
- `src/storygen/billing/models.py`, `billing/pricing.py`, `web/routes_budget.py`: `Tariff.provider` і `PriceChange.provider` приймають нові провайдери. `refresh` для `anthropic`/`openai` одразу дає `BudgetError` «задайте ручний тариф…».
- `src/storygen/mcp/bridge.py`: `DEFAULT_KEYS`.
- Тести: `tests/providers/test_direct_providers.py` (новий).

**Тести (спершу червоні):**
- `ProviderSettings(provider='anthropic', model='claude-sonnet-5-5')`: `base_url='https://api.anthropic.com'`, `key_env='ANTHROPIC_API_KEY'`, timeout 180. Чужий base_url відхиляється. Для `openai` — `https://api.openai.com/v1` і `OPENAI_API_KEY`.
- `anthropic_effort` для `openai` відхиляється, і навпаки. Поле `None` не потрапляє в `model_dump()`.
- `generation_request('draft', role(openai))`: є `max_completion_tokens`, немає `max_tokens` і `temperature`, є `stream_options={'include_usage': True}`. За `openai_reasoning_effort='low'` з'являється `reasoning_effort='low'`.
- `generation_request('draft', role(anthropic))`: немає `temperature` і `stream_options`, є `max_tokens`.
- `Tariff(provider='anthropic', base_url='https://api.anthropic.com', kind='manual', …)` валідний. `refresh(repo, settings(anthropic), None)` дає `BudgetError`.
- `require_accounting(settings(anthropic), None)` дає `BudgetError`: новий провайдер платний.

## Task 2: Шлюз Anthropic і залежність

**Файли:**
- `pyproject.toml`: `anthropic>=2.14,<3` і `httpx2>=2,<3` переходять в основні залежності.
- `requirements-lock.txt`: оновлений lock (`anthropic==2.14.0`, транзитивні залежності). Тест `tests/test_requirements_lock.py` має пройти.
- `src/storygen/providers/anthropic_gateway.py` (новий):
  - `build_anthropic_client(settings, http_client=None)` з `max_retries=0`;
  - `messages_arguments(body, settings)`;
  - `anthropic_usage(start, delta)`;
  - `AnthropicGenerationGateway` з `stream`, `bind_accounting`, `accounting`, `retirement`;
  - `anthropic_complete(settings, body, accounting, cancel)`.
- `src/storygen/providers/streaming.py`: `build_generation_gateway` вибирає шлюз за провайдером.
- `src/storygen/evaluation/failures.py`: `api_failure` розпізнає тайм-аут і з'єднання `anthropic`.
- Тести: `tests/providers/test_anthropic_gateway.py` (новий), `httpx2.MockTransport` з SSE.

**Тести (спершу червоні):**
- Переклад: system/user, `max_tokens`, `stop` → `stop_sequences`, `response_format` → `output_config.format` зі схемою після `transform_schema` (без `minimum`/`maxItems`), `anthropic_effort` → `output_config.effort`. Тіло з двома user-повідомленнями дає помилку конфігурації.
- Потік з `end_turn`: дельти тексту, `terminal(stop)`, usage `prompt_tokens = input + cache_creation + cache_read`, `completion_tokens`, `reasoning_tokens` з `thinking_tokens`. `accounting.finish(complete=True)`.
- `max_tokens` дає `error(finish_reason='length')`. `refusal` дає `error(refusal=True)` з `failure.provider_category`. Порожній текст з `end_turn` дає `empty_output`.
- Скасування посеред потоку дає `cancelled`, `finish(complete=False)`.
- HTTP 401 дає безпечне повідомлення без ключа; `APITimeoutError` дає категорію `timeout`.
- Перевірка каталогу перед POST: `max_output_tokens` більший за `max_tokens` моделі дає `configuration` без POST.
- `build_anthropic_client` створюється з `max_retries=0`.
- `build_generation_gateway(settings(anthropic))` повертає `AnthropicGenerationGateway`.
- `anthropic_complete` без tariff/ліміту не надсилає POST.

## Task 3: Каталог, ліміти, виведення моделей

**Файли:**
- `src/storygen/providers/discovery.py`: для `anthropic` — `client.models.list()` SDK Anthropic, рядки `ModelInfo` → `ModelOption` (без `retired`).
- `src/storygen/providers/catalog.py`:
  - `model_option('anthropic', row)`: `max_input_tokens`, `max_tokens`, `structured_outputs`, effort;
  - `model_option('openai', row)`: лише `id`, retirement з `shutdown_date`.
- `src/storygen/providers/retirement.py`: `anthropic` (`retires_at`), `openai` (`shutdown_date`).
- `src/storygen/providers/schema_support.py`: `catalog_check` діє для `anthropic` і `openai`.
- Шлюз OpenAI для `openai` перевіряє виведення моделі (ліміти невідомі).
- Тести: `tests/providers/test_direct_catalog.py` (новий).

**Тести (спершу червоні):**
- Каталог Anthropic: `context_tokens=1000000`, `max_output_tokens=128000`, `supports_schema=True`, `reasoning.efforts` з `capabilities.effort`, `retirement.date` з `retires_at`; `retired` моделі немає в списку. Тариф `None`, якщо немає ручного; ручний тариф зі сховища підставляється.
- Каталог OpenAI: ліміти й схема `None`; `shutdown_date` дає retirement.
- `catalog_check` для `anthropic` у режимі `json_schema` з моделлю `structured_outputs.supported=false` дає MISMATCH.
