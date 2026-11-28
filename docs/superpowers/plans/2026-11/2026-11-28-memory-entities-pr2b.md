# Учасники записів пам'яті, PR 2b (запуск розмітки, чат і вимірювання): план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Стара пам'ять отримує учасників і локації дією «Розмітити сутності пам'яті». Дія йде або оплачуваним запуском моделлю ролі «Пам'ять» (перегляд вартості, відбиток плану, `calls_bound`), або з чату через MCP без оплати моделей Obscura. Результат застосовується через накладку PR 2a. PR 2b (на `main`) — Task 1–4. Вимірювання `product_entities` (Task 5) іде окремо, на локальній гілці, яку ніколи не зливають. Воно вирішує, чи робити PR 3.

**Architecture:** Обв'язка стоїть на ядрі PR 2a в тому вигляді, в якому воно злите в `main` 6124e584: `book_claims`, `entity_resolver`, `apply_entity_marks`, `clear_entity_marks` і `EntityResolver`. Частини діляться так:
- **Чисте ядро розмітки** (`memory/entity_marking.py`, без IO): записи-цілі, каталог із короткими ID, текст запиту, контракт відповіді, розбір і групування. Його спільно використовують запуск, чат і обв'язка бенчмарку.
- **Шар сховища** (`storage/memory_entities.py`) дає:
  - цілі з голів пам'яті кожного родоводу;
  - каталог;
  - підготовку пакета з правилом P2 і відсівом Р10.
- **Запуск** (`generation/entities_run.py`) повторює механіку `generation/extract_run.py`: контрольна точка, виклик зараховується до надсилання, далі повтор, поділ навпіл і пропуск. Після кожної групи результат застосовується через `apply_entity_marks`.
- **Чат** (`application/chat_entities.py`) іде тим самим контрактом за курсором `after`.
- **Вимірювання** — не в PR 2b. Воно йде на локальній гілці `claude/memory-entities-measure`, яку ніколи не зливають і не відправляють (Р-О1), і не змінює копії бази. У `main` згодом іде лише docs-PR з агрегатами.

**Tech Stack:** Python 3.12, pydantic, FastAPI, SQLite (без міграції), FastMCP (міст), vanilla JS (лише підпис рядка запуску), pytest.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-27-memory-entities-design.md` (затверджено 27.11.2026, з «Поправкою 2026-11-28»): §4 (запуск і чат), §5 (лише MCP `start_run`), §6 (вимірювання), §8 (І4, І5), §9, питання власнику 1. Попередній план — `docs/superpowers/plans/2026-11/2026-11-28-memory-entities-pr2.md` (перелік PR 2b і рішення Р1–Р16). Журнал PR 2a — `.superpowers/sdd/2026-11-28-memory-entities-pr2/progress.md` у worktree `me-pr2a` (рішення P1–P3 і відкладене).

## Поділ (pr-slicing)

PR 2b — це обв'язка над ядром PR 2a. Ядро злите й пройшло наскрізне рев'ю: фінальне рев'ю PR 2a, виправлення до 3ed760cb, verify 5617 passed. Ділиться так (рішення контролера Р-О1):

| Що | Гілка | Куди | Задачі |
|---|---|---|---|
| PR 2b: розмітка, запуск, чат, SPEC, сайт | `claude/memory-entities-pr2b` | PR на `main` | Task 1–4 |
| Обв'язка вимірювання з хмарними викликами | `claude/memory-entities-measure`, локальна, від голови `main` після злиття PR 2b, ніколи не зливається й не відправляється | — | Task 5, кроки 1–7 |
| Звіт вимірювання: лише агрегати | `claude/memory-entities-measure-report` від `main` | docs-PR на `main` | Task 5, крок 8 |

У PR 2b чотири задачі, тож поріг «близько чотирьох» не перевищено. Task 3–4 будують на чистому ядрі Task 1–2 цього ж плану, тож план один. Рефакторингу немає. Помічники `extract_run` імпортуються, а не переносяться (Р23), тож правило «рефакторинг окремим PR» не зачеплене.

## Рішення, ухвалені в плані (без питань власнику)

Нумерація продовжує Р1–Р16 плану PR 2a.

| # | Рішення | Причина |
|---|---|---|
| Р17 | **Цілі** — `candidate_events` голів пам'яті родоводів. Для кожного листа родоводу (активна сцена, яка не є предком жодної іншої активної сцени за `book/lineage.py::lineage_map`) береться найближча сцена з головою `memory`: сам лист, а якщо в нього немає голови, то його предки від останнього. Голови без повторів, записи без дублікатів за `claim_id` (новіша сцена перемагає). Порядок — `(scene_number, claim_id)`, де `scene_number` — номер сцени походження запису (`source_version_id` → сцена, як `source_number` у `generation/context.py`). | §4 і рев'ю спеки № 1 (BOOK-LINEAGE: за A1, B1, A2, B2 — голови A2 і B2). У книзі-ланцюжку це одна остання голова. Цілі вужчі за `book_claims` (Р9), що закриває відкладене зауваження про продуктивність `book_claims` для цілей. |
| Р18 | **Правило повторного запуску (P2).** Запуск і чат ніколи не стирають розмітки моделі. Для кожного поля порожня відповідь лишає наявне поле запису `model`. Запис, для якого модель нічого не дала, а запису накладки немає, не потрапляє в пакет і рахується як `nothing_found`. Стирають лише `clear_entity_marks` або правка автора. | P2: порожній пакетний запис видаляє наявну позначку моделі. Повторний запуск на записі з учасниками, але без локацій (він знову ціль), стер би учасників. |
| Р19 | **Відсів (Р10).** Перед кожним `apply_entity_marks` пакет перевіряється за свіжим `book_claims`, картками й локаціями. Запис поза книгою пропускається з причиною `SKIP_GONE`. ID видаленої картки чи локації відкидається. Якщо після цього не лишилося нічого, запис пропускається з причиною `SKIP_IDS_GONE`. Якщо `apply_entity_marks` усе ж дає `ValueError` (гонка між відсівом і транзакцією), записи групи пропускаються з текстом помилки. Друге поспіль `RevisionConflict` пропускає записи групи з причиною `SKIP_CONFLICT`. | Сховище суворе (Р10), а запуск має давати підсумок. Відсів не робить нових викликів. |
| Р20 | **Підсумок** — `{marked: int, nothing_found: int, skipped: [{claim_id, reason}], partial: bool, calls: int, cost_usd}`. Поле `marked` — кількість записів, які змінив `apply_entity_marks`. | §4 дає `{marked, skipped}`. Без `nothing_found` автор не відрізнить «модель нічого не знайшла» від «нічого не робили». |
| Р21 | **Курсор чату `after`** замість номера групи. Група — перші цілі з ключем `(scene_number, claim_id)` більшим за ключ запису `after`, до межі групи. Відповідь задачі несе `next_after`, а для останньої групи — `null`. | Після застосування групи цілі зменшуються, і номери груп зсуваються. Запис, де модель нічого не знайшла, лишається ціллю, тож номер 0 крутився б нескінченно. Відхилення від сигнатури §4 — див. Р-О4. |
| Р22 | `MAX_GROUP_RECORDS = 60` записів у групі. Групи жадібні за порядком цілей, поки запит вміщається в `max_input_chars` і контекст ролі. Запис, що не вміщається сам, пропускається в перегляді з причиною `SKIP_INPUT_LIMIT`/`SKIP_CONTEXT_LIMIT` (з `characters/extract.py`). Текст пропуску за вичерпаним лімітом — `SKIP_BOUND = 'вичерпано ліміт викликів'`, як у §4. | Каталог за час запуску не росте (на відміну від CHARACTER-EXTRACT), тож межа групи — реальний запит. Обмеження кількості тримає розмір відповіді. |
| Р23 | `entities_run` імпортує з `generation/extract_run.py` помічники `_Announced`, `_cost_nanos`, `_unsent`, `_save_checkpoint`, `_finish`, `_cancelling`, `CALL_FAILURES` і `UNSENT_FAILURES` без перенесення. | Та сама механіка §4. Перенесення в спільний модуль — це рефакторинг, і він ішов би окремим PR (pr-slicing). |
| Р24 | Із UI у 2b лише підпис етапу в рядку запуску: `run-progress.js::STAGES` + `run_progress.stage_memory_entities` (uk/en). Діалог, пункти меню й кнопка «Сутності…» — у PR 3. | Запуск із чату видно в рядку запуску застосунку. Без підпису там стоїть сирий ID етапу. |
| Р25 | **Сайт:** оновлюються `docs/site/{uk,en}/mcp.md` (дія `memory_entities` у «Запуски Obscura з чату» і етап у «Етапи сцени з чату») та `docs/site/{uk,en}/memory.md` (речення «у старих записів рядка «Учасники» немає» більше не завжди правда). | Р11 відклав сайт до 2b за умови видимості. MCP-інструменти користувач бачить через чат, а `mcp.md` уже перелічує дії `start_run`. |
| Р26 | Маршрути чату розмітки не мають перевірки режиму написання: усі режими, як у §4. `external_origin` відповіді приймається для однаковості з `save_stage_result`, але не зберігається, бо накладка має лише `source='model'`. | §4: «доступно в усіх режимах написання». Розмітка не пише тексту твору. |
| Р27 | `POST /api/stories/{id}/memory-entities/preview` (без тіла) і `POST .../chat-result` long-prose guard захищає автоматично, бо це записувальні маршрути. `GET .../chat-task` додається в `GENERATIVE_GET`. | `web/long_prose_guard.py`: тест обходить таблицю маршрутів і падає на незахищеному маршруті, який збирає контекст моделі. |
| Р28 | **Вимірювання не пише в копію бази.** Розмітка зберігається окремим файлом `C:\tmp\rag-bench\me\overlay-<story8>.json` поряд із копією (лише `claim_id`, ID карток і локацій, метадані моделі). У бенчмарку вона перетворюється на `EntityResolver` у пам'яті. | Базовий `product` на тій самій копії лишається відтворюваним. Копія `C:\tmp\rag-bench\data` не змінюється. |
| Р29 | **Сцена «у плані» для `product`** — перша пізніша сцена (за номером), де ціль є серед `scene.product.items`. Запит — `f'{plan} {paraphrase}'`, підставлений у `SelectionInput.query_text` через `dataclasses.replace`. | `product` читає запит із `scene.product`, а не з `plan_text`. Правило «ціль серед кандидатів продуктового відбору» точніше для продукту, ніж `_eligible` з #309. Порівняння парне на тих самих сценах. |
| Р30 | Запис-ціль у запиті позначає, що потрібно: «потрібно: учасники, локації», «потрібно: учасники» чи «потрібно: локації». `resolve_answers` відкидає поля, яких не просили. У книзі без карток учасників не просять, у книзі без карток локацій не просять локацій, а книга без жодних карток перегляду не готова. | Менше шуму й вартості. Поле, якого не просили, однаково не перемогло б подію (Р5). |
| Р31 | Контрольна точка зберігає записи груп (`EntityRecord` у JSON), закріплені ID голів пам'яті та каталог із короткими ID. Відновлення читає групи з контрольної точки, не з книги. | Короткі ID і тексти мають лишатися сталими між викликами й після перезапуску. Розмір — сотні записів, як і стан CHARACTER-EXTRACT. |
| Р32 | **Запис без сцени походження.** Буває так, що `source_version_id` не веде до прози активної сцени: знімок початку серії (`source_number` дає 0), запис автора без прози, версію не прочитати. Тоді `scene_number = 0` (такі записи стоять першими), `scene_id` — сцена голови пам'яті, з якої взято запис, `source_version_id` лишається, але в `input_refs` не йде. Етап (`execute_stage(scene_id=...)`) і рейтинг тоді беруть сцену голови. | У дослідженні 27.11 таких записів 12 в основному творі. Без правила `EntityRecord.scene_id` і рейтинг за сценами походження не визначені. |
| Р33 | **Ключі курсора.** `entity_targets` повертає ще й `keys: dict[claim_id, (scene_number, claim_id)]` для **всіх** кандидатів голів родоводів, а не лише цілей. Курсор `after` шукається там. | Після повністю розміченої групи `next_after` уже не ціль. Пошук лише серед цілей давав би `STALE_CURSOR` на щасливому шляху. |

**Поза планом (свідомо):** відкладені зауваження PR 2a «еталон покриває лише запит, що вміщається» і «картки розбираються двічі на збирання таблиці» не стосуються запуску. Вони лишаються в журналі як відкладені. `apply_entity_marks` і далі викликає `book_claims` у транзакції, а Р19 — ще раз до неї. Час одного `book_claims` на копії основного твору вимірюється в Task 5 і записується у звіт.

## Global Constraints

- **Обмеження вимірювання (обов'язкові).** Оригінал дослівно, як його поставив власник:
  - the live DB `data/storygen.sqlite3` is read-only — measurement uses only the copy in `C:\tmp\rag-bench\data`;
  - reports and the repo contain only IDs, codes and aggregates, never texts of the works;
  - cloud model calls only on approved works (main `039b7438`, test A `858693d4`);
  - cumulative caps Voyage $1 and Anthropic $5;
  - measurement code/calls never in main app runtime or the Store build;
  - no API keys in chat, `.env` stays out of git.

  Українською те саме:
  - живу базу `data/storygen.sqlite3` лише читаємо; вимірювання працює тільки з копією в `C:\tmp\rag-bench\data`;
  - звіти й репозиторій містять лише ID, коди й агрегати, ніколи не тексти творів;
  - хмарні виклики моделей — лише на погоджених творах: основний `039b7438` і тест A `858693d4`;
  - сукупні межі: Voyage $1, Anthropic $5;
  - код і виклики вимірювання ніколи не потрапляють у runtime застосунку чи збірку Store;
  - жодних API-ключів у чаті; `.env` лишається поза git.
- Код вимірювання з хмарними викликами не потрапляє ні в `main`, ні в збірку Store: ні в PR 2b, ні в docs-PR звіту (Р-О1).
- Сукупні витрати ведуться в журналі `C:\tmp\rag-bench\spend.json` (станом на 28.11: Anthropic $0,169, Voyage $0,011). Кожен хмарний виклик Task 5 спершу проходить `SpendLedger.check`, потім `SpendLedger.record`. Межа одного прогону розмітки — `--anthropic-max-usd 0.50`.
- Накладка не змінює журналів, текстів, `claim_id` і доказів (І3). Пакет моделі ніколи не перезаписує запису `author` (І4). Запуск і чат ніколи не стирають розмітки моделі (Р18).
- Запуск не робить більше `calls_bound = 2 × груп + 2` викликів, зокрема після відновлення й перезапуску (І5). Один активний запуск `memory_entities` на книгу. Перегляд нічого не записує.
- Відбиток плану: sha256 канонічного JSON (`sort_keys=True, ensure_ascii=False, separators=(',',':'), default=str`) з полів `groups` (ID записів), `skipped`, `memory_ids`, `cards` (`characters_version_id`), `locations` (`cards_digest(view.locations)`), `executor` (provider, model, base_url, max_input_chars, max_output_tokens, context_tokens), `tariff`, `budget_limit_nanos`, `calls_bound`, `cost`. Давній відбиток дає 409 `ENTITIES_PLAN_CHANGED`. Запит від моста без відбитка дає 409 `ENTITIES_PLAN_REQUIRED`.
- Виконавець — роль «Пам'ять» (`get_role_settings(...)['memory']`) з `temperature = 0.2`. Промпт `memory_entities_v1` мовою твору (uk/en). Політика моделі — роль `memory`, рейтинг запиту рахується за сценами походження записів групи.
- Запуск і чат дозволені в режимах `chat`, `obscura` і `author` (`RUN_MODE_WRITES['memory_entities'] = False`).
- Книга без карток має запит, межі й схему memory без змін (І6). Цей PR етапу memory не торкається.
- Тести мають `@pytest.mark.req('MEMORY-ENTITIES')` на кожній функції, крім `tests/retrieval_bench/` (там req не ставиться, як у наявних тестах бенчмарку). Scenario `MEMORY-ENTITIES-S08` має запис у `docs/verification/traceability.json`. `python scripts/check_docs.py` має бути зеленим, `python scripts/check_site.py --rehash mcp` і `--rehash memory` — після правки обох мовних версій.
- Документація українською; маркери OpenSpec англійською. Повідомлення про помилки сервера українською, як у сусідніх модулях.
- Windows: повний pytest і `scripts/verify.py` запускати з короткого шляху `C:/tmp/me2b` (detached worktree на потрібний коміт, junction на `.venv` і `frontend/node_modules`; перед `git worktree remove` прибрати junction через `cmd /c rmdir`), а не з `.claude/worktrees/me-pr2b`.

## Review Focus

1. **Повторний запуск на записі, де модель знайшла лише одне поле або нічого.** Наявні учасники моделі не стираються, а запис без нічого рахується в `nothing_found`. Тест у Task 1 (`prepare_entity_marks`) і Task 3 (запуск).
2. **Книга змінилася між викликом групи й застосуванням:** пам'ять перебудовано й запису вже немає, або картку видалено. Запис пропускається з причиною, решта групи застосовується, запуск не падає на 400. Тест у Task 3.
3. **Автор правив запис у таблиці під час запуску.** Конфлікт ревізії перечитується один раз, запис автора лишається (І4), а друге поспіль `RevisionConflict` пропускає групу з причиною й не спалює викликів. Тест у Task 3.
4. **Чат узяв завдання, а книга змінилася до відповіді** (нова голова пам'яті, нова картка, зник запис курсора `after`). Відповідь відхиляється 409, і нічого не застосовується. Тест у Task 4.
5. **Книга з картками персонажів, але без карток локацій, і навпаки.** Перегляд просить лише можливе поле. Книга без жодних карток дає «не готово» з причиною. Тест у Task 1 і Task 2.

---

### Task 1: Чисте ядро розмітки, цілі й підготовка пакета

**Files:**
- Create: `src/storygen/memory/entity_marking.py`
- Modify: `src/storygen/storage/memory_entities.py`: `lineage_memory_heads`, `entity_targets`, `entity_catalogue`, `prepare_entity_marks`, константи пропусків.
- Create: `src/storygen/generation/resources/memory_entities_uk_v1.txt`, `src/storygen/generation/resources/memory_entities_en_v1.txt`
- Modify: `src/storygen/language.py` (`PROMPTS['memory_entities_v1'] = ('storygen.generation', 'memory_entities', BOTH)`)
- Modify: `SPEC.MD`:
  - MEMORY-ENTITIES: пункт «Розмітка старих записів (PR 2b)» — цілі (Р17, Р32), каталог, контракт `records[{record, participants, locations}]`, підготовка пакета (Р18, Р19);
  - Scenario S08 у першій редакції: GIVEN, WHEN і перший THEN блоку нижче.
- Modify: `docs/verification/traceability.json` (S08 з тестами цієї задачі)
- Test: `tests/memory/test_entity_marking.py`, `tests/storage/test_memory_entities_targets.py`

**Scenario S08.** Кожна задача дописує свій рядок у тому самому коміті, що й код. Повний текст після Task 4:

```text
<a id="memory-entities-s08"></a>
#### Scenario: MEMORY-ENTITIES-S08 — Запуск розмітки й чат
- GIVEN твір із пам'яттю, записам якої бракує учасників чи локацій, і роль «Пам'ять»
- WHEN автор переглядає й запускає розмітку з показаним відбитком плану або чат проходить її групами
- THEN цілі SHALL бути кандидатами голів пам'яті кожного родоводу без записів автора, а пакет SHALL не стирати наявної розмітки моделі порожньою відповіддю й SHALL пропускати з причиною запис, якого вже немає        [Task 1]
- AND перегляд SHALL нічого не записувати й показувати групи, `calls_bound = 2 × груп + 2` і вартість, а давній відбиток SHALL давати 409        [Task 2]
- AND запуск SHALL застосовувати кожну групу через накладку джерела `model`, не перевищувати `calls_bound` і завершуватися підсумком `{marked, nothing_found, skipped}`        [Task 3]
- AND чат SHALL отримувати ту саму групу з інструкціями й каталогами за курсором `after` і застосовувати відповідь тим самим контрактом без оплати моделей Obscura у будь-якому режимі написання; давнє завдання SHALL давати 409.        [Task 4]
```

Позначки `[Task N]` у SPEC не переносяться.

**Interfaces:**
- Consumes (PR 2a): `book_claims(view, story_id)`, `entity_resolver(view, story, peek=False)`, `_known_cards`, `EntityResolver.of`, `candidate_events(journal)`, `memory.kinds._journal(view, memory_id)`, `book.lineage.lineage_map(story, scenes)`, `memory.series_start.source_number`, `storage.locations.catalogue_cards`, `characters.names.card_names`, `storage.scene_cast.view_cards`.
- Produces (`memory/entity_marking.py`):
  - `CATEGORY_LABELS = {'uk': {'facts': 'факт', 'open_threads': 'лінія', 'timeline': 'хронологія', 'character_states': 'стан'}, 'en': {'facts': 'fact', 'open_threads': 'thread', 'timeline': 'timeline', 'character_states': 'state'}}`;
  - `MAX_GROUP_RECORDS = 60`;
  - `@dataclass(frozen=True) EntityRecord(claim_id: str, category: str, text: str, quote: str | None, scene_id: str, scene_number: int, source_version_id: str, needs_participants: bool, needs_locations: bool)` з `to_json() -> dict` і `@classmethod from_json(data) -> EntityRecord`;
  - `@dataclass(frozen=True) Catalogue(cards: tuple[tuple[str, str, tuple[str, ...]], ...], locations: tuple[tuple[str, str], ...])`: картка — `(card_id, name, other_names)`, локація — `(location_id, path)`. Методи:
    - `card_numbers() -> dict[str, str]` (`'c1' → card_id` у порядку `cards`);
    - `location_numbers() -> dict[str, str]` (`'l1' → location_id`);
    - `to_json()`, `from_json()`;
  - `catalogue_text(catalogue, language) -> str`: рядки `c1: Оля; інші імена: Ольга, Олька` (без `інші імена`, якщо їх немає) і `l1: Маяк / ліхтарна`, під заголовками «Каталог персонажів:» і «Каталог локацій:» (en: `Character catalogue:`, `Location catalogue:`). Порожній розділ — `(порожньо)` / `(empty)`;
  - `records_text(records, language) -> str`: `r1 [факт, сцена 12; потрібно: учасники, локації]: <текст> — «<цитата>»` (без цитати — без « — «…»»); en: `[fact, scene 12; needed: participants, locations]`;
  - `class EntityAnswer(BaseModel, extra='forbid')`: `record: str`, `participants: list[str] = Field(default_factory=list, max_length=50)`, `locations: list[str] = Field(default_factory=list, max_length=20)`;
  - `class EntityResponse(BaseModel, extra='forbid')`: `records: list[EntityAnswer] = Field(max_length=500)`;
  - `MARK_PROTOCOL = 'Відповідь розмітки не відповідає контракту'`;
  - `parse_entity_response(text: str) -> EntityResponse`: JSON-об'єкт за контрактом, інакше `ValueError(MARK_PROTOCOL + ': ' + коротка причина)`;
  - `resolve_answers(response: EntityResponse, records: list[EntityRecord], catalogue: Catalogue) -> dict[str, tuple[list[str], list[str]]]`: `r<N>` → `claim_id` (N за порядком `records`, з 1), `c<N>`/`l<N>` → ID. Невідомі короткі ID й записи відкидаються, повтори знімаються зі збереженням порядку, поле, якого не просили (Р30), стає `[]`. Запис без відповіді в результат не входить. Регістр коротких ID не важливий;
  - `plan_entity_groups(records: list[EntityRecord], fits: Callable[[list[EntityRecord]], bool], max_records: int = MAX_GROUP_RECORDS) -> tuple[list[list[EntityRecord]], list[EntityRecord]]` — жадібно за порядком; запис, що не вміщається сам, потрапляє в другий список.
- Produces (`storage/memory_entities.py`):
  - `SKIP_GONE = 'запису вже немає в пам’яті твору'`;
  - `SKIP_IDS_GONE = 'картки чи локації запису видалено під час розмітки'`;
  - `SKIP_CONFLICT = 'твір змінювався під час застосування; запустіть розмітку знову'`;
  - `lineage_memory_heads(view, story_id) -> list[tuple[str, str]]` (Р17, пари `(scene_id голови, memory_version_id)`, порядок листів за позицією);
  - `@dataclass(frozen=True) TargetSet(records: list[EntityRecord], memory_ids: list[str], keys: dict[str, tuple[int, str]])`;
  - `entity_targets(view, story) -> TargetSet`:
    - `records` — цілі (Р17). Запис береться, якщо в нього немає запису `author` і йому бракує чинних учасників (лише `facts`/`open_threads`/`timeline` і лише в книзі з картками) або чинних локацій (лише в книзі з картками локацій). Позначки `needs_*` ставляться за цим;
    - `memory_ids` — ID голів;
    - `keys` — ключі `(scene_number, claim_id)` усіх кандидатів голів (Р33);
    - запис без сцени походження — за Р32;
  - `entity_catalogue(view, story) -> Catalogue` — картки `view_cards(view)` у порядку версії, `card_names(card)` без основного імені, локації `catalogue_cards(view.locations)`;
  - `@dataclass PreparedMarks(marks: dict[str, tuple[list[str], list[str]]], skipped: list[tuple[str, str]], nothing_found: list[str])`;
  - `prepare_entity_marks(view, story, resolved: Mapping[str, tuple[list[str], list[str]]], asked: Iterable[str]) -> PreparedMarks`. Правила:
    - Р18: для кожного поля порожня нова відповідь лишає поле наявного запису `model`; запис `author` пропускається мовчки (І4);
    - запис з `asked`, якого немає в `resolved` і в якого порожні обидва поля без наявного запису, потрапляє в `nothing_found`;
    - Р19: один прохід `book_claims`, ID поза `_known_cards` і `view.locations` відкидаються.

- [ ] **Step 1: Write the failing tests** (кожна функція з `@pytest.mark.req('MEMORY-ENTITIES')`)

```python
# tests/memory/test_entity_marking.py
CAT = Catalogue(cards=(('card-ola', 'Оля', ('Ольга',)), ('card-petro', 'Петро', ())), locations=(('loc-1', 'Маяк / ліхтарна'),))
R = lambda cid, cat='facts', p=True, l=True: EntityRecord(cid, cat, 'текст', 'цитата', 's1', 3, 'v1', p, l)

def test_catalogue_text_uses_short_ids_and_other_names():
    text = catalogue_text(CAT, 'uk')
    assert 'c1: Оля; інші імена: Ольга' in text and 'c2: Петро' in text and 'l1: Маяк / ліхтарна' in text
    assert 'card-ola' not in text

def test_records_text_names_what_is_needed():
    text = records_text([R('a', p=False)], 'uk')
    assert text.startswith('r1 [факт, сцена 3; потрібно: локації]: текст — «цитата»')

def test_resolve_maps_short_ids_and_drops_unknown_and_unasked():
    response = parse_entity_response('{"records":[{"record":"R1","participants":["c2","c9","c2"],"locations":["l1"]},'
                                     '{"record":"r7","participants":["c1"]}]}')
    assert resolve_answers(response, [R('a', l=False)], CAT) == {'a': (['card-petro'], [])}

def test_state_never_gets_participants():
    response = parse_entity_response('{"records":[{"record":"r1","participants":["c1"],"locations":["l1"]}]}')
    assert resolve_answers(response, [R('s', 'character_states', p=False)], CAT) == {'s': ([], ['loc-1'])}

@pytest.mark.parametrize('text', ['[]', '{"records":[{"record":"r1","extra":1}]}', 'не json'])
def test_structural_error_is_a_protocol_failure(text):
    with pytest.raises(ValueError, match=MARK_PROTOCOL):
        parse_entity_response(text)

def test_groups_are_greedy_capped_and_unfit_alone_is_reported():
    records = [R(str(i)) for i in range(5)]
    groups, unfit = plan_entity_groups(records, lambda g: len(g) <= 2 and g[0].claim_id != '4', max_records=60)
    assert [[r.claim_id for r in g] for g in groups] == [['0', '1'], ['2', '3']] and [r.claim_id for r in unfit] == ['4']
    assert len(plan_entity_groups([R(str(i)) for i in range(61)], lambda g: True)[0][0]) == 60
```

```python
# tests/storage/test_memory_entities_targets.py (фікстури — як у tests/storage/test_memory_entities_store.py)
def test_targets_are_heads_of_every_lineage(tmp_path):
    # перемежовані арки A1, B1, A2, B2: цілі — кандидати голів A2 і B2, без дублікатів за claim_id
    targets = entity_targets(repo.context_view(story.id), repo.get_story(story.id))
    assert set(targets.memory_ids) == {a2.heads['memory'], b2.heads['memory']}
    assert len({r.claim_id for r in targets.records}) == len(targets.records)

def test_keys_cover_every_candidate_not_only_targets(tmp_path):  # Р33
    targets = entity_targets(view, story)  # claim-done уже має учасників і локації
    assert 'claim-done' in targets.keys and 'claim-done' not in {r.claim_id for r in targets.records}

def test_record_without_a_source_scene_takes_the_head_scene(tmp_path):  # Р32: книга серії, запис зі знімка початку
    record = next(r for r in entity_targets(view, story).records if r.claim_id == series_claim)
    assert (record.scene_number, record.scene_id) == (0, head_scene.id)

def test_chain_book_uses_the_last_memory_head_only(tmp_path): ...  # остання сцена без пам'яті -> передостання голова
def test_author_mark_and_complete_records_are_not_targets(tmp_path): ...
def test_no_location_cards_means_participants_only(tmp_path):
    assert all(r.needs_locations is False for r in records)
def test_no_character_cards_means_locations_only(tmp_path):
    assert all(r.needs_participants is False for r in records)

def test_empty_answer_keeps_existing_model_fields(tmp_path):
    # запис уже має model participants=['c-ola'], локацій немає; модель повернула ([], [])
    prepared = prepare_entity_marks(view, story, {'claim-x': ([], [])}, asked=['claim-x'])
    assert prepared.marks == {} and prepared.nothing_found == []  # наявний запис не стирається й не дублюється
    prepared = prepare_entity_marks(view, story, {'claim-x': ([], ['loc-1'])}, asked=['claim-x'])
    assert prepared.marks == {'claim-x': (['c-ola'], ['loc-1'])}

def test_nothing_found_for_a_record_without_a_mark(tmp_path):
    assert prepare_entity_marks(view, story, {}, asked=['claim-y']).nothing_found == ['claim-y']

def test_gone_record_and_deleted_ids_are_skipped_with_reasons(tmp_path):
    prepared = prepare_entity_marks(view, story, {'gone': (['c-ola'], []), 'claim-z': (['deleted-card'], [])},
                                    asked=['gone', 'claim-z'])
    assert prepared.skipped == [('gone', SKIP_GONE), ('claim-z', SKIP_IDS_GONE)]

def test_author_mark_is_left_untouched(tmp_path):
    assert 'claim-a' not in prepare_entity_marks(view, story, {'claim-a': (['c-petro'], [])}, asked=['claim-a']).marks
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python -m pytest tests/memory/test_entity_marking.py tests/storage/test_memory_entities_targets.py -q`
Expected: FAIL (`ImportError: entity_marking`).

- [ ] **Step 3: Implement `memory/entity_marking.py`, the storage functions and the prompts.** Промпт (uk і en, змістовно однакові): роль — розмітити кожен запис `r<N>` учасниками (ID `c<N>` персонажів, які діють чи про яких ідеться в записі) і локаціями (ID `l<N>` місць, де відбувається подія чи де діє стан). Брати лише ID з каталогів, давати лише поля з «потрібно», порожній список — якщо таких немає. Відповідь — тільки JSON `{"records":[{"record":"r1","participants":["c2"],"locations":["l1"]}]}`. Запис, якого модель не розмітила, можна не повертати.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python -m pytest tests/memory/test_entity_marking.py tests/storage/test_memory_entities_targets.py tests/storage/test_memory_entities_store.py -q; .venv/Scripts/python scripts/check_docs.py`
Expected: PASS; `check_docs` OK (S08 має запис traceability). Run also `tests/test_language*.py`, if the prompt registry has a test that checks resource files exist for every key.

- [ ] **Step 5: Commit**

```bash
git add src/storygen/memory/entity_marking.py src/storygen/storage/memory_entities.py src/storygen/generation/resources/memory_entities_*_v1.txt src/storygen/language.py SPEC.MD docs/verification/traceability.json tests/memory/test_entity_marking.py tests/storage/test_memory_entities_targets.py
git commit -m "feat(memory): цілі, каталог і контракт розмітки сутностей (MEMORY-ENTITIES-S08)"
```

---

### Task 2: Контекст групи й перегляд із відбитком

**Files:**
- Create: `src/storygen/generation/entities_context.py`
- Create: `src/storygen/generation/entities_plan.py`
- Modify: `src/storygen/providers/requests.py` (стадія `memory_entities` у `structured`, модель `EntityResponse`)
- Modify: `src/storygen/providers/policy.py` (`STAGE_POLICY_ROLE['memory_entities'] = 'memory'`, `MULTI_SCENE_STAGES` + `memory_entities`)
- Modify: `src/storygen/generation/broken_text.py` (`REJECT` + `memory_entities`)
- Modify: `src/storygen/web/routes_memory_entities.py` (`POST /api/stories/{story_id}/memory-entities/preview`)
- Modify: `SPEC.MD` (MEMORY-ENTITIES: перегляд, відбиток, `calls_bound`, причини неготовності, маршрут; рядок S08 [Task 2]), `docs/verification/traceability.json`
- Test: `tests/generation/test_entities_plan.py`

**Interfaces:**
- Consumes: Task 1 (`EntityRecord`, `Catalogue`, `catalogue_text`, `records_text`, `plan_entity_groups`, `entity_targets -> TargetSet`, `entity_catalogue`); `characters/extract.py::SKIP_INPUT_LIMIT`, `SKIP_CONTEXT_LIMIT`; `characters/extract_plan.py::NO_BUDGET_LIMIT`, `_tariff`; `generation/audit_cost.py::CLOUD`, `upper_bound`; `generation/readiness.py::_check_model_policy`; `providers/policy.py::request_rating`, `ModelPolicyBlocked`; `storage/locations.py::cards_digest`.
- Produces (`entities_context.py`):
  - `MARK_TEMPERATURE = 0.2`;
  - `NO_MEMORY_ROLE = "Налаштуйте роль «Пам'ять»: розмітка сутностей пам'яті йде її моделлю"`;
  - `resolve_marker(roles: Mapping[str, RoleSettings]) -> RoleSettings | None` (роль `memory` з `temperature=0.2` через `model_copy`, `None` без моделі);
  - `build_entities_context(repo, story_id: str, settings: RoleSettings, catalogue: Catalogue, group: list[EntityRecord], memory_ids: list[str]) -> ContextBundle | str`:
    - `stage='memory_entities'`, `scene_id=group[0].scene_id`, `policy_role='memory'`;
    - `input_refs` = ID голів пам'яті + `source_version_id` записів групи, що ведуть до прози сцени, без повторів (рейтинг за сценами походження; запис без сцени походження — за Р32);
    - `fragments={'entity_claim_ids': json.dumps([...])}`;
    - якщо запит не вміщається, повертається `SKIP_INPUT_LIMIT` (`max_input_chars`) або `SKIP_CONTEXT_LIMIT` (контекст мінус оцінка входу менше за `max_output_tokens`), як `build_extract_context`;
    - user text — `catalogue_text` + порожній рядок + `Записи:`/`Records:` + `records_text`.
- Produces (`entities_plan.py`):
  - `NO_TARGETS = 'Немає записів пам’яті без учасників чи локацій: розмічати нічого'`;
  - `NO_CATALOGUE = 'У творі немає карток персонажів і локацій: розмічати нічим'`;
  - `ENTITIES_PLAN_CHANGED = 'План розмітки змінився; перегляньте знову'`;
  - `ENTITIES_RUNNING = 'Розмітка сутностей пам’яті вже виконується'`;
  - `entities_plan(repo, story_id: str, view=None) -> dict` з ключами:
    - `ready`, `reason`, `records_count`;
    - `groups: list[list[claim_id]]`, `skipped: [{claim_id, reason}]`;
    - `calls_bound`, `cost {per_call_usd, total_usd, reason}`;
    - `cards_count`, `locations_count`, `memory_ids`, `plan_fingerprint`;
  - `readiness(repo, request, view=None) -> dict` — `{**plan, 'roles': {'memory': {...}}, 'calls': calls_bound, 'evaluator': None, 'warnings': []}`;
  - `plan_records(repo, story_id, view=None) -> tuple[list[list[EntityRecord]], Catalogue, list[str]]` — групи записів, каталог і голови для `_start` у Task 3 (той самий розрахунок, що й `entities_plan`).
- Порядок причин неготовності:
  1. `NO_MEMORY_ROLE`;
  2. `NO_CATALOGUE`;
  3. `NO_TARGETS` (або причина першого запису, що не вміщається, коли груп немає);
  4. `NO_BUDGET_LIMIT` для хмари без ліміту;
  5. `ModelPolicyBlocked` за `request_rating(view, story, сцени походження всіх цілей)`.

- [ ] **Step 1: Write the failing tests** (фікстури ролі й книги — `tests/characters/test_extract_plan.py::local_role`, `tests/generation/test_memory_build.py::written_book`)

```python
def test_preview_lists_groups_bound_and_cost(tmp_path):
    plan = entities_plan(repo, story.id)
    assert plan['ready'] and plan['records_count'] == sum(len(g) for g in plan['groups'])
    assert plan['calls_bound'] == 2 * len(plan['groups']) + 2 and re.fullmatch('[0-9a-f]{64}', plan['plan_fingerprint'])

def test_preview_writes_nothing(tmp_path):
    before = repo.get_story(story.id).revision; entities_plan(repo, story.id)
    assert repo.get_story(story.id).revision == before and repo.list_runs(story.id) == []

@pytest.mark.parametrize('change', ['new_card', 'location_card', 'memory_head', 'role_model', 'budget_limit'])
def test_fingerprint_changes_with_its_inputs(tmp_path, change): ...

def test_fingerprint_is_stable_without_changes(tmp_path):
    assert entities_plan(repo, story.id)['plan_fingerprint'] == entities_plan(repo, story.id)['plan_fingerprint']

def test_not_ready_reasons(tmp_path):
    # без ролі -> NO_MEMORY_ROLE; без карток і локацій -> NO_CATALOGUE; усе розмічено -> NO_TARGETS; хмара без ліміту -> NO_BUDGET_LIMIT
    ...

def test_record_too_long_alone_is_skipped_with_the_limit_reason(tmp_path):
    assert {'claim_id': long_claim, 'reason': SKIP_INPUT_LIMIT} in entities_plan(repo, story.id)['skipped']

def test_context_carries_source_prose_for_the_rating(tmp_path):
    built = build_entities_context(repo, story.id, marker, catalogue, group, heads)
    assert {r.source_version_id for r in group} <= set(built.input_refs) and built.policy_role == 'memory'

def test_preview_route(client):
    assert client.post(f'/api/stories/{story.id}/memory-entities/preview').json()['plan_fingerprint']
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python -m pytest tests/generation/test_entities_plan.py -q`
Expected: FAIL (`ModuleNotFoundError: storygen.generation.entities_plan`).

- [ ] **Step 3: Implement `entities_context.py`, `entities_plan.py`, the request/policy/broken-text registrations and the route.** `fits(group)` у `plan_entity_groups` — це `not isinstance(build_entities_context(...), str)` зі справжнім каталогом (Р22). Відбиток будується з полів Global Constraints. Маршрут — `return entities_plan(request.app.state.repo, story_id)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python -m pytest tests/generation/test_entities_plan.py tests/providers tests/web/test_long_prose_guard.py -q; .venv/Scripts/python scripts/check_docs.py`
Expected: PASS (захист довгої прози бачить новий POST як захищений); `check_docs` OK.

- [ ] **Step 5: Commit**

```bash
git add src/storygen/generation/entities_context.py src/storygen/generation/entities_plan.py src/storygen/providers/requests.py src/storygen/providers/policy.py src/storygen/generation/broken_text.py src/storygen/web/routes_memory_entities.py SPEC.MD docs/verification/traceability.json tests/generation/test_entities_plan.py
git commit -m "feat(memory): перегляд розмітки сутностей з відбитком і calls_bound (MEMORY-ENTITIES-S08)"
```

---

### Task 3: Запуск `memory_entities`

**Files:**
- Create: `src/storygen/generation/entities_run.py`
- Modify: `src/storygen/run_models.py` (mode `memory_entities`, `entities_plan_fingerprint`, валідатор)
- Modify: `src/storygen/writing_mode.py` (`RUN_MODE_WRITES['memory_entities'] = False`)
- Modify: `src/storygen/generation/stages.py` (гілки `memory_entities`: категорія збою як у `character_extract` з `attempt.context['entities_failure']`; успіх кладе `parse_entity_response(text).model_dump()` у `attempt.context['entities_response']` без версії; протокольна помилка — категорія `protocol`)
- Modify: `src/storygen/generation/worker.py` (`tasks=[]`, один активний, порівняння відбитка, `cancel`, `resume`, диспетчер `execute`)
- Modify: `src/storygen/generation/readiness.py` (`preview` і `pending_preview` для `memory_entities`)
- Modify: `src/storygen/web/static/run-progress.js` (`STAGES` + `memory_entities`), `src/storygen/web/static/i18n.json` (`run_progress.stage_memory_entities`: uk «розмітка сутностей пам’яті», en «memory entity marking»)
- Modify: `SPEC.MD` (MEMORY-ENTITIES: технічний опис «Запуск розмітки (PR 2b)», Scenario S08, «Відомі обмеження»), `docs/verification/traceability.json`
- Test: `tests/generation/test_entities_run.py`

**Interfaces:**
- Consumes: Task 1 (`EntityRecord`, `Catalogue`, `resolve_answers`, `prepare_entity_marks`, `SKIP_*`), Task 2 (`plan_records`, `entities_plan`, `build_entities_context`, `resolve_marker`, `NO_MEMORY_ROLE`, `ENTITIES_PLAN_CHANGED`, `ENTITIES_RUNNING`), PR 2a `apply_entity_marks`, `extract_run` помічники (Р23), `characters/extract.py::SKIP_NO_ANSWER`.
- Produces:
  - `RunRequest.mode` включає `'memory_entities'`; `RunRequest.entities_plan_fingerprint: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')`. Валідатор:
    - «Відбиток плану розмітки дозволений лише для розмітки сутностей»;
    - «Розмітка сутностей належить усьому твору, не окремій сцені»;
  - `entities_run.STAGE = 'memory_entities'`, `SKIP_BOUND = 'вичерпано ліміт викликів'`;
  - `entities_run.execute(coordinator, run_id: str) -> None`;
  - `entities_run.publish(run, partial: bool, exhausted: bool = False) -> dict` — контрольна точка фази `done` з `summary` (Р20);
  - контрольна точка фази `marking`: `{phase, pending: list[list[claim_id]], records: {claim_id: EntityRecord.to_json()}, catalogue: Catalogue.to_json(), memory_ids, calls, calls_bound, retried, cost_nanos, per_call_usd, marked: int, nothing_found: int, skipped: list[[claim_id, reason]]}` (Р31).
- Механіка (§4, дзеркало `extract_run.execute`):
  - старт перераховує план. Якщо відбиток інший, запуск `failed` з `ENTITIES_PLAN_CHANGED`; якщо план не готовий, `failed` із причиною плану;
  - перед кожною групою: скасування закриває `cancelled` (часткове), пауза дає `paused`, порожня черга — `completed`, а `calls >= calls_bound` закриває `completed` (часткове) з пропуском решти за `SKIP_BOUND`;
  - `calls += 1` записується до надсилання; невідправлений збій повертає виклик;
  - у `CALL_FAILURES` перший раз повтор, другий — поділ навпіл, а одиночний запис пропускається з `SKIP_NO_ANSWER`. Інший збій (провайдер, відмова, бюджет) дає `failed`, і запуск можна відновити;
  - після успішної групи: `resolve_answers` → `prepare_entity_marks(view, story, resolved, asked=claim_ids групи)` → `apply_entity_marks(repo, story_id, prepared.marks, story.revision)`. На першому `RevisionConflict` ревізія перечитується, і застосування повторюється один раз з новим `prepare_entity_marks`. Друге поспіль `RevisionConflict` пропускає записи пакета з `SKIP_CONFLICT`, а `ValueError` — з `str(exc)` (Р19). Порожній пакет `apply` не викликає.
- Worker:
  - `enqueue`: другий активний запуск (`MEMORY_BUILD_ACTIVE`) дає `RevisionConflict(ENTITIES_RUNNING)`; відбиток запиту, відмінний від `readiness['plan_fingerprint']`, — `RevisionConflict(ENTITIES_PLAN_CHANGED)`;
  - `cancel`: `failed` у фазі `marking` стає `cancelled`, і публікується часткове;
  - `resume`: фаза `done` дає `ValueError('Розмітку сутностей завершено; запустіть нову')`, другий активний запуск — `ENTITIES_RUNNING`. Групи читаються з контрольної точки, тож прози чи пам'яті ця перевірка не стосується;
  - `pending_preview` рахує залишок `calls_bound − calls`, як для `character_extract`.

- [ ] **Step 1: Write the failing tests** (драйвер черги — `tests/generation/test_audit_run.py::drive`, шлюз-заглушка — як у `tests/generation/test_extract_run.py`)

```python
def test_run_marks_groups_and_reports_summary(tmp_path):
    run = drive(coordinator, enqueue_entities(repo, story))
    summary = run.checkpoint['summary']
    assert run.state == 'completed' and summary['marked'] > 0 and summary['partial'] is False
    assert all(m.source == 'model' for m in repo.get_story(story.id).memory_entities.values())

def test_journals_and_claim_ids_are_untouched(tmp_path):  # І3
    assert journals_before == journals_after(repo, story)

def test_author_mark_survives_the_run(tmp_path):  # І4
    assert repo.get_story(story.id).memory_entities['claim-a'].source == 'author'

def test_rerun_with_empty_answers_keeps_model_marks(tmp_path):  # Review Focus 1, Р18
    first = drive(...); second = drive(..., answers=EMPTY)
    assert repo.get_story(story.id).memory_entities == marks_after_first and second.checkpoint['summary']['nothing_found'] > 0

def test_retry_then_split_then_skip(tmp_path):
    assert ('claim-bad', SKIP_NO_ANSWER) in skipped_pairs(run)

def test_calls_never_exceed_the_bound_and_exhaustion_is_partial(tmp_path):  # І5
    assert gateway.calls <= run.checkpoint['summary']['calls'] <= plan['calls_bound']
    assert any(reason == SKIP_BOUND for _, reason in skipped_pairs(run)) and run.checkpoint['summary']['partial']

def test_interrupted_call_counts_and_resume_stays_within_the_bound(tmp_path): ...

def test_record_gone_mid_run_is_skipped_rest_applied(tmp_path):  # Review Focus 2
    # пам'ять сцени перебудована між групами -> claim поза book_claims
    assert ('claim-gone', SKIP_GONE) in skipped_pairs(run) and run.state == 'completed'

def test_deleted_card_mid_run_drops_the_id(tmp_path): ...

def test_revision_conflict_is_reread_once_then_skipped(tmp_path):  # Review Focus 3
    # monkeypatch apply_entity_marks: перший виклик RevisionConflict -> другий успіх; варіант із двома конфліктами -> SKIP_CONFLICT
    ...

def test_stale_fingerprint_is_refused_on_enqueue_and_start(tmp_path):
    with pytest.raises(RevisionConflict, match=ENTITIES_PLAN_CHANGED): coordinator.enqueue(request_with(old_fp), 'r1')

def test_one_active_run_per_book(tmp_path):
    with pytest.raises(RevisionConflict, match=ENTITIES_RUNNING): coordinator.enqueue(second, 'r2')

def test_cancel_keeps_applied_groups_and_publishes_partial(tmp_path): ...
def test_failed_run_resumes_and_done_run_refuses_resume(tmp_path): ...

@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_allowed_in_every_writing_mode(tmp_path, mode): ...

def test_run_request_validation():
    with pytest.raises(ValidationError): RunRequest(story_id='s', mode='memory_entities', scene_id='x')
    with pytest.raises(ValidationError): RunRequest(story_id='s', mode='stage', entities_plan_fingerprint='a' * 64)
```

Також додати `memory_entities` у тест підписів рядка запуску (`tests/web/` — файл, що перевіряє `run-progress.js::STAGES` проти i18n, якщо він є; інакше додати перевірку обох ключів uk/en у новий тест `tests/web/test_run_progress_labels.py`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python -m pytest tests/generation/test_entities_run.py tests/web/test_author_mode.py -q`
Expected: FAIL (`test_every_run_mode_has_a_prose_decision` і нові тести падають, поки немає режиму).

- [ ] **Step 3: Implement the run, the worker, readiness, stage branches and the run label.** Окремо оновити `SPEC.MD`:
  - Requirement MEMORY-ENTITIES, пункт «Запуск розмітки (PR 2b)»: цілі (Р17), групи (Р22), перегляд і відбиток, контрольна точка, застосування (Р18, Р19), підсумок (Р20), режими;
  - рядок S08 [Task 3] (блок у Task 1);
  - «Відомі обмеження»: старі записи отримують сутності розміткою; запис, для якого модель нічого не знайшла, лишається ціллю й оплачується в кожному наступному запуску (Р18, Р-О3); `book_claims` двічі на групу; у 2b розмітку скасовує й виправляє лише API (Р-О5);
  - traceability S08 з тестами цієї задачі.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python -m pytest tests/generation/test_entities_run.py tests/generation/test_extract_run.py tests/web/test_author_mode.py tests/generation/test_worker*.py -q; .venv/Scripts/python scripts/check_docs.py`
Expected: PASS; `check_docs` OK.

- [ ] **Step 5: Commit**

```bash
git add src/storygen/generation/entities_run.py src/storygen/run_models.py src/storygen/writing_mode.py src/storygen/generation/stages.py src/storygen/generation/worker.py src/storygen/generation/readiness.py src/storygen/web/static/run-progress.js src/storygen/web/static/i18n.json SPEC.MD docs/verification/traceability.json tests/generation/test_entities_run.py
git commit -m "feat(memory): запуск розмітки сутностей пам'яті з підсумком (MEMORY-ENTITIES-S08)"
```

---

### Task 4: Чат (MCP): етап розмітки й `start_run(action='memory_entities')`

**Files:**
- Create: `src/storygen/application/chat_entities.py`
- Modify: `src/storygen/web/routes_memory_entities.py`:
  - `GET /api/stories/{story_id}/memory-entities/chat-task`;
  - `POST /api/stories/{story_id}/memory-entities/chat-result`.
- Modify: `src/storygen/web/long_prose_guard.py` (`GENERATIVE_GET` + chat-task)
- Modify: `src/storygen/web/bridge_marker.py` (`BRIDGE_RUN_MODES` + `memory_entities`; `ENTITIES_PLAN_REQUIRED = 'Розмітку сутностей з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд'`; дозвіл у будь-якому режимі)
- Modify: `src/storygen/mcp/bridge.py`: `STAGES`, `get_stage_task`, `save_stage_result`, `RUN_ACTIONS`, `entities_run`, `start_run`, `get_run`, інструкції сервера.
- Modify: `docs/site/uk/mcp.md`, `docs/site/en/mcp.md`, `docs/site/uk/memory.md`, `docs/site/en/memory.md`
- Modify: `SPEC.MD` (технічний опис «Чат розмітки», пункт S08 про чат, MCP-BRIDGE — список дій `start_run` і етапів, якщо там перелічено), `docs/verification/traceability.json`
- Test: `tests/application/test_chat_entities.py`, `tests/mcp/test_bridge_memory_entities.py`

**Interfaces:**
- Consumes: Task 1–2 (`entity_targets -> TargetSet` з `keys` для курсора (Р33), `entity_catalogue`, `plan_entity_groups`, `build_entities_context`, `parse_entity_response`, `resolve_answers`, `prepare_entity_marks`), `application/chat_stages.py::chat_role_settings`, `ChatStageRejected`, `STALE_TASK`, Task 3 (`entities_plan`, `ENTITIES_PLAN_CHANGED`, контрольна точка `summary`).
- Produces (`chat_entities.py`):
  - `STALE_CURSOR = 'Курсор розмітки застарів: почніть з початку (без after)'`;
  - `DONE = 'Усі записи розмічено або вже пройдено'`;
  - `entities_task(repo, story_id: str, after: str | None = None, offset: int = 0, max_chars: int = 20000) -> dict`:
    - повертає `{story_id, stage: 'memory_entities', after, next_after, records_count, task_fingerprint, instructions, material, offset, next_offset, total_chars, content_sha256, result_format: 'json', warnings}`;
    - коли записів після `after` немає, повертає `{..., records_count: 0, next_after: None, message: DONE}` без `task_fingerprint`;
    - `after`, якого немає в `TargetSet.keys` (усі кандидати голів, Р33), дає `RevisionConflict(STALE_CURSOR)`;
  - `entities_result(repo, story_id: str, after: str | None, expected_fingerprint: str, text: str, external_origin) -> dict`:
    - повертає `{marked: int, nothing_found: int, skipped: [{claim_id, reason}], revision, next_after}`;
    - інший відбиток дає `RevisionConflict(STALE_TASK)`;
    - порушення контракту — `ChatStageRejected(MARK_PROTOCOL..., {'violations': [...]})`, тобто 422;
    - застосування — та сама послідовність `prepare_entity_marks` → `apply_entity_marks`, що й у запуску, з одним перечитуванням ревізії;
  - `task_fingerprint` = sha256 JSON `{request: api_request контексту, claim_ids, memory_ids, cards: characters_version_id, locations: cards_digest(view.locations), after}`. Налаштування — `chat_role_settings(repo, story_id, 'memory')` з `temperature=0.2`;
  - група чату — перша група `plan_entity_groups` над цілями з ключем `> key(after)` (Р21).
- Produces (міст):
  - `STAGES = ('brief', 'edit', 'memory', 'memory_entities')`;
  - `get_stage_task(scene_id: str | None = None, stage: str | None = None, offset: int = 0, max_chars: int = 20000, story_id: str | None = None, after: str | None = None)`:
    - позиційний порядок `scene_id, stage` збережено, тож наявні виклики працюють;
    - для `memory_entities` потрібен `story_id`, а `scene_id` заборонено; для решти етапів потрібен `scene_id`, а `story_id`/`after` заборонено;
    - помилки — `ToolError` з поясненням;
  - `save_stage_result(scene_id: str | None = None, stage: str | None = None, task_fingerprint: str | None = None, result: str | dict | None = None, model: str | None = None, ctx=None, story_id: str | None = None, after: str | None = None)` з тими самими правилами; `task_fingerprint` і `result` обов'язкові;
  - `RUN_ACTIONS` + `'memory_entities'`;
  - `entities_run(story, scene_id, confirm, budget_limit_usd, plan_fingerprint) -> dict` — дзеркало `extract_run`. Перегляд: `{ready, reason, roles, warnings, records_count, groups_count, skipped, calls_bound, cost, cards_count, locations_count, plan_fingerprint, budget}`. Підтвердження з давнім відбитком дає `ToolError(ENTITIES_PLAN_STALE)`, без відбитка — `ToolError(ENTITIES_FINGERPRINT)`. Будь-який режим твору;
  - `get_run` для `memory_entities` — блок `memory_entities: {phase, calls_made, groups_pending, summary}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/application/test_chat_entities.py
def test_task_and_result_apply_one_group_and_move_the_cursor(tmp_path):
    task = entities_task(repo, story.id)
    assert task['result_format'] == 'json' and 'c1:' in task['material'] and task['next_after']
    out = entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)
    assert out['marked'] > 0 and out['next_after'] == task['next_after']
    assert entities_task(repo, story.id, after=task['next_after'])['after'] == task['next_after']

def test_nothing_found_records_are_not_repeated_by_the_cursor(tmp_path):  # Р21
    first = entities_task(repo, story.id); entities_result(repo, story.id, None, first['task_fingerprint'], '{"records":[]}', ORIGIN)
    assert entities_task(repo, story.id, after=first['next_after'])['material'] != first['material']

def test_stale_task_is_refused_and_nothing_applied(tmp_path):  # Review Focus 4
    task = entities_task(repo, story.id); add_card(repo, story)
    with pytest.raises(RevisionConflict, match=STALE_TASK):
        entities_result(repo, story.id, None, task['task_fingerprint'], answer_for(task), ORIGIN)
    assert repo.get_story(story.id).memory_entities == {}

def test_unknown_cursor_is_stale(tmp_path):
    with pytest.raises(RevisionConflict, match=STALE_CURSOR): entities_task(repo, story.id, after='no-such-claim')

def test_contract_violation_is_422_with_violations(client): ...
def test_empty_answer_keeps_existing_model_marks(tmp_path): ...  # Р18 і в чаті

@pytest.mark.parametrize('mode', ['chat', 'obscura', 'author'])
def test_chat_routes_work_in_every_mode_from_the_bridge(client, mode): ...

def test_chat_task_route_is_guarded_for_long_prose(): assert '/api/stories/{story_id}/memory-entities/chat-task' in GENERATIVE_GET
```

```python
# tests/mcp/test_bridge_memory_entities.py (шаблон — tests/mcp/test_bridge_character_extract.py)
def test_start_run_preview_then_confirm(tmp_path): ...
def test_confirm_without_or_with_stale_fingerprint_refused(tmp_path): ...
def test_scene_id_is_refused(tmp_path): ...
def test_server_guard_requires_the_fingerprint_from_the_bridge(tmp_path):
    assert post_run_from_bridge(without_fp).status_code == 409
def test_get_stage_task_memory_entities_needs_story_id_not_scene_id(tmp_path): ...
def test_existing_positional_stage_calls_still_work(tmp_path): ...
def test_get_run_has_the_summary_block(tmp_path):
    assert set(get_run(run_id)['memory_entities']) == {'phase', 'calls_made', 'groups_pending', 'summary'}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python -m pytest tests/application/test_chat_entities.py tests/mcp/test_bridge_memory_entities.py -q`
Expected: FAIL (`ModuleNotFoundError: storygen.application.chat_entities`).

- [ ] **Step 3: Implement the chat module, routes, guard lists and the bridge.** Інструкції сервера моста й docstring `start_run`/`get_stage_task` мають описати:
  - `memory_entities` (без `scene_id`, у будь-якому режимі);
  - перегляд → згода автора → `confirm=true` з `plan_fingerprint`;
  - результат у `get_run`;
  - етап чату: `story_id`, курсор `after` → `next_after`.

  Документацію оновити так:
  - **сайт `mcp.md`, uk і en:** у «Запуски Obscura з чату» — блок про розмітку (що отримує модель: тексти й цитати записів пам'яті, імена карток, назви локацій; перегляд, згода, відбиток; не стирає попередньої розмітки; скасування — лише в застосунку, коли з'явиться PR 3, тому про скасування тут не обіцяти). У «Етапи сцени з чату» — етап `memory_entities` без оплати;
  - **сайт `memory.md`, uk і en:** речення про старі записи — «старі записи можуть отримати учасників і локації розміткою з чату (MCP); результат видно в таблиці пам'яті рядками «Учасники» і «Локації»». Не обіцяти поштучного виправлення чи скасування в застосунку: у 2b їх немає (Р-О5);
  - **SPEC:** рядок S08 [Task 4]. Traceability — тести цієї задачі.
  - **Дизайн-специфікація** `docs/superpowers/specs/2026-11/2026-11-27-memory-entities-design.md`: коротка «Поправка 2026-11-28 (PR 2b)» у §4 «Чат (MCP)». Етап чату — `get_stage_task(stage='memory_entities', story_id, after?)` з курсором `after`/`next_after` замість `group?` (Р21, Р-О4), бо номери груп зсуваються після кожної застосованої групи. У §9 два обмеження: повторний запуск знову оплачує записи, де нічого не знайдено (Р-О3), а до PR 3 скасування й правка розмітки є лише в HTTP API (Р-О5).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python -m pytest tests/application/test_chat_entities.py tests/mcp -q tests/web/test_long_prose_guard.py; .venv/Scripts/python scripts/check_site.py --rehash mcp; .venv/Scripts/python scripts/check_site.py --rehash memory; .venv/Scripts/python scripts/check_docs.py`
Expected: PASS; обидва `check_site` підтверджують пари; `check_docs` OK.

- [ ] **Step 5: Commit**

```bash
git add src/storygen/application/chat_entities.py src/storygen/web/routes_memory_entities.py src/storygen/web/long_prose_guard.py src/storygen/web/bridge_marker.py src/storygen/mcp/bridge.py docs/site docs/superpowers/specs/2026-11/2026-11-27-memory-entities-design.md SPEC.MD docs/verification/traceability.json tests/application/test_chat_entities.py tests/mcp/test_bridge_memory_entities.py
git commit -m "feat(mcp): розмітка сутностей пам'яті з чату й start_run (MEMORY-ENTITIES-S08)"
```

---

### Task 5: Вимірювання `product_entities` і критерій для PR 3 (поза PR 2b)

**Де виконується (Р-О1).** Ця задача не входить у PR 2b і не потрапляє в `main`.
- Гілка — `claude/memory-entities-measure`. Вона локальна, створюється від голови `main` після злиття PR 2b і ніколи не зливається й не відправляється.
- Інструменти журналу витрат і Haiku беруться з гілки PR #309 `claude/rag-vector-bench` @ 31a26f50: `scripts/memory_bench/cloud_spend.py` і `AnthropicClient` з `scripts/memory_bench/paraphrase_gen.py`, з тим, що вони тягнуть. Їх копіюють або вибирають cherry-pick лише в гілку вимірювання.
- PR #309 лишається чернеткою й не змінюється.
- У `main` іде лише крок 8: окремий docs-PR з агрегатами (ID, коди, числа).

Worktree вимірювання — короткий шлях `C:/tmp/meb` (junction `.venv`).

**Files** (усі, крім кроку 8, — лише в `claude/memory-entities-measure`):
- Add (з #309): `scripts/memory_bench/cloud_spend.py`; `AnthropicClient`, `HAIKU`, `PRICE_IN`, `PRICE_OUT`, `PROVIDER` з `scripts/memory_bench/paraphrase_gen.py`. `paraphrase_gen.py` імпортує `memory_bench.paraphrase` і `memory_bench.model`, тому береться або гілковий набір цілком, або лише клас клієнта з константами в новий файл `scripts/memory_bench/haiku_client.py`. Вибір — на місці, за найменшим обсягом копії.
- Create: `scripts/memory_bench/entities.py` (стратегія, сцена «у плані», знаковий тест, вердикт)
- Create: `scripts/memory_entities_bench.py` (CLI `precheck` / `mark` / `measure`)
- Test: `tests/retrieval_bench/test_entities_bench.py`
- Крок 8, гілка `claude/memory-entities-measure-report` від `main` → docs-PR:
  - Modify: `docs/research/2026-11-08-memory-scaling-retrieval.md` (розділ «Учасники записів: вимірювання product_entities», лише агрегати й вердикт);
  - Create: `docs/research/data/2026-11-28-memory-entities-overlay-manifest.json` (лише `claim_id`, sha256 розмітки кожного запису, модель, дата).

**Interfaces:**
- Consumes:
  - бенчмарк із `main`: `scripts/memory_bench/strategies.py::product`, `Params`, `Selection`; `scripts/memory_bench/extract.py::extract_story`; `scripts/memory_retrieval_bench.py::other_context`, `budget`; `scripts/memory_bench/metrics.py::scene_metrics`, `aggregate`;
  - `storygen.application.workspace_bench._check_data_dir`, `storygen.memory.entities.EntityResolver`;
  - PR 2b (злитий): `entity_targets`, `entity_catalogue`, `plan_entity_groups`, `catalogue_text`, `records_text`, `parse_entity_response`, `resolve_answers`, `load_prompt('memory_entities_v1', language)`;
  - з #309: `SpendLedger`, `read_env_key`, `AnthropicClient`.
- Produces (`scripts/memory_bench/entities.py`):
  - `APPROVED = ('039b7438', '858693d4')`;
  - `CONTEXT = 32768`, `MEASURE = 'realistic'`;
  - `MIN_DISCORDANT = 6` (найменше n, за якого точний двобічний знаковий тест може дати p < 0,05);
  - `BENCH_GROUP_CHARS = 60000` — `fits` для груп бенчмарку: довжина system + user тексту групи ≤ `BENCH_GROUP_CHARS` (і ≤ `MAX_GROUP_RECORDS` записів). Ролі «Пам'ять» копії бенчмарк не бере;
  - `product_entities(scene: SceneInput, params: Params, resolver: EntityResolver) -> Selection` — `product` над `replace(scene, product=replace(scene.product, items=resolver.items(scene.product.items)))`, ім'я `'product_entities'`;
  - `with_query(scene: SceneInput, query: str) -> SceneInput` (Р29: заміна `product.query_text`);
  - `in_plan_scene(claim_id: str, source_scene: int, scenes: list[SceneInput]) -> SceneInput | None` (Р29);
  - `sign_test(wins: int, losses: int) -> float` (точний двобічний, `math.comb`);
  - `paired_hits(a: list[bool], b: list[bool]) -> dict` → `{n, a_hits, b_hits, b_better, a_better, p}`;
  - `verdict(report: dict) -> dict` → `{'verdict': 'go' | 'no_go' | 'inconclusive', 'reasons': [codes]}` за правилом Р-О2;
  - `overlay_resolver(path, known_cards, merged) -> EntityResolver` — розмітка з окремого файлу як `MemoryEntityMark(source='model')`.
- Produces (CLI `scripts/memory_entities_bench.py`):
  - `--data` (обов'язковий, `_check_data_dir(..., True)` відмовляє для живої теки);
  - `--story` (префікс з `APPROVED`, інакше код `story_not_approved`);
  - `--out` (за замовчуванням `C:\tmp\rag-bench\me`; шлях усередині репозиторію дає `inside_repo`);
  - `--spend-ledger` (за замовчуванням `C:\tmp\rag-bench\spend.json`; без файлу — `spend_ledger_missing`);
  - `--anthropic-max-usd` (за замовчуванням `0.50`);
  - `--paraphrases` (за замовчуванням `C:\tmp\rag-bench\para-main\set.json`);
  - `--env` (за замовчуванням `C:\Projects\text-generator\.env`; ключ `ANTHROPIC_API_KEY` читає `read_env_key` і не виводить).
  - Підкоманди:
    - `precheck` — безкоштовно, без мережі. Рахує:
      - кількість запитів `syn`/`desc` зі сценою «у плані»;
      - скільки з цих сцен переповнені на 32 768 реалістичної міри (без переповнення `product` і `product_entities` збігаються, І1);
      - частку застарілих запитів (sha256 тексту запису не збігся);
      - кількість цілей розмітки й груп;
      - час одного `book_claims`;
    - `mark` — групи будуються тими самими функціями PR 2b, промпт `memory_entities_v1`. На групу один неструменевий виклик `AnthropicClient`: повтор один раз, далі група пропускається з кодом. Перед викликом `SpendLedger.check('anthropic', оцінка)`, після нього `record`. Результат пишеться в `overlay-<story8>.json` поза репозиторієм, копія бази не змінюється (Р28);
    - `measure` — пише `report-<story8>.json`:
      - `target_recall` і змінні цілі для `product` і `product_entities` на 32 768 реалістичної міри;
      - для основного твору ще влучання `same`/`syn`/`desc` у плані з `paired_hits`;
      - `verdict`.

      Лише агрегати й коди.

**Критерій go/no-go — рішення контролера Р-О2, зафіксоване до будь-якого прогону вимірювання й не змінюване після нього.** Метрика — влучання цілі запиту в пам'ять сцени «у плані», основний твір, контекст 32 768, реалістична міра:
- **GO**, якщо виконано всі три умови:
  1. на об'єднанні `syn ∪ desc` `product_entities` виграє більше пар, ніж програє, і точний знаковий тест дає p < 0,05;
  2. змінних цілей, узятих `product_entities`, на кожному творі (основний і тест A) не менше, ніж у `product`;
  3. на `same` немає значущого програшу (не виконується «програшів більше й p < 0,05»).
- **INCONCLUSIVE («виграш не доведено»)**:
  - на `syn ∪ desc` менше `MIN_DISCORDANT = 6` незбіжних пар;
  - або застарілих запитів понад 10 %;
  - або `precheck` основного твору показав менше 6 переповнених сцен «у плані»; тоді `mark` не запускається. Ця зупинка стосується лише основного твору, бо в тесті A перефразувань немає: він дає лише `target_recall` і змінні цілі.
- **NO-GO** — інакше.

**Наслідок:** PR 3 починається автоматично лише за GO. За INCONCLUSIVE чи NO-GO PR 3 пропускається, а результат повідомляється власнику (Р-О2).

- [ ] **Step 1: Write the failing tests** (у гілці вимірювання; офлайн, без мережі; фальшивий клієнт моделі)

```python
def test_product_entities_equals_product_when_the_section_fits(): ...  # І1 у бенчмарку
def test_overlay_moves_a_thread_into_the_selection_under_budget():
    assert target in product_entities(scene, params, resolver).selected and target not in product(scene, params).selected
def test_in_plan_scene_is_the_first_later_scene_with_the_target_among_candidates(): ...
def test_with_query_replaces_only_the_product_query(): ...
@pytest.mark.parametrize('wins,losses,p', [(6, 0, 0.0312), (5, 0, 0.0625), (0, 0, 1.0)])
def test_sign_test(wins, losses, p): assert round(sign_test(wins, losses), 4) == p
def test_verdict_rules():
    assert verdict(rep(syn_desc=(9, 1), variable_ok=True, same=(0, 0)))['verdict'] == 'go'
    assert verdict(rep(syn_desc=(3, 1), variable_ok=True, same=(0, 0)))['verdict'] == 'inconclusive'
    assert verdict(rep(syn_desc=(9, 1), variable_ok=False, same=(0, 0)))['verdict'] == 'no_go'
def test_cli_refuses_live_data_unapproved_story_repo_output_and_missing_ledger(tmp_path): ...
def test_mark_stops_at_the_cap_and_records_spend(tmp_path):  # фальшивий клієнт, журнал у tmp
    ...
def test_reports_hold_no_texts(tmp_path):
    assert all(text not in report_json for text in record_texts)
```

- [ ] **Step 2: Run tests to verify they fail**

Run (з `C:/tmp/meb`): `.venv/Scripts/python -m pytest tests/retrieval_bench/test_entities_bench.py -q`
Expected: FAIL (`ModuleNotFoundError: memory_bench.entities`).

- [ ] **Step 3: Implement `entities.py`, the CLI and bring in the #309 tooling.** Закомітити в `claude/memory-entities-measure` (`research(memory): обв'язка вимірювання product_entities`). Гілку не відправляти.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python -m pytest tests/retrieval_bench -q`
Expected: PASS.

- [ ] **Step 5: Free precheck on the copy** (без мережі)

Run: `.venv/Scripts/python scripts/memory_entities_bench.py precheck --data C:\tmp\rag-bench\data --story 039b7438` і те саме з `--story 858693d4`.
Expected: JSON з кодами й числами. Якщо в основному творі переповнених сцен «у плані» для `syn ∪ desc` менше 6, вердикт — INCONCLUSIVE, і кроки 6–7 пропускаються.

- [ ] **Step 6: Mark both approved works** (хмара; витрати лише через журнал)

Run: `.venv/Scripts/python scripts/memory_entities_bench.py mark --data C:\tmp\rag-bench\data --story 039b7438 --anthropic-max-usd 0.50`, потім `--story 858693d4`.
Expected: `overlay-039b7438.json` і `overlay-858693d4.json` у `C:\tmp\rag-bench\me`. Журнал `spend.json` показує Anthropic нижче $5 сукупно, Voyage без змін.

- [ ] **Step 7: Measure**

Run: `.venv/Scripts/python scripts/memory_entities_bench.py measure --data C:\tmp\rag-bench\data --story 039b7438` і `--story 858693d4`.
Expected: звіти з вердиктом за Р-О2.

- [ ] **Step 8: Docs-only PR to `main` with aggregates**

Гілка `claude/memory-entities-measure-report` від `main`. У розділ дослідження переносяться лише агрегати:
- таблиця `same`/`syn`/`desc` (влучання, `a:b`, p);
- змінні цілі обох творів;
- `target_recall`;
- `precheck`;
- витрати;
- вердикт за Р-О2 і час `book_claims`.

Маніфест містить лише ID і хеші. Ні коду, ні скриптів у цьому PR немає: `git diff --stat main` показує лише `docs/research/...`. Вручну переглянути дифф і переконатися, що в ньому немає текстів записів чи запитів.

```bash
git add docs/research/2026-11-08-memory-scaling-retrieval.md docs/research/data/2026-11-28-memory-entities-overlay-manifest.json
git commit -m "docs(research): вимірювання product_entities і вердикт для PR 3 (MEMORY-ENTITIES)"
```

PR на `main`; в описі — вердикт і наслідок для PR 3 за Р-О2.

---

## Завершення гілки PR 2b

- [ ] **Повна перевірка з короткого шляху.** Створити `C:/tmp/me2b` як detached worktree на голову гілки й додати junction `.venv` і `frontend/node_modules`. Запустити `python scripts/verify.py` і `python scripts/check_docs.py`. Очікування: 0 failed і 0 errors. Коміт і числа passed/failed/errors/skipped навести в описі PR, `docs/STATUS.md` не комітити. Перед `git worktree remove` прибрати junction через `cmd /c rmdir`.
- [ ] **Документація користувача.** В описі PR перелічити:
  - оновлені `docs/site/{uk,en}/mcp.md` і `memory.md` (Р25);
  - рядок запуску (Р24);
  - поправку дизайн-специфікації (Р-О4).

  Діалог і меню чекають PR 3, і про це сказати явно.
- [ ] **Чистота PR 2b.** У диффі немає `scripts/memory_bench/cloud_spend.py`, клієнта Haiku чи інших скриптів вимірювання (Р-О1).
- [ ] **PR на `main`.** Це не останній PR серії, тож `Closes #N` не ставити. Злиття — за правилом повноважень серії: PR серії зливати самому, останній лишити власнику. Якщо Р-О2 дасть INCONCLUSIVE чи NO-GO і PR 3 пропуститься, останнім PR серії стане docs-PR звіту: його лишити власнику з `Closes #N`.

## Self-review (виконано під час написання)

- **Покриття специфікації:**
  - §4 — цілі (Т1), групи й перегляд (Т2), відбиток (Т2), запуск, контрольна точка, повтор/поділ/пропуск, ліміт і підсумок (Т3), чат (Т4);
  - §5 — MCP `start_run` (Т4), діалог і меню — PR 3;
  - §6 — вимірювання (Т5, поза PR 2b);
  - І4 і І5 — Т3, І3 — Т3, І6 — не зачеплено;
  - Р9/Р10 — Р19 (Т1, Т3), P2 — Р18, Р11 — Р25.
- **Узгодженість імен:** `entity_targets`, `entity_catalogue`, `prepare_entity_marks`, `plan_records`, `build_entities_context`, `resolve_marker`, `entities_plan`, `entities_run.execute`, `entities_task`/`entities_result` однакові в Interfaces і кроках.

## Рішення щодо О1–О5 (контролер, 28.11.2026; власник недоступний)

Рішення ухвалив контролер серії на час відсутності власника. Остаточне рішення про PR 3 за INCONCLUSIVE чи NO-GO лишається звітом власнику.

| # | Питання | Рішення |
|---|---|---|
| Р-О1 | Де живе код вимірювання (набір перефразувань, журнал витрат і клієнт Haiku є лише в PR #309). | Обов'язкове обмеження: код вимірювання з хмарними викликами ніколи не потрапляє в `main` чи збірку Store. PR 2b містить лише Task 1–4. Task 5 іде на локальній гілці `claude/memory-entities-measure`, яку ніколи не зливають: її створюють від голови `main` після злиття PR 2b, а інструменти журналу й Haiku копіюють або вибирають cherry-pick з `claude/rag-vector-bench`. #309 лишається чернеткою й не змінюється. У `main` агрегати йдуть окремим docs-PR. |
| Р-О2 | Числовий поріг go/no-go. | Прийнято критерій Task 5 (GO / INCONCLUSIVE / NO-GO), зафіксований до будь-якого прогону. PR 3 починається автоматично лише за GO. За INCONCLUSIVE чи NO-GO PR 3 пропускається, а результат повідомляється власнику. |
| Р-О3 | Запис, для якого модель нічого не знайшла, стає ціллю знову й оплачується повторно. | Відоме обмеження в SPEC («Відомі обмеження», Task 3) і в дизайн-специфікації §9 (Task 4). Сховище не змінюється. |
| Р-О4 | Сигнатура етапу чату (у специфікації `group?`). | Курсор `after`/`next_after` і `story_id` (Р21). Це відхилення від §4, тож Task 4 вносить поправку в дизайн-специфікацію. |
| Р-О5 | Скасування й правка розмітки до PR 3. | Обсяг не розширюється: лише HTTP API. Обмеження записане в SPEC і дизайн-специфікації §9, а сайт не обіцяє скасування в застосунку. |
