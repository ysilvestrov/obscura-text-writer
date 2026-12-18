<a id="docs-status"></a>
### Requirement: DOCS-STATUS — Датоване свідчення виконання

`scripts/verify.py` SHALL запускати pytest поточним Python зі свіжим JUnit XML у новому artifact-каталозі; без аргументів — повний набір паралельно (`-q -n auto`, pytest-xdist із залежностей розробки), явно передані аргументи йдуть у pytest як є. Без установленого pytest-xdist повний запуск відмовляє з кодом 2 і підказкою оновити середовище ще до запуску pytest та формувати `docs/STATUS.md`: дата UTC, базовий commit, dirty flag, SHA-256 перевірених вихідних файлів, точна команда, exit code, passed/failed/errors/skipped та тривалість. Команда не задає `--basetemp`: тимчасові теки pytest лежать у ротації самого pytest (на Windows `tests/conftest.py` ставить `PYTEST_DEBUG_TEMPROOT=C:\tmp\pt`, якщо змінну не задано) і запуск працює з будь-якого checkout. Згенеровані STATUS/artifacts не входять у hash знімка. Успіх SHALL вимагати exit=0, валідний XML і хоча б один виконаний тест; collection-only не є виконанням. Відсутній/пошкоджений XML або exit≠0 не дає успішного статусу, старий XML не використовується. Частковий запуск описується своєю командою, не видається за повний suite. Після завершення вихідний hash перевіряється повторно; зміна hash або commit під час виконання робить результат unconfirmed. Звіт описує конкретний знімок, а не довільні майбутні зміни. Літературна якість і робота реальних моделей ним не підтверджуються.

<a id="docs-status-s01"></a>
#### Scenario: DOCS-STATUS-S01 — Collection замість виконання
- GIVEN запит містить --collect-only або --co
- WHEN запускається verify.py
- THEN runner відхиляє його до запуску pytest і не переписує STATUS як успішний.

<a id="docs-status-s02"></a>
#### Scenario: DOCS-STATUS-S02 — Помилка або відсутній XML
- GIVEN pytest повернув ненульовий exit або немає придатного свіжого звіту
- WHEN формується STATUS
- THEN стан невдалий або непідтверджений, а не зелений; жодні старі підсумки не підставляються.

Спільний `.venv` може мати editable-встановлення, що вказує на інший worktree; `pythonpath` pytest діє лише в його процесі. Тому `tests/conftest.py` SHALL ставити `src` поточного checkout першим у `PYTHONPATH` для дочірніх процесів Python. Усунене відхилення: тести з підпроцесами в одному worktree перевіряли код основної теки, і паралельні сесії отримували змішаний результат verify.

<a id="docs-status-s03"></a>
#### Scenario: DOCS-STATUS-S03 — Підпроцеси перевіряють свій checkout
- GIVEN кілька worktree користуються одним `.venv` з editable-встановленням іншої теки
- WHEN тест запускає дочірній процес Python
- THEN той імпортує `storygen` з `src` поточного checkout, а не з теки editable-встановлення.

<a id="docs-status-s04"></a>
#### Scenario: DOCS-STATUS-S04 — Перевірка з довгого шляху worktree
- GIVEN checkout у `.claude/worktrees/<назва>`
- WHEN запускається pytest або verify.py
- THEN тимчасові теки лежать у короткому корені поза checkout і на типовій гілці Windows їхня база не довша за 60 символів
- AND явно задану `PYTEST_DEBUG_TEMPROOT` `tests/conftest.py` не перевизначає, а коли `C:\tmp\pt` не вдається створити, pytest використовує системний TEMP (обмеження 60 символів тоді не гарантоване).

<a id="docs-status-s05"></a>
#### Scenario: DOCS-STATUS-S05 — Повний запуск без xdist
- GIVEN pytest-xdist не встановлено
- WHEN `verify.py` запускається без аргументів
- THEN він завершується з кодом 2 і підказкою `pip install -r requirements-lock.txt`, потім `pip install --no-deps -e ".[web,dev]"`, не запускаючи pytest
- AND `docs/STATUS.md` і artifact-каталог не створюються й не змінюються.

ADR у docs/adr/ пояснюють мотиви реалізованих рішень, не задають паралельного контракту. Датовані звіти та старі плани історичні; їхні числа не переписуються. Перевірка локальних посилань охоплює SPEC разом із файлами розділів, README/CONTRIBUTING/STATUS, інструкцію перевірок та ADR, не довільні старі журнали. Нових runtime-залежностей, SQL/API або платних прогонів R-10 не додає. Старі pytest-тести можна зв’язувати через матрицю без масового декорування.

