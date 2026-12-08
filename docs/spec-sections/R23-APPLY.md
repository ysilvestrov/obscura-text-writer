<a id="r23-apply"></a>
### Requirement: R23-APPLY — Атомарне рішення автора

Спільні proposal/current-state guards належать доменному rewriting.py; storage не імпортує generation. storage/rewrite_store.py SHALL повторно перевірити attempt/proposal/source TargetCAS head ID+revision, scene revision, exact latest notes revision/fingerprint і всі external dependencies у BEGIN IMMEDIATE. Blob write перед транзакцією може лишити лише R-02 orphan. Catalog/edges/new draft head, інвалідація dependents, новий порожній CommentSet та append decision SHALL публікуватися однією транзакцією. Новий draft зберігає content_format і author_rewrite frozen snapshot, одразу current; head prose не змінюється. Часткове/повне прийняття очищає робочі notes; історичний набір і snapshot attempt залишаються. Порожній вибір записує reject-all decision без нової текстової версії та без очищення notes. Розглянута пропозиція не застосовується повторно.

#### Scenario: R23-APPLY-S01 — Публікація без самозастарівання
GIVEN complete proposal з незмінними source/notes/dependencies
WHEN автор приймає subset або всі changes
THEN новий head має kind draft, є current одразу, стара prose лишається head, поточні notes очищені, їхня історія збережена.

#### Scenario: R23-APPLY-S02 — Конфлікт і відкат
GIVEN proposal й конкурентна зміна notes/head або збій insert
WHEN виконується apply
THEN чужий ввід не стирається, text/catalog/decision/notes не публікуються частково; однаковий текст у новому source ID не обходить CAS.

#### Scenario: R23-APPLY-S03 — Відхилення всього
GIVEN proposal без прийнятих indices
WHEN автор завершує перегляд
THEN рішення збережене без дубліката draft й без втрати notes; повторне прийняття цієї пропозиції заблоковане.


