# Сталий рядок під причину над редактором — план

**Мета:** редактор не зсувається, коли зникає однорядкова причина над ним.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-21-workspace-hint-line-design.md`

**Виконання:** одна мала задача (повний зміст у спеці, §2–§4), робиться в сесії без субагента.

### Задача 1: смуга приміток тримає один рядок

**Файли:** `src/storygen/web/static/app.css`; `docs/spec-sections/R20-WORKSPACE.md`, `docs/spec-sections/WORKSPACE-TRANSITION.md`; тест `tests/web/browser/workspace-transition.spec.mjs`.

- [x] Тест «the primary button keeps its place…»: `y` `#workspace-material` однаковий при завантаженні, під «Checking prerequisites…» і після ввімкнення дії (чернетка й проза).
- [x] Новий тест «the empty notes line stands above the editor, but not in full screen»: висота `.workspace-pinned-notes` без приміток 28,8 px → 0 на весь екран → 28,8 px після виходу.
- [x] Обидва падають на коді без зміни (desktop і mobile).
- [x] Стилі за §2 спеки; тести проходять.
- [x] Розділи специфікації за §3; `python scripts/check_docs.py`.
- [x] Гейт, повний браузерний набір, коміт.
