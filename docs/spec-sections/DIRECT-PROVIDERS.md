<a id="direct-providers"></a>
### Requirement: DIRECT-PROVIDERS — Прямі провайдери Anthropic та OpenAI

Автор SHALL мати змогу вибрати для ролі (і для профілю класифікатора) провайдера `anthropic` або `openai` поряд із `local`, `openrouter` і `venice` та викликати модель напряму власним ключем. Endpoint фіксований: `https://api.anthropic.com` і `https://api.openai.com/v1` (`providers/cloud.py::ENDPOINTS`); інший Base URL валідація відхиляє. Типові назви ключів — `ANTHROPIC_API_KEY` і `OPENAI_API_KEY` (`KEY_ENVS`), ключ живе за правилами SECURITY-002. Обидва провайдери платні: виклик проходить BUDGET-001/BUDGET-002 як Venice та OpenRouter (`CLOUD_PROVIDERS`). Оцінювач (`EvaluatorConfig`) цією вимогою не охоплено: його провайдери не змінюються.

- **Налаштування.** `ProviderSettings.anthropic_effort` (`low` / `medium` / `high` / `xhigh` / `max`) і `ProviderSettings.openai_reasoning_effort` (`none` / `minimal` / `low` / `medium` / `high` / `xhigh` / `max`, як `ReasoningEffort` у SDK OpenAI); кожне поле дозволене лише для свого провайдера, `None` не потрапляє в дамп (відбитки й маніфести не змінюються, як в OPENROUTER-REASONING-S03). Температуру для обох провайдерів не надсилають: Messages API версії `2026-10-21` (SDK `anthropic` 2.14) відхиляє `temperature`, а reasoning-моделі OpenAI відхиляють будь-яке значення, крім типового (проби 28.11.2026). `generation_request` прибирає її вже з тіла, тож збережений `api_request` спроби відповідає надісланому.
- **OpenAI.** Шлюз той самий (`OpenAIGenerationGateway`, SDK `openai`). Тіло пише `max_completion_tokens` замість `max_tokens` (його API відхиляє), `reasoning_effort` лише за налаштуванням і завжди `stream_options.include_usage=true`, незалежно від `include_usage` ролі: без нього завершений потік не має usage, і резерв лишився б unresolved.
- **Anthropic.** Окремий шлюз `providers/anthropic_gateway.py::AnthropicGenerationGateway` на офіційному SDK `anthropic` (клієнт `httpx2`, `max_retries=0`, timeout ролі). `build_generation_gateway` вибирає його за `settings.provider`; усі продуктові виклики йдуть через нього (`gateway_factory`). Тіло лишається OpenAI-подібним (ідентичність для бюджету, `measure`, `api_request`), а `messages_arguments` перекладає його: system → `system`, одне user-повідомлення → `messages`, `max_tokens`, `stop` → `stop_sequences`, схема `response_format` → `output_config.format` через `anthropic.transform_schema` (Claude відхиляє `minLength`/`maxLength`/`minimum`/`maximum`/`maxItems`; SDK переносить їх в описи, а локальні декодери MODEL-JSON і далі їх перевіряють), `anthropic_effort` → `output_config.effort`. Тіло з іншим набором ролей відхиляється помилкою конфігурації. Порядок: `require_accounting` → клієнт → `models.retrieve` (межі, повідомлення про прибирання) → `accounting.before` → `messages.stream` → `accounting.finish` у `finally`. `stop_reason` `end_turn`/`stop_sequence` → `stop`, `max_tokens` → `length` (чинні повідомлення про ліміт і порожню відповідь), `refusal` → помилка з `refusal=True` і `failure.category=refusal_unknown` (`provider_category` — `stop_details.category`), без серверних `fallbacks` і без виклику іншої моделі. Usage: `prompt_tokens = input + cache_creation + cache_read`, `cached_tokens = cache_read`, `completion_tokens = output`, `reasoning_tokens = output_tokens_details.thinking_tokens`; `message_delta` повторює накопичені значення, тому діє останнє значення кожного поля. Помилки SDK (`APIStatusError`, `APIConnectionError`, `APITimeoutError`) класифікує спільний `provider_failure_event` / `evaluation/failures.py::is_api_error`; ключ, з яким надіслано запит, вичищається з тексту.
- **MCP.** `update_settings` приймає `anthropic_effort` і `openai_reasoning_effort`; зміна провайдера, у якій поле не передано, скидає його разом з `openrouter_reasoning_effort` (`PROVIDER_ONLY_FIELDS`), а назву ключа й адресу бере типові для нового провайдера.
- **Без контексту сцени.** `anthropic_complete(settings, body, accounting, cancel)` дає один бюджетований виклик без контексту сцени (для стенду): без `CallAccounting`, ліміту, тарифу чи резерву POST не відбувається.
- **Каталог.** Discovery Anthropic — `models.list` SDK без моделей з `lifecycle=retired`: `context_tokens=max_input_tokens`, `max_output_tokens=max_tokens`, `supports_schema=capabilities.structured_outputs.supported`, `reasoning.efforts` — підтримані рівні `capabilities.effort`, `retirement` — `retires_at`. Каталог OpenAI дає лише `id` і `shutdown_date`: межі й підтримка схеми — «невідомо», збереження не блокується. Цін жоден каталог не дає (`MANUAL_TARIFF_ONLY`): `ModelOption.tariff` — лише збережений ручний тариф, а оновлення тарифу з каталогу відповідає «Каталог провайдера не містить цін; задайте ручний тариф із джерелом і строком».
- **Інтерфейс.** Форма ролі й профілю класифікатора (`static/direct-providers.js`) показують провайдери, офіційний endpoint, назву ключа й блок ключа (`provider-key.js`), поле Effort свого провайдера з підказкою про міркування в резерві відповіді; рівні Anthropic, яких вибрана модель за каталогом не приймає, видно неактивними з позначкою «модель не підтримує» (збережений рівень лишається вибраним). Поле температури для цих провайдерів неактивне з поясненням у формі ролі, профілі класифікатора й окремій моделі письменника; окрема модель письменника пропонує обидва провайдери без поля Effort (`variantPayload` його не несе). Форма «Тариф моделі» має варіанти Anthropic і OpenAI, а кнопку «Оновити з каталогу» для них заміняє пояснення про ручний тариф.

Prompt caching і Batch API продукт не використовує. Відомі обмеження: оцінювач не викликає ці провайдери; ручний тариф не враховує знижок кешу, тож для Anthropic запис і читання кешу рахуються за ціною входу (оцінка зверху); OpenAI не повідомляє меж моделі, тож межу видно лише з помилки провайдера; згоду MODEL-003 для цих провайдерів запитують для будь-якої моделі, бо каталог не має `uncensored`.

<a id="direct-providers-s01"></a>
#### Scenario: DIRECT-PROVIDERS-S01 — Вибір провайдера й ключ
- GIVEN автор вибирає для ролі `anthropic` або `openai`
- WHEN форма підставляє підключення і зберігає роль
- THEN Base URL — офіційний endpoint, назва ключа — `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`, блок ключа видно, а Effort надсилається лише для свого провайдера
- AND інший Base URL чи Effort чужого провайдера валідація відхиляє, а порожні поля в дамп не потрапляють.

<a id="direct-providers-s02"></a>
#### Scenario: DIRECT-PROVIDERS-S02 — Запит Claude
- GIVEN роль з провайдером `anthropic`
- WHEN етап викликає модель
- THEN тіло перекладається в `system` / `messages` / `max_tokens` / `stop_sequences` / `output_config`, без `temperature`, SDK має `max_retries=0`
- AND помилка HTTP чи тайм-аут дає один POST і безпечний текст без ключа, а `max_tokens` і порожня відповідь дають чинні повідомлення.

<a id="direct-providers-s03"></a>
#### Scenario: DIRECT-PROVIDERS-S03 — Структурована відповідь Claude
- GIVEN роль `anthropic` у режимі `json_schema`
- WHEN будуються аргументи виклику
- THEN схема йде через `anthropic.transform_schema` без `minLength` / `maxLength` / `maxItems`
- AND відповідь перевіряють чинні локальні декодери MODEL-JSON.

<a id="direct-providers-s04"></a>
#### Scenario: DIRECT-PROVIDERS-S04 — Usage і бюджет
- GIVEN платний виклик `anthropic` або `openai`
- WHEN немає ліміту бюджету, тарифу чи резерву, або відома межа виводу менша за запит
- THEN POST не відбувається, ні в шлюзі, ні в `anthropic_complete`
- AND завершений виклик закриває резерв за `prompt_tokens` / `completion_tokens` (кешовані токени входять у `prompt_tokens`), а скасований — з `complete=False`.

<a id="direct-providers-s05"></a>
#### Scenario: DIRECT-PROVIDERS-S05 — Відмова Claude
- GIVEN Claude завершує відповідь із `stop_reason: refusal`
- WHEN шлюз закриває потік
- THEN подія — помилка з `refusal=True`, `category=refusal_unknown` і `provider_category` з `stop_details`, що дає позначку MODEL-004
- AND інша модель не викликається, а запит не має `fallbacks`.

<a id="direct-providers-s06"></a>
#### Scenario: DIRECT-PROVIDERS-S06 — Запит OpenAI
- GIVEN роль з провайдером `openai`
- WHEN будується тіло запиту
- THEN воно має `max_completion_tokens` замість `max_tokens`, `stream_options.include_usage=true`, без `temperature`
- AND `reasoning_effort` з'являється лише за налаштуванням.

<a id="direct-providers-s07"></a>
#### Scenario: DIRECT-PROVIDERS-S07 — Каталог і ручний тариф
- GIVEN рядок каталогу Anthropic або OpenAI
- WHEN застосунок будує список моделей
- THEN для Anthropic межі, підтримка схеми, рівні Effort і дата прибирання беруться з полів рядка, для OpenAI — лише дата `shutdown_date`, а відсутнє поле лишається невідомим
- AND тариф — лише збережений ручний, бо цін каталог не дає.

