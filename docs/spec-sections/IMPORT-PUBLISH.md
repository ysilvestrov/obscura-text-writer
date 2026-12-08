### Requirement: IMPORT-PUBLISH — Атомарне збереження імпорту

Схема SQLite5 SHALL містити active_sources(story_id,kind,version_id), окрему від журналу source_files. Міграція4→5 зберігає попередній останній rowid для кожного типу й визначає nullable авторський номер legacy сцени з явного заголовка beats/title без припущення за position. Repository/ContextView читають один selector; list_source_files показує справжні імпорти з created_at їхніх версій. publish_import SHALL атомарно перевіряти story revision, власність/complete/хеш refs і публікувати журнал, selectors, картки, сцени та heads. CAS і збій відкочують SQL-зміни всього файла; підготовлені неопубліковані версії можуть залишатися. Незмінний selector не інвалідує матеріали від самого додавання запису журналу. Похідні активні джерела виключаються з інвалідації їхньої власної історичної основи. Fsck підтримує схеми2–5 і перевіряє нові selectors; backup/restore зберігає таблицю без зміни bytes.

#### Scenario: IMPORT-PUBLISH-S01 — Selector та відкат
- GIVEN активне джерело й підготовлений імпорт
- WHEN ревізія застаріла або публікація сцени завершується помилкою
- THEN журнал, selector і сцени не публікуються частково.


