# Перевірка фактів: обв'язка (PR 2 і PR 3) — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Запуск `fact_check` знаходить суперечності між фактами сцени й книжки, зберігає їх окремо від висновків про зв'язки, а автор бачить їх у вікні Obscura, відхиляє й міняє поріг t; обидві платні дії доступні з інтерфейсу та чату.

**Architecture:** PR 2 переносить зі стенда чисту логіку (розмітка, зведення, кошики, арбітр, суддя) у пакет `factcheck`, додає рядки `app_settings`, чотири етапи й запуск за зразком `facts_run`. PR 3 додає діалоги запуску, панель «Факти», поріг, MCP і сайт.

**Tech Stack:** Python 3.12, pydantic (`extra='forbid'`), FastAPI, SQLite (payload JSON), pytest; ES-модулі з `node` у тестах.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-02-fact-check-product-design.md` (затверджено 2026-12-02): §1 (знахідки, розмітка, покриття, t), §3, §4, інваріанти Ф1–Ф7, §6. Ядро: [2026-12-02-fact-check-core.md](2026-12-02-fact-check-core.md), злито PR 400, 401, 402.

**Межі (`detent:pr-slicing`).**
- PR 2 — задачі 1–6. PR 3 — задачі 7–11, лише після злиття PR 2.
- Задачі 7 і 8 (частина `memory_facts`) стоять на вже злитому коді. Решта PR 3 стоїть на PR 2, тож перед нею — **звірка**: наскрізне рев'ю PR 2 записано в журнал, а блоки Interfaces нижче порівняно зі злитим кодом; розбіжність виправляється в плані першим комітом PR 3.
- Рефакторингу немає: у `stages.py` і `worker.py` лише нові гілки, тож окремий PR не потрібен.

## Питання до власника

1. **Межі входу в байтах (зміна §3.8, як варіант B у ядрі).** Без профілю продукт рахує один байт за токен. Офлайн, на тілах запитів «Оз» і «Енн» з відомими токенами (викликів не було):

| Етап | Тіл | Байтів, медіана / максимум | Байтів на токен (мін.) | Межа §3.8, токенів | Буквально (1 байт = 1 токен) | Пропозиція, байтів |
|---|---|---|---|---|---|---|
| арбітр | 159 | 20 592 / 26 815 | 2.35 | 16 000 | понад межу вже медіанний запит | 38 400 (× 2.4) |
| розмітка | 24 | 16 760 / 17 746 | 2.42 | 12 000 | понад межу вже медіанний запит | 28 800 (× 2.4) |
| зведення | 4 тіла, 7 викликів | 5 141–8 438 | 1.87 | 16 000 | вміщається | **28 800 (× 1.8)** |
| суддя | 94 | 13 962 / 28 247 | 2.63 | 24 000 | найбільші понад межу | 57 600 (× 2.4) |

   Множник 2.4 дає те саме застереження, що в ядрі: за 0.5 токена на байт межовий запит може коштувати до 20% більше. Для зведення (короткі імена, щільніший текст) 2.4 дало б до 28%, тому 1.8, і тоді за 0.5 токена на байт вхід 14 400 токенів — у межі. Перевищення вхідної межі ціни можливе також для тексту, щільнішого за 0.5 токена на байт. **Рекомендація: так.**

2. **Моделі без `json_schema`.** Типовий `response_mode` ролі — `prompt_json`, а промпти стенда форми JSON не описують (її давала схема). Без доповнення така роль провалила б кожну відповідь. **Рекомендація:** у `json_schema` запит дорівнює стендовому; у `prompt_json` до системного тексту додається рядок про JSON і сама схема. Другий шлях не міряно, перегляд каже це.

3. **Сайт.** Окремої «сторінки Ревізора» (§4) на сайті немає. **Рекомендація:** новий слаг `fact-check` («Перевірка фактів» / «Fact check») після `memory`, з посиланнями з `memory`, `revision`, `mcp`, `models`.

План написано для рекомендацій. Відповіді вносить у §3.8 і §4 спеки перший коміт PR 2.

## Прийняті рішення (спека їх не фіксує)

1. **Нові модулі** — пакет `src/storygen/factcheck/` без IO (логіка стенда), `storage/fact_check.py` (рядки), `generation/fact_check_*.py` (вхід, запити, план, запуск).
2. **Варіант кошиків — `entity`** (`(сутність, '*')`): саме він дав D@v2. Групи `map` і `everywhere` не переносяться.
3. **ID запису в запиті розмітки** — `v_` + 12 знаків sha1 від `claim_id + '\n' + текст`, як на стенді; ключ рядка — `sha256` за §1. Збіг коротких ID у пакеті — помилка побудови пакета: другий запис переходить у наступний.
4. **Походження** в запиті: `scene 12` / `сцена 12`; знімок серії — `earlier book` / `попередня книга`. На стенді це були id сцен корпусу; формат рядка той самий.
5. **Порядок `past`:** `candidate_events(past)`, потім події доповнень у порядку читання. Порядок стенда (за джерелами) дав би іншу нумерацію B; на вибір кандидатів він не впливає.
6. **«Передавати далі» не діє:** вимкнений запис лишається фактом книжки, як на стенді.
7. **Чинна пам'ять сцени:** голова `memory` є, `memory_build._memory_valid`, і `memory_for_update` дає `past` без підтвердження. Інакше `partial` з причиною `no_memory`, викликів немає.
8. **Цитата діє, якщо дослівно є в поточній прозі сцени, яку називає** (Ф3). Свій факт журналу, чия цитата зникла, не перевіряється, і сцена `partial` (`quote_lost`); факт книжки показується без цитати як `quote_lost`. Запис автора без цитати: свій не перевіряється й `partial` не дає; факт книжки — `author`.
9. **Температура й зусилля** розмітки й арбітра — ролі. Зведення й суддя: `low` через `EFFORT_FIELDS` за правилом `resolve_facts_model`. Власні промпти ролей не читаються.
10. **Повтор:** той самий запит ще раз; повторюються `RETRIED_FAILURES` (`facts_run`). Збій провайдера, відмова, бюджет — `failed` з продовженням.
11. **Оплачена відповідь не купується двічі.** Відповідь етапу лежить у `attempt.context['fact_check_answer']`. На старті й продовженні запуск читає свої завершені спроби в мапу «відбиток запиту → відповідь» і бере її замість виклику. Це знімає зауваження рев'ю про аварію між відповіддю й записом.
12. **Два відбитки.** Відбиток **плану** не потребує розмітки: сцени запуску з головами prose/memory, усі `memory_facts_heads` і `memory_facts_removed`, число нерозмічених записів, обидва виконавці з лімітами, тарифи, бюджет, `again`. Відбиток **входу** сцени (§3.5) існує лише в запуску: sha256 готових запитів арбітра з провайдером, моделлю, зусиллям і `prompt_id`.
13. **«Перевірити знову»** — `RunRequest.fact_check_again: bool` (`exclude_if` хибне); MCP його не має.
14. **Звичайна оцінка:** арбітр 3 × (9 000 вхід, 1 100 вихід) на сцену; суддя 0.6 × (5 600, 170); розмітка на пакет (6 750, 11 000); зведення (2 600, 3 300). Це медіани `calls.jsonl` (§0.2); ліміти ролі, якщо менші, виграють.
15. **Запит судді понад межу:** знахідки лишаються нерозібрані, сцена `partial` (`judge_too_large`). Знахідки на сцену не діляться між запитами, як на стенді.
16. **Українські промпти й підписи запиту** — переклад у тих самих місцях; категорії мають сталі англійські `name`, опис і приклади — мовні.

## Висновки рев'ю ядра → куди

| Висновок (журнал) | Рішення |
|---|---|
| «Прибрати» лише за `claim_id` | зроблено, PR 402; вхід перевірки бере `scene_facts().events` |
| втрачений фокус, фільтр сцен | Task 11 |
| запуск однієї сцени з кошика не продовжується | Task 11 для обох режимів |
| занижена звичайна ціна першого запуску | поза обсягом: текст перегляду каже «орієнтовно» (Task 7) |
| хмара без тарифу не блокується | поза обсягом: бюджетний ліміт обов'язковий, перегляд показує причину невідомої ціни |
| аварія між відповіддю й записом | для `fact_check` — рішення 11; для `memory_facts` поза обсягом (одна сцена) |
| «Факт» без англійського перекладу | Task 11 |

## Global Constraints

- **Жодного платного виклику** (облік $67.87 з $72). Лише фальшиві шлюзи; стенд — офлайн. Спроба на реальній моделі — питання до власника, не крок.
- Стенд (`docs/superpowers/specs/2026-12/2026-12-01-fact-cards/`, `scripts/continuity_bench/`) не змінюється, крім `PRODUCT_MODULES`, якщо тест повноти цього вимагає.
- Ф1: запити й відбитки brief/draft/edit/memory/audit/`memory_facts`, застарілість і валідність ті самі. Рядки `fact_*` не читає ні `ContextView`, ні `SHARED_FIELDS`, ні відповідь `GET /api/stories/{id}`.
- Ф2: прозу, журнал, доповнення й висновки про зв'язок не пишемо. Ф3: показана цитата дослівно є в поточній прозі. Ф4: відхилена з тим самим ключем не повертається. Ф5: зміна t не викликає моделі. Ф6: викликів не більше межі. Ф7: твір без нових полів і зі стандартним t серіалізується байт у байт.
- Межі: пакет розмітки 100; 150 фактів книжки в запиті; 10 запитів арбітра на сцену; викликів `4·⌈N/100⌉ + 2` (розмітка) + 2 (зведення) + 14 на сцену (12 арбітра, 2 судді). Вихід: арбітр 8 000, розмітка 20 000, зведення 16 000, суддя 4 000; менші ліміти ролі виграють.
- Вхід у байтах тіла (`request_bytes`) / токени ціни: арбітр 38 400 / 16 000; розмітка 28 800 / 12 000; зведення 28 800 / 16 000; суддя 57 600 / 24 000. Вікно й `max_input_chars` ролі діють окремо, як у `build_facts_context`.
- t: 1–99, типово 80. Некоректна оцінка арбітра → 50.
- Англійський системний текст і схема дорівнюють `cards.py`: розмітка `base-v1`, `CANON_*`, `ARBITER_V2_*`, `FILTER_*`.
- `SPEC.MD` (Requirement `FACT-CHECK` після `MEMORY-FACTS`) і `docs/verification/traceability.json` — у тому ж коміті, що й код; `python scripts/check_docs.py` після кожної задачі. Новий серверний текст отримує uk/en в `i18n.json`.
- Інтерпретатор `C:\Projects\text-generator\.venv\Scripts\python.exe`, `PYTHONIOENCODING=utf-8`; далі `python`. Коміти закінчуються `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Кожен PR — на `main`; перед ним `scripts/verify.py` і cross-review у фоні (`npx -y @ysilvestrov/detent cross-review --author claude --reviewer agy --model gemini-4-neon`). Зливає власник. `docs/STATUS.md` не комітимо.

## Review Focus

1. **Автор відхилив знахідку, поки запуск перевіряє ту саму сцену.** Запис сцени зливається з рядком у базі, відхилення лишається. Тест — Task 2.
2. **Типові ліміти ролі (вікно 8 192).** Запит арбітра не вміщається: він ділиться за лімітом ролі, а коли один факт книжки не вміщається, сцена `partial` і причина називає ліміт, який треба збільшити; запуск не зависає. Тест — Task 5.
3. **Автор виправив прозу після перевірки.** Знахідка, чий факт або цитата зникли, не показується; рішення судді про змінений абзац не діє; `complete` не видається за поточний. Тест — Task 4.
4. **Книжка на 500 сцен.** Перегляд і огляд не читають той самий журнал більше разу й не роблять роботи, квадратичної від записів. Тест — Task 4 (лічильник розборів, не секундомір).
5. **Перезапуск посеред сцени.** Отримані відповіді не купуються вдруге, загальна межа не перевищена, знахідки не дублюються. Тест — Task 6.

---

# PR 2 — перевірка фактів

### Task 1: Логіка стенда й промпти

**Files:**
- Create: `src/storygen/factcheck/{__init__,categories,prompts,tagging,buckets,judging}.py`, `src/storygen/factcheck/resources/{fact_categories_v1.json, fact_tags,fact_canon,fact_arbiter,fact_judge}_{uk,en}_*.txt`
- Modify: `src/storygen/language.py` (`PROMPTS`: `fact_tags_v1`, `fact_canon_v1`, `fact_arbiter_v2`, `fact_judge_v1`), `pyproject.toml` (package-data), `SPEC.MD`, traceability (`FACT-CHECK-S01`); спека §3.8 і §4 (відповіді власника)
- Test: `tests/factcheck/test_bench_parity.py`, `tests/factcheck/test_logic.py`

**Interfaces — Produces** (запис: `Record(id, text, quote, origin)`; `id` — короткий ID):

```python
def tag_system(language) -> str
def tag_user(records: list[Record], language) -> str
def parse_tags(raw: str, ids: list[str]) -> dict[str, Tag]            # Tag(entities: tuple[str, ...], category: str)
def canon_system(language) -> str
def canon_user(names: list[str], language) -> str
def parse_canon(raw: str, names: list[str]) -> dict[str, str]
def scene_buckets(own, past, prior, tags, canon) -> dict[str, Bucket]  # сутність -> Bucket(own, book)
def arbiter_requests(buckets, records, language, limit=150) -> list[ArbiterRequest]  # user, s, b, texts
def parse_pairs(raw, request) -> list[Pair]                           # Pair(own, book, explanation, confidence)
def drop_transitions(pairs, prior) -> list[Pair]
def dedupe_pairs(pairs) -> list[Pair]
def judge_request(scene_label, prose, items, language) -> JudgeRequest # user, keys; без абзацу — NO_TEXT
def paragraph(prose: str, quote: str) -> str | None
def parse_decisions(raw: str, n: int) -> dict[int, tuple[str, str]]
def prompt_id(stage, language) -> str                                  # sha256[:12] системного тексту й схеми
SCHEMAS: dict[str, dict]                                               # fact_tags | fact_canon | fact_arbiter | fact_judge
def stage_system(stage, language, response_mode) -> str
```

`stage_system` у `json_schema` — текст ресурсу; у `prompt_json` — він, порожній рядок, `Answer with JSON only, matching this JSON Schema:` / `Відповідай лише JSON за цією JSON Schema:` і схема компактним JSON. `parse_*` спершу знімають обгортку `unwrap_model_json`.

- [ ] **Step 1: Тести паритету.** `cards.py` завантажується з теки проби через `importlib`; фікстура вигадана (3 сутності, 170 фактів книжки, зміна запису, факт без цитати):
  - `test_systems_and_schemas_equal_the_bench`: чотири системні тексти (`json_schema`) і `SCHEMAS` дорівнюють `tag_system(cats)`, `CANON_SYSTEM`, `ARBITER_V2_SYSTEM`, `FILTER_SYSTEM` та їхнім схемам;
  - `test_tag_and_canon_user_texts_equal_the_bench`;
  - `test_arbiter_requests_equal_the_bench_entity_variant`: `[r.user for r in …] == [r['user'] for r in cards.arbiter_requests(cards.scene_buckets(…, variant=entity), …)]`, зокрема рядок групи `Ім'я / *` і `(part 2)` для 170 фактів;
  - `test_judge_request_equals_the_bench` (з абзацом і з `NO_TEXT`).
- [ ] **Step 2: Тести логіки,** перенесені з `test_cards.py`: повнота ID розмітки й невідома категорія; зведення (ім'я у двох групах, чуже ім'я, пропущене ім'я — своє); власний `prior` не пара, але кандидат для інших; великий кошик; ID із текстом рядка; невідомий ID відкинуто; оцінки `True`, `101`, `"90"` → 50; `dedupe_pairs` лишає найбільшу оцінку з її поясненням; рішення судді з булевим чи повторним номером відкинуто. Нові: `test_prompt_json_system_carries_the_schema`, `test_uk_prompts_name_every_id_and_rule` (ті самі `S…`/`B…`, `keep`/`drop`, категорії), `test_paragraph_matches_verbatim_quote_only`.
- [ ] **Step 3:** `python -m pytest tests/factcheck -q` → FAIL (немає модуля).
- [ ] **Step 4:** Реалізувати. `paragraph` шукає дослівну цитату (Ф3); нормалізація стенда не переноситься.
- [ ] **Step 5:** `python -m pytest tests/factcheck -q` → passed; `python scripts/check_docs.py` → без помилок.
- [ ] **Step 6: Коміт** `feat(fact-check): логіка й промпти зі стенда`.

### Task 2: Рядки, поріг, fsck

**Files:**
- Create: `src/storygen/factcheck/models.py`, `src/storygen/storage/fact_check.py`, `src/storygen/storage/fact_check_checks.py`
- Modify: `domain.py` (`Story.fact_threshold: int = Field(80, ge=1, le=99, exclude_if=lambda v: v == 80)`), `storage/integrity.py`, `storage/authoring.py` і `repository.py` (`update_fact_threshold(story_id, value, expected_revision)`), `SPEC.MD`, traceability (`S02`)
- Test: `tests/storage/test_fact_check_rows.py`

**Interfaces — Produces:**

```python
class FactSide(DomainModel): claim_id: str; text: str; quote: str        # quote може бути ''
class FindingJudge(DomainModel): decision: Literal['keep', 'drop']; reason: str; model: str; prompt_id: str; scene_prose_sha: str; source_paragraph_sha: str; at: str
class FactFinding(DomainModel): story_id; scene_id; own: FactSide; source: str; book: FactSide; confidence: int; explanation: str; dismissed_at: str | None; judge: FindingJudge | None; run_id: str; attempt_id: str
class FactCoverage(DomainModel): story_id; scene_id; input_fingerprint: str; records_sha: str; models: dict[str, str]; prompts: dict[str, str]; finding_keys: list[str]; scenes_without_facts: int; state: Literal['complete', 'partial']; reasons: list[str]; run_id: str; at: str
def version_key(claim_id: str, text: str) -> str
def finding_key(scene_id, own: FactSide, source: str, book: FactSide) -> str   # без claim_id
def load_tags(repo, story_id, keys, model, prompt_id) -> dict[str, Tag]
def save_tags(repo, story_id, tags, model, prompt_id) -> None
def load_canon(repo, story_id) -> FactCanon | None      # names_sha, model, prompt_id, map
def save_canon(repo, story_id, canon) -> None
def load_findings(repo, story_id, keys=None) -> dict[str, FactFinding]
def load_coverage(repo, story_id, scene_id=None) -> dict[str, FactCoverage]
def publish_scene(repo, coverage, findings: dict[str, FactFinding]) -> None    # одна транзакція
def set_judge(repo, story_id, decisions: dict[str, FindingJudge]) -> None
def set_dismissed(repo, story_id, key, dismissed: bool) -> FactFinding
```

Префікси: `fact_tags:`, `fact_canon:`, `fact_finding:`, `fact_check:`. `publish_scene` у `BEGIN IMMEDIATE` читає наявні рядки: `dismissed_at` береться з бази, `judge` — новий або, якщо нового немає, з бази; запис про сцену в кошику чи чужу — нічого не пише. `set_dismissed` невідомого ключа — `ValueError` `Знахідки немає`. `load_tags` бере лише рядки тієї самої моделі й промпту.

- [ ] **Step 1: Тести:** `test_story_with_default_threshold_is_byte_identical`, `test_threshold_bounds` (0 і 100 відхилено), `test_threshold_is_cas` (стара ревізія — `RevisionConflict`), `test_finding_key_ignores_claim_ids_and_changes_with_text_or_quote`, `test_dismissal_made_during_a_run_survives_publish` (Review Focus 1), `test_republish_replaces_finding_keys_and_keeps_rows`, `test_publish_keeps_a_judge_decision_when_the_new_one_is_missing`, `test_tags_of_another_model_or_prompt_are_not_used`, `test_fsck_reports_each_damaged_row` (4 префікси: чужий ключ, зламаний JSON, чужа сцена → `invalid_fact_row`), `test_backup_and_trash_keep_rows`.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/storage/test_fact_check_rows.py tests/storage/test_integrity.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(fact-check): знахідки, розмітка, покриття й поріг`.

### Task 3: Етапи й запити

**Files:**
- Create: `src/storygen/generation/fact_check_context.py`
- Modify: `providers/requests.py` (схема `SCHEMAS[stage]`, назва — етап), `providers/policy.py` (`STAGE_POLICY_ROLE`: перші три — `memory`, `fact_judge` — `auditor`; усі чотири в `MULTI_SCENE_STAGES`), `generation/broken_text.py` (`REJECT`), `generation/stages.py` (один блок на `FACT_CHECK_STAGES`), `context_labels.py`, `SPEC.MD`, traceability (`S03`)
- Test: `tests/generation/test_fact_check_stage.py`

**Interfaces — Produces:**

```python
FACT_CHECK_STAGES = ('fact_tags', 'fact_canon', 'fact_arbiter', 'fact_judge')
LIMITS: dict[str, StageLimit]   # input_bytes, input_tokens, output_tokens (Global Constraints)
def resolve_executor(roles, stage) -> RoleSettings | None
def build_fact_context(repo, story_id, scene_id, stage, settings, user, refs) -> ContextBundle | TooLarge
@dataclass(frozen=True)
class TooLarge: reason: str     # текст із назвою ліміту
```

`refs` — версії прози сцен, чиї факти чи текст ідуть у запит (рейтинг усіх цих сцен); для знімка серії — сама версія знімка. `attempt.context['fact_check_answer']` — сирий текст завершеної відповіді; розбір робить запуск, бо він знає запит. Відповідь, яка не розбирається як JSON-об'єкт, — `protocol`; збій — у `attempt.context['fact_check_failure']{category, message}` з тими самими категоріями, що в `memory_facts`. Текст відмови: `Модель відмовилася відповідати через зміст. Виберіть іншу модель і продовжте перевірку фактів`. Причини `TooLarge`: межа байтів — `запит перевірки фактів більший за {p0} байтів; збільшення лімітів ролі не допоможе`, вікно — `запит не вміщається у вікно ролі «{p0}»: потрібно {p1} токенів, у налаштуваннях {p2}`, символи — `запит не вміщається в ліміт входу ролі «{p0}»: потрібно {p1} символів, у налаштуваннях {p2}`.

- [ ] **Step 1: Тести:** `test_request_body_schema_equals_the_bench[stage]`; `test_prompt_json_role_gets_schema_in_system_and_no_response_format`; `test_effort_low_for_canon_and_judge_role_effort_for_the_rest[provider]` (local і Venice з `venice_disable_thinking` — без поля); `test_output_is_min_of_stage_and_role`; `test_too_large_names_the_limit[bytes|context|chars]`; `test_failure_categories[...]` (як у `test_facts_stage.py`, чотири етапи); `test_stage_writes_no_version`; `test_rating_covers_source_scenes_and_both_roles_need_consent`; `test_custom_prompts_are_not_read`; `test_broken_letters_reject_the_answer`.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/generation/test_fact_check_stage.py tests/generation/test_facts_stage.py tests/generation/test_model_policy_stages.py tests/generation/test_auditor_settings.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(fact-check): етапи розмітки, зведення, арбітра й судді`.

### Task 4: Вхід сцени й показ

**Files:**
- Create: `src/storygen/generation/fact_check_input.py`, `src/storygen/generation/fact_check_view.py`
- Modify: `SPEC.MD`, traceability (`S04`)
- Test: `tests/generation/test_fact_check_input.py`, `tests/generation/test_fact_check_view.py`

**Interfaces**
- Consumes: `scene_facts`, `lineage_facts`, `memory_for_update`, `candidate_events`, рядки Task 2.
- Produces:

```python
@dataclass(frozen=True)
class CheckRecord: key: str; claim_id: str; text: str; quote: str; source: str; state: Literal['quoted', 'author', 'series', 'quote_lost']
# key = version_key; source = scene_id | 'series_start'
@dataclass(frozen=True)
class SceneInput: scene_id: str; own: tuple[CheckRecord, ...]; past: tuple[CheckRecord, ...]; prior: dict[str, str]; reasons: tuple[str, ...]; stale_facts: int; scenes_without_facts: int; series_start: bool
def scene_input(view, scene) -> SceneInput | None          # None: спогад, книга світу, без завершеної прози
def story_inputs(view, scenes=None) -> dict[str, SceneInput]
def coverage_warning(view, inputs) -> dict                  # {scenes_without_facts, stale_facts, series_start}
def scene_state(repo, view, scene_id) -> dict               # {state, reasons, warning, threshold, findings, dismissed, checked_at}
def story_state(repo, view) -> dict                         # {scenes: [{scene_id, state, findings}], warning, threshold}
def judge_valid(view, finding) -> bool
```

`state`: `unchecked | complete | partial | stale`; `stale` — поточні голови (проза, пам'ять, доповнення, прибрані) дають інші `own`/`past`, ніж за останньої перевірки. Для цього покриття має `records_sha` — sha256 ключів, джерел і цитат `own` і `past`. Знахідка показується, коли її ключ є в `finding_keys`, обидва факти є у поточному вході (текст і цитата), її не відхилено і (`confidence ≥ t` або чинний `keep`, або чинного рішення немає). Поле знахідки `pending` — коли `confidence < t` без чинного рішення. Журнал кожної сцени розбирається через `memo` раз на view.

- [ ] **Step 1: Тести входу:** `test_own_is_added_or_changed_and_prior_is_its_old_text`; `test_past_has_states_timeline_series_start_and_earlier_layers`; `test_layer_of_the_scene_is_own_and_removed_records_are_out`; `test_hidden_forwarding_does_not_remove_a_book_fact`; `test_no_valid_memory_gives_reason_and_no_own`; `test_lost_quote_of_own_is_not_checked_and_gives_reason`; `test_lost_quote_of_book_fact_is_kept_without_quote`; `test_author_record_own_is_skipped_book_is_author`; `test_flashback_and_bible_have_no_input`; `test_arc_lineage_only`; `test_stale_layer_counts_in_warning`; `test_inputs_of_a_long_book_parse_each_journal_once` (Review Focus 4: 500 сцен, лічильник `load_memory` ≤ числа голів).
- [ ] **Step 2: Тести показу:** поріг 80 (80 показано, 79 `drop` сховано, 79 `keep` показано, 79 без рішення `pending`); `test_changing_threshold_calls_no_model` (Ф5); `test_edit_of_prose_hides_finding_and_makes_state_stale` і `test_judge_decision_expires_with_scene_prose_or_paragraph` (Review Focus 3); `test_dismissed_listed_apart_and_restorable`; `test_dismissed_stays_hidden_after_recheck` (Ф4); `test_shown_quotes_are_verbatim_in_current_prose` (Ф3, усі `state`); `test_reads_record_no_dependencies` (Ф1).
- [ ] **Step 3:** FAIL → **Step 4:** реалізувати → **Step 5:** обидва файли passed.
- [ ] **Step 6: Коміт** `feat(fact-check): вхід сцени й стан перевірки`.

### Task 5: План і готовність

**Files:**
- Create: `src/storygen/generation/fact_check_plan.py`
- Modify: `run_models.py` (`mode` += `fact_check`; `fact_check_plan_fingerprint`, `fact_check_again`, обидва з `exclude_if`; лише для цього режиму), `writing_mode.py` (`False`), `readiness.py` (`preview`), `SPEC.MD`, traceability (`S05`)
- Test: `tests/generation/test_fact_check_plan.py`

**Interfaces — Produces:** `fact_check_plan(repo, story_id, scene_id=None, again=False, view=None, checkpoint=None) -> dict`:

`{ready, reason, scenes, skipped, untagged, calls_bound, cost{total_usd, typical_usd, reason}, models{tags, canon, arbiter, judge}, measured, experimental, prompt_json, warning, limits_hint, plan_fingerprint}`; `readiness(repo, request, view=None, checkpoint=None)`.

Ціна межі — сума за етапами: число викликів × `tariff.price(input_tokens, min(output, роль))`; немає тарифу однієї з хмарних ролей → `total_usd=None` з причиною; дві локальні ролі → без USD. Бюджетний ліміт обов'язковий, якщо хоч одна роль хмарна (`NO_BUDGET_LIMIT`). Без ролі: `Налаштуйте Архіваріуса: розмітку й пошук суперечностей робить його модель` або `NO_AUDITOR`. `experimental` — мова твору не `en`; `prompt_json` — котрась роль без `json_schema`; `limits_hint` — коли вікно чи символи ролі менші за межу етапу, рядок `{role, need, have}`. `scenes` — сцени з завершеною прозою, крім спогадів і книги світу; сцена без чинної пам'яті лишається в `scenes` і стає `partial` без викликів (названа сцена-спогад — `skipped`). Порожній обсяг: `Немає сцен із завершеною прозою для перевірки фактів`.

- [ ] **Step 1: Тести:** `test_bound_is_exact` (N = 0, 1, 100, 101 нерозмічених; 3 сцени: `4⌈N/100⌉+2+2+42`, а за N = 0 розмітка дає 0); `test_bound_price_sums_stages_and_role_limits_win`; `test_typical_price_uses_measured_medians`; `test_two_local_models_have_no_usd`; `test_one_missing_tariff_has_reason`; `test_budget_limit_required_if_any_role_is_cloud`; `test_consent_and_refusal_checked_for_both_roles`; `test_small_role_window_names_the_limit` (Review Focus 2); `test_fingerprint_changes_with[prose|memory|layer|removed|model|effort|limit|tariff|budget|again]` і `test_fingerprint_ignores_threshold_and_dismissals`; `test_warning_counts`; `test_preview_builds_no_request_and_writes_nothing`; `test_other_runs_payload_has_no_new_keys` (Ф7).
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/generation/test_fact_check_plan.py tests/generation/test_readiness.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(fact-check): перегляд перевірки й ціни`.

### Task 6: Запуск і API

**Files:**
- Create: `src/storygen/generation/fact_check_run.py`, `src/storygen/web/routes_fact_check.py`
- Modify: `worker.py` (enqueue, 409, давній відбиток, cancel, resume, `_execute`), `readiness.py` (`pending_preview`), `web/app.py`, `web/bridge_marker.py`, `web/static/run-progress.js`, `i18n.json`, `SPEC.MD`, traceability (`S06`–`S08`)
- Test: `tests/generation/test_fact_check_run.py`, `tests/web/test_fact_check_routes.py`

**Interfaces — Produces:** `execute(coordinator, run_id)`, `publish(run, partial, exhausted=False)`; маршрути:
- `POST /api/stories/{id}/fact-check/preview` `{scene_id?, again?}`;
- `GET /api/stories/{id}/fact-check` → `story_state`; `GET /api/scenes/{id}/fact-check` → `scene_state`;
- `PUT /api/stories/{id}/fact-findings/{key}` `{dismissed}`;
- `PUT /api/stories/{id}/fact-threshold` `{value, expected_revision}`.

Останні два з заголовком моста — 403 `Знахідки відхиляє й поріг довіри змінює лише автор в Obscura`. Другий активний `fact_check` — 409 `Перевірка фактів уже виконується`; з `memory_facts` і `rebuild_memory` не конфліктує (вхід читається перед кожною сценою).

Контрольна точка: `{phase, tag_pending: [[key]], retried, canon_failed, pending: [scene_id], scene: {scene_id, arbiter_left} | null, calls, tag_calls, tag_bound, calls_bound, cost_nanos, per_call_usd{stage}, checked, found, skipped}`; `phase`: `tagging → canon → arbiter → judge`, далі `done {summary}`. Фази `arbiter` і `judge` чергуються посценно: сцену зберігають після судді. `summary`: `{scenes, findings, partial_scenes, skipped, partial, calls, cost_usd}`.

Правила:
- Виклик зараховано до надсилання; ненадісланий повертається. Перед викликом — мапа відповідей (рішення 11): збіг відбитка не зараховує виклику.
- Розмітка: пакет не вміщається або двічі відхилено → навпіл; один запис → не розмічено. Вичерпано `tag_bound` → решта не розмічена, запуск іде далі. Запис, що зник із книжки, з пакета випадає.
- Зведення викликається лише коли `names_sha`, модель чи промпт інші; двічі відхилено або не вміщається → попереднє зведення, без нього — кожне ім'я окремо, і всі сцени отримують `names_not_merged`.
- Запит арбітра понад межу: список фактів книжки ділиться навпіл до 1; далі `partial` (`arbiter_too_large` з текстом ліміту). Понад 10 запитів — `too_many_facts`. Двічі відхилений запит — `arbiter_failed`.
- Повторне використання: той самий відбиток входу, `complete` і не `again` → арбітра немає; суддя — лише для показуваних `< t` без чинного рішення.
- Проза, пам'ять чи доповнення змінились під час сцени (`records_sha` інший перед записом) → нічого не пишеться, сцена в `skipped`: `матеріал сцени змінився під час перевірки; відповіді збережено у спробах`.
- Вичерпано `calls_bound` → `completed` з частковим підсумком; незавершена сцена не пишеться.
- Сума покриття `complete` — лише без причин `partial`; збій судді `complete` не знімає, `judge_too_large` знімає.

- [ ] **Step 1: Тести запуску** (фальшивий шлюз за зразком `Reader`):
  - `test_full_run_tags_merges_finds_judges_and_saves`; `test_no_candidates_is_complete_without_calls`;
  - `test_judge_gets_only_below_threshold_and_never_sees_confidence`;
  - `test_tag_batch_retried_then_halved`, `test_tag_bound_leaves_records_untagged_and_scene_partial`;
  - `test_canon_failure_uses_previous_then_names_alone`, `test_canon_not_called_when_names_same`;
  - `test_arbiter_split_by_role_limit_and_single_fact_too_large`, `test_more_than_ten_requests_is_partial`, `test_bad_answer_retried_once_then_partial`;
  - `test_undecided_after_retry_stays_pending_and_complete`, `test_judge_too_large_is_partial`;
  - `test_second_run_reuses_complete_scene_and_again_does_not`, `test_new_name_elsewhere_does_not_reset_a_scene`, `test_lower_threshold_then_run_only_judges`;
  - `test_calls_never_exceed_bound[all bad]`; `test_restart_mid_scene_buys_nothing_twice` (Review Focus 5: аварія після кожного етапу, число викликів шлюзу те саме);
  - `test_dismiss_during_call_survives`; `test_material_changed_during_scene_saves_nothing`;
  - `test_provider_failure_budget_policy_are_failed_and_resumable`; `test_pause_cancel_resume_done`; `test_old_fingerprint_409_and_changed_plan_fails`; `test_second_run_409`; `test_all_writing_modes`;
  - `test_run_writes_only_fact_rows` (Ф2: голови, ревізії, журнали, доповнення, `link_verdict:` ті самі); `test_requests_and_staleness_same_with_findings` (Ф1).
- [ ] **Step 2: Тести маршрутів:** форма відповідей; невідомий ключ 404; поріг CAS і межі 422; міст отримує 403 на обидва PUT і 403 на запуск (режиму ще немає в `BRIDGE_RUN_MODES`); `GET /api/stories/{id}` не містить `fact_` рядків; повідомлення мають uk/en.
- [ ] **Step 3:** FAIL → **Step 4:** реалізувати → **Step 5:** `python -m pytest tests/factcheck tests/generation/test_fact_check_*.py tests/web/test_fact_check_routes.py tests/generation/test_facts_run.py tests/generation/test_entities_run.py -q` → passed.
- [ ] **Step 6: Коміт** `feat(fact-check): запуск перевірки фактів і API`. Документація користувача: дії ще немає в інтерфейсі, тож оновлює PR 3 (причина в коміті).
- [ ] **Step 7:** `python scripts/verify.py` у фоні → `failed 0, errors 0`; cross-review; PR `Перевірка фактів: ядро перевірки (PR 2)`; наскрізне рев'ю записати в журнал для PR 3.

**Далі — лише після злиття PR 2:** звірка (див. «Межі»).

---

# PR 3 — інтерфейс, міст, документація

**Звірка з ядром (03.12.2026, злито PR 404; наскрізне рев'ю PR 2 і висновки — у журналі).** Блоки Interfaces нижче діють із такими уточненнями:
- Попередження мало лише число сцен без доповнення. До `{scenes_without_facts, stale_facts, series_start}` додається `scenes` — скільки сцен узято до уваги, щоб показати «N із M» (§3.9 спеки уточнено).
- Перегляд `fact_check`: `models` за етапами `tags | canon | arbiter | judge`, `measured` за ролями `memory` (без зусилля) і `auditor`; перегляд `memory_facts`: `model` і `measured` напряму. Тому для `fact_check` текст про вимір називає обидві моделі: `Міряли на {p0} і англійській прозі; інша модель може дати інше.`
- Перегляд віддає `limits_hint` і `untagged`, план текстів для них не мав: `Ліміт ролі «{p0}» ({p1}) може бути замалим: потрібно до {p2}, у налаштуваннях {p3}.`, `Спершу буде розмічено записів: {p0}.`, а для застарілих доповнень — `Доповнення старіші за прозу в сценах: {p0}.`
- Причини `arbiter_too_large: …` і `judge_too_large: …` мають хвіст із текстом ліміту: панель перекладає початок за кодом, хвіст — як діагностику.
- `summary.partial` — лише зупинений запуск; неповні сцени — `partial_scenes`. Чат отримує `summary` без змін і пояснення обох полів.
- Діалог має вибір «уся книга / відкрита сцена» для обох режимів; `again` відкриває панель «Факти».
- Кінець запуску показує рядок запусків; панель «Факти» після нього перечитує дані, якщо вона відкрита.

### Task 7: Діалог «Доповнити пам'ять» і «Перевірити факти»

**Files:**
- Create: `src/storygen/web/static/fact-run.js` (один діалог, два режими)
- Modify: `templates/story.html` (пункти меню твору й діалог), `workspace-commands.js`, `i18n.json`, `SPEC.MD`, traceability (`MEMORY-FACTS-S09`, `FACT-CHECK-S09`)
- Test: `tests/web/test_fact_run_ui.py` (node)

**Interfaces — Produces:** `installFactRun({api, json, notice, document, state})`, `openFactRun(mode, sceneId | null, again = false)`.

Поведінка — за `character-extract.js`: перегляд читається при відкритті; «Запустити» активна лише за `ready` і без активного запуску; 409 зміненого плану перечитує перегляд і просить перевірити; нічого не стартує само. `memory_facts` уже готовий; режим `fact_check` вмикається після звірки.

Тексти (uk / en):
- `Доповнити пам’ять` / `Extend the memory`; `Перевірити факти` / `Check the facts`; `Перевірити знову` / `Check again`.
- `Викликів не більше {p0}, верхня межа ціни ${p1}, орієнтовно ${p2}.` / `At most {p0} calls, upper price bound ${p1}, roughly ${p2}.`
- `Міряли на {p0} (зусилля {p1}) і англійській прозі; інша модель може дати інше.` / `Measured with {p0} (effort {p1}) on English prose; another model may differ.`
- `Експериментально: для мови цього твору не міряли.` / `Experimental: not measured for the language of this story.`
- `Роль без режиму JSON-схеми: такий шлях не міряли.` / `A role without the JSON schema mode: this path is not measured.`
- `Результат може бути неповним: {p0} із {p1} сцен без доповнення пам’яті.` / `The result may be incomplete: {p0} of {p1} scenes have no memory supplement.`
- `З попередніх книг серії видно лише звичайну пам’ять.` / `From the earlier books of the series only the ordinary memory is seen.`
- `Після запуску старіша Obscura не відкриє цієї теки даних; повернення — лише з резервної копії.` / `After the run an older Obscura cannot open this data folder; the only way back is a backup.`

- [ ] **Step 1: Тести:** перегляд і тексти для обох режимів та обох мов; без ціни — причина; `ready=false` — причина й неактивна кнопка; активний запуск; 409 → новий перегляд без старту; тіло запуску (`mode`, відбиток, `scene_id`, `again`); помилка перегляду видна; фокус повертається на пункт меню після закриття.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/web/test_fact_run_ui.py tests/web/test_localization.py -q` → passed. Перевірити в браузері з фальшивим сервером, 375 px і темна тема.
- [ ] **Step 5: Коміт** `feat(ui): запуск доповнення пам'яті й перевірки фактів`.

### Task 8: MCP

**Files:**
- Modify: `mcp/bridge.py`, `web/bridge_marker.py` (`BRIDGE_RUN_MODES` += обидва; без відбитка — 409 `Доповнення пам’яті з чату запускають із відбитком плану, який бачив автор: спершу покажіть перегляд` і той самий для перевірки фактів; обидва до перевірки режиму твору), інструкція сервера моста, скіли, що перелічують дії `start_run`, `i18n.json`, `SPEC.MD` (MCP-BRIDGE), traceability
- Test: `tests/mcp/test_bridge_fact_check.py`

**Interfaces — Produces:** `RUN_ACTIONS` += `memory_facts`, `fact_check` (обидві приймають необов'язковий `scene_id`); `get_run` — блоки `memory_facts`/`fact_check` `{phase, calls_made, summary}`; `get_fact_findings(story_id, scene_id=None)` — `scene_state` або `story_state`, лише читання.

- [ ] **Step 1: Тести:** перегляд без `confirm` нічого не ставить у чергу; `confirm` без відбитка чи зі старим — `ToolError`; усі три режими твору; чужий сценарій: міст без відбитка напряму — 409; 403 на `fact-threshold` і `fact-findings`; `update_story`/`update_settings` не приймають `fact_threshold` (`extra='forbid'`); `get_fact_findings` віддає цитати, оцінку, причину судді, стан, попередження й рядок `Порожній список не доводить, що суперечностей немає`; перелік інструментів.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** `python -m pytest tests/mcp tests/web/test_bridge_run_routes.py tests/test_skill_bundles.py tests/test_claude_plugin.py -q` → passed.
- [ ] **Step 5: Коміт** `feat(mcp): доповнення пам'яті й перевірка фактів із чату`.

### Task 9: Панель «Факти», огляд, поріг

**Files:**
- Create: `src/storygen/web/static/facts-panel.js`, `src/storygen/web/static/fact-threshold.js`
- Modify: `templates/story.html`, `templates/settings.html`, `workspace-tabs.js`, `app.css`, `i18n.json`, `SPEC.MD`, traceability (`FACT-CHECK-S10`, `S11`)
- Test: `tests/web/test_facts_panel_ui.py`, `tests/web/test_fact_threshold_ui.py`

**Interfaces — Consumes:** маршрути Task 6, `openFactRun`.

Панель: стан, попередження, знахідки (обидва факти, обидві цитати, посилання на сцену джерела, оцінка, пояснення, причина судді), «Показати в тексті» (виділяє свою цитату в прозі), «Відхилити»; згорнутий розділ «Відхилені» з «Повернути». Огляд книжки — список сцен із числом знахідок і станом. Панель читає дані при відкритті, не в оновленні робочого простору. Уся авторська мова вставляється через `textContent`.

Тексти (uk / en):
- `Суперечностей не знайдено` / `No contradictions found` — лише `complete` без показуваних; під ним завжди `Порожній список не доводить, що суперечностей немає: на вимірі знайдено близько половини помилок.` / `An empty list does not prove there are none: about half of the errors were found in the measurement.`
- `Перевірено частково: {p0}` / `Partly checked: {p0}`; `Сцену змінено після перевірки` / `The scene changed after the check`; `Не перевірено` / `Not checked`.
- `ще не розібрано` / `not reviewed yet`; `запис автора` / `author record`; `попередня книга серії` / `earlier book of the series`; `цитати вже немає в тексті` / `the quote is no longer in the text`.
- Причини: `no_memory` — `немає чинної пам’яті` / `no valid memory`; `quote_lost` — `цитати записів зникли з прози` / `record quotes are gone from the prose`; `untagged` — `частину записів не розмічено` / `some records are not labelled`; `names_not_merged` — `імена не зведено` / `names are not merged`; `arbiter_failed` — `модель не дала відповіді` / `the model gave no answer`; `arbiter_too_large`, `judge_too_large` — `запит завеликий` / `the request is too large`; `too_many_facts` — `забагато фактів для однієї сцени` / `too many facts for one scene`.
- Поріг: `Поріг довіри: {p0}` / `Confidence threshold: {p0}`, `менше — менше пропусків, більше — менше тривог` / `lower — fewer misses, higher — fewer alarms`, `Зміна порога не викликає моделі.` / `Changing the threshold calls no model.`

- [ ] **Step 1: Тести:** усі стани й причини обома мовами; «Суперечностей не знайдено» не з'являється за `partial`, `stale`, `unchecked`; HTML у цитаті не виконується; відхилення й повернення оновлюють список без запуску, збій показано, фокус переходить на наступну знахідку; зміна сцени під час запиту не малює чужих даних; посилання на сцену в кошику неактивне; повзунок 1–99, CAS-конфлікт перечитує, нічого не запускає.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати → **Step 4:** обидва файли passed; браузер 375 px, темна тема, клавіатура.
- [ ] **Step 5: Коміт** `feat(ui): панель «Факти» й поріг довіри`.

### Task 10: Сайт і знімки

**Files:**
- Create: `docs/site/{uk,en}/fact-check.md`, знімки `docs/images/site/{uk,en}/fact-check-desktop.png`
- Modify: `docs/site/site.json`, `docs/site/{uk,en}/{memory,revision,mcp,models,privacy,troubleshooting}.md`, `scripts/capture_screenshots.py` (нейтральний приклад «Маяк на пристані», знахідки засіяні рядками, без моделі)

Сторінка каже: що перевіряється й ні; що доповнення робить і хто його читає; ціни й межі; t; що таке «частково»; серія; експериментальність; незворотність; чого не може чат. `privacy` — що йде провайдеру (текст сцени, абзаци джерела, записи пам'яті).

- [ ] **Step 1:** Тексти uk, потім en → **Step 2:** `python scripts/capture_screenshots.py` → переглянути знімки → **Step 3:** `python scripts/check_site.py --rehash <slug>` для кожної пари; `python scripts/check_docs.py` і `python -m pytest tests/test_docs_site.py tests/test_capture_screenshots.py -q` → passed.
- [ ] **Step 4: Коміт** `docs(site): перевірка фактів і доповнення пам'яті`.

### Task 11: Залишки рев'ю ядра й PR

**Files:**
- Modify: `memory-table.js` (фокус, фільтр сцен, назва категорії), `storage/run_store.py` (`requeue_run`), `i18n.json`, `SPEC.MD` (відомі обмеження MEMORY-FACTS), traceability, журнал
- Test: `tests/web/test_memory_table_ui.py` і `tests/web/js/memory-table.mjs`, `tests/generation/test_facts_run.py`, `tests/generation/test_fact_check_run.py`

- [ ] **Step 1: Тести:** після «Прибрати»/«Повернути» фокус на кнопці того самого `claim_id`; сцена лише з доповненням є у фільтрі; категорія «Факт» англійською; продовження запуску `memory_facts` і `fact_check` однієї сцени з кошика завершується підсумком `SCENE_GONE` без виклику, а продовження інших режимів із кошика, як і досі, відхиляється.
- [ ] **Step 2:** FAIL → **Step 3:** реалізувати (виняток у `requeue_run` лише для цих двох режимів) → **Step 4:** passed.
- [ ] **Step 5: Коміт** `fix(memory-facts): залишки рев'ю ядра`.
- [ ] **Step 6:** `python scripts/verify.py` у фоні → `failed 0, errors 0`; cross-review; наскрізне рев'ю; PR `Перевірка фактів: інтерфейс, міст, документація (PR 3)`; журнал (стан, рішення, вимір української — окрема задача й бюджет). Зливає власник; потім основна тека.
