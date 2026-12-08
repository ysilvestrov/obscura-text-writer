<a id="ci-smoke"></a>
### Requirement: CI-SMOKE — Базовий CI для гілок зі змінами коду

Workflow `.github/workflows/ci.yml` SHALL запускатися на `push` у будь-яку гілку, якщо пуш змінює код або його контракт (`src/**`, `tests/**`, `scripts/**`, `frontend/src/**` і маніфести фронтенду, `integrations/**`, `pyproject.toml`, `requirements-lock.txt`, `SPEC.MD`, `docs/spec-sections/**`, `docs/verification/**` чи сам workflow), а також вручну (`workflow_dispatch`). Тригера `pull_request` немає: гілки PR живуть у цьому ж репозиторії, і пуш у них уже запускає перевірку, тож та сама зміна не перевіряється двічі; зовнішні PR із форків CI не запускають (їх приймають лише за окремою домовленістю, див. `CONTRIBUTING.md`). Новий пуш у ту саму гілку скасовує попередній незавершений запуск (`concurrency` з `cancel-in-progress`).

Задача `smoke` виконується на `windows-latest` (офіційна платформа, [RUNTIME-001](RUNTIME-001.md#runtime-001)) з CPython 3.12 і обмеженням 20 хв: ставить залежності так, як описано в `CONTRIBUTING.md` (`requirements-lock.txt`, потім `--no-deps -e ".[web,dev]"`, збій установки зупиняє запуск, далі `pip check`), запускає `scripts/check_docs.py` і `scripts/check_editor_bundle.py`, стартує `python -m storygen.server` з порожньою текою даних і неіснуючим `.env` та чекає відповіді `/` (з переходом за перенаправленням) до 120 с, а потім проганяє короткий димовий набір pytest — до десяти файлів, явно перелічених у workflow (сховище, міграції, вебзастосунок, lock-файл) без тестів із межею часу: розміщений раннер у кілька разів повільніший за робочу машину, і тест семисценового конвеєра (`tests/integration/test_prototype_flow.py`) не встигав там за 30 с. `PYTHONUTF8=1` задано для всього workflow, бо кодова сторінка консолі раннера не кодує українського виводу `check_docs.py`.

Повний набір тестів CI SHALL NOT запускати: його виконує `scripts/verify.py` локально ([DOCS-STATUS](DOCS-STATUS.md#docs-status)), а збирання пакета перевіряє `store-build.yml` ([PACKAGING-001](PACKAGING-001.md#packaging-001)). Зелений CI не є свідченням повного прогону й не змінює `docs/STATUS.md`. Workflow має лише `contents: read`, не використовує секретів і не викликає моделей. Відомі обмеження: димовий набір не покриває більшості вимог, JavaScript-перевірки (Node.js) і браузерні тести в CI не запускаються; для першого пуша нової гілки GitHub звіряє фільтр шляхів із типовою гілкою.

<a id="ci-smoke-s01"></a>
#### Scenario: CI-SMOKE-S01 — Пуш коду в гілку
- GIVEN пуш у будь-яку гілку змінює файли з переліку шляхів workflow
- WHEN GitHub обробляє подію `push`
- THEN запускається `ci.yml`, а новіший пуш у ту саму гілку скасовує незавершений запуск
- AND пуш лише інших файлів (наприклад, сайту чи нотаток) CI не запускає, і окремого запуску для PR немає.

<a id="ci-smoke-s02"></a>
#### Scenario: CI-SMOKE-S02 — Димова перевірка замість повного набору
- WHEN виконується задача `smoke`
- THEN на `windows-latest` з CPython 3.12 залежності ставляться за `CONTRIBUTING.md`, проходять `check_docs.py`, `check_editor_bundle.py`, старт сервера з порожньою текою даних і короткий явний набір pytest, а збій будь-якого кроку робить запуск червоним
- AND повний набір і `scripts/verify.py` не запускаються, `docs/STATUS.md` не змінюється
- AND workflow має лише `contents: read` і не використовує секретів.


