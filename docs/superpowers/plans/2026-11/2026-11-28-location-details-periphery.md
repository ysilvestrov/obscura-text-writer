# Деталі місця, периферія: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Автор бачить на сторінці «Локації» блок «Що знає пам’ять» під кожною карткою, а в таблиці пам’яті сцени — позначку «Деталь місця». В обох місцях він прибирає, позначає, повертає й переносить у опис деталі через уже наявне API ядра. Сайт uk/en і SPEC описують поведінку разом з її межами.

**Architecture:**
- **Сервер.** Нові дані лише для читання:
  - `locations_view` дає кожній канонічній картці `memory[]` і `memory_more`;
  - `memory_view_from_view` дає рядкам поля `place_detail*`.
  Обидва беруть ту саму множину записів, що й `_check_record` ядра (`book_claims` + чинні локації з `entity_resolver`). Тому кожна запропонована дія проходить перевірку ядра. Нових маршрутів і змін запису немає.
- **Правило.** Рішення «деталь чи ні» для рівня книги дає чиста функція `record_rule` у `memory/place_details.py`. `is_candidate` ядра делегує їй, тож правила сторінки й запиту не розходяться.
- **Клієнт.**
  - Чисті функції рядків: `static/locations.js::memoryRows`, `static/memory-table.js` (кнопка стану).
  - DOM: `locations-panel.js`, `memory-table.js`.
  - Тексти — ключі `i18n.json` uk/en.
  - Дії з позначками мають окремий шлях: PUT, потім перечитування ревізії. Перенесення в опис іде звичайним `change()` сторінки з пропозицією позначити залежні сцени.

**Tech Stack:** Python 3.12, FastAPI, pytest; ES modules без збирання (`src/storygen/web/static`), node-тести `tests/web/js/*.mjs` (через pytest-обгортки), Playwright `tests/web/browser/*.spec.mjs` (ручний запуск).

**Spec:** `docs/superpowers/specs/2026-11/2026-11-28-location-details-design.md` (затверджено 28.11.2026), §6, сайт і S04 з §10. Ядро — `docs/superpowers/plans/2026-11/2026-11-28-location-details-core.md` (рішення Р1–Р17 чинні). Знахідки фінального рев’ю ядра — `.superpowers/sdd/2026-11-28-location-details-core/final-review-findings.md`, розділ «For the periphery plan»; таблиця відповідності — наприкінці плану.

## Поділ (pr-slicing)

Той самий PR `claude/location-details-impl` → `main`, другий план із двох (§10 спеки). Хвиля виправлень ядра (I1–I4, M1–M8) іде паралельно й форм API не змінює. Посилання в цьому плані — на функції та якорі, а не на номери рядків.

| Задача | Що | Коміт |
|---|---|---|
| 1 | `record_rule`, `memory[]` у `GET …/locations`, SPEC S04 (початок) | `feat(locations): записи пам’яті картки для сторінки «Локації» (LOCATION-DETAILS-S04)` |
| 2 | Блок «Що знає пам’ять» на сторінці, тексти uk/en | `feat(locations): блок «Що знає пам’ять» на сторінці «Локації» (LOCATION-DETAILS-S04)` |
| 3 | `place_detail*` у `memory-view` і перемикач у таблиці | `feat(memory): позначка деталі місця в таблиці пам’яті (LOCATION-DETAILS-S04)` |
| 4 | Сайт uk/en (`memory`, `mcp`) | `docs(site): деталі місця на сторінці «Локації» й у MCP` |
| 5 | Остаточна SPEC і повна перевірка | `docs(spec): LOCATION-DETAILS — інтерфейс підключено, межі` |

Кожен коміт задач 1–3 зазначає в тілі: «Сайт uk/en — задача 4 цього плану». Коміт задачі 4 перелічує оновлені сторінки й мовні версії.

## Рішення, ухвалені в плані (без питань власнику)

- **Р18 (які записи показує картка).** Картка показує ту саму множину записів, що її приймає `_check_record`:
  - `book_claims(view, story.id)` — кандидати голів пам’яті всіх активних сцен, новіша сцена виграє, тож голова кожного родоводу (BOOK-LINEAGE) входить;
  - локації — чинні канонічні `location_ids` з `entity_resolver(view, story, peek=True).of(...)`;
  - без хронології й без `is_core_slot(event, tracked_anywhere(view, story))`.
  Записи має лише незлита картка, на яку вказують `location_ids` після `canonical`. Злита картка має `memory: []`, бо її записи стоять під ціллю. Запис, закритий пізніше, на сторінці не з’являється (його немає в `book_claims`).
- **Р19 (форма рядка).**
  - Рядок: `{claim_id, text, category, source_scene, source_scene_id, detail, rule, mark, hidden_here, in_description}`. Поля поза §6:
    - `rule = record_rule(category, character_ids, None)` — чи робить запис деталлю саме авто-правило (потрібне для «Повернути у вказівки», Р21; клієнт не має `character_ids`);
    - `source_scene_id` — для посилання на таблицю пам’яті сцени-джерела;
    - `hidden_here` — канонічна локація картки входить у канонічний `hidden_at`;
    - `in_description` — див. Р22.
  - Джерело: `event.evidence_version_id or event.source_version_id` → `view.peek_version` → сцена. Запис зі `series_start` має `source_scene = 0` і `source_scene_id = None`. Невідоме джерело дає `None, None`.
  - Порядок: новіші першими (`source_scene` спадно, `None` останнім, за рівності — порядок `book_claims`).
  - Межа `LOCATION_MEMORY_LIMIT = 100` на картку; решта рахується в полі картки `memory_more: int`.
- **Р20 (деталь на рівні книги).**
  - `detail = record_rule(category, character_ids, mark) and not hidden_here`.
  - Сторінка не враховує доступності конкретній сцені: «Передавати далі», стан відсутнього персонажа (Р16), межі 12/2000. Тож «деталь» на сторінці означає «підходить за правилом і позначками». Чи потрапить вона в запит, вирішує сцена. Це записано в SPEC і на сайті.
  - `is_candidate(item, mark)` ядра делегує до `record_rule(item.section, item.character_ids, mark)` після відсіву `core`/`timeline`, тож правила не розійдуться (тест паритету в задачі 1).
- **Р21 (кнопки сторінки → маршрути).**
  - «Прибрати з вказівок» → `PUT …/locations/{lid}/details/{cid}` `{hidden: true}`.
  - «Позначити як деталь місця» → `PUT …/location-details/{cid}` `{mode: 'shown'}`.
  - «Повернути у вказівки»:
    - при `mark.mode == 'hidden'` (прибрано з таблиці) → `PUT …/location-details/{cid}` з `mode` = `'auto'`, якщо `row.rule`, інакше `'shown'`;
    - інакше, при `hidden_here` → `{hidden: false}`.
  - «Перенести в опис» → `POST …/to-description` через наявний `change()` сторінки з `offerInvalidation(story,'location',[row.id],[row.path],dependent)`, як збереження опису.
  - Дії з позначками відповідають `{story_revision, claim_id, mark}`, а не переліком, тож ідуть окремою функцією `markDetail(path, method, body, done)`. Вона робить PUT з `expected_revision: data.story_revision`, потім `load()` і ніколи не кладе відповідь у `data`. Наступна дія бере нову ревізію з перечитаного переліку.
- **Р22 (перенесене й змінене після перенесення).**
  - `in_description` істинне, коли `text.strip()` збігається з одним рядком опису картки (`description.split('\n')`, кожен `strip()`).
  - Рядок `hidden_here and in_description` показує «Перенесено в опис» лише з кнопкою «Повернути у вказівки», без повторного перенесення.
  - Запис, оновлений після перенесення (`update` змінює текст), уже не збігається з рядком опису. Він показується як «Прибрано з вказівок» з обома кнопками, а старий текст лишається в описі. Окремої позначки «змінено після перенесення» немає; сайт це описує.
- **Р23 (незбережений опис).** Поки картка має незбережену чернетку опису (`drafts.has(row.id)`), кнопка «Перенести в опис» вимкнена з підказкою «Спершу збережіть опис». Інакше пізніше збереження чернетки затерло б перенесений текст.
- **Р24 (таблиця пам’яті).**
  - Рядок `memory-view` отримує:
    - `place_detail: 'auto'|'shown'|'hidden'|None` (§6): `None` для хронології, слота ядра за `is_core_slot(event, tracked_anywhere(view, story))` (як `_check_record`, а не `tracked_ids` сцени, що стоїть за полем `slot`) і запису без чинної локації, інакше `mark.mode` або `'auto'`;
    - `place_detail_rule: bool = record_rule(event.category, event.character_ids, None)`;
    - `place_detail_markable: bool` — чи є `claim_id` у `book_claims`;
    - `place_detail_hidden_at: list[str]` — шляхи канонічних карток з `hidden_at`.
  - Кнопка залежить від стану (одна на рядок):
    - деталь (`shown`, або `auto` з правилом) — «Прибрати з вказівок»; надсилає `'hidden'`, якщо `place_detail_rule`, інакше `'auto'` (позначка зникає);
    - `hidden` — «Повернути у вказівки» → `'auto'`, якщо `place_detail_rule`, інакше `'shown'`;
    - не деталь (`auto` без правила) — «Позначити як деталь місця» → `'shown'`.
  - Запис, якого немає в `book_claims` (закритий пізніше), має вимкнену кнопку з причиною «Запис закрито в пізнішій сцені». Виняток — дія, що веде до `'auto'`: вона проходить без перевірки за Р10.
  - Після відповіді: `snapshot.story_revision = res.story_revision`, `row.place_detail = res.mark?.mode ?? 'auto'`, `void refresh()`, як у `kindControl`.
- **Р25 (застарілість і запущений етап).** Повідомлення після будь-якої дії з позначкою на сторінці чи в таблиці каже, що поточні чернетки сцен у цьому місці стануть застарілими (Р15). Пропозиції позначити сцени неперевіреними немає (Р11).
  Позначка під час запущеного етапу змінює `scene/location_details`, тож результат етапу не стане головою (`compare_snapshot` при публікації), як зараз при зміні опису. UI етапу не блокує; це описують сайт і SPEC.
- **Р26 (лише документація, без UI).** Тільки сайт і SPEC описують:
  - поділ після злиття: `hidden_at` канонічний на момент дії (Р12), тож деталь може знову з’явитися під відділеною карткою;
  - осиротілі позначки після перебудови пам’яті (I3): індикатора немає, бо він потребував би обходу всіх позначок книги;
  - сумісність Р2 і разовий 409 для чат-клієнтів (Р1);
  - межі 12/2000;
  - факт стає деталлю лише з позначкою.
  Скіл `draft-scene` не змінюється: він не згадує локацій, а опис інструменту в `mcp/bridge.py` уже називає `locations[].details`.
- **Р27 (багаторядковий опис).** Рендер розділу «ЛОКАЦІЇ СЦЕНИ» не змінюється. Багаторядковий опис існував і до перенесення (поле textarea), а рядки «  · у пам’яті» стоять після останнього рядка опису. Це закріплює тест задачі 1.
- **Р28 (знімок екрана).** Блок «Що знає пам’ять» не рендериться для картки з порожнім `memory`. Факти в засіві `scripts/capture_screenshots.py` не мають `location_ids`, тож `locations-desktop.png` uk/en не змінюється. Засів не розширюємо, повторного знімання немає. Якщо виконавець побачить, що знімок усе ж змінився, перезняти його має контролер командою `python scripts/capture_screenshots.py --work-dir C:/tmp/obscura-shots`, переглянувши знімок очима (нейтральний твір).
- **Р29 (переклад відмов).** Повідомлення ядра потрапляють у каталог `i18n.json` uk/en, щоб англійський інтерфейс перекладав їх через `diagnostic()`:
  - `DETAIL_UNKNOWN`, `DETAIL_NO_PLACE`, `DETAIL_TIMELINE`, `DETAIL_CORE`, `DETAIL_OTHER_PLACE`;
  - «Порожній текст деталі», «Забагато позначок деталей місця», «Невідомий режим деталі місця», «Не вказано, ховати деталь чи показувати»;
  - «Твір уже змінено. Оновіть таблицю; позначку деталі місця не збережено.»
  Ключі мають префікс `location_details.error.*`.

## Global Constraints

- Рішення ядра Р1–Р17 і інваріанти І1–І4 чинні. Периферія не змінює запиту, знімка, журналів і маршрутів запису.
- **І4.** «Прибрати з вказівок» не прибирає запису з каталогу етапу memory і з пам’яті наступних сцен; блок і таблиця так і пишуть.
- Межі: `LOCATION_MEMORY_LIMIT = 100` записів на картку (§6); `PLACE_DETAILS_PER_LOCATION = 12`, `PLACE_DETAILS_CHARS = 2000`, опис картки ≤ `DESCRIPTION_LIMIT` (2000).
- Тексти UI (§6), uk / en:
  - заголовок блоку «Що знає пам’ять» / «What memory knows»;
  - кнопки: «Прибрати з вказівок» / «Remove from guidance», «Перенести в опис» / «Move to description», «Позначити як деталь місця» / «Mark as place detail», «Повернути у вказівки» / «Return to guidance»;
  - позначки рядків: «Деталь місця» / «Place detail», «Прибрано з вказівок» / «Removed from guidance», «Перенесено в опис» / «Moved to description».
  Апостроф ’ (U+2019).
- Текст запису й шляхи вставляються лише як текст (`uiText`/`textContent`), ніколи як HTML.
- Документація українською, маркери OpenSpec англійською.
- Кожен Scenario має запис у `docs/verification/traceability.json`; перевірка — `python scripts/check_docs.py`.
- Нові pytest-тести мають `@pytest.mark.req('LOCATION-DETAILS')` і MUST стояти в `tests` трасування S04 (`check_docs.py` вимагає зв’язку кожного marker зі сценарієм його вимоги). Наявні обгортки node-тестів (`test_panel_rows` без marker, `test_memory_table_selection_conflict_and_async_save` з `req('MEMORY-ENTITIES')`) можна додавати в S04 без зміни marker: зайвий зв’язок помилкою не є.
- Пару сторінок сайту підтверджує `python scripts/check_site.py --rehash <slug>`.
- `docs/STATUS.md` не комітити.
- Playwright `*.spec.mjs` `verify.py` не запускає. Такі перевірки записуються в traceability як ручна процедура з причиною (як `manual.md#locations-panel`).
- **Windows.** Повний pytest і `scripts/verify.py` запускати з `C:/tmp/<коротка-назва>`: detached worktree на коміт із junction на `.venv` і `frontend/node_modules`. Перед `git worktree remove` прибрати junction через `cmd /c rmdir`. Поодинокі тести задач можна запускати з worktree.

## Review Focus

1. **Друга дія поспіль** на сторінці чи в таблиці не дає 409: кожна позначка зсуває ревізію твору. Тести:
   - задача 3 — node: два кліки поспіль надсилають `expected_revision` r, потім r+1;
   - задача 2 — Playwright: «Прибрати», потім «Повернути» без помилки.
2. **Незбережений опис і «Перенести в опис».** Перенесення не має затерти чернетку і не має бути затерте нею (Р23). Тест — задача 2, node `memoryRows(..., hasDraft=true)` дає `move.disabled === true`.
3. **Запис з двома картками.** «Прибрати» на одній лишає його деталлю на іншій. Тест — задача 1 `test_hidden_here_is_per_card`.
4. **Злита картка.** Записи злитої картки стоять під ціллю, а сама злита картка має `memory: []`. Тест — задача 1 `test_merged_card_records_stand_under_the_target`.
5. **Текст запису з розміткою** (`<img>`) показується як текст у блоці й у таблиці. Тести: задача 2 — Playwright (запис «Напис <img> на дверях» у засіві `?detail=true`, ручний запуск); задача 3 — фейковий DOM `memory-table.mjs`, де `innerHTML` кидає виняток (автоматично).

---

### Task 1: Записи пам’яті картки в `GET …/locations`

**Files:**
- Modify: `src/storygen/memory/place_details.py` (`record_rule`; `is_candidate` делегує)
- Create: `src/storygen/storage/location_memory.py` (рядки картки, без запису)
- Modify: `src/storygen/storage/locations.py::locations_view` (поля `memory`, `memory_more` кожної картки)
- Modify: `SPEC.MD`:
  - LOCATION-DETAILS, технічний опис «Сторінка «Локації» (дані)» за §6, Р18–Р20, Р22;
  - новий `#### Scenario: LOCATION-DETAILS-S04 — Сторінка «Локації» й таблиця пам’яті` з якорем `location-details-s04` (GIVEN/WHEN/THEN нижче; AND задач 2–3 додаються пізніше);
  - MEMORY-LOCATIONS-S07: опис `GET …/locations` згадує `memory[]` посиланням на LOCATION-DETAILS.
- Modify: `docs/verification/traceability.json` (S04)
- Test: `tests/memory/test_place_details.py` (доповнення), `tests/storage/test_location_memory.py`

**Interfaces:**
- Consumes (ядро):
  - `book_claims(view, story_id) -> dict[str, MemoryEvent]`, `entity_resolver(view, story, peek=True).of(claim_id, category, participant_ids, location_ids)`;
  - `is_core_slot`, `tracked_anywhere`, `canonical`, `LocationDetailMark`.
- Produces:
  - `record_rule(category: str, character_ids: Sequence[str], mark: LocationDetailMark | None) -> bool` у `memory/place_details.py`. Хибне для `category in {'core','timeline'}` і для `mode=='hidden'`. Істинне для `mode=='shown'`, а для `auto` — коли `category=='character_states' and not character_ids`.
  - `LOCATION_MEMORY_LIMIT = 100` і `location_memory(view, story) -> dict[str, tuple[list[dict], int]]` у `storage/location_memory.py`: канонічний ID картки → (рядки за Р19, `memory_more`). Читає лише peek-читаннями.
  - `locations_view(...)['locations'][i]` має `memory: list[dict]` і `memory_more: int`; злита картка — `[]` і `0`.

- [ ] **Step 1: Write the failing tests** (`@pytest.mark.req('LOCATION-DETAILS')`; засів — `prepared(tmp_path)` з `tests/storage/test_location_details_store.py`: стан «Один монітор», факт «Маяк видно», хронологія, слот ядра, факт без місця на картці «Дім / кухня»)

```python
# tests/memory/test_place_details.py
def test_record_rule_matches_is_candidate():
    for section in ('facts', 'character_states', 'open_threads', 'timeline', 'core'):
        for chars in ((), ('o',)):
            for mark in (None, Mark(), Mark(mode='shown'), Mark(mode='hidden')):
                assert record_rule(section, chars, mark) == is_candidate(item('x', section, 'Т', chars=chars, locs=('L',)), mark)

def test_multiline_description_keeps_details_after_its_last_line():   # Р27
    d = scene_details([item('s', 'character_states', 'Монітор', locs=('L',))], ['L'], {}, {})
    assert location_lines([('L', 'Дім', 'Тісна.\nОдин монітор')], d, 'uk') == ['— Дім: Тісна.\nОдин монітор', '  · у пам’яті: Монітор']
    # один елемент на картку з вбудованим \n (поточна поведінка), рядок деталі — після всього опису

# tests/storage/test_location_memory.py
def test_card_lists_book_records_with_its_place_newest_first_without_timeline_and_core():
    rows = card(view, kitchen)['memory']
    assert [r['text'] for r in rows] == ['Один монітор', 'Маяк видно']   # однакова сцена: порядок book_claims (Р19)
    assert {r['category'] for r in rows} == {'facts', 'character_states'}
    assert rows[0].keys() == {'claim_id', 'text', 'category', 'source_scene', 'source_scene_id', 'detail', 'rule', 'mark', 'hidden_here', 'in_description'}
    assert rows[0]['source_scene'] == 1 and rows[0]['source_scene_id'] == first.id
    assert (rows[0]['rule'], rows[1]['rule']) == (True, False)

def test_detail_flag_follows_rule_marks_and_hidden_here():
    assert by_text('Один монітор')['detail'] and not by_text('Маяк видно')['detail']
    set_detail_mark(repo, story.id, fact, 'shown', rev)              # факт стає деталлю
    set_detail_mark(repo, story.id, state, None, rev + 1, location_id=kitchen, hidden=True)
    assert by_text('Маяк видно')['detail'] and by_text('Маяк видно')['mark'] == {'mode': 'shown', 'hidden_at': []}
    assert not by_text('Один монітор')['detail'] and by_text('Один монітор')['hidden_here']

def test_hidden_here_is_per_card():
    # стан з location_ids [kitchen, yard]; hidden=True на kitchen → на kitchen detail False, на yard detail True

def test_merged_card_records_stand_under_the_target():
    # злити kitchen у house → house.memory містить записи kitchen; kitchen: memory == [] і memory_more == 0

def test_every_listed_row_accepts_its_action():   # Р18: множина == множина _check_record
    for row in card(view, kitchen)['memory']:
        if row['detail']: set_detail_mark(repo, story.id, row['claim_id'], None, rev(), location_id=kitchen, hidden=True)
        else: set_detail_mark(repo, story.id, row['claim_id'], 'shown', rev())

def test_moved_record_is_in_description_and_updated_text_is_not():   # Р22
    move_detail_to_description(repo, story.id, kitchen, state, None, rev)
    row = by_text('Один монітор'); assert row['hidden_here'] and row['in_description'] and not row['detail']
    # нова голова пам'яті сцени 1 з update того самого claim_id на «Два монітори» → hidden_here True, in_description False

def test_memory_capped_at_100_with_more_count():
    # 103 стани з локацією kitchen → len(memory) == 100, memory_more == 3, перші — з найбільшим source_scene

def test_series_start_record_has_scene_zero_and_no_link():
    # запис зі знімка series_start → source_scene == 0, source_scene_id is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/memory/test_place_details.py tests/storage/test_location_memory.py -q`
Expected: FAIL (`record_rule`, `location_memory` не визначені).

- [ ] **Step 3: Implement** `record_rule` і делегування `is_candidate`, `location_memory` і поля в `locations_view`.
  - `location_memory` один раз обходить `book_claims`. Для кожного запису отримує чинні канонічні локації, пропускає хронологію й слоти ядра і додає рядок до кожної незлитої картки серед цих локацій.
  - Тести `tests/memory/test_place_details.py`, `tests/web/test_locations_api.py`, `tests/web/test_location_details_api.py` мають пройти без змін.
  - Наявні асерти на точну форму картки в `test_locations_api` (якщо такі є) доповнюються полями `memory`/`memory_more`, а не послаблюються.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/memory/test_place_details.py tests/storage/test_location_memory.py tests/storage/test_location_details_store.py tests/web/test_locations_api.py tests/web/test_location_details_api.py -q`
Expected: PASS.

- [ ] **Step 5: SPEC і трасування.** Scenario:
  - GIVEN записи пам’яті з локацією картки різних категорій (стан без персонажів, факт, хронологія, слот ядра) і позначки автора;
  - WHEN автор відкриває сторінку «Локації»;
  - THEN картка SHALL показувати активні записи книги з цією локацією або злитими в неї картками, без хронології й слотів ядра, новіші першими, до 100, з ознакою деталі за правилом і позначками;
  - AND кожен показаний запис SHALL приймати свою дію ядра (множина записів та сама, що в `_check_record`).

  Трасування S04: `scope` (дані сторінки; UI й таблиця — задачі 2–3), `tests` — тести цієї задачі. Run: `python scripts/check_docs.py` → без помилок.

- [ ] **Step 6: Commit** — `feat(locations): записи пам’яті картки для сторінки «Локації» (LOCATION-DETAILS-S04)`.

---

### Task 2: Блок «Що знає пам’ять» на сторінці «Локації»

**Files:**
- Modify: `src/storygen/web/static/locations.js` (`memoryRows`)
- Modify: `src/storygen/web/static/locations-panel.js` (функції `memoryBlock(row)`, `markDetail(...)`; виклик у `draw()` після `description(row)`)
- Modify: `src/storygen/web/static/i18n.json` (ключі `locations.memory*` uk/en і `location_details.error.*` за Р29)
- Modify: `src/storygen/web/static/characters-page.css` або чинний CSS сторінки, лише якщо потрібен відступ блоку (клас `location-memory`)
- Modify: `tests/web/browser/server.py` (`/test-locations?detail=true`: до засіву додаються стан без персонажів «Чайник на плиті» і факт «Напис <img> на дверях» з `location_ids` першої сцени; текст нейтральний)
- Modify: `tests/web/browser/locations.spec.mjs`, `docs/verification/manual.md#locations-panel` (кількість cases і LOCATION-DETAILS-S04 у переліку)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Сторінка «Локації» (UI)» за §6, Р21–Р23, Р25; AND до S04), `docs/verification/traceability.json`
- Test: `tests/web/js/locations.mjs` (доповнення; запускає `tests/web/test_locations_ui.py::test_panel_rows`)

**Interfaces:**
- Consumes: `card.memory`, `card.memory_more` (задача 1); маршрути ядра Р11.
- Produces: `memoryRows(storyId: string, card: object, hasDraft: boolean) -> {details: Row[], hidden: Row[], others: Row[], more: number}`. Поля `Row`:
  - `{claimId, text, source: string|null, href: string|null, state: 'detail'|'moved'|'hidden'|'other', actions: Action[]}`;
  - `Action = {kind: 'hide'|'move'|'mark'|'restore', path, method, body, disabled}`;
  - `path` завжди відносно `/api/stories/{id}` (починається з `/locations/…` або `/location-details/…`), `body` без `expected_revision`. `markDetail` додає префікс `/api/stories/{id}`. Для `move` панель передає в `change()` шлях без початкового `/locations`, бо `change()` сам додає `/api/stories/{id}/locations`: `action.path.slice('/locations'.length)`;
  - `href` — `/stories/{storyId}?scene={source_scene_id}&material=memory` або `null`; `source` — номер сцени-джерела для `t('locations.memory_source',{p0})`.

  Стан і дії за Р21/Р22:
  - `detail` — `hide`, `move`;
  - `moved` (`hidden_here && in_description`) — лише `restore`;
  - `hidden` (`mark.mode=='hidden'` або `hidden_here`) — `restore`, `move`;
  - `other` — `mark`.

  `move.disabled = hasDraft` (Р23). `restore` для `mark.mode=='hidden'` надсилає `PUT /location-details/{cid}` з `mode` за Р21, інакше `PUT /locations/{lid}/details/{cid}` `{hidden:false}`.

- [ ] **Step 1: Write the failing tests**

```js
// tests/web/js/locations.mjs
const mem=(id,extra={})=>({claim_id:id,text:'Т '+id,category:'character_states',source_scene:2,source_scene_id:'s2',detail:false,rule:true,mark:null,hidden_here:false,in_description:false,...extra});
const kitchen=card('kitchen','Дім / кухня',{description:'Тісна.\nОдин монітор',memory:[
  mem('d',{detail:true}), mem('m',{hidden_here:true,in_description:true,mark:{mode:'auto',hidden_at:['kitchen']}}),
  mem('h',{mark:{mode:'hidden',hidden_at:[]}}), mem('f',{category:'facts',rule:false})],memory_more:3});
const blocks=m.memoryRows('st',kitchen,false);
assert.deepEqual([blocks.details,blocks.hidden,blocks.others].map(rs=>rs.map(r=>[r.claimId,r.state])),[[['d','detail']],[['m','moved'],['h','hidden']],[['f','other']]]);
assert.deepEqual(blocks.details[0].actions.map(a=>[a.kind,a.method,a.path,a.body]),[
  ['hide','PUT','/locations/kitchen/details/d',{hidden:true}],['move','POST','/locations/kitchen/details/d/to-description',{}]]);
assert.deepEqual(blocks.hidden[0].actions.map(a=>a.kind),['restore'],'moved: no second move');
assert.deepEqual(blocks.hidden[1].actions[0],{kind:'restore',method:'PUT',path:'/location-details/h',body:{mode:'auto'},disabled:false});
assert.deepEqual(blocks.others[0].actions[0].body,{mode:'shown'});
assert.equal(blocks.details[0].href,'/stories/st?scene=s2&material=memory');assert.equal(blocks.more,3);
assert.equal(m.memoryRows('st',kitchen,true).details[0].actions[1].disabled,true,'Р23: unsaved description');
// a record the auto rule does not take (a fact, a character's state) comes back as shown
assert.deepEqual(m.memoryRows('st',card('k','К',{memory:[mem('x',{rule:false,mark:{mode:'hidden',hidden_at:[]}})]}),false).hidden[0].actions[0].body,{mode:'shown'});
assert.deepEqual(m.memoryRows('st',card('k','К'),false),{details:[],hidden:[],others:[],more:0});
```

```js
// tests/web/browser/locations.spec.mjs (fixture ?detail=true)
test('place details: remove, return, mark a fact and move to the description',async({page,request})=>{
  // блок «Що знає пам’ять» під «Квартира Джорджа / вітальня»: «Чайник на плиті» з кнопками «Прибрати з вказівок», «Перенести в опис»;
  // «Чайник закипів» (факт) з «Позначити як деталь місця».
  // «Прибрати з вказівок» → notice про застарілі чернетки; рядок у «Прибрано з вказівок»; одразу «Повернути у вказівки» — без «Твір уже змінено».
  // «Перенести в опис» → підтвердження змін залежних сцен (offerInvalidation) → опис картки закінчується рядком «Чайник на плиті»,
  //   рядок має «Перенесено в опис» і немає кнопки «Перенести в опис».
  // Незбережений текст в описі → «Перенести в опис» disabled. Рядок «Напис <img> на дверях» має саме цей текст (toContainText), елемента img у блоці немає.
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/web/test_locations_ui.py::test_panel_rows -q`
Expected: FAIL (`memoryRows` не визначено).

- [ ] **Step 3: Implement**
  - `memoryRows` у `locations.js`.
  - `memoryBlock(row)` у `locations-panel.js`:
    - елемент `<details class="location-memory">` з `summary` «Що знає пам’ять (N)»; відкритий, якщо є деталі;
    - не рендериться при порожньому `memory` (Р28);
    - три групи рядків (`detail`, далі `hidden`, далі `other`); кожен рядок — текст, посилання на сцену-джерело й кнопки;
    - `memory_more > 0` → рядок `t('locations.memory_more',{p0})`.
  - `markDetail(path, method, body, done)`:
    - перевіряє `busy` і `epoch++`;
    - викликає `api('/api/stories/'+storyId+path, json(method, {...body, expected_revision: data.story_revision}))`;
    - показує `notice(msg(done))` і `await load()`;
    - при помилці — `notice(diagnostic(e.message),'error')` і `await load()`.
  - `move` іде через `change(action.path.slice('/locations'.length),'POST',{},'location_details.moved',{ids:[row.id],names:[row.path]})`; запит іде на `/api/stories/{id}/locations/{lid}/details/{cid}/to-description`.
  - Нові ключі `i18n.json` (uk / en):
    - `locations.memory`: «Що знає пам’ять ({p0})» / «What memory knows ({p0})»;
    - `locations.memory_source`: «сцена {p0}» / «scene {p0}»;
    - `locations.memory_more`: «…ще {p0} записів» / «…{p0} more records»;
    - `location_details.detail` / `.hidden` / `.moved_label`: тексти з Global Constraints;
    - `location_details.hide` / `.move` / `.mark` / `.restore`: кнопки з Global Constraints;
    - `location_details.move_draft`: «Спершу збережіть опис» / «Save the description first»;
    - `location_details.saved`: «Позначку збережено. Поточні чернетки сцен у цьому місці стануть застарілими.» / «Mark saved. Current drafts of scenes in this place become stale.»;
    - `location_details.moved`: «Перенесено в опис.» / «Moved to the description.»;
    - відмови за Р29.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/web/test_locations_ui.py -q`
Expected: PASS (зокрема наявні перевірки текстів uk/en).

Ручний Playwright: з теки `frontend` запустити `npx playwright test ../tests/web/browser/locations.spec.mjs` (як у `manual.md#locations-panel`).
Expected: усі cases зелені на desktop і mobile.

- [ ] **Step 5: SPEC і трасування.** До S04 додати:
  - AND кнопки блоку SHALL викликати API позначок ядра, а наступна дія SHALL іти з перечитаною ревізією без 409;
  - AND перенесений запис SHALL не пропонувати перенесення вдруге, а незбережений опис SHALL вимикати перенесення.

  У трасування S04 додати `tests/web/test_locations_ui.py::test_panel_rows` і `"manual": {"procedure": "docs/verification/manual.md#locations-panel", "reason": "Дії блоку в браузері перевіряє Playwright locations.spec.mjs, якого verify.py не запускає."}`. Run: `python scripts/check_docs.py`.

- [ ] **Step 6: Commit** — `feat(locations): блок «Що знає пам’ять» на сторінці «Локації» (LOCATION-DETAILS-S04)`.

---

### Task 3: Позначка деталі місця в таблиці пам’яті

**Files:**
- Modify: `src/storygen/memory/forwarding.py::memory_view_from_view` (поля Р24 у кожному рядку; `book_claims` один раз на виклик)
- Modify: `src/storygen/web/static/memory-table.js` (чиста `placeDetailAction(row)`, експортована; кнопка під рядком «Локації: …»)
- Modify: `src/storygen/web/static/i18n.json` (`memory.place_detail_closed`: «Запис закрито в пізнішій сцені» / «The record is closed in a later scene»; `memory.place_detail_hidden_at`: «Прибрано на сторінці «Локації»: {p0}» / «Removed on the Locations page: {p0}»)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Таблиця пам’яті» за §6, Р24; AND до S04), `docs/verification/traceability.json`
- Test: `tests/storage/test_location_memory.py` (доповнення: memory-view), `tests/web/js/memory-table.mjs` (доповнення; запускає `tests/web/test_memory_table_ui.py::test_memory_table_selection_conflict_and_async_save`)

**Interfaces:**
- Consumes: `record_rule` (задача 1), `book_claims`, `is_core_slot`, `tracked_anywhere`; маршрут `PUT /api/stories/{id}/location-details/{claim_id}` → `{story_revision, claim_id, mark}`.
- Produces:
  - Рядок `memory-view` має `place_detail`, `place_detail_rule`, `place_detail_markable`, `place_detail_hidden_at` (Р24).
  - `placeDetailAction(row) -> {label: string, mode: 'auto'|'shown'|'hidden', disabled: boolean, detail: boolean} | null` у `memory-table.js`:
    - `null`, коли `row.place_detail == null`;
    - `detail` — чи показувати позначку «Деталь місця»;
    - `disabled = !row.place_detail_markable && mode !== 'auto'`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/storage/test_location_memory.py
def test_memory_view_rows_carry_place_detail():
    rows = {r['text']: r for r in memory_view(repo, first.id)['rows']}
    assert (rows['Один монітор']['place_detail'], rows['Один монітор']['place_detail_rule']) == ('auto', True)
    assert (rows['Маяк видно']['place_detail'], rows['Маяк видно']['place_detail_rule']) == ('auto', False)
    assert rows['Настав вечір']['place_detail'] is None and rows['Юлія в синьому']['place_detail'] is None
    assert rows['Без місця']['place_detail'] is None and rows['Один монітор']['place_detail_markable'] is True
    set_detail_mark(repo, story.id, state, None, rev, location_id=kitchen, hidden=True)
    assert memory_view_row(state)['place_detail_hidden_at'] == ['Дім / кухня']

def test_slot_of_a_character_tracked_in_another_scene_has_no_place_detail():
    # персонаж j відстежується лише в сцені 2; у memory-view сцени 1 його слот із локацією може мати slot False (tracked_ids сцени),
    # але place_detail is None, бо set_detail_mark(..., 'shown') для нього дає ValueError(DETAIL_CORE)

def test_record_closed_later_is_not_markable_from_an_earlier_scene():
    # сцена 2 retire стану сцени 1 → у memory-view сцени 1 рядок стану: place_detail_markable is False;
    # set_detail_mark(..., 'hidden') дає ValueError(DETAIL_UNKNOWN), а 'auto' проходить (Р10)
```

```js
// tests/web/js/memory-table.mjs (до response.rows додати рядки з полями Р24; api записує кожен PUT)
assert.deepEqual(placeDetailAction({place_detail:'auto',place_detail_rule:true,place_detail_markable:true}),{label:'location_details.hide',mode:'hidden',disabled:false,detail:true});
assert.deepEqual(placeDetailAction({place_detail:'shown',place_detail_rule:false,place_detail_markable:true}),{label:'location_details.hide',mode:'auto',disabled:false,detail:true});
assert.deepEqual(placeDetailAction({place_detail:'hidden',place_detail_rule:false,place_detail_markable:true}),{label:'location_details.restore',mode:'shown',disabled:false,detail:false});
assert.deepEqual(placeDetailAction({place_detail:'auto',place_detail_rule:false,place_detail_markable:false}),{label:'location_details.mark',mode:'shown',disabled:true,detail:false});
assert.equal(placeDetailAction({place_detail:null}),null);
// клік «Прибрати з вказівок», потім одразу «Повернути у вказівки» на тому самому рядку:
// перший PUT має expected_revision 7, другий — 8 (відповідь {story_revision:8,...}); refresh викликано двічі; «<img>» у тексті — textContent
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/storage/test_location_memory.py -k "memory_view or closed_later or tracked_in_another" -q`, потім `python -m pytest tests/web/test_memory_table_ui.py -q`
Expected: обидва FAIL.

- [ ] **Step 3: Implement**
  - Поля в `memory_view_from_view`:
    - `place_detail = None`, якщо хронологія, `is_core_slot(event, tracked_anywhere(view, story))` (як `_check_record`; обчислити один раз) або порожні чинні `e.location_ids`; інакше `story.location_detail_marks.get(claim_id).mode` або `'auto'`;
    - `place_detail_rule = record_rule(event.category, event.character_ids, None)` (не переписувати умову вручну, Р20);
    - `place_detail_markable = claim_id in book_claims(view, story.id)`;
    - `place_detail_hidden_at` — `places(mark.hidden_at)`.
  - У `memory-table.js` під рядком «Локації: …» для `placeDetailAction(row)`:
    - позначка «Деталь місця» (`hint`) при `detail`;
    - рядок `place_detail_hidden_at`, якщо він непорожній;
    - кнопка (`secondary`), вимкнена при `disabled`, з `title` = `memory.place_detail_closed`.
  - Клік поводиться як `kindControl`: власний прапорець `detailBusy`, PUT `/api/stories/${snapshot.scene.story_id}/location-details/${row.claim_id}` з `{mode, expected_revision: snapshot.story_revision}`, далі оновлення за Р24 і `notice(t('location_details.saved'))`. Помилка → `notice`, `load()`.
  - `storyMoved` у `update()` враховує `detailBusy` так само, як `kindBusy`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/storage/test_location_memory.py tests/web/test_memory_table_ui.py tests/memory -q`
Expected: PASS.

- [ ] **Step 5: SPEC і трасування.** До S04 додати AND: таблиця пам’яті SHALL показувати `place_detail` лише для записів із чинною локацією (не хронологія, не слот ядра) і SHALL блокувати позначку запису, закритого в пізнішій сцені, крім повернення до `auto`. Додати тести задачі в трасування S04. Run: `python scripts/check_docs.py`.

- [ ] **Step 6: Commit** — `feat(memory): позначка деталі місця в таблиці пам’яті (LOCATION-DETAILS-S04)`.

---

### Task 4: Сайт uk/en

**Files:**
- Modify: `docs/site/uk/memory.md`, `docs/site/en/memory.md` (підрозділ «Деталі місця» / «Place details» після переліку дій сторінки «Локації», перед «Підсумки хронології»)
- Modify: `docs/site/uk/mcp.md`, `docs/site/en/mcp.md` (пункт «контекст сцени» і «Обмеження»)
- Modify: `docs/site/site.json` лише через `--rehash`

**Interfaces:**
- Consumes: тексти UI (Global Constraints, задачі 2–3), Р1, Р2, Р15, Р20, Р22, Р25, Р26.

- [ ] **Step 1: `memory.md` uk** — підрозділ «Деталі місця». Факти, які він повідомляє:
  - що стає деталлю: стан без персонажів з місцем — сам; факт, лінія чи стан персонажа — після «Позначити як деталь місця»; хронологію й одяг/вигляд персонажа позначити не можна;
  - деталь іде в brief, чернетку, редактуру й переписування рядком «у пам’яті: …» під описом місця, а не в розділі пам’яті; до 12 на місце й 2000 знаків на сцену, решта — «…ще N»;
  - позначка «деталь» на сторінці означає «підходить», а чи потрапить вона в сцену, вирішують «Передавати далі» й межі (Р20);
  - «Прибрати з вказівок» діє на цьому місці; у таблиці пам’яті — на всіх місцях; запис лишається в пам’яті (І4);
  - «Перенести в опис» дописує текст рядком в опис; якщо пам’ять потім змінить запис, старий текст лишиться в описі, а запис стоятиме як «Прибрано з вказівок» (Р22);
  - кожна позначка робить застарілими поточні чернетки сцен у цьому місці; позначка під час запущеного етапу не дасть результату стати поточним (Р25);
  - після поділу злитої картки прибрана деталь може знову з’явитися під відділеною карткою (Р26);
  - коли пам’ять сцени будують наново, модель може сформулювати запис інакше, і позначка до нього вже не застосується: перевірте сторінку «Локації» (I3);
  - книгу з позначками чи з новими версіями сцен у місцях старіша Obscura не відкриє; повернення — лише з резервної копії (Р2).

- [ ] **Step 2: `mcp.md` uk.**
  - До «контекст сцени»: «локації сцени з описами й деталями з пам’яті (`locations[].details`)».
  - До «Обмеження»: після оновлення Obscura перше збереження чернетки сцени з місцями може один раз отримати «Контекст сцени змінився — прочитайте його знову» (Р1); зміна позначок деталей теж змінює контекст.

- [ ] **Step 3: en-версії обох сторінок** з тим самим змістом і тими самими назвами кнопок, що в `i18n.json` en.

- [ ] **Step 4: Підтвердити пари й перевірити документацію**

Run: `python scripts/check_site.py --rehash memory`, `python scripts/check_site.py --rehash mcp`, `python scripts/check_docs.py`, `python -m pytest tests/test_docs_site.py -q`
Expected: без помилок. Знімки не змінюються (Р28).

- [ ] **Step 5: Commit** — `docs(site): деталі місця на сторінці «Локації» й у MCP`. У тілі: «Оновлено memory і mcp, uk і en; знімки без змін (Р28); скіл draft-scene без змін (Р26)».

---

### Task 5: Остаточна SPEC і повна перевірка

**Files:**
- Modify: `SPEC.MD` (LOCATION-DETAILS)
- Modify: `docs/verification/traceability.json` (лише якщо `scope` S04 треба уточнити)

- [ ] **Step 1: SPEC.**
  - Рядок «Технічний опис (дизайн …, ядро PR 1: …; інтерфейс і сайт — периферія цього PR)»: замість «периферія» назвати сторінку «Локації», таблицю пам’яті й сайт як частини вимоги.
  - «Відомі обмеження»: вилучити речення «Інтерфейс (сторінка «Локації», таблиця пам’яті) не підключено…». Додати:
    - деталь на сторінці — рівень книги (Р20);
    - поділ після злиття (Р26);
    - позначка під час етапу (Р25);
    - змінений після перенесення запис (Р22);
    - осиротілі позначки без індикатора (Р26, доповнює наявне речення I3).
  - Дефект, усунений периферією: «інтерфейс не підключено». Його не лишати чинним фактом.

Run: `python scripts/check_docs.py` → без помилок.

- [ ] **Step 2: Commit** — `docs(spec): LOCATION-DETAILS — інтерфейс підключено, межі`.

- [ ] **Step 3: Повна перевірка з короткого шляху** (після хвилі виправлень ядра, на голові гілки)

```powershell
git worktree add --detach C:/tmp/locp HEAD
cmd /c mklink /J C:\tmp\locp\.venv C:\Projects\text-generator\.venv
cmd /c mklink /J C:\tmp\locp\frontend\node_modules C:\Projects\text-generator\frontend\node_modules
cd C:/tmp/locp; .venv/Scripts/python scripts/verify.py
```

Expected: звіт без failed/errors. Коміт і числа passed/failed/errors/skipped записати для опису PR. `docs/STATUS.md` не комітити. Потім виконати `cmd /c rmdir C:\tmp\locp\.venv`, `cmd /c rmdir C:\tmp\locp\frontend\node_modules` і `git worktree remove C:/tmp/locp`.

Playwright `locations.spec.mjs` (ручна процедура S04) запустити окремо й результат записати для PR.

## Відповідність знахідкам «For the periphery plan»

| Знахідка | Де закрито |
|---|---|
| Кожна позначка зсуває ревізію; сторінка й таблиця мають оновлювати ревізію | Р21 (`markDetail` → `load()`), Р24 (`snapshot.story_revision`); Review Focus 1; тести задач 2, 3 |
| Позначка під час запущеного етапу → результат не стає головою | Р25: сайт (задача 4), SPEC (задача 5) |
| Р15: «Прибрати» застарює поточні чернетки; UI має сказати, сайт мусить | Р25: повідомлення `location_details.saved` (задачі 2, 3), сайт (задача 4) |
| Запис, закритий пізніше → 400 з таблиці ранньої сцени | Р24 `place_detail_markable`, вимкнена кнопка з причиною; тест задачі 3 |
| Повторне перенесення дублює текст | Р22: стан `moved` без кнопки перенесення; тести задач 1, 2 |
| Запис оновлено після перенесення | Р22: показ як «Прибрано з вказівок», сайт (задача 4) |
| Перебудована пам’ять осиротить позначки | Р26: сайт (задача 4), SPEC (задача 5), без індикатора |
| Поділ після злиття повертає деталь | Р26: сайт, SPEC |
| Багаторядковий опис після перенесення | Р27: рендер без змін, тест задачі 1 |
| Документація: Р2, разовий 409 (Р1), межі 12/2000, факт потребує `shown`, MCP `details` / скіл | Задача 4; Р26 (скіл без змін, `bridge.py` уже має `locations[].details`) |
| SPEC: S04 + трасування; рядок «Відомі обмеження» про непідключений UI | Задачі 1–3 (S04 наростає), задача 5 |

## Self-review

- **Покриття спеки.**
  - §6 `GET …/locations` → задача 1;
  - блок під карткою → задача 2;
  - таблиця → задача 3;
  - сайт (§10, розділ власника) → задача 4;
  - S04 → задачі 1–3;
  - «Відомі обмеження» → задача 5.
  - Розділ власника «Застарілість» → Р25 і сайт. «Стара пам’ять» і «Незворотно» → сайт (задача 4).
- **Узгодженість типів.**
  - `record_rule` (задача 1) використовують задачі 1 і 3.
  - Поля рядка Р19 — ті самі в задачі 1 (Python) і задачі 2 (`mem()` у node-тесті).
  - Поля Р24 — ті самі в задачі 3 (Python і JS).
  - `location_memory` (сховище) ≠ `memoryRows` (клієнт) ≠ `memoryBlock` (DOM): імена розведені навмисно.
- **Межі.** Маршрути, журнали, запит і знімок не змінюються, тож І1–І4 тримаються тестами ядра без змін.
- **Пропорція.** Код подано лише сигнатурами й асертами; тексти UI фіксовано, бо їх задає §6.
