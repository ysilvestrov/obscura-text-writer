# План: локації у файлі плану й персонажів

Спека: [2026-12-23-plan-export-locations-design.md](../../specs/2026-12/2026-12-23-plan-export-locations-design.md). Один PR, усі завдання — в одній сесії (`superpowers:executing-plans`).

**Мета.** `plan_markdown` додає після «Персонажів» розділ «Локації» за правилами §2 спеки.

**Чого легко не помітити.** Розбіжність об'єднаних місць; повтори з різним написанням; відомість від сцени в кошику; понад 2000 знаків в одному місці; вкладене місце, створене пізніше.

1. **Розділ «Локації».** `tests/authoring/test_plan_export.py`: тести зі списку спеки, спершу червоні; чинний тест кінця файлу — під новий розділ. `src/storygen/application/plan_export.py`: `_places(cards) -> list[StoryLocation]` (порядок `locationRows`, без об'єднаних), `_place_entries(cards, card_id, positions) -> list[LocationEntry]`, спільна `_entry_line(text, entry, numbers, words)` для персонажів і локацій; підписи `locations`, `no_locations` у `LABELS`.
2. **Підписи.** `static/i18n.json`: `export.plan_option`, `export.plan_download`, `export.plan_ready`, uk і en — тексти зі спеки.
3. **Специфікація й сайт.** `EXPORT-001.md` (опис, S06, новий S09), `traceability/EXPORT-001.json`, `docs/site/{uk,en}/publication.md` з `check_site.py --rehash publication`. Потім гейт, cross-review, PR.
