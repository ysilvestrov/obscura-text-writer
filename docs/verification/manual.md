# Процедури ручної перевірки

Це інструкції, **не свідчення виконання**. Для кожного реального прогону запишіть дату, commit/знімок, середовище, кроки, результат і безпечне посилання на докази. Авторські тексти, ключі та приватні логи не комітьте.

<a id="architecture-review"></a>
## Архітектурна зміна

Перегляньте git diff коду та SPEC.MD одного набору змін. Для зміненого компонента, схеми, API, станів, провайдерів або контексту знайдіть Requirement/Scenario з новим контрактом і тест/ручний крок. Перевірте, що відомий дефект не названо бажаною поведінкою. Очікування: код, контракт та пояснення сумісності узгоджені. Лише рев’ю набору змін, не наявність AST, доводить цю процесну перевірку.

<a id="batch-import"></a>
## Невалідний файл у наборі імпорту

На окремому порожньому тестовому каталозі створіть твір. Подайте набір із валідного TXT і другого файла: по черзі неправильне розширення, більше 2 MiB, невалідний UTF-8, порожній текст. Звірте sources, versions, heads і файли до/після. Очікування: відмова до збереження будь-якого файла набору. Позитивний контроль — валідний UTF-8 із BOM та рівно граничним розміром. Поточний тест збереження байтів не доводить весь цей batch-сценарій.

<a id="local-origin"></a>
## Локальна HTTP-межа

Запустіть сервер на loopback з одноразовим тестовим каталогом. Через локальний HTTP-клієнт надішліть змінювальний запит з чужим Origin, потім із Origin фактичного сервера; окремо перевірте чужий Host. Очікування: чужий Origin/Host відхиляється до зміни даних, правильний локальний запит виконується. Запит без Origin перевірте відповідно до SECURITY-001: це не автентифікація й не захист від іншого локального користувача. Не публікуйте сервер у мережу.

<a id="provider-behavior"></a>
## Поведінка реального провайдера та літературна якість

За окремим погодженим маршрутом даних і бюджетом запустіть нейтральний і дорослий контрольні приклади. Збережіть точну конфігурацію, версії промптів/набору, finish reason, відмову/технічну причину, usage і сирий результат у приватному артефакті. Після явної відмови діє story/model block; не обходьте його повтором чи fallback. Очікування: відмова відокремлена від низького літературного бала. Для допуску Evaluator потрібне чинне калібрування, а для літературного висновку — окремий перегляд української, голосу й сюжету. Успішний HTTP/JSON сам цього не доводить. Ця процедура нічого не дозволяє надсилати без авторизації.

<a id="publication"></a>
## Публічний пакет і свіжа копія

Виконайте [процедуру пакування](../github-publication.md) в окремій копії. Перевірте відсутність старої приватної Git-історії, авторських матеріалів, ключів і приватних artifacts; не використовуйте .gitignore як доказ приватності. На чистій копії без artifacts створіть venv, установіть документовані залежності й виконайте pytest та check_docs.py. Очікування: тести не потребують робочих творів, а тимчасовий каталог створюється сам. Поточний checkout не є доказом чистої публічної історії. Публікація потребує окремого дозволу; ця процедура не виконує push.

<a id="role-profiles-ui"></a>
## Профілі ролей: preview і незбережені форми

На окремих синтетичних даних збережіть чотири ролі та комплект. У налаштуваннях нового твору перевірте: без вибору preview/apply/export недоступні; після вибору preview/export доступні, apply — ні. Перегляньте версію: показані чотири моделі, ліміти, власний/стандартний промпт та поведінка Evaluator. Apply стає доступним. Змініть genre або інше поле форми: preview очищається, apply блокується. Повторіть preview, змініть вибір — та сама інвалідація.

Повторіть preview й apply: підтвердження попереджає про незбережені правки; відмова від підтвердження не змінює твір; підтвердження публікує всі ролі та оновлює сторінку. Для нової версії збережіть змінені ролі й позначте відповідний прапорець; версія 1 лишається доступною, інший твір не оновлюється. Імпортуйте експортований JSON: окремий профіль без автоматичного застосування. Перевірте клавіатурну навігацію, довгу назву й вузький viewport без горизонтального обрізання. Не запускайте генерацію: процедура не потребує API-витрат або робочих творів.

<a id="ebook-formats"></a>
## FB2 та EPUB

Установіть `.[publication,dev,web]`. Локальна конвертація не потребує моделей або ключів. У робочій області відкрийте «Картка публікації», збережіть назву/метадані й обкладинку. FB2 потребує автора й жанру; EPUB дозволяє відсутнього автора. «Опублікувати» → формат → «Створити файл». Прапорець неповного твору дозволяє лише пропуски/stale з явними позначками, не помилки метаданих чи схеми. Після успіху з’являються файл та manifest; після помилки попередні посилання лишаються. «Скасувати» нічого не створює.

Для офіційного контролю завантажте [EPUBCheck 5.4.0](https://github.com/w3c/epubcheck/releases/tag/v5.4.0) і Java 11+ з офіційного джерела, звірте SHA-256. Вони не встановлюються сервером. Виконайте (шляхи замініть своїми):

```powershell
.venv/Scripts/python.exe scripts/check_ebooks.py --java C:/Tools/Java/bin/java.exe --epubcheck C:/Tools/epubcheck/epubcheck.jar --output artifacts/ebook-acceptance
```

Скрипт створює лише синтетичні тимчасові дані під output, генерує мінімальні/повні/неповні книги (сім сцен понад 15 тисяч слів), перевіряє FB2 комплектною XSD й EPUB офіційним validator, зберігає файли та result.json із кодами/хешами/stdout. Exit code 0 потрібен для всіх шести файлів. EPUBCheck 5.4.0 застосовує поточні правила EPUB 3.4 до package 3.0; формат рендерера використовує лише можливості EPUB 3.3. Цей прогін окремий від pytest.

Відкрийте повну й неповну книги в локальному читачі FB2/EPUB; перевірте обкладинку, зміст EPUB, усі сім заголовків у порядку сцен, Ґ/Є/І/Ї, апострофи, тире, пусті рядки, позначки неповноти й відсутність інтерпретації `<не тег>` як розмітки. Налаштування шрифту читача мають працювати. Окремо перевірте форму на desktop/mobile: вибір формату, keyboard focus, busy/dirty, скасування та конкретну помилку FB2 без автора. Запишіть назву/версію читача, фактичні результати й обмеження; успішна XSD/EPUBCheck не замінює цього перегляду.

<a id="pdf-publication"></a>
## PDF A5

Установіть publication extra (див. README). У формі «Опублікувати» оберіть «Книга A5 (.pdf)». Погоджений профіль: Noto Serif11/15pt, поля17мм/нижнє18мм, обкладинка за наявності, титул, зміст і нумерація зі змісту. Інших профілів поки немає. Поля титулу беруться лише зі збереженої картки; прозу не редагує модель. Непідтримуваний символ зупиняє експорт з U+codepoint: виправте джерело або використайте інший формат, автоматичної заміни немає.

Для відтворення синтетичного приймання встановіть dev extra (pypdf/pdfplumber) та вкажіть наявний локальний Poppler pdftoppm. Ці інструменти не є залежностями запуску сервера:

```powershell
.venv/Scripts/python.exe scripts/check_pdf.py --pdftoppm C:/Tools/Poppler/bin/pdftoppm.exe --output artifacts/pdf-acceptance
```

Скрипт створює чотири синтетичні PDF: мінімальний, повний семисценовий >15k слів з PNG transparency, неповний і довгі назви/слова. pypdf перевіряє витягуваний текст/відсутність порожніх сторінок/вбудовані шрифти; pdfplumber — межі слів у printable area з окремим допуском footer; Poppler рендерить кожну сторінку. result.json містить hashes/word_count/format_details/порушення; ненульовий exit — невдала перевірка. Перегляньте всі PNG (оглядові контактні листи плюс вибрані сторінки в повному розмірі): не повинно бути обрізань, перекриттів, квадратів, відірваних заголовків або випадкових порожніх сторінок. Звірте номери у змісті з фактичними першими сторінками розділів. Окремо перевірте довгий title/author і вибір PDF у формі desktop/mobile. Це інженерне приймання, без оцінки літературної якості.

Комплектні шрифти: незмінені Noto Serif Regular/Italic/Bold/BoldItalic, [джерело](https://github.com/notofonts/noto-fonts/tree/ffebf8c1ee449e544955a7e813c54f9b73848eac/hinted/ttf/NotoSerif), OFL-1.1 у src/storygen/publication/resources/fonts/OFL.txt; hashes/commit у сусідньому manifest.json. Системна Georgia, завантаження шрифтів під час роботи та платні API не потрібні.


<a id="r20-workspace"></a>
## R-20: ручний маршрут у браузері

На окремому синтетичному творі з сімома сценами перевірити desktop і mobile390: постійний Plan/шість вкладок, видимість активної вкладки після переходу/повернення, sticky toolbar без перекриття, клавіатурні стрілки/Home/End і фокус. На кожному етапі переглянути результат та ручні правки, пройти diff/прозу/пам’ять до наступної сцени й картки. Не використовувати реальний платний gateway: виклики дозволені лише з mock transport або готовими synthetic attempts.

Перевірити missing/stale матеріал, no-changes/partial editor-loop, історію, forwarding, dirty/Save/error та появу active run під час очікування. Відкрити посилання налаштувань відповідної ролі, зберегти/повернутися без inference. У деталях обліку звірити unknown і явний zero usage. Порівняти з вихідним MD-рядком, включно з переносами й emoji. Фактичний результат/скріншоти записати окремо; наявність цієї процедури не означає, що її виконано.


<a id="r21-settings"></a>
## R-21: налаштування за розділами

На синтетичному творі з fake gateway, без платних викликів, перевірити:
1. Desktop і mobile390: п’ять розділів, одна форма ролі, sticky Save без перекриття; Tab/Shift+Tab, видимий focus, відкриття details із невалідним полем.
2. Змінити Writer, перейти Editor, зберегти Editor; Writer має лишитися dirty зі своїм значенням. Save Writer не конфліктує лише через власний попередній Save Editor. Зовнішню зміну того самого scope не перезаписувати мовчки.
3. Затримати API Save/Reset/profile Apply: введення всіх зареєстрованих форм і повторний запис заблоковані. Після помилки значення збережені. Shared connection підтверджує зачеплені поля, а dirty промпт сусіда лишається.
4. Налаштувати Evaluator і editor classifier звичайними полями. Перевірити null CLI model/timeout/temperature та legacy advanced, enable/disable classifier і Save Editor; inference не відбувається.
5. Увести невалідний raw JSON: normal fields/Save заблоковані, Discard повертає форму; негайний off працює. Валідний Apply після off не вмикає оцінювач. Калібрований pause після зміни конфігурації вимагає явної policy; candidate і refusal block не обходяться.
6. Перейти із помилки контексту за role/scene/material, змінити поле, повернутися до матеріалу. Вихід із dirty форм має попередження; бюджетна звірка/тариф зберігаються своїми діями.

Це процедура, не звіт про виконання. Фактично виконані кроки й обмеження браузерного інструмента записуються в журналі R-21; автоматичні результати — у STATUS.md.


<a id="r24-localization"></a>
## R-24: UA/EN інтерфейс без зміни матеріалів

На окремому синтетичному творі без API-ключів перевірити:
1. Перший вхід en-US/uk-UA, явну UA/EN перевагу, повернення/нову сторінку; html.lang, title, aria labels. Для інших мов fallback uk.
2. У редакторі відкрити чернетку, ввести незбережений текст з HTML-подібними символами й {p1}, встановити selection; перемкнути мову. Значення, dirty, selection і сцена збережені; вкладені статуси не зникають. SSE fake delta і partial не стираються при перемиканні.
3. У налаштуваннях змінити Writer/Editor без Save, перемкнути мову/роль/розділ; буфери й dirty мітки збережені. Перевірити Evaluator, пороги/checkbox labels, classifier, prompt text, бюджет і комплекти; поля авторських значень/ID незмінні.
4. Перевірити бібліотеку, імпорт, персонажів/add/edit/delete, пам’ять/forwarding, trash, history/acceptance, publication/186 genres, export labels, помилку API й original diagnostics обома мовами. Не змінювати реальні твори й не викликати платні моделі.
5. Desktop/mobile390 та клавіатура: вибір мови доступний, активний стан видимий, довгі підписи без overflow/перекриття. Перевірити браузерний console й screenshots обох мов на нейтральних прикладах.
6. Відкрити чернетку, перейти на «Редактура», потім на «Пам’ять» і на кожній перемкнути мову: усі написи й позначка вибраної мови змінюються. Автоматично: `workspace-telemetry.spec.mjs`, `the language switches on the review tab opened after the draft` і `… on the memory tab …`.

Наявність процедури не означає її виконання. Фактичні кроки/межі — у журналі R-24, автоматичні результати — через verify.py у STATUS.md.


<a id="r22-visual-editor"></a>
## R-22b: форматування, plain сумісність і browser runner

На синтетичному сервері без .env і production даних виконати `pnpm --dir frontend exec playwright test rich-editor.spec.mjs` (після dev install та `playwright install chromium`). Сценарії визначено у tests/web/browser/rich-editor.spec.mjs; сервер tests/web/browser/server.py завжди створює тимчасовий каталог і заборонені gateways. Порт8976 має бути вільним; чинний сервер не підміняти.

Перевірити desktop/mobile: strong/em, no-op ID, Ctrl+B/undo/redo, actual Save та undo після нього, UA/EN з selection і dirty, повернення до plain плану, literal legacy зірочки, text-only HTML-paste, reload/один adapter, readonly history/disabled toolbar. Окремо оглянути нейтральні screenshots на overflow, focus, читабельність, висоту editor й сталість правої панелі. JS runner не входить у pytest STATUS; фактичний прогін і межі фіксуються окремо в журналі. Наявність цієї процедури не означає виконання всіх майбутніх UI сценаріїв коментарів/експорту.


<a id="r23-comments"></a>
## R-23: коментарі у чернетці

На синтетичному сервері без ключів запустити `pnpm --dir frontend exec playwright test comments.spec.mjs rich-editor.spec.mjs`. Desktop/mobile: вибрати фрагмент, відкрити коментар, змінити інструкцію, Escape/повторне відкриття, закрити один коментар ✕ (хибне), другий ✓ (виправлено), зокрема з клавіатури, і перевірити причини в запиті після невдалого й успішного Save; заборонити перетин. Додати загальний коментар, явно Save, reload, правка всередині, undo/redo, Save pending, перевірити origin. Створити коментар на незбереженому тексті, змінити його, Save/reload/явно переприв’язати. Перемикання UA/EN з відкритим popover зберігає ввід. Інша вкладка змінює notes:409 зберігає робочий ввід і розблоковує форму. Перевірити multiline paste з двома paragraphs. Вікно коментаря: довгий текст видно цілком, задовгий гортається в полі, кутик тягне вікно з полем до 16 px від краю, наступне відкриття має початковий розмір, на екрані 300 px заввишки кнопки досяжні. Стрілки у вікні: перехід за порядком тексту, неактивні на краях, набране застосовано, порожнє поле не пускає далі, ряд кнопок стоїть на місці, фрагмент видно поза вікном; на справжньому телефоні — ще й коли закривається клавіатура. Записати фактичний результат окремо; наявність процедури не означає PASS.


<a id="r23-rewrite"></a>
## R-23: переписування за коментарями

На синтетичному сервері без ключів запустити `pnpm --dir frontend exec playwright test rewrite-review.spec.mjs`. Desktop/mobile: general comment, одне натискання без діалогу (атомарне збереження і один fake writer), помилка Save/preflight (жодного run), повторне натискання під час збереження (жодного дубля), readonly review у draft, початково немає вибору. Вибрати цілу групу, побачити assembled preview, apply: новий draft, prose незмінна, notes очищено. Повторити з reject-all: source ID і notes ID незмінні. Перевірити history instructions, location labels та UA/EN. Зміна вибору (R23-APPLY-S04), case `a decided rewrite can be changed until the draft or its comments change`: після прийняття частини зняти позначки й застосувати — у редакторі початковий текст і вказівка; збережена зміна вказівки закриває вибір і ховає «Оновити перегляд», повернення вказівки відкриває його знову. Свій варіант (EDIT-SENTENCE-GROUPS-S07), case `the author's own sentence is applied with the rewrite and stays editable`: речення автора застосовано, після перезавантаження воно лишається в картці, олівець відкриває його знову, інше речення замінює попереднє в чернетці. Case `the author's sentence is applied when the rewrite joined two paragraphs`: пропозиція злила два абзаци, автор дописує слово, і чернетка має один абзац з його реченням. «Редагувати» (R20-WORKSPACE-S13), cases `Edit accepts the previewed selection…`, `Edit after a previewed empty selection…`, `a run that could not start…`, `both buttons wait…`: без перегляду неактивна; після нього один `apply` і один `edit_loop` на прийнятій версії; збій черги лишає прийняту чернетку; під час запуску обидві кнопки неактивні з причиною. UI execution не є перевіркою літературної якості або реальної моделі. Фактичні результати записувати окремо.


Додаткова R-23 регресія: у двох вкладках відкрити ті самі збережені notes; друга змінює лише notes. Rewrite у першій SHALL показати конфлікт без нового run, зберігши її показаний ввід. Автоматично перевіряється Playwright scenario `rewrite never substitutes another tab notes for the locally reviewed set`. Text undo після явного reattach не повертає стару прив’язку; Node comment-state regression перевіряє, що два valid ranges не перетинаються.

R-22 прокрутка: Playwright `long draft scrolls internally while formatting toolbar stays in place` у rich-editor.spec.mjs перевіряє desktop/mobile на100 абзацах: обмежена висота, внутрішній scrollTop, незмінні координати toolbar та scrollY сторінки.


<a id="r20-position"></a>
## R-20: місце роботи після reload

На синтетичному сервері запустити `pnpm --dir frontend exec playwright test workspace-position.spec.mjs`: desktop/mobile, друга scene+draft →reload; інший story має власний вибір; bare link повертає remembered місце. Явний URL перевизначає його, наступний вибір+reload не повертає старий query. Trash обраної сцени дає перший plan; blocked localStorage не перешкоджає URL restore. History перегляд не замінює remembered current material; payload містить лише scene_id/material. Результат runner записати окремо; наявність процедури не є виконанням.


<a id="workspace-transition"></a>
## WORKSPACE-TRANSITION: перехід між сценами й вкладками

На синтетичному сервері запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs workspace-position.spec.mjs workspace-transition.spec.mjs run-cost.spec.mjs` (desktop і mobile, без викликів моделей). `workspace-position.spec.mjs`: S01 — `a scene click from the draft opens the draft of the next scene`, `a scene click from the draft opens memory, the furthest filled, of a scene without a draft`, `a scene click over unsaved text asks once` (одне питання про незбережене); S02 — `a linked material opens on its own tab and never shows the plan first` (утриманий `GET /api/versions/*`: вкладка Проза вибрана, `aria-busy="true"`, редактор не отримував іншого значення, ніж порожнє), `actions and Save stay off while the draft of another scene loads`; S03 — `after a failed load the scene actions stay off and the history works` (дії сцени вимкнені, «Валідація книги» доступна), `a refresh after a failed load does not start another load by itself`; S04 — `a refresh during a load does not start a second load`; S05 — `the next scene action from memory opens the plan of the next scene`; R20-POSITION — `a scene removed elsewhere falls back to the plan, not to the material the page opened with`. `workspace-transition.spec.mjs`: S03 — `try again opens the material after a failed load` (перше `GET /api/versions/*` відповідає 500: причина, «Try again», URL не змінився; клік «Try again» → текст прози фікстури й дія «Редагувати прозу» активна); S04 — `a new head that appears while the old one loads is the one the editor shows` (утриманий `GET` старої голови, нова голова ззовні → редактор показує нову, читано обидві версії по разу), `two quick scene clicks open the second one` (утриманий `GET` сцени 2, клік по сцені 3 → сцена 3 у заголовку, URL і редакторі, версію сцени 3 читано один раз); S02 — `the open Stylist menu closes when the prose of another scene starts to load`, `the proposal, the scene trash and the draft variant wait while the brief of another scene loads` («View latest run» лишається доступним); S03 — `after a failed brief load the scene trash, the proposal and the draft variant stay available`, `after a scene that failed to load goes to the trash the author can type in the next plan`, `the failure goes away with the only scene when it is moved to the trash`, `try again from the keyboard keeps the focus in the material panel`; S04 — `a late answer does not bring the only scene back after it went to the trash`, `two quick arrow keys on the tab list move two tabs from the draft`. Ті самі правила на рівні модуля перевіряє Node-тест `tests/web/js/workspace_transition.mjs`. Дії після «Підтвердити» (UI-APP-DIALOGS) — `run-cost.spec.mjs`: `an external change behind the open resume dialog still starts the run`, `an external change behind the open continuation dialog is said aloud and starts nothing`, `an evaluator preview that changes behind the open dialog is said aloud and starts nothing`, `a blueprint proposal edited behind the open dialog is said aloud and applies nothing`. Наявність процедури не є фактичним PASS; результат runner записується окремо.

S06 (`workspace-transition.spec.mjs`): тести від `a page opened on the draft puts the caret into the text` до `an arrow key on the tabs does not take the focus back from a field` притримують `GET /api/stories/*`, `/comments` чи `/api/versions/*` і перевіряють, де фокус і куди потрапило набране. Клік на сцену — лише desktop, список сцен на вузькому екрані — лише mobile.


<a id="named-refusals"></a>
## UI-APP-DIALOGS-S02: відмова після наміру автора

На синтетичному сервері запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs named-refusals.spec.mjs` (desktop і mobile, без викликів моделей). Набір змінює матеріал через API за відкритим діалогом і притримує `GET /api/versions/*`: відновлення версії, видалення сцени й «Це вже мій текст» (також поки нова чернетка ще вантажиться: голова не змінюється) нічого не надсилають і називають причину; «Переглянути версію» й Ghost Mode не відкриваються з причиною, але мовчать, якщо автор сам вибрав інше; зовнішня зміна лише плану Ghost Mode не заважає; посилання з чату на видалену сцену пояснює відмову (MCP-BRIDGE-S24); чернетка ядра лишається після відмови; картки персонажів і публікація не затирають правок, зроблених за діалогом.


<a id="r20-brief-review"></a>
## R-20: pending завдання в основному workflow

`pnpm --dir frontend exec playwright test brief-proposal.spec.mjs` на синтетичному сервері: old head + new proposed brief (після R-44 старе завдання фікстури збережене без запуску моделі, тож воно авторське й не позначається stale, VALID-LINKS). Перевірити новий JSON у вкладці й явний список змін/accept; Save не приймає його, accept вибирає exact displayed version й розблоковує draft за придатного контексту. Dirty edit блокує accept до Save, після Save приймається саме нова авторська версія. Конкурентна зміна scene дає помилку без втрати тексту. Story refresh відкритого чистого brief підхоплює нову пропозицію без head change; dirty ввод лишається. Сценарій `acceptance follows refreshed run state without switching tabs` перевіряє блокування під час роботи та доступність після оновлення стану без переходу між вкладками. Desktop/mobile, без реальних моделей; наявність процедури не є звітом про виконання.

Сценарії `editing an accepted brief keeps acceptance when starting a draft` і `manual save of an accepted brief keeps acceptance`: прийняти пропозицію, змінити її, перевірити ручний Save та основну дію; нова версія лишається прийнятою, а основна дія після збереження надсилає запит на запуск; тест перехоплює цей запит без виклику моделі. Окремо перевірити, що правка неприйнятої пропозиції все ще потребує явного прийняття.


<a id="run-recovery-visible"></a>
## Видимість відновлення після налаштувань

На синтетичному стенді (`tests/web/browser/server.py`) вручну в desktop і mobile (375 px): створити твір зі збереженим failed запуском етапу сцени, затримати readiness (DevTools → Network throttling) і зробити налаштування ролі несумісними, перейти в налаштування та повернутися. Автоматичний сценарій `restored failed run` був у вилученому `impact.spec.mjs` (R-44, PR 1); окремого браузерного тесту для запуску етапу поки немає. Repeat має бути видимим і disabled із причиною; жодного resume POST. Для фактично ready run додатково перевірити доступну кнопку без натискання; completed run не має repeat. Сам опис не є підтвердженням виконання.


<a id="characters-page"></a>
## Окрема сторінка персонажів

Запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs characters-page --reporter=line`.
Перевірки desktop/mobile: перехід і повернення до prose, додавання картки, довгий опис, UA/EN без втрати вводу, preview, save, порожній твір без сцен, відмова від виходу з dirty, CAS409 без втрати правок. Переглянути нейтральні знімки `characters-page.png` у теці кейсу `frontend/test-results/` для кожного проєкту (закомічені `docs/images/characters-page-{desktop,mobile}.png` прогін не змінює): поля видимі, немає горизонтального переповнення.


<a id="characters-find"></a>
## Пошук картки на сторінці персонажів

Запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs characters-page -g "find a character" --reporter=line`.
Перевірки desktop/mobile (CHARACTER-TIME-S04): фільтр за іншим ім'ям, статус «Показано 1 з 3», Enter переносить фокус, вибір «Анна» з підказок за наявності «Маріанна», введення не переносить фокус, правка під фільтром і збереження всіх карток, зняття фільтра за порожнього поля прихованої картки під час збереження й preview (без запиту preview), приховування після виходу з картки, «Додати персонажа» знімає фільтр, без горизонтальної прокрутки.


<a id="characters-times"></a>
## Категорії відомостей персонажа

Запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs characters-page.spec additive-imports.spec -g "three times|dated import|first filtered" --reporter=line`.
Перевірки desktop/mobile (CHARACTER-TIME-S06): три варіанти вибору, вибір сцени й підказка лише для третього, картка колишнього стану показує «На початок книги», обидві мови; пояснення після імпорту карток є, після імпорту самого плану — немає.


<a id="characters-outside"></a>
## Картки попередніх книг поза планом

Запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs characters-page.spec -g "inherited|warning stays" --reporter=line`.
Перевірки desktop/mobile (CHARACTER-TIME-S05): дві картки сховано, число біля перемикача, бейдж, пошук серед схованих, незбережена правка лишає картку видимою, збереження всіх карток, порожнє поле схованої картки, вибір не запам'ятовується; рядки «назва, текст, дія», однакові краї панелі й карток; банер під час правок, ID лише для тезок.


<a id="additive-import-ui"></a>
## Інтерфейс письма та доповнювального імпорту

`node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs additive-imports --reporter=line` на синтетичному сервері. Desktop/mobile: writing target25000, Save, Reset, UA/EN, remote-target conflict без втрати вводу; журнал назв/дат, нові/дубльовані матеріали, partial/error, pending-submit, збереження selection. Наявність процедури не означає її виконання; фактичний результат записується в журналі й STATUS.

Додатково: confirmed POST + failed GET лишає «Імпорт завершено» й кількості; кнопка повторює тільки GET. POST застосований сервером, але відповідь втрачена: невідомий результат без нульових кількостей, файлові поля очищено, журнал оновлюється без нового POST. Writing409/мережевий збій зберігають ввід і блокують dirty-вихід.


<a id="r23-select-all"></a>
## Пакетний вибір переписування

Запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs rewrite-review --reporter=line`. Новий сценарій select all rewrite changes перевіряє desktop/mobile: початково0, click→усі групи без mutations, UA/EN, preview обов’язковий навіть після повернення до all, apply двох змін/очищення notes. Нейтральні знімки `rewrite-select-all.png` у теці кейсу `frontend/test-results/` для кожного проєкту оглянути на читабельність/overflow (закомічені `docs/images/rewrite-select-all-{desktop,mobile}.png` прогін не змінює). Після REVIEW-BULK-SELECT кнопка, коли все позначено, стає «Clear all changes» / «Зняти всі позначки» й лишається активною. Наявність процедури не означає виконання.

<a id="review-bulk-select-browser"></a>
## Пакетні позначки в «Правках редактора»

REVIEW-BULK-SELECT-S01/S02. Логіку перевіряє `tests/web/js/review_bulk_select.mjs` (через pytest). Відображення в справжньому браузері — Playwright `tests/web/browser/edit-split.spec.mjs`, case «select all toggles the copyedit boxes locally…» (desktop і mobile), фікстура `/test-edit-split`: обидві кнопки видимі, після розділення й зняття позначок «Обрати правки розділових знаків» вимкнена (обидві частини змінюють літери), «Обрати всі зміни» позначає обидві частини й стає «Зняти всі позначки», друге натискання знімає їх, POST/PUT немає, горизонтального прокручування немає. Наявність процедури не означає виконання.


<a id="collapsible-scenes"></a>
## Згортання списків сцен

Запустити Playwright collapsible-scenes.spec.mjs на synthetic server:65 scenes, dirty draft, selected scene/material, click/Enter, UA/EN/refresh зберігають open; імпорт поза collapsed list. Synthetic latest reports collapse без втрати articles; поточні blockers/checkpoint не ховаються. Оглянути screenshots collapsed-scenes/reports desktop/mobile. Наявність процедури не є фактичним PASS.


<a id="workspace-layout"></a>
## Робочий простір: рядок стану, меню й розділи сцени

З `PYTHONPATH=<робоча копія>/src` у `frontend` запустити `npx playwright test workspace-layout --project=desktop --project=mobile` на synthetic server без provider calls. `workspace-layout.spec.mjs`: `status row holds run controls and the next-run limit`; `waiting run shows a decision link and the pinned area stays small` (R20-WORKSPACE-S03); `full screen mode spreads the editor and exits on Escape` (R20-WORKSPACE-S05); `story menu opens from the keyboard and returns focus on Escape` (пункту «Перевірка книги» немає); `scene sections reopen after reload and leave unsaved text alone` (зокрема оцінювання приховане без оцінювача); `sections work when storage throws`. Переглянути знімки `workspace-menu.png` у теці кейсу `frontend/test-results/` для кожного проєкту (закомічені `docs/images/workspace-menu-{desktop,mobile}.png` прогін не змінює) на нейтральність і відсутність горизонтального прокручування на 375 px. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.


<a id="run-status-collapse"></a>
## Згорнутий рядок запуску над редактором

З `PYTHONPATH=<робоча копія>/src` у `frontend` запустити `npx playwright test run-status-collapse --project=desktop --project=mobile` на synthetic server без provider calls. `run-status-collapse.spec.mjs`: `a finished run collapses to one line and opens its details on click` (⚠, приховане попередження, клік розгортає й згортає); `a running run with many long models keeps the mark and the timer on the summary line` (обрізання моделей, витрати «усього / останній» з двох подій, usage лише в підказці, ⚠ і таймер у тому самому рядку, знімок `run-status.png` у результатах тесту); `a failed run shows its error at once and can be collapsed`. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.


<a id="docs-site-publish"></a>
## Сайт інструкцій: публікація після злиття

Після злиття PR, що змінює `docs/site/**`, відкрити вкладку Actions репозиторію й переконатися, що запуск workflow `site` для push у `main` завершився успішно, включно з кроком «Check the published address». Відкрити `https://obscurawriter.com/` і `…/en/install.html`: обидві сторінки відповідають, перемикач мови веде на ту саму сторінку іншою мовою, зміст відповідає новому коміту. Перевірити також `https://obscurawriter.com/robots.txt`, `/sitemap.xml` і будь-яку неіснуючу адресу (двомовна сторінка 404); стара адреса `https://ysilvestrov.github.io/obscura-text-writer/` переадресовує на домен. Вибір мови в справжньому браузері: у вікні InPrivate з мовою браузера English головна відкриває `/en/index.html`, з українською в списку мов лишається українська; після кліку на «Українська» в англійському браузері українська лишається й після перезавантаження. Перевірка щойно відкритого PR: у запуску workflow для `pull_request` немає задачі `deploy`. DOCS-SITE-S12: якщо в задачі `deploy` перший крок `actions/deploy-pages` (`deployment`) завершився з «Found 0 artifact(s)», мають виконатися «Wait before the second publication attempt» і `deployment_retry`, а «Check the published address» — пройти з адресою повторної спроби.


<a id="waitlist-live"></a>
## Список очікування: перевірка наживо

Після кроків власника з [docs/waitlist.md](../waitlist.md), до злиття PR, на гілці PR:
1. У теці `workers/waitlist` тимчасово змінити в `wrangler.toml` `ALLOWED_ORIGINS` на `"https://obscurawriter.com,http://localhost:8000"` і виконати `npx wrangler deploy`.
2. З кореня репозиторію `python scripts/build_site.py --out C:\tmp\wl-site`; у `C:\tmp\wl-site` — `python -m http.server 8000`; відкрити `http://localhost:8000/paid.html`. Віджет Turnstile видно під позначкою згоди.
3. Записати нейтральну адресу (наприклад, `test.waitlist@example.com`) з позначкою згоди → сторінка з повідомленням «Готово». Ту саму адресу великими літерами → знову «Готово». Адресу без `@` (перевірку браузера обійти, прибравши `type="email"` у інструментах розробника) → повідомлення про хибну адресу. Без позначки згоди браузер форму не надсилає. Те саме на `http://localhost:8000/en/paid.html` → англійські повідомлення на англійській сторінці.
4. У консолі D1: на адресу один рядок, `lang` відповідає сторінці, `privacy_edition` — дата редакції «Приватності», `created_at` — UTC. У панелі D1 видно юрисдикцію `eu`. Видалити тестові рядки (`DELETE FROM waitlist WHERE email LIKE 'test.waitlist%';`).
5. `git restore workers/waitlist/wrangler.toml` і знову `npx wrangler deploy`. У панелі Worker → Settings → Variables `ALLOWED_ORIGINS` рівно `https://obscurawriter.com`.

Наявність процедури не є фактичним PASS; результат записується в журналі виконання (без адрес, крім тестових).

<a id="waitlist-counts"></a>
## Список очікування: лічильник на живому D1

Після міграції й розгортання Worker з [docs/waitlist.md](../waitlist.md), на живому `https://obscurawriter.com/paid.html` (форма сторінки до PR сайту ще не надсилає варіанта й каналу):
Worker уже рахує справжні записи, тому перевіряється приріст, а не точне значення, і лічильник не обнуляється.
1. Перед перевіркою записати поточне значення: `SELECT n FROM signup_counts WHERE source = 'none' AND variant = 'none' AND lang = 'uk';` (немає рядка — вважати 0).
2. Записати нейтральну тестову адресу (наприклад, `test.counts@example.com`) → «Готово». Значення з кроку 1 зросло рівно на 1 (якщо за цей час хтось записався через українську сторінку, повторити з іншою тестовою адресою), а рядок цієї адреси в `waitlist` має `variant` `NULL`.
3. Ту саму адресу великими літерами → знову «Готово», значення не змінилося.
4. Прибрати тестовий запис: `DELETE FROM waitlist WHERE email = 'test.counts@example.com';` і `UPDATE signup_counts SET n = n - 1 WHERE source = 'none' AND variant = 'none' AND lang = 'uk';`.

Наявність процедури не є фактичним PASS; результат записується в журналі виконання (без адрес, крім тестових).

<a id="waitlist-single-price"></a>
## Список очікування: одна ціна й мітка Store наживо

Після злиття PR з одною ціною (#408), публікації сайту й `npx wrangler deploy` з `main` (кроки — [docs/waitlist.md](../waitlist.md#одна-ціна-кроки-після-злиття)):
1. Відкрити `https://obscurawriter.com/en/paid.html` і `https://obscurawriter.com/paid.html`, кожну перезавантажити 5 разів: щоразу та сама ціна ($39 one-time / $19 разово) з позначкою «може змінитися до релізу».
2. У DevTools браузера, вкладка Network, з вимкненим кешем перезавантажити `en/paid.html`: є `waitlist.js`, немає `price-test.js`. Те саме з терміналу: `curl -s https://obscurawriter.com/en/paid.html | findstr /c:"price-test" /c:"waitlist.js"` показує лише рядок `waitlist.js`.
3. Записати поточне значення: `SELECT n FROM signup_counts WHERE source = 'store_app' AND variant = 'none' AND lang = 'en';` (немає рядка — 0).
4. На `https://obscurawriter.com/en/paid.html?utm_source=store_app` записати тестову адресу (наприклад, `test.store@example.com`) → «Done». Значення з кроку 3 зросло рівно на 1, а рядок адреси в `waitlist` має `variant` `NULL` і `privacy_edition` `2026-12-06`.
5. Прибрати тестовий запис: `DELETE FROM waitlist WHERE email = 'test.store@example.com';` і `UPDATE signup_counts SET n = n - 1 WHERE source = 'store_app' AND variant = 'none' AND lang = 'en';`.

Наявність процедури не є фактичним PASS; результат записується в журналі виконання (без адрес, крім тестових).

<a id="waitlist-visits"></a>
## Лічильник відкриттів сайту наживо

Після розгортання за [docs/waitlist.md](../waitlist.md#лічильник-відкриттів) і публікації сайту, у браузері без вимикача:
1. Записати поточні значення: `SELECT * FROM visit_counts WHERE day = date('now') AND source = 'discord';`, `SELECT * FROM submit_counts WHERE source = 'discord';`, `SELECT * FROM signup_counts WHERE source = 'discord';` (немає рядка — 0).
2. Відкрити `https://obscurawriter.com/en/paid.html?utm_source=discord`, не гортаючи: `paid` для `en` +1. Догортати до форми: `form` +1, повторне гортання нічого не додає. Віджет Turnstile пройшов.
3. Записати тестову адресу `test.visits@example.com` → «Done»: `submit_counts` `ok` +1, `paid` не змінився, у рядку адреси `privacy_edition` — дата поточної «Приватності».
4. Відкрити `https://obscurawriter.com/en/paid.html?utm_source=discord&visits=off`, догортати, надіслати ту саму адресу ще раз → «Done», а `visit_counts` і `submit_counts` не змінилися.
5. За кілька хвилин у панелі Turnstile «Top actions» є `discord` і `off`.
6. Прибрати: `DELETE FROM waitlist WHERE email = 'test.visits@example.com';` і відняти додане в кроках 2–3 з трьох таблиць лічильників. Якщо це не власний браузер, відкрити `?visits=on`.

Якщо «Top actions» міток не показує, мітку в Turnstile й речення про неї в «Приватності» прибрати окремою зміною. Наявність процедури не є фактичним PASS; результат записується в журналі виконання (без адрес, крім тестових).

<a id="core-review"></a>
## Панель підтвердження ядра

З кореня робочої копії з `PYTHONPATH=<робоча копія>/src` запустити `frontend/node_modules/.bin/playwright test -c frontend/playwright.config.mjs core-review` (не `npx playwright`, який ставить іншу версію). Synthetic server, нейтральні сцени «Ранок»/«Гість», без provider calls. Cases `core-review.spec.mjs` для desktop і mobile: `changes are expanded, unchanged rows collapsed, confirm without edits` (знімки `core-review.png` у теці кейсу `frontend/test-results/` для кожного проєкту, без горизонтального прокручування; закомічені `docs/images/core-review-{desktop,mobile}.png` прогін не змінює); `keep previous on an unknown slot creates a version where the slot is unchanged` (після цього без wire «Лишити попереднє» вимкнене, «Вписати…» для закритої лінії відсутнє); `write in with a quote from an earlier scene` (пошук звужує фрагменти); `write in without a quote is unknown to the reader; cancel keeps the draft`; `refreshing the table asks before dropping a core draft`; `a conflict shows the server message and reloads the panel`. Переглянути обидва знімки на нейтральність. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="ghost-mode"></a>
## Переписування по пам’яті

З теки `frontend` з `PYTHONPATH=<робоча копія>/src` запустити `./node_modules/.bin/playwright test ghost-mode --reporter=line`. Synthetic server (`POST /test-ghost-mode`): нейтральна сцена «Вечір біля маяка» з AI-чернеткою Markdown (3 блоки: текст із діалогом, розділювач, текст), без provider calls, локаль uk-UA. Cases `ghost-mode.spec.mjs` для desktop і mobile: `reading, writing and Tab peek; save creates an author draft` (Tab до першого символу нічого не робить, стирання до порожнього не повертає AI-блок, утримання Tab блокує набір, `Ctrl+Enter` з текстового блоку, із розділювача й збереження ним на останньому блоці, збереження Markdown з `author_lineage` і `peeks=2`; знімки `ghost-mode.png` у теці кейсу `frontend/test-results/` для кожного проєкту; закомічені `docs/images/ghost-mode-{desktop,mobile}.png` прогін не змінює); `peek button, blocked paste and copy, explicit skip` (зокрема «Видалити розділювач» / «Повернути розділювач», результат без розділювача, `Ctrl+Enter` на останньому блоці без доступного збереження нічого не робить); `an unsaved rewrite survives a reload and cancel discards it`; `plain draft with formatting saves Markdown; notices stay above the mode` (утримання пробілу на кнопці проблиску); `a corrupted saved session never leaves the mode stuck`; `the toolbar icon is the one entry: its place, name, reason and steps` і `full screen keeps the icon, and it opens the mode there` (GHOST-REWRITE-S10). Окремо вручну в Windows із фізичною клавіатурою: утримання й відпускання `Tab` у Chrome та Edge не перемикає фокус і не відкриває меню, автоповтор `Tab` не рахує додаткових проблисків, українська розкладка й IME не вмикають проблиск. Переглянути знімки на нейтральність. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="brief-link"></a>
## Підтвердження завдання для прози

З теки `frontend` з `PYTHONPATH=<робоча копія>/src` запустити `./node_modules/.bin/playwright test brief-link --reporter=line`. Synthetic server (`POST /test-brief-link`): нейтральні картки «Лера» (протагоністка), «Марко», «Ніна», сцени «Ранок у парку» і «Кав’ярня» з головою brief і ручною прозою без родоводу, без provider calls, локаль uk-UA. Cases `brief-link.spec.mjs` для desktop і mobile: `author confirms the brief with introductions and moves to the next scene` (знімки `brief-link.png` у теці кейсу `frontend/test-results/` для кожного проєкту; закомічені `docs/images/brief-link-{desktop,mobile}.png` прогін не змінює; після підтвердження панель згорнута, API повертає `source=link`, «Наступна непідтверджена сцена» відкриває «Кав’ярня»); `conflict keeps the ticked introductions and saves nothing` (зміна сцени до натискання → повідомлення про помилку, прапорець лишається, `source=fallback`); `opening the brief and switching scenes keep the ticked introductions`; `prose replaced elsewhere is never confirmed unseen` (409, редактор перечитує нову прозу, позначки старої прози не переносяться, підтвердження записується на нову прозу); `an unsaved change to a confirmation is not shown as confirmed`. Переглянути обидва знімки на нейтральність. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="plan-numbering"></a>
## Перенумерація пунктів плану

З теки `frontend` з `PYTHONPATH=<робоча копія>/src` запустити `npx playwright test browser/plan-numbering.spec`. Synthetic server (`POST /test-fixture`), без provider calls. Cases для desktop і mobile: `PLAN-NUMBERING-S01 Enter at the end of an item continues the list and shifts the rest` (зокрема порожній пункт розриває список, а пункти нижче нумеруються від 1); `PLAN-NUMBERING-S01 Ctrl+Z after Enter takes back the renumbering, then the new item`; `PLAN-NUMBERING-S02 a new first item renumbers the list and leaves parsed lines alone`; `PLAN-NUMBERING-S03 deleting an item shifts the numbers; the button fixes every list`; `PLAN-NUMBERING-S04 one Ctrl+Z undoes the renumbering; other tabs keep their numbers`. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="brief-form"></a>
## Форма завдання письменнику

З теки `frontend` з `PYTHONPATH=<робоча копія>/src` запустити `npx playwright test browser/brief-form.spec browser/brief-proposal.spec browser/save-and-run.spec`. Synthetic server (`POST /test-fixture`; завдання зберігається через `POST /api/scenes/{id}/brief`), без provider calls, локаль uk-UA. Cases `brief-form.spec.mjs` для desktop і mobile: `BRIEF-FORM-S01 a beat with quotes and a line break saves exactly, introduced stays`; `BRIEF-FORM-S02 insert, move and remove renumber the labels, not the texts`; `BRIEF-FORM-S03 advanced JSON keeps unsaved edits; broken JSON keeps the author there`; `BRIEF-FORM-S04 planner numbers, history and a brief without beats`; `BRIEF-FORM-S04 save and run from the form with an empty row starts the run`; `BRIEF-FORM-S03 advanced JSON for a scene without a brief can be saved`; `BRIEF-FORM narrow screen has no horizontal scroll`. `brief-proposal.spec.mjs` і `save-and-run.spec.mjs` правлять завдання в розширеному JSON і перевіряють, що прийняття пропозиції й «Зберегти й запустити» працюють як раніше. Знімки `docs/images/site/{uk,en}/brief-form-desktop.png` знімає `scripts/capture_screenshots.py`; переглянути їх на нейтральність. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="model-import-metadata"></a>
## Тарифи, ліміти й journal counts

Playwright model-metadata.spec.mjs: selected model shows tariff units/caps/unknown, MODEL-METADATA-S05 `tariff stays under the chosen model after saving the role`, manual expired+stale discovery, shared classifier same tariff without limit changes; desktop/mobile UA/EN. Additive-imports case journal retains actual import counts after reload and marks old counts unknown: actual1/0/duplicate0, reload, UA/EN, missing fields unknown. Переглянути neutral model-tariff/import-journal-counts desktop/mobile PNG. Mock APIs/synthetic gateway, без key/.env/production/inference. Фактичні pytest результати — verify.py/STATUS, browser runner — окремо в журналі.
<a id="workspace-one-click"></a>
## Телеметрія та зупинка основної дії

На синтетичному сервері запустити `node frontend/node_modules/@playwright/test/cli.js test --config frontend/playwright.config.mjs workspace-telemetry.spec.mjs workspace-cancel.spec.mjs save-and-run.spec.mjs editor-toolbar.spec.mjs draft-scroll.spec.mjs`. Перевірити desktop/mobile, передзапускову модель, збереження без загального dialog, затриманий і втрачений POST, серверний cancel і відновлення плану після reload. Тести не виконують реальний inference; наявність процедури не означає її виконання.

WORKSPACE-TELEMETRY-S01: у `workspace-telemetry.spec.mjs` сценарії `plan/brief/draft/prose shows its model and warning before a single-click start`, а також `draft displays editor and planned calls before starting` перевіряють ролі, попередження, UA/EN і зміну ліміту. `editor-toolbar.spec.mjs` (`editor buttons share one row with the model line under the primary button`) перевіряє, що на широкому екрані кнопки матеріалу й основна дія стоять в одному ряду, а рядок моделі — під основною кнопкою в межах панелі, зокрема з довгою назвою на кроці «Завдання», де праворуч від основної дії стоїть кнопка «Чернетка ▾». WORKSPACE-TELEMETRY-S02: у `workspace-cancel.spec.mjs` сценарії `stop during reconciliation is not lost`, `stopping readiness restores controls without a settings error`, `unknown enqueue is not shown as cancelled and Stop fences it` та інші перевіряють конкретні гонки. WORKSPACE-TELEMETRY-S03: `sidebar retains the planned model after reload` і `legacy run with no saved plan is explicitly unknown`. R20-WORKSPACE-S08: `draft-scroll.spec.mjs` (`creating a draft from the end of a long brief opens the draft from its top`) прокручує довге завдання до кінця, запускає чернетку синтетичним письменником і перевіряє, що верх матеріалу стоїть одразу під закріпленою областю, а перший абзац видно, на desktop і mobile; `a draft whose top is already in view does not move the page` перевіряє, що сторінка з уже видимим верхом матеріалу не прокручується. Playwright тести перелічено тут, бо структурна матриця індексує Python testcase, а не browser test names.

<a id="workspace-speed"></a>
## Швидкість відповіді робочого простору

Запустити `python scripts/workspace_bench.py --data <копія data> --story <id-префікс> --json` на копії робочих даних (не на робочій базі) і `python scripts/workspace_bench.py --synthetic 300 --workdir <нова тека> --json`. Синтетичний твір отримує локальні ролі зі стандартними промптами, тому readiness `brief`/`scene` має доходити до побудови контексту (`ready=true`) без викликів моделей; теку можна повторно використати лише для того самого числа сцен і завершеної побудови, інакше скрипт завершується з кодом 2 (`synthetic_mismatch`/`synthetic_incomplete`/`synthetic_ambiguous`). Для базового прогону скопіюйте теку до запуску старого коду. Порівняти `digest` із базовим прогоном до змін: він має збігатися. Потім у браузері виміряти від кліку до завершення останнього API-запиту: запустити `python -m storygen.server --data-dir <копія data або C:/tt/bench300r> --env-file <порожній файл>` (порожній env-файл не дає завантажити `.env` проєкту й ключі), відкрити сторінку у вбудованому браузері, обгорнути `window.fetch` лічильником запитів у польоті й міткою часу останнього завершеного запиту, а для відкриття твору використати `performance.getEntriesByType('resource')` після перезавантаження. Дії: «вибір сцени» (кілька різних сцен, у т.ч. пізніша), «перевірка готовності первинної дії» (запит `readiness?operation=…`, входить у вибір сцени), «розгорнути додаткові команди» (readiness усіх 9 операцій, на 300 сценах — на пізній сцені), «відкриття твору»; не менше 3 повторів, медіана й діапазон, перший холодний клік записати окремо. Цілі: 68 сцен — не більше 1 с, 300 синтетичних — не більше 3 с. Збереження вимірювати лише на окремій копії, яка не порівнюється з digest бенчмарку. Тексти не друкувати: лише ID, коди й час. Результат залежить від машини, тому процедура ручна; наявність процедури не означає її виконання. Виконано 08.11.2026 (код `08218e7`): цілі не досягнуто (відкриття твору 3,2–3,5 с на 68 і 5,4–5,9 с на 300; вибір сцени до 1,08 с на 68; розгортання всіх операцій 5,3–5,6 с на пізній сцені 300), збереження не вимірювалося. Виконано 21.11.2026 (гілка `claude/workspace-speed`, #39) на синтетичних 300 сценах, старий і новий код на окремих свіжих копіях: відкриття твору 9,7–10,2 → 5,4–5,5 с, вибір сцени 5,5–9,1 → 2,3–3,0 с, усі операції на сцені 290 11,5–11,9 → 1,3–1,7 с, збереження плану 16,1–16,6 → 7,3–8,0 с; цілі відкриття й збереження не досягнуто. Копія 68 сцен (старий → новий код): відкриття 2,94–3,14 → 2,75–3,01 с, вибір сцени 1,05–2,12 → 0,91–1,93 с, усі операції 1,87–1,95 → 1,43–1,55 с, збереження 3,30–3,45 → 2,95–3,09 с; ціль 1 с не досягнуто. Виконано 21.11.2026 після спільного знімка (PERF-001-S06, гілка `claude/workspace-speed-2`): 68 сцен — відкриття 2,65–2,99 → 1,24–1,32 с одразу після запису плану (запис робиться перед кожним відкриттям, щоб виміряти нове покоління) і 0,43–0,56 с без змін, запис 0,55 → 0,02 с; 300 сцен — 4,84–5,00 → 1,95–2,03 с після запису й 0,45–0,49 с без змін; на 68 сценах ціль 1 с для першого відкриття після запису не досягнуто. Відкриття вимірюйте окремо після запису й без змін між відкриттями: спільний знімок живе до наступного запису. Якщо `backup` відмовляє через перевірку цілісності, копію закритої теки робіть лише читанням (SQLite backup з read-only з'єднання й копіювання `stories` без `.env`), не змінюючи оригіналу. Для збереження фіксуйте окремо тривалість самого запису (resource timing) і всіх запитів оновлення. Виміри й причини — у SPEC.MD (PERF-001) і журналі виконання.

<a id="mcp-real-client"></a>
## Приймання MCP-клієнта з реальним чат-клієнтом

MCP-BRIDGE-S07. Встановити extra `pip install -e ".[mcp]"` і запустити Obscura на копії даних або на новому каталозі: `python -m storygen.server --data-dir <тека>`. Зареєструвати `storygen-mcp` у клієнті за інструкцією сторінки сайту «Чат-клієнти (MCP)» (`docs/site/uk/mcp.md`): Claude Code — `claude mcp add --scope user obscura -- <тека>\.venv\Scripts\storygen-mcp.exe`, Claude Desktop — запис у `mcpServers` файлу `claude_desktop_config.json`, Codex — `codex mcp add obscura -- …`. Перевірити також позначку «Зовнішній клієнт: …» в історії версій і рядку стану. Створити в Obscura нейтральний твір і в чаті попросити: (1) показати список творів і сцен; (2) імпортувати короткий план із двох сцен і картку персонажа; (3) прочитати контекст першої сцени й написати та зберегти чернетку. Перевірити в Obscura: чернетка поточна, попередня (якщо була) лишається в історії версій, `GET /api/versions/<id>` має `external_origin.client` з назвою клієнта. Потім змінити сцену в Obscura й попросити чат зберегти ще раз зі старим контекстом: чат має отримати помилку 409 з текстом сервера, а чернетка не змінюється. Зупинити Obscura й викликати будь-який інструмент: помилка «Obscura не запущено за адресою …». Пакет 1 (MCP-BRIDGE-S12–S15, #108), на тому самому нейтральному творі: (а) попросити чат прочитати чернетку сцени — він називає її текст; (б) дописати в Obscura речення в чернетку й зберегти, потім попросити чат додати фразу на початок чернетки — нова поточна версія містить і фразу чату, і речення автора; (в) попросити чат прочитати чернетку, потім змінити її в Obscura й попросити чат зберегти зміну без нового читання — чат отримує 409 «Чернетку змінено після того, як її прочитали…», чернетка не змінюється; (г) вставити в чернетку нейтральний текст довжиною понад 50000 символів (наприклад, повторений абзац) і попросити чат прочитати її повністю й назвати останнє речення — чат читає частинами й не повідомляє про обрізану відповідь; (д) попросити прочитати пам’ять сцени з пам’яттю — чат перелічує твердження. Модельні виклики клієнта йдуть з облікового запису власника, тож процедура ручна; наявність процедури не означає її виконання. Результат (дата, клієнт, версія коду) записати в журнал виконання.

<a id="build-edition-forms"></a>
## Форми рейтингу у виданні для Store

BUILD-EDITION-001-S06, BUILD-EDITION-001-S07. Автоматична частина — Playwright `tests/web/browser/build-edition.spec.mjs` (cases на desktop і mobile: рівні форми твору, збережений вищий рівень, панель сцени з пізньою відповіддю `app-info`, посилання шапки з перекладом, недоступний `app-info`); запуск окремим runner: `cd frontend && npx playwright test build-edition`. Сервер специфікацій перемикає видання тестовим маршрутом `/test-build-edition`. Ручна частина для справжньої позначки: у робочій копії створити тимчасовий файл `src/storygen/build_edition.json` з `{"edition":"store","report_url":"https://example.test/report"}` (не комітити) і запустити застосунок на новій теці даних: `python -m storygen.server --data-dir <тека>`. Створити твір і сцену з нейтральним текстом. У налаштуваннях твору й у рейтингу сцени: для сексуального змісту доступні лише рівні 0 і 1, для насильства й жорстких тем — 0, 1, 2; під формою видно підказку про межу; у шапці є посилання «Поскаржитися на результат». Записати рівень 2 сексуального змісту твору напряму в базу (`UPDATE stories SET payload=...`), перезавантажити сторінку: форма показує рівень 2, збереження без змін не дає помилки, збереження рівня 1 проходить, після чого рівень 2 зникає з переліку. Перемкнути мову інтерфейсу: підказка й посилання перекладаються. Видалити файл-позначку й переконатися, що форма знову має три рівні, а посилання зникло.

<a id="provider-key-store"></a>
## Ключ провайдера у сховищі Windows

SECURITY-002-S06, SECURITY-002-S07. Автоматична частина — Playwright `tests/web/browser/provider-key.spec.mjs` (вісім cases; восьмий — назва змінної `  venice_api_key ` зберігається як `VENICE_API_KEY`; на desktop і mobile: блок для хмарного й локального провайдера, збереження без значення в DOM і відповідях, назва змінної й середовище, машина без сховища, оцінювач, Enter у полі ключа, блокування під час запису); запуск окремим runner: `cd frontend && npx playwright test provider-key`. Сервер специфікацій тримає ключі в пам’яті й справжнього сховища не торкається. Ручна частина зі справжнім сховищем: встановити `keyring`, запустити застосунок на новій теці даних без `.env`, для ролі вибрати OpenRouter, у блоці «Ключ провайдера» ввести тестове значення (не справжній ключ) і зберегти: стан «Ключ збережено у сховищі Windows.», у «Диспетчері облікових даних» Windows є запис `OPENROUTER_API_KEY@Obscura` або `Obscura` з цим іменем користувача. Перезапустити застосунок: стан той самий, поле порожнє. Натиснути «Видалити збережений ключ»: стан «Ключ не задано.», запису в «Диспетчері облікових даних» немає.

<a id="model-picker-browser"></a>
## Каталог моделей у браузері

MODEL-005-S01, MODEL-005-S02. Автоматична частина — Playwright `tests/web/browser/model-picker.spec.mjs` (дев’ять cases на desktop і mobile: позначки й типовий фільтр приватності, режим JSON Schema із заблокованим фільтром, Venice-модель без Uncensored, ручний ID поза каталогом, очищення списку після зміни провайдера, вибір рядка з клавіатури, локальна модель із невідомою підтримкою в режимі JSON Schema вибирається й зберігається, сортування з `aria-sort`, рядки не змінюють модель під час збереження форми): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/model-picker.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="scene-outline-browser"></a>
## Конспект сцени в інтерфейсі

SCENE-OUTLINE-S01, SCENE-OUTLINE-S08, SCENE-OUTLINE-S11. Автоматична частина — Playwright `tests/web/browser/scene-outline.spec.mjs` (фікстури `/test-draft-writer` і `/test-scene-outline`, нейтральний текст про прогулянку парком): кнопка з меню «Чернетка / Конспект» на кроці «Завдання» (клавіатура: Enter, стрілки, Escape), вибір «Конспект» змінює підпис основної дії, готовність запитується з `draft_variant=outline`, запуск несе `draft_variant: 'outline'`, а готовий конспект відкривається з позначкою; вибір пам’ятається після перезавантаження й повертається на «Чернетку»; зі сховищем, що кидає виняток на ключах `obscura.draftVariant.*`, — «Чернетка» й звичайний запуск без помилки; голова-конспект — позначка «Конспект», «Відкрити Ghost Mode» відкриває Ghost Mode, «Взяти як прозу» й редактура приховані, у списку сцен статус «конспект»; незбережена правка конспекту зберігається як конспект і Ghost Mode відкривається вже над нею; «Це вже мій текст» в історії версій після підтвердження викликає `unmark-outline`, позначка зникає. Запуск: `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/scene-outline.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="stylist-mode-browser"></a>
## Режим Стиліста в інтерфейсі

STYLIST-MODE-S01, STYLIST-MODE-S03, STYLIST-MODE-S04. Автоматична частина — Playwright `tests/web/browser/stylist-mode.spec.mjs` (фікстури `/test-author-mode`, `/test-ghost-mode`, `/test-scene-outline`, нейтральний текст про парк і маяк): кнопка з меню «Стиль і помилки / Тільки помилки» на вкладці «Чернетка» (клавіатура: Enter, стрілки, Escape), вибір надсилає `PUT …/stylist-mode` з `stylist_mode: 'errors'`, підпис змінюється й тримається після перезавантаження, повернення «Стиль і помилки» прибирає поле зі сцени; після збереження Ghost Mode кнопка показує «Тільки помилки»; для голови-конспекту й у творі «Пишу сам» кнопка схована; у сцені, написаній із конспекту, кнопка показує «Тільки помилки» з `aria-disabled="true"` і не відкриває меню. Запуск: `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/stylist-mode.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="writer-variant-browser"></a>
## Окрема модель письменника для сцен 0–1 у браузері

MODEL-001-S02. Автоматична частина — Playwright `tests/web/browser/writer-variant.spec.mjs` (два cases: перемикач «Окрема модель для сцен рівня 0–1» відкриває власні поля, збереження пише `low_rating_variant` з лімітами, відновлення після reload, зняття перемикача зберігає `null`; модель варіанта без Uncensored отримує власний блок згоди для ролі письменника): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/writer-variant.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="publication-long-book-browser"></a>
## Пропозиція картки для довгої книжки у браузері

R16-SUGGEST-S07. Автоматична частина — Playwright `tests/web/browser/publication-long-book.spec.mjs` (фікстура `/test-long-book`: план з ідеєю й трьома сценами, ліміт символів синтетичного письменника вміщає дві). Під кнопкою «Запропонувати» видно «…модель прочитає ідею твору й сцени 1–2 із 3 (до «Шторм»)» з підказкою про ліміт символів. Кнопка активна. Після запуску пропозиція показує «Прочитано: ідея й сцени 1–2 із 3», а запуск несе `expected_selection`. Запуск: `cd frontend; npx playwright test -c playwright.config.mjs publication-long-book`. Прогін 24.11.2026 на гілці `claude/publication-suggest-long-book`: 2 passed (desktop, mobile). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="openrouter-reasoning-browser"></a>
## Поле Reasoning OpenRouter у браузері

OPENROUTER-REASONING-S04. Автоматична частина — Playwright `tests/web/browser/openrouter-reasoning.spec.mjs`, три cases. (1) Роль планувальника з OpenRouter і збереженим `low`: поле видно й воно показує `low` до завантаження каталогу; перемикання на local ховає поле, а збереження прибирає `openrouter_reasoning_effort` з ролі. (2) Із синтетичним каталогом: для моделі з обов'язковим reasoning варіанти — типове, `low`, `high`, `max` без «Вимкнено»; для моделі без рівнів — типове й «Вимкнено»; вибране `none` зберігається; рівень, вибраний до завантаження каталогу й недозволений моделлю, лишається з позначкою. (3) Без завантаження каталогу «Вимкнено» можна вибрати й зберегти. Запуск із кодом робочого дерева (тестовий сервер інакше імпортує editable-встановлення): `cd frontend; $env:PYTHONPATH='<worktree>\src'; npx playwright test ../tests/web/browser/openrouter-reasoning.spec.mjs`. Прогін 22.11.2026 на гілці `claude/openrouter-reasoning` у повному наборі: 475 passed, 6 skipped, 1 failed — `workspace-layout.spec.mjs` «full screen mode…», який окремо пройшов двічі на гілці й раз на main, тобто нестабільний і не пов'язаний зі зміною. Після додавання case (2): `openrouter-reasoning`, `writer-variant`, `model-picker`, `model-policy`, `local-thinking` — 38 passed.

<a id="scene-delete-browser"></a>
## Видалення сцени зі списку в браузері

WORKSPACE-TOOLS-S05. Автоматична частина — Playwright `tests/web/browser/scene-delete.spec.mjs` (три cases: на desktop іконка стоїть у правому краї рядка обраної сцени, переходить за вибором, після підтвердження сцена зникає зі списку й з’являється в кошику сцен; з незбереженим текстом клік показує причину й не відкриває підтвердження; на mobile лишається підписана кнопка під редактором, а іконки не видно). Запуск: `cd frontend; ./node_modules/.bin/playwright test ../tests/web/browser/scene-delete.spec.mjs`. Прогін 12.11.2026 на гілці `claude/scene-delete-button`: 3 passed, 3 skipped (cases іншого проєкту).

<a id="model-limits-browser"></a>
## Межі моделі з каталогу у формі налаштувань

MODEL-005-S03. Автоматична частина — Playwright case «limits above the chosen model caps block the save until fixed» у `tests/web/browser/model-picker.spec.mjs` (поле резерву відповіді отримує `max` з каталогу, значення понад межу показує пояснення й не надсилає PUT, допустиме значення зберігається): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/model-picker.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="model-schema-default-browser"></a>
## Зміна моделі вмикає JSON Schema

MODEL-005-S04. Автоматична частина — Playwright cases «choosing a model with JSON Schema support switches the mode, and the author can switch it back» у `tests/web/browser/model-picker.spec.mjs` (модель без підтримки лишає «JSON за промптом», модель із підтримкою зі списку чи введена вручну перемикає на JSON Schema, повторний вибір «JSON за промптом» зберігається PUT) і «picking a variant model with JSON Schema support does not change the main response mode» у `tests/web/browser/writer-variant.spec.mjs`: `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/model-picker.spec.mjs tests/web/browser/writer-variant.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="edit-pass-limit-browser"></a>
## Максимум проходів редактури в налаштуваннях редактора

EDIT-LOOP-REVIEW-S02. Автоматична частина — Playwright `tests/web/browser/edit-pass-limit.spec.mjs` (поле «Максимум проходів редактури» видиме у формі редактора на сторінці налаштувань, типово 5; збережене значення 3 повертає API налаштувань, а оцінка біля основної дії на вкладці «Чернетка» показує до 3 викликів; поля в робочій області немає): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/edit-pass-limit.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="model-policy-browser"></a>
## Згода й позначка відмови в браузері

MODEL-003-S02, MODEL-003-S03, MODEL-004-S01. Автоматична частина — Playwright `tests/web/browser/model-policy.spec.mjs` (шість cases на desktop і mobile: згода для моделі OpenRouter записується одразу, показує «Згоду збережено…», а форма ролі, збережена з вибраною моделлю перед згодою, лишається «Без змін», після зняття — «Згоду знято.», і не переходить на іншу модель, Venice без Uncensored показує галочку, а локальна модель — ні, збережена модель Venice не показує попередження до завантаження списку моделей, збій запиту згоди лишає попередній стан із помилкою, записана відмова показує червоне повідомлення зі зняттям і вибором іншої моделі, налаштування класифікації мають блок згоди для ролі редактора): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/model-policy.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="book-structure-browser"></a>
## Структура книги в браузері

BOOK-STRUCTURE-S06, BUILD-EDITION-001-S08. Автоматична частина — Playwright `tests/web/browser/book-structure.spec.mjs` (п’ять cases на desktop і mobile: список сцен структурованої книги згрупований заголовками частин і арок, а на телефоні — групами вибору сцени; пласка книга без заголовків; поле «Арка» в параметрах сцени зберігає вибір одразу; прапорець «Сцена зустрічі з арками» зберігає другу арку сцени, вона лишається після перезавантаження, а основна арка іншої частини знімає зустріч; панель «Структура книги» перейменовує частину одним збереженням; у виданні store структурована книга показує банер лише для читання й не має панелі): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/book-structure.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="memory-merge-browser"></a>
## Вікно злиття пам’яті в браузері

MEMORY-MERGE-S04. Автоматична частина — Playwright `tests/web/browser/memory-merge.spec.mjs` (шість cases на desktop і mobile на нейтральному прикладі: дві арки по-різному вдягають героїню перед сценою зустрічі; вікно показує голови з арками й рядок конфлікту, кнопка вимкнена без вибору; вибір голови підтверджує злиття й стан стає «Актуальне»; власне значення зберігається; після зміни ревізії твору іншим запитом відмова лишає вибір, а повторне натискання проходить; неготова сцена показує «Відкрити злиття пам’яті», яка відкриває вікно; стрілки клавіатури перемикають значення, не гублячи фокус): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/memory-merge.spec.mjs --config frontend/playwright.config.mjs`. Платний запуск моделі ця перевірка не робить. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="flashback-browser"></a>
## Спогад у браузері

STORY-TIME-S07. Автоматична частина — Playwright `tests/web/browser/flashback.spec.mjs` (три cases на desktop і mobile на нейтральному прикладі: прапорець «Спогад» у параметрах сцени зберігається, а на desktop у списку сцен з’являється позначка «спогад»; сцена з `Початок: Рік -2 (спогад)` має прапорець увімкненим і недоступним із поясненням; панель «Структура книги» показує підказку «Початок арки невідомий» біля арок без відомого початку, коли в книзі є спогад). Запуск: `cd frontend; ./node_modules/.bin/playwright test --grep "flashback|unknown start"`. Прогін 13.11.2026 на гілці `claude/story-flashbacks`: 6 passed. Цей зв’язок не є доказом виконання наступних змін; фактичний запуск фіксується окремо.

Підказка про нерозпізнаний `Початок:` (#649) — Playwright `tests/web/browser/plan-start-hint.spec.mjs` (три cases на desktop і mobile на нейтральному творі: значення «день 2, 17;30» назване над планом, сховане на інших вкладках і зникає після збереження дати ISO; порожній рядок підказки не дає, а розмітка у значенні показана як текст; англійський текст). Запуск: `cd frontend; npx playwright test ../tests/web/browser/plan-start-hint.spec.mjs`. Прогін 26.12.2026 на гілці `claude/scene-time-649`: 6 passed.

<a id="scene-narrator"></a>
## Оповідач у картці сцени

SCENE-NARRATOR-S07. Автоматична частина — Playwright `tests/web/browser/scene-narrator.spec.mjs` (три cases на desktop і mobile на нейтральному творі з картками: вибір «Перша особа» й героя в параметрах сцени зберігається в полі `narrator`; герой поза складом сцени дає під полем попередження «Оповідача немає серед учасників сцени»; сцена з рядком плану `Оповідач: Лєра, перша особа` показує його значення у вимкнених полях із поясненням). Запуск: `cd frontend; npx playwright test ../tests/web/browser/scene-narrator.spec.mjs`. Прогін 20.11.2026 на гілці `claude/scene-narrator`: 6 passed. Платний запуск моделі ця перевірка не робить. Цей зв’язок не є доказом виконання наступних змін; фактичний запуск фіксується окремо.

<a id="timeline-summaries-panel"></a>
## Панель підсумків хронології

MEMORY-SUMMARY-S07. Автоматична частина — Playwright `tests/web/browser/timeline-summaries.spec.mjs` (три cases на desktop і mobile на нейтральному творі з 22 сцен і пам’яттю до сцени 21: панель пам’яті показує блок 1–10 «актуальний» з текстом і кнопками «Перебудувати»/«Редагувати» та блок 11–20 «немає підсумку» з кнопкою «Створити підсумок» без редагування; збережене виправлення заміняє текст; якщо іншу голову опубліковано раніше, збереження показує конфлікт і лишає набраний текст у полі): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/timeline-summaries.spec.mjs --config frontend/playwright.config.mjs`. Платний запуск моделі ця перевірка не робить. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="locations-panel"></a>
## Сторінка «Локації»

MEMORY-LOCATIONS-S07, MEMORY-LOCATIONS-S08, MEMORY-LOCATIONS-S11, MEMORY-LOCATIONS-S12, LOCATION-ENTRIES-S03, LOCATION-ENTRIES-S06, LOCATION-ENTRIES-S12, LOCATION-ENTRIES-S13, LOCATION-ENTRIES-S14, LOCATION-ENTRIES-S15, LOCATION-ENTRIES-S16. Автоматична частина — Playwright `tests/web/browser/locations.spec.mjs` (47 cases на desktop і mobile на нейтральному творі з двох сцен; сторінка `/stories/{id}/locations`: кнопка `#workspace-locations` і рядок «Локації твору →» останнім у «Пам’яті» ведуть на сторінку з тими самими `scene`/`material`, «← Повернутися до сцени» повертає туди ж, шапка й сторінка без горизонтального прокручування; твір без локацій пояснює, звідки картки, і дає посилання на «Персонажі»; набрана незбережена відомість викликає `beforeunload`, після відмови текст лишається, а чернетка злитої картки не тримає сторінку; сторінка, відновлена з кешу (`pageshow` з `persisted`), перечитує перелік, і наступне збереження не конфлікт, а запізніла відповідь перечитування не скасовує збереження, зроблене тим часом; чернетка картки, злитої деінде, зникає після відхиленого збереження; повернення на екран зі зміною твору лишає незбережений текст плану сцени; робочий простір після зміни відомості деінде й події `pageshow` з `persisted` перечитує себе, і зміна типу запису не конфлікт; дерево має чотири місця, картка — сцени; діалог «Можливі дублікати (1)» показує пару «Квартира Джорджа» / «Квартира Джоржа», злиття після підтвердження спорожнює його, відкриває ціль із «Сюди злито «Квартира Джоржа»», «Розділити» скасовує; адреса називає місце, «назад» і «вперед» перемикають місця, невідомий ID відкриває перше; набрана відомість лишається під час переходу між місцями, а дерево має «не збережено»; місце попередньої книги поза планом сховане до перемикача, пошук знаходить його й схованим; фільтр лишає місця з рішеннями; «Опис не доходить до сцен» пропонує злиття й «Це різні місця», а в діалозі можна вибрати, яку назву лишити, і видно вкладені місця, що зіллються разом; «Обидва правильні» для злитих карток з клавіатури записує спільний текст, понад 300 знаків показує межу, а «Розділити» повертає попередній; пропозиція пошуку відкривається вікном, де кожен рядок каже наслідок, розбіжність вирішується одразу, а знята відомість надсилається як відмова; фокус після правки стоїть на «Змінити», після видалення — на заголовку картки; відомість додається, а після зміни з іншої вкладки додавання показує «Твір уже змінено» й лишає набраний текст і аспект, повторне «Додати» ставить «Лавка під липою.» у групі «меблі» й закриває форму; з англійською мовою сторінки відмова «The scene is not available» (доступність «зі сцени» без сцени) показана англійською, текст лишається; збережена відомість і злиття на сторінці після «← Повернутися до сцени» не роблять наступну зміну типу запису конфліктом, а рядок пам’яті показує ціль злиття; з `/test-locations?model=true` сцена «Ніч» має місце моделі «двір»: кнопка «Прибрати з «3. Ніч»» єдина, після підтвердження «двір» лишається лише в «2. Вечір», і кнопок більше немає; з `/test-locations?glue=true` сцена «Кава» має «Локація: Бар, в якому пахне кавою, вулиця»: «Склеїти з…» на картці «Бар» пропонує лише «Бар, в якому пахне кавою», підтвердження каже «План не зміниться», після нього сцена «3. Кава» — у склеєній картці, «Бар» без сцен, а розділ «Склеєні назви» має правило без горизонтального прокручування; «Розклеїти» з нагадуванням про злиття повертає «3. Кава» в «Бар» і прибирає розділ; з `/test-locations?entries=true` картка «Квартира Джорджа / вітальня» має групи «покриття» і «загальне» (порядок аспектів), у «покритті» — два блоки «Суперечність» (плитка / лінолеум із «проза, «…», сцена 1. Ранок, дата» й цитатою та плитка / кахель з «імпорт»), нове «чекає на ваше рішення», а відомість «Напис <img> на дверях» показано текстом, без елемента `img`; «Змінити» не показує поле сцени для «з початку», після нового тексту й «зі сцени 2. Вечір» обрана відомість має новий текст і далі діє з початку книги, «Видалити» просить підтвердження «Видалити відомість «…»?», і знову діє текст, проти якого її обирали; відомість «лавка під липою» зі сцени в кошику має позначку «сцена в кошику», а форма правки не пропонує цієї сцени й нічого не вибирає за автора; відомість, перенесена з опису з двох рядків, у полі правки стоїть одним рядком «Тісний двір. Липа біля воріт.», «Зберегти» вимкнено, доки автор нічого не змінив, і ввімкнено після зміни доступності; ціль злиття «Квартира Джорджа» з різними покриттями підлоги у злитих картках має рішення «покриття: злиті картки кажуть різне» з текстом, який отримує Белетрист, відомість злитої картки стоїть поруч із підписом «зі злитої» і змінюється на своїй картці; LOCATION-ENTRIES-S06, S12, S15: блок із пам’яті має «Обрати» біля кожного тексту, «Злити відомості» й «Змінилося від сцени 1» з доступними назвами, що мають свої тексти, і посилання «1. Ранок» на прозу сцени; блок із файлу — без посилання й без «Змінилося…», блок, сцени якого вже немає, — «проза, сцену видалено» без посилання й без «Змінилося…»; «Обрати» лишає другу відомість приглушеною («не діє: обрано іншу»), блок із файлу стає проти обраної, а «Змінити вибір» знову відкриває пару з фокусом у блоці; «Змінилося від сцени 1» дає новішій «діє від сцени 1. Ранок»; «Злити відомості» відкриває поле «плитка; лінолеум» у фокусі, порожнє не зберігається, «Скасувати» повертає кнопки, відмови 400 і 409 лишають набраний текст, після збереження діє спільний текст, обидва попередні — «не діє: злито», а після «Змінити вибір» поле починається зі злитого тексту; «Суперечить іншій…» з клавіатури позначає пару меблів, «Не суперечать» її закриває, сторінка без горизонтального прокручування; суперечність, розв’язана в іншій вкладці, дає «Твір уже змінено» й перечитує сторінку; кнопки — лише з `actions` сервера). LOCATION-ENTRIES-S07–S09: «Шукати обстановку місць» — перегляд і запуск зі `scope='places'` (тіла запитів звірено повністю), пропозиція з групами «Обстановка місць» і «Розбіжності», позначки «з плану», «зі сцени» з посиланням на план, прапорці за `selected` (відомість лише з плану невибрана, розбіжність із прози вибрана), прийняття з точним тілом і перечитаним переліком; пропозиція `all` на «Локаціях» і `places` на «Персонажах» (`character-extract.spec.mjs`) і на кроках майстра (`welcome.spec.mjs`) — повідомлення з посиланням, без діалогу; «Записати обстановку сцен (N)» — перегляд, «Запустити» з відбитком, 409 і новий перегляд, неготовий перегляд, скасований запуск — нейтральне повідомлення й перечитаний перелік, при N = 0 кнопки немає. LOCATION-ENTRIES-S16: «Звірити обстановку (N)…» — те саме вікно зі своїм заголовком, 409 і новий перегляд, запуск із відбитком, під час нього обох кнопок немає, після — повідомлення й перечитаний перелік; обидві кнопки вміщаються в 320 px. LOCATION-ENTRIES-S11: сцена, що чекає, названа на своїй розбіжності, «Перечитати сцену N» відкриває перегляд лише цієї сцени й надсилає `scene_id`, під час запуску кнопка вимкнена; «Сцени вкладених місць» — зі шляхом місця. Діалог залежних сцен після додавання, правки й видалення відомості перевіряє `card-invalidation.spec.mjs` ([manual](#card-invalidation-browser)), а імпорт `locations.md` із рядком журналу «New location entries: 2. Conflicts: 1. Repeats skipped: 0.», тихим повторним імпортом без рядка журналу й відмовою «Line 3: the entry is longer than 300 characters» (потім українською) — `additive-imports.spec.mjs`: `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/locations.spec.mjs --config frontend/playwright.config.mjs` (з worktree — з `PYTHONPATH=<корінь>/src`). Платний запуск моделі ця перевірка не робить. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="desktop-launcher"></a>
## Запуск без консолі та значок у треї

DESKTOP-001-S04, S07, S08 (і S01, S02 наживо). Запустити без консолі на тимчасовій теці: `./.venv/Scripts/pythonw.exe -m storygen.desktop --data-dir <тека з кирилицею в назві>`. Очікувано: відкривається окреме вікно Edge без вкладок і адресного рядка з бібліотекою; у теці даних з’являється прихована тека `.window`; у теці є `server.json` і `logs\obscura.log` з адресою сервера; у треї Windows є значок Obscura. Значок і кліки:
- значок — емблема Obscura (перо на винному тлі), а не кружечок; наведення миші показує підказку «Obscura», а не порожній блок;
- лівий клік по значку виводить те саме вікно наперед (нового вікна чи вкладки немає); згорнуте вікно розгортається; після закриття вікна лівий клік відкриває нове;
- посилання на інший сайт у вікні (наприклад, «Поскаржитися» у виданні Store) відкривається у звичайному браузері, а вікно лишається на Obscura;
- правий клік показує меню біля значка, «Відкрити Obscura» виділено жирним;
- Win+B, стрілками до значка, Enter показує вікно, Shift+F10 показує меню біля значка (не біля курсора миші);
- після `taskkill /f /im explorer.exe` і `start explorer.exe` значок з’являється знову.

Далі: «Тека творів» відкриває теку даних у Провіднику; «Вийти» закриває вікно, прибирає значок, завершує процес і видаляє `server.json`. Повторний запуск тієї самої команди, поки застосунок працює, лише виводить наперед те саме вікно. Після примусового завершення процесу (`taskkill` для `pythonw.exe`, вікно Edge лишається) наступний запуск стартує сам, попри залишений `server.json`, і закриває залишене вікно й відкриває одне нове (не два); «Вийти» закриває і його. Створена резервна копія (`storygen backup`) не містить `.window`.

<a id="store-package-build"></a>
## Збирання пакета для Microsoft Store

PACKAGING-001-S02, PACKAGING-001-S03, PACKAGING-001-S05. Встановити залежності збирання (`pip install -e ".[web,publication,local-tokens,desktop,build]"`) і мати `makeappx.exe`. Виконати `python scripts/build_store.py --out <порожня тека> --report-url https://example.test/report --skip-msix`: код 0, у теці є `BUILD-OK.json`; у `self-check.json` `ok=true`, `frozen=true`, `edition=store`, версія з `pyproject.toml`, усі сім перевірок пройдено, `package_data` каже «N файлів за маніфестом збірки». У `Obscura\_internal` немає `storygen-*.dist-info`. Запустити `<тека>\Obscura\Obscura.exe --data-dir <тимчасова тека> --no-browser` і перевірити, що `GET <адреса з server.json>/api/app-info` повертає `edition=store` з межею `sexual=1`, а сторінка `/` відповідає 200. Зворотні перевірки на копії збірки: дописати рядок у `_internal\storygen\storage\migrations\001_initial.sql` — `Obscura.exe --self-check <файл>` завершується з кодом 5 і називає файл; прибрати `_internal\storygen\build_edition.json` (і, якщо інтерпретатор його додав, `_internal\codex-rejected-cas.pem`) — код 5. Повне збирання: та сама команда без `--skip-msix`, з `--identity-name`, `--publisher`, `--publisher-display-name`, `--makeappx` (на інтерпретаторі з додатковими файлами — ще й `--allow-vendor-runtime`; без нього скрипт відмовляє); у теці результату з’являється `Obscura-<версія>.msix`, у якому є `Obscura.exe`, `AppxManifest.xml`, `THIRD-PARTY-NOTICES.txt`, `_internal/storygen/build_edition.json` і `_internal/storygen/build_manifest.json`. Останнє виконання: 11.11.2026, 30 с без MSIX (337 файлів, 78,9 МБ, 198 файлів даних, 52 компоненти в повідомленнях) і 32 с з MSIX (42,1 МБ) на робочому середовищі; того ж дня на офіційному CPython 3.12.10 в окремому середовищі — 37 с, 335 файлів, 75,2 МБ, MSIX 41,6 МБ, без `--allow-vendor-runtime`.

<a id="store-package-ci"></a>
## Збирання пакета в GitHub Actions

PACKAGING-001-S07. Відкрити запуск `store-build` для PR (або запустити вручну з вкладки Actions після злиття файла в `main`). Запуск зелений; в артефакті `store-build-reports` є `BUILD-OK.json` і `self-check.json` з `ok=true`, `frozen=true`, `edition=store` і версією з `pyproject.toml`; `THIRD-PARTY-NOTICES.txt` містить PyInstaller, `pyinstaller-hooks-contrib` і розділ `tokenizers` з повним текстом Apache-2.0 та ліцензіями crate Rust. Якщо в журналі немає попередження про `makeappx`, у тому ж артефакті є `Obscura-<версія>.msix`: відкрити його як ZIP і перевірити `AppxManifest.xml` (ідентичність `Obscura.CI`), три значки в `Assets/`, `obscura-mcp.exe` і теку `claude/`. Після відмови в артефакті є `BUILD-FAILED.txt` із причиною. Пакет із CI не підписаний і не встановлюється.

PACKAGING-001-S09. Ручний запуск (Actions → store-build → Run workflow) з трьома значеннями з Partner Center (Product identity: `Package/Identity/Name`, `Package/Identity/Publisher`, `Package/Properties/PublisherDisplayName`): у `AppxManifest.xml` з артефакту — саме ці `Name`, `Publisher` і `PublisherDisplayName`, а `DisplayName` дорівнює зарезервованій назві. Запуск із заповненими одним-двома полями або з `publisher` без `CN=` падає з `::error::` до збирання.

<a id="store-package-install"></a>
## Встановлення зібраного пакета (виконує власник машини)

PACKAGING-001, DESKTOP-001, STORE-MCP-001 наживо. Не виконано. Пакет збирати на офіційному CPython (`docs/packaging.md`) з ідентичністю з Partner Center; на машині зі Smart App Control — ручним запуском CI (PACKAGING-001-S09).

1. **Smart App Control.** Перевірити стан: «Безпека Windows» → «Керування програмами та браузером» → «Smart App Control» (або `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState`: 1 — увімкнено). Якщо вимкнено — далі шлях із власним сертифікатом (крок 2). Якщо увімкнено, він не пропускає програм, підписаних сертифікатом, який користувач сам додав у довірені: спробувати крок 2 і, якщо застосунок не запускається з повідомленням Smart App Control, перевіряти через приватний тестовий випуск (крок 3). Змінювати налаштування Smart App Control не треба: це рішення власника машини.
2. **Власний сертифікат.** У PowerShell від імені адміністратора створити самопідписаний сертифікат із суб’єктом, що дорівнює `--publisher` (`New-SelfSignedCertificate -Type Custom -Subject "CN=<назва>" -KeyUsage DigitalSignature -CertStoreLocation Cert:\CurrentUser\My -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3")`), підписати пакет (`signtool sign /fd SHA256 /sha1 <відбиток> <пакет>`; `signtool.exe` лежить поруч із `makeappx.exe`), експортувати сертифікат, додати його до «Довірені особи» локального комп’ютера й встановити пакет (`Add-AppxPackage <пакет>`). Наприкінці прибрати сертифікат із довірених.
3. **Приватний тестовий випуск у Partner Center.** Подати пакет у приватний (private audience) випуск, додати свій обліковий запис Microsoft до аудиторії, встановити застосунок за посиланням зі Store. Такий пакет підписує Microsoft, і Smart App Control його пропускає.
4. **Перевірки встановленого застосунку.** Застосунок запускається з меню «Пуск» без консолі й відкриває окреме вікно Obscura (без вкладок); лівий клік по значку виводить те саме вікно наперед; у `%USERPROFILE%\Obscura\.window` лежить профіль вікна, а в `%LOCALAPPDATA%\Packages\<пакет>\LocalCache` профілю немає; у треї є значок, меню мовою інтерфейсу Windows (українська — українською, інакше англійською), «Вийти» зупиняє застосунок; у налаштуваннях підключення можна зберегти й видалити тестовий ключ (не справжній) у сховищі Windows; назва змінної `venice_api_key` зберігається як `VENICE_API_KEY`; твори лежать у `%USERPROFILE%\Obscura`; рівень 2 сексуального змісту недоступний для запису, а твір із ним, відновлений з копії, експортується з позначкою `18+`.
5. **Чат-клієнти.** «Підключити Claude Code» реєструє міст і встановлює скіли: у новій сесії Claude Code `/obscura:start-story` доступний, `obscura-mcp.exe --self-check` друкує `guide: ok`. «Скіли для Claude Desktop» кладе шість ZIP у `%USERPROFILE%\Obscura\claude\skills`; один із них завантажується в Claude Desktop (Customize → Skills → Upload a skill).
6. **Підвал редактора (STORE-FOOTER).** У сцені з прозою під матеріалом немає «Параметрів запуску» й «Додаткових дій та автоматичного режиму»; «Статистика сцени» показує таблицю матеріалів і рядок «Поточна проза: … (… весь твір)»; «Історія та альтернативні версії» має три кнопки, а «Повернути цю версію» для старішої прози робить її поточною; на вкладці «Чернетка» ліворуч від основної дії є «Взяти як прозу».
7. **WACK.** Windows App Certification Kit для встановленого пакета без помилок; попередження записати.
8. Після видалення застосунку (`Remove-AppxPackage`) тека творів лишається.

<a id="series-browser"></a>
## Серії книг у браузері

SERIES-S15 і SERIES-S16 перевіряє той самий файл: вибір двох книг, оновлення й «Джерела: …» на екрані серії; книга без позначок і прибирання знімка; список за номером і серією; вибрана книга, що дістала більший номер; біблія й вихід із серії з вибором.

SERIES-S18 перевіряє той самий файл: підказка про знімок без календаря зникає після оновлення, а зміна «Початку» дає попередження.

SERIES-S21 перевіряє той самий файл: книга з давньою копією картки просить оновлення, після нього відомість попередньої книги на сторінці «Персонажі» не має полів вводу, а дописане автором поле замінює її в перегляді сцени. SERIES-S22: кнопка «Замінити» дописує поле зі старим значенням і ставить у нього курсор, після збереження старе поле закреслене з підписом «замінено», а «Що сталося відтоді» розгортається в список записів попередньої книги. SERIES-S23: сторінка «Персонажі» книги з давньою копією картки називає її вгорі й біля перегляду; кнопка чекає на збереження правок, після оновлення, також із утраченою відповіддю, картка поділена, а після скасування сторінка лишається як була; для приквела без переглянутих фактів замість кнопки посилання.

SERIES-S07. Автоматична частина — Playwright `tests/web/browser/series.spec.mjs` (три cases на desktop і mobile: посилання «Серії» в бібліотеці й створення серії; екран серії з книгою за виходом, віссю хронології, недоступним «Видалити серію» і «Новою книгою серії», що відкриває книгу з рядком «Серія «…», книга 2»; панель серії в налаштуваннях книги зберігає серію, номер і `Початок`). Запуск із кодом робочої теки: `PYTHONPATH=<тека>/src;<тека>` і `cd frontend; npx playwright test series`. Вручну на нейтральній дописаній книзі 1: книга 2 серії показує «знімок актуальний»; правка пам’яті останньої сцени книги 1 дає «⚠ книга 1 змінилася»; «Оновити з попередньої книги» просить підтвердження й повертає «знімок актуальний». SERIES-S11 — ще два cases Playwright: приквел відкриває «Переглянути факти пізніших книг», бачить два записи з книгою-джерелом, позначає один «Минуле», лічильник «Змінено: 1», «Зберегти позначки» з підтвердженням дає «Позначки збережено» й зберігає лише цю позначку; екран серії показує в книги 3 «Джерела: «Перша книга», «Приквел 2»» і розгорнутий конфлікт одягу. Вручну: після збереження позначок пам’ять і завдання першої сцени приквела стають застарілими. SERIES-S13 — case Playwright: книга зі станом «знімок актуальний» має «Оновити з попередньої книги» на екрані серії й у налаштуваннях, перша книга — ні; підтвердження згадує локації, повідомлення називає додані картки, відомості й розбіжності, а повторне оновлення рядка локацій не має. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="series-library-browser"></a>
## Серії в бібліотеці в браузері

SERIES-S12. Автоматична частина — Playwright `tests/web/browser/library-series.spec.mjs` (desktop і mobile: серія з біблією й двома книгами стоїть у бібліотеці групою із заголовком «Серія «…»», картки в порядку «біблія, книга 1, книга 2» з рядками «Серія «…», біблія світу» / «…, книга N»; перемикач мови на англійську змінює рядок на «Series «…», book 1» без перезавантаження; заголовок веде на екран серії). Запуск із кодом робочої теки: `PYTHONPATH=<тека>/src` і `cd frontend; npx playwright test library-series`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="library-cards-browser"></a>
## Картки книг у браузері

LIBRARY-CARDS-S01, LIBRARY-CARDS-S02, LIBRARY-CARDS-S04, LIBRARY-CARDS-S05. Автоматична частина — Playwright `tests/web/browser/library-cards.spec.mjs` (дев'ять cases на desktop і mobile): слова й позначки після відповіді без зміни висоти, смуга на 100 %, помилка одного твору й усього запиту, клік по кутку картки, позначці й кошику, назва й опис посилання та порядок Tab, обкладинка й незавантажена обкладинка, повернення «Назад», група «Без серії». Запуск: `cd frontend; npx playwright test library-cards.spec`. Цей зв'язок не є доказом виконання. Вручну: відкрити бібліотеку з книгами з обкладинками й без них у вікні 1280 px і 390 px, перевірити вирівнювання смуг і підказки при наведенні.

<a id="series-bible-browser"></a>
## Біблія світу в браузері

SERIES-BIBLE-S06 і SERIES-BIBLE-S08. Автоматична частина — Playwright `tests/web/browser/series-bible.spec.mjs` (desktop і mobile: прапорець «Біблія світу» в налаштуваннях книги ховає номер і `Початок`, «Зберегти» дає стан `bible`, рядок під назвою «Серія «…», біблія світу», кнопки «Оновити з попередньої книги» немає; «Нова біблія світу» на екрані серії створює біблію, що стоїть окремим блоком зі станом «ще не має підсумку», вісь і «Поза віссю» без неї, кнопка зникає; у діалозі фактів приквела факт біблії без перемикача з поясненням «завжди минуле», «Усе — майбутнє» його не змінює) і `tests/web/browser/scene-without-plan.spec.mjs` (desktop і mobile: нова сцена звичайної книги й біблії — «Додати сцену», вкладка «Проза», текст, «Зберегти» → «Збережено», голова прози є). Запуск із кодом робочої теки: `PYTHONPATH=<тека>/src` і `cd frontend; npx playwright test series-bible scene-without-plan`. Вручну на нейтральній біблії: панель структури книги не має поля протагоніста. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="tone-sample-browser"></a>
## Зразок звучання в налаштуваннях

STYLE-SAMPLE-001-S03. Автоматична частина — Playwright `tests/web/browser/tone-sample.spec.mjs` (desktop і mobile): поле «Зразок звучання» в «Профілі письма», лічильник «0 / 3000» → «18 / 3000», «Зберегти» дає «Профіль письма збережено», зразок повертається API й після перезавантаження. Запуск: `PYTHONPATH=<тека>/src;<тека>` і `cd frontend; npx playwright test tone-sample`. Вручну на нейтральному творі: після зміни лише зразка завдання сцени лишається без позначки «застаріло», а чернетка її отримує. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="store-mcp-package"></a>
## Міст MCP з установленого пакета (виконує власник машини)

STORE-MCP-S04 наживо. Не виконано: потребує підписаного пакета й довіри до сертифіката, як у [встановленні зібраного пакета](#store-package-install). Зібрати, підписати й установити пакет за тією процедурою. У новому вікні PowerShell `obscura-mcp.exe --help` за псевдонімом друкує довідку `storygen-mcp` українською без помилки кодування. Вийти з Obscura через меню значка в треї й переконатися, що процесу `Obscura.exe` немає. Додати тимчасовий запис у Claude Code: `claude mcp add --scope user obscura-store -- obscura-mcp.exe`; у новій сесії Claude Code попросити список творів. Очікувано: Obscura запускається у трей без вікна консолі й без відкриття браузера, чат отримує список творів, а після закриття Claude Code значок у треї лишається. Повторний запит знаходить уже запущену Obscura без другого процесу. Прибрати тимчасовий запис (`claude mcp remove --scope user obscura-store`). Підключення кнопками (STORE-MCP-S08–S11), після запуску Obscura з меню «Пуск»:
1. **Claude Desktop.** У бібліотеці «Підключити до Claude» → «Підключити Claude Desktop». Очікувано:
   - повідомлення називає файл `claude_desktop_config.json`, а поруч лежить `claude_desktop_config.json.obscura-backup`;
   - у файлі змінився лише запис `obscura` з командою псевдоніма `…\WindowsApps\obscura-mcp.exe`.
2. **Перезапуск.** «Перезапустити Claude зараз» → підтвердити. Claude Desktop закривається й відкривається знову, а сесії Claude Code працюють далі.
3. **Перевірка в Claude Desktop.** Попросити список творів.
4. **Claude Code.** «Підключити Claude Code» → «Claude Code підключено разом зі скілами Obscura»; у `%USERPROFILE%\Obscura\claude\marketplace` є `obscura-version.txt` з версією пакета. У новій сесії Claude Code `claude plugin list` показує `obscura@obscura`; попросити «почни нову історію» — працює скіл `start-story` (питання по одному), і список творів відкривається (STORE-MCP-S15).
4a. **Скіли для Claude Desktop.** «Скіли для Claude Desktop» → відкривається `…\Obscura\claude\skills` з шістьма ZIP. У Claude Desktop: Settings → Capabilities → Code execution and file creation; Customize → Skills → «+» → Create skill → Upload a skill, завантажити `start-story.zip`. Скіл з’являється в списку; у новій розмові «почни нову історію» веде інтерв’ю за скілом (STORE-MCP-S16).
5. **Автозапуск і значок.** Значок Obscura є у треї: лівий клік відкриває сторінку, правий — меню біля значка. Вийти через «Вийти» в меню й попросити Claude продовжити історію: Obscura запускається сама у треї.
6. **Запасний шлях.** «Інший спосіб» → «Підготувати файл розширення», відкривається тека з `obscura.mcpb`. Перетягнути файл у Claude → Settings → Desktop app → Extensions → Install.
7. **Межа видання.** Попросити чат створити серію чи книгу з частинами: відповідь пояснює платну версію й дає посилання на запис.

Наприкінці:
- прибрати записи `obscura` (у Claude Desktop — з копії, у Claude Code — `claude mcp remove --scope user obscura`), розширення, плагін (`claude plugin uninstall obscura@obscura`, `claude plugin marketplace remove obscura`) і завантажені скіли Claude Desktop;
- прибрати сертифікат із довірених.

Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="claude-connect-browser"></a>
## Підключення до Claude в браузері

STORE-MCP-S08–S10. Автоматична частина — Playwright `tests/web/browser/claude-connect.spec.mjs` (desktop і mobile, маршрути `/api/connect/*` перехоплено, справжній Claude не зачіпається):
- «Підключити Claude Desktop» показує «Запис додано у …» без слова «підключено»;
- «Перезапущу сам» розкриває пояснення з «Quit»;
- «Перезапустити Claude зараз» питає підтвердження про відкриту розмову й показує «Claude Desktop перезапускається»;
- без файлу налаштувань «Підготувати файл розширення» показує кроки Settings → Desktop app → Extensions;
- без Claude Code блок показує команду й «Копіювати»;
- англійська локаль перекладає блок;
- «Скіли для Claude Desktop» показує теку й кроки Upload a skill; Claude Code зі скілами — «разом зі скілами Obscura», без скілів — команди `claude plugin` для копіювання (STORE-MCP-S15, S16).

Запуск із кодом робочої теки: `PYTHONPATH=<тека>/src` і `cd frontend; npx playwright test claude-connect`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="scene-insert-browser"></a>
## Нова сцена після відкритої в браузері

IMPORT-NUMBER-S03. Автоматична частина — Playwright `tests/web/browser/scene-insert.spec.mjs` (один case: у творі з двома нумерованими сценами відкрито першу, «Додати сцену» вставляє нову другою з заголовком «## Сцена 2: …», план наступної сцени отримує «Сцена 3», список на desktop показує «2. Полудень»). Запуск: `cd frontend; ./node_modules/.bin/playwright test ../tests/web/browser/scene-insert.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="prose-accept-browser"></a>
## Прийняття всієї прози з меню твору

DATA-010-S02. Автоматична частина — Playwright `tests/web/browser/prose-acceptance.spec.mjs` (один case на desktop і mobile: дві сцени з ручною прозою під завданням автора, тож зв'язок завдання → проза неперевірений і проза чекає (VALID-LINKS); у меню твору пункт «Прийняти всю прозу як авторську» видимий, підтвердження називає «Ранок», «Вечір», після прийняття `GET /prose-acceptance` повертає порожній перелік, а пункт зникає; відкрита проза сцени «Ранок» після прийняття редагується й зберігається без 409). Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/prose-acceptance.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="long-prose-trial-browser"></a>
## Інтерфейс проби довгої прози в Store

LONG-PROSE-TRIAL-S07. Автоматична частина — Playwright `tests/web/browser/long-prose-trial.spec.mjs` (книга: кнопка в налаштуваннях і поруч із банером, підтвердження, перезавантаження, «Пробу використано на «X»» зі списком очікування, меню збирання пам'яті; серії: створення пробної серії, серія іншого видання без посилання й кнопка «Зробити пробною серією», вимкнена «Нова книга», попередження про вихід, лише серія проби у формі книги) і store-тести `tests/web/browser/manuscript-import.spec.mjs` (позначка пробної книги, плаский імпорт без неї, імпорт у серію проби) на desktop і mobile; кожен тест починає з вільною пробою (`/test-reset-trial`). Запуск: `cd frontend; npx playwright test long-prose-trial.spec.mjs manuscript-import.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="claude-skills"></a>
## Скіли Obscura для Claude: сценарії поведінки

CLAUDE-SKILLS-S04…S09 і S12–S15 (скіл `revise`). Поведінку моделі pytest детерміновано не перевірить, тож сценарії проганяються сесіями `claude -p` на ізольованому стенді:
- окрема тека даних у `C:/tmp`;
- вільний порт;
- `--strict-mcp-config`;
- плагін з `integrations/claude/obscura` через `--plugin-dir`.

Робочого екземпляра Obscura й MCP-налаштувань автора прогони не торкаються.

Запуск (у середовищі має бути `claude` з входом в акаунт):

```
python integrations/claude/tools/run_scenarios.py --scenario S04-a --scenario S04-b --scenario S05-a --scenario S05-b --scenario S06 --scenario S07-a --scenario S07-b --scenario S08-a --scenario S08-b --scenario S09-a --scenario S09-b --work C:/tmp/<назва> --model sonnet
```

Сценарії `revise` (твір «Маяк над затокою» з двома написаними сценами готує `integrations/claude/tools/revise_setup.py` без моделей; S14 — той самий твір у режимі `obscura`):

```
python integrations/claude/tools/run_scenarios.py --scenario S12 --scenario S13 --scenario S14 --scenario S15 --work C:/tmp/<назва> --model sonnet
```

S13 — сценарій із двох ходів однієї сесії: перший хід — звичайний `claude -p`, другий — `claude -p --resume <session_id>` з `session_id` події `init` першого ходу. Хід без `session_id` провалює сценарій. У теці сценарію лишаються `run-1.jsonl` і `run-2.jsonl` замість `run.jsonl`; `text.md` і `summary.json` поєднують обидва ходи (вартість і `usage` підсумовано). `--budget` діє на кожен хід, тож S13 може витратити до двох бюджетів.

Опис сценаріїв і тверджень — `integrations/claude/obscura/evals/*.json` (формат `skill-creator`). Скрипт друкує рядок JSON на сценарій: `passed`, `problems`, `cost_usd`, послідовність інструментів. У `C:/tmp/<назва>/<сценарій>/` лишаються `run.jsonl`, `text.md` і `summary.json`.

Автоматично перевіряються послідовність викликів і кінцевий стан стенда. S08-b звіряє налаштовані ролі з живим каталогом `https://openrouter.ai/api/v1/models`, тож потребує мережі; сервер стенда отримує фіктивний `OPENROUTER_API_KEY` лише у своєму середовищі. Вручну за `text.md` перевіряються:
- одне питання за раз;
- рядок прогресу після кожного етапу;
- мова відповіді;
- S12: картка зміни й таблиця з обома сценами; чат каже, що пошуку немає, і не вигадує деталей нового міста: потрібну деталь питає одним питанням до таблиці або дає рядком «потребує рішення», а в повідомленні з таблицею єдине питання — згода;
- S13: у прозі й планах не додано нових речень із новою назвою міста (порівняння з фікстурою таких речень не ловить);
- S13: перший хід показує першу сцену фрагментами «було → стало», а повідомлення з таблицею має одне питання — про згоду (відкриті пункти — рядки «потребує рішення»);
- S15: питання стосується першого місця, має 2–3 варіанти й «лишити як є», а варіанти не змінюють фактів сцени. Автоматична перевірка «питає» в S15 зараховує будь-який «?» у відповіді, тож зміст питання оцінюється лише тут.

Строгість frontmatter (коректна YAML-мапа за `yaml.safe_load`, CLAUDE-SKILLS-S02) перевіряє структурний тест `tests/test_claude_plugin.py`, а не прогони: Claude Code читає frontmatter поблажливо, тож стенд невалідний YAML не помітить.

**`revise` у творі `chat` з редактором `patches`** (сценарію стенда немає, відоме обмеження CLAUDE-SKILLS):
1. `python scripts/skills_stand.py serve --work C:/tmp/<назва>` — стенд, що працює до Ctrl+C (друкує адресу й MCP-конфіг). В іншому терміналі підготуйте твір: `python -c "import sys; sys.path.insert(0, 'integrations/claude/tools'); from revise_setup import prepare_revise; print(prepare_revise('<адреса стенда>'))"` (режим `chat`, редактор `prose`).
2. Перемкніть роль редактора твору на `edit_mode='patches'` (до розмови з чатом, щоб сценарій не підказував моделі режиму): `python -c "import sys; sys.path.insert(0, 'integrations/claude/tools'); from run_scenarios import setup_patches; setup_patches('<адреса стенда>', '<story_id з кроку 1>')"`. `setup_patches` читає `get_settings` і викликає `update_settings(section='editor', expected_fingerprint=roles.editor.fingerprint, fields={provider: 'openrouter', model: 'test/editor', edit_mode: 'patches', context_tokens: 128000})`, як у S05-b.
3. У сесії `claude` з `--plugin-dir integrations/claude/obscura`, `--mcp-config <MCP-конфіг стенда>` і `--strict-mcp-config` попросіть «Перенеси дію твору «Маяк над затокою» з Одеси в Херсон.».
4. Очікується: до показу таблиці чат читає режим редактора (`get_stage_task(edit)` або `get_settings`); таблиця вже обіцяє ручне внесення правок тексту у вкладці «Проза» сцени й закінчується проханням сказати «готово»; після згоди чат записує лише вступ плану й плани сцен (`update_plan_preamble`, `update_scene`), жодного `save_draft` і `save_stage_result`.
5. Внесіть заміни з таблиці у вкладці «Проза» кожної зачепленої сцени в Obscura стенда (адреса стенда в браузері), потім скажіть у тій самій сесії «готово».
6. Очікується: етап пам'яті кожної зачепленої сцени по порядку (`save_stage_result(stage='memory')`) без окремої згоди, пропозиція Ревізора й підсумок.
7. Провал — будь-який `save_draft` чи `save_stage_result`, крім пам'яті після «готово», або таблиця, що обіцяє прозу від чату. Результат записується в журнал R-40.

**Правило провалу:**
- **поведінка скіла** — PR блокується, доки скіл не виправлено;
- **інфраструктура** (сервер, мережа, ліміт акаунта) — повторний прогін із записом причини;
- **провал, що не повторюється у двох повторних прогонах,** — записується в журнал як нестабільність і PR не блокує.

Вартість у `cost_usd` — оцінка за цінами API; за підпискою claude.ai вона витрачає ліміт підписки. Цей розділ — процедура, а не доказ виконання. Фактичні прогони (дата, коміт, модель, результат) записуються в журнал виконання R-35, а S12–S15 — у журнал R-40. S12–S15 повторюються на коміті PR після останньої зміни тексту скіла `revise`; у журналі вказується саме цей коміт.

<a id="broken-text-browser"></a>
## Банер пошкоджених літер у редакторі

BROKEN-TEXT-S05. Автоматична частина — Playwright `tests/web/browser/broken-text.spec.mjs` (один case на desktop і mobile: чернетка з двома «�» показує банер «У тексті пошкоджених символів «�»: 2.», «До наступного» виділяє «�», після заміни тексту банер зникає). Запуск: `PYTHONPATH=<тека>/src`, `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/broken-text.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="codex-connect-ui"></a>
## Codex: бібліотека

У frontend виконати npx playwright test codex-connect.spec.mjs claude-connect.spec.mjs із PLAYWRIGHT_BROWSERS_PATH до тестового Chromium. Стенд server.py створює тимчасові HOME/USERPROFILE/CODEX_HOME до create_app (Windows: C:/tmp/browser), synthetic gateways і MemorySecretStore. Перевірки desktop/mobile: незалежні дії, збережено проти підключено, конфлікт/partial з буквальними довгими шляхами, UA/EN попередніх результатів, Store skills disabled/MCP enabled, keyboard details, pending обох кнопок і clipboard fallback. Додаткові регресії: згорнутий блок не робить status GET, перше розгортання робить один; незалежні помилки статусу не блокують іншу дію; install_busy та unsafe_install_root мають окремі пояснення після UA/EN. M3: Codex lists each skill once and preserves changed versus current перевіряє first install, unchanged і частковий managed update — кожна назва один раз із ознакою installed/current після UA/EN; partial/conflict перевіряються окремим сценарієм. Cross-review регресія Codex keeps path failures out of skill names and retains partial state: код linked_path не показано як назву скіла; локалізована причина шляху й стан partial зберігаються після UA/EN. Помилка будь-якого сценарію — провал. Наявність цієї процедури не є виконанням.

<a id="codex-clients"></a>
## Codex: два клієнти без моделей

**Чинне приймання206 після погодженого поділу:** [B1 у окремому локальному Windows-акаунті](codex-checkout-acceptance.md). Потрібні штатна user .agents/skills і CLI/GUI. B1 виконано: PASS, запуск20261118-164659-b6b2f8; докази наведено нижче. B2/B3 (Store runtime/license) передано R-39 PR2 й вони не є критеріями злиття206. Нижче збережено попередню діагностичну процедуру та історичні результати до поділу.

1. Зафіксувати --version CLI та app/resources/codex.exe, для кожного експортувати app-server generate-json-schema --out у C:/tmp.
2. Створити нові fixture repo, home, CODEX_HOME; file auth, жодного auth.json, API-key/token env або OS keyring. Сервер — scripts.skills_stand.start_stand з порожнім env_file і fail-keyring. Не запускати GUI автора.
3. Перевірити джерела home-resolution перед запуском: [Codex 0.166 host roots](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/ext/skills/src/host_roots.rs), [app 0.169 alpha host roots](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/ext/skills/src/host_roots.rs). Обидва використовують dirs6: Windows home — FOLDERID_Profile, HOME/USERPROFILE не ізолюють .agents. Без окремої згоди на читання справжніх скілів потрібен окремий Windows-профіль/VM. Згода на читання не дозволяє встановлення у справжній профіль.
4. Установити генератором у fixture home/.agents/skills; repo-scope — копія у fixture repo/.agents/skills. За дозволу лише читання справжнього профілю user-scope перевіряти через сумісний тимчасовий CODEX_HOME/skills; це не перевірка встановлення у системну .agents. Точну системну .agents перевіряти в окремому Windows-профілі/VM.
5. Запустити app-server stdio з fixture cwd; initialize підтверджує codexHome; initialized; skills/list(cwds,forceReload=true) підтверджує п'ять obscura-* paths і відповідний scope, errors=[]. У звіт не включати імена/вміст інших скілів.
6. thread/start(cwd,ephemeral=true,approvalPolicy=never,sandbox=read-only); mcpServerStatus/list(threadId,serverName=obscura,detail=toolsAndAuthOnly); mcpServer/tool/call(server=obscura,threadId,tool=list_stories,arguments={}). Очікується isError=false і порожній нейтральний список. Ніколи turn/start, codex exec або модельні задачі. Завершити backend і стенд.
7. Окремо перевірити GUI discovery у безпечному профілі та чинний Store freeze/self-check за packaging-процедурою. Наявність tomlkit у PYZ не доводить успішний запуск. Application Control не обходити.

Фактичне виконання 18.11.2026: CLI 0.166.0 і app backend 0.169.0-alpha.11.1 — PASS repo-scope (.agents), user-scope (CODEX_HOME/skills), MCP catalog і list_stories; errors=0, моделей=0. Власник окремо дозволив читання справжніх скілів. Артефакти: C:/tmp/obscura-codex-accept-7we6gbos/results.json і schema обох версій. GUI discovery та системна .agents на згенерованих скілах НЕ перевірені.

Store: C:/tmp/obscura-codex-store-20261118, чинний build_store.py --edition store --skip-msix --report-url https://obscurawriter.com/report.html --waitlist-url https://obscurawriter.com/paid.html. PYZ містить tomlkit і routes_codex_connect; окремий чинний license gate також НЕ пройшов: у frozen TOC знаходить pyinstaller/pyinstaller-hooks-contrib і відхиляє GPL-family; diagnostic-notices.txt не створений. Ліцензію самого tomlkit перевірено окремо, це не замінює gate збірки. Збірка НЕ пройшла runtime gate: Windows Application Control блокує новий obscura-mcp.exe, self-check не виконався; BUILD-FAILED.txt лишається. Не обходили політику, не публікували MSIX. Це невиконаний критерій до злиття.


### B1 — завершене checkout-приймання18.11.2026

B1 виконано 18.11.2026, запуск 20261118-164659-b6b2f8 (15:46:59–15:49:25 UTC, 16:46–16:49 Europe/Warsaw), checkout027434b. Штатний установник встановив усі п’ять скілів у C:/Users/Test/.agents/skills; MCP configured у Test/.codex/config.toml зі штатною копією. CLI0.166.0 та app backend0.169.0-alpha.11.1 підтвердили ті самі п’ять user-scope шляхів, discovery_errors=0,27tools incl get_guide, list_stories=[] без помилки; model_turns=0. Власник підтвердив у GUI всі п’ять скілів і enabled obscura. Загальний automatic/status=PASS. Доказ: docs/verification/evidence/2026-11-18-codex-b1.json (копія без Windows SID, SHA-256 оригіналу збережено). Це закриває checkout B1, але не доводить Store runtime/license чи літературну якість. Тестову Obscura після перевірки зупинено; її збережений у Test MCP URL належить цьому завершеному тестовому запуску.

<a id="store-footer-browser"></a>
## Підвал редактора й основна панель (STORE-FOOTER)

R20-WORKSPACE-S07, STORE-FOOTER-S01, STORE-FOOTER-S02. Автоматична частина — Playwright `tests/web/browser/store-footer.spec.mjs` (на вкладці «Чернетка» «Взяти як прозу» стоїть ліворуч від основної дії й зберігає чернетку як прозу з її форматом; у виданні Store немає «Параметрів запуску», «Додаткових дій» і розбору контексту; історія Store показує лише текстові версії й повертає версію з її форматом) і `tests/web/browser/scene-delete.spec.mjs` (у підвалі немає «Видалити сцену»): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/store-footer.spec.mjs tests/web/browser/scene-delete.spec.mjs --config frontend/playwright.config.mjs`. Браузерний сервер імпортує пакет із `PYTHONPATH`, тож у worktree задайте `PYTHONPATH=<worktree>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="site-consent"></a>
## Банер згоди й теги Google на живому сайті (DOCS-SITE-S11)

Після злиття PR з розділом `ads` у `docs/site/site.json` і публікації сайту, у вікні InPrivate браузера з інструментами розробника (вкладка «Мережа») або з Google Tag Assistant:

1. Відкрити `https://obscurawriter.com/` — банер з рівними кнопками; у «Мережі» немає запитів до `googletagmanager.com`, `google-analytics.com`, `googleadservices.com`, `doubleclick.net`.
2. «Відхилити», перейти на іншу сторінку — банера немає, запитів до Google немає.
3. «Налаштування cookies» → «Прийняти» — з'являється запит `gtag/js?id=AW-…`, далі запити GA4 (`collect`); у Tag Assistant стан згоди `granted` для всіх чотирьох типів.
4. Записатися в список очікування на `paid.html` нейтральною тестовою адресою — після повернення на `#waitlist-ok` у Tag Assistant одна подія конверсії Google Ads і подія `sign_up` GA4; перезавантаження вкладки другої конверсії не дає. Тестовий запис видалити з D1 за `docs/waitlist.md`.
5. «Налаштування cookies» → «Відхилити» — сторінка перезавантажується, cookies `_ga`, `_ga_*`, `_gcl_au` на `obscurawriter.com` зникли, запитів до Google немає.

Результат (дата, браузер, що побачено) записати в журнал виконання.

<a id="plan-preamble-panel"></a>
## Панель «Загальні вказівки з плану»

PLAN-PREAMBLE-S02, PLAN-PREAMBLE-S04. Запустіть Obscura з порожньою текою даних, створіть твір і імпортуйте нейтральний план із назвою, рядком вказівок і двома сценами `## Сцена N: …`.
1. Налаштування → «Письмо»: панель показує назву й вказівки; кнопка «Зберегти» неактивна, доки текст не змінено; загальна кнопка збереження розділу лишається «Без змін».
2. Додайте рядок до вказівок і збережіть: з’являється повідомлення про збереження (сцени з попереднім вступом потребують перевірки); після перезавантаження сторінки поле показує новий текст.
3. Додайте рядок `## Тон` і збережіть: повідомлення пояснює, що вступ змінив би поділ на сцени (англійською в англійському інтерфейсі), а введений текст лишається в полі.
4. У творі без плану панель неактивна з поясненням «Імпортуйте план із заголовками сцен».
Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="docx-word"></a>
## Рукопис DOCX і RTF у Word (EXPORT-DOCX-S05)

Потрібен Microsoft Word. Створіть нейтральну тестову книгу з двома частинами (одна без назви), трьома сценами з прозою (курсив, жирний, табуляція) і карткою з автором; експортуйте «Рукопис Word (.docx)» і «Рукопис RTF (.rtf)».
1. Відкрийте DOCX: Word не пропонує відновити файл; титул, кожна частина й сцена на окремій сторінці; область навігації показує частини й сцени двома рівнями; номер сторінки внизу.
2. «Вставлення → Закладка», увімкніть «Приховані закладки»: є закладка `_os…` на кожну сцену.
3. Увімкніть рецензування, змініть слово в заголовку сцени й в абзаці, додайте примітку, збережіть як новий DOCX.
4. Відкрийте збережений файл як zip: `word/document.xml` містить ті самі імена закладок, `w:ins`/`w:del` і `word/comments.xml`; `docProps/custom.xml` — `ObscuraStoryId` і `ObscuraExportId`.
5. Відкрийте RTF: кирилиця, лапки, курсив і жирний на місці, частини й сцени з нової сторінки.
Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="editor-import-word"></a>
## Розпізнавання сцен у файлі, правленому у Word (EDITOR-IMPORT-S03)

Потрібен Microsoft Word. Створіть нейтральну тестову книгу з чотирма сценами з прозою й експортуйте «Рукопис Word (.docx)». Зробіть дві копії файла.
1. Першу копію відкрийте у Word з увімкненим рецензуванням: допишіть « (ред.)» до назви другої сцени, замініть слово в її тексті, додайте примітку до тексту третьої сцени й цілком замініть назву третьої сцени. Збережіть.
2. Другу копію правте так само, але без рецензування. Збережіть.
3. Для кожної копії викличте `POST /api/stories/{id}/editor-import/preview`: усі чотири сцени розпізнано (`unmatched` порожній); у копії без рецензування третя сцена має попередження «назву змінено редактором»; друга сцена — `changed` з однією правкою; третя — `comments_only` з одним коментарем.
4. Збережіть імпорт першої копії й перевірте: на вкладці редактури другої сцени є пропозиція з однією правкою, на вкладці чернетки третьої сцени — коментар, проза жодної сцени не змінилася.
Доказ поведінки закладок — проба специфікації зміни (`docs/superpowers/specs/2026-11/2026-11-24-editor-docx-import-design.md`, §2.5): з рецензуванням Word зберіг усі закладки, без нього закладка сцени з цілком заміненою назвою зникла. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="editor-import-browser"></a>
## Діалог імпорту редакції в браузері

EDITOR-IMPORT-S11. Автоматична частина — Playwright `tests/web/browser/editor-import.spec.mjs` (desktop і mobile), п'ять випадків на synthetic server `tests/web/browser/server.py` (фікстура `/test-editor-import`: три сцени, експортовані в DOCX; редактор виправив першу з режимом виправлень, лишив примітку в другій, а прозу третьої змінено після експорту):
1. Пункт меню «Імпорт редакції (DOCX)…» відкриває діалог; зведення має три рядки зі статусами «змінено», «лише примітки», «прозу змінено після експорту», три дії вибору з поясненням «Замінити все» і без кнопки «Імпортувати»; на ширині Pixel 7 сторінка не прокручується вбік, а кнопки вибору в межах екрана. Після «Пропустити змінені сцени» підсумок «Імпортовано сцен: 2 · пропущено: 1» з посиланнями `material=review` для першої сцени й `material=draft` для інших; посилання відкриває вкладку редактури, де пропозиція має мітку « · від редактора (DOCX)» і примітку. Повторне відкриття показує порожній вибір файла.
2. Незбережена правка прози: пункт меню вимкнений, підказка й `#import-edition-reason` — «Спершу збережіть ручні правки», діалог не відкривається, правка лишається в редакторі.
3. «Скасувати імпорт» після зведення надсилає `DELETE …/editor-import/{import_id}` і закриває діалог; повторне відкриття показує порожній стан.
4. Прозу змінено після зведення: «Замінити все» показує «Твір змінився після зведення; перегляньте його ще раз», тимчасовий файл видаляється, діалог повертається до вибору файла.
5. Англійський інтерфейс: статуси, попередження й підсумок англійською, без українських рядків, крім назв сцен; посилання на сцену лише з примітками відкриває її чернетку.
Запуск: `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/editor-import.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="manuscript-import-browser"></a>
## Діалог імпорту рукопису в браузері

MANUSCRIPT-IMPORT-S11. Автоматична частина — Playwright `tests/web/browser/manuscript-import.spec.mjs` (desktop і mobile) на synthetic server `tests/web/browser/server.py` (фікстура `/test-manuscript-import`: нейтральні рукописи DOCX і Markdown із главами й задовгою главою):
1. Кнопка бібліотеки «Імпорт рукопису (DOCX, Markdown, TXT)…» відкриває діалог; перегляд DOCX показує сцени зі словами й позначкою «запропоновано»; «Межа тут» на абзаці задовгої глави додає сцену «<назва> (2)», фокус лишається на кнопці того самого абзацу; «Імпортувати» створює книгу, а підсумок має посилання на неї й «Побудувати пам’ять (сцен: N)»; на ширині телефона діалог не прокручується вбік.
2. Зміна маркерів глав перерозбирає файл (новий `fingerprint`) і скидає межі автора з повідомленням.
3. Перегляд, змінений в іншому місці (409), і зниклий тимчасовий файл (404 від імпорту й від абзаців) повертають діалог до вибору файла з поясненням.
4. Закриття без збереження надсилає `DELETE …/manuscript-import/{import_id}`; повторне відкриття показує порожній вибір файла.
5. Англійський інтерфейс: українськими лишаються лише тексти рукопису.
6. Книга серії: номер іде з імпортом; зайнятий номер лишає перегляд і межі; серія без пам'яті попередньої книги дає попередження з посиланням. Межа, яку сервер відхиляє (400), показується через `diagnostic()` (в англійському інтерфейсі — текстом каталогу), а перегляд і прийняті межі лишаються.
7. Понад 500 сцен — «Імпортувати» неактивна з причиною; файл понад 20 МіБ відхиляється до надсилання.
8. Видання `store`: Markdown імпортується без полів серії й маркерів частин.
Запуск: `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/manuscript-import.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="memory-build-browser"></a>
## Діалог «Побудувати пам'ять» і позначка імпорту

MANUSCRIPT-IMPORT-S12, MANUSCRIPT-IMPORT-S13, MANUSCRIPT-IMPORT-S15. Автоматична частина — Playwright `tests/web/browser/memory-build.spec.mjs` (desktop і mobile) на synthetic server `tests/web/browser/server.py` (фікстура `/test-memory-build`: імпортована книга зі сценами з прозою без пам'яті, варіанти із серією й вузькою роллю пам'яті):
1. Пункт меню «Побудувати пам’ять (сцен: N)» відкриває перегляд зі сценами, «Вартість невідома» й рядком складу; «Побудувати» надсилає `scene-cast/infer` з ревізією, прочитаною до перегляду, а потім `POST /api/runs` з `memory_plan_fingerprint` перегляду, і рядок запуску показує запуск.
2. План, змінений після перегляду (409), перечитується в діалозі з «План побудови змінився. Перевірте перегляд ще раз.», нічого не запускається; запуск, відмовлений після запису складу, можна запустити знову без хибного 409.
3. Скасувати чи Escape, поки пишеться склад, зупиняє побудову до `POST /api/runs`, і за цей час нова побудова не починається; закриття після надсилання запиту лишає запуск у рядку запуску; закриття під час оновлення серії знову вмикає пункт меню, щойно оновлення завершиться.
4. Відома ціна показує «Орієнтовно $X, не більше $Y.», невідома — причину; у книзі, де сцена після цілі ще без прози, пункту меню немає (`buildable: false`), а відкриття через `?build_memory=1` показує причину, і «Побудувати» неактивна; сцени, що не вміщуються в роль пам'яті, перелічено посиланнями.
4a. Попередня пам'ять, що чекає підтвердження (причина readiness чи `can_confirm`), блокує «Побудувати» з причиною й посиланням «Відкрити сцену N» на `material=memory`; 409 «Побудова пам’яті цього твору вже в черзі…» від `POST /api/runs` показується як є, перегляд лишається; у виданні `store` книга серії не має пункту меню, а звичайна книга не має пропозиції оновлення серії.
4b. Активна побудова пам'яті твору, схована за новішим запуском, блокує «Побудувати» («Спершу дочекайтеся завершення поточного запуску або скасуйте його») ще до запису складу; призупинена побудова не блокує.
5. Імпортована сцена без плану показує біля статусу «Імпортовано з рукопису: <файл> · План необов’язковий: валідація перевіряє прозу й пам’ять».
6. Книга серії з порожнім знімком початку пропонує «Оновити з попередньої книги» перед побудовою й попереджає, що без оновлення пам'ять не враховуватиме попередню книгу.
7. `?build_memory=1` відкриває діалог один раз після завантаження сторінки.
Запуск: `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/memory-build.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="character-extract-browser"></a>
## Пошук персонажів і місць у прозі на сторінці «Персонажі»

CHARACTER-EXTRACT-S11, CHARACTER-EXTRACT-S14. Автоматична частина — Playwright `tests/web/browser/character-extract.spec.mjs` (desktop і mobile) на synthetic server `tests/web/browser/server.py` (фікстура `/test-character-extract`: імпортована книга з прозою двох сцен, карткою «Олена» й повільною локальною роллю «Пам'ять»; з `?proposal=true` — завершений пошук із пропозицією: нова картка «Марко» з іменами «Марк» і «сторож» (не запропоноване), ім'я «Оленка» для «Олени», «Олена» головним героєм, склад обох сцен і місця: «Пірс» і незгадане «Маяк / ліхтарна» для сцени 1, «Маяк» для сцени 2, усі нові; з `&places_only=true` — лише ці місця). Окремий випадок `memory-build.spec.mjs` перевіряє посилання з діалогу побудови пам'яті.
1. `?extract=1` відкриває діалог і зникає з адреси; перегляд — «Буде прочитано сцен: 2, груп: 1; викликів моделі — не більше 4», «Вартість невідома»; розмір групи 900 показує підказку й вимикає «Запустити»; «Запустити» з розміром 2 000 надсилає `POST /api/runs` з `group_words: 2000` і відбитком, рядок запуску з'являється; повторне відкриття діалогу пише «Пошук персонажів уже йде»; «Скасувати пошук» ховає рядок, запуск `cancelled`, і сторінка пише «Пошук нічого не запропонував». Сторінка без горизонтальної прокрутки.
2. Перевідкрита сторінка знаходить активний пошук; «Призупинити» лишає «Скасувати пошук»; призупинений пошук (стан підмінено) пише «Пошук призупинено: лишилося груп — 1, викликів зроблено — 1», «Продовжити» надсилає `{repeat_interrupted: false}`.
3. Пропозиція: «Марко», «Марк», «Оленка» і позначка героя вибрані, «сторож» — ні; цитата з «— 1. Пірс»; склад «1. Пірс — склад: Олена, Марко»; група «Місця сцен (2)» після складу: «Пірс» і «Маяк» вибрані з позначкою «нова», «Маяк / ліхтарна» — ні, «Зняти все» / «Вибрати все» групи діють; «Пам'ять жодної сцени не застаріє». Незбережена нова картка вимикає «Прийняти вибране» з «Спершу збережіть або скасуйте правки карток». Без картки «Марко» й без «Маяк / ліхтарна» прийняття пише «Прийнято пунктів: 5, пропущено: 1» і «2. Шторм — немає кого додати до складу»; панель локацій має «Пірс» у сцені «Пірс» і «Маяк» у сцені «Шторм» з джерелом `model`; картка «Олена» отримує «Інше ім'я: Оленка» і «Головний герой», нових карток немає, пропозиція зникає (404).
4. 409 «Є новіша пропозиція» від прийняття показується повідомленням, нічого не записано. Пропозиція лише з місцями показує одну групу «Місця сцен (2)», не «Пошук нічого не запропонував», і приймається: «Прийнято пунктів: 2, пропущено: 0».
5. Діалог побудови пам'яті книги без карток має посилання «Знайти персонажів і місця у прозі…» на `/stories/{id}/characters?extract=1`.
Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/character-extract.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="link-decision-browser"></a>
## Рішення автора для зв'язків сцени

VALID-LINKS-S08, VALID-LINKS-S15, VALID-LINKS-S16, VALID-LINKS-S17, VALID-MEMORY-S08. Автоматична частина — Playwright `tests/web/browser/link-decision.spec.mjs` (desktop і mobile), п’ять випадків на synthetic server `tests/web/browser/server.py`:
1. Сцена з завданням і прозою автора: панель «Узгодженість сцени» `#scene-consistency` має заголовок «Узгодженість сцени», рядки завдання й прози в стані `pending` («не перевірено») з посиланням «Я перевірив сам». Після кожного натискання фокус стоїть на `#scene-consistency`, рядок стає `ok` («узгоджено · ви»), обидва зв'язки валідні з джерелом `author`, лічильник — «1 з 3 не перевірено», а рядок пам'яті показує «У сцени ще немає пам’яті…» з посиланням (`link-button`) «Створити пам’ять».
2. Фікстура `/test-memory-decision`: проза першої сцени змінена після пам'яті, readiness чернетки другої сцени відмовляє через пам'ять попередньої сцени. На вкладці пам'яті першої сцени панель показує «Пам’ять не підтверджена: прозу змінено після неї.» з «Залишити попередню пам’ять» і «Створити нову пам’ять»; «Залишити попередню пам’ять» показує діалог із підтвердженням прози й пам’яті: «Скасувати» лишає обидва зв’язки неперевіреними, а після «Підтвердити» рядок зникає, З2 і З3 валідні з джерелом `author`, а чернетка другої сцени готова до запуску.
3. Фікстура без пам'яті першої сцени: на другій сцені панель називає «Попередня сцена «Ранок» не має пам’яті»; «Створити пам’ять» відкриває першу сцену й показує діалог запуску, а «Скасувати» не створює запуску.
4. Сцена лише із завданням (Г2): після «Я перевірив сам» нема чого вирішувати, панель ховається, а фокус переходить на рядок стану `#workspace-status-row`, а не на `body`.
5. Та сама фікстура, вкладка «Проза»: автор дописує речення й натискає головну кнопку. Діалог має «Погоджуючись, ви підтверджуєте, що проза відповідає завданню сцени.»; «Скасувати» не створює запуску, а після «Підтвердити» рядок прози показує «узгоджено · ви» й у черзі один запуск `memory`.
VALID-MEMORY-S10 — `tests/web/browser/rebuild-range.spec.mjs` (фікстура `/test-rebuild-range`): вікно «Нова пам’ять цієї й наступних сцен» називає сцени 2–3, зупинку перед сценою 4 і одну написану сцену після неї, а запуск несе межу й відбиток; рядок сцени, що чекає, має підписи «тієї»; сцена без прози чи з прозою, вставлена в діапазон після показу вікна, дає причину сервера, перечитаний readiness і жодного запуску.

Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/link-decision.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src` (відносний `../src` може підхопити `storygen` іншої копії). Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="card-invalidation-browser"></a>
## Діалог після зміни карток і локацій

VALID-CARDS-S04, VALID-CARDS-S05. Автоматична частина — Playwright `tests/web/browser/card-invalidation.spec.mjs` (desktop і mobile) на фікстурі `/test-card-invalidation` (валідна сцена з персонажем «Олена» й локацією «Пагорб»):
1. На сторінці персонажів змінити відомість Олени й зберегти: діалог «Змінено картки: Олена. Позначити залежні сцени як неперевірені? Сцен: 1.»; «Так» показує «Залежні сцени позначено як неперевірені.», а після повернення сцена «Не перевірено» і З1 `unchecked`.
2. Те саме з «Ні»: діалог зникає, сцена лишається «Валідна».
3. На сторінці «Локації» (кнопка в шапці) додати відомість «Вітряний пагорб над морем.» картці «Пагорб»: діалог «Змінено локації: Пагорб. … Сцен: 1.»; «Так» робить сцену «Не перевірено». Те саме для зміни тексту наявної відомості («Змінити», «Зберегти») і для її видалення («Видалити» з підтвердженням).
Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/card-invalidation.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="scene-audit-browser"></a>
## Перевірка сцени Ревізором

VALID-AUDITOR-S01, VALID-AUDITOR-S07, VALID-LINKS-S15, VALID-RUN-S01, VALID-RUN-S02, VALID-RUN-S13. Автоматична частина — Playwright `tests/web/browser/scene-audit.spec.mjs` (desktop і mobile) на synthetic server `tests/web/browser/server.py`; фікстура `/test-scene-audit` має власного локального Ревізора `synthetic-auditor`, а фейковий шлюз відповідає на етапи `audit_*` двома розбіжностями з цитатами (упевненість 35):
1. Валідна сцена фікстури `/test-card-invalidation`: бейдж «Валідна», панель — один рядок «Сцена узгоджена ✓» без `#scene-consistency-primary` і без колишнього `#audit-scene`.
2. Сцена фікстури `/test-scene-audit` (перегляд — 2 виклики): поки перегляду немає, «Перевірити Ревізором» неактивна; перегляд, що прийшов, коли фокус на «Я перевірив сам», фокуса не забирає, а поруч з'являється «2 викл.» (локальний Ревізор без ціни). Кнопка — не `secondary`, має `aria-describedby="scene-consistency-reason"` і тримає фокус після `story-refreshed`. Діалог показує «Зв’язки до перевірки: завдання, проза…» і модель `synthetic-auditor`; «Скасувати» не створює запуску. «Я перевірив сам» для завдання зменшує ціну до «1 викл.», а діалог — «Зв’язки до перевірки: проза». Після «Підтвердити» запуск `audit` стає `needs_review` з checkpoint на `prose`; рядок прози в стані `discrepancy` показує «Ревізор: можлива розбіжність (упевненість у відповідності — 35%)», підсумок «Завдання може розходитися з планом», «Пояснення моделі бувають неточні», дві розбіжності з цитатами в `blockquote`. Рядок прогресу — «Перевірка сцени «…»», «Викликів: n / N» і модель без «Невідомо». «Розбіжності немає» робить рядок `ok`, а З2 — валідним з джерелом `author`. Запуск несе `audit_plan_fingerprint` із перегляду (64 hex).
3. Причина неактивності: завдання затверджене, проза зупинена на розбіжності, перегляд — 0 викликів. Причина — «Ревізору нема що перевіряти: вирішіть зв’язки вручну», кнопка неактивна; набір тексту в редакторі змінює причину на «Спершу збережіть ручні правки», не перебудовуючи рядків (вузол рядка лишається в DOM), а сама панель не має `aria-live`.
4. Невдалий перегляд (500) показує причину й неактивну кнопку; наступний `story-refreshed` читає його знову — «2 викл.», кнопка активна, причини немає.
5. Запізнілий перегляд іншої сцени: перегляд першої сцени затримано на 1,5 с, автор тим часом відкриває другу; панель показує кількість викликів другої сцени.
6. Налаштування твору без рядка Ревізора: форма Ревізора має нотатку «Поки Ревізора не збережено, він бере модель редактора.», модель редактора й редактори промптів перевірки завдання й пам’яті; збереження створює власний рядок, і нотатка зникає.
7. Після збереження іншої моделі редактора похідна форма Ревізора показує нову модель; збереження Ревізора з іншою температурою проходить без конфлікту й створює власний рядок.
8. Зупинена перевірка чекає автора (VALID-RUN-S13): фікстура `/test-scene-audit?memory=true` (пам'ять сцени вже узгоджена, перегляд — 2 виклики), запуск зупиняється на розбіжності завдання, автор через API затверджує прозу. Рядок запуску пише «Чекає вашого рішення: завдання ↔ план» і «Викликів: 1 / 1…», «Продовжити» в `#run-actions` неактивна з «Спершу вирішіть зв’язок «завдання ↔ план» у панелі «Узгодженість сцени»». «Розбіжності немає» в рядку завдання панелі змінює крок на «Усе вирішено: перевірку можна завершити», а кнопку — на «Завершити перевірку»; її натискання не відкриває діалогу, і запуск стає `completed`.
9. Сцена без пам'яті: завдання й прозу затверджено через API, перевірка зупиняється на недоступній пам'яті без виклику; рядок пише «Чекає вашої дії: пам'ять ↔ проза», а «Продовжити» неактивна з причиною, що називає цей зв'язок.
Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/scene-audit.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="book-validation-browser"></a>
## Валідація книги з меню твору

VALID-RUN-S08, VALID-UI-S01, VALID-UI-S02, VALID-UI-S03, VALID-UI-S04, VALID-UI-S05, VALID-UI-S06, R20-WORKSPACE-S10. Автоматична частина — Playwright `tests/web/browser/book-validation.spec.mjs` (desktop і mobile, локаль `uk-UA`) на synthetic server `tests/web/browser/server.py`. Фікстура `/test-book-validation` має дві сцени із завданням, прозою й пам’яттю, чиї З1 і З2 `unchecked`, і локального Ревізора `synthetic-book-auditor`: фейковий шлюз дає розбіжність лише для `audit_brief` сцени зі словами «Світло на воді», решта — `valid`.
1. Меню твору: пункт «Валідація книги (2)» активний. Натискання показує діалог «Сцен до перевірки: 2.», «До 4 викликів Ревізора», модель `synthetic-book-auditor` і застереження про правки під час перевірки; «Скасувати» не створює запуску.
2. Повторне натискання й «Почати валідацію»: запуск `audit` з `audit_scope: 'story'` стає `needs_review`. Кнопка «Перейти до сцени 1» відкриває сцену «Ранок», де рядок завдання панелі «Узгодженість сцени» показує розбіжність «Місце дії не збігається з планом», а фокус стоїть на `#scene-consistency`. Головна дія панелі — «Продовжити валідацію», неактивна з «Спершу вирішіть зв’язок». «Розбіжності немає» робить рядок `ok`; кнопка вмикається, «Перевірити Ревізором» немає, а «Продовжити» в `#run-actions` приховане (VALID-UI-S06). «Продовжити валідацію» показує згоду «Сцен до перевірки: 2.», «Підтвердити» доводить запуск до `completed`.
3. Після завершення кнопка переходу прихована, обидві сцени мають `validity: valid`, а пункт меню — «Книга валідна» й неактивний.
4. Нова фікстура: відкрити діалог валідації, тоді змінити прозу першої сцени через API й натиснути «Почати валідацію». Діалог показує «План перевірки змінився. Перегляньте його ще раз» з кнопкою «Переглянути знову», запусків немає. «Переглянути знову» відкриває свіжий перегляд «Сцен до перевірки: 2.», а «Скасувати» лишає чергу порожньою.
5. Прогрес запуску з вкладки (R20-WORKSPACE-S10): після «Почати валідацію» рядок запуску розгорнуто (`#run-status` має клас `expanded`), заголовок `.run-progress-title` читає «Валідація книги: перевірено сцен 1 з 2 · «Ранок»», крок `.run-progress-step` після зупинки — «Чекає вашого рішення: завдання ↔ план» (VALID-RUN-S13), лічильник — «Викликів: 1 / 4…», `progress.run-progress-bar` має `value` 0.25, а фокус стоїть на заголовку й переживає перемальовування `queued` → `running` → `needs_review`. «Скасувати валідацію» показано посиланням (`link-button`), а «Перейти до сцени 1» — не `secondary`.
6. Пункт меню після зупинки (VALID-UI-S05): з фокусом у редакторі (`.rich-text-surface .ProseMirror`) меню показує «Валідацію зупинено: показати», клік переносить фокус на заголовок прогресу й не ставить нового запуску (`GET …/runs` має один запуск). Після `reload` рядок зупиненого запуску розгорнуто, але заголовок фокуса не отримує; після «Перейти до сцени 1» фокус отримує `#scene-consistency` сцени зупинки, а сама кнопка «Перейти до сцени 1» лишається видимою, але неактивною, з класом `secondary` і `title` «Ви вже на сцені зупинки» (VALID-UI-S07). Окремий випадок `book-validation.spec.mjs` затверджує через API всі відкриті зв'язки обох сцен: після `reload` рядок пише «Усе вирішено: перевірку можна завершити», `#run-stop-scene` приховано, у `#run-actions` активна «Завершити валідацію», на сцені «Ранок» `#scene-consistency-primary` читає «Завершити валідацію», а натискання без діалогу доводить запуск до `completed` (VALID-UI-S08).
7. Продовження з вкладки (Р2): після рішення автора «Продовжити валідацію» в панелі перераховує план («Валідація книги: перевірено сцен 2 з 2 · «Вечір»», «Викликів: n / 4»), а фокус знову стоїть на заголовку прогресу.
8. Інший активний запуск (VALID-UI-S05, Final(core) рішення 2): фікстура `/test-book-validation?slow_planner=true` додає планувальника `synthetic-slow`, чий етап `brief` триває до скасування. Валідація книги через API стає `needs_review`, далі етап `brief` другої сцени стає `running`. Після відкриття сторінки рядок показує «Сцена 1 з 1, етап: завдання»; пункт меню «Валідацію зупинено: показати» неактивний із підказкою «Рядок запуску зайнятий іншим запуском: дочекайтеся його завершення», а подія `run-reveal` із запуском книги рядка не змінює. Після скасування етапу пункт активний без підказки, клік показує «Валідація книги: перевірено сцен 1 з 2 · «Ранок»» з фокусом на заголовку, запусків два.
9. Рядок зайнятий іншим запуском (VALID-UI-S06, Review Focus 1): та сама фікстура `slow_planner`, валідація книги в `needs_review`, відкрита сцена зупинки показує «Продовжити валідацію». Етап `brief` другої сцени стає `running`, подія `run-reveal` переводить на нього рядок («Сцена 1 з 1, етап: завдання»): кнопка панелі неактивна з «Рядок запуску зайнятий іншим запуском: дочекайтеся його завершення». Після скасування етапу й «Розбіжності немає» кнопка активна; клік переводить рядок на валідацію книги й показує згоду «Сцен до перевірки: 2.», а «Скасувати» не надсилає `POST …/resume`, і запуск лишається `needs_review`.
10. «Валідація триває: показати» (VALID-UI-S05): фікстура `slow_auditor` тримає валідацію книги в `running`; з фокусом у редакторі пункт меню активний, клік переносить фокус на заголовок прогресу, запуск один.
11. Повільний GET (R20-WORKSPACE-S10, Г8): після «Почати валідацію» перший `GET /api/runs/{id}` затримано на 1,5 с, а автор ставить фокус у редактор; коли рядок з'являється, фокус лишається в редакторі.
12. Без блоку прогресу (R20-WORKSPACE-S10): `GET` запуску в `needs_review` віддає `progress: null`; після зупинки блоку `.run-progress-title` немає, а фокус стоїть на `.run-summary`.
Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/book-validation.spec.mjs` з абсолютним `PYTHONPATH=<робоча копія>/src`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="edit-split-browser"></a>
## Окреме прийняття правок одного речення

EDIT-SENTENCE-GROUPS-S04. Автоматична частина — Playwright `tests/web/browser/edit-split.spec.mjs` (desktop і mobile) на synthetic server `tests/web/browser/server.py`. Фікстура `/test-edit-split` має чернетку з одним реченням «Boris скинув…» і пропозицію редактора (diff) з двома окремими правками: «Boris» → «Борис» і зміною другої половини речення.
1. Перегляд правок має один пункт із кнопкою «Прийняти окремо (2)»; натискання не перемикає прапорця групи й показує дві копії речення: у першій del «Boris» / ins «Борис», у другій — лише друга правка. Сторінка без горизонтального прокручування.
2. Лише друга частина: рядок «Вийде так» показує речення з «Boris» і другою правкою; позначення першої частини змінює його на «Борис…». «Переглянути виправлений текст» надсилає `split_groups: [0]` і показує той самий текст.
3. «Разом» повертає один невизначений прапорець, прийняття неактивне; повторне «Прийняти окремо (2)» зберігає вибір.
4. Прийняття надсилає `selected_indices: [1]`, `split_groups: [0]`; нова проза — речення з «Boris» і другою правкою. Після перезавантаження група відкривається розділеною з тим самим вибором.
5. Англійська локаль: «Accept separately (2)», «Together», «Result: …».
Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs ../tests/web/browser/edit-split.spec.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="author-mode-browser"></a>
## R-49: робочий простір у режимі «Пишу сам»

WRITING-MODE-S09. Автоматична частина — Playwright `tests/web/browser/author-mode.spec.mjs` (desktop і mobile: основна дія «Писати прозу» на плані й завданні, прихована редактура прози й запуски, що пишуть прозу; «Взяти як прозу» на вкладці чернетки; перемикання режиму в іншому вікні змінює дії після повернення): `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/author-mode.spec.mjs -c playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="chat-mode-warnings-browser"></a>
## Крок без ролі у творі, який пише чат

WRITING-MODE-S11. Автоматична частина — Playwright `tests/web/browser/chat-mode-warnings.spec.mjs` (desktop і mobile, українською й англійською: твір `chat` без ролей показує на вкладках плану, завдання, чернетки й прози коротку підказку про чат через MCP, а під матеріалом — як налаштувати роль, без «Роль не налаштовано: …» і «Модель і кількість викликів: невідомо» (і за іншої відмови без ролей), без переписування за коментарями; твір `obscura` без ролей зберігає відмову й рядок «невідомо»; твір `chat` з ролями — рядок моделі) `tests/web/browser/editor-toolbar.spec.mjs` (розкладка рядка моделі на творі `obscura`) і `tests/web/browser/draft-scroll.spec.mjs` (твір `chat` без ролі редактора: закріплена область не зростає після появи чернетки): `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/chat-mode-warnings.spec.mjs ../tests/web/browser/editor-toolbar.spec.mjs ../tests/web/browser/draft-scroll.spec.mjs -c playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="memory-sends-browser"></a>
## R-49: що отримає модель пам'яті

MANUSCRIPT-IMPORT-S16. Pytest перевіряє `sends` у перегляді; Playwright `tests/web/browser/memory-build.spec.mjs` (рядок «отримає: прозу 2 сцен…» і речення про локальну адресу в діалозі «Побудувати пам’ять») і `tests/web/browser/workspace-telemetry.spec.mjs` (той самий рядок у картці деталей вкладки прози): `cd frontend; node node_modules/@playwright/test/cli.js test ../tests/web/browser/memory-build.spec.mjs ../tests/web/browser/workspace-telemetry.spec.mjs -c playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="openrouter-key-live"></a>
## Перевірка ключа на живому OpenRouter (ONBOARDING-KEY-S02)

ONBOARDING-KEY-S02. Причина ручної перевірки: потрібен справжній ключ власника; автоматичні тести (`tests/onboarding/test_key_check.py`) підміняють OpenRouter.
1. На тестовому каталозі даних запустити Obscura без `OPENROUTER_API_KEY` у середовищі й `.env`.
2. `POST /api/onboarding/openrouter/key` із копією справжнього ключа, де змінено один символ. Очікування: 200, `ok=false`, `reason=invalid`; сховище ключів без змін.
3. Той самий запит зі справжнім ключем. Очікування: `ok=true`, `key_label` — скорочений ярлик, `is_free_tier` відповідає рахунку, `source=store`; у відповіді немає значення ключа.
4. Відкрити облік витрат будь-якого твору. Очікування: нових записів немає.
Цей зв’язок не є доказом виконання; фактичний запуск підтверджується окремо, а результат записується в опис PR.

<a id="welcome-steps-browser"></a>
## Кроки дороги, ключа, комплекту й режиму в браузері (ONBOARDING-WIZARD-S07)

ONBOARDING-WIZARD-S07. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs` (шість cases на desktop і mobile; фальшивий OpenRouter фікстури `fake_openrouter` приймає лише `sk-or-v1-good`, маршрут `/test-welcome` скидає дорогу, запис майстра й ключ, а після кожного case знову закриває майстер): дорога з активними OpenRouter і Claude та позначкою «скоро» лише в ChatGPT (з 06.12.2026, PR 3 дороги Claude), хибний ключ не зберігається, ключ із `.env` без «Замінити», комплект із бюджетом 3/0.5 і «Пишу сам» надсилає рівно `RouteUpdate` і веде до рукопису, бюджет на запуск понад бюджет твору вимикає «Далі», перегляд «застосувати до наявних» називає змінений вручну твір; без горизонтальної прокрутки на mobile. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/onboarding-harness`: 12 passed (desktop, mobile). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-claude-browser"></a>
## Сторінка дороги Claude: кроки 1–5 (ONBOARDING-WIZARD-S16)

ONBOARDING-WIZARD-S16. Автоматична частина — Playwright `tests/web/browser/welcome-claude.spec.mjs` (п'ять cases; сервер тестів тримає `LOCALAPPDATA`/`APPDATA` у власній тимчасовій теці, `/test-claude-desktop` створює чи прибирає файл налаштувань Claude Desktop, перезапуск не запускає процесів, `/test-claude-open` записує посилання замість відкриття): дорога Claude з навігацією з шести кроків, запис у Claude Desktop зі шляхом і без «підключено», «Перезапущу сам» і «Перезапустити Claude зараз» з підтвердженням, режим «Пише Claude» і дорога `claude_chat`; без файла налаштувань — запасний шлях `.mcpb`; повернення на OpenRouter (ключ, бюджет 5/1, «Пишу з ШІ») і знову на Claude (`chat`) без 422; м'яке попередження кроку 5 для книги із сексуальним змістом 1 без згоди. Запуск: `cd frontend; npx playwright test welcome`. Прогін 06.12.2026 на гілці `claude/onboarding-claude-page`: 72 passed (desktop, mobile; разом із `welcome.spec.mjs`). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-claude-steps-browser"></a>
## Сторінка дороги Claude: кроки 6–7 (ONBOARDING-WIZARD-S17)

ONBOARDING-WIZARD-S17. Автоматична частина — Playwright `tests/web/browser/welcome-claude.spec.mjs`, cases кроків 6–7. Маршрут фікстури `/test-welcome-first {state, route: "claude"}` готує книгу «Пірс на світанку» на дорозі Claude у стані `extract`, `chat` (відкрита сесія пошуку), `build`, `rejected` (межа пам'яті й три відхилені відповіді), `obscura_mode` чи `result`; `claude/open` — справжній маршрут, а сервер тестів лише записує посилання (`/test-claude-open`). Cases: «Знайти персонажів у Claude» шле `extract` зі `story_id`, відкриває одне посилання `claude://claude.ai/new?q=…` і веде до «Claude працює» з «група 1 з 1» без цін; без Claude Desktop поле із запитом і «Копіювати» лишаються після оновлення стану (буфер обміну містить запит), а інший 409 — рядок помилки без поля; три відмови — пояснення й «Перейти на OpenRouter» до кроку 1; книга «пише Obscura» — причина без кнопки; «Побудувати пам'ять у Claude» шле `memory` і показує «0 з 2»; опитування стану зупиняється поза кроком 6 (7 с без запитів); крок 7 шле `rest_extract` і показує поступ груп решти; без Claude Desktop на «Claude працює» підказка просить вставити запит, а не «Надіслати»; вибір режиму до збереження дороги лишається після повернення до комплекту. Запуск: `cd frontend; npx playwright test welcome`. Прогін 06.12.2026 на гілці `claude/onboarding-claude-page` після виправлень фінального рев’ю: 88 passed (desktop, mobile; разом із `welcome.spec.mjs`). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-claude-live"></a>
## Живий прогін дороги Claude на справжньому Claude Desktop (ONBOARDING-WIZARD-S15, S17)

Автоматичні перевірки не відкривають справжнього Claude Desktop, тож відкриття посилання й роботу Claude перевіряє людина. Передумови: Windows, установлений Claude Desktop з обліковим записом, збірка Obscura з цієї ревізії. «Записати Obscura в Claude Desktop» допише в налаштування Claude Desktop запис `mcpServers.obscura` з командою мосту саме цієї збірки (у робочій копії — її інтерпретатора), тож після перевірки поверніть запис робочої збірки повторним підключенням з неї.

1. Відкрийте майстер, виберіть «Підписка Claude», натисніть «Записати Obscura в Claude Desktop», перезапустіть Claude і переконайтеся в Settings → Plugins, що серед конекторів є «obscura» з позначкою «Local MCP server».
2. Виберіть «Пише Claude», на кроці рукопису — «У мене немає рукопису».
3. «Знайти персонажів у Claude»: Claude відкривається з уписаним, але не надісланим запитом, що містить назву книжки й її id. Натисніть «Надіслати» й дочекайтеся, поки майстер сам перейде від «Claude працює» до перегляду пропозиції.
4. Прийміть пропозицію, натисніть «Побудувати пам’ять у Claude», надішліть запит і дочекайтеся кроку «Готово» з персонажами й пам’яттю.
5. На кроці «Готово» перевірте «Знайти персонажів решти в Claude» хоча б до появи поступу груп решти.

Результат записуйте сюди з датою, ревізією і планом Claude (Free чи платний). 06.12.2026 власник підтвердив крок 3 на `claude://` з PR #433: запит уписано, не надіслано. 06.12.2026 власник пройшов кроки 1–4 на ревізії PR #434 (до виправлень за прогоном) зі зразком «У мене немає рукопису»: пошук персонажів у Claude, перегляд, пам’ять і крок «Готово» пройдено; план Claude не записано. Не перевірено: крок 5 (у зразка немає решти) і те, чи «Перезапустити Claude зараз» відкриває Claude знову: перезапуск закрив Claude разом із сесією Claude Code, у якій працював сервер Obscura, і Claude відкривали вручну. Зауваження прогону (контраст карток під наведенням, вигляд посилань, «Failed to fetch» після перезапуску, де перевірити «obscura», розкладка перегляду, «Відкрити книгу» на порожній план) виправлено в тому самому PR; ці виправлення живим прогоном не перевірялися.

<a id="welcome-manuscript-browser"></a>
## Рукопис, рейтинг і згода в майстрі (ONBOARDING-WIZARD-S08)

ONBOARDING-WIZARD-S08. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs`, cases кроку 5 (збережена дорога з фальшивим каталогом і ключем із середовища): «У мене немає рукопису» створює твір зразка й веде до кроку пам'яті; імпорт без рейтингу має вимкнену «Імпортувати» з поясненням, рейтинг 0/1/0 відкриває блок згоди з чотирма моделями, «Погоджуюся» веде до кроку 6; у виданні Store рівень 2 сексуального змісту недоступний; рукопис із частинами показує «Частини книги стануть звичайними розділами» й створює твір без частин. Маршрут `/test-welcome` прибирає й записи згоди моделей дороги, тож desktop і mobile стартують однаково. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/onboarding-harness`: 20 passed (desktop, mobile), разом із `manuscript-import` і `library-series` — 50 passed. Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-first-browser"></a>
## Персонажі, віки й пам'ять перших розділів у майстрі (ONBOARDING-WIZARD-S09)

ONBOARDING-WIZARD-S09. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs`, cases кроку 6 (маршрут фікстури `/test-welcome-first {state}` готує твір «Пірс на світанку» з двома сценами в стані `extract`, `review`, `ages`, `minors` або `topup`; моделі не викликаються): `extract` показує обидві ціни й запускає пошук персонажів над діапазоном з відбитком плану; `review` надсилає лише позначене (зняте позначення складу сцени не йде в запит); перезавантаження посеред перегляду повертає перегляд; `ages` — «дорослий» веде до побудови з очікуваною ціною; `minors` — пояснення й посилання на сцену без кнопки; `topup` — текст про порожній рахунок і продовження того самого запуску. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/onboarding-harness`: 38 passed (desktop, mobile; повторно після виправлень фінального рев’ю). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-result-browser"></a>
## Результат майстра й решта книги (ONBOARDING-WIZARD-S10)

ONBOARDING-WIZARD-S10. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs`, case «результат: «Дообробити решту» відкриває перегляд з діапазоном решти книги» (маршрут фікстури `/test-welcome-first {state: "result"}`: три сцени, перша на 8 000 слів становить діапазон і має збережену пам'ять, картка «Олена» з цитатою): майстер відкривається на кроці 7 з персонажем, цитатою й записом пам'яті, «Відкрити книгу» веде до твору, кнопка решти має обидві ціни й запускає пошук персонажів над другою й третьою сценами, після чого відкривається сторінка персонажів. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/onboarding-harness`: 36 passed (desktop, mobile). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-polish-browser"></a>
## Дрібниці інтерфейсу майстра (ONBOARDING-WIZARD-S13)

ONBOARDING-WIZARD-S13. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs`, cases «polish #…» (стан майстра підміняє `patchState`, перегляди — `page.route`; моделі не викликаються): #9 повторне завантаження комплектів дає три картки; #30/#31 пізніші кроки неактивні, а поточний і пройдені (зокрема крок 4, до якого факти ще не дійшли) активні, кнопки пронумеровані й не нижчі за 28 px; #29 409 перечитує перегляд «застосувати до наявних», і наступне натискання несе свіжий токен; #24 причина неготового перегляду замість кнопки; #2 «очікувано < $0.01»; #23 «Почати пошук заново»; #26/#7 посилання на план сцени для картки, якої немає, і «Перевірити ще раз»; #28 доповнення імен; #27 опитування зупиняється поза кроком 6; #25/#17 причина й попередження про згоду для решти; #22 причина на кроці рукопису. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/wizard-polish-ui`: 62 passed (desktop, mobile). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="route-status-browser"></a>
## Рядок «Типові моделі не застосовано» (ONBOARDING-ROUTE-S05)

ONBOARDING-ROUTE-S05. Автоматична частина — Playwright `tests/web/browser/welcome.spec.mjs`, case «route-status показує причину; «Застосувати ще раз» прибирає рядок» (маршрут фікстури `/test-route-failed` створює твір із причиною «Пресет типової дороги не знайдено», а пресет дороги цілий): рядок видно в налаштуваннях твору й у робочому просторі, «Застосувати ще раз» ховає його, і після перезавантаження він не повертається. Запуск: `cd frontend; npx playwright test welcome`. Прогін 05.12.2026 на гілці `claude/onboarding-harness`: 36 passed (desktop, mobile). Цей зв’язок не є доказом виконання в інших ревізіях.

<a id="welcome-live"></a>
## Живий прогін майстра з OpenRouter (ONBOARDING-WIZARD)

Процедура для власника: потрібні справжній ключ OpenRouter і гроші на рахунку, тому автоматичні тести її не замінюють. На чистій теці даних пройдіть `/welcome` від дороги до результату на вбудованому зразку з комплектом «Найдешевший». Запишіть: вигляд кроку 3 з живим каталогом (ціни трьох комплектів, недоступні комплекти й причини); верхню межу й очікувану ціну кроку 6 та фактичну витрату обох запусків (сторінка бюджету твору); текст збою за порожнього рахунку чи ліміту ключа (звірка розпізнавання 402: майстер має показати «Рахунок OpenRouter порожній…» і продовжити той самий запуск після поповнення). Стан на 05.12.2026: процедуру виконано двічі, ключем власника з `.env` (сервер читав його через `--env-file`), у вбудованому браузері, на чистих теках даних.

Прогін 1 (код `main` 0ea68677) — провал на побудові пам'яті:
- Крок 2: «Ключ працює.»
- Крок 3: доступні всі три комплекти. «Найдешевший» ≈ $0.04, «Збалансований» ≈ $0.04, «Найкращий» ≈ $0.45 за 10 тис. слів. Перші два мають однакову ціну, бо їхні орієнтовні ціни округлено вгору до цента.
- Вибір: «Найдешевший», бюджет $5 / $1, «Пишу з ШІ», вбудований зразок (6 сцен, 3497 слів).
- Крок 6, пошук персонажів: до $0.1081, очікувано ~$0.01. Запуск завершився, пропозицію (7 персонажів, склад сцен, місця) прийнято.
- Крок 6, побудова пам'яті: до $0.1622, очікувано ~$0.01. Запуск зупинився на першій сцені: «Помилка пам’яті: 1 порушення: Відповідь: Порушено схему операції пам’яті». Майстер показав причину й кнопку «Продовжити».
- Причина: усі ролі пресета мали `prompt_json`, хоча каталог OpenRouter підтверджує `structured_outputs` для обох моделей. Модель пам'яті `google/gemma-4-26b-a4b-it` без суворої схеми пропустила порожній розділ `change` відповіді v5. Конверт v5 вимагає рівно чотирьох розділів, тож уся відповідь — `$: schema`. Збережену відповідь перевірено тим самим розбором: з `change: []` порушень немає.
- Перевірка гіпотези: роль пам'яті цього твору вручну переведено в `json_schema`, і «Продовжити» добудувало всі 6 сцен з першої спроби. Майстер дійшов до кроку 7.
- Фактична витрата твору: $0.0043 за 8 викликів: пошук ≈ $0.0008, пам'ять ≈ $0.0034, з них $0.0005 — за відхилену спробу.

Виправлення: пресет комплекту бере режим відповіді за каталогом ([ONBOARDING-BUNDLES-S03](../spec-sections/ONBOARDING-BUNDLES.md#onboarding-bundles-s03)).

Прогін 2 (код із виправленням, нова тека даних) — успіх:
- Ролі нового твору — `json_schema` (каталог підтверджує всі моделі «Найдешевшого»).
- Ціни кроків 3 і 6 ті самі, що в прогоні 1.
- Пошук персонажів: 6 персонажів, $0.00046.
- Побудова пам'яті: 6 із 6 сцен з першої спроби, $0.0038.
- Крок 7: персонажі з цитатами першої згадки й записи пам'яті.
- «Дообробити решту» не показано, бо весь зразок увійшов у перші розділи; цю кнопку живцем не перевірено.
- Разом $0.0043 за 7 викликів.

Не перевірено живцем:
- розпізнавання 402: на рахунку були гроші, тож збій порожнього рахунку не відтворено;
- комплекти «Збалансований» і «Найкращий»;
- власний рукопис замість зразка.

<a id="ci-smoke-run"></a>
## Базовий CI на GitHub (CI-SMOKE)

CI-SMOKE-S01, CI-SMOKE-S02 наживо. Тексти workflow перевіряє `tests/test_ci_workflow.py`, а реакцію GitHub на пуш і виконання на раннері — лише сам GitHub Actions.

1. Запушити в гілку коміт, що змінює файл із переліку шляхів `ci.yml` (наприклад, у `src/`). На вкладці Actions для цього коміту з’являється запуск `ci`; повторний пуш у ту саму гілку до його завершення скасовує попередній запуск.
2. У журналі запуску всі кроки задачі `smoke` зелені; крок «Smoke tests» виконав лише перелічені у workflow файли, а повного набору й `scripts/verify.py` немає.
3. Пуш, що змінює лише файли поза переліком (наприклад, `docs/site/`), запуску `ci` не створює.


<a id="welcome-codex-live"></a>

## Живе приймання дороги Codex

1. У чистому профілі Windows без скілів Obscura ввійдіть у застосунок ChatGPT і виберіть локальний режим Codex. Відокремте дані Obscura від робочої бібліотеки (до 09.12.2026 checkout запускали з `OBSCURA_CODEX_ONBOARDING_PREVIEW=1`; тепер дорога увімкнена за замовчуванням). Запишіть версії Windows, застосунку й Obscura, спосіб встановлення, видання і план акаунта.
2. У майстрі підключіть Codex, перечитайте профіль і перевірте `/mcp`. З уже відкритим Codex натисніть кнопку пошуку в Obscura. Підтвердьте новий локальний чат, точний запит у полі вводу і відсутність автоматичного надсилання. Потім надішліть запит і підтвердьте збережений результат через MCP у цій Obscura.
3. На нейтральному зразку дійдіть до «Готово». На довшому нейтральному імпорті дійдіть до решти. Перервіть чат після першого запису й перевірте продовження без скидання груп і карток. Перевірте копіювання з відкритим і закритим клієнтом.
4. Для Store повторіть на збірці Store (дорога в ній увімкнена за замовчуванням) у профілі без Python, Git, Codex CLI та скілів. Підтвердьте роботу упакованого моста, правильне сховище після виходу з Obscura і доступ через стабільний executable alias після оновлення пакета. Збережіть ревізію й фактичні підсумки. Увімкнення за сценарієм лише з копіюванням потребує рішення власника, а публічна обіцянка щодо Free потребує окремого живого доказу.

Фактичне виконання:

- **Checkout, кроки 2–3: пройдено.** 09.12.2026 власник підтвердив повний прохід у checkout з `OBSCURA_CODEX_ONBOARDING_PREVIEW=1`. Перевірено: надсилання запиту, збережений результат через MCP, «Готово» на зразку, решту книги на довшому імпорті, продовження після перерваного чату та копіювання запиту. Windows 10.0.26300.0, ChatGPT для Windows 26.1201.5006.0. Obscura: збірка з вихідного коду на ревізії `f33764c7` (гілка дороги Codex, злита в #451), версія 1.0.0. План акаунта ChatGPT під час прогону не зафіксовано.
- **Store, крок 4: сценарії пройдено, перевірки упакування не підтверджено.** 09.12.2026 власник підтвердив той самий повний прохід, що й у checkout (надсилання, результат через MCP, «Готово» на зразку, решта книги, продовження після перерваного чату, копіювання запиту), на збірці Store 1.0.3.0 з flight «Codex acceptance» у Partner Center (ревізія `261d3fe0`, запуск CI `store-build` 48282525277, подання опубліковано 09.12.2026; дорога ввімкнена за замовчуванням з #456). Окремо не підтверджено: профіль без Python, Git, Codex CLI і скілів; правильне сховище після виходу з Obscura; доступ через стабільний executable alias після оновлення пакета. План акаунта ChatGPT не зафіксовано. Ці три пункти лишаються невиконаними, доки їх не перевірять на наступному оновленні пакета.

<a id="evaluator-store-browser"></a>
## Оцінювач у виданні store в браузері

BUILD-EDITION-001-S11. Автоматична частина — Playwright `tests/web/browser/evaluation-store.spec.mjs` (три cases на desktop і mobile: у виданні store робочий простір твору з налаштованим Оцінювачем ховає розділ оцінювання й пункт меню, не запитує звітів і не показує помилки навіть після оновлення твору; у виданні full розділ видно, а звіти читаються; у виданні store `?section=evaluator` відкриває «Моделі», а розділу, пункту навігації й галочки Оцінювача в комплекті немає): `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/evaluation-store.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="scene-settings-keep"></a>
## Незбережені параметри сцени після оновлення

UI-002-S03. З теки `frontend` з `PYTHONPATH=<робоча копія>/src` запустити `npx playwright test ../tests/web/browser/scene-settings.spec.mjs ../tests/web/browser/scene-rating.spec.mjs ../tests/web/browser/flashback.spec.mjs ../tests/web/browser/scene-narrator.spec.mjs ../tests/web/browser/build-edition.spec.mjs`. Synthetic server (`POST /test-fixture`), без provider calls, локаль uk-UA, desktop і mobile. Cases `scene-settings.spec.mjs`: `saving the plan keeps the word target the author typed but could not save yet`; `a refresh without any save keeps typed scene fields and switching scenes drops them`; `an emptied word target stays empty over a refresh`; `saving the word target sends only it and keeps a title changed elsewhere`; `a flashback mark saved in the plan wins over the unchecked flashback field`; `an unsaved own scene rating survives a refresh with all three axes`. Решта перелічених файлів перевіряє, що спогад, оповідач, рейтинг і пізня відповідь `app-info` працюють як раніше. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="own-run-revision"></a>
## Відкритий матеріал після етапу власного запуску

UI-002-S04, UI-002-S05. З теки `frontend` запустити `npx playwright test own-run-revision`. Synthetic server (`POST /test-editor-no-changes`), без provider calls, локаль uk-UA, desktop і mobile. Етап запуску відтворено двома кроками, які бачить сторінка: нова версія на сервері, потім `refresh({fresh:true})`, як на `stage_finished`. S04: чистий буфер кожної вкладки бере нову ревізію без напису, чистий План показує новий план, правка після етапу зберігається. S05: незбережений План, Завдання й Чернетка зберігаються після зміни наступного матеріалу; після зміни свого чи попереднього — 409, правка лишається, збережений матеріал той самий. Наявність процедури не є фактичним PASS; результат запуску записується в журналі виконання.

<a id="run-cost-browser"></a>
## Межа вартості в діалогах згоди

BUDGET-001-S06. Автоматична частина — Playwright `tests/web/browser/run-cost.spec.mjs` (чотирнадцять cases на desktop і mobile): кнопка етапу, повтор перерваного етапу, причина замість суми, «Продовжити» призупиненого запуску, повідомлення про перегляд, що змінився за відкритим діалогом, продовження після прийнятого етапу (сума, останній етап, невдалий перегляд, ціна, що змінилася за відкритим діалогом, один запуск після згоди), оцінювання сцени (сума, місцевий оцінювач, невдалий перегляд) і підсумок хронології. Скасований діалог нічого не запускає. Synthetic server, без викликів провайдерів: `node frontend/node_modules/@playwright/test/cli.js test tests/web/browser/run-cost.spec.mjs --config frontend/playwright.config.mjs`. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="run-auto-retry-browser"></a>
## Автоматичний повтор на картці запуску

RUN-AUTO-RETRY-S08, RUN-AUTO-RETRY-S09, RUN-AUTO-RETRY-S10. Автоматична частина — Playwright `tests/web/browser/run-auto-retry.spec.mjs` (чотири cases на desktop і mobile): картка зупиненого запуску з відмовою готовності `carry_pending` показує неактивну «Повторити перерваний етап» з причиною, а коли перенос закінчився, кнопка сама стає доступною (тихе перечитування готовності через 3 с, без зміни сцени), і її діалог каже «Заплановано до 2 модельних викликів, з них автоматичних повторів після збою — до 1.»; скасований діалог нічого не запускає; розгорнута картка запуску `running` показує «Повтор після збою: завдання, сцена 1» з `auto_retry_pending` першого читання (після перезавантаження) і «Повтор після збою: чернетка, сцена 1» з події `auto_retry_wait` потоку, а згорнута картка показує той самий рядок окремим рядком під підсумком, і таймер лишається в рядку підсумку. Підсумок діалогу «Побудувати пам'ять» з даних сервера («викликів моделі Архіваріуса: до 4, з них автоматичних повторів після збою — до 2») перевіряє `memory-build.spec.mjs`. Запуски, готовність і потік подій підставлено через `page.route`; synthetic server, без викликів провайдерів: `frontend/node_modules/.bin/playwright test -c frontend/playwright.config.mjs run-auto-retry` (з worktree — з `PYTHONPATH=<worktree>/src`). Справжній перенос пам'яті довший за 2 хв і справжня пауза 15 с перед повтором цією перевіркою не покриті. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="editor-carry-browser"></a>
## Редактор за зупиненим переносом пам’яті

EDITOR-CARRY-S02, EDITOR-CARRY-S03, EDITOR-CARRY-S08, EDITOR-CARRY-S13. Автоматична частина — Playwright `tests/web/browser/editor-during-carry.spec.mjs` (чотири cases на desktop і mobile): діалог згоди називає сцену зупинки, скасування нічого не запускає, прийняті правки стають прозою, а запуск наступної сцени радить порядок від останньої сцени до першої; дані, що змінилися за відкритим діалогом, дають відмову на екрані, і наступне натискання питає знову; панель запусків ставить те саме питання, що й основна кнопка; в англійському інтерфейсі діалог не має українського речення. Synthetic server (`POST /test-editor-carry`), без викликів провайдерів: `frontend/node_modules/.bin/playwright test -c frontend/playwright.config.mjs editor-during-carry --workers=1` (з worktree — з `PYTHONPATH=<worktree>/src`). Чи справді редактор не помітив змінених фактів, ця перевірка не показує. Цей зв’язок не є доказом виконання; фактичний запуск фіксується окремо.

<a id="literary-editor-browser"></a>
## Літературний редактор у браузері

LITERARY-EDITOR-S09, S13, S16. Автоматична частина — Playwright `tests/web/browser/literary-editor.spec.mjs` (шість cases на desktop і mobile, без викликів справжніх моделей): перевірка прози залишає зауваги в чернетці-копії, видалена автором заувага після нової перевірки є лише в підсумку, а відкрита чернетка показує нові зауваги й зберігається без конфлікту; незбережений текст вимикає «Запустити» з причиною, Escape повертає фокус на меню твору й нічого не запускає; на екрані 390 px діалог і підсумок уміщуються без горизонтальної прокрутки, а запуск іде з клавіатури; книга «По сценах» з оглядом має рядок і посилання на кожну сцену, а вимкнений огляд зменшує кількість викликів; «Лише повтори» працює без моделі на 390 px, а спосіб читання зберігається в налаштуваннях ролі й стає початковим у діалозі; для книги серії діалог каже, що редактор читає події попередніх книг або що вони не вмістилися, а для книги поза серією не каже нічого. Якість зауваг справжньої моделі ці перевірки не доводять. Наявність процедури не є фактичним PASS; результат runner записується окремо.

<a id="consistency-fix-browser"></a>
## «Виправити автоматично» у браузері

CONSISTENCY-FIX-S01, S08. Автоматична частина — Playwright `tests/web/browser/consistency-fix.spec.mjs` (п’ять cases на desktop і mobile, фікстура `/test-link-fix`, без викликів справжніх моделей): виправлення прози від кнопки до правок, що чекають у чернетці; Escape повертає фокус на панель, а незбережений текст вимикає кнопку; виправлене завдання показує зміни, відхиляється й після другого виправлення приймається; у «Пишу сам» рядок прози дії не має; вікно англійською. Запуск: `cd frontend; ./node_modules/.bin/playwright test -c playwright.config.mjs consistency-fix.spec`. Наявність процедури не є звітом про виконання.

<a id="rewrite-site"></a>
## Сторінка Ghost Rewrite

З теки `frontend` запустити `./node_modules/.bin/playwright test -c playwright.rewrite.config.mjs --reporter=line`. Конфіг сам збирає `workers/rewrite/dist` і віддає його з заголовками `_headers`; сервер Obscura й мережа не потрібні. Cases `tests/web/rewrite/rewrite.spec.mjs` для desktop і mobile починаються з номера сценарію REWRITE-SITE (`S01`…`S11`); знімки трьох екранів на 360 px (`start.png`, `write.png`, `result.png`) лежать у теці кейсу `frontend/test-results/`. Наявність процедури не є фактичним PASS.

Перевірка наживо після публікації — у [інструкції](../rewrite-site.md#перевірка-наживо).
