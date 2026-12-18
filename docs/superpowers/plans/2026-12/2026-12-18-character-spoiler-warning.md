# План: попередження про спойлери називає персонажів

Спека: [2026-12-18-character-spoiler-warning-design.md](../../specs/2026-12/2026-12-18-character-spoiler-warning-design.md)
(затверджено 2026-12-18). Один PR, без рефакторингу. Виконання — inline (`executing-plans`): три малі задачі,
рішення вже в спеці.

## Задача 1. Попередження з іменами; друге попередження прибрано

- `characters/projection.py`: `unmarked_warning(names)` — до 10 імен:
  `Не розмічено відомості про персонажів: {names}. Через це текст сцени може містити спойлери.`; більше —
  `… {перші 10} (+{решта}). …`, кожне ім'я до 100 символів. `UNMARKED_SOURCE_WARNING` для твору без карток. `project_characters` збирає
  поточні імена карток сцени з включеним `unclassified` записом. `TEMPORAL_WARNING`, `OTHER_MATERIAL_WARNING`
  видалено.
- `characters/service.py`: сторінка — `unmarked_warning(card.name …)` або `UNMARKED_SOURCE_WARNING`.
- `generation/context.py`: прибрати три додавання й імпорт.
- Тести: `tests/characters/test_character_projection.py` (перелік, межі 10/11 і 100 символів імені, поза складом, поточне ім'я),
  `tests/generation/test_character_context.py` (точний текст; канон/преамбула/промпт без попередження),
  сервіс сторінки.

## Задача 2. Каталог і довідки

- `i18n.json` uk/en: `characters.unmarked`, `characters.unmarked_source`,
  `settings.prompt_spoiler_hint`; доповнити `plan_preamble.help`, `m_7f8d04e5c78c`.
- `settings.js`: підказка після `prompt_text` для planner, writer, editor.
- Тести: `tests/web/test_localization.py` (en двох шаблонів і 100 довгих імен; старий текст перекладається),
  `characters-page.spec.mjs` (новий текст uk/en), браузерна перевірка підказки під промптом ролей.

## Задача 3. Специфікація системи

- `docs/spec-sections/CHARACTER-TIME.md`: замінити речення про окреме попередження; рядок у S01.
- Гейт, крос-рев'ю гілки, PR.
