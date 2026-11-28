# Деталі місця, ядро: план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Обстановка місця з пам'яті (стан без персонажів з локацією або запис, позначений автором) доходить до brief, draft, повного edit, rewrite і MCP writing-context рядками «у пам’яті: …» під описом локації. Ці рядки не дублюються в розділі пам'яті, а автор керує ними позначками через API.

**Architecture:**
- **Чисте правило** (`memory/place_details.py`, без IO) отримує рядки проєкції `memory_items` із чинними локаціями (`EntityResolver`, накладка MEMORY-ENTITIES) і позначки твору. Воно повертає `SceneDetails`: деталі кожної показаної локації в межах лімітів, пропущені деталі й значення селектора.
- **Шар сховища** (`storage/location_details.py`) обчислює `SceneDetails` для сцени з одного view лише peek-читаннями. Цю функцію спільно викликають запит, MCP і селектор знімка, тож вони не можуть розійтися. Тут же CAS позначок і перенесення в опис.
- **Запит** лише додає параметри: `memory_items`/`project_memory(exclude_claim_ids=…)`, `memory_projection(place_details=…)`. Структура функцій не змінюється. Розділ «ЛОКАЦІЇ СЦЕНИ» лишається на своєму місці й заповнюється після обчислення проєкції.

**Tech Stack:** Python 3.12, pydantic, FastAPI, SQLite (без міграції), pytest.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-28-location-details-design.md` (затверджено 28.11.2026). Цей план покриває §2–§5, §7 (текст ручної процедури) і §8. Розділ §6 (сторінка «Локації», таблиця пам'яті) і сайт uk/en належать плану периферії. Його пишуть після наскрізного рев'ю ядра, у тому самому PR.

## Поділ (pr-slicing)

Один PR `claude/location-details-impl` → `main` із двома планами (§10 спеки):

| План | Що | Задачі |
|---|---|---|
| **Ядро (цей)** | правило, позначки й API, вказівки в запиті та MCP, вилучення з пам'яті й відбору, селектор знімка, інструкція етапу memory, LOCATION-DETAILS S01–S03 | Task 1–5 |
| Периферія (пізніше) | `GET …/locations` з `memory[]`, блок «Що знає пам'ять», `place_detail` у `memory-view` і перемикач у таблиці, сайт uk/en (`memory.md`, `mcp.md` — поле `details`), S04 | — |

Окремого рефакторингу немає. Функції `memory_items`, `project_memory`, `memory_projection` і `location_selectors` отримують нові параметри зі старими значеннями за замовчуванням, і наявні тести проходять без змін. Розділ «ЛОКАЦІЇ СЦЕНИ» не переноситься: його індекс запам'ятовується, а текст записується після проєкції, як `memory_index`. Так порядок відмов (`add()` застарілих матеріалів, потім `journal_before`) лишається тим самим.

Користувацька документація: ядро не змінює UI. Нове поле MCP `details` і дії на сторінці описує сайт у плані периферії того самого PR. Кожен коміт ядра пише в тілі: «Сайт uk/en — план периферії цього PR (§6); ядро UI не змінює».

## Рішення, ухвалені в плані (без питань власнику)

- **Р1 (І1 і порожній селектор).** Рев'ю спеки (знахідка 2) вимагає писати `scene/location_details` для кожної сцени з показаними локаціями, зокрема порожнім значенням. Знімок чернетки MCP (`_manual_snapshot(..., day_selectors=True)`, scope `draft`) входить у `context_fingerprint`. Тому І1 для знімка й відбитка MCP діє для **сцени без локацій**. Для сцени з локаціями без деталей текст запиту й вміст MCP ті самі, а знімок отримує `location_details: {}`, тож відбиток MCP після оновлення зміниться один раз (клієнт отримає 409 і перечитає). Закріплює тест Task 4.
- **Р2 (сумісність).** `DependencySelector` старішої Obscura не знає поля `location_details` і відхиляє його. Тому нові версії brief/draft/edit/rewrite сцен з локаціями нечитні для старішої Obscura, навіть без позначок. Так само було з кожним новим селектором. Рядок сумісності в SPEC розширюється: «повернення — лише з резервної копії».
- **Р3 (Ревізор).** `audit_context._previous_memory` теж викликає `memory_projection`, але розділу локацій не має. Вилучення вмикає лише `place_details=True`, і передають його тільки `build_context` і `writing_context`. Текст пам'яті для Ревізора лишається байт у байт тим самим, деталь у ньому є.
- **Р4 (речення етапу memory).** Для flashback і світової біблії межі v4 мають `mutable.character_states == []` і додають лише факти. Тому речення §5 стоїть окремою міткою `place_setting_rule` у тому самому рядку заголовка `allowed_location_ids` (через пробіл), і лише коли `flashback` (разом із біблією) хибне. Текст речення дослівно за §5.
- **Р5 (одна локація на деталь).** Деталь, що підходить під кілька показаних локацій, показується один раз: під найконкретнішою придатною, тобто останньою в порядку `scene_cards` (предки першими). Придатна локація — та, що є серед чинних канонічних `location_ids` запису і не входить у канонічний `hidden_at`.
- **Р6 (межі).**
  - У межах локації деталі йдуть новішими першими: `source_scene` спадно, `None` — найстаріша, а за рівності пізніша в `memory_items` іде першою.
  - Кожна локація показує не більше `PLACE_DETAILS_PER_LOCATION = 12` деталей.
  - Бюджет `PLACE_DETAILS_CHARS = 2000` рахує лише `len(text)` деталей. Він проходить локації від найконкретнішої до предків. Перша деталь, що не вміщається, закінчує свою локацію (решту її деталей пропущено), і обхід іде до наступної локації із залишком бюджету.
  - Пропущені деталі (`omitted`) лишаються в розділі пам'яті й серед кандидатів відбору (І3). Під локацією з `omitted > 0` стоїть рядок `place_details_more`.
- **Р7 (значення селектора).** `DependencySelector.expected` має тип `str | int | bool | list[str] | dict[str,str] | None` (strict), тож вкладених списків немає. Значення — `dict[str,str]`: `{claim_id: json.dumps([location_id, text], ensure_ascii=False, separators=(',',':'))}` для показаних деталей, як `selector_text` у `memory_entities`. Це пари (`claim_id`, текст) зі спеки, доповнені локацією, тож перенесення деталі між локаціями через `hidden_at` теж помітне. Тип селектора не розширюється. Значення `{}` означає сцену з показаними локаціями без деталей. Рядок «…ще N» у селектор не входить.
- **Р8 (текст деталі).** `text = item.line` без префікса `'— '`, тобто з позначкою «читач не знає», як у пам'яті. Перенесення в опис за замовчуванням бере чистий `event.text`.
- **Р9 (мітки).** Апостроф ’ (U+2019), як у всіх мітках пам'яті:
  - `place_detail`: uk `'  · у пам’яті: {text}'`, en `'  · in memory: {text}'`;
  - `place_details_more`: uk `'  · …ще {count} (сторінка «Локації»)'`, en `'  · …{count} more (Locations page)'`.
- **Р10 (зняття позначки).** Перехід до `mode='auto'` без `location_id` або `hidden=False` не перевіряє запис. Так прибирається позначка зниклого запису, як `update_memory_kind(kind=None)`. Встановлення `shown`/`hidden` чи `hidden=True` перевіряє запис за §3.
- **Р11 (відповіді API).**
  - `PUT …/location-details/{claim_id}` і `PUT …/locations/{lid}/details/{claim_id}` повертають `{story_revision, claim_id, mark}` (`mark` — dict або `null`). `dependent_scene_ids` немає: позначка не є зміною картки чи локації для правила (г).
  - `POST …/to-description` іде дією через `change_locations`. Відповідь: `locations_view` + `dependent_scene_ids`, як у збереження опису.
- **Р12 (канонізація).** `hidden_at` зберігає канонічний ID на момент дії, а читається через `canonical(merged, …)`. Тому пізніше злиття не повертає деталь.
- **Р13 (метрики).** `memory_metrics['place_details'] = {'shown': n, 'omitted': m}` пишеться лише при `n + m > 0`.
- **Р14 (MCP).** `locations[i].details` — список текстів показаних деталей, лише непорожній. Пропущені деталі є в полі `memory`.
- **Р15 (поточна голова чернетки).** `_head_link` не має `draft`, тож поточна чернетка порівнюється знімком. Позначка застарює її так само, як сьогодні опис (`location_context`). Поточні brief, проза й пам'ять ідуть через зв'язки (VALID-LINKS) і не застарюють.
- **Р16 (доступні записи).** «Доступні сцені» — це вихід `memory_items` з тими самими аргументами, що в `memory_projection`. Стан відсутнього персонажа з локацією лише з накладки туди не потрапляє (Р3 MEMORY-ENTITIES), тож деталлю не є. Простий flashback не має пам'яті й деталей, а повний flashback бере `present_only_journal`.
- **Р17.** Текст ручної процедури S03 входить у ядро (Task 5), бо перевіряє лише ядро. S04 і його трасування — у периферії.

## Global Constraints

- **І1.** «Сцена без деталей має той самий запит, знімок і відбиток MCP, що й до зміни» (дослівно, §8). Для знімка й відбитка MCP діє уточнення Р1: дослівно це тримається для сцени без показаних локацій, а для запиту — для будь-якої сцени без деталей.
- **І2.** Позначки не змінюють журналів, текстів і `claim_id`.
- **І3.** Деталь стоїть або у вказівках, або в розділі пам'яті, але не там і там водночас.
- **І4.** «Прибрати з вказівок» не прибирає запису з каталогу етапу memory і з пам'яті наступних сцен.
- Межі: `PLACE_DETAILS_PER_LOCATION = 12`, `PLACE_DETAILS_CHARS = 2000`, `Story.location_detail_marks` — до 10 000 записів, опис картки — до `DESCRIPTION_LIMIT` (2000).
- **Без міграції SQLite.** Payload без `location_detail_marks` читається з порожнім словником, порожній не пишеться (`exclude_if`). Непорожній робить книгу нечитною для старішої Obscura (`extra="forbid"`), і так само нові знімки з селектором `location_details` (Р2). Повернення — лише з резервної копії.
- Вбудовані промпти й контракт `/4` не змінюються. Запит memory сцени без локацій, flashback і біблії — байт у байт як раніше.
- Хронологію й слоти ядра (`is_core_slot` з `tracked_anywhere`) позначити не можна.
- Документація українською, маркери OpenSpec англійською. Кожен Scenario має запис у `docs/verification/traceability.json`, перевірка — `python scripts/check_docs.py`.
- **Windows.** Повний pytest і `scripts/verify.py` запускати з `C:/tmp/<коротка-назва>`: detached worktree на коміт із junction на `.venv` і `frontend/node_modules`. Перед `git worktree remove` прибрати junction через `cmd /c rmdir`. Поодинокі тести задач можна запускати з worktree.

## Review Focus

1. **Запис із двома показаними локаціями** (предок і нащадок або дві сусідні) показується один раз під найконкретнішою. Після `hidden_at` нащадка він переходить до предка. Тест — Task 1 `test_multi_location_record_shows_once_under_the_most_specific`.
2. **Злита картка.** Деталь картки, злитої в ціль, стоїть під ціллю, а `hidden_at` зі старим ID ховає її й після злиття. Тест — Task 1 `test_merged_card_detail_goes_under_the_target_and_old_hidden_at_still_hides`.
3. **Дуже довга деталь** (> 2000 символів) не потрапляє у вказівки, лишається в розділі пам'яті й дає рядок «…ще 1». Тест — Task 3 `test_over_budget_detail_stays_in_memory_and_counts_as_more`.
4. **Позначка запису, якого вже немає** (закритий стан, сцена в кошику) не ламає читання й нічого не показує. Зняття позначки проходить без перевірки запису. Тест — Task 2 `test_mark_of_a_vanished_record_is_inert_and_can_be_removed`.
5. **Перша сцена з локаціями без попередньої пам'яті** має той самий розділ «ЛОКАЦІЇ СЦЕНИ» без рядків «у пам’яті», а селектор має значення `{}`. Нечитна попередня пам'ять дає `{}` без винятку. Тест — Task 4 `test_first_scene_and_unreadable_memory_give_empty_details`.

---

### Task 1: Позначки в домені та чисте правило деталі

**Files:**
- Modify: `src/storygen/domain.py` (`LocationDetailMark`, `Story.location_detail_marks` після `memory_entities`)
- Create: `src/storygen/memory/place_details.py`
- Modify: `src/storygen/generation/context_labels.py` (`place_detail`, `place_details_more` за Р9)
- Modify: `SPEC.MD` (нова `### Requirement: LOCATION-DETAILS — Деталі місця з пам'яті` з якорем `location-details` після MEMORY-ENTITIES, перед MEMORY-SUMMARY; рядок у змісті поряд з MEMORY-ENTITIES; технічний опис «Визначення» за §2, Р5, Р6, Р8 і «Позначки (домен)» за §3; Scenario S01), `docs/verification/traceability.json`
- Test: `tests/memory/test_place_details.py`

**Interfaces:**
- Produces:
  - `LocationDetailMark(DomainModel)`: `mode: Literal['auto','shown','hidden'] = 'auto'`, `hidden_at: list[str] = Field(default_factory=list, max_length=500)`. Валідатор: ID непорожні, ≤ 64, без повторів, інакше «Некоректна позначка деталі місця».
  - `Story.location_detail_marks: dict[str, LocationDetailMark] = Field(default_factory=dict, max_length=10000, exclude_if=lambda v: not v)`.
  - `PLACE_DETAILS_PER_LOCATION = 12`, `PLACE_DETAILS_CHARS = 2000`.
  - `@dataclass(frozen=True) PlaceDetail(claim_id: str, location_id: str, text: str, source_scene: int | None)`.
  - `@dataclass(frozen=True) SceneDetails(shown: Mapping[str, tuple[PlaceDetail, ...]], omitted: Mapping[str, int])` з такими членами:
    - `claim_ids -> frozenset[str]` (лише показані);
    - `selector_value() -> dict[str, str]` (Р7);
    - `metrics() -> dict | None` (Р13);
    - `EMPTY = SceneDetails({}, {})`.
  - `is_candidate(item: MemoryItem, mark: LocationDetailMark | None) -> bool`. Повертає False для `section in {'core','timeline'}` і для `mode=='hidden'`. Повертає True для `mode=='shown'`, а для `auto` — коли `section=='character_states' and not item.character_ids`.
  - `scene_details(items: Sequence[MemoryItem], shown_ids: Sequence[str], marks: Mapping[str, LocationDetailMark], merged: Mapping[str, str | None]) -> SceneDetails`. `items` уже з чинними канонічними `location_ids` (`EntityResolver.items`), а `shown_ids` — це `scene_cards`.
  - `location_lines(rows: Sequence[tuple[str, str, str]], details: SceneDetails, language: str) -> list[str]`, де `rows` — `(location_id, path, description)`. Повертає рядки розділу: `'— '+path+(': '+desc if desc else '')`, під ним `place_detail` кожної показаної деталі, потім `place_details_more`, якщо `omitted > 0`.

- [ ] **Step 1: Write the failing tests** (кожна функція має `@pytest.mark.req('LOCATION-DETAILS')`; помічник `item(cid, section, text, chars=(), locs=(), scene=None)` будує `MemoryItem` з `line='— '+text`)

```python
def test_auto_rule_takes_only_states_without_characters():
    assert is_candidate(item('s', 'character_states', 'Один монітор', locs=('L',)), None)
    assert not is_candidate(item('p', 'character_states', 'Олег сидить', chars=('o',), locs=('L',)), None)
    assert not is_candidate(item('f', 'facts', 'Маяк видно', locs=('L',)), None)

def test_shown_mark_admits_facts_and_hidden_or_timeline_or_core_never():
    assert is_candidate(item('f', 'facts', 'Маяк видно', locs=('L',)), Mark(mode='shown'))
    assert not is_candidate(item('s', 'character_states', 'Монітор', locs=('L',)), Mark(mode='hidden'))
    assert not is_candidate(item('t', 'timeline', 'Прийшли', locs=('L',)), Mark(mode='shown'))
    assert not is_candidate(item('c', 'core', 'Одяг', locs=('L',)), Mark(mode='shown'))

def test_record_without_a_shown_location_is_not_a_detail():
    d = scene_details([item('s', 'character_states', 'Монітор', locs=('X',))], ['L'], {}, {})
    assert d == SceneDetails.EMPTY and d.metrics() is None and d.selector_value() == {}

def test_multi_location_record_shows_once_under_the_most_specific():
    rec = item('s', 'character_states', 'Дим', locs=('A', 'AB'))
    assert [p.location_id for ps in scene_details([rec], ['A', 'AB'], {}, {}).shown.values() for p in ps] == ['AB']
    moved = scene_details([rec], ['A', 'AB'], {'s': Mark(hidden_at=['AB'])}, {})
    assert list(moved.shown) == ['A']

def test_merged_card_detail_goes_under_the_target_and_old_hidden_at_still_hides():
    # items уже канонізовані резолвером: локація 'new'; hidden_at зі старим 'old', merged {'old': 'new'}
    rec = item('s', 'character_states', 'Дим', locs=('new',))
    assert list(scene_details([rec], ['new'], {}, {'old': 'new'}).shown) == ['new']
    assert scene_details([rec], ['new'], {'s': Mark(hidden_at=['old'])}, {'old': 'new'}).shown == {}

def test_newest_first_twelve_per_location_and_more_count():
    recs = [item(f's{i}', 'character_states', f'Річ {i}', locs=('L',), scene=i) for i in range(14)]
    d = scene_details(recs, ['L'], {}, {})
    assert [p.claim_id for p in d.shown['L']][:2] == ['s13', 's12'] and len(d.shown['L']) == 12
    assert d.omitted == {'L': 2} and d.metrics() == {'shown': 12, 'omitted': 2}

def test_char_budget_walks_from_the_most_specific_location():
    # 'AB' має деталь 1500 символів, 'A' — дві по 400: показано AB і одну з A, omitted {'A': 1}

def test_lines_render_under_the_path_in_both_languages():
    # location_lines([('L','Дім / кухня','Тісна.')], d, 'uk') == ['— Дім / кухня: Тісна.', '  · у пам’яті: Один монітор']
    # en: '  · in memory: …' і '  · …2 more (Locations page)'

def test_story_without_marks_keeps_its_payload_and_mark_rejects_duplicates():
    # 'location_detail_marks' not in Story(...).model_dump_json(); LocationDetailMark(hidden_at=['a','a']) → ValidationError
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/memory/test_place_details.py -q`
Expected: FAIL (`ModuleNotFoundError: storygen.memory.place_details`).

- [ ] **Step 3: Implement** `domain.py`, `memory/place_details.py` і мітки за Interfaces та Р5–Р9. Призначення локації й бюджет виконуються в один прохід над `shown_ids`, обернених для бюджету. `shown` зберігає порядок `shown_ids` (предки першими), бо його читає `location_lines`.

- [ ] **Step 4: SPEC і трасування.**
  - Requirement LOCATION-DETAILS: «Обстановка місця з пам'яті SHALL доходити до наступних сцен у цьому місці вказівкою під описом локації, а автор SHALL могти прибрати чи позначити запис деталлю без зміни пам'яті».
  - Технічний опис за §2/§3 і Р5–Р8.
  - Scenario `LOCATION-DETAILS-S01 — Визначення деталі й позначки` (GIVEN записи пам'яті з локаціями різних категорій і позначки; WHEN визначаються деталі сцени й автор змінює позначку; THEN …, AND межі 12/2000 і «…ще N»). Рядок AND про CAS, 400 і 409 за §3 додає Task 2 разом зі своїми тестами.
  - У traceability: S01 з тестами цієї задачі; Task 2 допише свої.

Run: `python -m pytest tests/memory/test_place_details.py -q; python scripts/check_docs.py`
Expected: PASS; `check_docs` без помилок.

- [ ] **Step 5: Commit** — `feat(locations): правило деталі місця й позначки в домені (LOCATION-DETAILS-S01)`, у тілі причина про сайт (див. «Поділ»).

---

### Task 2: CAS позначок, перенесення в опис і API

**Files:**
- Create: `src/storygen/storage/location_details.py`
- Modify: `src/storygen/storage/repository.py` (`set_location_detail_mark`, `move_location_detail` поряд з `update_memory_entities`)
- Modify: `src/storygen/web/routes_locations.py` (три маршрути, моделі тіла; докстрінг модуля)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Позначки й API»), `docs/verification/traceability.json` (S01)
- Test: `tests/storage/test_location_details_store.py`, `tests/web/test_location_details_api.py`

**Interfaces:**
- Consumes: `LocationDetailMark`, `Story.location_detail_marks` (Task 1); `book_claims`, `entity_resolver(view, story, peek=True)` (`storage/memory_entities.py`); `is_core_slot`, `tracked_anywhere` (`memory/kinds.py`); `change_locations`, `set_description` (`storage/locations.py`); `canonical` (`storygen/locations.py`).
- Produces:
  - `set_detail_mark(repo, story_id: str, claim_id: str, mode: str | None, expected_revision: int, *, location_id: str | None = None, hidden: bool | None = None) -> Story`. Без `location_id` змінює `mode` (`None` дорівнює `'auto'`), з ним — `hidden_at` (`hidden` обов'язкове).
  - `move_detail_action(repo, db, story_id: str, location_id: str, claim_id: str, text: str | None) -> None` — дія для `change_locations`.
  - `move_detail_to_description(repo, story_id, location_id, claim_id, text, expected_revision) -> dict` = `change_locations(repo, story_id, expected_revision, lambda db: move_detail_action(...))`.
  - `_check_record(view, story, claim_id, location_id=None) -> MemoryEvent`. Кидає `ValueError` з константами:
    - `DETAIL_UNKNOWN='Запису немає серед активних записів пам’яті твору'`;
    - `DETAIL_NO_PLACE='Запис не має локації'`;
    - `DETAIL_TIMELINE='Подію хронології не можна зробити деталлю місця'`;
    - `DETAIL_CORE='Слот ядра належить персонажу; деталлю місця він не буває'`;
    - `DETAIL_OTHER_PLACE='Запис не стосується цієї локації'`.
  - Маршрути (тіла — `Change` + поле):
    - `PUT /api/stories/{story_id}/location-details/{claim_id}` `{mode: Literal['auto','shown','hidden'], expected_revision}`;
    - `PUT /api/stories/{story_id}/locations/{location_id}/details/{claim_id}` `{hidden: bool, expected_revision}`;
    - `POST /api/stories/{story_id}/locations/{location_id}/details/{claim_id}/to-description` `{text: str | None = Field(None, max_length=DESCRIPTION_LIMIT), expected_revision}`.
    Відповіді за Р11; `ValueError` → 400, `RevisionConflict` → 409 (наявні обробники).

- [ ] **Step 1: Write the failing tests.** Фікстура: твір із карткою «Дім / кухня» і сцена 1 з пам'яттю (помічники `setup`, `lid`, `write` імпортуються з `tests/generation/test_location_context.py`). Пам'ять містить стан без персонажів «Один монітор» з локацією кухні, факт «Маяк видно» з тією самою локацією, хронологію з локацією, слот ядра Юлії й факт без локації.

```python
def test_shown_mark_on_a_fact_bumps_the_revision_and_same_state_does_not():
    s = set_detail_mark(repo, story.id, fact, 'shown', rev)
    assert s.location_detail_marks[fact].mode == 'shown' and s.revision == rev + 1
    assert set_detail_mark(repo, story.id, fact, 'shown', rev + 1).revision == rev + 1

def test_back_to_auto_with_empty_hidden_at_removes_the_mark_from_the_payload():
    # shown → auto: fact not in marks; 'location_detail_marks' not in payload JSON історії

def test_hidden_at_is_per_location_and_canonical():
    # set_detail_mark(..., location_id=lid(kitchen), hidden=True) → hidden_at == [kitchen]; mode лишається 'auto'
    # після злиття kitchen→other і hidden=False з ID other — hidden_at порожній, позначка зникла

def test_refusals_are_400_without_changes():
    for cid, msg in [('nope', DETAIL_UNKNOWN), (no_place, DETAIL_NO_PLACE), (timeline, DETAIL_TIMELINE), (slot, DETAIL_CORE)]:
        with pytest.raises(ValueError, match=msg): set_detail_mark(repo, story.id, cid, 'shown', rev)
    # location_id іншої картки → DETAIL_OTHER_PLACE; ревізія твору не змінилась

def test_stale_revision_is_a_conflict():
    with pytest.raises(RevisionConflict): set_detail_mark(repo, story.id, fact, 'shown', rev - 1)

def test_mark_of_a_vanished_record_is_inert_and_can_be_removed():
    # позначка 'shown' для fact, потім сцена 1 у кошик: Story читається; set_detail_mark(fact, 'auto') проходить без 400

def test_move_to_description_appends_and_hides_in_one_transaction():
    out = move_detail_to_description(repo, story.id, kitchen, state, None, rev)
    # опис картки == 'Тісна.\nОдин монітор'; hidden_at == [kitchen]; out['story_revision'] == rev + 1; 'dependent_scene_ids' in out

def test_move_over_the_description_limit_changes_nothing():
    # опис 1995 символів + текст 10 → ValueError; опис і позначки ті самі, ревізія та сама

def test_marks_change_no_journal_text_or_claim_id():   # І2
    # sha256 голови пам'яті сцени 1 і її claim_id однакові до й після set_detail_mark і move
```

`tests/web/test_location_details_api.py` (TestClient, як `tests/web/test_locations_api.py`) перевіряє:
- три маршрути з 200 і формою відповіді за Р11;
- 400 для `DETAIL_UNKNOWN`;
- 409 для застарілої ревізії;
- 422 для `mode='other'`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/storage/test_location_details_store.py tests/web/test_location_details_api.py -q`
Expected: FAIL (`ModuleNotFoundError: storygen.storage.location_details`).

- [ ] **Step 3: Implement** за зразком `storage/memory_kinds.py::update_memory_kind`:
  - транзакція `BEGIN IMMEDIATE`, `_active_story`, CAS;
  - `ContextView(repo, db, story_id)` для перевірки (`book_claims` → подія; `tracked_anywhere` → `is_core_slot`; чинні локації `entity_resolver(view, story, peek=True).of(...)`);
  - перевірка пропускається для зняття (Р10);
  - позначка `auto` з порожнім `hidden_at` видаляється;
  - понад 10 000 → `ValueError('Забагато позначок деталей місця')`.

  `move_detail_action` перевіряє запис і локацію через `_check_record`, викликає `set_description(db, story_id, location_id, (old + '\n' + text) if old else text)` і зберігає твір із доданим канонічним `location_id` у `hidden_at` (`repo._save_story(db, story)`). Ревізію збільшує `change_locations`.

- [ ] **Step 4: Run tests to verify they pass**, потім SPEC (технічний опис «Позначки й API» за §3 і Р10–Р12) і трасування S01 (додати тести цієї задачі).

Run: `python -m pytest tests/storage/test_location_details_store.py tests/web/test_location_details_api.py tests/memory/test_place_details.py -q; python scripts/check_docs.py`
Expected: PASS.

- [ ] **Step 5: Commit** — `feat(locations): позначки деталей місця й перенесення в опис через API (LOCATION-DETAILS-S01)`.

---

### Task 3: Вказівки в запиті й MCP, вилучення з пам'яті та відбору

**Files:**
- Modify: `src/storygen/memory/projection.py` (`memory_items`, `project_memory`: `exclude_claim_ids=frozenset()`; `MemoryProjection.place_details: object | None = None`)
- Modify: `src/storygen/storage/location_details.py` (`scene_place_details`)
- Modify: `src/storygen/generation/context.py` (`memory_projection(..., place_details=False)`; `build_context`: індекс розділу локацій, `selection_input`, метрики)
- Modify: `src/storygen/application/writing_context.py` (`details`, `place_details=True`)
- Modify: `src/storygen/mcp/bridge.py` (докстрінг `get_scene_context`: «…локації сцени з описами й деталями з пам’яті (locations[].details, якщо є)…»)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Запит сцени» за §4 без селектора, Р3, Р13, Р14, Р16; Scenario S02; у MEMORY-LOCATIONS «Контекст письма» — речення з посиланням на [LOCATION-DETAILS](#location-details)), `docs/verification/traceability.json`
- Test: `tests/generation/test_location_details_context.py`

**Interfaces:**
- Consumes: `scene_details`, `location_lines`, `SceneDetails` (Task 1); `entity_resolver` (MEMORY-ENTITIES); `scene_cards`, `view_locations`, `shown_locations` (`storage/locations.py`).
- Produces:
  - `memory_items(..., exclude_claim_ids=frozenset())` і `project_memory(..., exclude_claim_ids=frozenset())` пропускають некорові рядки з цими `claim_id`. Метрики й `omitted` їх не рахують.
  - `scene_place_details(view, story, scene, scenes, past: MemoryJournal) -> SceneDetails`. Працює лише через peek-читання: `peek_version` для `source_number`, `core_cards`, `hidden_before`/`forwarded_before`, `entity_resolver(..., peek=True)`. Без показаних локацій повертає `EMPTY`, для простого flashback — `EMPTY`, для повного — `present_only_journal(past)` (Р16). Аргументи `memory_items` ті самі, що в `memory_projection`.
  - `memory_projection(repo, story, scene, scenes, language, past=None, place_details=False)`. З `True` обчислює `scene_place_details` із сирого `past` (до фільтра flashback), передає `exclude_claim_ids=details.claim_ids` і повертає `projection` з `place_details=details` та `metrics['place_details']`, якщо `details.metrics()`. Кортеж результату той самий.
  - **`projection.place_details is None` означає `SceneDetails.EMPTY`.** Так буває з `place_details=False` і при ранньому поверненні простого flashback (`'flashback-none'`). `build_context`, `selection_input` і `writing_context` читають `projection.place_details or SceneDetails.EMPTY`.

- [ ] **Step 1: Write the failing tests.** Фікстура: сцена 1 «Дім / кухня» з пам'яттю (стан без персонажів «Один монітор» з локацією кухні, факт «Маяк видно» з тією самою локацією, стан Юлії без локації), сцена 2 у тому самому місці.

```python
def test_brief_shows_the_detail_under_the_place_and_not_in_memory():   # І3
    text = build_context(repo, second.id, 'brief', role()).user_text
    assert section(text) == '— Дім\n— Дім / кухня\n  · у пам’яті: Один монітор'
    assert text.count('Один монітор') == 1 and 'Маяк видно' in text.split(HEAD)[1]   # факт — у пам'яті

def test_draft_full_edit_and_rewrite_get_it_and_patches_and_memory_do_not():
    # draft/edit(prose)/rewrite — рядок є; edit patches і етап memory — немає, каталог memory містить «Один монітор» (І4)

def test_hidden_mark_returns_the_record_to_memory_and_shown_moves_a_fact():
    # set_detail_mark(state,'hidden') → «Один монітор» у розділі пам'яті, не в локаціях; set_detail_mark(fact,'shown') → навпаки

def test_scene_without_details_has_a_byte_identical_request():   # І1
    # пам'ять без записів з локацією: section(text) == '— Дім
— Дім / кухня' (рядок до зміни);
    # розділ пам'яті == memory_projection(..., place_details=False)[-1].text; 'place_details' not in memory_metrics

def test_simple_flashback_with_locations_keeps_the_plain_section():   # Р16
    # простий flashback у місці з деталями: section == '— Дім
— Дім / кухня', у writing_context немає 'details',
    # селектор location_details == {}

def test_selection_does_not_spend_budget_on_shown_details():
    # переповнений запит (малий context_tokens, як у test_context_entities): 'state' not in selection.selected_claim_ids,
    # «Один монітор» у локаціях один раз; memory_metrics['place_details'] == {'shown': 1, 'omitted': 0}

def test_over_budget_detail_stays_in_memory_and_counts_as_more():
    # стан без персонажів на 2100 символів: у локаціях «  · …ще 1 (сторінка «Локації»)», текст — у розділі пам'яті

def test_auditor_still_sees_the_detail_in_previous_memory():   # Р3
    # audit_context._previous_memory(...)[0] містить «Один монітор» і дорівнює project_memory без exclude

def test_writing_context_lists_details_and_keeps_them_out_of_memory():
    ctx = writing_context(repo, second.id)
    assert ctx['locations'][1]['details'] == ['Один монітор'] and 'Один монітор' not in ctx['memory']
    assert 'details' not in ctx['locations'][0]

def test_english_story_uses_the_english_line():
    # '  · in memory: One monitor'
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/generation/test_location_details_context.py -q`
Expected: FAIL (рядка «у пам’яті» немає).

- [ ] **Step 3: Implement.**
  - `build_context`: замість прямого `sections.append` розділу локацій запам'ятати `locations_index=len(sections)` і додати заглушку, лише якщо `shown`.
  - Після `memory_projection(..., place_details=True)` записати `sections[locations_index] = label('scene_locations') + '\n' + '\n'.join(location_lines(rows, projection.place_details, language))`, де `rows` — це `(id, cards[id].path, cards[id].description)` для `scene_cards`.
  - `selection_input()` передає `exclude_claim_ids=projection.place_details.claim_ids` у `memory_items`.
  - `writing_context._content` передає `place_details=True` і будує `places` з `details`, лише якщо список непорожній.

- [ ] **Step 4: Run tests to verify they pass, а також наявні**

Run: `python -m pytest tests/generation/test_location_details_context.py tests/generation/test_location_context.py tests/generation/test_context_entities.py tests/memory -q`
Expected: PASS, наявні тести без змін.

- [ ] **Step 5: SPEC і трасування.** Scenario `LOCATION-DETAILS-S02 — Вказівки в запиті й вилучення з пам'яті`:
  - GIVEN сцена в місці з деталями;
  - WHEN будується brief, draft, повне edit, rewrite, етап memory, edit латками чи MCP writing-context, зокрема під бюджет;
  - THEN рядки «у пам’яті» SHALL стояти під описом місця і SHALL не повторюватися в пам'яті та відборі;
  - AND memory, латки й Ревізор SHALL бачити записи як раніше;
  - AND сцена без деталей SHALL мати той самий запит.

  Трасування S02 з тестами цієї задачі. Run: `python scripts/check_docs.py`.

- [ ] **Step 6: Commit** — `feat(context): деталі місця вказівками в запиті й MCP, без дубля в пам'яті (LOCATION-DETAILS-S02)`.

---

### Task 4: Селектор знімка `scene/location_details`

**Files:**
- Modify: `src/storygen/storage/location_details.py` (`location_details_value`)
- Modify: `src/storygen/storage/snapshots.py` (`location_selectors`, `selector_value`; коментар MEMORY-LOCATIONS біля `LOCATION_CONTEXT_SCOPES`)
- Modify: `src/storygen/dependency_models.py` (`'location_details'` у `allowed['scene']`)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Знімок залежностей» за §4, Р1, Р7, Р15; «Сумісність» за Р2; у MEMORY-LOCATIONS «Знімок залежностей» — згадка нового селектора), `docs/verification/traceability.json` (S02)
- Test: `tests/generation/test_location_details_staleness.py`

**Interfaces:**
- Consumes: `scene_place_details` (Task 3); `previous_memory(view, scene, peek=True, require=False)`, `read_previous_journal(view, before, peek=True)` (`memory/previous.py`).
- Produces: `location_details_value(view, scene_id: str) -> dict[str, str]`. Повертає `scene_place_details(...).selector_value()` за peek-журналом попередньої пам'яті. Немає попередньої пам'яті або журнал нечитний (`ValueError/KeyError/OSError`) — `{}`, як `entities_value`. Значення обчислюється через `memo(view, ('location_details', scene_id), …)` і щоразу повертається новим `dict(...)`, як `projection_policy` і `character_names`. `selector_value` викликається для кожної не-поточної версії на кожному проході свіжості, а ранього виходу «немає позначок» тут немає: авто-правило діє й без позначок.
- `location_selectors(view, scene, scope, select)`: якщо `scope in LOCATION_CONTEXT_SCOPES` і `shown` непорожній, після `location_context` пише `select('scene', scene.id, 'location_details', location_details_value(view, scene.id))`, зокрема `{}`.

- [ ] **Step 1: Write the failing tests** (помічники `saved`, `stale_fields`, `with_brief` з `tests/generation/test_location_context.py`)

```python
def test_selector_equals_what_the_request_showed():
    bundle = build_context(repo, second.id, 'brief', role())
    sel = next(s for s in bundle.dependency_snapshot.selectors if s.field == 'location_details')
    assert sel.expected == {state: json.dumps([kitchen, 'Один монітор'], ensure_ascii=False, separators=(',', ':'))}
    # і проходить DependencySelector.model_validate(sel.model_dump(mode='json')) без змін (strict-тип, JSON round trip)

def test_first_scene_and_unreadable_memory_give_empty_details():
    # перша сцена з локаціями: селектор {} і розділ без «у пам’яті»; зіпсований blob попередньої пам'яті → {} без винятку

def test_scene_without_locations_has_no_details_selector():   # І1
    # 'location_details' not in fields знімка brief сцени без «Локація:»

def test_mark_change_stales_a_non_current_brief_but_not_the_current_head():   # VALID-LINKS
    # дві версії brief; голова — друга (модельна, approve_links); set_detail_mark(state,'hidden')
    # → стара: 'location_details' in stale_fields(...); голова: resolve_freshness(...).stale is False

def test_current_draft_follows_location_context():   # Р15
    # чернетка-голова зі знімком з деталями → після set_detail_mark стає застарілою з причиною location_details

def test_old_snapshot_without_the_selector_is_not_compared():
    # знімок brief без селектора (вилучити selector з dependency_snapshot збереженої версії) лишається свіжим після позначки

def test_mcp_fingerprint_changes_once_for_a_scene_with_locations_and_follows_details():   # Р1
    # _manual_snapshot(..., day_selectors=True) має location_details == {}; set_detail_mark(fact,'shown') → context_fingerprint інший
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/generation/test_location_details_staleness.py -q`
Expected: FAIL (селектора немає).

- [ ] **Step 3: Implement** `location_details_value`, гілку `selector_value` (`kind=='scene' and field=='location_details'` → `location_details_value(view, owner)`), поле в `dependency_models` і запис у `location_selectors`.

- [ ] **Step 4: Run tests to verify they pass, а також наявні тести знімків**

Run: `python -m pytest tests/generation/test_location_details_staleness.py tests/generation/test_location_context.py tests/storage -q`
Expected: PASS. Наявний `test_scene_without_locations_has_no_section_and_no_new_selectors` лишається без змін.

- [ ] **Step 5: SPEC і трасування.** Технічний опис «Знімок»: значення Р7; пишеться в brief, draft, prose_edit, author_rewrite і `_manual_snapshot(day_selectors=True)` для сцени з показаними локаціями; порівнюється лише для не-поточних голів, а чернетка — за Р15; старий знімок без селектора не порівнюється. «Сумісність» — Р2. До S02 додати AND про застарілість і тести цієї задачі. Run: `python scripts/check_docs.py`.

- [ ] **Step 6: Commit** — `feat(snapshots): селектор scene/location_details для не-поточних версій (LOCATION-DETAILS-S02)`.

---

### Task 5: Інструкція етапу memory, ручна процедура S03 і завершення ядра

**Files:**
- Modify: `src/storygen/generation/context_labels.py` (`place_setting_rule`, тексти uk/en дослівно за §5)
- Modify: `src/storygen/generation/context.py` (рядок `place_section` етапу memory: `' ' + label('place_setting_rule')` лише при `not flashback`)
- Modify: `docs/verification/manual.md` (новий розділ `<a id="location-details-update"></a>` / `## Деталь місця оновлюється станом (LOCATION-DETAILS-S03)` — процедура §7: тестовий текст із двома сценами в одному місці, модель ролі «Пам'ять», очікування; причина ручної перевірки — платний виклик моделі; «Цей зв’язок не є доказом виконання…»)
- Modify: `SPEC.MD` (LOCATION-DETAILS: «Інструкція етапу memory» за §5 і Р4; Scenario S03; інваріанти І1–І4 з уточненням Р1; «Відомі обмеження»: модель може записати факт замість стану, вказівки займають до 2000 символів, стара пам'ять має деталі лише там, де записи мають локацію, старі спроби етапу memory у сценах із локаціями не повторюються; в MEMORY-LOCATIONS «Сумісність» — посилання), `docs/verification/traceability.json` (S03 manual)
- Test: `tests/generation/test_location_details_context.py` (доповнення)

**Interfaces:**
- Consumes: заголовок `allowed_location_ids` і змінна `flashback` у `build_context` (етап memory).
- Produces: мітка `place_setting_rule`:
  - uk: «Обстановку місця, що може змінитися (речі, меблі, освітлення, стан дверей), записуй станом без персонажів (character_ids []) з location_ids; зміну обстановки — update цього стану, а не новий запис.»
  - en: «Record the setting of a place that may change (objects, furniture, lighting, the state of doors) as a state without characters (character_ids []) with location_ids; a change of the setting is an update of that state, not a new record.»

- [ ] **Step 1: Write the failing tests**

```python
def test_memory_stage_of_a_scene_with_places_asks_for_setting_states():
    head = next(p for p in build_context(repo, scene.id, 'memory', role()).user_text.split('\n\n') if p.startswith('ДОЗВОЛЕНІ LOCATION_IDS'))
    assert head.split('\n')[0].endswith('записуй станом без персонажів (character_ids []) з location_ids; зміну обстановки — update цього стану, а не новий запис.')

def test_flashback_bible_and_placeless_memory_requests_are_unchanged():
    # flashback із локацією і біблія: рядок заголовка == label('allowed_location_ids') без речення; сцена без локацій — без розділу

def test_english_memory_stage_gets_the_english_sentence():
    # '… not a new record.' у рядку 'ALLOWED LOCATION_IDS'
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/generation/test_location_details_context.py -k "memory_stage or flashback_bible" -q`
Expected: FAIL.

- [ ] **Step 3: Implement** мітку й умову в `place_section`. `SECTION_CATEGORIES` у `memory_build.py` не змінюється: речення стоїть у рядку заголовка `allowed_location_ids`, а не окремим абзацом. Наявний `test_sends_cover_every_section_of_the_memory_request` має пройти без змін.

- [ ] **Step 4: SPEC, manual.md, трасування S03.** Scenario `LOCATION-DETAILS-S03 — Заміщення обстановки через update`:
  - GIVEN дві сцени в одному місці (один монітор, потім два);
  - WHEN етап memory обох сцен проходить моделлю ролі «Пам'ять»;
  - THEN після першої SHALL бути стан без персонажів з локацією, після другої — `update` того самого `claim_id`;
  - AND brief третьої сцени SHALL показувати вказівку з двома моніторами.

  Трасування: `"tests": ["tests/generation/test_location_details_context.py::test_memory_stage_of_a_scene_with_places_asks_for_setting_states"]` і `"manual": {"procedure": "docs/verification/manual.md#location-details-update", "reason": "Що модель справді записує обстановку станом і оновлює його, перевіряє лише платний виклик моделі ролі «Пам'ять» на тестовому тексті."}`.

Run: `python scripts/check_docs.py`
Expected: без помилок.

- [ ] **Step 5: Повна перевірка з короткого шляху.**

```powershell
git worktree add --detach C:/tmp/locd HEAD
cmd /c mklink /J C:\tmp\locd\.venv C:\Projects\text-generator\.venv
cmd /c mklink /J C:\tmp\locd\frontend\node_modules C:\Projects\text-generator\frontend\node_modules
cd C:/tmp/locd; .venv/Scripts/python scripts/verify.py
```

Expected: звіт без failed/errors. Коміт і числа passed/failed/errors/skipped записати для опису PR. `docs/STATUS.md` не комітити. Після цього виконати `cmd /c rmdir C:\tmp\locd\.venv`, `cmd /c rmdir C:\tmp\locd\frontend\node_modules` і `git worktree remove C:/tmp/locd`.

- [ ] **Step 6: Commit** — `feat(memory): інструкція обстановки місця для етапу memory, ручна процедура (LOCATION-DETAILS-S03)`.

### Завершення ядра

Наскрізне рев'ю гілки (фінальне рев'ю `superpowers:subagent-driven-development`) з рішеннями Р1–Р17 перед очима. Його знахідки записуються, і з них та з ядра в його фактичному вигляді пишеться план периферії (§6, сайт, S04). PR не відкривається, доки периферію не завершено.

## Self-review

- **Покриття спеки.**
  - §2 → Task 1, 3;
  - §3 → Task 1, 2;
  - §4: запит, пам'ять, відбір, метрики, MCP → Task 3; знімок → Task 4;
  - §5 → Task 5;
  - §7 → Task 5 (текст процедури);
  - §8: сумісність → Task 1, 4; І1 → Task 3, 4; І2 → Task 2; І3 → Task 3; І4 → Task 3 (каталог memory);
  - §9: `effective` → Task 1, 3;
  - §6 і S04 → периферія;
  - знахідки рев'ю спеки 1–5 → Р15/Task 4, Task 4 (`{}`), Р5/`hidden_at`, Task 1/2 (хронологія, слот), Task 5 (текст речення не змінено).
- **Узгодженість типів.**
  - `SceneDetails` / `scene_details` (Task 1) ≠ `scene_place_details` (Task 3, IO) ≠ `location_details_value` (Task 4, селектор) — імена розведені навмисно.
  - `set_detail_mark` має сигнатуру §3 із додатковим `repo`.
- **Пропорція.** Код подано лише сигнатурами й асертами. Тіла функцій пише виконавець, бо їх визначають Interfaces і Р5–Р8.
