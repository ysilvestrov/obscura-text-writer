<a id="long-prose-trial"></a>
### Requirement: LONG-PROSE-TRIAL — Проба довгої прози й серії у виданні без неї

У виданні без довгої прози (`store`, BUILD-EDITION-001) автор SHALL мати одну безкоштовну пробу на теку творів: одну книгу (`kind=story`) або одну серію (`kind=series`) з двома книгами й біблією світу. Пробу вмикає лише автор явною дією з підтвердженням: маршрутом вмикання, створенням пробної серії або імпортом рукопису як пробної книги; міст MCP її не вмикає. Книга проби, книги з переліку серії проби (`books`, до двох, без біблії) і одна запам'ятована біблія серії проби (`bible`) SHALL мати довгу прозу (частини, арки, злиття пам'яті, серія), як у виданні `paid`, крім межі рейтингу: вона лишається межею `store`. Проба MUST NOT закінчуватися з часом і MUST NOT вмикатися вдруге: кошик чи видалення книги або серії її не повертають. Перелік `books` і `bible` MUST лише доповнюватися: книга чи біблія, що вийшла із серії проби, зберігає довгу прозу як окрема книга й місця не звільняє, у жодну іншу серію не входить (ні книгою, ні біблією), а книга чи біблія, додана в серію проби поза переліком (зокрема в іншому виданні), лишається лише для читання. Решта книг із частинами чи в серіях лишаються лише для читання й експорту (BUILD-EDITION-001-S08). Видання з довгою прозою (`full`, `paid`) відмітку проби MUST NOT читати й писати.

Проба — відповідність правилам каналу, а не захист від обходу: нова тека творів чи збірка з коду дають усе й так.

<a id="long-prose-trial-s01"></a>
#### Scenario: LONG-PROSE-TRIAL-S01 — Вмикання проби з підтвердженням
- GIVEN видання `store` без проби і книга поза серією або серія не більше ніж із двома книгами
- WHEN автор вмикає пробу для книги чи серії (`POST /api/long-prose-trial` з `confirm: true`) або створює серію з `trial: true`
- THEN книга чи серія отримує довгу прозу, а відповідь — стан проби `used` з назвою
- AND без `confirm` — 422 `TRIAL_CONFIRM`; книга серії — 400 `TRIAL_IN_SERIES`; серія з трьома книгами — 400 `TRIAL_SERIES_FULL`; потрібне рівно одне з `story_id`, `series_id`, інакше 422
- AND сторінка `/series` відкрита, поки проба вільна або проба — серія; проба на книзі її закриває.

<a id="long-prose-trial-s02"></a>
#### Scenario: LONG-PROSE-TRIAL-S02 — Проба одна
- GIVEN видання `store` і проба, ввімкнена на книзі
- WHEN автор вмикає пробу вдруге (зокрема з двох вкладок одночасно) або прибирає книгу проби в кошик
- THEN друге вмикання — 400 `TRIAL_USED`, відмітка не змінюється, з двох одночасних вмикань успішне рівно одне
- AND книга в кошику лишає пробу використаною (`trial_state.state == 'used'` з її назвою), а інша книга з частинами лишається лише для читання.

<a id="long-prose-trial-s03"></a>
#### Scenario: LONG-PROSE-TRIAL-S03 — Серія проби з двох книг
- GIVEN видання `store` і серія проби
- WHEN автор додає нову книгу, переносить у серію книгу (зокрема з частинами), виводить книгу із серії й повертає її або додає біблію
- THEN дві книги потрапляють у `books` і редагуються, третя через будь-який шлях — 400 `TRIAL_SERIES_FULL` без запису (без осиротілого твору)
- AND перенесення в іншу серію лишається відмовою «лише для читання», а пробна книга (`kind=story`) у серію не входить (`TRIAL_BOOK_ALONE`)
- AND книга, що вийшла, зберігає частини й місце, а в іншу серію (книгою чи біблією) не входить (`TRIAL_BOOK_ALONE`); повернення місця не займає
- AND біблія місця книги не займає й редагується, але запам'ятовується (`bible`) при вмиканні чи першому вході: друга біблія — 400 `TRIAL_BIBLE_USED`, тож біблія не стає місцем для обміну книг
- AND книга, додана в серію проби у виданні `full`, у `store` лише для читання (`READ_ONLY_SERIES`).

<a id="long-prose-trial-s04"></a>
#### Scenario: LONG-PROSE-TRIAL-S04 — Імпорт рукопису як пробна книга
- GIVEN видання `store` і рукопис із частинами
- WHEN автор переглядає й застосовує імпорт
- THEN з вільною пробою або пробою на серії перегляд розбирає частини (`edition.parts_allowed`, `edition.trial`), застосування з частинами без `trial` — 400 `NO_LONG_PROSE`, з `trial: true` — книга з частинами й відмітка проби в одній транзакції
- AND за використаної проби `trial: true` — 400 `TRIAL_USED` до будь-якого запису; `trial` разом із `series` — 422
- AND імпорт у серію проби займає місце в `books` (третій — `TRIAL_SERIES_FULL`), а в іншу серію — 400 `NO_LONG_PROSE`.

<a id="long-prose-trial-s05"></a>
#### Scenario: LONG-PROSE-TRIAL-S05 — Видання з довгою прозою й межа рейтингу
- GIVEN видання `full` або книга проби у виданні `store`
- WHEN автор вмикає пробу, імпортує з `trial: true` або зберігає для книги проби сексуальний рівень 2
- THEN у `full` вмикання — 400 `TRIAL_NOT_NEEDED`, прапорець `trial` імпорту ігнорується (поєднання `trial` із `series` — 422 у будь-якому виданні), `trial_state` — `none` без читання бази
- AND у `store` рівень 2 для книги проби відхиляється, як і для будь-якої книги (BUILD-EDITION-001-S02).

<a id="long-prose-trial-s06"></a>
#### Scenario: LONG-PROSE-TRIAL-S06 — Стан проби в app-info і чаті
- GIVEN видання `store`
- WHEN інтерфейс запитує `GET /api/app-info` або чат отримує відмову межі видання чи проби
- THEN `app-info` містить `long_prose_trial` (`none`/`available`/`used`, `kind`, `id`, `title`)
- AND підказка моста після пояснення платної версії додає речення про вільну пробу (`available`) або про використану (`used`); відмови `TRIAL_USED`, `TRIAL_SERIES_FULL`, `TRIAL_IN_SERIES`, `TRIAL_BOOK_ALONE`, `TRIAL_BIBLE_USED` теж стають підказкою; без стану проби речення немає.

<a id="long-prose-trial-s07"></a>
#### Scenario: LONG-PROSE-TRIAL-S07 — Інтерфейс проби
- GIVEN видання `store` і вікно Obscura
- WHEN проба вільна
- THEN налаштування пласкої книги поза серією й банер книги з частинами (поруч із незмінним текстом `READ_ONLY`, окремим вузлом) SHALL пропонувати «Спробувати частини й арки на цій книзі»; сторінка «Серії» SHALL пропонувати «Створити пробну серію» і «Зробити пробною серією» для серії не більше ніж із двома книгами без біблії, а серії інших видань SHALL показуватися без посилання; діалог імпорту рукопису з частинами SHALL мати позначку «Імпортувати з частинами як пробну книгу», без якої частини не надсилаються, а `trial` і `series` разом MUST NOT надсилатися
- AND кожне вмикання SHALL спершу просити підтвердження з назвою книги чи серії, а після успіху сторінка SHALL перезавантажуватися
- AND після проби ці місця SHALL показувати «Пробу використано на «X»» (без назви — «Пробу вже використано») і посилання списку очікування, якщо його адреса є; список серій і форма серії книги SHALL містити лише серію проби, «Нова книга» SHALL бути вимкнена з підказкою `TRIAL_SERIES_FULL`, коли в серії проби дві книги, а вихід книги із серії проби SHALL попереджати, що місце не звільниться
- AND модулі книги (структура, поле «Арка», меню збирання пам'яті, факти приквела) SHALL питати поле `long_prose` твору, тож книга проби редагується, як у платній збірці; тексти відмов проби SHALL перекладатися (`trial.refusal.*`).

#### Технічний опис і сумісність (LONG-PROSE-TRIAL)

- **Специфікація зміни.** `docs/superpowers/specs/2026-11/2026-11-26-long-prose-trial-design.md` (R-47, #287).
- **Відмітка.** `storage/long_prose_trial.py`: запис `app_settings['long_prose_trial']` = `Trial {kind, id, claimed_at, books, bible}`; `claim(db, kind, id, books, now, bible=None)` на відкритій транзакції — `INSERT … ON CONFLICT(key) DO NOTHING` і перевірка `rowcount` (інакше `TRIAL_USED`); `admit(db, series_id, story_id)` дописує книгу серії проби в `books` або відмовляє `TRIAL_SERIES_FULL` (у виданні з довгою прозою й для інших серій нічого не робить); `admit_bible(db, series_id, story_id)` запам'ятовує першу біблію серії проби або відмовляє `TRIAL_BIBLE_USED`; `covers(trial, story_id)`; `trial_state(repo)`.
- **Предикати.** `book/guard.py::long_prose_for` / `story_long_prose` / `series_long_prose` у виданні без довгої прози читають відмітку (`covers`): книга проби, книга з `books`, запам'ятована біблія. Нові відмови — константи `TRIAL_USED`, `TRIAL_SERIES_FULL`, `TRIAL_IN_SERIES`, `TRIAL_CONFIRM`, `TRIAL_NOT_NEEDED`, `TRIAL_BOOK_ALONE`, `TRIAL_BIBLE_USED`.
- **Вмикання.** `web/routes_long_prose_trial.py::claim_trial` (у `ALLOWED` middleware: маршрут перевіряє сам) → `storage/long_prose_trial.py::claim_target` в одній транзакції; `storage/series.py::create_series(repo, title, trial=True)` пише відмітку в транзакції серії; `manuscript_store.publish_manuscript(..., trial=True)` — у транзакції книги.
- **Допуск у серію.** `series.require_book_slot(db, series_id, number, story_id)` викликає `admit`; так його проходять `set_story_series` (нова книга, перенесення) і імпорт рукопису (`created.id`). `create_book` перевіряє місце до створення твору. `set_story_series` для книги, яку покриває проба, дозволяє лише серію проби або вихід із серії (`_require_not_trial_book`, обидві гілки — книга й біблія), а біблію серії проби пропускає через `admit_bible`; вмикання на серії запам'ятовує наявну біблію. Маршрут `PATCH /api/stories/{story_id}/series` вирішує вхід за серією призначення (`series_long_prose`), а middleware пропускає його, коли `series_id` тіла — серія проби.
- **Імпорт.** `manuscript_import._edition(repo)` → `edition {parts_allowed, series_allowed, trial}` перегляду; `effective_settings(settings, repo)`; `_require_import_edition(repo, body)` до будь-якого запису; `ManuscriptApply.trial` (з `series` — 422).
- **Інтерфейс (S07).** `GET /api/stories/{id}` має поле `long_prose` (`guard.long_prose_for`; у виданні з довгою прозою без читання БД). Глобали шаблонів `web/app.py`: `series_screen()` (довга проза — `True` без БД; інакше `trial_state` `available` або проба на серії) керує кнопкою «Серії» бібліотеки й рядками серії та маркерів частин діалогу імпорту, `series_open(id)` = `series_long_prose` — посиланням на серію. `static/long-prose-trial.js`: `trialState`, `usedText`, `claimBody`, `claimTrial` (підтвердження → `POST /api/long-prose-trial` → `location.reload()`, бо `appInfo()` кешує відповідь на сторінку), `usedNotice`. `book-structure-ui.js` (банер і вузол `#book-readonly-trial`), `book-structure-panel.js` (картка `#book-structure-trial` на місці панелі), `memory-build.js`, `series-facts.js` читають `long_prose` твору; `series-page.js` і `series-settings.js` — стан проби з `app-info`; `manuscript-import.js::importScope(edition, trialChecked, seriesId)` вирішує, що надсилає `applyBody`, за полем `edition` перегляду. Фікстура браузерних тестів має `POST /test-reset-trial`.
- **Підказки.** `app-info` віддає `long_prose_trial`; міст (`mcp/bridge.py::edition_hint`) читає `app-info` з кожною відмовою межі й передає стан у `mcp/edition.py::edition_refusal(detail, waitlist_url, trial_state)` (`TRIAL_AVAILABLE_TEXT`, `TRIAL_USED_TEXT`).
- **Сумісність.** Міграцій немає: ключ `app_settings` новий, старіші версії й видання з довгою прозою його не читають. Резервна копія переносить відмітку разом із базою.
- **Відомі обмеження.** Пробу обходить нова тека творів (свідомо). Чат пробу не вмикає й не бачить у `get_story`, що книга пробна: йому вистачає `edition` імпорту й підказки відмови. Список серій рахує книги окремим запитом на серію, поки проба вільна. Кнопка «Нова книга» на екрані серії проби рахує поточні книги серії, а не місця `books`: після виходу книги кнопка знову активна, хоча сервер відмовить `TRIAL_SERIES_FULL` (перекладено); `app-info` перелік місць не віддає.

