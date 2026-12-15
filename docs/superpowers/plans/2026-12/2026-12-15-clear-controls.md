# План: зрозумілі кнопки комплектів і підпис матеріалу

Спека: `docs/superpowers/specs/2026-12/2026-12-15-clear-controls-design.md` (затверджено 2026-12-15).
Один PR, дві задачі. Виконання: inline (`superpowers:executing-plans`): обидві задачі малі за змістом, рішення вже в спеці.
Гейт після кожної задачі: `python scripts/check_docs.py && python -m pytest -q`.

## Задача 1 — кнопки й підказка комплектів

- `templates/settings.html`: «Переглянути» без `secondary`, «Застосувати» з `secondary`; після `.actions` — `<p id="role-profile-hint" class="muted" hidden><span data-i18n="role_profiles.preview_first">…</span></p>`.
- `i18n.json`: `role_profiles.preview_first` — uk «Спершу перегляньте комплект.», en «Preview the preset first.».
- `static/role-profiles.js`, `controls()` (після гілки `settingsBusy()`): перемкнути `secondary`, `hint.hidden`, `aria-describedby`.
- `tests/web/js/role_profiles.mjs`: `classList` і атрибути в макеті `Element`; точні значення в станах «нічого не вибрано», «вибрано без перегляду», «після перегляду», «після ручної правки».
- SPEC: ROLE-PROFILES, технічний абзац UI й S05.

## Задача 2 — підпис матеріалу

- Новий `static/material-label.js` з `setMaterialLabel(render)` (`uiText` + `uiAttr` `title`).
- `editor.js`, `versions.js`, `copyedits-workspace.js` викликають його замість `uiText` для `#current-kind`.
- `templates/story.html`: `title` на `#current-kind` через `data-i18n-attrs` з ключем `m_9ecb77f7d846`.
- `app.css`: `.workspace-sticky .material-label` — `min-width: 3em`.
- Тести: `tests/web/js/material_label.mjs` і обгортка pytest; тест єдиного писця `#current-kind`; CSS-тест у `test_workspace_toolbar_css.py`.
- SPEC: R20-WORKSPACE.

## Кінець

Живе приймання обох екранів на 700 px; рев'ю `cross-review`; PR у `main`.
