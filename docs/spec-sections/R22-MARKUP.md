<a id="r22-markup"></a>
### Requirement: R22-MARKUP — Форматування в pipeline та книгах

markdown_document.py SHALL надавати структурну проєкцію raw Markdown через markdown-it-py з явним html=False, без linkify/typographer. Абзаци, переноси, strong/em перетворюються на InlineRun з codepoint межами source та станом bold/italic; парні маркери мають FormatSpan. Непідтримані блоки/inline code/links/images/raw HTML зберігаються буквально як opaque. Для підтриманого тексту неперевірне лексичне відображення SHALL давати помилку, без fuzzy rebinding або мовчазного видалення. Raw HTML виявляється як буквальний блок і не стає авторськими XML/HTML елементами. Legacy plain не розбирається як Markdown.

Новий draft SHALL мати content_format=markdown, заданий контрактом, а не пошуком зірочок у відповіді. Редактор і його base/working/result версії SHALL успадковувати формат конкретного source draft/prose, включно з багатопрохідним циклом. make_context додає стабільні Markdown-preservation instructions до system до chars/token estimate/api_request/fingerprint; output_content_format фіксується у fragments. Власний рольовий промпт проходить чинний stage/mode/schema контракт, а додаткові правила не замінюють його призначення чи JSON-схему patches. Провайдер отримує саме порахований запит; прихованих викликів або нових ролей немає. Пам’ять/evidence SHALL продовжувати використовувати raw source, точні offsets/quotes й історичні version IDs, без переприв’язки до видимого тексту.

Спільна редакторська review логіка SHALL з’єднувати реченнєві групи, якщо правки взаємозалежні через парні strong/em маркери у source або candidate. Групування Markdown має grouping_version=2, plain лишається1. Одна половина форматної пари не приймається окремо; preview, service apply та storage transaction перевіряють цілі групи. Storage SHALL перевіряти content_format result_ref проти frozen source разом із чинними guards; metadata не втрачається під час publication.

Publication capture SHALL фіксувати content_format у Chapter та scene manifest разом із raw source/SHA. Snapshot/manifest schema лишається2 з additive полем; exporter protocol=3 відрізняє нову інтерпретацію. Book word_count використовує видимий текст. publication/markup.py створює лише allowlisted strong/emphasis у FB2, strong/em у EPUB та b/i/br у ReportLab; усі авторські текстові значення екрануються. Карткова анотація й метадані залишаються plain. PDF використовує комплектні Regular/Bold/Italic/BoldItalic й перевіряє glyph coverage; зовнішні зображення/HTML не завантажуються. Чинні XSD/EPUB/font/hash/layout checks залишаються обов’язковими.

TXT SHALL містити видимий текст без дозволених форматних маркерів. MD SHALL зберігати source Markdown; legacy plain і текстові заголовки екрануються для збереження видимого значення. Raw source версії не змінюється через експорт. Старі plain FB2/EPUB/PDF лишаються буквальними. Непідтримані конструкції не перетворюються на прихований HTML або зображення; повний CommonMark publishing не входить у MVP.

#### Scenario: R22-MARKUP-S01 — Єдине форматування у форматах публікації
GIVEN сцени з явним Markdown або legacy plain та безпечна картка
WHEN створено TXT/MD/FB2/EPUB/PDF
THEN підтримані marks відтворюються відповідно до формату, plain зірочки лишаються literal, raw HTML не виконується, а scene manifest містить content_format; старі plain export checks залишаються чинними.

#### Scenario: R22-MARKUP-S02 — Промпт і формат редакторської версії
GIVEN writer context або Markdown source редактора/циклу
WHEN сформовано реальний API request й отримано завершену відповідь fake gateway
THEN формат зафіксовано у metadata, preservation rules присутні в порахованому system, робочі копії й accepted edited version зберігають content_format.

#### Scenario: R22-MARKUP-S03 — Цілісність парних маркерів при прийнятті
GIVEN дві правки різних речень додають/видаляють пару форматних маркерів
WHEN автор обирає лише частину такої групи
THEN preview/apply відхиляє вибір до публікації; повний вибір дозволений без ослаблення source/CAS guards.

#### Scenario: R22-MARKUP-S04 — Незмінні докази Markdown
GIVEN проза з raw Markdown та exact evidence fragments
WHEN пам’ять зберігає факт із фрагмента
THEN quote лишається дослівним raw source з його маркерами, а не видимою проєкцією.


