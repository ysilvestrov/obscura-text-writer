# Статистика бібліотеки, PR 2 — Obscura: план реалізації

> **Для агентних виконавців:** ОБОВ'ЯЗКОВИЙ ПІДСКІЛ: superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** у блоці «Бібліотека Obscura» автор бачить статистику твору й усієї бібліотеки та складає посилання для допису.

**Архітектура:** `library/client.py` дістає читання статистики; `library/stats.py` вибирає адресу й період, перевіряє форму відповіді й додає місцеві назви; два маршрути GET. Інтерфейс — окремий модуль `static/library-stats.js`, який монтує `library.js`.

**Стек:** Python 3.12, FastAPI, httpx, pydantic; ES-модулі без збірки. Нових залежностей немає.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-24-library-stats-design.md`, розділ «Obscura». Сервер — `ysilvestrov/obscura-library#5`.

**Виконання:** executing-plans, у цій сесії: інтерфейс стоїть на формі відповіді задачі 1.

## Глобальні обмеження

- `days` — `7|30|90|all`, типово `30`; `N` днів — сьогодні за UTC і `N − 1` попередніх.
- Таймаут 15 с; відповідь не зберігається; токен не виходить у відповіді, логи чи помилки.
- `library_state` статистики не запитує; без розгортання розділу запитів немає.
- Мітки: мережа `^[a-z0-9][a-z0-9._-]{0,31}$`, допис до 64 символів, пробіли стають `-`.
- Усі тексти — українською й англійською; `innerHTML` немає.

## Увага рев'ю

1. Стара бібліотека без статистики: зрозуміле повідомлення, публікація працює (задача 1).
2. Швидка зміна періоду: пізня відповідь не затирає новішої (задача 2).
3. Помилка під час оновлення: попередні числа лишаються (задача 2).
4. Назва книжки чи джерело з розміткою: показується як текст (задача 2).
5. Щойно запущена лічба: графік не малює днів до `since` (задача 2).

### Задача 1: клієнт, служба й маршрути

**Файли:** змінити `library/client.py`, `web/routes_library.py`; створити `library/stats.py`; тести `tests/library/test_library_stats.py`, `tests/web/test_routes_library.py`.

**Дає:** `LibraryClient.stats(edition_id: str | None, from_day: str | None, to_day: str)`; `stats.story_stats(repo, story_id, days, *, client_factory, today)`; `stats.library_stats(repo, days, *, client_factory, today)`; `GET /api/stories/{id}/library/stats`, `GET /api/library/stats`.

- [ ] Тести: запит, вибір адреси, періоди, помилки, форма, місцева назва; падають → реалізація → зелені → коміт

### Задача 2: інтерфейс

**Файли:** створити `static/library-stats.js`; змінити `static/library.js`, `static/app.css`, `static/i18n.json`; тести `tests/web/js/library_stats.mjs`, `tests/web/test_library_stats_ui.py`, `tests/web/browser/library-stats.spec.mjs`.

**Дає:** `mountLibraryStats(host, {storyId, request, i18n}) → {setPublished(record)}`; чисті `labelValue(text, limit)`, `postLink(url, source, campaign)`, `chartDays(data)`.

- [ ] Тести; падають → реалізація → зелені; огляд у браузері в обох темах → коміт

### Задача 3: специфікація, довідка, гейт

**Файли:** `docs/spec-sections/LIBRARY-STATS.md`, `SPEC.MD`, `docs/verification/traceability/LIBRARY-STATS.json`, `docs/spec-sections/LIBRARY-PUBLISH.md` (посилання), `docs/site/{uk,en}/library.md`, `PLAN.md`.

- [ ] `python scripts/check_docs.py`, гейт, рев'ю, PR
