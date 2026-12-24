# План: коментарі чинні лише для свого тексту чернетки

> **Для агентів:** виконувати послідовно за superpowers:executing-plans.

**Мета:** на новому тексті чернетки немає коментарів до попереднього.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-24-comments-follow-draft-text-design.md`

**Підхід:** `storage/comment_store.py::_latest` віддає останню ревізію набору, накладену на голову `draft`; усі читачі вже йдуть через цю функцію.

## На що дивитися під час рев'ю

- Та сама ревізія й `id`: конфлікти, повтор збереження й запуск переписування не ламаються.
- Прихований коментар не стає відхиленим і не отримує причини закриття.
- Читання за `id` і `fsck` бачать записане.

### Задача 1. Правило

**Файли:** `storage/comment_store.py`. Тести: `tests/storage/test_comments.py`, `tests/generation/test_assisted_writing.py`, `tests/generation/test_literary_book.py`, `tests/web/test_comments_api.py`.

- [x] Тести §5 спеки, побачити падіння, реалізувати, зелене, коміт.

### Задача 2. Прибрати зайве

**Файли:** `storage/comment_store.py` (`source_matches_current`), `application/editor_import.py`, `static/author-comments.js`, `frontend/src/rich-engine.js` і збірка. Тести: `tests/publication/test_editor_import.py`, `tests/web/browser/comments.spec.mjs`.

- [x] Браузерний тест, прибирання, збірка, зелене, коміт.

### Задача 3. Документи

**Файли:** `docs/spec-sections/{R23-COMMENTS,LITERARY-EDITOR,CONSISTENCY-FIX}.md`, трасування, довідка uk/en.

- [x] Тексти §4 спеки, `scripts/check_docs.py`, коміт.
