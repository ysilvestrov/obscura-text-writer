### Requirement: R24-LOCALE — Український та англійський вебінтерфейс

Web UI SHALL підтримувати uk/en. Валідна cookie obscura_locale має перевагу; без неї початкова мова — перша підтримана з Accept-Language браузера з урахуванням q і регіональних варіантів, інакше uk. UA/EN перемикач у спільній верхній панелі зберігає ручний вибір у first-party cookie на рік (Path=/, SameSite=Strict), незалежно від твору. Некоректна перевага ігнорується. Мова UI не є залежністю матеріалів/параметром моделі.

Перемикання SHALL оновлювати html.lang, title, власні text/placeholder/title/aria-label та поточні похідні підписи без reload, повторного API-запису/inference або перепідключення SSE. Input values, selection, незбережені матеріали й форми, dirty/busy та активний запуск SHALL зберігатися. Прив’язки застосовуються лише до явно позначених власних підписів; streamed partial/model text та author fields не реєструються для перекладу.

#### Scenario: R24-LOCALE-S01 — Початковий вибір і перевага
- GIVEN ручна перевага відсутня, коректна чи некоректна
- WHEN відкрито сторінку з en-US/uk-UA, q-вагами або непідтриманими мовами
- THEN валідна перевага має пріоритет, інакше застосовано першу підтриману мову або uk
- AND серверний html.lang і початкова клієнтська мова узгоджені.

#### Scenario: R24-LOCALE-S02 — Перемикання без зміни матеріалів
- GIVEN є dirty чернетка/налаштування, вкладені статуси або потокова відповідь
- WHEN автор перемикає UA/EN
- THEN власні підписи оновлюються, а текст, selection/dirty, дочірні статуси й SSE-потік збережені
- AND не виникають Save, зміни revision чи нові модельні виклики.

Техніка: web/localization.py визначає request locale та серверне представлення; Jinja pass_context t не використовує спільний змінний locale між запитами. static/i18n.json — єдині пакетні каталоги; i18n.js імпортує їх як JSON module, надає t/msg/labelEntries, точкові text/attribute/markup bindings і formatter-и. Власні HTML-підписи мають data-i18n/attrs markers, UI markup додається через explicit helpers; довільне DOM-дерево/JSON не перекладається пошуком і заміною. LiveLabel зберігає мовну залежність підписів, що проходять через helper/lookup. Package-data включає JSON; нових runtime-залежностей або SQL-міграцій немає. Потрібний сучасний браузер із ES/JSON modules; мову текстів поза браузером визначає R26-CLI-LANG.

