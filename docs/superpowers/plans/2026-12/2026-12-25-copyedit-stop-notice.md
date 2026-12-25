# План: напис після зупинки циклу Стиліста

Специфікація: [2026-12-25-copyedit-stop-notice-design.md](../../specs/2026-12/2026-12-25-copyedit-stop-notice-design.md). Один PR, усе в цій сесії без окремих агентів.

1. Сервер: `editor_loop.review_line`, `run_models.EDITS_OFFERED` у `loop_status`; тести `test_editor_stop_line.py`.
2. Сторінка: `editorStopped`, спливне повідомлення без назви стану, переклад обома мовами; тести `run_summary.mjs` і `editor-stop-notice.spec.mjs`.
3. EDIT-LOOP-STOP-S06 у специфікації продукту й матриці; гейт, рев'ю, PR.
