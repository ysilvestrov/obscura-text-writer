# Бібліотека Obscura, PR 1: статус участі ШІ в картці публікації — план реалізації

> **Для агентів-виконавців:** обов'язковий підскіл — superpowers:subagent-driven-development (рекомендовано) або superpowers:executing-plans. Кроки позначено чекбоксами (`- [ ]`).

**Мета:** картка публікації отримує поле «Участь ШІ» (`manual` / `assisted` / `generated` / `unknown`), яке вибирає автор, і підказку, яку Obscura виводить з походження голів прози.

**Архітектура:** поле — частина `PublicationData` (тієї самої картки з CAS, R16-META). Підказку рахує окремий чистий модуль `publication/ai_hint.py` за знімком публікації: голови прози активних сцен і їхні батьки за `author_lineage`. Маршрут `GET /api/stories/{id}/publication` додає підказку до відповіді. Сторінка публікації та MCP показують поле й підказку.

**Технології:** Python 3.12, pydantic v2, FastAPI; ES-модулі сторінки з Node-тестом (`tests/web/js/publication.mjs`).

**Спека:** [2026-12-16-obscura-library-design.md](../../specs/2026-12/2026-12-16-obscura-library-design.md), «Частина 1». Це перший із трьох PR. Сервер бібліотеки (PR 2, окремий репозиторій) і публікація з Obscura (PR 3) мають власні плани, які пишуться після цього PR.

## Глобальні обмеження

- Значення поля — рівно `manual`, `assisted`, `generated`, `unknown` або `None` («не вибрано»); типово `None`.
- Збережене значення змінює лише автор: підказка ніколи не записується в картку.
- Сумісність зі старою збіркою: payload картки з `ai_involvement=None` не містить цього ключа (`exclude_if`, як `VersionRef.draft_form`), бо `DomainModel` старих збірок забороняє невідомі поля.
- Поле не торкається `story.revision`, прози, залежностей чи свіжості (R16-META: «зміни не торкаються story.revision та інвалідації прози»).
- Документація: SPEC.MD (R16-META), traceability, сторінка сайту `publication` uk і en разом (`python scripts/check_site.py --rehash publication`).
- Гейт: `python scripts/check_docs.py && python -m pytest -q`.

## На що дивитися під час рев'ю

1. Твір без жодної сцени з прозою: підказка `unknown` з поясненням «немає прози», а не помилка й не `manual`.
2. Ланцюг ручних збережень над текстом моделі (модель → автор зберіг → автор зберіг ще раз): підказка `assisted` або `generated` за правилом нижче, а не `manual` лише тому, що голова має тип `manual`.
3. Битий `author_lineage` (батька немає в сховищі): сцена дає `unknown`, запит не падає.
4. Стара картка без ключа `ai_involvement` читається з `None`; збереження з `None` не пише ключ.
5. MCP `update_publication(fields={'ai_involvement': 'robot'})` повертає помилку 422 з підказкою допустимих значень, а не мовчазне збереження.

---

## Правило підказки

Класифікація однієї сцени за її головою прози `head`:

1. `head is None` → сцену пропускаємо.
2. Ідемо від `head` за `author_lineage.parent_version_id` (не більше 50 кроків; цикл або відсутній батько → `unknown`) і збираємо ланцюг.
3. Будь-яка версія ланцюга має `manuscript_import` → `unknown`.
4. Версія моделі — та, що має `source_run_id` (етапи Obscura) або `external_origin` (текст чату через MCP, навіть з `model=None`). Версія автора — `kind in ('manual','draft')` без цих ознак.
5. У ланцюгу немає версії моделі → `manual`.
6. Найдавніша версія ланцюга — версія моделі, і `sha256` голови дорівнює `sha256` найближчої до голови версії моделі, а `ghost_rewrite` ніде немає → `generated` (текст моделі прийнято як є).
7. Інакше → `assisted` (авторські правки чи Ghost Mode поверх моделі).

Підсумок за сценами (пропущені не враховуються): немає жодної сцени → `unknown` (причина `no_prose`); є `unknown` → `unknown` (`imported_or_unknown`); усі `manual` → `manual` (`all_manual`); усі `generated` → `generated` (`all_generated`); інакше `assisted` (`mixed`).

---

### Задача 1: поле `ai_involvement` у картці

**Файли:**
- Змінити: `src/storygen/publication_models.py` (`PublicationData`)
- Змінити: `docs/spec-sections/R16-META.md` (речення про поле + новий сценарій R16-META-S04)
- Змінити: `docs/verification/traceability/R16-META.json`
- Тест: `tests/storage/test_publication.py`

**Інтерфейси:**
- Створює: `AiInvolvement = Literal['manual','assisted','generated','unknown']` у `publication_models.py`; `PublicationData.ai_involvement: AiInvolvement | None = Field(default=None, exclude_if=lambda v: v is None)`.

- [ ] **Крок 1: тест, що падає.** `test_ai_involvement_roundtrip_and_old_payload`:
  - стара картка (payload без ключа) → `card.data.ai_involvement is None`;
  - `save_card` з `ai_involvement='assisted'` → після читання `'assisted'`, `story.revision` не змінився;
  - збереження з `None` → у рядку `story_publications.payload` немає підрядка `"ai_involvement"`;
  - `PublicationData(ai_involvement='robot')` → `ValidationError`.
- [ ] **Крок 2:** `pytest tests/storage/test_publication.py::test_ai_involvement_roundtrip_and_old_payload -q` → FAIL.
- [ ] **Крок 3:** додати поле й `AiInvolvement`.
- [ ] **Крок 4:** тест → PASS; `pytest tests/storage/test_publication.py tests/web/test_publication_api.py -q` → PASS.
- [ ] **Крок 5: SPEC.** R16-META: у переліку полів картки додати `ai_involvement` (заява автора про участь ШІ: `manual`/`assisted`/`generated`/`unknown`, `None` — не вибрано; ключ не пишеться, поки значення `None`). Сценарій `R16-META-S04 — Участь ШІ: заява автора і сумісність` (GIVEN стара картка / WHEN автор зберігає статус / THEN значення читається, `None` не пишеться, прозу й ревізію твору не зачеплено). Запис S04 у traceability з тестом кроку 1. `python scripts/check_docs.py` → OK.
- [ ] **Крок 6: коміт.** `feat(publication): поле участі ШІ в картці публікації (R16-META-S04)`.

### Задача 2: підказка за походженням прози

**Файли:**
- Створити: `src/storygen/publication/ai_hint.py`
- Змінити: `src/storygen/web/routes_publication.py::read_card`
- Змінити: `docs/spec-sections/R16-META.md` (сценарій R16-META-S05), traceability
- Тест: `tests/publication/test_ai_hint.py` (новий), `tests/web/test_publication_api.py`

**Інтерфейси:**
- Споживає: `publication_snapshot(repo, story_id).scenes` → `[(scene, prose_head: VersionRef | None)]`; `repo.get_version(id)` для батьків.
- Створює: `classify_chain(chain: list[VersionRef]) -> AiInvolvement` (чиста, ланцюг від голови до найдавнішого); `ai_involvement_hint(repo, story_id) -> dict` з ключами `value: AiInvolvement`, `reason: Literal['no_prose','imported_or_unknown','all_manual','all_generated','mixed']`, `scenes: dict[AiInvolvement, int]`.
- Відповідь `GET /api/stories/{id}/publication` отримує ключ `ai_involvement_hint` з цим словником; `PUT` його ігнорує (у `CardUpdate` такого поля немає).

- [ ] **Крок 1: тести, що падають**, `tests/publication/test_ai_hint.py` на `classify_chain` з `VersionRef`, побудованими в тесті (без сховища):
  - `[manual без батька]` → `manual`;
  - `[edited з source_run_id]` → `generated`;
  - `[draft з external_origin(client='Claude', model=None)]` → `generated`;
  - `[manual sha=B, draft external_origin sha=A]` → `assisted`;
  - `[manual sha=A, edited source_run_id sha=A]` → `generated`;
  - `[draft з ghost_rewrite, draft з source_run_id]` → `assisted`;
  - `[manual з manuscript_import]` → `unknown`.

  Тест підсумку `test_hint_aggregate`: сцени `{manual, manual}` → `('manual','all_manual')`; `{generated, manual}` → `('assisted','mixed')`; `{generated, unknown}` → `('unknown','imported_or_unknown')`; без сцен → `('unknown','no_prose')`.
- [ ] **Крок 2:** `pytest tests/publication/test_ai_hint.py -q` → FAIL (модуля немає).
- [ ] **Крок 3:** реалізувати `classify_chain` і `aggregate(values: list[AiInvolvement]) -> tuple[AiInvolvement, str]` за «Правилом підказки»; `ai_involvement_hint` будує ланцюг через `repo.get_version`. `KeyError`/`StorageCorruption` на батькові, цикл або більше 50 кроків → `unknown` для цієї сцени.
- [ ] **Крок 4:** тести → PASS.
- [ ] **Крок 5: тест API**, `test_publication_api.py::test_card_includes_ai_involvement_hint`: твір з однією сценою, прозу якої збережено вручну → `GET` повертає `ai_involvement_hint == {'value':'manual','reason':'all_manual','scenes':{'manual':1}}`; `PUT` з тим самим тілом, що до зміни, проходить. Плюс битий батько (рядок версії видалено напряму в БД тесту) → `value == 'unknown'`, статус 200.
- [ ] **Крок 6:** `read_card` повертає `{**repo.publication('get_card', …) як dict, 'ai_involvement_hint': ai_involvement_hint(repo, story_id)}`. Тест → PASS.
- [ ] **Крок 7: SPEC.** Сценарій `R16-META-S05 — Підказка участі ШІ`: правило дослівно (сцена, ланцюг, підсумок) і те, що підказка не записується в картку. Traceability S05 → тести кроків 1 і 5. `check_docs` → OK.
- [ ] **Крок 8: коміт.** `feat(publication): підказка участі ШІ за походженням прози (R16-META-S05)`.

### Задача 3: поле на сторінці публікації

**Файли:**
- Змінити: шаблон сторінки публікації (той, що рендерить `routes_publication.page`), `src/storygen/web/static/publication.js`, `src/storygen/web/static/i18n.json`
- Тест: `tests/web/js/publication.mjs` (через `tests/web/test_publication_ui.py`)

**Інтерфейси:**
- Споживає: `ai_involvement_hint` з `GET` (задача 2), поле картки (задача 1).

- [ ] **Крок 1: тест, що падає**, у `publication.mjs`:
  - картка з `ai_involvement: null` і підказкою `generated` → група радіокнопок без вибраного значення, під нею текст ключа `publication.ai_hint.all_generated` і кнопка «Взяти підказку», яка лише ставить вибір (форма стає dirty);
  - збереження надсилає `ai_involvement: 'generated'`;
  - картка з `ai_involvement: 'manual'` → вибрано `manual`, підказка показується, але вибір не змінює.
- [ ] **Крок 2:** `pytest tests/web/test_publication_ui.py -q` → FAIL.
- [ ] **Крок 3:** радіогрупа `name="ai_involvement"` з п'ятьма станами (чотири значення + «не вибрано»); `collect` віддає `null` для «не вибрано». Рядки uk/en:
  - `publication.ai_involvement` — «Участь ШІ» / «AI involvement»;
  - варіанти — «Власноруч» / «Written by hand», «З допомогою ШІ» / «AI-assisted», «Згенеровано ШІ» / «AI-generated», «Невідомо» / «Unknown», «Не вибрано» / «Not set»;
  - підказки `publication.ai_hint.{no_prose,imported_or_unknown,all_manual,all_generated,mixed}`, наприклад uk «Підказка: усі сцени написано вручну»;
  - кнопка `publication.ai_hint.apply` — «Взяти підказку» / «Use suggestion».
- [ ] **Крок 4:** тест → PASS; `pytest tests/web -q -k publication` → PASS.
- [ ] **Крок 5: коміт.** `feat(publication): вибір участі ШІ на сторінці публікації`.

### Задача 4: MCP і користувацька документація

**Файли:**
- Змінити: `src/storygen/mcp/bridge.py` (докстрінги `get_publication`/`update_publication`, `publication_view` додає `ai_involvement_hint`)
- Змінити: `docs/spec-sections/MCP-BRIDGE.md` (речення про інструменти публікації), traceability
- Змінити: `docs/site/uk/publication.md`, `docs/site/en/publication.md`
- Тест: `tests/mcp/test_bridge_publication.py`

- [ ] **Крок 1: тест, що падає**, `test_publication_ai_involvement_field_and_hint`:
  - `get_publication` повертає `card['ai_involvement']` і `ai_involvement_hint` (з підробленої відповіді сервера);
  - `update_publication(fields={'ai_involvement':'assisted'})` надсилає повну картку з цим полем;
  - відповідь сервера 422 на `'robot'` → помилка інструмента з текстом про допустимі значення `manual, assisted, generated, unknown`.
- [ ] **Крок 2:** тест → FAIL.
- [ ] **Крок 3:** `publication_view` копіює `ai_involvement_hint`; докстрінг `update_publication` перелічує `ai_involvement` з чотирма значеннями; підказка до 422 доповнюється цими значеннями, якщо помилка стосується `ai_involvement`.
- [ ] **Крок 4:** тест → PASS.
- [ ] **Крок 5: документація.** MCP-BRIDGE: `get_publication` повертає ще й `ai_involvement_hint`. Сторінки `publication` uk/en: розділ «Участь ШІ» — що означає кожне значення, що підказка лише радить і як вона рахується одним реченням. `python scripts/check_site.py --rehash publication`, `python scripts/check_docs.py` → OK.
- [ ] **Крок 6: коміт.** `feat(mcp): участь ШІ в інструментах публікації; документація`.

### Завершення PR 1

- [ ] Гейт: `python scripts/check_docs.py && python -m pytest -q` → зелений.
- [ ] `python scripts/verify.py` — результат (коміт, passed/failed/errors/skipped) у опис PR.
- [ ] Перехресне рев'ю `npx -y @ysilvestrov/detent cross-review --author claude`, таблиця рішень в описі PR.
- [ ] PR на `main` з посиланням на спеку; документацію (сторінка `publication` uk/en) згадати в описі.
