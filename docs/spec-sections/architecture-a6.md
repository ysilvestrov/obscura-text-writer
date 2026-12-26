### A6. Пам’ять та редактура

`generation/editor_output.py` розпізнає вузько визначену зовнішню JSON-обгортку й суворо перевіряє дублікати ключів/нечислові константи перед CopyEdits. `StageAttempt.context.editor_warnings` фіксує зняття обгортки навіть за подальшої помилки схеми; worker переносить їх у run.warning і context_warning. `editor_failure` зберігає category/message без відлуння модельних значень; stage.error/run.error містять цю довірену причину. Промпт вимагає перевіряти всі фрагменти, не задає мінімальну кількість замін; це не доводить повноти мовної редактури.

Контракти промптів живуть у незалежному `prompt_contracts.py`; `generation/prompts.py` вибирає вбудовані тексти. Optional `VersionRef.prompt_contract` читається зі старих JSON як null, без зміни blobs або SQL2. `configure_prompts` призначає нові тексти й створює нову версію після `confirm_prompt_contract` / окремого `confirm_prepare_prompt_contract`; storage перевіряє контракт у write-транзакції налаштувань, а readiness і make_context повторюють перевірку перед використанням.

Спільний контракт `CopyEdits`, guards та перевірки пропозиції/цілі — у незалежному `copyediting.py`; generation/copyediting.py лишає compatibility exports. `generation/copyedit_review.py` працює через публічний Repository, а `storage/copyedit_store.py` виконує атомарний CAS і публікацію. Storage не імпортує generation. Валідована пропозиція у `StageAttempt.context.copyedit_proposal` містить protocol_version=1 для модельних patches або protocol_version=2 для програмного diff, draft_id і proposal; SHA-256 канонічного JSON є fingerprint. `copyedit_decisions` зберігає ID, час, auto/manual, selected_indices, result_version_id, head_revision і мовні попередження зібраного результату. Початковий сирий partial не змінюється. Невдалий CAS може залишити незмінну неопубліковану версію; голови й журнал рішень не змінюються.

API: GET `/api/scenes/{scene_id}/copyedits` перелічує валідовані пропозиції; GET `/api/scenes/{scene_id}/copyedits/{attempt_id}` повертає original/edits/preview, рішення, proposal_fingerprint, expected_revision, can_apply/reason. POST за тим самим шляхом приймає expected_revision/proposal_fingerprint/selected_indices. Перед публікацією повний набір, підмножина, snapshot, власність та ціль повторно перевіряються в storage write-транзакції. GET `/api/versions/{id}/language-warnings` аналізує лише збережені draft/edited/manual і повертає version_id/sha256/stale/suite_hash/warnings. UI показує пропозиції як текст із прапорцями й не замінює dirty/saving буфер після асинхронної відповіді.

`MemorySnapshot`: facts, character_states, open_threads, timeline; запис має text, source_version_id, quote; `source_prose_ids` — точний список обраної прози в хронології. Перед першою сценою попередня пам’ять порожня, перед наступними потрібні попередні вибрані тексти й актуальний останній snapshot. Повний snapshot від моделі має буквально зберігати попередні записи.

R-06a/b: `memory/journal.py` читає legacy snapshot і версійований журнал
schema_version=2 через `load_memory`; legacy bytes не переписуються. Канонічні
events мають стабільні claim/event IDs, operation/category/text/scope/source/quote.
Чистий replay відхиляє повтори, невідомі/закриті targets, зміну category/scope,
незмінних facts/timeline та порядок джерел. `journal_before` перевіряє точний
поточний префікс і цитати; сумісний `memory_before` повертає legacy active view.
Записи автора без цитати (`quote=None`) у legacy view відсутні, бо legacy-форма
вимагає цитату; повний журнал і каталоги v3/v4 їх містять.
Поле `supporting_quotes` (≤2) перевіряється в `validate_memory_journal`
і `normalize_manual_memory` так само, як `quote`; ключ дубліката add у ручному
збереженні містить його, а канонічний `event_id` update/retire теж його враховує.
Нові результати генерації й ручного збереження завжди v2. Наявні v1 файли не
переписуються; ці JSON-доповнення самі не потребують SQL-міграції. Stable IDs детерміновані від
джерела/операції, legacy-конвертація не об’єднує суперечливі старі твердження.

`memory/projection.py` передає brief/draft/prose-edit facts/timeline й
активні open_threads, крім claims, які автор вимкнув для цієї межі сцен за MEMORY-FORWARD. Стани додатково відбираються за scene.character_ids плюс загальні.
Порожній cast включає всі стани, legacy-стани загальні. Закриття лінії без парного
факту-розв’язки (v2/v3 і ручні закриття) видиме в хронології; закриття v4 чи v5, для якого
в журналі є `facts` `add` з `resolves_claim_id` цієї лінії, показується лише як факт-розв’язка
і в хронології не дублюється. Retired/superseded стани не видаються за чинні.
`project_memory(journal, character_ids, source_scene_numbers, *, hidden_claim_ids=(),
forwarded_claim_ids=(), tracked=(), names=None)` (`projection_version=memory-uk-v3`)
першою виводить для кожного персонажа з `tracked` (контекст письменника
передають `book/protagonists.scene_tracked` сцени — протагоністів її арок, не лише складу сцени) секцію
«ЯДРО СТАНУ — <ім’я з names>» (без імені картки — нейтральне «протагоніст», технічний ID у
літературну секцію не потрапляє; відстежується лише протагоніст): рядки `мітка: значення` з `core.SLOTS[*].label_uk` за
порядком реєстру, без порожніх і прихованих слотів. Запис `source_kind='author'` з
`quote=None` має суфікс « (читачеві невідомо: якщо знадобиться, введи в тексті як нове)»
скрізь, де його виведено (`projection.reader_unknown`): у ядрі й у звичайних секціях, зокрема
атмосферний стан, на який за `unknown` перейшов такий запис слота (він лишається `author` без
цитати). Усунене відхилення: після `unknown` невідомий читачеві запис автора потрапляв у
«ПОТОЧНІ СТАНИ» без суфікса й читався письменником як уже введений факт.
Секцію без рядків не виводять. Стани зі слотом відстежуваного персонажа не повторюються
в «ПОТОЧНИХ СТАНАХ»; стани зі слотом персонажа поза `tracked` лишаються звичайними
станами з підписом «— <ім’я> · <мітка>: <значення>» (без імені картки — «— <мітка>: <значення>»,
[MEMORY-SELECT-S10](MEMORY-SELECT.md#memory-select-s10)). `memory_metrics` додатково фіксує `core_line_count`, а `hidden_claim_count`
рахує фактично приховані claims (з урахуванням І5). IDs і цитати не
додаються до літературної секції, власний текст твердження не змінюється.
ContextBundle.memory_metrics фіксує версію проєкції, journal/projection chars,
кількість подій/чинних claims, виключених станів та hidden_claim_count; defaults сумісні зі старими
спробами. Загальний бюджет перевіряється після проєкції, overflow повідомляє
її внесок. Немає прихованого summary або гарантії сталого розміру timeline.
Усунуте відхилення: сирий JSON пам’яті з цитатами/UUID у літературному запиті.

MemoryOperation має action/category/nullable claim_id/text/character_ids/evidence_id.
Add створює новий claim; update замінює його чинний текст, retire фіксує причину
закриття. Retired claim не оновлюється повторно. Scope для нових станів обмежений
character_ids сцени, невідомі прив’язки лишаються загальними; scope існуючого
claim незмінний. Порожній набір операцій дозволений і теж фіксує оброблену прозу.
Каталог моделі містить лише активні ID/category/text/scope; повний previous
journal, expected source IDs і allowed scope зберігаються у fragments спроби.
`build_context` визначає wire через `validate_role_prompt` і `memory_wire_version`
(стандартний промпт — 5, власний — `prompt_contract.schema_version`, а пройти preflight може
лише `/4`) та записує `fragments['memory_wire_version']` (`'5'` чи `'4'`), `memory_schema_bounds` і
`memory_tracked`; каталог — `memory_catalog_v4` (`memory-catalog-v4`, MEMORY-002).
ID незмінних claims моделі не передаються. `execute_stage` передає wire і captured межі
у parser, а `generation_request` у `json_schema` бере для v5 і v4 динамічну схему свого wire з
`memory_schema_bounds`. Збережені спроби wire v3 (динамічна схема v3 або статична
`MemoryWireV3` без меж) і v2 (`MemoryOperations`) розбираються своїми parsers; спроба,
контекст якої захоплено до wire v3 (без ключа), розбирається як v2. Переносимий профіль
ролей зберігає контракт власного промпту пам’яті; імпорт приймає `/5` і `/4`.
Офлайн-повтор `scripts/memory_replay.py` (`memory/replay.py`) — засіб розробника: відкриває базу лише
`mode=ro` через `storage/replay_source.py` (`readonly_database`; модуль `memory` не виконує SQL сам),
не звертається до мережі й нічого не пише; друкує лише лічильники та коди порушень (без прози,
текстів відповідей, ID claim/персонажів, назв творів і шляхів). Для кожної збереженої спроби `memory`
(`evidence_delta`, стани completed/failed) відповідь перевіряється чинним валідатором за wire спроби
(`as_is`). Replay знімає рівно одну повну зовнішню огорожу ```/''' або пару лапок навколо JSON-об’єкта
перед обома варіантами й рахує такі відповіді в `wrapped`; застосунковий парсер так само знімає підтримувану зовнішню обгортку перед перевіркою wire v2 або v3. Лічильник
`fixed_by_v3` — відповіді, що падають як є, але проходять як v3; `bad_context` (пошкоджені
context/settings/fragments) пропускається. Для відповідей wire v2 додатково `as_v3` — та сама відповідь, прочитана як v3 (`v2_as_v3`:
групування за категорією, розбиття `evidence_id` на `evidence_ids`, відкидання `character_ids` в update/retire,
категорія відомого claim для update/retire береться з каталогу сервера, як у v3, а відсутній scope add
стає `[]`, як у v2); відповідь або операція, яку не можна перекласти, дає `as_v3=fail` з кодом
`unmappable`. Спроби без `partial`, прози чи меж (`expected_source_prose_ids`) рахуються окремими
лічильниками `skipped` і не зупиняють повтор. Результат — показник формату, а не семантики.
Вбудований текст — `memory_delta_{uk,en}_v5.txt` (масиви рішень `core` і `threads`, один список
`add` з `category` і `entity_ids`, `change`; `unknown` лише з причиною; `introduced` лише для слотів
«читачеві невідомо»; лінія закривається тільки доказом розв’язки, зокрема непрямої, і ніколи через
відсутність персонажа); файли вбудованого промпту v4 видалено, тексти v2 і v3 лишаються в пакеті без
використання як стандартних.
Нові докази — тільки поточна проза, а не плани/картки. Фрагменти — фізичні
непорожні рядки f000001 із точними позиціями; чистий алгоритм у `evidence.py`,
`generation/evidence.py` сумісно re-export. Модель не переписує старі цитати.
Поточний delta/parser/validation спираються на captured bytes; зміна heads/cast
під час виклику дає alternative. Сирий output лишається в partial. Точний доказ
не доводить семантичну правильність висновку. Усунуте відхилення: лише накопичення
суперечливих станів без update/retire.

Єдиний memory_mode — evidence_delta. Збережений explicit snapshot та legacy payload
без поля читаються як evidence_delta (PROMPT-CONTRACT-S05), тож нові виклики snapshot
не створюють; збережені snapshot-журнали читаються як раніше. Валідний старий
MemoryDelta з чотирма масивами add-only лише під wire v2; під стандартним промптом (wire v5)
і під власним `/4` (wire v4) така відповідь відхиляється кодом `wire_version`. Структурована schema
нового виклику — динамічна схема v5 (`memory_wire_v5_schema`), для власного `/4` — динамічна схема v4. Custom prompts не переписуються. JSON із дублікатами полів і порожні докази відхиляються.

Ручний memory API використовує `save_scene_memory`: captured префікс, ревізія,
незмінний журнал попередніх сцен і докази поточного suffix, серверні IDs нових
подій, нова immutable версія та R-05 snapshot. Repository.set_head повторює
freshness і CAS у write-транзакції. Fsck через чисті memory-моделі перевіряє
структуру, source ownership/quote й captured історичний порядок; не порівнює
історичні snapshots із новими heads. `IntegrityReport.limitations` описує
неперевірений історичний порядок legacy без snapshot, не називаючи його
пошкодженням. Backup/restore зберігають змішані v1/v2 bytes і хеші без конвертації.

Точкова редактура (`CopyEdits`): до 80 правок; original 1–160 символів, replacement до 240; категорії grammar/spelling/punctuation/wording. Якір має рівно один збіг у вказаному фрагменті, правки не перетинаються і не містять переносів рядка. Розмір replacement ≤max(24, 3×довжина original); сума max(original,replacement) ≤35% тексту. Перевіряється послідовність чисел і заперечень у кожній правці й у цілому результаті, який не може бути порожнім. Це не перевірка всіх імен, фактів або художнього голосу. Режим prose повертає повну редакцію й не має цих обмежень patches. Прийнята edited-версія містить зібрану прозу, а не JSON правок.

Ручна пам’ять спочатку перевіряє ревізію (409), потім поточні джерела та цитати. UI розрізняє поточний та історичний буфер: для завдання, чернетки, прози й пам’яті лише чистий поточний буфер автоматично переходить на нову голову після refresh; dirty/saving/історичний зберігає введений текст. versions.js використовує show/loadBuffer з перевіркою bufferEpoch після GET, тому текст і ревізія переходять разом; план і пропозиція структури не підпадають під цей автоматичний перехід.

