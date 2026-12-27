# «Редагувати» приймає переписування й запускає Стиліста — план

**Мета:** основна дія чернетки приймає показане переписування й одразу запускає Стиліста на прийнятій версії.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-27-edit-accepts-rewrite-design.md`

**Виконання:** у цій сесії, один PR.

## Задача 1: логіка сторінки

**Файли:** `static/change-review.js`, `static/assisted-writing.js`, `static/workspace-state.js`, `static/workspace-route.js`, `static/i18n.json`; тести `tests/web/js/workspace_route.mjs`, `tests/web/js/copyedit_review.mjs`.

**Інтерфейси:**
- `onAvailability({…, open})`; `accept(): Promise<id | null>`.
- `state.rewriteReview = {sceneId, open, ready, reason}`; `rewriteToAccept(state)` → цей об'єкт або `null`.
- `performPrimary({…, acceptRewrite, bufferVersion})`; команда робочої області `accept-rewrite`.

- [ ] Тести, що падають: назва й `accepts`; порядок «прийняти → запустити» з ID рішення; відмова, скасування, інша сцена, інша голова, інший буфер не запускають; `open` і результат `accept()`.
- [ ] Код за контрактом спеки.
- [ ] «Переписати за коментарями»: поточний запуск зі `state.workspaceRun`, причина під кнопкою.

## Задача 2: браузерні тести, специфікація, довідка

- [ ] Playwright `rewrite-review.spec.mjs`: чотири шляхи зі спеки, desktop і mobile.
- [ ] R20-WORKSPACE (абзац і S13), R23-REVIEW, трасування, `manual.md`, довідка uk/en; `check_site.py --rehash writing-tools`; `check_docs.py`.
- [ ] Повний гейт, cross-review, PR.
