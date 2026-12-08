<a id="maint-002"></a>
### Requirement: MAINT-002 — Перевірений холодний backup

Backup SHALL відхиляти зайнятий каталог і наявний/вкладений destination; complete SHALL означати успішну перевірку копії та manifest її файлів.

<a id="maint-002-s01"></a>
#### Scenario: MAINT-002-S01 — Зайнятий каталог
- GIVEN worker утримує lock джерела
- WHEN запитується backup
- THEN операція відхиляється до створення destination
- AND worker не зупиняється.

