<a id="import-counts"></a>
### Requirement: IMPORT-COUNTS — Доказові кількості журналу імпорту

Новий source_files JSON payload SHALL мати created_scene_count/created_character_count, обчислені всередині тієї самої BEGIN IMMEDIATE: len фактично created scene IDs та різниця ID опублікованих/попередніх character cards. Передані caller metadata counters не є авторитетом і перезаписуються. Дублі не додаються до created; duplicate-only імпорт має точний0. INSERT source row/counts, selectors/cards/scenes атомарні. Історичні payload без fields лишаються незмінними й unknown; SQL schema5/backup/restore сумісні, migration/backfill не потрібні. GET source_files повертає збережені значення, не обчислює їх за теперішніми heads.

Journal UI SHALL показувати created scenes/cards кожного файла обома мовами після reload. Лише nonnegative integer пара вважається відомою; missing/invalid показує unknown, не0. Source names/date/active marker й поточний scene/material збережені. Це окрема стійка історія від разового files/partial результату біля форми.

#### Scenario: IMPORT-COUNTS-S01 — Нові, дубльовані й нульові матеріали
GIVEN послідовні імпорти нових/дубльованих сцен і персонажів
WHEN source_files читається після reopen або reload
THEN SHALL показувати counts саме цього імпорту, включно0, не кількість заголовків чи поточний total; crafted counters не змінюють авторитет.

#### Scenario: IMPORT-COUNTS-S02 — Відкат і старі записи
GIVEN runtime/CAS failure або legacy payload без counts
WHEN імпорт відкочується або журнал читається
THEN failure SHALL не лишати source/counts/сцен, legacy counts лишаються unknown без переписування історії.


