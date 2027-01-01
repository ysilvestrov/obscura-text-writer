# Obscura Text Writer (Storygen) — специфікація системи

## Purpose

Storygen автоматизує створення українського оповідання за авторським планом із рекомендованим цільовим обсягом до 15 тисяч слів. Автор керує сценами, моделями, редактурою та пам’яттю твору через локальний вебінтерфейс українською або англійською. Це специфікація реалізованої архітектури, а не початковий бріф Gemini чи перелік майбутніх можливостей.

Базову редакцію звірено з кодом на коміті `c53e669` станом на 20 жовтня 2026 року. Від цієї редакції специфікація (`SPEC.MD` і `docs/spec-sections/`) є головним джерелом правди щодо архітектури; подальші зміни документа і відповідного коду виконуються разом.

Використано формат OpenSpec: нормативні розділи `Requirement` та перевірні `Scenario` з `GIVEN / WHEN / THEN`. До 8 грудня 2026 року специфікація була одним кореневим файлом; на 2,4 МБ його не вміщав пакет рев'ю, тож тепер `SPEC.MD` — індекс, а текст лежить у `docs/spec-sections/` ([SPEC-SECTIONS](docs/spec-sections/SPEC-SECTIONS.md#spec-sections)). Це адаптація формату, без встановлення OpenSpec CLI та без твердження про відповідність його типовій структурі каталогів.

## Зміст

[Простежуваність і перевірки](docs/verification/README.md) · [Стан виконання тестів](docs/STATUS.md) · [Мотиви рішень](docs/adr/README.md)

Технічні розділи: [Architecture](#architecture), [матриця R-05](#матриця-перевірок-r-05), [обмеження](#known-limitations-and-deviations), [Source map](#source-map).

**Як читати й додавати.** Кожна вимога лежить у своєму файлі `docs/spec-sections/<ID>.md` разом із якорем, сценаріями й технічним описом; проза без вимог (A1–A9, вступи груп, обмеження, Source map) — у файлах з іменами малими літерами. Нижче зміст за групами в порядку читання. Нова вимога — новий файл `<ID>.md` і рядок у змісті її групи; `scripts/check_docs.py` відхиляє файл поза змістом, файл з іменем не за ID і вимогу в цьому індексі. Перехресні посилання між вимогами — відносні шляхи між файлами (`R22-EDITOR.md#r22-editor`). Гілку, що ще змінює старий монолітний `SPEC.MD`, переносять за процедурою з докстрингу `scripts/split_spec.py`.

## Requirements

- [ARCH-001 — Узгодженість архітектури](docs/spec-sections/ARCH-001.md)
- [RUNTIME-001 — Локальний застосунок](docs/spec-sections/RUNTIME-001.md)
- [DATA-001 — Перевірений імпорт](docs/spec-sections/DATA-001.md)
- [DATA-002 — Авторський контроль структури](docs/spec-sections/DATA-002.md)
- [DATA-003 — Незмінні матеріали версій](docs/spec-sections/DATA-003.md)
- [DATA-004 — Конкурентні зміни](docs/spec-sections/DATA-004.md)
- [DATA-005 — Застарілі залежності](docs/spec-sections/DATA-005.md)
- [DATA-010 — Явне авторське прийняття застарілого тексту](docs/spec-sections/DATA-010.md)
- [RUN-ACCEPTED — Продовження після прийнятої альтернативи](docs/spec-sections/RUN-ACCEPTED.md)
- [RUN-ACCEPT-CLOSE — Запуск не чекає вже ухваленого рішення](docs/spec-sections/RUN-ACCEPT-CLOSE.md)
- [RUN-AUTO-RETRY — Один автоматичний повтор на ціль у головному циклі](docs/spec-sections/RUN-AUTO-RETRY.md)
- [DATA-009 — Похідна актуальність версій](docs/spec-sections/DATA-009.md)
- [DATA-006 — Кошик і відновлення](docs/spec-sections/DATA-006.md)
- [DATA-RENAME — Назва оповідання](docs/spec-sections/DATA-RENAME.md)
- [DATA-007 — Ручна чернетка](docs/spec-sections/DATA-007.md)
- [DATA-008 — Прийняття збереженої чернетки](docs/spec-sections/DATA-008.md)
- [MODEL-001 — Шість незалежних ролей](docs/spec-sections/MODEL-001.md)
- [MODEL-002 — Явний виклик провайдера](docs/spec-sections/MODEL-002.md)
- [MODEL-003 — Каталожна перевірка й згода на модель](docs/spec-sections/MODEL-003.md)
- [MODEL-004 — Блокування після відмови моделі](docs/spec-sections/MODEL-004.md)
- [MODEL-005 — Каталог моделей у налаштуваннях](docs/spec-sections/MODEL-005.md)
- [MODEL-RETIREMENT — Модель, яку провайдер прибирає](docs/spec-sections/MODEL-RETIREMENT.md)
- [OPENROUTER-REASONING — Reasoning ролі з провайдером OpenRouter](docs/spec-sections/OPENROUTER-REASONING.md)
- [DIRECT-PROVIDERS — Прямі провайдери Anthropic та OpenAI](docs/spec-sections/DIRECT-PROVIDERS.md)
- [BUDGET-001 — Явні ліміти й резерв виклику](docs/spec-sections/BUDGET-001.md)
- [CALLS-AND-COSTS — Кількість викликів і суми на екрані](docs/spec-sections/CALLS-AND-COSTS.md)
- [TYPICAL-COST — Орієнтовна ціна запуску](docs/spec-sections/TYPICAL-COST.md)
- [BUDGET-002 — Достовірне завершення обліку](docs/spec-sections/BUDGET-002.md)
- [PIPE-001 — Послідовність сцени](docs/spec-sections/PIPE-001.md)
- [PIPE-002 — Один виконавець на каталог](docs/spec-sections/PIPE-002.md)
- [PIPE-003 — Ідемпотентне створення запуску](docs/spec-sections/PIPE-003.md)
- [PIPE-004 — Відновлення після збою](docs/spec-sections/PIPE-004.md)
- [PIPE-005 — Пауза і скасування](docs/spec-sections/PIPE-005.md)
- [PIPE-006 — Перевірка завершення](docs/spec-sections/PIPE-006.md)
- [PIPE-007 — Слід виконання](docs/spec-sections/PIPE-007.md)
- [CONTEXT-001 — Явний бюджет контексту](docs/spec-sections/CONTEXT-001.md)
- [CONTEXT-004 — Перевірений профіль і ручна активація](docs/spec-sections/CONTEXT-004.md)
- [CONTEXT-002 — План і вже написані події](docs/spec-sections/CONTEXT-002.md)
- [MEMORY-SELECT — Відбір пам’яті під бюджет](docs/spec-sections/MEMORY-SELECT.md)
- [MEMORY-LOCATIONS — Локації сцен і пам’ять місць](docs/spec-sections/MEMORY-LOCATIONS.md)
- [MEMORY-ENTITIES — Учасники записів пам’яті](docs/spec-sections/MEMORY-ENTITIES.md)
- [MEMORY-FACTS — Доповнення пам’яті сталими фактами](docs/spec-sections/MEMORY-FACTS.md)
- [FACT-CHECK — Перевірка фактів](docs/spec-sections/FACT-CHECK.md)
- [LITERARY-EDITOR — Літературний редактор](docs/spec-sections/LITERARY-EDITOR.md)
- [DRAFT-CHAIN — Чернетка з вичиткою](docs/spec-sections/DRAFT-CHAIN.md)
- [CONSISTENCY-FIX — «Виправити автоматично» в узгодженості сцени](docs/spec-sections/CONSISTENCY-FIX.md)
- [LOCATION-ENTRIES — Відомості місця в картці локації](docs/spec-sections/LOCATION-ENTRIES.md)
- [MEMORY-SUMMARY — Підсумки хронології](docs/spec-sections/MEMORY-SUMMARY.md)
- [CONTEXT-005 — Горизонт майбутніх планів](docs/spec-sections/CONTEXT-005.md)
- [STYLE-SAMPLE-001 — Зразок звучання твору](docs/spec-sections/STYLE-SAMPLE-001.md)
- [CONTEXT-003 — Вибрана проза, підтверджена пам’яттю](docs/spec-sections/CONTEXT-003.md)
- [MEMORY-001 — Походження пам’яті](docs/spec-sections/MEMORY-001.md)
- [MEMORY-002 — Пам’ять через фрагменти](docs/spec-sections/MEMORY-002.md)
- [MEMORY-003 — Історія та сумісність пам’яті](docs/spec-sections/MEMORY-003.md)
- [MEMORY-004 — Обмежена нормалізація й точна діагностика](docs/spec-sections/MEMORY-004.md)
- [PROMPT-CONTRACT — Призначення промптів](docs/spec-sections/PROMPT-CONTRACT.md)
- [EDIT-001 — Обмежена точкова редактура](docs/spec-sections/EDIT-001.md)
- [REWRITE-DIFF — Суцільна редактура з програмними змінами](docs/spec-sections/REWRITE-DIFF.md)
- [EDIT-CLASSIFICATION — Окремі необов’язкові поради](docs/spec-sections/EDIT-CLASSIFICATION.md)
- [EDIT-DIAGNOSTICS — Конкретні безпечні помилки редактора](docs/spec-sections/EDIT-DIAGNOSTICS.md)
- [EDIT-REVIEW — Авторський вибір точкових правок](docs/spec-sections/EDIT-REVIEW.md)
- [EDITOR-IMPORT — Імпорт редакції з DOCX](docs/spec-sections/EDITOR-IMPORT.md)
- [MANUSCRIPT-IMPORT — Імпорт рукопису](docs/spec-sections/MANUSCRIPT-IMPORT.md)
- [LANGUAGE-WARNINGS — Локальні мовні попередження](docs/spec-sections/LANGUAGE-WARNINGS.md)
- [BROKEN-TEXT — Втрачені провайдером літери «�»](docs/spec-sections/BROKEN-TEXT.md)
- [UI-001 — Передумови workflow](docs/spec-sections/UI-001.md)
- [UI-002 — Безпека редакторського буфера](docs/spec-sections/UI-002.md)
- [UI-003 — Достовірний стан виконання](docs/spec-sections/UI-003.md)
- [UI-004 — Зрозумілі повідомлення](docs/spec-sections/UI-004.md)
- [UI-005 — Оновлення ресурсів інтерфейсу](docs/spec-sections/UI-005.md)
- [UI-006 — Брендинг і представлення назв](docs/spec-sections/UI-006.md)
- [PERF-001 — Швидка відповідь робочого простору](docs/spec-sections/PERF-001.md)
- [EVAL-001 — Відокремлене оцінювання](docs/spec-sections/EVAL-001.md)
- [EVAL-002 — Калібрування](docs/spec-sections/EVAL-002.md)
- [EVAL-003 — Вимкнення оцінювача](docs/spec-sections/EVAL-003.md)
- [EVAL-004 — Покриття великого твору](docs/spec-sections/EVAL-004.md)
- [EVAL-005 — Відмова і фактична причина помилки](docs/spec-sections/EVAL-005.md)
- [EVAL-006 — Постійне блокування оцінювача для твору](docs/spec-sections/EVAL-006.md)
- [EVAL-007 — Політики workflow та придатність профілю](docs/spec-sections/EVAL-007.md)
- [EXPORT-001 — Відтворюваний експорт](docs/spec-sections/EXPORT-001.md)
- [EXPORT-DOCX — Рукопис DOCX і RTF для редактури](docs/spec-sections/EXPORT-DOCX.md)
- [SECURITY-001 — Локальна межа доступу](docs/spec-sections/SECURITY-001.md)
- [SECURITY-002 — Ключі поза даними ролей](docs/spec-sections/SECURITY-002.md)
- [CONTENT-001 — Мова прози і авторський матеріал](docs/spec-sections/CONTENT-001.md)
- [STORY-LANGUAGE — Мова твору, промптів і прози сцени](docs/spec-sections/STORY-LANGUAGE.md)

## Architecture

- [A1. Межі компонентів і виконання](docs/spec-sections/architecture-a1.md)
- [STORAGE-BOUNDARY — Предметні транзакції сховища](docs/spec-sections/STORAGE-BOUNDARY.md)
- [A2. Домен, версії та сховище](docs/spec-sections/architecture-a2.md)
- [SAVE-UNCHANGED — Незмінне збереження сцени](docs/spec-sections/SAVE-UNCHANGED.md)
- [A3. Авторські операції та кошик](docs/spec-sections/architecture-a3.md)
- [A4. Конфігурація моделей і шлюз генерації](docs/spec-sections/architecture-a4.md)
- [A5. Черга, контекст та публікація результатів](docs/spec-sections/architecture-a5.md)
- [SCENE-DESCRIPTION — Назва та учасники з авторського плану](docs/spec-sections/SCENE-DESCRIPTION.md)
- [SCENE-NARRATOR — Оповідач сцени](docs/spec-sections/SCENE-NARRATOR.md)
- [SCENE-PLAN-TEMPLATE — План нової сцени з попередньої](docs/spec-sections/SCENE-PLAN-TEMPLATE.md)
- [PLAN-NUMBERING — Перенумерація пунктів плану сцени](docs/spec-sections/PLAN-NUMBERING.md)
- [SCENE-CAST-DISPLAY — Імена замість редагування ID](docs/spec-sections/SCENE-CAST-DISPLAY.md)
- [CARD-PHRASING — Картка втілюється, а не переказується](docs/spec-sections/CARD-PHRASING.md)
- [CHARACTER-IMPORT — Початкові картки з Markdown](docs/spec-sections/CHARACTER-IMPORT.md)
- [CHARACTER-TIME — Доступність відомостей за порядком сцен](docs/spec-sections/CHARACTER-TIME.md)
- [A6. Пам’ять та редактура](docs/spec-sections/architecture-a6.md)
- [A7. Автоматичний оцінювач](docs/spec-sections/architecture-a7.md)
- [A8. HTTP, UI, експорт та експлуатаційні межі](docs/spec-sections/architecture-a8.md)
- [A9. Цілісність і холодне резервування](docs/spec-sections/architecture-a9.md)
- [CHARACTER-EXTRACT — Пошук персонажів і місць у прозі моделлю](docs/spec-sections/CHARACTER-EXTRACT.md)
- [CHARACTER-NAMES — Інші імена персонажа та зміна імені зі сцени](docs/spec-sections/CHARACTER-NAMES.md)
- [PLANNER-ACQUAINTANCE — Знайомства головного героя для планувальника](docs/spec-sections/PLANNER-ACQUAINTANCE.md)
- [GHOST-REWRITE — Переписування AI-чернетки по пам’яті](docs/spec-sections/GHOST-REWRITE.md)
- [SCENE-OUTLINE — Конспект сцени для письма в Ghost Mode](docs/spec-sections/SCENE-OUTLINE.md)
- [STYLIST-MODE — Режим Стиліста сцени: «Тільки помилки» / «Стиль і помилки»](docs/spec-sections/STYLIST-MODE.md)
- [RATING-001 — Віковий рейтинг твору й сцени](docs/spec-sections/RATING-001.md)
- [RATING-002 — Запобіжник щодо неповнолітніх](docs/spec-sections/RATING-002.md)
- [BOOK-STRUCTURE — Частини й арки книги](docs/spec-sections/BOOK-STRUCTURE.md)
- [BOOK-LINEAGE — Родовід сцен](docs/spec-sections/BOOK-LINEAGE.md)
- [MEMORY-MERGE — Злиття пам’яті арок](docs/spec-sections/MEMORY-MERGE.md)
- [STORY-TIME — Час історії й спогади](docs/spec-sections/STORY-TIME.md)
- [SERIES-001 — Серії книг і знімок попередньої книги](docs/spec-sections/SERIES-001.md)
- [SERIES-BIBLE-001 — Біблія світу серії](docs/spec-sections/SERIES-BIBLE-001.md)
- [LIBRARY-CARDS — Картки книг у списку](docs/spec-sections/LIBRARY-CARDS.md)
- [BUILD-EDITION-001 — Видання збірки й межа рейтингу](docs/spec-sections/BUILD-EDITION-001.md)
- [LONG-PROSE-TRIAL — Проба довгої прози й серії у виданні без неї](docs/spec-sections/LONG-PROSE-TRIAL.md)
- [STORE-FOOTER — Підвал редактора сцени у виданні Store](docs/spec-sections/STORE-FOOTER.md)
- [DESKTOP-001 — Запуск установленої збірки](docs/spec-sections/DESKTOP-001.md)
- [PACKAGING-001 — Збирання пакета для Microsoft Store](docs/spec-sections/PACKAGING-001.md)
- [MAINT-001 — Діагностика без repair](docs/spec-sections/MAINT-001.md)
- [MAINT-002 — Перевірений холодний backup](docs/spec-sections/MAINT-002.md)
- [MAINT-003 — Відновлення в новий каталог](docs/spec-sections/MAINT-003.md)

## Матриця перевірок R-05

- [Матриця перевірок R-05](docs/spec-sections/r05-matrix.md)

## Known limitations and deviations

- [Known limitations and deviations](docs/spec-sections/known-limitations.md)

## Source map

- [Source map](docs/spec-sections/source-map.md)

## References

- [References](docs/spec-sections/references.md)

## PUB-001. Публічне пакування вихідного коду

- [PUB-001 — Відокремлення публічного коду від приватної історії](docs/spec-sections/PUB-001.md)

## DOCS-SITE. Двомовний сайт інструкцій (R-25)

- [DOCS-SITE — Двомовний сайт інструкцій](docs/spec-sections/DOCS-SITE.md)

## WAITLIST-001. Список очікування платної версії (#119)

- [WAITLIST-001 — Список очікування платної версії](docs/spec-sections/WAITLIST-001.md)

## REWRITE-SITE. Сторінка Ghost Rewrite

- [REWRITE-SITE — Сторінка Ghost Rewrite](docs/spec-sections/REWRITE-SITE.md)

## MCP-BRIDGE. Локальний MCP-клієнт (R-32)

- [MCP-BRIDGE — Локальний MCP-клієнт до сервера Obscura](docs/spec-sections/MCP-BRIDGE.md)
- [STORE-MCP-001 — Міст MCP «з коробки» в пакеті Store](docs/spec-sections/STORE-MCP-001.md)
- [CLAUDE-SKILLS — Скіли Obscura для Claude](docs/spec-sections/CLAUDE-SKILLS.md)
- [WRITING-MODE — Режим твору: пише чат, Obscura чи автор](docs/spec-sections/WRITING-MODE.md)

## Технічне доповнення: редактура diff та допоміжна класифікація

- [Технічне доповнення: редактура diff та допоміжна класифікація](docs/spec-sections/edit-diff-intro.md)
- [EDIT-SENTENCE-CONTEXT — Речення в контексті редакторської правки](docs/spec-sections/EDIT-SENTENCE-CONTEXT.md)
- [BUDGET-LAST-CALL — Вартість останнього виклику в бюджеті](docs/spec-sections/BUDGET-LAST-CALL.md)
- [BUDGET-HISTORY — Історія викликів за сценами](docs/spec-sections/BUDGET-HISTORY.md)
- [EDIT-NO-CHANGES — Відсутність модельних правок не є прийнятною пропозицією](docs/spec-sections/EDIT-NO-CHANGES.md)
- [EDIT-LOOP — Багатопрохідна редактура з одним прийняттям](docs/spec-sections/EDIT-LOOP.md)
- [EDIT-LOOP-STOP — Завершення та recovery](docs/spec-sections/EDIT-LOOP-STOP.md)
- [EDIT-LOOP-REVIEW — Сумарний diff та атомарне завершення](docs/spec-sections/EDIT-LOOP-REVIEW.md)
- [EDIT-WORKFLOW — Єдина редактура для всіх дій](docs/spec-sections/EDIT-WORKFLOW.md)
- [EDITOR-NAME-SPELLING — Редактор зберігає написання імен учасників сцени](docs/spec-sections/EDITOR-NAME-SPELLING.md)

## Перевірність специфікації та стан перевірок

- [DOCS-TRACE — Сталі ID й конкретні перевірки](docs/spec-sections/DOCS-TRACE.md)
- [SPEC-SECTIONS — Специфікація розділами](docs/spec-sections/SPEC-SECTIONS.md)
- [DOCS-STATUS — Датоване свідчення виконання](docs/spec-sections/DOCS-STATUS.md)
- [DEV-TMP — Тимчасові файли розробки й щоденне прибирання](docs/spec-sections/DEV-TMP.md)
- [DEV-GATE-QUEUE — Черга повних прогонів тестів у Claude Code](docs/spec-sections/DEV-GATE-QUEUE.md)
- [CI-SMOKE — Базовий CI для гілок зі змінами коду](docs/spec-sections/CI-SMOKE.md)
- [EDIT-SENTENCE-GROUPS — Одна група прийняття на речення](docs/spec-sections/EDIT-SENTENCE-GROUPS.md)
- [REVIEW-BULK-SELECT — Пакетні позначки в перегляді правок](docs/spec-sections/REVIEW-BULK-SELECT.md)
- [ROLE-PROFILES — Переносимі комплекти ролей](docs/spec-sections/ROLE-PROFILES.md)
- [ONBOARDING-BUNDLES — Вбудовані комплекти OpenRouter](docs/spec-sections/ONBOARDING-BUNDLES.md)
- [ONBOARDING-ROUTE — Типова дорога нових творів](docs/spec-sections/ONBOARDING-ROUTE.md)
- [ONBOARDING-KEY — Безкоштовна перевірка ключа OpenRouter](docs/spec-sections/ONBOARDING-KEY.md)
- [ONBOARDING-WIZARD — Майстер першого запуску](docs/spec-sections/ONBOARDING-WIZARD.md)

## Супровід критичних модулів (R-13, 22.10.2026)

- [Супровід критичних модулів (R-13, 22.10.2026)](docs/spec-sections/critical-modules-intro.md)
- [R16-META — Картка публікації та публічні підписи](docs/spec-sections/R16-META.md)
- [R16-COVER — Обкладинка й цілісність публікаційних даних](docs/spec-sections/R16-COVER.md)
- [R16-SUGGEST — Переглядна пропозиція порожніх метаданих](docs/spec-sections/R16-SUGGEST.md)
- [MEMORY-FORWARD — Авторський відбір пам’яті для наступних сцен](docs/spec-sections/MEMORY-FORWARD.md)
- [R16-EBOOK — Локальні FB2 та EPUB зі спільного знімка](docs/spec-sections/R16-EBOOK.md)
- [R16-PDF — Книжковий PDF A5](docs/spec-sections/R16-PDF.md)
- [LIBRARY-PUBLISH — Публікація в бібліотеку Obscura](docs/spec-sections/LIBRARY-PUBLISH.md)
- [LIBRARY-STATS — Статистика бібліотеки Obscura](docs/spec-sections/LIBRARY-STATS.md)
- [UI-FEEDBACK — Статус роботи над сценою й керовані повідомлення](docs/spec-sections/UI-FEEDBACK.md)
- [MANUAL-POLICY — Поточний вибір пам’яті для нового ручного тексту](docs/spec-sections/MANUAL-POLICY.md)
- [PLANNER-JSON — Обгортка JSON та конкретні помилки планувальника](docs/spec-sections/PLANNER-JSON.md)
- [R18-STATS — Локальна статистика матеріалів, пам’яті й контексту](docs/spec-sections/R18-STATS.md)

## Ручний маршрут сцени (R-20)

- [R20-WORKSPACE — Видимі етапи та безпечна основна дія](docs/spec-sections/R20-WORKSPACE.md)
- [ROLE-SETTINGS-LINK — Підказка налаштування ролі веде до її налаштувань](docs/spec-sections/ROLE-SETTINGS-LINK.md)
- [WORKSPACE-TOOLS — Межа сцени й твору](docs/spec-sections/WORKSPACE-TOOLS.md)
- [R20-EDITOR-SOURCE — Зафіксоване джерело окремої редактури](docs/spec-sections/R20-EDITOR-SOURCE.md)
- [R20-RECOVERY — Налаштування за причиною зупинки та достовірний usage](docs/spec-sections/R20-RECOVERY.md)
- [R21-SETTINGS — Налаштування за розділами та незалежні буфери](docs/spec-sections/R21-SETTINGS.md)
- [R21-EVALUATOR-FORM — Звичайні поля та явний технічний JSON](docs/spec-sections/R21-EVALUATOR-FORM.md)
- [R24-LOCALE — Український та англійський вебінтерфейс](docs/spec-sections/R24-LOCALE.md)
- [R24-MESSAGES — Каталоги та незмінний оригінал діагностики](docs/spec-sections/R24-MESSAGES.md)
- [R26-CLI-LANG — Мова текстів поза браузером](docs/spec-sections/R26-CLI-LANG.md)
- [MEMORY-REUSE — Авторське використання історичної пам’яті](docs/spec-sections/MEMORY-REUSE.md)
- [MEMORY-CONFIRM — Авторське підтвердження ядра пам’яті](docs/spec-sections/MEMORY-CONFIRM.md)
- [R22-SOURCE — Ядро Markdown і точні координати](docs/spec-sections/R22-SOURCE.md)
- [R22-EDITOR — Візуальне форматування й сумісність версій](docs/spec-sections/R22-EDITOR.md)
- [R22-MARKUP — Форматування в pipeline та книгах](docs/spec-sections/R22-MARKUP.md)
- [R23-COMMENTS — Збережені коментарі автора](docs/spec-sections/R23-COMMENTS.md)
- [R23-SAVE — Атомарний текст і нотатки](docs/spec-sections/R23-SAVE.md)
- [R23-ANNOTATION-UI — Коментарі у візуальній чернетці](docs/spec-sections/R23-ANNOTATION-UI.md)
- [R23-REWRITE — Один виклик письменника за збереженими вказівками](docs/spec-sections/R23-REWRITE.md)
- [R23-REVIEW — Спільний diff і чернетка як ціль прийняття](docs/spec-sections/R23-REVIEW.md)
- [R23-APPLY — Атомарне рішення автора](docs/spec-sections/R23-APPLY.md)
- [R20-POSITION — Відновлення місця роботи](docs/spec-sections/R20-POSITION.md)
- [WORKSPACE-TRANSITION — Перехід між сценами й вкладками](docs/spec-sections/WORKSPACE-TRANSITION.md)
- [R20-BRIEF-REVIEW — Видима пропозиція завдання](docs/spec-sections/R20-BRIEF-REVIEW.md)
- [BRIEF-FORM — Звичайний вигляд завдання письменнику](docs/spec-sections/BRIEF-FORM.md)
- [EXPORT-CLEAN — Авторське рішення без службових вставок](docs/spec-sections/EXPORT-CLEAN.md)

## Вилучено R-28 (R-44, PR 1)

- [Вилучено R-28 (R-44, PR 1)](docs/spec-sections/r28-removed-intro.md)
- [R28-REMOVED — Старі дані R-28 без впливу на актуальність](docs/spec-sections/R28-REMOVED.md)

## Валідація книги (R-44)

- [Валідація книги (R-44)](docs/spec-sections/book-validation-intro.md)
- [VALID-LINKS — Зв'язки сцени та їхня валідність](docs/spec-sections/VALID-LINKS.md)
- [VALID-MEMORY — Рішення для пам'яті, рівноцінність прози й перенос пам'яті](docs/spec-sections/VALID-MEMORY.md)
- [EDITOR-CARRY — Редактор сцени за зупиненим переносом пам’яті](docs/spec-sections/EDITOR-CARRY.md)
- [VALID-CARDS — Інвалідація зв'язків після зміни карток і локацій](docs/spec-sections/VALID-CARDS.md)
- [VALID-AUDITOR — Роль «Ревізор» і перевірка зв'язку](docs/spec-sections/VALID-AUDITOR.md)
- [VALID-RUN — Перевірка сцени й валідація книги Ревізором](docs/spec-sections/VALID-RUN.md)
- [VALID-UI — Валідація книги в меню твору](docs/spec-sections/VALID-UI.md)
- [RUN-RECOVERY-UI — Видимі дії відновлення](docs/spec-sections/RUN-RECOVERY-UI.md)
- [WORD-TARGET — Рекомендований обсяг](docs/spec-sections/WORD-TARGET.md)
- [IMPORT-NUMBER — Авторський номер сцени](docs/spec-sections/IMPORT-NUMBER.md)
- [IMPORT-PUBLISH — Атомарне збереження імпорту](docs/spec-sections/IMPORT-PUBLISH.md)
- [IMPORT-ADDITIVE — Доповнювальний імпорт](docs/spec-sections/IMPORT-ADDITIVE.md)
- [PLAN-PREAMBLE — Редагування вступу плану](docs/spec-sections/PLAN-PREAMBLE.md)
- [WRITING-TARGET — Атомарний обсяг і профіль письма](docs/spec-sections/WRITING-TARGET.md)
- [IMPORT-UI — Журнал і результат доповнювального імпорту](docs/spec-sections/IMPORT-UI.md)
- [MODEL-METADATA — Тариф і відомі ліміти вибраної моделі](docs/spec-sections/MODEL-METADATA.md)
- [GENERATION-DIAGNOSTICS — Безпечна причина провайдерської відмови](docs/spec-sections/GENERATION-DIAGNOSTICS.md)
- [IMPORT-COUNTS — Доказові кількості журналу імпорту](docs/spec-sections/IMPORT-COUNTS.md)
- [MODEL-JSON — Зовнішня обгортка структурованої відповіді моделі](docs/spec-sections/MODEL-JSON.md)
- [WORKSPACE-TELEMETRY — Одна дія з попередньою інформацією](docs/spec-sections/WORKSPACE-TELEMETRY.md)
- [UI-APP-DIALOGS — Підтвердження й введення в інтерфейсі](docs/spec-sections/UI-APP-DIALOGS.md)
- [CODEX-SKILLS — Переносні скіли Obscura для Codex](docs/spec-sections/CODEX-SKILLS.md)

