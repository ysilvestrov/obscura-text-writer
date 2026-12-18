# Відомості місця, PR 1 — план обв'язки

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Автор бачить і править відомості місця на сторінці «Локації» та імпортує їх файлом `locations.md`. Залишки LOCATION-DETAILS зникають з UI, а сайт описує нову поведінку.

**Architecture:** Тут лише обв'язка над готовим ядром (`location_entries.py`, `storage/locations.py`: `entry_rows`, `scene_entry_rows`, `change_locations`, `merge_disagreements`).
- **Запис.** Відомості пишуться діями `change_locations`, тож CAS ревізії, `dependent_scene_ids` і діалог залежних сцен працюють без нових механізмів.
- **Імпорт.** Іде шляхом персонажів (`authoring/imports.py`).
- **Сторінка.** Замість опису й блоку «Що знає пам'ять» показує список відомостей.

**Tech Stack:** Python 3.12, FastAPI, pydantic, SQLite, ванільний JS (ES modules), node-тести `tests/web/js/*.mjs`, Playwright `tests/web/browser/*.spec.mjs`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md` (§2, §6, §8 PR 1). На ядро тут посилаються як на «рев'ю ядра»: записи «Final review», «Ruling» та «Input for the harness plan» з журналу `.superpowers/sdd/2026-12-18-location-entries-core/progress.md`.

## Global Constraints

- **Аспекти, підписи й межі** — ті самі, що в ядрі (`ASPECTS`, `ASPECT_LABELS`; текст ≤ 300, для `general` ≤ 2000; до 200 відомостей на картку).
  - Клієнт бере підписи з i18n-ключів `locations.aspect.<aspect>`, що дослівно повторюють `ASPECT_LABELS`.
- **Запис відомостей** — лише через `change_locations` з `expected_revision`.
  - Стара ревізія → 409.
  - Помилка перевірки → 400 з текстом з каталогу i18n, без запису, без руху ревізії.
- **Правка автора** ставить `origin='author'` і зберігає `id` та `sources`. Нова відомість з UI має `origin='author'` і без джерел.
- **Текст відомості:**
  - обрізається з країв;
  - порожній → 400;
  - містить перенос рядка → 400 (рядок «  · підпис: текст» має лишатися одним рядком).
- **`available_from_scene_id`** — активна сцена цього твору; сцена з кошика або чужа → 400. Для `timeless` поле відсутнє.
- **Імпорт:**
  - відомості `origin='imported'`, `availability='timeless'`, без джерел;
  - повтор (той самий аспект і `norm(text)` у картці) не дублюється;
  - однозначний аспект з іншим текстом → `LocationConflict{origin:'imported', scene_id:None, quote:<рядок файлу>, status:'open'}`, дубль відкритої розбіжності не пишеться.
- **Розбіжності в PR 1** зберігаються й показуються на сторінці лише для читання. Дії над ними з'являються в PR 2 (§8).
- **UI-тексти** мають пари uk/en; паритет перевіряє `test_locale_selection_and_catalog`.

## Review Focus

- Імпорт картки понад 200 відомостей (у файлі разом з наявними) → 400 з назвою картки, нічого не записано. Тест у задачі 4.
- Правка відомості, що змінює показане сцені з brief, повертає `dependent_scene_ids` і веде до діалогу. Правка на той самий текст повертає `[]`. Тест у задачі 2 (API) і задачі 3 (браузер).
- Відомість «зі сцени», чию сцену потім перенесено в кошик, лишається на сторінці з позначкою «сцена в кошику» і не зникає мовчки. Тест у задачі 3.
- Повторний імпорт того самого файлу нічого не змінює й не рухає ревізію. Тест у задачі 4.
- Злита картка з розбіжністю показує її під ціллю, а сцена бачить відомість цілі. Тест у задачі 2.

---

### Task 1: Залишки рев'ю ядра

**Files:**
- Modify: `src/storygen/location_entries.py:79-131` (`merge_disagreements`, `current_entries`)
- Modify: `docs/spec-sections/LOCATION-ENTRIES.md` (правило злиття; «без втрат» → «без втрат тексту; пробіли з країв обрізаються» у рядку claim → evidence і в S01)
- Modify: `docs/site/uk/mcp.md:18`, `docs/site/en/mcp.md:18` (`locations[{path, entries:[{aspect,text}]}]` замість `locations[].details`; `python scripts/check_site.py --rehash mcp`)
- Modify: тіло дизайн-спеки §2 і §3 (не розділ власника):
  - :53 і :139 — межа «пропущена відомість не ховає наступних», planner не етап;
  - :130 — пробіли з країв.
- Test: `tests/test_location_entries.py`

**Interfaces:**
- Produces: `merge_disagreements(cards, card_id) -> set[str]`. Розбіжність — коли множини `norm(text)` по картках групи злиття для однозначного аспекту не всі однакові (`len({frozenset(v) for v in per_card.values()})>1`), незалежно від якорів.
- Produces: у `current_entries` ціль «має власну відомість» лише тоді, коли серед її відомостей цього аспекту є хоча б одна з активним якорем (`anchor_position` не `None`).

- [ ] **Step 1: Write the failing tests**

```python
def test_identical_histories_are_not_a_disagreement():
    # ціль без відомостей; злиті a і b мають лінолеум timeless і паркет з s3
    assert merge_disagreements(cards,'t')==set()
    assert [texts(current_entries(cards,['t'],scene(p),POS))['t'] for p in range(5)]==[
        [('floor','лінолеум')],[('floor','лінолеум')],[('floor','паркет')],[('floor','паркет')],[('floor','паркет')]]

def test_target_entry_anchored_in_trash_does_not_hide_the_aspect():
    # ціль: плитка з s3, s3 у кошику; злита: лінолеум timeless
    assert texts(current_entries(cards,['t'],scene(4),POS_WITHOUT_S3))=={'t':[('floor','лінолеум')]}
```

- [ ] **Step 2: Run** `python -m pytest tests/test_location_entries.py -q`. Expected: 2 failed.
- [ ] **Step 3: Implement** the two interface changes. Then update the section, the site lines and the design body.
- [ ] **Step 4: Run** the file, `python scripts/check_docs.py`, `python scripts/check_site.py`, then the gate. Expected: PASS.
- [ ] **Step 5: Commit** `fix: відомості місця — розбіжність злиття за множинами, якір у кошику`.

---

### Task 2: API відомостей і новий вигляд картки

**Files:**
- Modify: `src/storygen/web/routes_locations.py` (три маршрути)
- Modify: `src/storygen/storage/locations.py`:
  - `add_entry`, `edit_entry`, `delete_entry` — дії для `change_locations`;
  - `locations_view` — поля картки.
- Delete: `src/storygen/storage/location_memory.py`, `tests/storage/test_location_memory.py` (`git rm`, по файлу)
- Modify: `src/storygen/domain.py:126` (коментар: поле лише для читання старих payload; читачів більше немає)
- Modify: `src/storygen/web/static/i18n.json` (`locations.error.entry_*` uk/en)
- Modify: `tests/web/test_locations_api.py:33,47` (форма списку: без `description`, `memory`, `memory_more`; з `entries`, `conflicts`, `disagreements`)
- Test: `tests/web/test_location_entries_api.py`

**Interfaces:**
- Produces, routes (усі тіла розширюють `Change{expected_revision}`, відповідь — та сама, що в інших змін: `locations_view` + `dependent_scene_ids`):
  - `POST /api/stories/{id}/locations/{lid}/entries` з тілом `{aspect, text, availability, available_from_scene_id?}`;
  - `PUT /api/stories/{id}/locations/{lid}/entries/{eid}` з тим самим тілом;
  - `DELETE /api/stories/{id}/locations/{lid}/entries/{eid}` з тілом `{expected_revision}`.
- Produces, `locations_view`: кожна картка має
  - `entries:[{id, aspect, text, availability, available_from_scene_id, origin, anchor_trashed:bool}]` — власні відомості картки, у порядку `ASPECTS`, далі за якорем;
  - `conflicts:[{id, aspect, entry_id, text, quote, origin}]` — лише `status='open'`;
  - `disagreements:[aspect]` — `sorted(merge_disagreements(cards, id))`, лише для цілі злиття, інакше `[]`.
  - Поля `description`, `memory` і `memory_more` зникають.
- Errors 400 (рядки в коді й у каталозі під ключами `locations.error.entry_*`):
  - «Невідомий аспект»;
  - «Порожня відомість»;
  - «Відомість — один рядок»;
  - «Відомість задовга» (300 / 2000);
  - «У картці вже 200 відомостей»;
  - «Сцена недоступна» (кошик, чужа або відсутня для `from_scene`);
  - «Відомість не знайдено» (404 для невідомого `eid`);
  - «Картку злито» (POST на картку з `merged_into`).
- Нова відомість: `id='le_'+secrets.token_hex(12)`.

- [ ] **Step 1: Write the failing tests** (у `tests/web/test_location_entries_api.py`):

```python
def test_add_edit_delete_entry_moves_the_revision_and_lists_dependents():
    # сцена s1 з brief у «Дім / Кухня»
    r=post(entries(kitchen),{'aspect':'floor','text':' плитка ','availability':'timeless'},rev)
    assert entry_rows_of(r,kitchen)==[('floor','плитка','timeless',None,'author')] and r['dependent_scene_ids']==[s1]
    r=put(entry(kitchen,eid),{'aspect':'floor','text':'плитка','availability':'timeless'},rev+1)
    assert r['dependent_scene_ids']==[] and r['story_revision']==rev+2
    r=delete(entry(kitchen,eid),rev+2)
    assert entry_rows_of(r,kitchen)==[] and r['dependent_scene_ids']==[s1]

def test_entry_errors_write_nothing():
    # параметризовано: unknown aspect, '  ', 'a\nb', 301×'x' для floor, 2001×'x' для general,
    # from_scene зі сценою в кошику, з чужою сценою і без сцени, 201-ша відомість, POST на злиту картку
    assert (status, detail, revision_after)==(400, EXPECTED_DETAIL[case], rev)

def test_stale_revision_is_409(): ...
def test_unknown_entry_is_404(): ...

def test_author_edit_of_an_imported_entry_keeps_id_and_marks_author():
    assert (e['id'], e['origin'])==(old_id,'author')

def test_view_shows_merge_disagreement_on_the_target_and_scene_sees_the_target():
    assert target['disagreements']==['floor'] and merged['disagreements']==[]
    assert section(brief_request(s1),'ЛОКАЦІЇ СЦЕНИ')==['— Кухня','  · покриття підлоги: плитка']

def test_entry_with_trashed_anchor_is_marked():
    assert kitchen_row['entries'][0]['anchor_trashed'] is True
```

- [ ] **Step 2: Run** `python -m pytest tests/web/test_location_entries_api.py tests/web/test_locations_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** The actions validate before the write. A validation error raises `ValueError` before `action(db)` changes anything, so `change_locations` rolls it back and the revision stays. Then remove `location_memory` and its call in `locations_view`.
- [ ] **Step 4: Run** the files, then the gate. Expected: PASS. Known flakes are not this task's (see the zero-fail rule): `test_500_glues…` and `test_seven_scene_flow…`.
- [ ] **Step 5: Commit** `feat: відомості місця — API відомостей і вигляд картки`.

---

### Task 3: Сторінка «Локації» й таблиця пам'яті

**Files:**
- Modify: `src/storygen/web/static/locations.js`:
  - прибрати `memoryRows`;
  - додати `entryGroups(row, language) -> [{aspect, label, entries}]` (порядок `ASPECTS`, порожні групи не повертаються);
  - додати `entryBody(form) -> {aspect, text, availability, available_from_scene_id?}`.
- Modify: `src/storygen/web/static/locations-panel.js`:
  - `description()` і `memoryBlock()` замінює `entriesBlock(row)`: групи; для кожної відомості текст, доступність («з початку» / «зі сцени N», «сцена в кошику»), походження, «Змінити», «Видалити»; форма «Додати відомість» з аспектом, текстом і доступністю, селектор сцен з активних сцен твору;
  - для цілі злиття — рядок «Розбіжність злиття: <підписи аспектів>»;
  - для `conflicts` — рядки лише для читання «Наявне: … · Нове: … (цитата)» з поясненням «дії — у наступній версії»;
  - збереження йде через наявний `change()`, тож діалог залежних сцен працює як для злиття.
- Modify: `src/storygen/web/static/memory-table.js:7-15,91-110` (прибрати `placeDetailAction`, `placeDetailControls` і поля `place_detail*`)
- Modify: `src/storygen/web/static/i18n.json`:
  - вилучити `location_details.*`, `locations.description`, `locations.counter`, `locations.save`, `locations.memory*` (крім `memory_link`), `memory.place_detail_*`;
  - додати `locations.aspect.*`, `locations.entry.*`, `locations.conflict.*`, `locations.disagreement`.
- Modify JS tests:
  - `tests/web/js/locations.mjs` (`memoryRows` → `entryGroups`, `entryBody`);
  - `tests/web/js/memory-table.mjs:87-110`, `tests/web/js/memory-kind.mjs:25` — без `place_detail*`.
- Modify Playwright:
  - `tests/web/browser/locations.spec.mjs`:
    - :38 → «додає відомість, конфлікт ревізії лишає введене»;
    - :291 → «змінює й видаляє відомість»;
    - «відомість зі сцени в кошику позначено»;
  - `tests/web/browser/card-invalidation.spec.mjs:41` (зберегти відомість → діалог «Змінено локації: … Сцен: 1.» → Так → «Не перевірено»);
  - fixture `tests/web/browser/server.py:408` (`detail` → `entries`).
- Modify: `tests/web/test_locations_ui.py` (`test_panel_lives_on_its_page` — рядки, що зникли)

- [ ] **Step 1: Write the failing node tests:**

```js
assert.deepEqual(entryGroups({entries:[e('walls','сірі'),e('floor','плитка')]},'uk').map(g=>[g.aspect,g.label,g.entries.length]),
  [['floor','покриття підлоги',1],['walls','стіни',1]])
assert.deepEqual(entryBody(form({aspect:'floor',text:'плитка',availability:'from_scene',scene:'s3'})),
  {aspect:'floor',text:'плитка',availability:'from_scene',available_from_scene_id:'s3'})
assert.deepEqual(entryBody(form({aspect:'general',text:'x',availability:'timeless',scene:'s3'})),
  {aspect:'general',text:'x',availability:'timeless'})
```

  Then update the Playwright cases above.
- [ ] **Step 2: Run** `node --test tests/web/js/locations.mjs tests/web/js/memory-table.mjs tests/web/js/memory-kind.mjs`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the node tests, then Playwright per `docs/verification/manual.md` (or the project's browser-test command), then the gate. Expected: PASS. Confirm with `grep -rn "place_detail\|location-details\|/details/" src/storygen/web/static`: no hits.
- [ ] **Step 5: Commit** `feat: відомості місця — сторінка «Локації»`.

---

### Task 4: Імпорт `locations.md`

**Files:**
- Create: `src/storygen/web/static/templates/locations.md`, `locations-en.md`
- Create: `src/storygen/locations_import.py`
  - `parse_locations(markdown: str) -> list[ImportedPlace]`, де `ImportedPlace = (path: str, items: list[tuple[aspect, text, line]])`.
  - Заголовок `## Шлях / Місце` дає шлях.
  - Рядок «Аспект: текст» дає відомість. Аспект шукається без регістру за uk- і en-підписами та ключем аспекту.
  - Рядок без відомого аспекту йде в `general` цілим рядком.
  - Порожні рядки й рядки до першого заголовка пропускаються.
  - Текст понад межу аспекту → `ValueError` з номером рядка.
- Modify: `src/storygen/authoring/imports.py:151` (поле форми `locations` → `kind=source_locations`; після збереження версії — `ensure_locations` за шляхами + злиття відомостей за правилами Global Constraints в одній транзакції з `publish_import`)
- Modify: `src/storygen/web/routes_stories.py:205` (поле `locations`)
- Modify: `src/storygen/mcp/bridge.py`:
  - `import_plan_and_characters` отримує `locations_markdown: str = ''` (частина `('locations','locations.md')` лише коли непорожній);
  - `get_templates` повертає й `locations`;
  - текст інструкцій :138 і :181-182.
- Test: `tests/authoring/test_location_import.py`, `tests/web/test_author_templates.py` (шаблон locations імпортується без попереджень), `tests/mcp/test_bridge_story_start.py`

**Interfaces:**
- Consumes: `ensure_locations` (наявний), `norm`, `SINGLE_ASPECTS`, `ENTRIES_PER_CARD`.
- Produces: `ImportResult.files[i]` для `kind='source_locations'` має `added_entries:int`, `conflicts:int`, `skipped_repeats:int`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_parse_locations():
    assert parse_locations('# Локації\n## Дім / Кухня\nпокриття підлоги: плитка\nFloor: tile\nстара шафа\n')==[
        ('Дім / Кухня',[('floor','плитка',3),('floor','tile',4),('general','стара шафа',5)])]

def test_import_adds_timeless_imported_entries_and_cards():
    assert rows(story,'Дім / Кухня')==[('walls','сірі','timeless','imported')] and card_paths(story)==['Дім','Дім / Кухня']

def test_reimport_changes_nothing():
    assert (revision_after, rows_after)==(revision_before, rows_before)

def test_single_aspect_with_other_text_becomes_an_imported_conflict():
    # у файлі: покриття підлоги: плитка; і вдруге в іншому рядку: лінолеум
    assert conflicts(story,'Кухня')==[('floor','лінолеум','покриття підлоги: лінолеум','imported',None,'open')]
    assert section(brief_request(s1),'ЛОКАЦІЇ СЦЕНИ')[-1]=='  · покриття підлоги: плитка'

def test_over_200_entries_writes_nothing():
    assert (status, detail_contains, revision_after)==(400,'Дім / Кухня',rev)

def test_text_over_limit_names_the_line(): ...
def test_template_imports_without_warnings(): ...
```

- [ ] **Step 2: Run** `python -m pytest tests/authoring/test_location_import.py tests/web/test_author_templates.py tests/mcp/test_bridge_story_start.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the files, then the gate. Expected: PASS.
- [ ] **Step 5: Commit** `feat: відомості місця — імпорт locations.md`.

---

### Task 5: Специфікація, ручна перевірка, сайт

**Files:**
- Modify: `docs/spec-sections/LOCATION-ENTRIES.md`:
  - сценарій S03 «Імпорт і сторінка»: API, вигляд картки, імпорт, розбіжності лише для читання;
  - межі й помилки;
  - рядки claim → evidence для імпорту й правки автора.
- Modify: `docs/verification/traceability/LOCATION-ENTRIES.json` (S03 → тести задач 2–4, Playwright-кейси задачі 3 як manual)
- Modify: `docs/spec-sections/MEMORY-LOCATIONS.md` (GET без `description` і `memory`; сторінка без «Що знає пам'ять»), `docs/spec-sections/VALID-CARDS.md` (:15 і :19, S05 — діалог після збереження відомості тепер існує)
- Modify: `docs/verification/manual.md:693` (крок 3 `card-invalidation-browser` — відомість замість опису), `docs/verification/traceability/VALID-CARDS.json` (S05 `manual.reason`)
- Modify: `docs/site/uk/memory.md`, `docs/site/en/memory.md`:
  - розділ «Локації»: відомості, аспекти, доступність, файл `locations.md`, розбіжності;
  - вилучити «Деталі місць»;
  - `python scripts/check_site.py --rehash memory`.
- Modify: `docs/site/{uk,en}/mcp.md` (`import_plan_and_characters` з `locations_markdown`, `get_templates`)
- Modify: `PLAN.md` (рядок O-13: PR 1 — «на рев'ю» після відкриття PR)

- [ ] **Step 1: Run** `python scripts/check_docs.py && python scripts/check_site.py`. Expected: exit 0.
- [ ] **Step 2: Commit** `docs: відомості місця — сторінка, імпорт, сайт`.

---

Після задачі 5: наскрізне рев'ю гілки цілком, потім rebase на `main`, гейт, `detent cross-review` і PR 1 проти `main`. PR 2 (`place_setting`, дії над розбіжностями) і PR 3 (`scope='places'`) мають окремі плани.
