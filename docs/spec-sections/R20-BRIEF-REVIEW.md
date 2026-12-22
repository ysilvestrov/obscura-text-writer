<a id="r20-brief-review"></a>
### Requirement: R20-BRIEF-REVIEW — Видима пропозиція завдання

Вкладка brief SHALL показувати найновішу complete/fresh brief-пропозицію з proposed_changes, новішу за selected head у порядку version catalog. loadBriefMaterial відділяє visible candidate від head: перегляд/Save не приймають пропозицію. За відсутності candidate показується current head або порожній матеріал. Stale/incomplete та unselected варіанти без proposed_changes не підставляються як нова пропозиція. Source текст лишається точним JSON, включно з Unicode escaping. Завдання, виправлене за зауваженнями Ревізора (`brief_fix`), показується, доки чекає рішення, і без proposed_changes, а його можна відхилити ([CONSISTENCY-FIX](CONSISTENCY-FIX.md#consistency-fix)).

Панель над завданням SHALL показувати proposed_changes як textContent й явну кнопку «Прийняти завдання». Вона передає саме displayed saved version ID та expected scene revision до чинного accept-brief; dirty/saving/history/stale/incomplete/active-generation блокує дію. Primary draft action пояснює потребу прийняття, замість пропонувати роботу зі старим head. Після явного прийняття refresh оновлює readiness; модель не викликається, а інші помилки контексту/лімітів лишаються чинними. API/SQL й запропонований раніше gate не змінені.

Чистий відкритий brief SHALL підхоплювати новий candidate при story-refreshed навіть без зміни selected head. Only-if-changed не перезавантажує той самий displayed ID й не змінює bufferEpoch на no-op Save. Guard epoch/dirty/saving/history зберігає нові ручні правки під час fetch. Помилка accept/CAS не замінює текст або selected head сторонньою версією. Усунено дефекти: pending завдання показувалося як старий stale head, а після завершення генерації кнопка могла залишатися вимкненою до перемикання вкладки; оновлення readiness повторно обчислює її стан.

Після автоматичного збереження перед primary draft action SHALL повторно перевірятися наявність пропозиції, що очікує прийняття. Правка поточного прийнятого завдання зберігає дозвіл; правка неприйнятої пропозиції потребує явного прийняття, а запуск не використовує попередній head.

#### Scenario: R20-BRIEF-REVIEW-S01 — Перегляд, Save та явне прийняття
GIVEN selected brief (stale — лише завдання моделі з невалідним зв'язком план + П₀ → завдання, або свіжий авторський) і нова fresh пропозиція з proposed_changes
WHEN відкрито brief, виконано Save або явне прийняття показаного saved ID
THEN вкладка показує нову пропозицію; Save неприйнятої пропозиції лишає старий head, accept вибирає перевірену версію та оновлює draft readiness.
AND змінено в R-44 ([VALID-LINKS](VALID-LINKS.md#valid-links)): вибраний brief, збережений без запуску моделі, авторський і не застаріває (зокрема від зміни вибору перенесення пам'яті); його неперевірений зв'язок показує панель зв'язків, а не позначка «застаріле».

#### Scenario: R20-BRIEF-REVIEW-S02 — Ручні правки й конкурентне оновлення
GIVEN відкритий brief із dirty вводом або новим candidate при refresh
WHEN відбувається fetch, Save чи accept із застарілою revision
THEN typing не перезаписується, dirty proposal потребує Save перед accept, новий candidate видно лише в чистому буфері, а CAS-конфлікт зберігає показаний текст.

#### Scenario: R20-BRIEF-REVIEW-S03 — Доступність після завершення генерації
GIVEN показана придатна пропозиція завдання та активний запуск блокує її прийняття
WHEN оновлений список запусків більше не містить активного запуску
THEN кнопка прийняття оновлюється без перемикання вкладок; dirty/saving/stale/incomplete та активна генерація лишаються блокувальними.

#### Scenario: R20-BRIEF-REVIEW-S04 — Збереження перед запуском чернетки
GIVEN прийняте завдання з proposed_changes змінено автором
WHEN автор зберігає його або primary action зберігає перед чернеткою
THEN нова версія успадковує прийняття і стає head без повторного підтвердження
AND редагування неприйнятої пропозиції лишається за окремим прийняттям; застаріла revision не замінює head.

POST /api/scenes/{id}/brief приймає необов’язковий `source_brief_id`: редактор передає ID версії буфера й після успішного Save оновлює прив’язку до прийнятого head навіть якщо автор продовжив вводити текст, не втрачаючи новий ввід; тільки збіг із чинним selected brief head дозволяє зберегти прийняття авторської правки з proposed_changes. Scene revision і set_head CAS обов’язкові; відсутній або інший ID лишає пропозицію на ручне прийняття. Схема БД і наявні версії не змінюються. Усунуто відхилення, коли правка вже прийнятого завдання повторно вимагала прийняття.

