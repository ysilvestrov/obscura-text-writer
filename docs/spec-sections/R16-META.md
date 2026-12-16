<a id="publication-meta"></a>
### Requirement: R16-META — Картка публікації та публічні підписи

Система SHALL зберігати окрему картку твору з publication title override, language (незбережена картка починається з мови твору, STORY-LANGUAGE; збережена зберігає вибір автора), author_ids, genres, annotation, keywords, cover_id, cycle_title/number, publication_date, publisher, ISBN, rights, translator_ids, source_language і ai_involvement (заява автора про участь ШІ: `manual`, `assisted`, `generated` або `unknown`; `None` — не вибрано, ключ у збереженій картці не пишеться, поки значення `None`; змінює лише автор, підказка ніколи не записується в картку). Порожні картки допустимі; список/ліміти та інструкція — [картка публікації](https://obscurawriter.com/publication.html). Немає автоматичного запозичення особистих даних, публічний підпис — один незалежний display_name, без прихованої прив’язки псевдоніма до особи. `GET /api/publication/genres?language=uk|en` (типово `uk`, інша мова → 422) віддає той самий каталог жанрів FB2 (`code`, `label`), що й сторінка; ним користується MCP-BRIDGE. Відкрита сторінка публікації SHALL помічати зміни ззовні (чат, інше вікно), коли автор повертається до неї: на `visibilitychange` і `focus`, не частіше ніж раз на 2 с і без паралельних перевірок, вона читає картку й довідник підписів, а рішення ухвалює `static/publication-sync.js::externalPublicationChange`. Інша ревізія картки при чистій формі, без збереження й без редагованого рядка довідника перезавантажує сторінку; інакше форма лишається, а сторінка показує «Картку публікації змінено ззовні — збережіть свої правки окремо або оновіть сторінку». Зміна довідника (новий, перейменований чи архівований підпис; порядок не враховується) без зміни картки оновлює лише довідник разом із ревізіями вибраних підписів (`withLibraryRevisions`: інакше збереження картки надіслало б стару ревізію перейменованого підпису й отримало 409), якщо рядок довідника не редагується. Помилка мережі під час перевірки тиха (MCP-BRIDGE-S31).

#### Scenario: R16-META-S01 — Міграція й defaults

- GIVEN каталог зі схемою 2 і наявним твором
- WHEN Repository застосовує транзакційну міграцію 003
- THEN міграція4→5 додає active_sources і backfill author_scene_number; поточна схема5 після послідовних міграцій; старі Story/Scene/Version payload незмінні, картка без backfill читає default revision=0 й ефективну назву твору; старі MD/TXT не змінюються.

#### Scenario: R16-META-S02 — CAS та архівація підпису

- GIVEN картка з вибраним публічним підписом і формою з відомими ревізіями
- WHEN підпис змінено/архівовано або картку зберегла інша вкладка
- THEN наступний перегляд бачить актуальний підпис, refs зберігаються, нове додавання архівного підпису заборонене, застарілий CAS дає 409 без часткових записів; прозові heads/freshness незмінні.

#### Scenario: R16-META-S03 — Правки під час асинхронного збереження

- GIVEN незбережена форма
- WHEN відповідь Save приходить після нових правок або сервер повертає конфлікт
- THEN нові значення залишаються dirty, помилка пояснюється, форма не очищується; Reload відкидає їх лише після явного підтвердження.

#### Scenario: R16-META-S04 — Участь ШІ: заява автора і сумісність

- GIVEN стара картка без ключа ai_involvement
- WHEN автор зберігає статус участі ШІ
- THEN значення читається, `None` не пишеться в payload, проза й story.revision не зачеплені.

#### Scenario: R16-META-S05 — Підказка участі ШІ

- GIVEN твір, активні сцени якого мають голови прози з різним походженням
- WHEN автор читає картку (`GET /api/stories/{id}/publication`)
- THEN відповідь містить `ai_involvement_hint` (`value`, `reason`: `no_prose`, `imported_or_unknown`, `all_manual`, `all_generated` або `mixed`; `scenes`: скільки сцен отримало кожне значення), обчислений `publication/ai_hint.py` на читанні; підказка ніколи не записується в картку, `PUT` її не приймає, а збережене `ai_involvement` змінює лише автор
- AND сцена класифікується за головою прози `H` і всіма версіями-чернетками (`kind == 'draft'`) цієї сцени зі сховища, без `author_lineage`: сцену без `H` пропускаємо; чернетка моделі — та, що має `source_run_id` (етапи Obscura) або `external_origin` (текст чату через MCP, навіть з `model=None`), інша чернетка — авторська, а `ghost_rewrite` позначає авторське переписування Ghost Mode. (1) `H` чи будь-яка версія прози сцени (`manual`, `edited`) має `manuscript_import` → `unknown`. (2) `H.kind == 'edited'` (редактор Obscura — модель): джерело — чернетка сцени, названа в `H.input_refs` (етап редактури кладе туди чернетку, яку правив), інакше найновіша за `created_at` чернетка, створена строго раніше за `H` (за однакового `created_at` — пізніша в порядку збереження); джерело — чернетка моделі без `ghost_rewrite` → `generated`; авторська чернетка чи `ghost_rewrite` → `assisted`; чернетки не знайдено → `assisted`. (3) `H.kind == 'manual'`: є чернетка з `sha256 == H.sha256` → вирішує вона (з кількох — спершу чернетка моделі без `ghost_rewrite`, потім з `ghost_rewrite`, потім авторська; серед рівних — найновіша за `created_at`, а за однакового `created_at` — пізніша в порядку збереження): чернетка моделі без `ghost_rewrite` → `generated`, `ghost_rewrite` → `assisted`, авторська → `manual`; інакше сцена має хоч одну чернетку моделі чи версію прози `kind == 'edited'` (редактура Obscura) → `assisted`, немає → `manual`.
- AND підсумок за сценами (пропущені не враховуються): немає жодної сцени → `unknown` (причина `no_prose`); є `unknown` → `unknown` (`imported_or_unknown`); усі `manual` → `manual` (`all_manual`); усі `generated` → `generated` (`all_generated`); інакше `assisted` (`mixed`).
- AND підказка читає з одного знімка твору лише метадані версій активних сцен (голови прози, версії прози й чернетки), без плану й текстів; збій читання сцени (немає рядка голови, payload не розбирається, StorageCorruption) робить цю сцену `unknown`, а збій читання знімка твору — усю підказку `{'value': 'unknown', 'reason': 'imported_or_unknown', 'scenes': {}}`; читання картки через це не падає.

Техніка: data-only publication_models.py; Repository.publication делегує storage/publication_store. Записи довідника та картки мають окремі revision і BEGIN IMMEDIATE CAS; зміни не торкаються story.revision та інвалідації прози. Перевіряються всі вибрані signature revisions. Read defaults не створює SQL-запис; перше Save має expected_revision=0. story_id має чинний рядковий контракт Story, включно з legacy ID; лише нові власні signature/asset IDs вимагають UUID hex. Довідник live для наступних переглядів, а publication_snapshot в одному SQL read transaction фіксує Story, картку, підписи/ревізії, cover ref та ContextView активних Scene/prose refs у position/id порядку. Чужі ресурси заборонені. Розв’язана назва — card.title або story.title. Архівація підпису зворотна й не стирає використовувані записи.

HTTP: GET/POST /api/publication-signatures, PATCH /api/publication-signatures/{id}; GET/PUT /api/stories/{id}/publication; сторінка /stories/{id}/publication із посиланням у workbench. Body PUT: data, expected_revision, expected_signature_revisions. Перекладачі й автори використовують той самий довідник та зберігають окремий вибраний порядок. Підписи показуються як textContent, шаблони екрануються. Структурна перевірка мовного тега не підтверджує реєстрацію в IANA. Genre vocabulary повний, із українськими підписами: авторський upstream gribuser/fb2, commit 4d3740e319039911c30d291abb0c8b26ec99703b; чотири XSD та SHA-256 manifest у пакетних resources/fb2; локальний .gitattributes задає XSD -text для збереження upstream bytes при checkout у Windows. Copyright/license лишаються в FictionBook.xsd. Включення ресурсів ще не означає реалізації FB2 renderer/XSD acceptance.

