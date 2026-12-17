# Англійські назви ролей — ядро

Спека: `docs/superpowers/specs/2026-12/2026-12-17-en-role-names-design.md` (затверджено 2026-12-17).
Виконання: задачі виконуються по черзі в цій сесії (`executing-plans`). Зміна механічна, нових рішень не потребує, а контекст уже є в сесії.

Заміна назв:

| Було | Стане |
|---|---|
| Dramaturg | Plotter |
| Belletrist | Scribe |
| Redactor | Copyeditor |
| Inspector | Continuity Reader |

Archivist і Evaluator не змінюються.

## Задача 1 — тест, що пришпилює назви (спершу червоний)

`tests/web/test_role_names_en.py`:

- **Точні значення ключів-підписів.** Перевірити 11 ключів-підписів з проби 1 спеки:
  - `m_38c94c25c4af`, `m_1e464d8b93dd` → `Plotter`;
  - `m_75515c07207a`, `m_496366aa31cf` → `Scribe`;
  - `m_65d42cf1679c`, `m_15d82eb3de76`, `m_19e99ed8f039` → `Copyeditor`;
  - `role.memory`, `m_de7953232eda` → `Archivist`;
  - `m_2a1a4e4b0a6f`, `m_491497217576` → `Continuity Reader`.
- **Відсутність старих назв у каталозі.** Англійська половина каталогу не містить слів `dramaturg|belletrist|redactor|inspector` (цілим словом, без урахування регістру). Тест повертає список ключів, де вони трапилися, і порівнює його з `[]`.
- **Відсутність старих назв у довідці.** Та сама перевірка для `docs/site/en/*.md`.

Довідку тест перевіряє вже в цьому PR, тож до кінця периферійного плану він червоний. Тому периферію робимо в тому самому PR до воріт.

## Задача 2 — каталог і префікси

- **Каталог.** Заміну в `i18n.json` робить скрипт у scratchpad. Він міняє англійські значення цілими словами за таблицею вище й зберігає файл з тим самим форматуванням: читає й пише UTF-8, міняє лише текст значень і не перевиводить JSON повністю. Після заміни переглядаємо всі змінені рядки й правимо граматику за спекою:
  - «an Inspector» → «a Continuity Reader»;
  - означення «Inspector check / calls / settings / model» → присвійна форма.
- **Префікси діагностик.** `src/storygen/web/localization.py:115` і `src/storygen/web/static/i18n.js:51`: `Redactor error: ` → `Copyeditor error: `, `Dramaturg error: ` → `Plotter error: `.
- **Наявні тести.** Оновити твердження:
  - `test_auditor_settings.py:98`;
  - `test_planner_proposal_objects.py:95`;
  - `edit-split.spec.mjs:90`;
  - `localization.mjs:36,58`;
  - `publication.mjs:222`;
  - `role_settings_link.mjs:34`.
- **Перевірка.** `node` для змінених JS-тестів і `pytest` для змінених Python-тестів.

## Задача 3 — речення спеки

- `docs/spec-sections/MODEL-001.md:24`: нові англійські назви й історія «Змінено 17.12.2026: англійські назви були Dramaturg, Belletrist, Redactor, Inspector».
- `docs/spec-sections/ROLE-SETTINGS-LINK.md:15`: «Configure the Scribe model».
- Якщо `SPEC.MD` збирається з розділів чи має їхні копії, оновити й копію. Перевірка — `python scripts/check_docs.py`.

## Огляд ядра

Прочитати весь дифф ядра разом і записати висновки в план периферії.
