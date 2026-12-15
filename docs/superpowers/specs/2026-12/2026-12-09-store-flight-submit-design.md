# Подання пакета Store у flight однією командою

Дата: 2026-12-09
Статус: затверджено 2026-12-09
Spec-review: codex/gpt-6.1-sol @ 3a878c0 (author: claude) — 5 findings: 5 fixed, 0 rejected

## Для власника

### Мета

Пакет із CI потрапляє у flight Partner Center однією локальною командою. Скрипт сам перевіряє, що пакет справді придатний для подання, а на сертифікацію він іде лише окремою командою після твого «так». Сьогоднішній ручний прохід (flight «Codex acceptance», пакет 1.0.3.0) стає повторюваним і більше не залежить від того, чи пам'ятає агент пастки CLI.

### Що зміниться для тебе

- Нове подання у flight робиться так: `python scripts/submit_flight.py upload --run <id запуску store-build>`. Потім ти переглядаєш чернетку і кажеш «так», після чого виконується `python scripts/submit_flight.py commit --submission <ID> --sha256 <відбиток>`: обидва значення друкує `upload`, тож твоє «так» стосується саме того пакета, який ти бачив.
- Один раз треба створити локальний файл `store_flight.local.json` (його немає в git) з ID застосунку, ідентичністю і ID групи. Flight створює команда `create-flight`, і вона ж записує його ID у цей файл.
- Облікові дані Partner Center лишаються там, де їх уже зберіг `msstore reconfigure`. Скрипт їх не читає, не просить і ніде не пише.
- Версія нового пакета має бути строго більшою за версії в останньому поданні застосунку й у flight-і. Покласти у flight той самий пакет, що вже стоїть у застосунку, скрипт не дасть — для цього підніми версію (як і для будь-якого нового завантаження, PACKAGING-001).
- Чернетку з пакетом скрипт не замінює: якщо вона є, видали її в Partner Center сам і повтори `upload`.
- Незворотним залишається, як і раніше, лише `commit`: він відправляє подання на сертифікацію. Відкликати подання після цього можна лише в Partner Center.

### На чому стоїть рішення

- Скрипт працює поверх Microsoft Store Developer CLI, а не напряму з REST API `[вимога власника]`.
- Скрипт запускається лише локально, на машині власника, де CLI вже налаштований. GitHub Actions він не використовує, бо секрет Entra у репозиторій не потрапляє `[виведення]`.
- Код виходу CLI нічого не доводить. `msstore publish` з текою замість файла пише «could not find a project publisher» і повертає 0 `[проба: П1]`.
- Машиночитний JSON у stdout дають `flights get`, `flights create`, `flights submission get` і `submission get`. Прогрес і таблиці CLI пише в stderr, тому `flights list` не дає ID у придатному для розбору вигляді `[проба: П2]`.
- Якщо flight не існує, CLI виходить з ненульовим кодом (127) і пише «Error!» `[проба: П2]`.
- Новий flight одразу має порожнє чернеткове подання, і `publish --noCommit` кладе пакет саме в нього `[проба: П3]`.
- Коли чернетки немає, `flights get` має `PendingFlightSubmission = null`, а `flights submission get` повертає останнє опубліковане подання `[проба: П2]`. Що `publish --noCommit` сам створює нову чернетку, коли її немає, — `[виведення]` з поведінки CLI для подань застосунку; скрипт це не припускає, а перевіряє після `publish` (крок 7), і перший повторний `upload` це підтвердить або відмовить.
- Поки подання не відправлене, у пакета `FileStatus` має значення `PendingUpload`, а `Version` дорівнює `null`. Справжні версію й архітектуру Partner Center показує лише після відправки `[проба: П3]`.
- `flights submission poll` повертається, щойно закінчилась відправка (стан `PreProcessing`), і не чекає публікації `[проба: П4]`.
- З ключем `-v` CLI друкує в журнал SAS-посилання на blob для завантаження `[проба: П3]`.
- Partner Center відхиляє повторну повну назву пакета навіть з невідправлених подань (PACKAGING-001, «Версія для Partner Center»). Скрипт бачить лише останні подання застосунку й flight-у, тому його перевірка версії — це запобіжник, а остаточне слово за Partner Center `[виведення]`.

### Ключові рішення

1. **Відправка на сертифікацію — окрема команда, прив'язана до переглянутого завантаження.** `upload` записує в локальний конфіг `last_upload` (ID подання, назва файла, SHA-256 файла) і друкує ID і перші 12 знаків відбитка. `commit --submission <ID> --sha256 <відбиток>` відмовляє, якщо вони не збігаються з `last_upload`, якщо ID чернетки інший або в ній не рівно один пакет з назвою з `last_upload`. Нове завантаження перезаписує `last_upload`, тож старе «так» на інший файл уже не підходить. Відкинуто: `upload --commit` одним кроком, бо тоді немає паузи, щоб ти переглянув чернетку.
2. **Успіх визначається за станом подання, а не за кодом виходу.** Після `publish` скрипт читає `flights submission get` і вимагає трьох умов: `Status = PendingCommit`, порожній `Errors` і в `FlightPackages` рівно один файл із потрібною назвою. Відкинуто: довіряти коду виходу (див. П1).
3. **ID flight-у зберігається в локальному конфігу, а не шукається за назвою.** Таблиця `flights list` не розбирається надійно (П2). Під час кожного запуску скрипт перевіряє `flights get`: flight існує, а його `GroupIds` збігаються з конфігом.
4. **Скрипт не перезаписує чернетку з пакетами.** Якщо в чернетці flight-у вже є пакет, `upload` відмовляє; ключа заміни немає. Так після `publish` у чернетці може бути лише щойно завантажений файл, і перевірка кроку 7 доводить саме це завантаження. Відкинуто: `--replace-draft`, бо стара чернетка з тим самим файлом пройшла б ту саму перевірку, навіть якби `publish` нічого не замінив.
5. **Тести працюють без справжнього CLI.** Команди CLI проходять через один впроваджуваний виконавець, а в тестах його відповіді — це записані з проб JSON. Відкинуто: тести на справжньому Partner Center, бо кожен прогін створював би реальні подання.
- Розглянуто стандартне: GitHub Action `microsoft/store-submission` і `msstore publish` у CI — відкинуто, бо тоді секрет Entra треба класти в репозиторій, а сертифікація однаково чекає «так» власника.
- Розглянуто стандартне: скіл `msstore-cli` з github/awesome-copilot — відкинуто, бо це довідка без скриптів, у ній бракує `submission update/rollout`, а секрет у прикладах передається аргументом.

### Що стане гірше

- Скрипт залежить від формату JSON і назв полів CLI 0.4.x. Якщо CLI оновиться і зламає формат, скрипт відмовить з повідомленням про несподівану відповідь. Мовчки помилитися він не повинен, але виправляти його доведеться.
- Перевірка «версія ще не подавалась» неповна: пакети з видалених чернеток скрипт не бачить. Таку відмову покаже лише Partner Center.
- Новий локальний файл конфігу. Якщо його загубити, команду `create-flight` для наявного flight-у доведеться замінити ручним записом ID.

### Оцінка

Власник — M. Автор — M:
- ядро скрипта (`upload`, `commit`, `status`, перевірка маніфесту й версії, виконавець CLI) — ~45 %;
- тести на записаних відповідях — ~30 %;
- `--run` (завантаження артефакту з CI) і `create-flight` — ~10 %;
- SPEC, трасування, `docs/packaging.md` — ~15 %.

Дешевший варіант — S: без `--run` і `create-flight`. Flight уже є, а артефакт ти завантажуєш руками через `gh run download`. Втрачається «одна команда від запуску CI до чернетки».

### Питання до власника

Немає.

## Технічний опис

### Скрипт `scripts/submit_flight.py`

Python 3.12, лише стандартна бібліотека. Нічого не встановлює.

- **Конфіг.** `store_flight.local.json` у корені робочої копії; шлях можна задати через `--config`. Додається в `.gitignore`. Поля:
  - `product_id`;
  - `identity_name`;
  - `publisher`;
  - `flight_name`;
  - `group_ids` (список рядків);
  - `flight_id` (порожній, доки його не запише `create-flight`).

  Якщо файла немає, якесь поле відсутнє або `publisher` не починається з `CN=`, скрипт відмовляє до будь-якого виклику CLI.
- **Виконавець CLI.** `run_msstore(args) -> (code, stdout, stderr)`. Файл CLI береться зі змінної `MSSTORE`, інакше через `shutil.which('msstore')`. Ключ `-v` у викликах заборонено, і тест на це є.
  - Ненульовий код: відмова з останніми рядками stderr.
  - Нульовий код без JSON у stdout там, де JSON очікується: відмова «несподівана відповідь CLI».
  - Будь-який текст CLI, що виходить назовні, проходить через редагування `sig=…` → `sig=<приховано>`.
- **`create-flight`.** Відмовляє, якщо `flight_id` у конфігу вже заповнений, без жодного виклику CLI: помилку мережі чи облікових даних не відрізнити від «flight не існує» (обидві дають ненульовий код), а дубль flight-у скрипт не прибере. Щоб створити новий, `flight_id` очищають руками. Інакше виконує `flights create <product> <flight_name> --group-ids <ids>` і записує `FlightId` у конфіг.
- **`upload (--msix <файл> | --run <id>)`.**
  1. З `--run` завантажує артефакт `store-build-reports` командою `gh run download <id> -n store-build-reports -D <тека>`. Тека за замовчуванням — `C:\work\obscura-acceptance\run-<id>`, її можна змінити через `--into`; вона має бути порожньою або ще не існувати. Перед завантаженням `gh run view <id> --json workflowName,conclusion` має дати `store-build` і `success`. У завантаженій теці має бути `BUILD-OK.json` і не бути `BUILD-FAILED.txt` (артефакт вантажиться й після невдалого збирання), і рівно один `*.msix`.
  2. Перевіряє маніфест пакета (`AppxManifest.xml` усередині zip):
     - `Identity/@Name` і `@Publisher` дорівнюють конфігу;
     - `@ProcessorArchitecture = x64`;
     - `@Version` складається рівно з чотирьох частин і `storygen.packaging.package_version(@Version) == @Version` (числа 0–65535, без провідних нулів, четверта частина 0 — PACKAGING-001-S04).
  3. Перевіряє flight через `flights get`: він існує, `GroupIds` дорівнює `group_ids` без урахування порядку. Звідси ж `PendingFlightSubmission`: `null` означає «чернетки немає», інакше — її `Id`.
  4. Перевіряє версію: збирає версії пакетів з `submission get` (`ApplicationPackages`) і `flights submission get` (`FlightPackages`; без чернетки це останнє опубліковане подання flight-у). Версії `null` пропускає. Нова версія має бути строго більшою за кожну зібрану; порівнюються кортежі чисел.
  5. Якщо чернетка є (за кроком 3) і в ній хоча б один пакет, відмовляє з порадою видалити чернетку в Partner Center. Пакети опублікованого подання чернеткою не вважаються.
  6. Рахує SHA-256 файла. Виконує `publish <файл> -id <product> -f <flight> --noCommit --replacePackages --uploadTimeout 1800`.
  7. Перевіряє `flights get`: `PendingFlightSubmission` не `null`; і `flights submission get`: його `Id` дорівнює ID чернетки, `Status = PendingCommit`, порожній `Errors`, у `FlightPackages` назви файлів рівно `[<назва файла>]`. Записує `last_upload` у конфіг. Друкує попередження, ID подання, відбиток і готову команду `commit`. Код 0 означає «чернетка готова», 1 — відмова.
- **`commit --submission <ID> --sha256 <відбиток>`.**
  1. Вимагає, щоб `--submission` дорівнював `last_upload.submission_id`, `--sha256` був префіксом (≥ 12 знаків) `last_upload.sha256`, `flights get` мав чернетку з цим `Id`, а `flights submission get` повертав її з `PendingCommit` і рівно одним пакетом з назвою `last_upload.file_name`. Якщо в чернетці щось інше, `submission publish` не виконується.
  2. Виконує `flights submission publish`.
  3. Кожні 30 с читає `flights submission get`, поки `Status = CommitStarted`; межа очікування — 30 хв.
  4. Завершується:
     - кодом 0 у станах `PreProcessing`, `Certification`, `Release`, `Publishing`, `Published`;
     - кодом 1 у станах, що закінчуються на `Failed`, і після тайм-ауту.

     Попередження й помилки друкуються.
- **`status`.** Друкує ID і стан останнього подання flight-у, пакети (назва, версія, архітектура), а також помилки, попередження й `CertificationReports`. Код 0.

### Зміни поза скриптом

- SPEC: новий сценарій PACKAGING-001-S10 «Подання у flight через Store Developer CLI» і абзац «Подання у flight» у технічному описі PACKAGING-001. В S09 слова «завантажується в Partner Center вручну з артефакту запуску» замінюються посиланням на S10.
- `docs/verification/traceability/PACKAGING-001.json`: S10 зі списком тестів.
- `docs/packaging.md`: розділ «Подання у flight»: конфіг, три команди, ручний крок «так» перед `commit`, без `-v`.
- `.gitignore`: `store_flight.local.json`.
- Сторінки сайту для користувачів не змінюються: це інструмент того, хто публікує.

### Тести (`tests/test_submit_flight.py`)

Виконавець — підставний клас із таблицею «аргументи → (код, stdout, stderr)». Відповіді лежать у `tests/fixtures/msstore/*.json`: це stdout справжнього CLI 0.4.5.3 з проб П2–П4, де ID застосунку, flight-у, групи й подань замінено вигаданими, а `FileUploadUrl` і `Listings` прибрано. Варіанти стану (інший `Status`, два пакети, `Errors`) тест отримує зміною одного поля такого запису. Пакет — маленький zip з `AppxManifest.xml`, який тест створює в `tmp_path`.

Тести перевіряють, що:
- конфіг без поля, із `publisher` без `CN=` або без файла відмовляє і не викликає CLI;
- маніфест з іншою назвою чи видавцем, архітектурою не `x64` або версією з ревізією не `0` дає відмову з назвою поля;
- версія, рівна або менша за подану в застосунку чи flight-і, відмовляє, а версії `null` пропускаються;
- `GroupIds` flight-у не збігаються з конфігом — відмова;
- чернетка з пакетом — відмова, `publish` не викликається;
- версія `1.0.65536.0`, `1.0.03.0` чи з трьох частин — відмова;
- `publish` з кодом 0, після якого стан не `PendingCommit` або в поданні інший файл, дає відмову (це повторює П1);
- ненульовий код CLI і текст замість JSON дають відмову з текстом stderr, у якому `sig=` приховано;
- `commit` з іншим `--submission`, відбитком, що не збігається з `last_upload`, без `last_upload`, з іншим ID чернетки або двома пакетами не викликає `submission publish`;
- `upload` записує в `last_upload` ID, назву і SHA-256 файла;
- `commit` проходить `CommitStarted` → `PreProcessing` і повертає 0, а з `CommitFailed` повертає 1;
- жоден виклик CLI не містить `-v` чи `--verbose`;
- `create-flight` записує `FlightId` у конфіг і відмовляє без виклику CLI, якщо `flight_id` уже заповнений;
- повторний `upload` без чернетки (`PendingFlightSubmission = null`, `flights submission get` віддає опубліковане подання з пакетом) не відмовляє на кроці 5 і порівнює версію з опублікованою; якщо після `publish` чернетка не з'явилась — відмова;
- `--run` відмовляє, якщо запуск не `store-build`/`success`, у теці є `BUILD-FAILED.txt` чи немає `BUILD-OK.json`, тека непорожня або в артефакті не рівно один `.msix`.

## Проби

- **П1 (09.12.2026).** `msstore publish C:\work\obscura-acceptance\store-1.0.3.0-261d3fe -i <та сама тека> -id 9NQBVZW2SW2X -f <flight> --noCommit` → «We could not find a project publisher for the project at …», `[exited with code 0]`, стан чернетки лишився `PendingCommit` без пакета. Той самий виклик із шляхом до `.msix` завантажив пакет.
- **П2 (09.12.2026).**
  - `flights get <product> <flight>` після публікації подання: `PendingFlightSubmission: null`, `LastPublishedFlightSubmission.Id` = ID опублікованого подання; у stdout чистий JSON (`FlightId`, `FriendlyName`, `LastPublishedFlightSubmission`, `PendingFlightSubmission`, `GroupIds`, `RankHigherThan`), а «Retrieving Flight» іде в stderr.
  - `flights list`: stdout порожній, таблиця з обрізаними колонками в stderr; `--output-stream Stdout` дає ту саму таблицю.
  - `flights get` з неіснуючим ID: `💥 Error!`, код 127.
  - `flights submission get` у тому ж стані: у stderr немає «Found Pending Flight Submission», у stdout JSON подання з `Status Published`, `FileStatus Uploaded`, `Version 1.0.3.0`; `flights submission status` пише «Could not find a Pending Flight Submission, but found the Last Published Flight Submission … Status = Published».
  - `submission get <product>`: JSON з `ApplicationPackages` (`Obscura-1.0.2.0.msix`, `Version 1.0.2.0`, `Status Published`).
- **П3 (09.12.2026).**
  - `flights create 9NQBVZW2SW2X "Codex acceptance" --group-ids <група>` → JSON з `FlightId` і `PendingFlightSubmission.Id`.
  - `publish <файл .msix> … --noCommit --replacePackages` → «Successfully uploaded the application package. Skipping submission commit.»
  - `flights submission get` → `Status PendingCommit`, `FileStatus PendingUpload`, `Version null`.
  - Після відправки і публікації: `FileStatus Uploaded`, `Version 1.0.3.0`, `Architecture x64`, `Capabilities` містить `runFullTrust`.
  - Запуск з `-v` друкує URL blob з `sig=…`.
- **П4 (09.12.2026).**
  - `flights submission publish` → «Commited with status CommitStarted».
  - `flights submission poll` повторював `CommitStarted`, далі попередження `PackageValidationWarning` (runFullTrust вимагає схвалення), далі `PreProcessing` і «Submission commit success!», код 0.
  - Приблизно за годину `flights submission status` показав `Published`.

## Заявка → доказ

| Заявка | Де записана | Що доводить | Сила |
|---|---|---|---|
| «Чернетка готова» після `upload` | вивід і код 0 `upload` | `flights submission get` після `publish`: `PendingCommit`, без `Errors`, рівно потрібний файл; тест на код 0 з порожньою чернеткою (П1) | сильна |
| Пакет має ідентичність Partner Center | вивід `upload` | читання `AppxManifest.xml` з самого пакета і порівняння з конфігом | сильна |
| Версія ще не подавалась | вивід `upload` | версії останніх подань застосунку й flight-у з CLI; видалених чернеток не видно | слабка: заявка звучить як «новіша за видимі подання», остаточно вирішує Partner Center |
| Пакет з успішного збирання (`--run`) | вивід `upload` | `conclusion = success` запуску, `BUILD-OK.json` без `BUILD-FAILED.txt` в артефакті | сильна |
| Flight той самий і для тієї самої групи | `flight_id` у конфігу | `flights get` під час кожного запуску, `GroupIds` дорівнює конфігу | сильна |
| Відправлено саме переглянуте завантаження | `last_upload` у конфігу, аргументи `commit` | збіг ID і SHA-256 з записом `upload`, ID чернетки й назва файла з `flights submission get` | сильна в межах однієї машини: файл вантажить лише цей скрипт |
| Подання відправлене на сертифікацію | вивід і код 0 `commit` | стан після `CommitStarted` — один з `PreProcessing`…`Published` (П4) | сильна |

## Рев'ю спеки

| # | Перевірка | Рішення | Причина / що змінено |
|---|---|---|---|
| 1 | [6] Схвалення прив'язане лише до назви файла | виправлено | `commit --submission --sha256` проти `last_upload` у конфігу; нове завантаження перезаписує запис (ключове рішення 1) |
| 2 | [4] Перевірка після `publish` може «довести» стару чернетку | виправлено | прибрано `--replace-draft`: чернетка з пакетом завжди відмова, тож після `publish` у чернетці може бути лише нове завантаження (ключове рішення 4) |
| 3 | [1] Правило «строго більша версія» не винесене власнику | виправлено | окремий пункт у «Що зміниться для тебе» |
| 4 | [2] Посилка про стан без чернетки не мала проби | виправлено | у П2 додано `flights get` і `flights submission get` після публікації |
| 5 | [5] Перевірка версії дублює `package_version` і слабша | виправлено | маніфест перевіряється через `storygen.packaging.package_version` плюс вимога чотирьох частин |
