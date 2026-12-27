# Участь ШІ після ручної правки чернетки моделі — план

**Мета:** авторська чернетка порівнюється з ранішими текстами ШІ сцени, як ручна проза (#776).

**Спека:** `docs/superpowers/specs/2026-12/2026-12-27-ai-share-author-draft-design.md`

**Виконання:** у цій сесії, один PR, одна задача.

## Задача 1: правило, тести, специфікація

**Файли:** `src/storygen/publication/ai_hint.py` (`_Scene._mark`), `tests/publication/test_ai_hint.py`, `docs/spec-sections/R16-META.md`, `docs/verification/traceability/R16-META.json`, `docs/site/uk/publication.md`, `docs/site/en/publication.md`.

- [ ] Тести, що падають: шість рядків проби 1; точна копія з двох слів; чернетка після `edited` і після Ghost Mode; Ghost Mode над правленою чернеткою моделі; конспект автора — 0; `test_model_draft_named_by_its_newest_source_inherits_from_it` із чернеткою, якої модель не писала; авторська чернетка в тесті швидкості.
- [ ] `_mark`: конспект → усі слова автора; решта (`manual` і авторська чернетка) → `best` з ранішими `_model_drafts`, `edited` і Ghost Mode.
- [ ] R16-META-S05 (правило 2), трасування, довідка uk/en; `check_site.py --rehash publication`; `check_docs.py`.
- [ ] Повний гейт, cross-review, PR із `Closes #776`.
