# Відомості місця, PR 1 — план ядра

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Картка локації зберігає відомості з аспектом і доступністю, а «ЛОКАЦІЇ СЦЕНИ», знімок і MCP показують чинні відомості замість опису й «деталей з пам'яті».

**Architecture:** Чисті правила (аспекти, нормалізація, доступність, чинна відомість однозначного аспекту, рендер під межу) живуть у новому модулі `src/storygen/location_entries.py` без IO. `StoryLocation` у `storage/locations.py` отримує `entries` і `conflicts`. Міграція 008 переносить опис у відомість `general`. LOCATION-DETAILS вилучається з запиту, проєкції пам'яті, етапу memory й API. Сторінка «Локації» та імпорт файлу — окремий план обв'язки, після рев'ю цього ядра.

**Tech Stack:** Python 3.12, pydantic `DomainModel` (`extra="forbid", strict=True`), SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md` (§2, §3, §7, §8 PR 1).

## Global Constraints

- Аспекти (порядок рендеру): `layout, floor, walls, ceiling, windows, doors, furniture, appliances, lighting, finish, smell_sound, general`; однозначні — `floor, walls, ceiling`.
- Підписи uk: планування, покриття підлоги, стіни, стеля, вікна, двері, меблі, техніка, освітлення, оздоблення, запах і звук, загальне. Підписи en: layout, floor covering, walls, ceiling, windows, doors, furniture, appliances, lighting, finish, smell and sound, general.
- Текст відомості ≤ 300 символів, для `general` ≤ 2000; до 200 відомостей на картку; до 20 джерел на відомість.
- Розділ «ЛОКАЦІЇ СЦЕНИ»: до 2000 символів рядків відомостей; решта дає рядок «…ще N (сторінка «Локації»)» / «…N more (Locations page)».
- `entries` і `conflicts` порожні не пишуться в payload (`exclude_if`), тож картка без відомостей має той самий payload, що й до зміни.
- `Story.location_detail_marks` лишається в моделі для читання старих payload і більше не пишеться.
- Сцена, місця якої не мають відомостей, має той самий запит, що й до зміни, без опису (І1).

## Review Focus

- Опис рівно 2000 символів після міграції стає однією відомістю `general` без обрізання — тест у задачі 3.
- Відомість, сцена-якір якої в кошику, не показується й не ламає запит — тест у задачі 2.
- Злита картка з різними текстами `floor` у цілі й у злитій: показується відомість цілі — тест у задачі 2.
- Місце-предок із відомостями й сцена у вкладеному місці: рядки предка стоять під його шляхом — тест у задачі 4.
- `PUT …/locations/{lid}` з `description` після міграції дає 400, а не тихо пише поле — тест у задачі 3.

---

### Task 1: Домен відомостей

**Files:**
- Create: `src/storygen/location_entries.py`
- Modify: `src/storygen/storage/locations.py:10-18` (`StoryLocation`)
- Test: `tests/test_location_entries.py`

**Interfaces:**
- Produces:
  - `ASPECTS: tuple[str,...]` (порядок з Global Constraints), `SINGLE_ASPECTS = frozenset({'floor','walls','ceiling'})`, `ASPECT_LABELS: dict[str, dict[str,str]]` (мова → аспект → підпис).
  - `ENTRY_TEXT_LIMIT=300`, `GENERAL_TEXT_LIMIT=2000`, `ENTRIES_PER_CARD=200`, `SOURCES_PER_ENTRY=20`.
  - `class EntrySource(DomainModel): scene_id: str; quote: str`
  - `class LocationEntry(DomainModel): id: str; aspect: Literal[*ASPECTS]; text: str; availability: Literal['timeless','from_scene']; available_from_scene_id: str | None = None; origin: Literal['imported','author','model','memory']; sources: list[EntrySource] = []` (до 20, порожній не пишеться).
  - `class LocationConflict(DomainModel): id: str; aspect: Literal['floor','walls','ceiling']; entry_id: str; text: str; quote: str; scene_id: str | None = None; origin: Literal['imported','model','memory']; status: Literal['open','kept'] = 'open'`
  - `def norm(text: str) -> str` — нормалізація з `docs/superpowers/specs/2026-12/2026-12-18-location-entries-probe/probe3b.py::norm` (NFC, тире, апострофи, лапки, `*_#`, пробіли, крапки по краях, нижній регістр).
  - `StoryLocation.entries: list[LocationEntry]` (до 200) і `StoryLocation.conflicts: list[LocationConflict]` з `default_factory=list` і `exclude_if=lambda v: not v`.

- [ ] **Step 1: Write the failing tests**

```python
def test_entry_text_limit_by_aspect():
    LocationEntry(id='e1',aspect='general',text='а'*2000,availability='timeless',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e2',aspect='floor',text='а'*301,availability='timeless',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e3',aspect='general',text='а'*2001,availability='timeless',origin='author')

def test_from_scene_needs_scene_and_timeless_has_none():
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='from_scene',origin='author')
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='timeless',available_from_scene_id='s1',origin='author')

def test_model_and_memory_entries_need_a_source():
    with pytest.raises(ValidationError):LocationEntry(id='e1',aspect='floor',text='плитка',availability='from_scene',available_from_scene_id='s1',origin='memory')

def test_conflict_only_for_single_aspects():
    with pytest.raises(ValidationError):LocationConflict(id='c1',aspect='furniture',entry_id='e1',text='диван',quote='q',origin='memory')

def test_empty_entries_keep_the_old_payload():
    card=StoryLocation(id='loc_1',story_id='s',path='Кухня',key='кухня',created_at='2026-12-18T00:00:00+00:00')
    assert 'entries' not in card.model_dump_json() and 'conflicts' not in card.model_dump_json()

def test_norm():
    assert norm(' «Світла»  плитка… ')=='світла плитка'
    assert norm('Двері — з табличкою.')=='двері - з табличкою'
```

- [ ] **Step 2: Run** `python -m pytest tests/test_location_entries.py -q` — Expected: FAIL (`ModuleNotFoundError: storygen.location_entries`).
- [ ] **Step 3: Implement** the models and constants above; validators mirror `characters/models.py::CharacterEntry` (scene exactly when `from_scene`; `sources` non-empty for `model`/`memory`; text limit by aspect).
- [ ] **Step 4: Run** the same command — Expected: PASS; then the gate `python scripts/check_docs.py && python -m pytest -q -n auto -m "not serial" && python -m pytest -q -m serial` — PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — домен (LOCATION-ENTRIES)`.

### Task 2: Чинні відомості сцени й рендер

**Files:**
- Modify: `src/storygen/location_entries.py`
- Test: `tests/test_location_entries.py`

**Interfaces:**
- Consumes: задача 1.
- Produces:
  - `def anchor_position(entry: LocationEntry, positions: Mapping[str,int]) -> int | None` — `-1` для `timeless`; позиція сцени-якоря; `None`, якщо якоря немає серед активних сцен (кошик).
  - `def current_entries(cards: Mapping[str,StoryLocation], card_ids: Sequence[str], positions: Mapping[str,int], position: int) -> dict[str, list[LocationEntry]]` — для кожної канонічної картки з `card_ids` (вже після `scene_cards`) відомості, доступні сцені на `position`: власні й злитих у неї карток. Для однозначного аспекту лишається одна: за відсутності розбіжності злиття — з найпізнішим якорем; якщо картки злиття мають різні `norm(text)` цього аспекту — власна відомість цілі (найпізніша з її власних), а без неї — з найранішим якорем. Порядок — `ASPECTS`, у межах аспекту за якорем, далі за `id`.
  - `def location_lines(rows: Sequence[tuple[str, list[LocationEntry]]], language: str, limit: int = 2000) -> list[str]` — «— шлях», під ним «  · <підпис>: <текст>»; лічильник символів рахує лише рядки відомостей; рядки понад межу не друкуються, а в кінці розділу стоїть один рядок «…ще N (сторінка «Локації»)» / «…N more (Locations page)». Шлях без відомостей лишається рядком «— шлях».

- [ ] **Step 1: Write the failing tests** (у `tests/test_location_entries.py`; сцени `s1..s5` з позиціями 0..4):

```python
def test_renovation_latest_anchor_wins():   # timeless 'плитка', from s3 'мармур'
    assert texts(current_entries(cards,['loc_k'],POS,1))=={'loc_k':[('floor','плитка')]}
    assert texts(current_entries(cards,['loc_k'],POS,2))=={'loc_k':[('floor','мармур')]}

def test_entry_of_a_later_scene_is_not_shown_earlier():   # furniture from s4
    assert texts(current_entries(cards,['loc_k'],POS,1))=={'loc_k':[('floor','плитка')]}

def test_trashed_anchor_hides_the_entry():   # anchor scene id absent from POS
    assert texts(current_entries(cards,['loc_k'],POS_WITHOUT_S3,4))=={'loc_k':[('floor','плитка'),('furniture','стіл')]}

def test_merge_disagreement_keeps_the_target_entry():   # target 'плитка' from s4, merged card 'лінолеум' timeless
    assert texts(current_entries(merged_cards,['loc_target'],POS,4))=={'loc_target':[('floor','плитка')]}

def test_lines_and_limit():
    assert location_lines([('Пентхаус / Кухня',[e('floor','плитка'),e('furniture','довга стільниця')])],'uk')==[
        '— Пентхаус / Кухня','  · покриття підлоги: плитка','  · меблі: довга стільниця']
    lines=location_lines([('Кухня',[e('furniture','х'*290) for _ in range(8)])],'uk')
    assert lines[-1]=='…ще 2 (сторінка «Локації»)' and len(lines)==8
```

- [ ] **Step 2: Run** `python -m pytest tests/test_location_entries.py -q` — Expected: FAIL (`ImportError: current_entries`).
- [ ] **Step 3: Implement** the three functions in `src/storygen/location_entries.py` (pure; `canonical` from `storygen.locations` for merges).
- [ ] **Step 4: Run** the test file, then the gate — PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — чинні відомості сцени й рендер`.

### Task 3: Міграція 008 і кінець поля «Опис»

**Files:**
- Create: `src/storygen/storage/migrations/008_location_entries.sql` (порожній, лише `SELECT 1;` — зміна лише в payload)
- Modify: `src/storygen/storage/database.py:9,80-86` (`SCHEMA_VERSION = 8`, гілка 7 → 8 як у 007: одна транзакція, Python backfill)
- Modify: `src/storygen/storage/locations.py` (`backfill_entries(db)`, `set_description` вилучається; `shown_locations` вилучається на задачі 4)
- Modify: `src/storygen/web/routes_locations.py:93` (`PUT …/locations/{lid}` з `description` → 400 «Опис локації замінено відомостями»)
- Modify: `tests/series/test_series_entity.py:98,103`, `tests/storage/test_comments_migration.py:24` (`== 7` → `== SCHEMA_VERSION`: глобальне значення пінить один тест, `test_schema_version_is_8` у `tests/storage/test_story_locations.py`)
- Test: `tests/storage/test_story_locations.py`

**Interfaces:**
- Consumes: задача 1.
- Produces: `def backfill_entries(db) -> None` — для кожної картки з непорожнім `description`: одна відомість `{id: 'le_'+sha256(card.id+':description')[:24], aspect:'general', text: description, availability:'timeless', origin:'author'}` і `description=''`; картка з порожнім описом не переписується.

- [ ] **Step 1: Write the failing tests**

```python
def test_schema_version_is_8():
    assert SCHEMA_VERSION==8

def test_migration_moves_a_full_description_losslessly(tmp_path):   # база на версії 7 з карткою, опис рівно 2000 «а»
    card=load_locations(db,'st')['loc_1']
    assert card.description=='' and [(e.aspect,e.text,e.availability,e.origin) for e in card.entries]==[('general','а'*2000,'timeless','author')]

def test_migration_leaves_an_empty_description_card_byte_identical(tmp_path):
    assert payload_after==payload_before

def test_put_description_is_refused(client):
    assert client.put(f'/api/stories/{sid}/locations/{lid}',json={'description':'x','expected_revision':rev}).status_code==400
```

- [ ] **Step 2: Run** `python -m pytest tests/storage/test_story_locations.py -q` — Expected: FAIL (`assert 7 == 8`).
- [ ] **Step 3: Implement** the migration branch, `backfill_entries`, the 400 and the three test edits.
- [ ] **Step 4: Run** the test file, then the gate — PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — міграція 008, опис стає відомістю`.

### Task 4: Запит сцени й MCP з відомостей; вилучення LOCATION-DETAILS

**Files:**
- Modify: `src/storygen/generation/context.py:482-486,528-534` (рядки з `current_entries` + `location_lines` нового модуля; розділ лише коли є показані картки сцени, як зараз)
- Modify: `src/storygen/application/writing_context.py:26-42` (`places=[{'path','entries':[{'aspect','text'}]}]`; картка без відомостей має лише `path`; поле `locations` — як зараз, лише для сцени з місцями)
- Modify: `src/storygen/memory/projection.py`, `src/storygen/memory/forwarding.py`, `src/storygen/storage/memory_forwarding.py` (параметр `place_details` і вилучення деталей з розділу пам'яті й відбору зникають)
- Modify: `src/storygen/generation/memory_request.py:54` (без `place_setting_rule`: `place_head=label('allowed_location_ids'+v5,language)`)
- Modify: `src/storygen/generation/context_labels.py` (вилучити `place_detail`, `place_details_more`, `place_setting_rule*`; додати `location_entries_more` uk/en з Global Constraints)
- Modify: `src/storygen/web/routes_locations.py:115,121,128` (маршрути деталей вилучаються), `src/storygen/domain.py:126` (коментар: поле лише для читання; `set_detail_mark` більше не пише)
- Modify: `src/storygen/storage/snapshots.py:19-30` (лише вилучити селектор `location_details`)
- Delete: `docs/spec-sections/LOCATION-DETAILS.md`, `docs/verification/traceability/LOCATION-DETAILS.json`, рядок LOCATION-DETAILS у `SPEC.MD:61` і рядок LOCATION-DETAILS-S03 у `docs/verification/manual.md` (трасування вилучених тестів інакше ламає `check_docs`)
- Delete: `src/storygen/memory/place_details.py`, `src/storygen/storage/location_details.py`, `tests/memory/test_place_details.py`, `tests/storage/test_location_details_store.py`, `tests/generation/test_location_details_context.py`, `tests/generation/test_location_details_parity.py`, `tests/generation/test_location_details_staleness.py`, `tests/web/test_location_details_api.py` (видалення по одному файлу через `git rm`, без рекурсивних команд)
- Test: `tests/generation/test_location_context.py`, `tests/generation/test_memory_request_seam.py`

**Interfaces:**
- Consumes: задачі 1–2 (`current_entries`, `location_lines`).
- Produces: `def scene_entry_rows(view, scene) -> list[tuple[str, list[LocationEntry]]]` у `storage/locations.py` — `(path, entries)` для `scene_cards(cards, scene.location_ids)` з позиціями активних сцен книги; цим користуються запит, MCP і знімок (задача 5). `shown_locations` і селектор `location_context` лишаються до задачі 5; з `storage/snapshots.py` ця задача вилучає лише запис і читання `location_details`.

- [ ] **Step 1: Write the failing tests** (у `tests/generation/test_location_context.py`):

```python
def test_brief_shows_entries_under_places():   # «Пентхаус» timeless walls 'сірі', «Пентхаус / Кухня» from s1 floor 'плитка'; сцена s2 у кухні
    assert section(brief_request(s2),'ЛОКАЦІЇ СЦЕНИ')==['— Пентхаус','  · стіни: сірі','— Пентхаус / Кухня','  · покриття підлоги: плитка']

def test_scene_without_entries_has_the_old_request():   # той самий твір без відомостей: запит до зміни (знімок у fixture)
    assert brief_request(s2)==BEFORE_REQUEST

def test_memory_records_with_a_place_stay_in_memory():   # стан без персонажів з місцем кухні
    assert 'тарілка в сушці' in section(brief_request(s2),'ПАМ’ЯТЬ')

def test_mcp_locations_entries():
    assert writing_context(s2)['locations']==[{'path':'Пентхаус','entries':[{'aspect':'walls','text':'сірі'}]},
        {'path':'Пентхаус / Кухня','entries':[{'aspect':'floor','text':'плитка'}]}]
```

і в `tests/generation/test_memory_request_seam.py`: заголовок «ДОЗВОЛЕНІ LOCATION_IDS» більше не має речення про обстановку (`assert 'Обстановку місця' not in request`).

- [ ] **Step 2: Run** `python -m pytest tests/generation/test_location_context.py tests/generation/test_memory_request_seam.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement** the wiring above and remove LOCATION-DETAILS code; `grep -rn "place_details\|location_details\|place_setting_rule" src` повертає лише `domain.py` (поле для читання).
- [ ] **Step 4: Run** the two files, then the gate — PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — запит сцени й MCP; вилучено LOCATION-DETAILS`.

### Task 5: Знімок і залежні сцени

**Files:**
- Modify: `src/storygen/storage/snapshots.py:15-38` (`location_selectors`: замість `location_context` і `location_details` пише `scene/location_entries` = `{path: [[aspect, text], …]}` показаних відомостей для `LOCATION_CONTEXT_SCOPES`, лише коли є показані картки; `location_value` для `location_entries` рахує те саме; для старих `location_context`/`location_details` вибір не порівнюється)
- Modify: `src/storygen/dependency_models.py` (тип поля `location_entries`; старі поля лишаються для читання)
- Modify: `src/storygen/storage/locations.py:365-375` (`_shown_by_scene` бере `scene_entry_rows`)
- Test: `tests/storage/test_location_entries_snapshot.py`

**Interfaces:**
- Consumes: задача 4 (`scene_entry_rows`).
- Produces: селектор `scene/location_entries`, який читає план обв'язки (сторінка й `dependent_scene_ids`).

- [ ] **Step 1: Write the failing tests**

```python
def test_new_entry_stales_a_non_current_brief_but_not_the_head():   # дві версії brief сцени s2; відомість додано після обох
    assert stale(old_brief) is True and stale(head_brief) is False

def test_old_location_context_selector_is_not_compared():   # версія зі знімком path->description з порожнім описом, після міграції
    assert stale(legacy_brief) is False

def test_entry_change_lists_dependent_scenes():
    assert change_result['dependent_scene_ids']==['s2']
```

- [ ] **Step 2: Run** `python -m pytest tests/storage/test_location_entries_snapshot.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement** as listed.
- [ ] **Step 4: Run** the file, then the gate — PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — знімок scene/location_entries`.

### Task 6: SPEC.MD і трасування

**Files:**
- Create: `docs/spec-sections/LOCATION-ENTRIES.md` (вимога й сценарії S01 «Доступність і ремонт», S02 «Запит, MCP і межа»; S03–S08 додасть план обв'язки й PR 2–3)
- Create: `docs/verification/traceability/LOCATION-ENTRIES.json` (S01 → тести задач 1–3, S02 → тести задач 4–5)
- Modify: `SPEC.MD` (рядок LOCATION-ENTRIES на місці колишнього LOCATION-DETAILS), `docs/spec-sections/MEMORY-LOCATIONS.md` (дані: опис → відомості; S06 посилається на LOCATION-ENTRIES-S02)

- [ ] **Step 1: Run** `python scripts/check_docs.py` після правок — Expected: exit 0 без висячих посилань на LOCATION-DETAILS.
- [ ] **Step 2: Commit** `docs: LOCATION-ENTRIES замість LOCATION-DETAILS`.

---

Після задачі 6: наскрізне рев'ю ядра (читання гілки цілком). Далі — план обв'язки PR 1: сторінка «Локації» (список відомостей, редагування доступності, вилучення блоку «Що знає пам'ять» і `location_memory`, перемикач `place_detail` у `memory-table.js`), імпорт `locations.md` (шаблони uk/en, `authoring/imports.py`), сайт uk/en.
