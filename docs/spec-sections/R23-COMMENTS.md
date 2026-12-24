<a id="r23-comments"></a>
### Requirement: R23-COMMENTS — Збережені коментарі автора

Коментарі SHALL бути окремими append-only CommentSet ревізіями чернетки. Набір містить id/story_id/scene_id/material_kind=draft/revision, source_version_id/SHA/content_format, general, comments та created_at. Comment має id/instruction/anchor; Anchor містить half-open Unicode codepoint start/end, exact source_quote, display_quote, valid|needs_review, reason та optional origin. Браузерні UTF-16/DOM offsets не є серверним доказом. Сервер SHALL перевіряти valid source slice і видимий діапазон у цілому документі, включно з escape/entity/CRLF та форматними маркерами, без пошуку схожого входження. Виділення opaque та половини escape/entity/CRLF відхиляються; суміжні чинні ranges дозволені, перетин/вкладення — ні.

Погоджені межі SHALL бути явними:100 фрагментних коментарів,8000 символів інструкції,12000 general,50000 сумарних instruction/general символів; duplicate IDs та порожні інструкції відхиляються. Pending anchors не оголошуються чинними через збіг цитати у новому тексті. Для needs_review origin SHALL зберігати старий version ID/hash/format або immutable raw source proof blob, якщо початковий коментар створено на ще не збереженому тексті. Blob path stories/{story}/c/{key}.txt має короткий детермінований32-hex ключ SHA-256(scene ID + full source SHA) для Windows; читання перевіряє namespace й повний SHA, колізія дає помилку, не overwrite. Input origin_source містить raw text/format лише при явному Save, не зберігається в SQL JSON; там лише origin reference. Proof межі160000 символів на source/1млн унікального source text на Save. Історичні origin quotes перевіряються проти їхнього власного джерела, не нового head.

Збереження чернетки автором SHALL записувати, чому він прибрав коментар: `closed_comments` запиту (id → `invalid` | `fixed`, до 100) стає `CommentSet.closed` лише для коментарів попередньої ревізії, яких у новій немає; решта id оминається. Текст закритого коментаря лишається в попередній ревізії, а в наступні `closed` не переноситься й порожнім не пишеться. Невідома причина або причини без набору коментарів → 422; із запиту моста причини не записуються.

Міграція004 створює authoring_comment_sets з FK story/scene/source version і unique(scene,material_kind,revision); SQL triggers забороняють UPDATE/DELETE історії. Поточний набір — найбільша revision, накладена на чинну чернетку (нижче). Приватний SQL належить storage/comment_store.py; Repository надає get_comment_set/get_comment_state/save_draft_with_comments. GET /api/scenes/{id}/comments?material=draft повертає узгоджений read snapshot source/notes/revision/fingerprint; інші material у MVP не підтримуються. Коментарі показуються панеллю R23-ANNOTATION-UI; збереження не викликає модель.

Коментарі SHALL бути чинними лише для тексту чернетки, до якого їх записано. Коли головою `draft` стає версія з іншим текстом або форматом без власного набору (чернетка моделі, з чату, з Ghost Mode, прийнята альтернатива, старий текстовий Save), поточний набір читається без коментарів, загальної вказівки й причин закриття; `id`, `revision`, `created_at` і `dismissed` лишаються. Інша версія з тими самими SHA й форматом (повернення старої версії, «Це вже мій текст») має набір повністю. Правило діє під час читання в одному місці (`storage/comment_store.py`) і нічого не записує; приховані коментарі не переносяться збереженням, переписуванням чи Літературним редактором і не стають відхиленими. Читання набору за `id`, fsck і резервна копія бачать записане.

Read-only fsck SHALL підтримувати схеми2/3/4 без міграції; для4 перевіряти SQL/payload ownership, revision history, source SHA/format, ranges/quotes/limits, origin refs/blobs та їхні хеші. Cold backup/restore SHALL включати history/proof blobs через чинний verified inventory. Orphan blob після rollback лишається діагностованим R-02 orphan, не чинним коментарем. Production міграція004 — лише після безпечного restart й перевіреного cold backup.

Зауваги Літературного редактора ([LITERARY-EDITOR](LITERARY-EDITOR.md#literary-editor)) — звичайні Comment із `marks`, а відхилені автором — `CommentSet.dismissed`; обидва поля не записуються, поки порожні, і не приймаються від клієнта. Кожен записувач CommentSet переносить `dismissed` далі, доки цитата є в тексті.

#### Scenario: R23-COMMENTS-S01 — Точні прив’язки та межі
GIVEN коментарі до Unicode/plain/Markdown джерела
WHEN сервер перевіряє exact цитати, видимі lexical межі, сусідні/пересічні ranges або чужий origin
THEN чинні власні прив’язки приймаються; перетин, половина entity, помилкова цитата чи чужий source відхиляються без публікації.

#### Scenario: R23-COMMENTS-S02 — Незбережене джерело й холодне відновлення
GIVEN needs_review до фрагмента, початковий текст якого ще не був окремою версією
WHEN виконано явний Save, reopen, fsck, cold backup та restore
THEN старий raw source/quote зберігаються у перевіреному origin blob, новий head не видається за його джерело; пошкодження blob виявляється.

#### Scenario: R23-COMMENTS-S03 — Послідовна міграція й незмінна історія
GIVEN справжній каталог схеми3 або4 з history
WHEN Repository застосовує004 або спробувано UPDATE/DELETE comment-set row
THEN старі payload не переписуються, база переходить у4, а history mutation відхиляється; read-only перевірка не мігрує каталог.

#### Scenario: R23-COMMENTS-S04 — Причина закриття
GIVEN збережений коментар чернетки
WHEN автор прибирає його як хибний або виправлений і зберігає чернетку
THEN нова ревізія називає цей коментар і причину один раз, конфлікт не пише нічого, а чужа причина, 101 запис або запит моста причини не додають.

#### Scenario: R23-COMMENTS-S05 — Коментарі й новий текст чернетки
GIVEN чернетка з коментарями, загальною вказівкою й позначеною заувагою
WHEN головою стає чернетка з іншим текстом, далі автор повертає попередній текст або зберігає зміну в новому
THEN на новому тексті коментарів і вказівки немає, на поверненому вони чинні, а після збереженої зміни старі лишаються тільки в історії й не стають відхиленими.
