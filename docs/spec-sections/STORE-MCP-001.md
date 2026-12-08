<a id="store-mcp-001"></a>
### Requirement: STORE-MCP-001 — Міст MCP «з коробки» в пакеті Store

Пакет видання `store` SHALL містити міст MCP і давати чат-клієнту шлях до нього, що переживає оновлення пакета, а сам міст SHALL знаходити Obscura без ручної адреси й запускати її, коли вона не запущена (рішення власника 15.11.2026, [#119](https://github.com/ysilvestrov/obscura-text-writer/issues/119); специфікація зміни `docs/superpowers/specs/2026-11/2026-11-15-store-mcp-out-of-box-design.md`).

Вибір режиму — `bridge.connection_for`: з `--url` міст працює лише за цією адресою; заморожений міст (пакет) без `--url` або будь-який міст із `--data-dir` (`src/storygen/mcp/launch.py`, `Connection`) працює з текою творів (типово `default_data_dir()`, `%USERPROFILE%\Obscura`); міст робочої копії без обох аргументів лишається на `http://127.0.0.1:8760`, бо `storygen` робочої копії обслуговує `./data` на цьому порту й запису не пише, а пошук у `%USERPROFILE%\Obscura` запустив би другу Obscura над іншою бібліотекою. У режимі теки творів міст MUST NOT нічого шукати чи запускати до першого виклику інструмента: список інструментів чат отримує без Obscura. Перший виклик бере адресу із запису `server.json` через `desktop.running_server` (запис дійсний, лише якщо сервер за ним відповідає тим самим `instance_id`). Без дійсного запису міст MUST запустити Obscura один раз — і один раз за кількох одночасних викликів (замок) — та чекати запису до 30 с з кроком 0,25 с. Запуск: замороженим мостом — сусідній `Obscura.exe`, у робочій копії — `python -m storygen.desktop`; завжди з `--no-browser --data-dir <тека>`, стандартні потоки на `DEVNULL`, на Windows `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP` і спершу `CREATE_BREAKAWAY_FROM_JOB` (якщо завдання клієнта його забороняє, — без нього). Запущена так Obscura живе далі у треї й завершується лише автором, а не разом із мостом. Якщо запис не з’явився, виклик MUST завершитися помилкою інструмента з людським текстом «Obscura не запустилася за 30 с. Відкрийте Obscura з меню «Пуск» і повторіть запит; …» без трасування. Відмову з’єднання (`httpx.ConnectError`: запит до Obscura не дійшов) міст MUST повторити один раз після нового пошуку чи запуску; іншу помилку транспорту MUST NOT повторювати, бо запит міг дійти. Посилання (`open_ghost_mode`, `next_steps`, `download_url`) будуються на поточній адресі. З `--url` міст працює лише за цією адресою, як раніше: нічого не шукає й не запускає, а не-loopback адреса зупиняє його на старті.

Збирання (PACKAGING-001) SHALL заморожувати міст окремим консольним виконуваним файлом `obscura-mcp.exe` (`packaging.bridge_pyinstaller_args`, `--onedir`, власна тека вмісту `_mcp`, щоб не ділити `_internal` з `Obscura.exe`; виключені лише тестові модулі) і класти його поруч з `Obscura.exe`; головний файл і далі виключає `storygen.mcp` і `mcp`. Extra `mcp` входить у `EXTRAS`, тож його компоненти мають ліцензійні повідомлення. Файли середовища `vendor_runtime_files` збирання кладе й у `_mcp`. Збирання MUST зупинятися, якщо скопійований міст не відповідає кодом 0 на `--help` (з назвою `storygen-mcp`) і на `--self-check` (створює HTTP-клієнт, як перший виклик інструмента, і друкує `storygen-mcp: ok`): самої довідки замало, бо відсутній файл середовища видно лише під час створення TLS-контексту `httpx` (виявлено живим запуском замороженого моста 15.11.2026). Власний текст моста (довідку й помилки) міст MUST писати в UTF-8: клієнт читає його через труби, які Windows відкриває в кодовій сторінці ANSI, і українська довідка інакше обривала б міст (виявлено пробним збиранням 15.11.2026). Маніфест MSIX (`appx_manifest`) SHALL оголошувати псевдонім виконання `obscura-mcp.exe` (`uap3:Extension Category="windows.appExecutionAlias"`, `desktop:ExecutionAlias`), тож у конфігурації клієнта стоїть просто `obscura-mcp.exe`, а не шлях до теки пакета, що змінюється з кожним оновленням.

Відмову межі видання міст SHALL перетворювати на підказку про платну версію (`src/storygen/mcp/edition.py::edition_refusal`): тексти `NO_LONG_PROSE`, `READ_ONLY`, `READ_ONLY_SERIES` і відмови проби `TRIAL_USED`, `TRIAL_SERIES_FULL`, `TRIAL_IN_SERIES`, `TRIAL_BOOK_ALONE`, `TRIAL_BIBLE_USED` (`book/guard.py`) звіряються точно, а `EDITION_LIMIT` (`rating/guard.py`) — регулярним виразом, зібраним із самої константи (кожна підстановка — `.+?`, решта екранована, якорі). Звіряється `detail_original` відповіді (без нього — `detail`) для 400, 403, 409 і 422 без префікса «Некоректні дані: », який додають обробник `ValueError` і middleware довгої прози; так само звіряється причина неготовності в перегляді й відмові `start_run` (готовність відповідає 200). Підказка містить вихідну відмову, пояснення українською й англійською разом (довга проза, серії, сцени без обмеження рейтингу) і `waitlist_url`, який міст читає з `GET /api/app-info` з кожною такою відмовою разом зі станом проби (порожній — без посилання; речення про пробу — [LONG-PROSE-TRIAL](LONG-PROSE-TRIAL.md#long-prose-trial)-S06). Будь-яка інша відмова лишається без змін. Міст SHALL мати MCP prompt `start_story(idea)`: задум → `create_story(writing_mode="chat")` → `get_templates` → `import_plan_and_characters` → сцени (`get_scene_context`, `save_draft`) → `next_steps` і пропозиція відкрити твір у вікні Obscura; `INSTRUCTIONS` радить те саме посилання. Форма нового твору в бібліотеці SHALL типово вибирати режим `obscura` в усіх виданнях (рішення власника 19.11.2026: твір, створений в Obscura, пишуть моделі Obscura; раніше видання `store` вибирало `chat`); твір, створений чатом, типово має `chat`.

Бібліотека SHALL мати блок «Підключити до Claude» (`library.html`, `static/claude-connect.js`; у виданні `store` розгорнутий; від ширини 768 px стоїть в одному рядку з блоком «Підключити до Codex», на вужчому екрані — під ним) з фіксованими діями `routes_connect.py` над чистим модулем `src/storygen/claude_connect.py`. Команда моста (`bridge_command`):
- пакет — повний шлях псевдоніма `%LOCALAPPDATA%\Microsoft\WindowsApps\obscura-mcp.exe` (для Claude Code — `obscura-mcp.exe`);
- заморожена збірка без псевдоніма — сусідній `obscura-mcp.exe`;
- робоча копія — `storygen-mcp.exe` поруч з інтерпретатором з `--data-dir`, якщо сервер запущено `storygen-desktop` (його `instance_id` у `server.json`), інакше з `--url` поточної адреси.

Нетипова тека творів додає `--data-dir`.
- `POST /api/connect/claude-desktop` знаходить конфігурацію (`find_desktop_config`). Порядок вибору:
  - Claude зі Store (`%LOCALAPPDATA%\Packages\Claude_*` і `%LOCALAPPDATA%\Claude-Data\claude_*\claude_desktop_config.json`);
  - інсталятор (`%LOCALAPPDATA%\AnthropicClaude` і `%APPDATA%\Claude\claude_desktop_config.json`);
  - обидва — новіший серед наявних файлів.

  Маршрут SHALL дописати чи оновити лише `mcpServers.obscura`, зберігши решту ключів і їхній порядок. Перед кожним записом, що змінює файл, робиться копія `claude_desktop_config.json.obscura-backup`; запис атомарний і перечитується. Файл із BOM, некоректний JSON, корінь не-об’єкт чи `mcpServers` не-об’єкт MUST NOT змінюватися (422 зі шляхом і запасним шляхом), а відсутній файл дає 404 «Файла налаштувань Claude Desktop немає: запустіть Claude Desktop хоч раз і повторіть» із запасним шляхом. Інтерфейс каже, у який файл записано, і MUST NOT називати Claude Desktop підключеним.
- `POST /api/connect/claude-desktop/bundle` збирає `.mcpb` (manifest 0.3, `server.type: binary`, `entry_point: server/obscura-mcp.exe` — копія запускача моста, `mcp_config` — та сама команда, `compatibility.platforms: [win32]`, версія застосунку) у `<тека творів>/claude/obscura.mcpb` і відкриває теку.
- `POST /api/connect/claude-code` знаходить `claude` на `PATH` або в `%USERPROFILE%\.local\bin` і виконує `claude mcp remove --scope user obscura`, `add --scope user obscura -- <команда>`, `get obscura`. «Підключено» показується лише за кодом 0 `get` з командою у виводі. Інакше показується команда з кнопкою «Копіювати».

  Далі той самий маршрут підключає скіли (S15). Він копіює маркетплейс (`skill_bundles.marketplace_source`: тека `claude\` поруч із замороженим exe або `integrations/claude` робочої копії) у сталу теку `<тека творів>\claude\marketplace` (`sync_marketplace`, S14). Потім виконує `claude plugin marketplace list --json`: маркетплейс `obscura` з іншим шляхом → `marketplace remove obscura` і `add`; відсутній → `marketplace add <тека> --scope user`; той самий шлях (без урахування регістру) → нічого. Насамкінець — `claude plugin install obscura@obscura --scope user`. Відповідь має `skills` (код 0 усіх кроків) і `plugin_commands` для копіювання. Чужа тека дає `conflict: <шлях>` без змін, відсутній плагін — `reason: no_plugin`, помилка копіювання — `reason: copy_failed`. Збій будь-якого кроку, не-JSON чи тайм-аут дає `skills: false`, а не виняток.
- `POST /api/connect/claude-desktop/skills` пише по одному `<скіл>.zip` (`write_desktop_skills`, `skill_bundles.desktop_zip`) у `<тека творів>\claude\skills`. Кожен архів пишеться в унікальний тимчасовий файл, читається назад (відкривається, проходить перевірку CRC, містить `<скіл>/SKILL.md`) і лише тоді замінює `<скіл>.zip`. Перезаписуються лише ці файли, інші в теці не чіпаються. Маршрут відкриває теку й показує кроки завантаження в Claude: Settings → Capabilities → Code execution and file creation; Customize → Skills → «+» → Create skill → Upload a skill. Без плагіна поруч маршрут повертає 409 «Скілів Obscura немає поруч із цією збіркою».
- `POST /api/connect/claude-desktop/restart` (кнопка «Перезапустити Claude зараз» із попередженням про відкриту розмову й підтвердженням) закриває лише процеси `claude.exe` з шляхом у теці пакета Claude (`WindowsApps\Claude_…__…`) чи `%LOCALAPPDATA%\AnthropicClaude`. Процеси Claude Code MUST NOT зупинятися. Після цього маршрут запускає Claude Desktop знову: псевдонім `claude-desktop.exe`, інакше `explorer.exe shell:AppsFolder\<PackageFamilyName>!<AppId>` з маніфесту пакета, для інсталятора — його `claude.exe`. «Перезапущу сам» пояснює вихід через значок Claude у треї.

Стала копія маркетплейсу належить Obscura лише з позначкою `obscura-version.txt` (версія застосунку). Наявну теку без позначки Obscura MUST NOT змінювати (`MarketplaceConflict`). Копія збирається в тимчасовій теці поруч і замінює стару перейменуванням: тимчасово заблоковане перейменування повторюється до 10 разів по 0,2 с. За збою до заміни стара копія лишається на місці; якщо заміна обірвалася між двома перейменуваннями (аварійне завершення, невдалий відкат), наступна синхронізація чи старт повертає стару копію з `marketplace.old` і прибирає тимчасові теки (`_recover`). Видаляються лише теки, які створила сама Obscura: тимчасова тека має позначку `.obscura-temp` до останнього перейменування, а `marketplace.old` без позначки версії вважається чужою (`MarketplaceConflict`, нічого не змінюється). Синхронізації в одному процесі виконуються по черзі (замок), тож фонове оновлення на старті й кнопка не заважають одна одній. Копіюються лише `.claude-plugin/` і `obscura/{.claude-plugin,shared,skills}/`, без `tools/` і `evals/`. Claude Code читає плагін локального маркетплейсу з місця (`readFromFolder`, проба П5 специфікації зміни `2026-11-17-store-release-design.md`), тож старт Obscura (`desktop._refresh_skills`, фоновий потік `obscura-skills` після запису `server.json`) лише оновлює наявну копію до версії застосунку (`refresh_marketplace`). Старт `claude` не викликає й нової копії не створює, а збій лише пише в журнал.

Процеси запускаються лише з фіксованими argv, без оболонки й без даних запиту. Запит моста (`X-Obscura-Client: mcp`) до `/api/connect/` MUST отримувати 403 «Підключення до Claude виконує лише автор в Obscura», як і POST з іншого походження. Ключі в конфігурацію Claude і `.mcpb` не потрапляють.

<a id="store-mcp-s01"></a>
#### Scenario: STORE-MCP-S01 — Пошук запущеної Obscura за записом
- GIVEN Obscura теки творів запущена на будь-якому порту
- WHEN чат викликає інструмент мостом без `--url`
- THEN запит іде на адресу із запису `server.json`, і Obscura не запускається вдруге
- AND до першого виклику міст нічого не шукає, з `--url` — ніколи не шукає й не запускає, а міст робочої копії без аргументів звертається до `http://127.0.0.1:8760`.

<a id="store-mcp-s02"></a>
#### Scenario: STORE-MCP-S02 — Тихий запуск один раз
- GIVEN Obscura не запущена
- WHEN чат викликає один чи кілька інструментів одночасно
- THEN міст запускає Obscura один раз (сусідній `Obscura.exe` або `python -m storygen.desktop`) з `--no-browser --data-dir`, без стандартних потоків і від’єднаною від процесу моста, та чекає запису
- AND якщо завдання клієнта забороняє вихід з нього, запуск повторюється без `CREATE_BREAKAWAY_FROM_JOB`.

<a id="store-mcp-s03"></a>
#### Scenario: STORE-MCP-S03 — Людська помилка й повторний пошук
- GIVEN Obscura не відповіла за 30 с або зупинилася після того, як міст її знайшов
- WHEN чат викликає інструмент
- THEN без відповіді чат отримує помилку інструмента з порадою відкрити Obscura з меню «Пуск», без трасування
- AND на відмову з’єднання міст один раз шукає Obscura знову й повторює запит, а обірвану відповідь не повторює.

<a id="store-mcp-s04"></a>
#### Scenario: STORE-MCP-S04 — Міст у пакеті й псевдонім
- GIVEN збирання видання `store`
- WHEN воно завершується
- THEN поруч з `Obscura.exe` лежать консольний `obscura-mcp.exe` і `_mcp/`, міст відповідає на `--help` і `--self-check`, повідомлення містять `mcp`, а маніфест оголошує псевдонім `obscura-mcp.exe`
- AND установлений підписаний пакет запускає міст за псевдонімом, і перший виклик з Claude Code піднімає Obscura у трей без вікна консолі й браузера (ручна процедура).

<a id="store-mcp-s05"></a>
#### Scenario: STORE-MCP-S05 — Межа видання в чаті з посиланням
- GIVEN збірка `store` і запит моста, на який Obscura відповідає відмовою межі видання
- WHEN чат викликає інструмент
- THEN помилка інструмента містить вихідну відмову, пояснення платної версії українською й англійською та `waitlist_url` (порожній — без посилання)
- AND те саме стається з відмовою справжнього сервера з префіксом «Некоректні дані: » і з причиною неготовності `start_run`
- AND іншу відмову, зокрема обрізаний текст межі, міст лишає без змін, а `app-info` читає з кожною відмовою межі (стан проби, LONG-PROSE-TRIAL).

<a id="store-mcp-s06"></a>
#### Scenario: STORE-MCP-S06 — Почати історію
- GIVEN підключений чат-клієнт
- WHEN він бере prompt `start_story` з задумом
- THEN текст починається задумом автора, а далі йде скіл `start-story` з плагіна поруч (шляхи плагіна замінено викликами `get_guide`)
- AND без плагіна текст веде коротким шляхом від `create_story` через шаблони, імпорт і `save_draft` до `next_steps` і вікна Obscura, порожній задум просить спитати людину, а `INSTRUCTIONS` радять посилання `next_steps`.

<a id="store-mcp-s07"></a>
#### Scenario: STORE-MCP-S07 — Режим «пише Obscura» за замовчуванням у формі бібліотеки
- GIVEN бібліотека
- WHEN її відкривають у виданні `store` або в будь-якому іншому виданні
- THEN у формі нового твору вибрано «пише Obscura».

<a id="store-mcp-s08"></a>
#### Scenario: STORE-MCP-S08 — Запис у конфігурацію Claude Desktop
- GIVEN Claude Desktop зі Store, з інсталятора або обидва
- WHEN автор натискає «Підключити Claude Desktop»
- THEN у вибраний файл додано чи оновлено лише `mcpServers.obscura` з копією поруч, а інтерфейс називає файл і пропонує два способи перезапуску
- AND некоректний файл не змінюється, а відсутній дає запасний шлях.

<a id="store-mcp-s09"></a>
#### Scenario: STORE-MCP-S09 — Запасний `.mcpb`
- GIVEN файла конфігурації немає, він некоректний або автор вибрав «Інший спосіб»
- WHEN автор готує файл розширення
- THEN у теці творів з’являється `claude/obscura.mcpb` із маніфестом 0.3 і командою моста
- AND інтерфейс показує кроки Settings → Desktop app → Extensions.

<a id="store-mcp-s10"></a>
#### Scenario: STORE-MCP-S10 — Claude Code
- GIVEN автор натискає «Підключити Claude Code»
- WHEN `claude` знайдено
- THEN виконуються `remove`, `add --scope user obscura -- <команда>` і `get`, а «підключено» показується лише після підтвердження `get`
- AND без `claude` чи без підтвердження показується команда з кнопкою «Копіювати».

<a id="store-mcp-s11"></a>
#### Scenario: STORE-MCP-S11 — Перезапуск лише Claude Desktop і заборона мосту
- GIVEN запущені Claude Desktop і Claude Code
- WHEN автор підтверджує «Перезапустити Claude зараз»
- THEN закриваються й запускаються знову лише процеси Claude Desktop
- AND запит моста чи іншого походження до маршрутів підключення отримує 403, і жодна дія не виконується.

<a id="store-mcp-s12"></a>
#### Scenario: STORE-MCP-S12 — Конфігурація Codex без втрати налаштувань
- GIVEN явно визначений користувацький профіль Codex і команда локального моста
- WHEN конфігуратор зберігає запис mcp_servers.obscura
- THEN новий файл створюється без копії відсутнього файла, а наявний зберігається в унікальній байтовій копії поруч
- AND змінюються лише command, args, enabled=true й конфліктні HTTP-поля запису obscura, інші сервери, політики та коментарі зберігаються
- AND рівнозначний запис не переписується, некоректний TOML/не-таблиця не змінюється, а конкурентна зміна до фінальної звірки відхиляє запис
- AND стан підтверджує лише прочитаний файл, не живе підключення клієнта.
- AND копія read-only оригіналу SHALL містити точно його байти, включно з допустимим порожнім оригіналом; неповну копію не підтверджують: копію пишуть через уже відкритий ексклюзивний дескриптор після застосування прав; невдалий власний артефакт прибирають без вилучення файла, який існував до операції.

#### Scenario: STORE-MCP-S13 — Авторські маршрути Codex
- GIVEN локальний авторський запит до /api/connect/codex або /api/connect/codex/skills
- WHEN автор зберігає MCP-конфігурацію чи встановлює скіли
- THEN сервер використовує лише власні корені й loopback-порт settings.port; тіло та Host не обирають argv, джерело чи призначення
- AND GET /api/connect/codex/status лише читає стан файлів, не створює профіль, замки чи копії; помилка одного підблоку не приховує стан і дію другого
- AND запит моста до всіх трьох маршрутів та POST стороннього Origin отримує 403 до дій
- AND MCP і скіли мають незалежні результати; JSON не містить TOML, секретів чи traceback.
- AND бібліотека показує збережений файл, просить нову сесію, відображає conflict/partial й копії та перекладає попередній результат після зміни UA/EN.

<a id="store-mcp-s14"></a>
#### Scenario: STORE-MCP-S14 — Стала копія скілів у теці творів
- GIVEN маркетплейс `obscura` поруч зі збіркою
- WHEN Obscura синхронізує копію в `<тека творів>\claude\marketplace`
- THEN копія містить лише файли для користувача й позначку версії; та сама версія нічого не змінює, нова замінює копію цілком, а збій посеред копіювання лишає стару цілою
- AND тека без позначки не змінюється, обірвана заміна відновлюється наступною синхронізацією, а старт Obscura оновлює лише вже наявну копію у фоні й ніколи не створює нової.

<a id="store-mcp-s15"></a>
#### Scenario: STORE-MCP-S15 — Claude Code разом зі скілами
- GIVEN автор натискає «Підключити Claude Code», і `claude` знайдено
- WHEN міст підключено
- THEN маркетплейс `obscura` вказує на сталу копію (інший шлях замінено, той самий не чіпається), плагін `obscura@obscura` встановлено, а інтерфейс каже «разом зі скілами Obscura. Відкрийте нову сесію»
- AND збій чи сумнівна відповідь `claude` показують команди для копіювання, а чужа тека — свій шлях без змін.

<a id="store-mcp-s16"></a>
#### Scenario: STORE-MCP-S16 — Скіли для Claude Desktop як ZIP
- GIVEN плагін поруч зі збіркою
- WHEN автор натискає «Скіли для Claude Desktop»
- THEN у `<тека творів>\claude\skills` лежить по одному `<скіл>.zip` з однією текою скіла й копією спільних правил, тека відкривається, а інтерфейс показує кроки Upload a skill
- AND чужі файли в теці лишаються, без плагіна маршрут відмовляє 409 нічого не записавши, а помилка запису — локалізована відмова без тимчасових файлів.

<a id="store-mcp-s17"></a>
#### Scenario: STORE-MCP-S17 — Плагін Claude у пакеті Store
- GIVEN збирання пакета Store з робочої копії
- WHEN скрипт кладе міст поруч з `Obscura.exe`
- THEN до перевірки моста він копіює в `claude\` поруч з exe лише відстежувані git файли маркетплейсу з `skill_bundles.USER_FILES` (без `evals/` і невідстежуваних чернеток), а `BUILD-OK.json` перелічує їх у `plugin_files`
- AND плагін без `obscura/.claude-plugin/plugin.json` або скіл, що не стає самодостатнім пакетом (посилання на інший скіл чи на невідстежуваний файл), зупиняє збирання до заморожування; скіли перевіряються на копії лише відстежуваних файлів, тож невідстежувана чернетка скіла збирання не зупиняє
- AND збирання зупиняється, якщо `obscura-mcp.exe --self-check` друкує не `guide: ok` (міст не бачить провідника).

#### Технічний опис і сумісність (STORE-MCP-001)

- **Конфігуратор Codex.** codex_connect.config_path(userprofile, codex_home) обирає абсолютний CODEX_HOME/config.toml або USERPROFILE/.codex/config.toml; відносний чи порожній явно заданий CODEX_HOME відхиляється. write_config(path, command) через TOML Kit (tomlkit>=0.13,<1, extra web) зберігає лише керовані поля stdio-запису й прибирає його HTTP-поля url, bearer_token_env_var, http_headers, env_http_headers, http_headers_helper, oauth, oauth_resource, auth. Застарілий bearer_token відхиляється без зміни файла, бо Codex 0.166.0 не приймає його в жодному транспорті; scopes і сумісні політики зберігаються. Порожній запис obscura додається як inline-table, якщо батьківська mcp_servers задана inline. Відомі політики stdio, env і решта файла не змінюються; значення ключів не генеруються й не повертаються статусом. Наявний файл копіюється байтово в унікальний config.toml.obscura-backup-<id>; POSIX-права й Windows DACL копії та файла заміни застосовуються до першого приватного запису. Зберігаються ACE та режим захисту/успадкування: для auto-inherited DACL — SetNamedSecurityInfoW, для legacy DACL без auto-inherited — сумісний SetFileSecurityW, щоб не додати батьківські ACE. Службові кешові прапорці Windows можуть нормалізуватися без зміни дозволів. Після серіалізації — повторний parse, тимчасовий файл поруч, звірка початкових байтів перед атомарним os.replace і перечитування результату. Зовнішній редактор лишає вузьку гонку між останньою звіркою й replace; автоматичного руйнівного відновлення немає. config_status повертає тільки state і шлях; powershell_command лише формує команду для копіювання, не виконує її. Автоматична фікстура isolated_codex спрямовує тестові HOME/USERPROFILE/CODEX_HOME і Path.home у тимчасовий профіль.

- **Модулі.** `storygen/mcp/launch.py` (`Connection`, `start_obscura`, `ObscuraUnavailable`, `START_TIMEOUT`); `storygen/mcp/bridge.py` (`build_server(..., connection=)`, `main`: `--url`, `--data-dir`); `storygen/packaging.py` (`BRIDGE_NAME`, `BRIDGE_CONTENTS`, `BRIDGE_ENTRY`, `bridge_pyinstaller_args`, `appx_manifest(bridge_executable=)`); `scripts/build_store.py` (`freeze_bridge`, `check_bridge` з вимогою `guide: ok`, `tracked_plugin_files`, `bridge_megabytes` і `plugin_files` у підсумку), `packaging.plugin_files`; `bridge.connection_for`, `bridge.main(--self-check)`. Обв’язка: `storygen/mcp/edition.py` (`edition_refusal`), prompt `start_story`, `storygen/claude_connect.py` (`Roots`, `bridge_command`, `claude_code_command`, `find_desktop_config`, `write_desktop_entry`, `UnusableConfig`, `build_mcpb`, `find_claude_code`, `connect_claude_code`, `restart_desktop`, `MarketplaceConflict`, `marketplace_target`, `sync_marketplace`, `refresh_marketplace`, `connect_claude_plugin`, `plugin_commands`, `write_desktop_skills`), `storygen/skill_bundles.py` (CLAUDE-SKILLS), `desktop._refresh_skills`, `web/routes_connect.py` (`_marketplace_source`, `NO_PLUGIN`), `static/claude-connect.js`; тести тримає подалі від справжнього Claude автоматична фікстура `tests/conftest.py::isolated_claude`.
- **Сумісність.** Наявні записи клієнтів з `--url` працюють як раніше. Запис робочої копії без аргументів звертається до `http://127.0.0.1:8760` — порту, на якому тепер типово працює `storygen` робочої копії (#233); робоча копія, запущена з явним `-Port`/`--port`, потребує `--url` з тим самим портом, як і раніше. Установлений міст і запис із `--data-dir` знаходять Obscura на будь-якому порту. Формат даних і HTTP API не змінюються.
- **Межі безпеки.** Міст читає лише `server.json` теки творів і перевіряє сервер за `instance_id`; ключів не отримує; запускає лише сусідній `Obscura.exe` або модуль робочої копії, без аргументів від чату.
- **Заявка → доказ.** Claude Code підключено — `claude mcp get obscura` з кодом 0 і нашою командою. Скіли Claude Code підключено — код 0 `marketplace add` (або той самий шлях у `marketplace list`) і `install`; що нова сесія їх бачить, доводить лише ручна процедура. Копія скілів актуальна — позначка `obscura-version.txt` = версія застосунку; вміст при тій самій версії не звіряється (робоча копія — розробник). Запис у конфігурацію Claude Desktop є — повторне читання файлу після запису (лише про файл). Що Claude Desktop підключено, Obscura не заявляє: Claude читає конфігурацію під час запуску, а список розширень Obscura не читає. Посилання на платну версію — `waitlist_url` маркера збірки через `/api/app-info`.
- **Відомі обмеження.** Якщо Claude змінить місце чи формат конфігурації, кнопка Claude Desktop перестане працювати до оновлення Obscura; лишається `.mcpb`, який Claude встановлює зі стандартним попередженням про розширення поза каталогом. Підказка межі видання завжди двомовна, бо відмова приходить на довільний запит, де мови твору немає (рішення плану обв’язки, відхилення від специфікації зміни). «Перезапустити Claude зараз» закриває відкриту розмову Claude Desktop. Кнопки підключення, перезапуск і `.mcpb` на справжньому Claude перевіряються лише вручну (S04). Запуск через псевдонім із підписаного пакета, вихід з завдання клієнта й відсутність вікна консолі перевіряються лише вручну (S04). `--data-dir` разом із `--url` ігнорується. Клієнт, чиє завдання Windows закривається з `KILL_ON_JOB_CLOSE` без дозволу виходу (так робить Python MCP SDK `mcp.client.stdio`), закриває Obscura разом із мостом; запис `server.json` тоді лишається, і наступний виклик запускає Obscura знову. Живий запуск замороженого моста з цієї збірки з Python-клієнтом (15.11.2026): порожня тека творів, Obscura запущена за ~4 с, `list_stories` без помилки, повторний виклик — та сама Obscura. Obscura, запущена мостом, лишається у треї, поки автор не вийде з неї; якщо запуск триває довше 30 с (перший запуск після встановлення, повільний диск), перший виклик отримає помилку, а повторний знайде вже запущену Obscura. ZIP-и для Claude Desktop автор завантажує вручну й повторно після кожного оновлення Obscura: зовнішнього встановлення скілів Claude Desktop не має. Claude Code бачить оновлені скіли лише в новій сесії. Тека `claude\` поруч з `Obscura.exe` є в пакеті Store з версії 1.0 (S17); збірки до неї скілів не мали (усунене відхилення). Сам запуск збирання з цією текою перевіряє CI (PACKAGING-001-S07), а встановлений пакет — лише ручна процедура.

