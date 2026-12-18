# Лендинг на головній — core-план (збірка)

Спека: `docs/superpowers/specs/2026-12/2026-12-17-landing-page-design.md` (затверджено 2026-12-17).
Виконання: інлайн (`superpowers:executing-plans`), бо ядро — `scripts/build_site.py`, шаблон і CSS плюс тести, рішення вже в спеці.
Harness-план (прогін вартості, тексти лендингу uk/en, сторінка `guide`) пишеться після end-to-end рев'ю ядра.

## Задача 1. Поле `layout` у маніфесті

- `landing_slug(manifest)` у `scripts/build_site.py`: `None`, якщо жодна сторінка не має `layout`; `'index'`, якщо `layout: "landing"` має лише `index`; інакше `ValueError` з назвою сторінки. Без сторінки `guide` у маніфесті — `ValueError`.
- Тести: інша сторінка, друге поле, невідоме значення, немає `guide` — чотири окремі тести на `pytest.raises` з точним фрагментом повідомлення.

## Задача 2. Вигляд лендингу

- Шаблон: блок `<nav class="site-nav">…</nav>` замінено місцем `{sidebar}`, клас обгортки — `{layout}`, у шапці перед `{consent}` — `{guide}`. Для сторінок без лендингу збірка підставляє рівно той самий текст, тож байти не змінюються (порівняння всього зібраного сайту до й після, крім `index`).
- Лендинг: без `{sidebar}`, обгортка `site-layout site-landing`, у шапці `<a class="site-guide" href="guide.html">{назва guide}</a>`, кнопка Store одразу після першого `</p>`, що йде після `</h1>`.
- `render(..., landing=True)`: маркований список, у якого кожен пункт — абзац рівно з одного внутрішнього посилання (сторінка маніфесту або `#якір`), отримує `class="actions"`.
- На сторінках документації при лендингу меню не має пункту `index`.
- CSS: `.site-landing` в одну колонку; `.actions` — рядок кнопок, на вузькому екрані стовпчиком.
- Тести (DOCS-SITE-S13): лендинг без `site-nav`, з `guide.html` у шапці, кнопкою Store після першого абзацу, `actions` на списку з трьох посилань; список з текстом поза посиланням і список із зовнішнім посиланням без `actions`; `install.html` з меню, що починається з `guide`; лендинг без `store` — без кнопки.

## Задача 3. Сторінка `guide` і `layout` у маніфесті сайту

- `docs/site/{uk,en}/guide.md` — поточний `index.md` дослівно (тексти змінює harness-план); `index.md` — тимчасова заглушка лендингу з `<h1>`, одним абзацом і трьома шляхами.
- `site.json`: `index` з `layout: "landing"`, `guide` («Посібник» / «Guide») другою. `check_site.py --rehash` для `guide` та `index`.

## Задача 4. Спека проєкту

- `docs/spec-sections/DOCS-SITE.md`: речення про `layout` і сценарій DOCS-SITE-S13; трасування тестів `@pytest.mark.req('DOCS-SITE')`.
- Гейт `python scripts/check_docs.py && python -m pytest -q`.
