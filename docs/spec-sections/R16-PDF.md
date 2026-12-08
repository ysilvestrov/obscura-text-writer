### Requirement: R16-PDF — Книжковий PDF A5

Експорт PDF SHALL використовувати той самий captured Book, правила активних матеріалів/неповноти й manifest-last, що й інші формати; він не викликає модель. PDF SHALL мати A5 148×210мм, поля17мм/нижнє18мм, Noto Serif11pt/15pt, абзацний відступ4мм, вбудовані комплектні шрифти й придатний для виділення український текст. Формат додається до чинної форми, API та download allowlist із application/pdf.

#### Scenario: R16-PDF-S01 — Книга, зміст і номери

- GIVEN сім сцен, назва/публічні автори/цикл і необов’язкова завантажена обкладинка
- WHEN автор експортує PDF
- THEN cover вписаний пропорційно без crop на білому, далі титул, зміст із фізичними номерами й розділи у порядку сцен; титул/обкладинка без видимого номера, зміст і наступні сторінки мають послідовні номери; plaintext/українські символи не перетворюються на markup.

#### Scenario: R16-PDF-S02 — Шрифти й помилки до публікації

- GIVEN відсутній ReportLab, пошкоджений комплектний шрифт/ліцензія або символ без glyph у Noto Serif
- WHEN формується PDF
- THEN конкретна помилка зупиняє публікацію; для unsupported glyph показано U+codepoint без заміни символу; MD/TXT не вимагають ReportLab. Manifest PDF містить format_details з версією ReportLab, профілем і pinned font source/commit/SHA-256/license.

#### Scenario: R16-PDF-S03 — Великий і неповний твір

- GIVEN сім сцен понад15k слів, довгі заголовки/слова або явно дозволена неповнота
- WHEN автор експортує PDF
- THEN текст переноситься, номер змісту відповідає початку розділу, немає штучних парних/порожніх сторінок; неповнота видима на титулі й відповідній сцені; порожній неповний твір не містить службового TOC placeholder. Автоматичний extract/bounds контроль і візуальний render є різними перевірками.

Техніка: `publication/pdf.py` lazy-import ReportLab4.x (lock4.5.1, BSD), Platypus BaseDocTemplate/Frame/Paragraph/TableOfContents з multiBuild до10 passes. Frame без внутрішнього padding відповідає полям; Front template пригнічує footer, Body друкує9pt номер на9мм віднизу. afterFlowable зафіксованого заголовка створює bookmark/TOCEntry/outline; користувацькі назви повторно екрануються при передаванні в TOC. Кожна сцена починається з нової сторінки; widow/orphan обмеження, keepWithNext для заголовка, splitLongWords. Непорожній фізичний рядок — абзац; порожній — вертикальний пропуск, кінцеві пусті рядки не створюють сторінок. PDF має типографічне перенесення й нормалізацію пробільних роздільників Paragraph; семантичний текст/Unicode/тире не спрощуються до ASCII. Поля титулу: effective_title, автори, optional цикл/номер/видавець/дата. Інші поля лишаються в manifest, а не вигадуються на титулі. Надзвичайно довгий титул може займати кілька сторінок; це не фіксований одноаркушний постер.

Чотири незмінені статичні NotoSerif Regular/Italic/Bold/BoldItalic з OFL-1.1 зберігаються в publication/resources/fonts; pinned upstream notofonts/noto-fonts commit ffebf8c1ee449e544955a7e813c54f9b73848eac, файли/хеші в manifest.json. TTF і OFL bytes не нормалізуються Git. Кожний PDF перевіряє хеші всього комплекту перед реєстрацією fonts; process lock захищає першу реєстрацію, об’єкти PDF не поділяються між запитами. Перевірка glyph coverage для Regular/Bold охоплює всі видимі author text перед layout. Системні шрифти/мережа не використовуються. `publication` extra додає ReportLab і його Pillow/charset-normalizer; `dev` — pypdf/pdfplumber для extract/geometry acceptance. Poppler лише явний dev renderer через scripts/check_pdf.py, не прихована залежність server. PyMuPDF/MuPDF застосовано тільки як зовнішній локальний reader acceptance, не включено у runtime чи package.

Обмеження: один погоджений книжковий профіль, без A4/керування гарнітурою/автоматичних українських словникових переносів, без PDF/A або tagged-PDF гарантії. Перевірка на синтетичному тексті не підтверджує літературної якості або всі можливі reader/UI реалізації. Нова міграція БД не потрібна; старі експорти не змінюються.


