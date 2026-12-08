### Requirement: R20-EDITOR-SOURCE — Зафіксоване джерело окремої редактури

RunRequest SHALL приймати optional editor_source_head=draft|prose і editor_source_version_id лише разом і лише для mode=edit_loop. Вибір із чернетки SHALL редагувати саме її, явна повторна редактура прози — саме прозу. Server перевіряє head/version, scene/story ownership, вид матеріалу, complete/freshness/nonempty до запуску; initialize повторює перевірку після черги. Нова голова не підміняє зафіксоване джерело. Подальші проходи використовують чинні робочі копії циклу, target CAS і контроль бази. Legacy відсутність пари зберігає prose-or-draft, пакетний workflow — draft.

#### Scenario: R20-EDITOR-SOURCE-S01 — Обидва матеріали існують
- GIVEN сцена має чернетку та прозу
- WHEN standalone редактуру запускають із явними head/version
- THEN контекст використовує саме цей текст, а зміна голови після enqueue відхиляється до inference
- AND чужий/невідповідний/неповний матеріал не приймається.

#### Scenario: R20-EDITOR-SOURCE-S02 — Узгоджений preview
- GIVEN для редактури обрано конкретну чернетку або прозу
- WHEN запитано readiness або статистику контексту
- THEN optional editor_source_head/editor_source_version_id визначають той самий source, що й у запуску
- AND preview не створює версій або модельних викликів.

GET /api/stories/{id}/readiness і GET /api/scenes/{id}/statistics?stage=edit приймають цю пару optional query параметрів. editor_loop readiness повертає editor_source_version_id, статистика — context.editor_source_version_id. Без параметрів чинна API-сумісність збережена. SQL-міграції та автоматичної зміни старих runs немає.

