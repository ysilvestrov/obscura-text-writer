<a id="generation-diagnostics"></a>
### Requirement: GENERATION-DIAGNOSTICS — Безпечна причина провайдерської відмови

Усі етапи OpenAIGenerationGateway і AnthropicGenerationGateway (спільний `provider_failure_event`) SHALL повертати safe failure category/HTTP status/provider code/type/очищене повідомлення через чинний api_failure. Headers, raw SDK exception/body, ключі та відлуння документів не серіалізуються. Missing key має code-owned configuration, timeout/connection/authentication/quota/rate limit/refusal різні; шлюз не має автоматичного retry/fallback (повтор етапу головного циклу запуску — [RUN-AUTO-RETRY](RUN-AUTO-RETRY.md#run-auto-retry)). Structured error зберігається в attempt.context.generation_failure; чинні classify/publication/rewrite поля/семантики збережені. UA/EN HTTP wrapper локалізує відому вкладену application reason на сервері й клієнті, довільний provider text лишається оригінальним. Успіх без error не підміняється діагностикою.

В GENERATION-DIAGNOSTICS невідомий exception, що не є APIError, SHALL мати нейтральну generation category technical без твердження про доведену відмову провайдера та без raw exception text. Відомі application reasons із no-retry suffix SHALL локалізуватися UA/EN також без HTTP-коду.

#### Scenario: GENERATION-DIAGNOSTICS-S01 — HTTP і транспорт на різних етапах
GIVEN HTTP429/400/401 або transport timeout/connection
WHEN провайдерський запит завершується відмовою
THEN error SHALL мати конкретний safe status/category без key/document echo; лише одна фізична completion спроба, original usage/partial і budget reserve semantics збережені.

#### Scenario: GENERATION-DIAGNOSTICS-S02 — Збережена причина пам’яті
GIVEN memory completion отримав HTTP401
WHEN автор повертається після reload
THEN generation_failure SHALL містити authentication/401, спроба failed без нової пам’яті, current prose не змінюється; UA/EN відомих HTTP причин повний.

