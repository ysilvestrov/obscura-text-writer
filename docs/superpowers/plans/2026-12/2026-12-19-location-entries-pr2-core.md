# Відомості місця, PR 2 — план ядра (етап `place_setting`)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Після пам'яті кожної сцени з місцями етап `place_setting` роллю «Пам'ять» дописує в картки місць сталу обстановку зі сцени. Однозначний аспект з іншим текстом стає розбіжністю для автора, а повторний запуск для переписаної сцени не лишає її старих слідів.

**Architecture:**
- **Чисте правило** застосування відповіді моделі (§4.2) живе в новому пласкому модулі `src/storygen/location_setting.py`. Пакет `locations/` неможливий: `locations.py` уже модуль.
- **Запис** — одна транзакція `storage/location_setting.py` поверх `storage/locations.py`.
- **Етап** — новий `stage='place_setting'` у `execute_stage`: без версії, як `memory_entities`. Worker вставляє його після кожного завдання `memory`.
- **Обв'язка** (окремий план після рев'ю ядра): чат і MCP, `next_steps`, дії над розбіжностями на сторінці й у MCP, документація й сайт.

**Tech Stack:** Python 3.12, pydantic (strict), FastAPI, SQLite; pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-18-location-entries-design.md`: §4 (етап), §2 (домен), §7 (І2–І4), §8 (PR 2: S04 повтор, S05 розбіжність попри `same_as`, S06 повторний запуск). Готове з PR 1: `location_entries.py` (`LocationEntry`, `LocationConflict`, `norm`, `merge_group`, `current_entries`, `SINGLE_ASPECTS`, `ENTRIES_PER_CARD`, `SOURCES_PER_ENTRY`), `storage/locations.py` (`load_locations`, `_write`, `scene_cards`, `view_locations`, `_shown_by_scene`), `locations_import.py::merge_places` — зразок правила повтору й розбіжності.

## Global Constraints

- **Відповідь моделі:** `{"entries":[{"place":"l<N>","aspect":"<ключ>","text":"…","quote":"…","same_as":"e<N>"|null}]}`, до 30 записів. `aspect` — ключ з `ASPECTS` без `general`, бо модель пише лише обстановку за аспектами.
- **Відкидається запис:**
  - `place` поза переданим переліком;
  - аспект поза списком;
  - `norm(quote)` не є підрядком `norm(<проза сцени>)`;
  - порожній текст;
  - текст понад `ENTRY_TEXT_LIMIT`;
  - текст із розривом рядка.
- **Однозначний аспект** (`SINGLE_ASPECTS`):
  - чинної відомості місця для сцени немає → запис додається;
  - є чинна з тим самим `norm(text)` → повтор: до відомості `model`/`memory` додається джерело цієї сцени, а до `author`/`imported` — нічого;
  - текст інший → `LocationConflict{origin:'memory', scene_id:<сцена>, quote, status:'open'}`, навіть якщо `same_as` вказує на чинну.
  - Розбіжність того самого аспекту й `norm(text)`, що вже є в групі злиття (відкрита чи `kept`), не пишеться вдруге.
- **Інші аспекти:** `same_as` на відомість групи злиття цього місця, або відомість групи того самого аспекту й `norm(text)`, — це повтор. Він додає джерело, як вище. Інакше запис додається.
- **Додана відомість:** `id='le_'+secrets.token_hex(12)`, `origin='memory'`, `availability='from_scene'`, `available_from_scene_id=<сцена>`, `sources=[{scene_id, quote}]`. Вона йде в канонічну картку місця.
- **Джерела:** не більше `SOURCES_PER_ENTRY`; повторне джерело тієї самої сцени не додається.
- **Межа:** картка з `ENTRIES_PER_CARD` відомостями не приймає нових. Пропущені рахуються в `over_cap`, без помилки.
- **Повторний запуск для сцени:**
  - спершу знімаються джерела цієї сцени з відомостей `model`/`memory` і відкриті розбіжності цієї сцени;
  - відомість без джерел видаляється;
  - решта отримує якір — найранішу за позицією сцену серед джерел (`available_from_scene_id`);
  - розбіжність, чий `entry_id` зник, знімається;
  - відомості `author`/`imported` і розбіжності `kept` лишаються.
- **Ключ етапу:** `Scene.place_setting_key = sha256(<id голови prose> + '\n' + ','.join(sorted(location_ids)))`. Етап пропускається без виклику моделі, коли:
  - ключ той самий;
  - у сцени немає місць;
  - немає голови `prose`;
  - сцена — флешбек;
  - сцена — початок серії (біблія).
- **Поле `place_setting_key`** — `str | None`, `exclude_if` для `None`, як `location_source`. Його запис не змінює ревізії сцени й нічого не застарює.
- **Запис застосування:**
  - одна транзакція `BEGIN IMMEDIATE` на свіжому стані;
  - ревізія твору +1 лише коли змінилися картки;
  - `dependent_scene_ids` рахуються як у `change_locations` (`_shown_by_scene` до й після);
  - журнали пам'яті, проза й плани не змінюються (І2).
- **Збій етапу** (провайдер, схема, бюджет) не скасовує пам'ять сцени. Спроба лишається невдалою з помилкою. Запуск іде далі, як для оцінювання (`evaluation`), що вже вставляється після `memory`.
- **Вартість:** етап рахується в перегляді й бюджеті запуску «obscura» і `rebuild_memory`. Ліміт виходу етапу — 4000 токенів.

## Review Focus

- **Сцена переписана, а плитку підтверджує ще сцена 5.** Повторний запуск для сцени 1 знімає лише джерело сцени 1, відомість лишається з якорем сцени 5. Тест у задачі 1.
- **Модель повертає `same_as` на плитку з текстом «лінолеум».** Пишеться розбіжність, а не повтор (S05). Тест у задачі 1.
- **Автор «Лишив наявне» (`kept`), сцену запущено знову з тим самим текстом.** Розбіжність не відкривається. Тест у задачі 1.
- **Цитата, якої немає в прозі (модель перефразувала).** Запис відкинуто й пораховано в `dropped`. Тест у задачі 1.
- **Етап для сцени без змін прози й місць.** Пропуск без виклику моделі й без руху ревізії. Тест у задачі 4.

---

### Task 1: Чисте правило `apply_setting`

**Files:**
- Create: `src/storygen/location_setting.py`
- Test: `tests/test_location_setting.py`

**Interfaces:**
- Consumes: `location_entries.LocationEntry`, `LocationConflict`, `EntrySource`, `norm`, `merge_group`, `current_entries`, `SINGLE_ASPECTS`, `ASPECTS`, `ENTRY_TEXT_LIMIT`, `ENTRIES_PER_CARD`, `SOURCES_PER_ENTRY`; `storage.locations.StoryLocation` (лише тип).
- Produces:
  - `SettingItem` / `SettingResponse` — strict pydantic відповіді (`entries` ≤ 30, `extra='forbid'`).
  - `parse_setting(text: str) -> SettingResponse`. Недійсний JSON чи схема → `ValueError`.
  - `retract_scene(cards: list[StoryLocation], scene_id: str, positions: dict[str,int]) -> list[StoryLocation]`.
  - `apply_setting(cards, scene_id, positions, prose, places: dict[str,str], refs: dict[str,str], items: list[SettingItem], new_id) -> SettingOutcome`. Тут `places` — `l<N>` → id канонічної картки, `refs` — `e<N>` → id відомості, а `new_id(prefix)` дає id (для тестів детермінований).
  - `SettingOutcome{cards, added, repeats, conflicts, dropped, over_cap}`.

- [ ] **Step 1: Тести (RED).** Кожен тест будує картки й позиції вручну й порівнює точні списки `(card, aspect, text, origin, available_from_scene_id, [джерела])` і розбіжностей:
  - `test_single_aspect_without_current_entry_is_added` — `origin='memory'`, `from_scene`, одне джерело;
  - `test_same_text_of_single_aspect_adds_this_scene_as_source` — для `memory`; для `imported` нічого не змінюється;
  - `test_same_as_with_other_text_of_single_aspect_writes_a_conflict` (S05);
  - `test_open_or_kept_conflict_with_same_text_is_not_written_again` — параметризовано `open`/`kept`;
  - `test_other_aspect_same_as_or_same_text_is_a_repeat` і `test_other_aspect_new_text_is_added`;
  - `test_dropped_items` — параметризовано: невідоме місце, аспект `general`, цитати немає в прозі, порожній текст, текст 301 знак, розрив рядка; `dropped` дорівнює 1, картки без змін;
  - `test_full_card_counts_over_cap` — картка з 200 відомостями, запис не додано, `over_cap == 1`;
  - `test_sources_stop_at_twenty`;
  - `test_retract_keeps_entry_confirmed_by_another_scene` (S06): джерела сцен 1 і 5 → після `retract_scene(сцена 1)` одне джерело, якір — сцена 5;
  - `test_retract_drops_entry_without_sources_and_its_conflicts`;
  - `test_retract_keeps_author_imported_and_kept` — відомості `author`/`imported` і розбіжність `kept` лишаються;
  - `test_entry_goes_to_canonical_card_and_repeat_sees_merge_group`;
  - `test_parse_setting_rejects` — параметризовано: не JSON, 31 запис, зайве поле, `same_as` не рядок і не null.
- [ ] **Step 2:** `python -m pytest tests/test_location_setting.py -q`. Очікувано FAIL: немає модуля.
- [ ] **Step 3: Реалізація.** Записи застосовуються по черзі. Кожен наступний бачить уже додані цим самим застосуванням. Чинна відомість однозначного аспекту для сцени береться з `current_entries` по групі злиття місця на позиції сцени.
- [ ] **Step 4:** ті самі тести — PASS; `python -m pytest tests/test_location_entries.py tests/authoring/test_location_import.py -q` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — правило етапу place_setting`.

### Task 2: Запис, ключ і матеріал етапу

**Files:**
- Modify: `src/storygen/domain.py` (поле `Scene.place_setting_key` поруч із `location_source`)
- Create: `src/storygen/storage/location_setting.py`
- Test: `tests/storage/test_location_setting_store.py`

**Interfaces:**
- Consumes: задача 1; `storage/locations.py::load_locations`, `_write`, `scene_cards`, `_shown_by_scene`; `memory/story_time.py::flashback_marked`; `memory/series_start.py` — визначення сцени початку серії. Знайти, як етап `memory` сам визначає флешбек і біблію, і взяти те саме.
- Produces:
  - `setting_key(scene) -> str | None` — `None`, коли немає голови `prose` чи місць.
  - `setting_skip(view, story, scenes, scene) -> str | None` — причина пропуску (`'no_places'`, `'no_prose'`, `'flashback'`, `'series_start'`, `'unchanged'`) або `None`.
  - `setting_material(view, scene) -> SettingMaterial{places: dict[str,str], refs: dict[str,str], places_text: str, prose: str}`. Піддерево верхніх місць сцени — усі канонічні картки, чий шлях починається шляхом кореня місця сцени. На кожне місце рядок `l<N> — <шлях>`, під ним чинні для сцени відомості `e<N> <аспект>: <текст>`. Порядок місць — за шляхом, відомостей — як у `location_lines`.
  - `apply_scene_setting(repo, story_id, scene_id, items, key) -> dict{added, repeats, conflicts, dropped, over_cap, dependent_scene_ids, changed}`. Одна транзакція: свіжий стан → `retract_scene` → `apply_setting` → запис змінених карток, `place_setting_key` і ревізії (+1 лише коли змінилися картки).
- [ ] **Step 1: Тести (RED)** на справжній тимчасовій книзі через наявні фікстури сховища:
  - `test_payload_without_key_is_unchanged` — сцена без ключа серіалізується байт у байт, як до зміни;
  - `test_key_changes_with_prose_head_or_places_only`;
  - `test_skip_reasons` — параметризовано по всіх п'яти причинах і `None`;
  - `test_material_lists_subtree_with_current_entries` — точний `places_text` для «Дім», «Дім / Кухня», «Дім / Вітальня», коли сцена у «Дім / Вітальня»;
  - `test_apply_writes_cards_key_and_revision` — додано відомість: ревізія +1, ключ записано, ревізія сцени та її голови не змінилися;
  - `test_apply_without_card_changes_keeps_revision` — лише повтор джерела `imported`: ревізія та сама, ключ записано;
  - `test_apply_returns_dependent_scenes` — сцена з brief, що бачить місце, отримує `[її id]`;
  - `test_rerun_retracts_this_scene_first` (S06).
- [ ] **Step 2:** RED.
- [ ] **Step 3:** реалізація.
- [ ] **Step 4:** тести задачі — PASS; `tests/storage` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — запис етапу place_setting`.

### Task 3: Запит і виконання етапу

**Files:**
- Create: `src/storygen/generation/resources/place_setting_uk.txt`, `place_setting_en.txt`
- Modify:
  - `src/storygen/generation/context.py` (`build_context`: гілка `place_setting`);
  - `src/storygen/generation/stages.py` (`execute_stage`: розбір і застосування без версії);
  - `src/storygen/providers/requests.py` (структурована схема, ліміт виходу 4000);
  - `src/storygen/providers/policy.py` (`STAGE_POLICY_ROLE['place_setting']='memory'`);
  - `src/storygen/domain.py` (`PromptContract.stage`, якщо Literal цього вимагає);
  - `src/storygen/generation/prompts.py` (за потреби).
- Test: `tests/generation/test_place_setting_stage.py`

**Interfaces:**
- Consumes: задачі 1–2; `execute_stage`; гілку `memory_entities` у `stages.py` як зразок етапу без версії.
- Produces:
  - `build_context(repo, scene_id, 'place_setting', settings)` — системний текст із ресурсу мовою твору; у користувацькому — `places_text` і проза;
  - `execute_stage(..., 'place_setting', ...)` — розбирає відповідь `parse_setting` і застосовує `apply_scene_setting` з ключем на момент побудови контексту;
  - `attempt.context['place_setting']` = підсумок застосування; `state='completed'`;
  - недійсна відповідь → невдала спроба з помилкою «Відповідь етапу обстановки не відповідає схемі», картки без змін.
- **Промпт** — переклад `SYSTEM` з `docs/superpowers/specs/2026-12/2026-12-18-location-entries-probe/probe3b.py:18-29`:
  - аспекти подано ключами з підписами (`floor — покриття підлоги`), бо відповідь містить ключ;
  - `general` у списку немає;
  - en — дослівний переклад тих самих правил.
- [ ] **Step 1: Тести (RED)** з фальшивим шлюзом відповіді:
  - `test_context_has_places_and_prose` — точні перші рядки користувацького тексту;
  - `test_stage_applies_response_and_writes_no_version` — кількість версій сцени та сама, картка має відомість `memory`;
  - `test_invalid_response_fails_without_changes`;
  - `test_policy_role_is_memory` — відмова політики ролі «Пам'ять» відмовляє і цьому етапу;
  - `test_prompts_uk_en_list_the_same_aspect_keys`.
- [ ] **Step 2:** RED.
- [ ] **Step 3:** реалізація.
- [ ] **Step 4:** тести задачі — PASS; `tests/generation/test_model_policy_stages.py tests/test_roles.py` — PASS.
- [ ] **Step 5:** коміт `feat: відомості місця — етап place_setting у запиті й виконанні`.

### Task 4: Етап у запусках «obscura» і `rebuild_memory`

**Files:**
- Modify:
  - `src/storygen/generation/worker.py` (`enqueue`: завдання `place_setting` після кожного `memory`; `_execute`: пропуск за `setting_skip`, без падіння мапи голів; збій не зупиняє запуск);
  - `src/storygen/generation/readiness.py` (кількість викликів і роль);
  - `src/storygen/generation/memory_build.py` (`memory_cost` + виклики `place_setting`; `plan_fingerprint` охоплює їх).
- Test: `tests/generation/test_place_setting_run.py`; правки наявних тестів кількості викликів — лише з поясненням у звіті.

**Interfaces:**
- Consumes: задачі 2–3; вставку оцінювання після `memory` (`worker.py:140-148`) як зразок.
- Produces:
  - запуски «obscura» (`scene`, `remaining`) і `rebuild_memory` мають завдання `place_setting` після `memory` для кожної сцени з місцями;
  - пропущене завдання має стан «пропущено» з причиною й без виклику моделі;
  - перегляд рахує ці виклики.
- [ ] **Step 1: Тести (RED):**
  - `test_rebuild_memory_tasks_have_place_setting_after_memory_for_scenes_with_places` — точний список `(scene, stage)`;
  - `test_unchanged_scene_is_skipped_without_a_call` — шлюз не викликано, ревізія та сама;
  - `test_failed_place_setting_keeps_memory_and_run_goes_on` — `memory` наступної сцени виконано;
  - `test_preview_counts_place_setting_calls` — точне число викликів і вартість для 3 сцен, з них 2 з місцями;
  - `test_fingerprint_changes_with_place_setting_cost`.
- [ ] **Step 2:** RED.
- [ ] **Step 3:** реалізація.
- [ ] **Step 4:** повний гейт: `python scripts/check_docs.py && python -m pytest -q -n auto -m "not serial" && python -m pytest -q -m serial` — 0 failed.
- [ ] **Step 5:** коміт `feat: відомості місця — place_setting у запусках`.

Документація (LOCATION-ENTRIES S04–S06, трасування, сайт), чат і MCP, `next_steps`, дії над розбіжностями — у плані обв'язки після рев'ю ядра. Нові тести ядра тимчасово трасуються в LOCATION-ENTRIES S01, якщо цього вимагає `check_docs`.
