# План: повтор арбітра без міркування (#494)

Спека: [2026-12-18-fact-arbiter-quiet-retry-design.md](../../specs/2026-12/2026-12-18-fact-arbiter-quiet-retry-design.md). Одна PR, без окремого рефакторингу. Виконання — inline (`executing-plans`): задачі малі й спираються одна на одну.

1. **Тихий повтор.** `fact_check_context.quiet_settings`; у `fact_check_run`: `build(settings=)`, `ask(quiet=)` (400 тихої спроби → `(None, id)`), `twice` повертає категорію останньої спроби й будує тихий запит після `output_limit` арбітра, `__init__` кладе 400 після `output_limit` тієї самої сцени як `(None, id)`. Тести: `quiet_settings` для провайдерів; запуск: `length` → тиха друга спроба; 400 → `partial`; 500 → `failed`; продовження.
2. **Причина `arbiter_output_limit`.** `find` вибирає причину за категорією; повторне використання дивиться на обидві причини; `facts-panel.js` `REASONS`, `i18n.json` uk/en. Тести: дві `length` → `['arbiter_output_limit']`, повторний запуск кличе арбітра знову; переклад.
3. **Спека й trace.** FACT-CHECK «Етапи», «Запуск», «Сцена запуску», сценарій S12, `FACT-CHECK.json`; docstring `fact_check_run.py`.
4. **Наскрізна проба** на копії `data2` з кодом гілки; гейт; cross-review; PR.
