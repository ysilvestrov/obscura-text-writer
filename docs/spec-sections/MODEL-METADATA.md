<a id="model-metadata"></a>
### Requirement: MODEL-METADATA — Тариф і відомі ліміти вибраної моделі

POST /api/providers/discover SHALL повертати ModelOption з nullable context_tokens/max_output_tokens/tariff. Tariff використовує чинний billing Tariff/from_catalog: USD за1M input/output і за request, kind/source/fetched_at/expires_at. Чинний cached official або manual snapshot показується узгоджено з billing; expired manual не підміняється fresh official, позначається простроченим. Невідомі/некоректні ставки не є0, відсутні caps не є unlimited. Endpoint/model/provider binding збереженого тарифу перевіряється; помилка cache не відлунює payload. GET/discovery не робить inference, не зберігає роль і не переписує тарифний cache. ModelOption (PR каталогу моделей) додатково має retirement (MODEL-RETIREMENT), name, privacy ('anonymized'|'private'|'unknown'), tee, uncensored (bool|None: Venice — з каталогу, true лише для булевого true; OpenRouter і local — None) і supports_schema (bool|None: Venice — capabilities.supportsResponseSchema, None якщо поля немає; OpenRouter — 'structured_outputs' у supported_parameters, None без списку; Anthropic — capabilities.structured_outputs.supported; OpenAI і local — None). Для Anthropic context_tokens/max_output_tokens — max_input_tokens/max_tokens каталогу, для OpenAI — None; tariff для обох — лише ручний snapshot, бо каталоги цін не дають (DIRECT-PROVIDERS). venice.catalog_models повертає всі онлайн-текстові моделі (offline виключено); validate_model на виклику не змінено й досі вимагає uncensored=true для Venice. static/model-picker.js замінює datalist у формі ролі та віджеті підключення: рядок вибраної моделі, пошук, «Лише Uncensored», «Приватність» (типово «Private і вище»; неактивний для провайдерів без рівня приватності), «JSON Schema», сортована таблиця, лічильник «Показано N з M»; ручний ID поза каталогом зберігається з позначкою «немає в каталозі». providers/schema_support.py::schema_mismatch: PUT /api/stories/{id}/settings і PUT …/settings/shared-provider відхиляють збереження з HTTP 400 «Модель не підтримує JSON Schema…», якщо response_mode=json_schema, провайдер venice/openrouter/anthropic і каталог каже, що моделі бракує підтримки; збій каталогу чи невідома підтримка збереження дозволяють; перевірка йде до будь-якого запису в БД. Клієнтський picker застосовує те саме правило: у режимі json_schema неактивні лише рядки з supports_schema=false; рядки з невідомою підтримкою вибираються й зберігаються з підказкою models.schema_unknown. formatPrice показує додатну ставку менше 0.01 як «<0.01», а не «0». Поки форма заблокована збереженням (modelInput.disabled), рядки списку не змінюють модель. Подія change поля моделі (вибір рядка або введений ID) з preferredMode(model, response_mode) = 'json_schema' за supports_schema === true встановлює response_mode і надсилає його change; програмне заповнення форми подій не надсилає, а picker окремої моделі письменника монтується з autoSchema: false (MODEL-005-S04).

Завантажений каталог SHALL зберігатися на рівні модуля `model-picker.js` (`loadedCatalogs`) за точною identity «provider + base_url без кінцевого `/`» до перезавантаження сторінки. Будь-який picker сторінки, зокрема перебудований після збереження форми ролі чи підключення, читає каталог своєї поточної identity; `clear()` при зміні провайдера чи адреси лише перечитує каталог нової identity. `setModels` після запису розсилає подію `model-catalog-loaded` з identity; кожен змонтований picker тієї ж identity перемальовується й повідомляє залежних (`model-catalog-changed`), тож відкрита форма іншої ролі з тим самим провайдером і адресою одразу показує тариф, ліміти й варіанти Reasoning; від’єднаний picker перестає слухати подію. Відповідь discovery, що прийшла після зміни identity, не записується. Раніше каталог жив у кожному picker окремо, і після «Зберегти» перебудована форма показувала «Тариф невідомий» для моделі, тариф якої щойно був видний. Обмеження: каталог не переживає перезавантаження сторінки; ключ провайдера в identity не входить, бо каталог і тарифи від нього не залежать.

Role forms і shared connection widget SHALL показувати ставку/одиниці/caps у списку та під Model ID після явного завантаження моделей. До цього, для довільного ID, Local/Codex без ціни — явна невідомість. UI identity — exact model ID/provider/baseURL; source від іншого provider/URL чи stale async response не підписує іншу модель. Select/reset/UA/EN не переписують token limits або авторські поля; тариф не є гарантією фактичної ціни майбутнього виклику.

Venice gateway SHALL перевіряти known context/output caps каталогу перед accounting/send, зберігаючи online/uncensored/schema policy. OpenRouter перевіряє known context_length/top_provider.max_completion_tokens; відсутній ID/окремий cap у успішному каталозі лишається unknown, без заяви про перевіреність; HTTP/transport failure cloud каталогу завершує спробу до completion POST із safe причиною. Для local нестандартний catalog не стає новою обов’язковою умовою генерації. До context cap порівнюється сума оцінки frozen input_tokens за фактичним body та вихідного резерву max_completion_tokens/max_tokens; configured context_tokens є верхньою межею ролі, а не обсягом запиту. Сам по собі завеликий configured window не блокує запит, який вміщується в cap моделі; output cap перевіряється окремо; перевищення повертає configuration без POST, без прихованого зменшення/зміни налаштувань чи retry. Серверне вікно входу додатково захищено чинними context/token guards.

#### Scenario: MODEL-METADATA-S01 — Одиниці й авторитет тарифу
GIVEN каталог або cached official/manual тариф моделі
WHEN автор отримує список моделей
THEN API SHALL повертати точні USD/1M і request rate з source/часом; чинний cache та expired manual мають визначений пріоритет, malformed/missing ставки і caps лишаються unknown без0/unlimited.

#### Scenario: MODEL-METADATA-S02 — Відмова до POST за known caps
GIVEN сума оцінки frozen input і резерву відповіді або сам вихідний резерв перевищує відомий cap Venice або OpenRouter
WHEN готується cloud generation
THEN SHALL повернути safe configuration із допустимим лімітом без POST, без зміни body/settings; успішний каталог без окремих caps зберігає unknown; відмова cloud каталогу не запускає completion, budget guard перед POST лишається чинним.

#### Scenario: MODEL-METADATA-S03 — Ставка вибраної моделі
GIVEN завантажений каталог у role/shared connection form
WHEN автор обирає модель, змінює provider/URL або UA/EN
THEN ставка/caps SHALL відповідати exact identity, unknown/expired позначено, stale async response не приписує ціну іншій моделі; ліміти/dirty значення не змінюються.

<a id="model-metadata-s05"></a>
#### Scenario: MODEL-METADATA-S05 — Тариф після збереження ролі
- GIVEN автор отримав список моделей і вибрав модель із відомим тарифом
- WHEN натискає «Зберегти» і форма ролі перебудовується
- THEN під моделлю лишається той самий тариф, а не «Тариф невідомий».
- AND відкрита форма іншої ролі з тим самим провайдером, адресою й моделлю показує цей тариф без власного запиту списку.



#### Scenario: MODEL-METADATA-S04 — Задане вікно не є обсягом запиту
- GIVEN configured context262144, model context cap256000, оцінка входу101778 і резерв8192
- WHEN виконується preflight
- THEN SHALL дозволити completion POST без зміни body/settings, бо109970 вкладається в cap
- AND сума на самій межі дозволена, справжнє перевищення відхиляється; відсутні caps у успішному каталозі лишаються unknown, Venice availability guard незмінний.


