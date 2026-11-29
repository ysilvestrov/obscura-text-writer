# Точкова проба сталих побіжних фактів — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Виміряти, чи змушує зміна промпту пам'яті v5 модель записувати сталі побіжні факти текстом запису, на 8 сценах латок і 5–6 контрольних сценах, у межах $1.00.

**Architecture:** Один скрипт у додатку специфікації відтворює запити пам'яті зі збірок K2 бекапу стенда (без мережі), підміняє лише текст інструкцій вбудованого промпту v5, робить платні виклики Haiku через стендовий `Transport` з межею бюджету й рахує мірку за правилами ключових слів від codex. Продукт і `scripts/continuity_bench` не змінюються.

**Tech Stack:** Python 3.12 (`.venv` проєкту), `scripts/continuity_bench`, codex CLI (read-only), Anthropic через стендовий транспорт.

**Spec:** `docs/superpowers/specs/2026-11/2026-11-29-memory-incidental-facts-probe-design.md`

## Global Constraints

- Бекап `C:\backup\tmp-2026-11-29\continuity-bench` — лише читання. `C:\tmp` не читати й не писати. Теку `heldout` і тексти поза `anne1`/`anne2` не відкривати.
- Робоча копія (кеш, `spend.json`, `billing`) — у теці, яку скрипт отримує параметром `--work` (тимчасова тека сесії); скрипт сам копіює туди `cache/`, `spend.json`, `billing/` з бекапу, якщо їх ще немає.
- Збірки: латки — `anne-K2-7919b7c1a6f0e371`; контроль — `anne-K2-89027e0d2c0b9fff`.
- Модель `claude-haiku-5-5`, режим `json_schema` (`mirror.memory_role`), 3 повтори на сцену й варіант (сіль `rep0`, `rep1`, `rep2`), без додаткових повторів після відмови.
- Межа $1.00 від початку проби: перед кожним викликом `spent_since_start + estimate > 1.00` → зупинка з `BUDGET STOP`. Перед кожним платним раундом — друк кошторису й зупинка без `--paid`.
- Варіанти: V0 — без змін; V1 — правило сталого побіжного факту; V2 — до 5 `facts`, загалом 12; V3 — V1 + V2. Схема й запит користувача однакові для всіх.
- Ліміт V2 у пробі: обгортка `storygen.memory.wire_v5.check_v5` відкидає `Violation('facts.add','add_limit')`, якщо додавань `facts` ≤ 5.
- Поріг (власника): мірка — факт у тексті нового запису ≥ 2/3 повторів для ≥ 4/5 латок; контроль — ≥ 2/3 очікуваних фактів (середнє по повторах), вигаданих 0; регрес — варіант не рекомендується, якщо губить факт, який V0 тримав у ≥ 2/3.
- Відповідь codex комітиться без правок до першого платного виклику.
- `results.jsonl` — без сирого тексту відповіді моделі: лише тексти нових записів, категорії, лічильники, токени, usd, коди відмов.
- Мова звіту й коментарів — українська.

## Review Focus

1. Варіант промпту випадково змінює не лише інструкції (зламаний маркер заміни) — самоперевірка `--check` має падати, якщо системний текст V0 ≠ побудованому або якщо рядок для заміни не знайдено.
2. Повтор потрапляє в кеш попереднього повтору (однакова сіль) і виглядає як стабільність — сіль включає варіант, сцену й номер повтору.
3. Факт уже був у попередній пам'яті й рахується як пропуск — окрема ознака `known`.
4. Відхилена відповідь зникає з мірки — рахується як повтор без факту, з кодом відмови.
5. Скрипт продовжує після `BUDGET STOP` або друкує вартість не з леджера — витрати беруться з приросту `spend.json` робочої копії.

---

## Файли

Тека додатка `docs/superpowers/specs/2026-11/2026-11-29-memory-incidental-facts-probe/` (далі `APP/`):
- `APP/probe.py` — усі режими: `--check`, `--pack step1|step2`, `--calibrate`, `--plan`, `--paid`, `--report`.
- `APP/variants/V1.txt`, `APP/variants/V2.txt` — фрагменти-заміни; V3 = обидва.
- `APP/codex/step1-task.md`, `APP/codex/step1-answer.json`, `APP/codex/step2-task.md`, `APP/codex/step2-answer.json`.
- `APP/calibration.json`, `APP/results.jsonl`, `APP/README.md`.

### Task 1: скрипт відтворення, варіанти й самоперевірка

**Files:** Create `APP/probe.py`, `APP/variants/V1.txt`, `APP/variants/V2.txt`.

**Interfaces:**
- Produces:
  - `capture(build: str, scene_ids: set[str]) -> dict[str, Rec]`, де `Rec` має `scene, book, item, past, sources, numbers, text`; реалізація як у `probe_sonnet.py`, але `inputs._memory` повертає журнал із pickle збірки замість виклику, а `corpus.ROOT`/`inputs.ROOT`/`run.ROOT` вказують на бекап; клієнт `Offline`, леджер, що падає на записі.
  - `request_for(rec, variant: str) -> MemoryRequest` — `mirror.memory_request(...)`, далі `system` з заміною: V1 вставляє текст `V1.txt` після рядка «Go through the four categories in turn…»; V2 замінює рядок `Up to 3 add per category and up to 12 add in total;` текстом `V2.txt`.
  - `limit_patch()` — контекстний менеджер обгортки `check_v5` (Global Constraints).
  - `score(new_events, past_events, rule) -> {'hit': bool, 'quote_only': bool, 'known': bool}`; правило — `[[слово, …], …]`, усі групи мають знайтися (без регістру) в тексті одного запису.
  - `candidates() -> list[str]` — сцени `anne1`/`anne2` контрольної збірки без 8 сцен фактів, для яких `request_for(rec,'V0')` будується без `narrowed` і без `MemoryOverflow`.

- [ ] **Step 1:** Написати `V1.txt` (англійською, як промпт; приклади нейтральні, не з Енн) і `V2.txt` (`Up to 5 add in facts, up to 3 add in each other category, and up to 12 add in total;`).
- [ ] **Step 2:** Реалізувати `--check`: для 8 сцен фактів обох збірок — `capture`; assert `request_for(rec,'V0').system == mirror.memory_request(...).system`; assert що для V1/V2/V3 рядок-якір знайдено рівно один раз і `user`, `fragments` побайтово однакові з V0; друк сцен латок і кількості `candidates()`.
- [ ] **Step 3:** Run `.venv/Scripts/python.exe APP/probe.py --check --work <scratch>` — очікується `check ok`, 8 сцен, кандидатів ≥ 20, жодного `UNCACHED CALL`/`LEDGER WRITE`.
- [ ] **Step 4:** Commit `feat(probe): відтворення запитів пам'яті й варіанти промпту`.

### Task 2: перелік від codex і калібрування

**Files:** Modify `APP/probe.py`; Create `APP/codex/*`, `APP/calibration.json`.

**Interfaces:** Consumes `capture`, `candidates`, `score` з задачі 1.

- [ ] **Step 1:** `--pack step1 --out <dir>`: порожня тека; `patches.json` (для 9 латок: `id`, сцена факту, `fact_quote`, `note`, текст сцени), `candidates/<scene>.txt` (текст контрольної збірки), `TASK.md` = `APP/codex/step1-task.md`. Завдання: правило ключових слів на латку + вибір 5–6 сцен контролю, де є сталі побіжні факти; формат JSON у завданні; без згадок варіантів промпту.
- [ ] **Step 2:** Запустити codex read-only у теці пакета (`codex exec --sandbox read-only`), зберегти відповідь у `APP/codex/step1-answer.json` без правок.
- [ ] **Step 3:** `--pack step2 --out <dir>`: тексти обраних сцен + текст записів попередньої пам'яті з контрольної збірки; завдання — 3–5 фактів на сцену, яких немає в попередній пам'яті, з цитатою й правилом. Відповідь → `APP/codex/step2-answer.json` без правок.
- [ ] **Step 4:** `--calibrate`: правила латок по нових записах сцен фактів у всіх `built/anne-K*.pkl` бекапу → `APP/calibration.json`; мій ручний перегляд розбіжностей — у README, правила не правляться.
- [ ] **Step 5:** Commit `docs(probe): перелік фактів від codex і калібрування` — до будь-якого платного виклику.

### Task 3: платні раунди на сценах латок

**Files:** Modify `APP/probe.py`; Create `APP/results.jsonl`.

**Interfaces:** Consumes усе попереднє.

- [ ] **Step 1:** `--plan --round N --variants V0,V1,V2,V3 --scenes patches`: друк кількості викликів і суми `Transport._estimate` за телами; без мережі.
- [ ] **Step 2:** `--paid` з тими самими аргументами: для кожної сцени, варіанта й повтору — guard бюджету, `Transport.call('memory', …, salt=f'{variant}:{scene}:rep{k}')`, `mirror.parse_answer` (у `limit_patch()` для V2/V3), рядок у `results.jsonl`.
- [ ] **Step 3:** `--report`: таблиця по латках (hit/quote_only/known по повторах), регрес, кількість нових `facts` і всіх записів, токени, usd, приріст `spend.json`.
- [ ] **Step 4:** Раунди 2–3 (за потреби): правки лише `V1.txt`/`V2.txt` за результатами латок; кожен раунд — новий `--round`, старі файли варіантів зберігаються в git-історії.
- [ ] **Step 5:** Зафіксувати обраний варіант (назва й sha256 тексту в README) і commit до контролю.

### Task 4: контроль, звіт, PR

**Files:** Modify `APP/README.md`, `APP/results.jsonl`.

- [ ] **Step 1:** `--plan`, потім `--paid --scenes control --variants V0,<обраний>`.
- [ ] **Step 2:** Ручна колонка: кожен новий запис контрольних сцен будь-якої категорії — підтримано / вигадано, з поясненням; хибні й пропущені збіги мірки.
- [ ] **Step 3:** README: витрати, таблиці латок, регресу й контролю, висновок за порогом, відповіді на питання для кроку 2 (скільки фактів і токенів додається).
- [ ] **Step 4:** `python scripts/check_docs.py`; PR на `main` з описом (документація користувача не змінюється — продукт без змін; верифікація — див. питання про `C:/tmp`).
