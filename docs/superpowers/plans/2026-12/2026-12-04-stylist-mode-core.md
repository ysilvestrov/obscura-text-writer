# План: режим Стиліста сцени — ядро

Специфікація: `docs/superpowers/specs/2026-12/2026-12-04-stylist-mode-design.md` (затверджено 2026-12-04). Issue #379, R-55.
Виконання: inline (`superpowers:executing-plans`), TDD, один PR разом з обв’язкою.

## Завдання 1. Поле сцени й перехід після Ghost Mode

- `domain.py`: `Scene.stylist_mode: Literal['style','errors'] = Field(default='style', exclude_if=lambda v: v == 'style')`.
- `storage/stylist_mode.py`: `stylist_mode_after(scene, new_head, restored_from=None)`, `effective_stylist_mode(scene)`.
- Виклик поруч з кожним `outline_mode_after`: `repository.set_head` (новий kwarg `restored_from_version_id`), `repository` (stage), `acceptance`, `comment_store`, `rewrite_store`; `dependencies.save_manual_draft` передає `restored_from_version_id` у `set_head`.
- Тести: таблиця переходів; Ghost-збереження вмикає; повернення Ghost-версії через `set_head` і через `save_manual_draft(restored_from_version_id=…)` вмикає; ручне збереження, чат, етап не змінюють; сторож шляхів; payload без поля для `'style'`.

## Завдання 2. Запит перемикання

- `storage/authoring.py::update_scene_stylist_mode(repo, scene_id, mode, expected_revision)` за зразком `update_scene_rating`; метод `Repository.update_scene_stylist_mode`.
- `PUT /api/scenes/{id}/stylist-mode` (`{stylist_mode, expected_revision}`): 409 / 422 / без змін без ревізії / нова ревізія без інвалідації.
- Тести API.

## Завдання 3. «Тільки помилки» за чинним режимом

- `outline_edit.py::editor_settings_for` — умова `effective_stylist_mode(scene) == 'errors'`; `STYLIST_ERRORS_ONLY_WARNING`; функція `errors_only_warning(scene)` для `make_context`.
- `writing_context.scene_text`: `stylist_mode` (чинний).
- Тести: build_context(edit) для сцени без конспекту з `errors` → `diff`, без власного промпту, попередження; цикл редактури; `get_stage_task` `result_format='diff'`; завдання чату застаріває після перемикання (роль `prose`); сцена `style` без змін.

## Після ядра

Наскрізний огляд ядра, потім окремий план обв’язки: інтерфейс, i18n, SPEC.MD + traceability, сайт uk/en, беклог і журнал.
