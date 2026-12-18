# План: незбережені параметри сцени переживають оновлення твору

Спек: [2026-12-18-scene-settings-keep-fields-design](../../specs/2026-12/2026-12-18-scene-settings-keep-fields-design.md).
Один PR, чотири задачі, виконання inline (`superpowers:executing-plans`): задачі малі й спільно правлять `scene-settings.js`.

1. **Чисте правило.** `static/scene-form-pending.js` (`createPending`, `forScene`, `record`, `restorable`,
   `changedFields`, `settle`) і node-тест `tests/web/js/scene_form_pending.mjs` під pytest
   (`tests/web/test_scene_form_pending_ui.py`, marker `UI-002`).
2. **Підключення.** `scene-settings.js`: запис одиниць на `input`/`change`, відновлення після малювання з блокуванням
   планом і перевіркою варіантів, часткове тіло PATCH і «Без змін», `settle` після успіху, перемальовування на
   `editor-state-changed` з новою ревізією; рейтинг — одна одиниця; пізня відповідь `app-info` — через той самий запис.
3. **Playwright.** П'ять сценаріїв у `tests/web/browser/scene-settings.spec.mjs`; прогін разом із rating, flashback,
   narrator, build-edition на desktop і mobile; перевірка, що нові сценарії падають на старому коді.
4. **Спек і матриця.** UI-002 (речення, S03, техніка), BUILD-EDITION-001 «Пізня відповідь», `UI-002.json`,
   `manual.md#scene-settings-keep`; гейт `scripts/verify.py`.
