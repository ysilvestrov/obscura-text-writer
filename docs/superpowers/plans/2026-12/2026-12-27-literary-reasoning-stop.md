# Зупинка Літературного редактора, коли міркування з'їло ліміт — план

> **Для виконавця:** superpowers:executing-plans, усі задачі inline. Кроки — прапорці.

**Мета:** один марний виклик замість двох на кожну сцену, і видимий вибір рівня reasoning (#768, #771).

**Підхід:** `_ask` відрізняє обрив на міркуванні за `usage` спроби й зупиняє запуск наявним `Stopped`; рівень входить в `executor`; картка показує помилку через `showDiagnostic`; поле «Reasoning» до каталогу показує всі рівні.

**Стек:** Python 3.12, pydantic, pytest; ES-модулі, node-перевірки, Playwright.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-27-literary-reasoning-stop-design.md`

## Загальні обмеження

- Зупинка: `finish_reason=length`, обидва числа `usage` — цілі додатні, `2 × reasoning_tokens ≥ completion_tokens`. Решта обривів — один повтор, як досі.
- Запис спроби й верхня межа ціни не змінюються. Міграції контрольних точок немає.
- Тексти — дослівно зі §4 і §5 спеки, обидві мови.

## На що зважити

- `usage` без `completion_tokens_details` або з `null` → повтор, а не виняток (задача 1).
- Скасування під час такого виклику → `cancelled` (задача 1).
- Зауваги попередніх сцен книги лишаються, наступних не питають (задача 1).
- Рівень вибрано до каталогу, модель його не приймає → після каталогу він лишається з позначкою (задача 3).
- Інша помилка запуску в картці лишається текстом (задача 2).

### Задача 1: запуск і згода

**Файли:** `src/storygen/generation/literary_output.py`, `literary_run.py`, `literary_plan.py`; тести `tests/generation/test_literary_run.py`, `test_literary_book_run.py`.

**Дає:** `literary_output.REASONING_LIMIT: str`; `literary_run._reasoning_spent(usage: dict) -> bool`; `executor_of(settings)` з останнім елементом `[openrouter_reasoning_effort, venice_reasoning_effort, venice_disable_thinking, openai_reasoning_effort, anthropic_effort, local_disable_thinking]`.

- [ ] Тести (червоні): зупинка на 100 % і рівно на половині; повтор на половині без токена, на нулі, без деталей; відновлення з новою роллю; зупинка на повторі лишає один виклик; скасування; книга по сценах; огляд; «Вся книга за раз»; `MODEL_CHANGED` після зміни рівня OpenRouter і Venice.
- [ ] Реалізація; `python -m pytest tests/generation/test_literary_run.py tests/generation/test_literary_book_run.py -q` зелений.
- [ ] Коміт.

### Задача 2: тексти й картка

**Файли:** `web/static/i18n.json`, `role-settings-link.js`, `runs.js`, `mcp/bridge.py`; тести `tests/web/test_literary_run_ui.py`, `tests/web/js/literary_run.mjs`, `tests/web/js/role_settings_link.mjs`, `tests/web/browser/literary-editor.spec.mjs`.

**Бере:** `REASONING_LIMIT`. **Дає:** ключ `literary.server.reasoning_limit` → роль `literary`.

- [ ] Тести (червоні): переклад `REASONING_LIMIT`; посилання на `?role=literary`; рядок діалогу; браузерний — зупинений запуск має посилання, а після «Повторити перерваний етап» зауваги записано.
- [ ] Реалізація; коміт.

### Задача 3: поле «Reasoning»

**Файли:** `web/static/openrouter-reasoning.js`, `i18n.json`; тести `tests/web/js/openrouter_reasoning.mjs`, `tests/web/browser/openrouter-reasoning.spec.mjs`.

- [ ] Тести (червоні): `reasoningChoices(undefined,'')` → `['','none','minimal','low','medium','high','xhigh','max']` без позначок; у браузері «Вимкнено» зберігається без списку моделей, а вибраний до нього недозволений рівень отримує позначку.
- [ ] Реалізація; коміт.

### Задача 4: документи

**Файли:** `docs/spec-sections/{LITERARY-EDITOR,OPENROUTER-REASONING,ROLE-SETTINGS-LINK}.md`, матриця `docs/verification/traceability/`, `docs/verification/manual.md`, `docs/site/{uk,en}/{troubleshooting,models}.md`, `docs/site/sync.json`.

- [ ] Правки; `python scripts/check_docs.py` зелений; коміт.
- [ ] Повний гейт, рев'ю іншою моделлю, PR із `Closes #768`, `Closes #771`.
