# Англійські назви ролей — периферія (довідка й знімки екрана)

Спека: `docs/superpowers/specs/2026-12/2026-12-17-en-role-names-design.md`. Ядро: коміт `df5888c5`.
Виконання: задачі виконуються по черзі в цій сесії, як і ядро.

## Висновки огляду ядра

- Каталог: 105 рядків, граматику переглянуто. Неозначений артикль змінився в одному рядку (`d_50f3363c4ff5`). Означення «Continuity Reader model / calls / settings» читаються природно, тож присвійна форма знадобилась лише там, де вона вже була.
- Префікси діагностик змінено в обох файлах разом.
- Тест `test_role_names_en.py` червоний лише на довідці, як і передбачено.

## Задача 1 — `docs/site/en`

- **Заміна назв.** Ті самі правила, що в каталозі, на сторінках `docs/site/en/*.md`. Залишки старіших назв замінюємо теж:
  - `ghost-mode.md`: «the Writer» → «the Scribe», «the Stylist» → «the Copyeditor»;
  - `workspace.md:132`: «a Writer model» → «a Scribe model»;
  - `first-run.md:29`: «the writer» → «the Scribe».
- **Якорі.** Оновити:
  - `#inspector` → `#continuity-reader`;
  - `#a-separate-belletrist-model-for-scenes-0-1` → `#a-separate-scribe-model-for-scenes-0-1`;
  - `#checking-a-scene-with-the-inspector` → `#checking-a-scene-with-the-continuity-reader`.
- **Пари сторінок.** `python scripts/check_site.py --rehash <slug>` для кожної зміненої сторінки.
- **Перевірка.** `scripts/check_docs.py` і `tests/web/test_role_names_en.py`.

## Задача 2 — англійські знімки екрана

- Запустити `scripts/capture_screenshots.py` з робочою текою в `C:\tmp\scratch`.
- Переглянути змінені англійські знімки й закомітити ті, де змінилася назва ролі.
- Українські знімки й англійські без назв ролей повернути до HEAD.
