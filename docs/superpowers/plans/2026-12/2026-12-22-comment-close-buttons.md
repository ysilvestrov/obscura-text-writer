# План: дві кнопки закриття коментаря

> **Для агентів:** виконувати послідовно за superpowers:executing-plans.

**Мета:** автор закриває коментар чернетки з причиною «хибне» або «виправлено», а виправлене не вважається відхиленим.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-22-comment-close-buttons-design.md`

**Підхід:** сторінка збирає причини до збереження й надсилає їх разом із чернеткою; сервер у тій самій транзакції пише `CommentSet.closed` і за причиною вирішує, що йде в `dismissed`.

## Обмеження

- Причини: лише `invalid` і `fixed`; до 100 записів; без `comment_set` → 422.
- Нове поле `closed` не пишеться, доки порожнє.
- Причини пише лише автор, не міст.

## На що дивитися під час рев'ю

- Невдале збереження: причина лишається для наступної спроби.
- Коментар, створений і закритий до збереження: у запит не йде.
- Сторінка, відкрита до оновлення: зникнення без причини діє, як раніше.
- Конфлікт: ні ревізії, ні причини.
- Інша чернетка чи сцена: причини попередньої не надсилаються.

### Задача 1. Сервер

**Файли:** `authoring/comments.py` (`CloseReason`, `ClosedComment{comment_id, reason}`, `CommentSet.closed`), `storage/literary_store.py` (`new_dismissals(before, after_ids, fixed=frozenset())`), `storage/comment_store.py` і `storage/repository.py` (`save_draft_with_comments(..., closed=None)`), `web/routes_versions.py` (`DraftChange.closed_comments`). Тести: `tests/generation/test_literary_review.py`, `tests/web/test_comments_api.py`.

- [ ] Тести: `fixed` з цитатою, що лишилася → `dismissed == []`, і повторна перевірка знову ставить коментар; `invalid` → відхилено; `invalid` зі зниклою цитатою → лише `closed`; повтор; коментар без позначок; невідомий id і коментар, що лишився, → не записані; наступне збереження → `closed == []`; конфлікт → ревізія не змінилася; міст → `closed == []`; 422 для чужої причини, для запиту без набору й для 101 запису.
- [ ] Побачити падіння, реалізувати, побачити зелене, коміт.

### Задача 2. Вікно

**Файли:** `static/author-comments.js`, `static/icons/check.svg`, `app.css`, `rich-editor.css`, `i18n.json` (`comments.close_invalid`, `comments.close_fixed`, `comments.close_help`; `comments.delete` вилучити). Тест: `tests/web/browser/comments.spec.mjs`.

- [ ] Браузерні тести: обидві причини в запиті; повтор після невдалого збереження; новий коментар без кнопок закриття і поза запитом; клавіатура й фокус; назви двома мовами.
- [ ] Побачити падіння, реалізувати, побачити зелене, коміт.

### Задача 3. Документи

**Файли:** `LITERARY-EDITOR.md`, `R23-COMMENTS.md`, `R23-ANNOTATION-UI.md`, їхні матриці, `docs/verification/manual.md`.

- [ ] Речення й сценарії, рядки матриць, `scripts/check_docs.py`, коміт.
