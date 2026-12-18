# План обв'язки: Оцінювач прихований у збірці Store

Спека: `docs/superpowers/specs/2026-12/2026-12-17-store-hide-evaluator-design.md`. Ядро — коміт `7b59986e`.
Рев'ю ядра (диф цілком): нових знахідок немає. Імпорт комплекту з Оцінювачем у Store зберігає документ як є (дані не губляться), а список і перегляд його не показують.
Виконання: вбудовано, той самий PR.

## Задача 4 — інтерфейс

- `web/app.py`: глобальна функція шаблонів `evaluator_available()`.
- `templates/settings.html`: мобільний варіант, кнопка навігації, розділ і галочка комплекту — лише з `evaluator_available()`; корінь комплектів отримує `data-evaluator`.
- `static/settings-state.js::settingsRoute(search, sections)` і виклик у `settings-workspace.js`.
- `static/role-profiles.js`: `include_evaluator?.checked===true`; речення про Оцінювача в перегляді лише з `data-evaluator="on"`.
- `static/evaluation.js`: `load()` лише після `availability()` з доступним оцінювачем.
- Тести: сторінка налаштувань у Store і `full` (pytest); `settingsRoute` (`tests/web/js/settings_workspace.mjs`); `evaluation.js` і `role-profiles.js` (node-тести з підставним `api`).

## Задача 5 — документація (окремий коміт, щоб повернення було одним `git revert`)

- Видалити `docs/site/{uk,en}/evaluator.md`, запис у `site.json` і `sync.json`.
- Прибрати посилання й згадки: `index`, `models` (3, 135), `story-language`, `workspace` (21, 144), `install` (45), `mcp` (45, 286), `report` (10); `--rehash` кожної пари.
- `docs/evaluator-configuration.md`: рядок 3 без посилання на сайт; абзац «Сумісність» у `DOCS-SITE`.
