# Перевірка фактів: ядро (PR 0 і PR 1) — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Запуск `memory_facts` витягає сталі факти зі сцен і зберігає їх окремим шаром, не змінюючи журналу пам'яті й жодного чинного запиту.

**Architecture:** PR 0 виділяє з `build_context` складання запиту етапу memory як функцію від `past`. PR 1 додає версію `memory_facts` і її голову на творі, накладку «журнал + чинні факти», етап і запуск за зразком `memory_entities`, перегляд ціни, рядки в таблиці пам'яті.

**Tech Stack:** Python 3.12, pydantic (`extra='forbid'`), FastAPI, SQLite (payload JSON), pytest; ES-модулі з `node` у тестах.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-02-fact-check-product-design.md` (затверджено 2026-12-02): §1 (без знахідок, розмітки, покриття й `fact_threshold`), §2, інваріанти Ф1, Ф2, Ф3, Ф6, Ф7, частина §6.

**Межі (`detent:pr-slicing`).** Це ядро. PR 2 («перевірка фактів») і PR 3 («UI, MCP, документація») плануються окремо, після наскрізного рев'ю цього ядра. Кнопка «Доповнити пам'ять», дія MCP і сайт — PR 3. Після PR 1 запуск доступний лише через HTTP API; таблиця показує рядки, коли доповнення вже є.

## Межа 40 000 токенів: рішення власника (варіант B)

**Межа 40 000 токенів.** Спека (§2) узяла її з реальних токенів стенда (максимум 33 300). Продукт до надсилання реальних токенів не знає: `token_estimate` без профілю рахує один байт запиту за токен. Перевірено без мережі на кешованих запитах стенда «Оз»:

- 199 запитів проходу з відомою фактичною ціною: 2.43–2.84 байта на токен; 159 із 199 більші за 40 000 за оцінювачем;
- 102 сцени одного плеча, сталі факти з кешу, перевірка розміру разом із промптом проходу:

| Варіант | Звужено | Пропущено |
|---|---|---|
| A. 40 000 за оцінювачем (буквально за спекою) | 40 | **51** |
| A′. 100 000 за оцінювачем | 56 | 0 |
| **B. 96 000 байтів тіла, ціна за 40 000 токенів** | 58 | 0 |

Ліміти моделі Ревізора в перерахунку: вікно не обмежувало понад рядок таблиці (для B — 100 256 за оцінювачем), символи — 1 000 000 (A — 80 000). За B із типовими 80 000 символів звужено 65, пропущено 0. **За B ліміти ролі далі діють:** вікно Ревізора, менше за ≈100 000 (типове нової ролі — 8 192), знову дасть пропуски, хоч справжніх токенів і менше 40 000. Прохід налаштувань ролі не обходить: причина пропуску називає ліміт, який треба збільшити.

Рекомендація — **B**: 96 000 = 40 000 × 2.4, трохи нижче найменшого виміряного відношення. Ціна межі відповідає спеці. Недолік: для прози, яка кодується щільніше за 2.4 байта на токен, ціна стає оцінкою, а не доведеною межею; виміряно лише англійську. Бюджет твору й далі перевіряє наявний резерв до надсилання. A′ дає доведену межу, але ціну в перегляді у 2.5 раза вищу.

**Рішення власника 2026-12-02: B.** За словами власника, кількість токенів на байт залежить від токенайзера, зазвичай 0.3–0.5 для англійської й української. Тоді 96 000 байтів — це 28 800–48 000 токенів, тож вхід межового запиту може коштувати до 20% більше за показану межу. Перший коміт PR 1 пише це в §2 спеки й послаблює рядок «ціна в перегляді» таблиці доказів до «оцінка».

План написано для B. Вибір правлять константи Task 4 (`PASS_INPUT_BYTES`, `PASS_INPUT_TOKENS`) і ціна Task 5, а §2 і рядок «ціна в перегляді» таблиці доказів спеки змінює перший коміт PR 1 (Task 1). Для PR 2 така сама розбіжність є в лімітах §3.8; її врахує план обв'язки.

## Прийняті рішення (спека їх не фіксує)

1. **Версія `memory_facts` має `input_refs=[]`.** `invalidate_in_transaction` ставить `needs_review` сцені кожної залежної версії, тож посилання на прозу порушило б Ф1. Проза названа в самому JSON (`prose_version_id`).
2. **`memory_facts_plan_fingerprint` має `exclude_if` для `None`.** Інакше кожен звичайний запуск нової збірки зупинив би старішу, а спека обіцяє це лише після першої дії.
3. **Чинна подія — коли всі її цитати** (`quote` і `supporting_quotes`) є в поточній прозі (Ф3).
4. **Ліміт 8 фактів перевіряє окремий парсер** (`memory/facts_pass.py`) тією самою умовою, що на стенді. `check_v4`/`check_v5` і межі не змінюються, тож схема запиту та сама.
5. **Типовий вихід для звичайної оцінки — 1 200 токенів** (максимум 474 платних викликів проходу — 1 142).
6. **Зусилля.** Поле ставиться за провайдером: `anthropic_effort`, `openai_reasoning_effort`, `openrouter_reasoning_effort`, `venice_reasoning_effort`; local і Venice з `venice_disable_thinking` — нічого. Модель, що зусилля не приймає, дає відмову провайдера, і запуск стає `failed` з її текстом: каталогу в момент виклику продукт не має.
7. **409 однобічний,** як у спеці: `memory_facts` не стартує поряд із `memory_facts` чи `rebuild_memory`; чинний `rebuild_memory` нових відмов не отримує (Ф1).
8. **Рейтинг запиту** охоплює всі сцени-джерела накладки (`MULTI_SCENE_STAGES`), бо їхні факти йдуть у запит.
9. **Рядки доповнення — окремий ключ `fact_rows`** у відповіді таблиці. `rows` читають MCP і `save_forwarding`; туди доповнення не потрапляє.

## Global Constraints

- **Жодного платного виклику.** Лише фальшиві шлюзи; стенд — офлайн. Стенд-константи й `fact_pass.py` не змінюються, крім `PRODUCT_MODULES`.
- Зміна `context.py`, `domain.py`, `stages.py` міняє `inputs.code_hash`, тож збірки `built/*.pkl` стенда перебудуються з кешу відповідей. Запускати перебудову в цих PR не треба.
- Ф1: запити й відбитки brief/draft/edit/memory/audit, застарілість і валідність сцен ті самі з доповненням і без. Ф2: прозу, журнал, висновки не пишемо. Ф7: твір без доповнення серіалізується байт у байт.
- Англійський промпт — дослівно зі стенда; `pass_id()` = `7e947b99ce99`.
- `PASS_FACTS_LIMIT = 8`; викликів не більше 2 на сцену; вихід не більше 4 000 токенів; зусилля `medium`.
- Власні промпти Ревізора й Архіваріуса не читаються.
- `SPEC.MD` (Requirement `MEMORY-FACTS` після `MEMORY-ENTITIES`) і `docs/verification/traceability.json` — у тому ж коміті, що й код. Кожна задача додає свій Scenario; перевірка `python scripts/check_docs.py`.
- Нові повідомлення сервера отримують записи uk/en у `src/storygen/web/static/i18n.json`.
- Інтерпретатор `C:\Projects\text-generator\.venv\Scripts\python.exe` прямо з worktree; `PYTHONIOENCODING=utf-8`. Далі `python` означає його.
- Коміти закінчуються `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Кожен PR — на `main`; перед ним `scripts/verify.py` і cross-review у фоні: `npx -y @ysilvestrov/detent cross-review --author claude --reviewer agy --model gemini-4-neon`. Зливає власник.

## Review Focus

1. **Проза сцени змінилась під час виклику.** Оплачену відповідь не записано, вона лишається в спробі, сцена в підсумку з причиною. Тест — Task 6.
2. **Автор виправив одне слово в прозі.** Факти з уцілілими цитатами діють, решта зникає, доповнення несвіже. Тест — Task 2.
3. **Журнал пізніше сам записав той самий факт** (той самий `claim_id`). Подія доповнення зникає, дубліката в накладці немає. Тести — Task 2, Task 4.
4. **Звичайний запуск і звичайний твір на новій збірці.** Їхні payload не містять нових ключів, старіша збірка їх читає. Тест — Task 1.
5. **Перезапуск застосунку посеред виклику.** Спожитий виклик рахується, загальна межа не перевищена, вже збережені сцени не повторюються. Тест — Task 6.

---

# PR 0 — контекст етапу memory приймає `past`

Виконується inline, двома комітами. Поведінка та сама; тести між комітами не змінюються.

### Task 0: Характеризація й виділення

**Files:**
- Create: `tests/generation/test_memory_request_seam.py`
- Create: `src/storygen/generation/memory_request.py`
- Modify: `src/storygen/generation/context.py` (гілка `stage=='memory'` у `build_context`)
- Modify: `scripts/continuity_bench/inputs.py` (`PRODUCT_MODULES` += `'generation/memory_request.py'`)
- Modify: `SPEC.MD` (технічний опис MEMORY-002: де складається запит)

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class MemoryStageParts:
    sections: list[str]
    fragments: dict[str, str]          # previous_memory, expected_source_prose_ids, memory_* — чинні ключі
    metrics: dict
    narrower: Callable[[], tuple[list[str], dict, dict, str]] | None  # None для простого спогаду

def memory_stage_parts(repo, story, scene, scenes, past: MemoryJournal, *, wire: int) -> MemoryStageParts
```

У `build_context` лишаються `memory_for_update`, підтвердження, `refs`, перевірка й `add` прози, `validate_role_prompt`, виклик `make_context`. Порядок викликів і `refs` той самий. Наявні імпорти (`CATALOG_PROJECTION`, `scene_place`) з `context.py` мають працювати далі.

- [ ] **Step 1: Тести на незміненому коді.** `test_memory_bundle_is_pinned[case]`: `ContextBundle.model_dump(mode='json')` дорівнює файлу `tests/generation/golden/memory_bundle_<case>.json` **разом із `fingerprint`, знімком залежностей і CAS**. ID і час у фікстурі детерміновані (monkeypatch `storygen.domain.uuid4` лічильником і `storygen.domain.now` сталою, зокрема в модулях, що імпортували `now`/`new_id` за ім'ям), тож нормалізації немає; тест запускає кожен випадок двічі на нових сховищах і вимагає рівності. Випадки: `first`, `later`, `narrowed`, `flashback_simple`, `flashback_book`, `series_start`, `bible`, `places_and_cards`, `approval`, `custom_v4_prompt`. Фікстури брати з `test_memory_stage_narrow.py`, `test_memory_v5_pipeline.py`, `tests/series/helpers.py`, `test_stale_memory_provenance.py`.
- [ ] **Step 2:** `python -m pytest tests/generation/test_memory_request_seam.py -q` → усі passed на старому коді. Золоті файли переглянути: кожен випадок справді відрізняється (у `narrowed` є `narrow` у метриках, у `series_start` джерело — знімок).
- [ ] **Step 3: Коміт** `test(memory): зафіксовано запит етапу пам'яті перед рефакторингом`.
- [ ] **Step 4:** Перенести складання в `memory_stage_parts` без зміни виразів.
- [ ] **Step 5:** `python -m pytest tests/generation tests/memory tests/continuity_bench -q` → passed; `git diff --stat HEAD -- tests` порожній. Зокрема `test_memory_request_parity_with_build_context` без правок.
- [ ] **Step 6: Коміт** `refactor(memory): складання запиту пам'яті приймає past параметром`. Потім `scripts/verify.py`, cross-review, PR. Документація користувача: не змінюється, бо поведінка та сама.

**Далі — лише після злиття PR 0:** звірити інтерфейс вище зі злитим кодом.

---

# PR 1 — доповнення пам'яті

### Task 1: Дані, сумісність, fsck

**Files:**
- Modify: `src/storygen/domain.py` (`VersionKind`, `Story`), `src/storygen/run_models.py`, `src/storygen/writing_mode.py`, `src/storygen/storage/repository.py` (`save_version`: kind у переліку JSON), `src/storygen/storage/integrity.py`
- Create: `src/storygen/memory/facts_models.py`, `src/storygen/storage/memory_facts_checks.py`
- Modify: спека §2 (варіант межі за відповіддю власника), `SPEC.MD`, traceability (`MEMORY-FACTS-S01` — дані й сумісність)
- Test: `tests/storage/test_memory_facts_model.py`

**Interfaces — Produces:**

```python
# memory/facts_models.py
class FactsSettings(DomainModel): provider: str; model: str; effort: str | None = None
class MemoryFacts(DomainModel):
    schema_version: Literal[1] = 1
    prose_version_id: str; pass_id: str; settings: FactsSettings
    events: list[MemoryEvent] = Field(default_factory=list)
    # валідатор: кожна подія operation='add', category='facts', quote не None,
    # source_version_id == prose_version_id; claim_id унікальні

# domain.py
class MemoryFactRemoved(DomainModel): scene_id: str; claim_id: str; quote: str
Story.memory_facts_heads: dict[str, str]             # scene_id -> version_id, exclude_if порожнє, max_length=100000
Story.memory_facts_removed: list[MemoryFactRemoved]  # exclude_if порожнє, max_length=10000

# run_models.py
RunRequest.mode += 'memory_facts'
RunRequest.memory_facts_plan_fingerprint: str | None  # pattern ^[a-f0-9]{64}$, exclude_if None
# writing_mode.py: RUN_MODE_WRITES['memory_facts'] = False
```

`check_memory_facts(report, root, stories, scenes, versions)` додає: `invalid_memory_facts` (payload не читається як `MemoryFacts`; проза не версія `manual`/`edited` цієї сцени; цитата не дослівно в цій прозі) і `invalid_memory_facts_head` (голова не веде на повну версію `memory_facts` тієї самої сцени й твору; `memory_facts_removed` називає сцену іншого твору).

- [ ] **Step 1: Тести.**

```python
def test_story_without_layer_has_no_new_keys():
    dump = json.loads(Story(title='Т', id='s').model_dump_json())
    assert not {'memory_facts_heads', 'memory_facts_removed'} & dump.keys()

def test_ordinary_run_request_has_no_new_key():
    dump = json.loads(RunRequest(story_id='s', mode='prepare').model_dump_json())
    assert 'memory_facts_plan_fingerprint' not in dump

def test_fingerprint_belongs_to_memory_facts_only():
    with pytest.raises(ValidationError):
        RunRequest(story_id='s', mode='prepare', memory_facts_plan_fingerprint='a' * 64)
```

Ще: `test_story_payload_round_trips_bytes` (Ф7, старий payload → модель → той самий рядок); `test_memory_facts_rejects_other_category_operation_source_and_missing_quote` (чотири `ValidationError`); `test_scene_id_is_optional`; `test_saved_version_is_json`; fsck: чистий звіт для коректного шару, у тому числі з порожнім `events`, і по одному тесту на кожну з перелічених помилок.
- [ ] **Step 2:** `python -m pytest tests/storage/test_memory_facts_model.py -q` → FAIL (немає модуля).
- [ ] **Step 3:** Реалізувати.
- [ ] **Step 4:** Ті самі тести, `tests/storage`, `tests/web/test_author_mode.py` (`test_every_run_mode_has_a_prose_decision`) → passed; `python scripts/check_docs.py` → без помилок.
- [ ] **Step 5: Коміт** `feat(memory-facts): модель доповнення пам'яті й перевірки цілісності`.

### Task 2: Чинні події, запис голови, прибрані записи

**Files:**
- Create: `src/storygen/storage/memory_facts.py`
- Modify: `src/storygen/storage/repository.py` (делегати), `SPEC.MD` і traceability (`S02`)
- Test: `tests/storage/test_memory_facts_store.py`

**Interfaces**
- Consumes: моделі Task 1.
- Produces:

```python
@dataclass(frozen=True)
class SceneFacts:
    scene_id: str
    fresh: bool                  # prose_version_id == поточна голова прози; False, коли голови доповнення немає
    events: list[MemoryEvent]    # чинні
    removed: list[MemoryEvent]   # цитати чинні, але прибрані автором

def scene_facts(view, scene) -> SceneFacts
def lineage_facts(view, story, scenes, scene) -> list[SceneFacts]   # previous_scenes без самої сцени, порядок читання
def publish_memory_facts(repo, story_id, scene_id, version_id, expected_prose_id, expected_revision) -> Story | None
def set_fact_removed(repo, story_id, scene_id, claim_id, removed: bool, expected_revision) -> Story
```

Правила: подія чинна, коли всі її цитати є в поточній прозі сцени, її `claim_id` немає в жодному читабельному журналі голів пам'яті цієї сцени й сцен із більшою позицією, і вона не прибрана. Прибрано — збіг за `claim_id` або за парою (`scene_id`, `quote`). Читання — через `peek_*` і `memo`, без запису залежностей і без обчислення свіжості.

`publish_memory_facts`: одна транзакція `BEGIN IMMEDIATE`; `RevisionConflict` за іншої ревізії твору; `None` без змін, коли голова прози інша або сцена в кошику; голова — версія `memory_facts` цієї сцени; ревізія твору +1; `invalidate_in_transaction` не викликається.

`set_fact_removed`: прибрати можна лише чинний запис, інакше `ValueError('Запису немає в доповненні пам’яті')`; «повернути» вилучає всі збіги запису; без змін — ревізія та сама.

- [ ] **Step 1: Тести** (фікстура: дві сцени, проза, журнали, доповнення): `test_fresh_layer_is_effective`; `test_prose_edit_keeps_only_facts_with_surviving_quotes` (один із двох лишився, `fresh is False`); `test_missing_supporting_quote_drops_the_fact`; `test_claim_in_own_or_later_journal_wins`, але `test_claim_in_earlier_journal_does_not_hide`; `test_removed_by_claim_id_and_by_scene_quote`; `test_restore_returns_the_fact`; `test_removed_fact_absent_from_events_but_listed`; `test_publish_refuses_changed_prose` (повернуто `None`, payload твору не змінився); `test_publish_conflict_on_revision`; `test_empty_pass_result_is_published_and_fresh`; `test_trashed_and_restored_scene_keeps_its_layer`.
- [ ] **Step 2: Тест Ф1** `test_layer_changes_no_request_staleness_or_validity`: для сцени без доповнення й після `publish_memory_facts` та `set_fact_removed` рівні `build_context(...).fingerprint` і `api_request` для brief/draft/edit/memory, `build_audit_context` для трьох зв'язків, `scene_validity`, `needs_review` і `stale` усіх версій, рядки `memory_view['rows']`. Другий прохід тієї самої сцени після нової прози дає те саме, що правка прози без шару.
- [ ] **Step 3:** `python -m pytest tests/storage/test_memory_facts_store.py -q` → FAIL.
- [ ] **Step 4:** Реалізувати; ті самі тести → passed.
- [ ] **Step 5: Коміт** `feat(memory-facts): чинні події, голова доповнення, прибрані записи`.

### Task 3: Промпт проходу й розбір відповіді

**Files:**
- Create: `src/storygen/generation/resources/stable_facts_pass_en_v1.txt` (байти стендового файлу), `stable_facts_pass_uk_v1.txt`, `src/storygen/memory/facts_pass.py`
- Modify: `src/storygen/language.py` (`'stable_facts_pass_v1': ('storygen.generation', 'stable_facts_pass', BOTH)`), `SPEC.MD` і traceability (`S03`)
- Test: `tests/memory/test_facts_pass.py`

**Interfaces — Produces:**

```python
PASS_FACTS_LIMIT = 8
def pass_id(language: str) -> str                         # sha256('\n'.join([head, line, limit]))[:12]
def pass_system(base: str, language: str) -> str          # ValueError, коли якір не рівно один
def parse_pass_answer(raw, past, prose_id, prose, sources, bounds, *, scene_id) -> list[MemoryEvent]
```

`parse_pass_answer`: `unwrap_model_memory` → `decode_memory` → `check_v5` → вилучити порушення (`facts.add`, `add_limit`), коли елементів `add` із `category == 'facts'` не більше 8 → інші порушення `MemoryViolations` → `wire_v5_events` → `validate_memory_journal(journal, {**sources, prose_id: prose}, past)` → власна `kept_facts` над нормалізованим JSON (продукт не імпортує `scripts/`; тест паритету зі стендовою — `test_kept_facts_equals_the_bench`).

Англійські й українські рядки заміни (якорі — дослівний початок рядка або фраза чинних `memory_delta_*_v5`):

| | en | uk |
|---|---|---|
| якір рядка категорій | `Go through the four categories in turn (facts, timeline, character_states, open_threads)` | `Пройди чотири категорії по черзі (facts, timeline, character_states, open_threads)` |
| заміна рядка | `Add only category facts, as the separate pass at the top of these instructions says.` | `Додавай лише category facts, як сказано в окремому проході на початку цих інструкцій.` |
| якір ліміту | `Up to 3 add per category and up to 12 add in total;` | `До 3 add у кожній category й до 12 add загалом;` |
| заміна ліміту | `Up to 8 add, all in category facts;` | `До 8 add, усі з category facts;` |

`stable_facts_pass_uk_v1.txt` дослівно:

```text
ОКРЕМИЙ ПРОХІД: ЛИШЕ СТАЛІ ФАКТИ. Цей запит — не повне оновлення пам'яті; події, стани й лінії сцени записує інший прохід. У цій відповіді:
- core: кожне рішення — unchanged. threads: кожне рішення — open, з порожнім resolution і без evidence_ids. change: [].
- add: лише category facts, до 8. Кожен запис називає один встановлений факт світу історії, який лишиться правдивим і якого пам'ять ще не містить, також коли сцена згадує його лише мимохідь, розповідаючи про інше: хто кому ким доводиться (також коли це видно лише зі звертання чи згадки: «твоя сестра», «його покійна дружина»); назви місць і закладів та місця, у яких вони розташовані; де хтось живе, де щось лежить, звідки хто родом і поблизу чого; вік і дні народження, також майбутні («у травні виповниться двадцять»); що персонаж робив чи пережив у минулому, з причетними людьми й числами; сталі зовнішні риси.
- Формулюй у тексті сам факт («Том — брат Анни», «млин стоїть у Фордгемі», «Еллі дев'ять років»); самої цитати в evidence_ids не досить. Один запис — один факт: коли уривок містить кілька фактів, не зливай їх у підсумок, що губить подробиці; кількість, число, ім'я чи місце, якому може суперечити пізніша сцена, лишається в тексті свого запису.
- Минуле, переказане як історія (де хтось жив, з ким, що там сталося), — це кілька фактів: кожен дім чи місце отримує власний запис із людьми того дому й кожною кількістю, яку називає сцена (скільки дітей, скільки років, скільки разів).
- Ім'я, яке персонаж дає місцю, людині чи речі, разом із тим, що ним названо, — сталий факт, хоча називання відбувається в цій сцені: запиши обоє в одному записі («Елла називає старий млиновий ставок Срібним Дзеркалом»).
- Пиши лише те, що каже сцена: не узагальнюй понад неї («виріс у», «завжди», «ніколи») і не додавай прізвища чи титулу, яких немає ні в сцені, ні серед імен персонажів запиту.
- Не додавай подій цієї сцени, настроїв, намірів, планів чи одягу.
Решта інструкцій описує формат відповіді й правила доказів; де вона просить інших категорій, змін чи інших рішень, діє цей прохід.
```

- [ ] **Step 1: Тести.**

```python
def test_english_pass_is_the_bench_pass():
    assert pass_id('en') == bench.pass_id() == '7e947b99ce99'
    base = load_prompt('memory_delta_v5', 'en')
    assert pass_system(base, 'en') == bench.pass_system(base)

@pytest.mark.parametrize('language', ['uk', 'en'])
def test_anchors_occur_once_and_are_replaced(language):
    base = load_prompt('memory_delta_v5', language)
    system = pass_system(base, language)
    for anchor in ANCHORS[language]:
        assert base.count(anchor) == 1 and anchor not in system
```

Ще: `test_eight_facts_pass_nine_rejected` (9 → `MemoryViolations` з `add_limit`); `test_other_violations_still_reject`; `test_timeline_and_thread_resolution_are_dropped`; `test_fenced_json_is_read`; `test_quotes_are_fragments_of_prose`; `test_repeated_text_kept_once_per_answer_item`; `test_shared_check_v5_is_untouched` (`check_v5` далі дає `add_limit` на 4 факти).
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/memory tests/continuity_bench/test_cb_fact_pass.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(memory-facts): промпт сталих фактів і розбір відповіді`.

### Task 4: Накладка, контекст, етап

**Files:**
- Create: `src/storygen/memory/facts_overlay.py`, `src/storygen/generation/facts_context.py`
- Modify: `src/storygen/generation/stages.py`, `broken_text.py` (`REJECT`), `src/storygen/providers/requests.py`, `providers/policy.py`, `SPEC.MD` і traceability (`S04`)
- Test: `tests/memory/test_facts_overlay.py`, `tests/generation/test_facts_context.py`, `tests/generation/test_facts_stage.py`

**Interfaces**
- Consumes: `memory_stage_parts` (PR 0), `lineage_facts` (Task 2), `pass_system`, `parse_pass_answer`, `pass_id` (Task 3).
- Produces:

```python
def facts_overlay(view, past: MemoryJournal, facts: list[SceneFacts]) -> MemoryJournal   # ValueError, коли не проходить перевірку

# generation/facts_context.py
NO_PAST = 'спершу створіть пам’ять попередніх сцен'
NO_AUDITOR, NOT_FOR_SCENE, TOO_LARGE, ROLE_LIMIT, NO_PROSE, BAD_OVERLAY, FACTS_REFUSED: str
PASS_EFFORT = 'medium'; PASS_OUTPUT_TOKENS = 4000
PASS_INPUT_TOKENS = 40_000; PASS_INPUT_BYTES = 96_000     # варіант B
def resolve_facts_model(roles) -> RoleSettings | None      # resolve_auditor + зусилля, без власних промптів, вихід ≤ 4000
def build_facts_context(repo, scene_id, settings, view=None) -> ContextBundle | str
```

Правила накладки: `source_prose_ids` — з `past` без змін. Подія доповнення отримує джерело своєї сцени з `past` і входить, лише коли всі її цитати є в прозі того джерела; інакше випадає. У межах джерела спершу події журналу, потім факти. `claim_id`, що вже є, пропускається. `schema_version` — найменша, що допускає події, не нижча за `past`. Результат проходить `validate_memory_journal`.

Контекст: спогад і книга світу → `NOT_FOR_SCENE`; `memory_for_update` без підтвердження, будь-який її `ValueError` (`MemoryApprovalRequired`, `MergeRequired` теж) → `NO_PAST`; рейтинг-ліміт — `enforce_rating`. Системний текст — `pass_system(role_prompt('memory', …))`; wire 5. Запит вміщається, коли виконано всі три умови: тіло не більше `PASS_INPUT_BYTES`; оцінка токенів не більша за `context_tokens − max_output_tokens`; символи системного й користувацького тексту не більші за `max_input_chars`. Перевірка — на тексті вже з промптом проходу. Не вміщається → `narrower` один раз → `ROLE_LIMIT` (не вистачило ліміту ролі; називає вікно чи символи, потрібне й наявне) або `TOO_LARGE` (понад `PASS_INPUT_BYTES`; збільшення ролі не допоможе). Бандл: `stage='memory_facts'`, `policy_role='auditor'`, без `dependency_snapshot` і `target_cas`, `input_refs` = джерела накладки + проза, `fragments` = `MemoryStageParts.fragments` + `facts_prose_id`.

Проводка: `STAGE_POLICY_ROLE['memory_facts']='auditor'`; `MULTI_SCENE_STAGES` += етап; `generation_request` обробляє `memory_facts` як `memory` (та сама схема й ім'я схеми `memory`, бо це виміряний запит); `stages.py` за зразком `memory_entities`: `attempt.context['memory_facts_events']` або `['memory_facts_failure']{category, message}`, версія не пишеться; `MemoryViolations` та інші `ValueError` → `protocol`, відмова словами → `refusal_unknown`. Події з `claim_id` журналу сцени вилучає запуск (Task 6).

- [ ] **Step 1: Тести.**
  - Накладка: порядок джерел із двома сценами й журналом між ними; дублікат `claim_id`; цитати немає в прозі джерела журналу → подія випала; факти сцени поза `past` випали; знімок серії як перше джерело; накладка з учасниками має `schema_version == 4`.
  - Контекст: `test_request_equals_the_bench_pass[full|narrowed]` — тіло дорівнює `generation_request('memory', role, fact_pass.pass_system(q.system), q.user, q.fragments)` стенда над тією самою накладкою, крім `max_tokens` (сховище й роль — як у `test_memory_request_parity_with_build_context`; для `narrowed` обидві сторони звужують).
  - `test_pass_sees_earlier_facts_not_own`; кожна причина-рядок окремим тестом; `test_custom_prompts_are_not_read` (власні промпти Ревізора й Архіваріуса не змінюють тіла); `test_size_limit_is_in_bytes` (96 001 байт → звуження, далі `TOO_LARGE`); `test_role_limit_reason_names_window_and_need` (вікно 32 768 → `ROLE_LIMIT`, а не `TOO_LARGE`); `test_first_scene_needs_no_memory`; `test_own_memory_not_required`.
  - Зусилля: параметризовано anthropic/openai/openrouter/venice → відповідне поле `medium`; local і venice з вимкненим thinking → поля немає; результат проходить `ProviderSettings.model_validate`.
  - Етап: події в `attempt.context`; версій не додалося; обрізана, порожня, пошкоджена `�`, відхилена за змістом відповідь дають категорії `output_limit`, `empty_output`, `broken_output`, `refusal_content`; `context_rating` враховує попередню сцену з вищим рейтингом.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/memory tests/generation tests/providers -q` → passed.
- [ ] **Step 5: Коміт** `feat(memory-facts): накладка, запит і етап проходу`.

### Task 5: Перегляд і готовність

**Files:**
- Create: `src/storygen/generation/facts_plan.py`, `src/storygen/web/routes_memory_facts.py`
- Modify: `src/storygen/generation/readiness.py`, `src/storygen/web/app.py`, `SPEC.MD` і traceability (`S05`)
- Test: `tests/generation/test_facts_plan.py`, `tests/web/test_memory_facts_api.py`

**Interfaces**
- Consumes: `build_facts_context`, `resolve_facts_model`, `scene_facts`.
- Produces:

```python
FACTS_PLAN_CHANGED, FACTS_RUNNING, NOTHING_TO_DO: str
PASS_TYPICAL_OUTPUT = 1200; BYTES_PER_TOKEN = 2.4
def facts_plan(repo, story_id, scene_id=None, view=None) -> dict
# ключі: ready, reason, scenes [scene_id], skipped [{scene_id, reason}], calls_bound = 2*len(scenes),
#        cost {per_call_usd, total_usd, typical_usd, reason}, model {provider, model, effort}, measured (пара, на якій міряли: anthropic, claude-sonnet-5-5, medium),
#        experimental (мова твору не en), plan_fingerprint
def readiness(repo, request, view=None) -> dict   # форма черги, як entities_plan.readiness
# POST /api/stories/{id}/memory-facts/preview  {scene_id: str | None}
```

Обсяг: із `scene_id` — лише ця сцена, навіть свіжа; без нього — усі активні сцени із завершеною прозою (`finished_prose`) без свіжого доповнення, у порядку книжки, крім спогадів; книга світу — не готово з причиною. Причини на кшталт `NO_PAST`, `ROLE_LIMIT` і `TOO_LARGE` ідуть у `skipped`.

Ціна: `per_call` = тариф(`PASS_INPUT_TOKENS`, `min(4000, ліміт ролі)`); `total` = ×`calls_bound`; `typical` = сума тарифів (⌈байти тіла / 2.4⌉, 1 200). Немає тарифу → причина `audit_cost`; local → без USD. Бюджетний ліміт хмарної моделі обов'язковий (`NO_BUDGET_LIMIT`). Політика — `_check_model_policy(repo, 'auditor', …)` над рейтингом усіх сцен-джерел.

Відбиток: сцени з версіями прози, `skipped`, провайдер, модель, endpoint, зусилля, ліміти, тариф, бюджет. Запитів і фактів у ньому немає: запуск сам змінює накладку наступних сцен.

- [ ] **Step 1: Тести.** `test_scope_skips_fresh_flashback_and_missing_prose`; `test_stale_layer_is_in_scope`; `test_explicit_scene_runs_again_when_fresh`; `test_bound_and_prices` (3 сцени → `calls_bound == 6`, `total == 6 × per_call`, `typical < total`); `test_fingerprint_changes_with_prose_model_effort_tariff_budget` і не змінюється від іншої зміни твору (назва); `test_cloud_without_limit_is_refused`; `test_local_has_no_usd`; `test_policy_block_names_the_auditor`; `test_preview_writes_nothing` (байти БД і список версій ті самі); маршрут: 200, 404 на чужу сцену.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** passed.
- [ ] **Step 5: Час перегляду.** Разовий замір на синтетичному творі зі 100 сцен і журналом 2 000 подій; число записати в опис PR. Понад 10 с — зупинитись і винести власнику.
- [ ] **Step 6: Коміт** `feat(memory-facts): перегляд запуску й ціни`.

### Task 6: Запуск

**Files:**
- Create: `src/storygen/generation/facts_run.py`
- Modify: `src/storygen/generation/worker.py` (enqueue, 409, давній відбиток, cancel, resume, `_execute`), `readiness.py` (`run_readiness`: залишок межі), `web/static/run-progress.js` і `i18n.json` (підпис етапу), `SPEC.MD` і traceability (`S06`)
- Test: `tests/generation/test_facts_run.py`

**Interfaces**
- Consumes: усе вище; `_Announced`, `_cancelling`, `_cost_nanos`, `_finish`, `_save_checkpoint`, `_unsent`, `CALL_FAILURES`, `UNSENT_FAILURES` з `extract_run`.
- Produces: `execute(coordinator, run_id)`, `publish(run, partial, exhausted=False) -> dict`.

Контрольна точка: `{phase: 'reading', pending: [scene_id], calls, calls_bound, retried, cost_nanos, per_call_usd, done, facts, skipped}` → `{phase: 'done', summary: {scenes, facts, skipped: [{scene_id, reason}], partial, calls, cost_usd}}`.

Цикл за зразком `entities_run`, з відмінностями: одиниця — сцена; контекст будується наново перед кожним викликом (накладка вже містить факти попередніх сцен запуску); рядок замість контексту → пропуск без виклику; відмова з `CALL_FAILURES` (і `broken_output`) → один повтор, далі пропуск `SKIP_NO_ANSWER`; решта збоїв → `failed` з продовженням. Після успіху: вилучити події з `claim_id` журналу сцени; перевірити голову прози; зберегти версію (`input_refs=[]`, `source_run_id`); `publish_memory_facts` із поточною ревізією, один повтор за `RevisionConflict`; `None` → пропуск `PROSE_CHANGED`.

- [ ] **Step 1: Тести** (фальшивий шлюз за зразком `Marker` із `test_entities_run.py`):
  - `test_run_saves_layer_in_reading_order_and_second_request_sees_first_facts`;
  - `test_empty_answer_list_is_saved_and_not_asked_again`;
  - `test_rejected_answer_retried_once_then_skipped`; `test_calls_never_exceed_bound` (усі відповіді погані: викликів рівно `2 × сцен`);
  - `test_provider_failure_stops_and_resume_continues`; `test_unsent_call_is_given_back`;
  - `test_crash_inside_call_spends_it_and_finished_scenes_are_not_repeated`;
  - `test_prose_changed_during_call_keeps_answer_in_attempt` (версій і голови немає, причина в підсумку);
  - `test_scene_trashed_before_its_turn_is_skipped`;
  - `test_claims_of_own_journal_are_not_saved`;
  - `test_old_fingerprint_is_409_and_changed_plan_fails_at_start`;
  - `test_second_run_and_active_rebuild_memory_are_409`, `test_rebuild_memory_is_not_blocked_by_this_run`, `test_paused_run_does_not_block_but_resume_checks`;
  - `test_cancel_publishes_partial_summary`, `test_pause_and_resume`, `test_done_run_cannot_resume`;
  - `test_all_writing_modes` (chat, obscura, author);
  - `test_budget_refusal_and_policy_block_are_failed_and_resumable`;
  - `test_bridge_cannot_start_it_yet` (запит із заголовком моста відхилено: режиму немає в `BRIDGE_RUN_MODES`);
  - `test_run_writes_only_the_layer` (Ф2: голови й ревізії сцен, тексти журналів, `link_verdict:` ті самі; обидві дії — повний і частковий запуск).
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/generation/test_facts_run.py tests/generation/test_worker.py tests/generation/test_entities_run.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(memory-facts): запуск доповнення пам'яті`.

### Task 7: Таблиця пам'яті

**Files:**
- Modify: `src/storygen/memory/forwarding.py` (`memory_view_from_view`), `src/storygen/web/routes_memory_facts.py`, `src/storygen/web/static/memory-table.js`, `i18n.json`, `SPEC.MD` і traceability (`S07`)
- Test: `tests/memory/test_memory_view_facts.py`, `tests/web/test_memory_facts_api.py`, `tests/web/js/memory-table.mjs`

**Interfaces — Produces:**

```python
# memory_view: fact_rows — доповнення сцен родоводу й самої сцени, порядок читання; є й без голови пам'яті
# {claim_id, scene_id, text, quote, supporting_quotes, source_scene (номер), source_title, removed: bool}
# PUT /api/stories/{id}/memory-facts/{claim_id}  {scene_id, removed: bool, expected_revision} -> Story
```

`story_revision` повертається й без голови пам'яті (потрібна для CAS). Ключ `fact_rows` завжди є в маршруті таблиці; `rows` і `fingerprint` ті самі. `memory_view_from_view(..., place_details=False)` (MCP, `save_forwarding`) `fact_rows` не обчислює.

У таблиці рядок доповнення має позначку «доповнення» замість прапорця передавання, категорію «Факт», цитату, сцену й кнопку «Прибрати» / «Повернути»; типу, «Передавати далі» й деталей місця немає. Прибраний рядок показано приглушеним. Пошук, фільтри категорії й сцени діють і на ці рядки; лічильник передавання їх не рахує. Кнопка зберігає одразу (CAS ревізії твору, як тип запису) і не змінює незбережених позначок; поки триває збереження, її вимкнено.

- [ ] **Step 1: Тести.** Python: рядки родоводу й самої сцени, несвіже доповнення показує лише чинні, прибрані з `removed=True`, `rows`/`fingerprint` рівні з доповненням і без, MCP-контекст без `fact_rows`; маршрут: прибрати, повернути, 409 на давню ревізію, 422 на невідомий запис. JS: позначка й кнопка, запит `PUT` з ревізією, незбережений `pending` уцілів, лічильник незмінний, фільтри, 409 показує повідомлення.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** passed.
- [ ] **Step 5:** Переглянути таблицю в браузері на нейтральному прикладі (світла й темна тема, вузьке вікно).
- [ ] **Step 6: Коміт** `feat(memory-facts): рядки доповнення в таблиці пам'яті`.

### Task 8: Наскрізна перевірка й PR

**Files:** Create `tests/integration/test_memory_facts_core.py`; Modify `SPEC.MD` (посилання з MEMORY-001 і VALID-AUDITOR, сумісність, відомі обмеження), traceability (`S08` — інваріанти), журнал виконання `2026-10-20-remediation-progress.md`.

- [ ] **Step 1: Тест** `test_core_end_to_end`: книга з трьох сцен → перегляд → запуск → правка прози другої сцени → перегляд називає лише її → повторний запуск → fsck чистий → резервна копія й відновлення зберігають шар → запити всіх чинних етапів ті самі, що без шару.
- [ ] **Step 2:** Повний `python scripts/verify.py` (у фоні) і `python scripts/check_docs.py`; числа passed/failed/errors/skipped — в опис PR.
- [ ] **Step 3:** У SPEC назвати: незворотність для всієї теки даних після першого запуску чи доповнення; українська — експериментально; доповнень попередніх книжок серії немає; модель без зусилля дає відмову провайдера; обраний варіант межі.
- [ ] **Step 4:** Cross-review у фоні; опрацювати знахідки (`superpowers:receiving-code-review`).
- [ ] **Step 5:** PR на `main`. Документація користувача: не змінюється, бо дія ще недоступна з інтерфейсу; інструкції uk/en — PR 3.
- [ ] **Step 6: Наскрізне рев'ю ядра** як цілого; знахідки записати для плану обв'язки (PR 2 і PR 3).

Після злиття кожного PR — оновити `C:\Projects\text-generator` за `AGENTS.md` і перевірити ревізію.
