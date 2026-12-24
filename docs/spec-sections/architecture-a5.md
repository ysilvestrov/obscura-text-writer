### A5. Черга, контекст та публікація результатів

RunCoordinator керує condition, preflight і викликами моделей, а SQL run/event/recovery належить Repository. Повтор request_id перевіряється до нового preflight, порівнює точний request і повертає збережений запуск; enqueue_run повторює перевірку всередині транзакції перед INSERT. Requeue повторно перевіряє активність твору/сцени. Моделі run/event залишаються сумісно доступними зі старих generation imports.

Режими `RunRequest`: stage, scene, remaining, prepare, rebuild_memory, evaluate; окремі режими мають власні вимоги, зокрема `rebuild_memory` з необов'язковим `memory_plan_fingerprint`, який `enqueue` звіряє з відбитком плану побудови пам'яті, і readiness з `cost`, `unfit_scenes`, `cast` і `series_refresh` ([MANUSCRIPT-IMPORT](MANUSCRIPT-IMPORT.md#manuscript-import)), зокрема `memory_carry` — механічний перенос пам'яті без моделі й бюджету, який ставить лише сховище ([VALID-MEMORY](VALID-MEMORY.md#valid-memory)); його `Run.checkpoint` (нове необов'язкове поле) зберігає сцену зупинки. Генераційні етапи: brief, draft, edit, memory; `pause_after` визначає межі паузи. Оцінювання інтегрованого запуску: scene/edit_pair/story. `prepare` лише створює пропозицію; її застосування — інша авторська операція.

Стани запуску: queued, running, pause_requested, paused, cancellation_requested, cancelled, completed, failed, interrupted, needs_review, alternative. Paused є станом зупинки UI/SSE, але не завершенням, що дозволяє архівацію. Після рестарту queued/running/pause_requested/cancellation_requested переходять в interrupted, активні спроби також. Автоматичного повторного виконання немає. Виняток — `memory_carry`: його queued/running/pause_requested стають queued і виконуються далі, бо модель не викликається, а cancellation_requested стає cancelled (VALID-MEMORY).

RunCoordinator — один daemon thread, condition/RLock і постійна черга в БД для всіх творів. Завдання та cursor фіксуються при enqueue; роль читається під час початку конкретного етапу і зберігається у спробі. `request_id` унікальний глобально, не лише в межах твору. Початковий preflight перевіряє потрібні ролі, промпти та доступний початковий контекст, а майбутні етапи повторно будуються на актуальних залежностях. Resume невизначеної спроби вимагає `repeat_interrupted=true`.

Таблиця керувальних переходів (недозволений pause/cancel — без зміни й без нової події; недозволений resume — помилка):

| Стан | cancel | pause | resume |
|---|---|---|---|
| queued | cancelled | paused | помилка |
| running | cancellation_requested | pause_requested | помилка |
| pause_requested | cancellation_requested | без зміни | помилка |
| cancellation_requested | без зміни | без зміни | помилка |
| paused/interrupted/needs_review/alternative | cancelled | без зміни | queued після preflight |
| failed/cancelled | без зміни | без зміни | queued після preflight |
| completed | без зміни | без зміни | помилка |

Resume не означає прийняття alternative й не просуває cursor через сам факт ручної заміни голови. Для цього потрібен окремий контракт R-05. Наявний resume може повторити етап; окремий виклик усередині себе не повторюється, а запуск головного циклу має один автоматичний повтор на ціль ([RUN-AUTO-RETRY](RUN-AUTO-RETRY.md#run-auto-retry)).

`ContextBundle` містить system/user, налаштування, ревізії, впорядковані input refs, фрагменти, `accepted_stale_prose_ids`, fingerprint, api_request і token_estimate. Provider request builders спільні для preflight і SDK transport (єдина відмінність надісланого тіла — `provider.max_price` OpenRouter, [BUDGET-001](BUDGET-001.md#budget-001)); SDK extra_body відповідає тим самим top-level полям body. Старі bundles без body читаються з порожнім api_request і legacy estimate_method; нова спроба будується за чинним контрактом. Перевіряються також сумарні символи messages. Fingerprint — SHA-256 серіалізованих промптів/налаштувань/refs, дозволеної початкової застарілості прози й повного порядку сцен; зміна прогнозу сама по собі не робить готовий текст stale.

token_budget/core.py — чисті identity/measurement/estimate/build_profile;
providers/requests.py формує generation/evaluation API bodies; service.py
зв’язує прогноз із Repository. storage/token_store.py зберігає observations
і profiles в app_settings namespace token_observation/token_profile, SQL2.
Observation не дублює авторський body: лише hash, bytes, content class,
identity, source ID і prompt_tokens; exact body лишається у StageAttempt або
standalone outcome. ContextView фіксує profile records разом із read snapshot
генерації; кожне наступне evaluation window читає актуальні профілі окремо,
зберігаючи зафіксований read snapshot авторських джерел. Недооцінка попереднього
вікна тому відразу змінює наступний preflight. Integrated outcome зберігає
той самий прогноз, який був у його StageAttempt, без повторного fallback.
Запис usage не змінює story revision; збій telemetry дає warning у context,
не руйнує згенерований результат. include_usage не вмикається приховано.
Legacy без exact body не використовується для навчання. Cold backup/restore
включають записи. CLI `storygen-tokens --data-dir ... list|collect|build|activate|deactivate`
керує профілями без provider calls; list показує агрегати й hashes, без прози.

`accepted_stale_prose_ids` фіксується перед викликом: тільки вже stale edited/manual ID з вибраної прози, перевіреної `memory_before`, та поточна вибрана проза етапу memory. Публікація допускає незмінну початкову застарілість цих ID, але не нове застарівання інших refs. Пам’ять, brief і решта джерел не отримують такого винятку; ревізії твору/сцени перевіряються як раніше. Старі контексти без поля мають порожній список дозволів; жоден stale-статус не скидається автоматично.

Контекст оповідання включає стиль, канон, часову проєкцію лише карток учасників сцени (неструктурований вихідний опис цілком не підставляється), преамбулу імпортованого плану до першого заголовка, поточний і вибрані горизонтом ролі майбутні плани, окремий необов’язковий авторський орієнтир фіналу, попередню перевірену пам’ять, хвіст попередньої прози та brief/draft відповідно до етапу. Контекст пам’яті ізольований до попереднього журналу і пронумерованої поточної прози; майбутні плани/сторонній канон не додаються. Контекст точкової редактури містить лише пронумеровану чернетку.

