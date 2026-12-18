# План: свій варіант речення в перегляді правок редактора

Спека: [2026-12-18-review-author-variant-design.md](../../specs/2026-12/2026-12-18-review-author-variant-design.md) (затверджено 2026-12-18).
Один PR, чотири задачі; ядро й обв'язка не розділяються, бо обв'язка (інтерфейс) тонка. Виконання: inline (`superpowers:executing-plans`), кожна задача — окремий коміт із повним gate.

## Задача 1 — склейка варіантів (`sentence_groups.py`)

- Групи `sentence_groups` отримують `left`, `right`.
- `VARIANT_ERROR`, `VARIANT_SAME_ERROR`, `validate_author_variants(original, proposal, indices, variants, content_format, split)` і `apply_author_variants(...)`: ключ — найменший індекс групи; переноси рядка ті самі, що в `original[left:right]`; варіант ≠ вихідне речення і ≠ речення пропозиції; індекси групи з варіантом не в `indices`; група не в `split`. Склейка справа наліво: вибрані правки поза групами з варіантом + `[left, right)` таких груп.
- Тести `tests/generation/test_author_variants.py`: точний текст склейки (приклад «прес-пап'є» з тире в іншому реченні), повторене речення (склейка за проміжком, не за пошуком), група на два рядки (переноси збережено — гаразд; прибрано — помилка), збіг з вихідним/пропозицією, індекс групи у вибраних, група в `split`, не-найменший ключ, порожні `variants` = `apply_proposal`.

## Задача 2 — сервіс і маршрути

- `CopyeditSelection.author_variants: dict[int, str] = {}`.
- `selection_preview(..., author_variants)` повертає текст після варіантів.
- `select_copyedits(..., author_variants)`: перевірка до запису; чинне прийняття; далі `save_manual_prose` з ревізією сцени після прийняття; відповідь `author_variant_version_id` або `author_variant_error` + `author_variants`.
- Тести `tests/web/test_author_variants_web.py`: preview з варіантом; прийняття дає `edited` = вибрані правки і `manual` голову = склейка; повторне прийняття відхиляється; невалідний варіант — 400 без зміни голови; збій кроку 3 (підмінений `save_manual_prose` кидає `RevisionConflict`) лишає `edited` голову й повертає `author_variant_error`.

## Задача 3 — інтерфейс

- `change-review.js`: кнопка «Свій варіант» у заголовку нерозділеної групи (не в режимі `rewrite`); поле, «Готово», «Скасувати»; «Ваш варіант: …» і «Повернути пропозицію»; варіант = пропозиція → позначена правка, = вихідне → знята; зміна варіанта скидає зібраний preview; масові кнопки не чіпають груп з варіантом; `author_variants` у тілах preview й прийняття; показ `author_variant_error`.
- i18n uk/en; тест у `tests/web/js/copyedit_review.mjs`.

## Задача 4 — специфікація

- `EDIT-SENTENCE-GROUPS.md`: абзац і сценарій S06; `EDIT-REVIEW.md`: речення в S02. Простежуваність тестів до S06 за правилами `scripts/check_docs.py`.
