### Requirement: R16-EBOOK — Локальні FB2 та EPUB зі спільного знімка

Система SHALL експортувати FB2 namespace FictionBook 2.0 й EPUB package 3.0 (можливості EPUB 3.3) без модельних викликів, зміни прози або зовнішніх ресурсів. Один активний scene — один розділ з поточною назвою; кошик виключено. Читацькі метадані SHALL використовувати тільки публічні підписи, без внутрішніх story/version IDs.

#### Scenario: R16-EBOOK-S01 — Текст, поля й обкладинка

- GIVEN сім активних сцен з українським текстом і картка з авторами, перекладачами, жанрами, анотацією, ключовими словами, циклом, датою, видавцем, ISBN, правами, мовою оригіналу та PNG/JPEG
- WHEN автор експортує FB2 або EPUB
- THEN порядок/назви/проза/публічні метадані й обкладинка збережені; plain text екранований як текст, а не HTML; FB2 проходить комплектну XSD, EPUB має navigation, spine й локальні ресурси.

#### Scenario: R16-EBOOK-S02 — Неповнота й непридатні дані

- GIVEN відсутня або застаріла сцена, відсутні обов’язкові FB2 автор/жанр, непридатний XML символ або пошкоджений blob
- WHEN автор виконує експорт
- THEN неповнота вимагає explicit allow_incomplete; попередження лишаються тільки в окремому manifest, книга не містить службового маркування; решта помилок не обходиться цим прапорцем, пошкоджений файл не видається як успіх.

#### Scenario: R16-EBOOK-S03 — Незмінність і завершення публікації

- GIVEN знімок отримано, а поточні метадані/проза змінюються або запис manifest завершується помилкою
- WHEN виконується export/download
- THEN файл містить лише захоплені джерела; edition ID сталий, export ID новий; попередній файл доступний, новий orphan недоступний; зміна файла виявляється SHA-256, у тому числі при завантаженні manifest.

#### Scenario: R16-EBOOK-S04 — Явна форма публікації

- GIVEN робоча область твору з обраною прозою
- WHEN автор відкриває «Опублікувати»
- THEN форма явно обирає MD/TXT/FB2/EPUB/PDF і allow_incomplete, веде до картки; «Скасувати» не викликає API; busy/dirty/saving блокують виклик; помилка показана біля форми й зберігає попередні посилання; успіх замінює посилання. Вибір сцени не є умовою експорту твору.

#### Scenario: R16-EBOOK-S05 — Перевірка форматів на великому творі

- GIVEN синтетичні сім сцен понад 15 тисяч слів, мінімальна й повна картки та неповний контроль
- WHEN розробник виконує scripts/check_ebooks.py з локальними Java й офіційним EPUBCheck
- THEN усі FB2 проходять локальну XSD, EPUB — офіційний validator; результат із хешами й кодами виходу записується окремо від pytest; візуальне читання книги є окремою ручною перевіркою.

Техніка: `publication/fb2.py` будує XML stdlib і lazy-import lxml (publication extra lxml>=6,<7; lock6.1.3). SHA-256 комплектних чотирьох XSD перевіряється перед використанням; resolver дозволяє тільки ці локальні ресурси, no_network/load_dtd=false/resolve_entities=false, вихід з DTD/entities заборонено. FB2 потребує автора й жанру; публічне ім’я цілком зберігається в nickname, без вигаданого поділу. Publisher/ISBN/rights — custom-info, без неправдивого publish-info друкованого джерела. Обкладинка — base64 binary + xlink. `publication/epub.py` формує UTF-8 XHTML/OPF/container/nav/ZIP: mimetype перший і ZIP_STORED, решта DEFLATED, одна scene на XHTML; окрема cover page у spine та cover-image. Authors — creator/aut, translators — contributor/trl, genres/keywords — subject з ознакою походження; source-language — власний metadata vocabulary; цикл — belongs-to-collection/group-position, ISBN — додатковий identifier. EPUB допускає відсутнього автора; обов’язкові title/language/stable edition identifier/modified. CSS використовує відносний serif без мережевих шрифтів або кольорів UI. Runtime структурна перевірка контролює ZIP paths/duplicates, package metadata, manifest/spine/nav, локальні посилання, заборону активного контенту, DTD/entities та 64MiB uncompressed ceiling. Вона не підміняє офіційний EPUBCheck. Java/EPUBCheck — лише dev acceptance, не runtime сервера.

Для legacy plain фізичний непорожній рядок — p, порожній рядок — FB2 empty-line або EPUB p/br; для явно позначеного Markdown діє структурна проєкція R22-MARKUP; CRLF/CR нормалізуються як роздільники. Символи, відступи всередині рядків і тире не виправляються. Недопустимі XML1.0 controls/surrogates відхиляються, не зникають мовчки. MIME: application/x-fictionbook+xml, application/epub+zip; MD/TXT text/markdown|text/plain, manifest application/json. Картка зберігається на окремій сторінці зі своїм dirty/CAS guard; story export працює лише зі збереженою карткою. PDF реалізований окремим renderer R16-PDF. Перевірка схеми не доводить літературної якості або вигляду в кожному читачі.


