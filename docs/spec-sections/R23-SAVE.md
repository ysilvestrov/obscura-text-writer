<a id="r23-save"></a>
### Requirement: R23-SAVE — Атомарний текст і нотатки

DraftChange(AuthorTextChange) SHALL додавати optional comment_set/expected_comments_revision/expected_source_version_id тільки до POST draft. За наявності comment_set обидва CAS поля явні (source може бути null лише без head). Plain/Markdown формат зберігається за R22-EDITOR. Save SHALL перевіряти scene revision, current draft ID та notes revision перед одним SQL publication; immutable text/proof blob writes передують транзакції. Version catalog/head/scene/story revisions, інвалідація та новий CommentSet SHALL комітитися разом або відкотитися разом. Авторські коментарі не є джерелом сюжетної пам’яті або автоматичним дозволом на модельний виклик.

Notes-only Save SHALL не змінювати text version ID, scene/story revision чи freshness похідних матеріалів. Повний no-op source+format+notes SHALL повертати ті самі IDs/revisions; перший порожній набір може лишатися null/revision0. Новий текст створює draft/head із чинним manual projection policy та інвалідує реальних dependents як звичайний manual Save. Конфлікт другої вкладки не переписує її notes/head; відповідь409 зберігає дані поточної спроби в клієнті. Старі clients без comment_set зберігають попередній текстовий контракт; після заміни тексту GET comments повертає набір без коментарів до попереднього (R23-COMMENTS).

Запис перевірки Літературним редактором ([LITERARY-EDITOR](LITERARY-EDITOR.md#literary-editor)) іде тим самим шляхом і з тими самими CAS; якщо робочий текст — проза, він публікує чернетку з тими самими байтами та `literary_copy_of`. Відхилені зауваги додає лише Save автора, не запит моста, прийняття переписування чи імпорт.

#### Scenario: R23-SAVE-S01 — No-op і notes-only зміна
GIVEN збережена чернетка, її comment set та залежний матеріал
WHEN збережено однакові текст/коментарі або змінено тільки general/instruction
THEN text ID/head/scene/story revisions і freshness не змінюються; повний no-op повторно використовує note ID, а notes-only створює лише наступну ревізію notes.

#### Scenario: R23-SAVE-S02 — Відкат і конкурентна публікація
GIVEN text+notes Save з очікуваними source/scene/notes revisions
WHEN вставка notes падає або інша вкладка змінює notes між blob write та SQL publication
THEN жоден новий text head/notes revision не публікується частково; стороння правка зберігається, orphan blob не стає current.


