<a id="r22-editor"></a>
### Requirement: R22-EDITOR — Візуальне форматування й сумісність версій

VersionRef SHALL містити additive content_format=plain|markdown незалежно від storage format=text|json. Відсутнє поле в старому payload означає plain; міграції SQL та перезапису історичних blobs немає. Markdown дозволено лише для kind draft/edited/manual з format=text. Storage/save_version і DomainModel перевіряють межу. AuthorTextChange додає optional content_format тільки draft/prose endpoints, не brief/memory. Клієнт без поля успадковує формат поточного відповідного head; новий матеріал без поля — plain. No-op SHALL порівнювати source і заданий формат; зміна лише інтерпретації є новою версією з чинним CAS/інвалідацією.

createTextEditor SHALL бути singleton WeakMap adapter на host і надавати read/write/snapshot/markSaved/selection/onInput/onTransaction/readOnly/isReadOnly/visible/focus. Матеріали draft/prose (також відповідна history) використовують ProseMirror; plan/brief/memory/blueprint — текстове поле. При write передаються material/content_format/version_id; попередній редактор не знищується до валідації нового source. Вхідні snapshot, статистика, кошик, raw memory та generation controls SHALL користуватися adapter, а не прямими value/readOnly/hidden rich host. Дані з DOM не зберігаються як HTML.

Панель SHALL мати тільки жирний/курсив, undo/redo й UA/EN aria-підписи. Зміна виділеного тексту й keyboard shortcuts проходять ProseMirror transactions; історія read-only, включно з keymap/paste. Paste імпортує text/plain, без HTML/віддалених ресурсів. Disabled відображає readonly, недоступну історію або непідтримане форматування. Locale switch SHALL не перебудовувати авторський DOM, текст, selection або undo stack. Snapshot Save записує source/content_format; markSaved оновлює baseline без очищення history. Refresh не переписує dirty buffer; це зберігає чинні epoch/revision guards.

Компактна статистика SHALL рахувати видимі символи/слова й окремо показувати розмір Markdown source. Короткий інтерфейс форматування не змінює шість workflow кроків, сцени, праву контекстну панель або моделі. Модельні результати та Markdown preservation визначає R22-MARKUP. Коментарів/rewrite цей пакет ще не додає.

Візуальна текстова область SHALL мати обмежену висоту54vh/54dvh й власну вертикальну прокрутку для довгих текстів, включно з readonly history. Toolbar SHALL лишатися поза текстовою scroll area: прокрутка всередині документа не зміщує панель форматування/коментарів і не розтягує editor surface на весь текст. Усунено відхилення min-height-only, яке спричиняло необмежене зростання.

#### Scenario: R22-EDITOR-S01 — Формат версії й старі клієнти
GIVEN legacy plain або поточна Markdown-чернетка/проза
WHEN клієнт відкриває матеріал, зберігає його без змін або явно змінює content_format
THEN legacy лишається literal plain; однаковий source/формат використовує чинний ID; явна зміна формату створює версію, а клієнт без поля зберігає інтерпретацію head.

#### Scenario: R22-EDITOR-S02 — Панель, історія й захищене введення
GIVEN синтетичний твір з plain/Markdown текстом
WHEN автор форматує, undo/redo, зберігає, перемикає UA/EN/матеріали, вставляє HTML-подібний текст або відкриває історію
THEN збережений Markdown відтворює видимий результат, no-op не створює версію, Save зберігає undo, перемикання мови зберігає selection, вставлення безпечне, історія readonly й adapter не дублюється.


