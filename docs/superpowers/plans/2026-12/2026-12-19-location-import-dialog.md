# План: діалог залежних сцен після імпорту `locations.md`

Спека: `docs/superpowers/specs/2026-12/2026-12-19-location-import-dialog-design.md` (затверджено 2026-12-19, MCP з `mark_unchecked`).

Один PR, чотири задачі. Виконання — inline (`executing-plans`): зміна мала, механізм (`_shown_by_scene`, `offerInvalidation`, `links/invalidate`) уже є, нового ядра немає.

1. **Сервер** (спека §2). `import_models.py`: `ChangedLocation{id, path}`, поля `dependent_scene_ids`, `changed_locations` у `ImportPublicationResult` і `ImportFileResult`. `import_store.py::publish_import`: `_shown_by_scene` до й після `import_entries`; змінені картки — ключі `merge.entries` у порядку файлу, шляхи з карток після запису; у `metadata` не пишуться. `authoring/imports.py`: перенос у результат файлу, скидання в гілці збою. Тести `tests/web/test_location_import_dependents.py`.
2. **Форма** (§3). `editor.js`: після `renderImportResults` у гілці успіху — об'єднання, `offerInvalidation`, потім наявний `refresh()`; `reason.ids` ≤ 1000; до 5 шляхів і `link.locations_more` (uk/en у `i18n.json`). Playwright: `card-invalidation.spec.mjs` (діалог, «Так», повтор без діалогу), `additive-imports.spec.mjs` (без діалогу).
3. **MCP** (§4). `bridge.py::import_plan_and_characters(mark_unchecked)`, `dependent_scenes`, `titles_unavailable`, `marked`, повідомлення; інструкції сервера. Тести в `tests/mcp/`.
4. **Документи** (§5). `LOCATION-ENTRIES.md` (рядок 16, S03, трасування), `VALID-CARDS.md`, `MCP-BRIDGE.md`, сайт uk/en `memory.md`, `imports.md`, посилання зі спеки 18.12 §6, `PLAN.md`.
