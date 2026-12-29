# Чернетка з вичиткою — план ядра (сервер і вікно)

> **Для виконавця:** REQUIRED SUB-SKILL: superpowers:executing-plans. Кроки позначено `- [ ]`.

**Мета:** одна дія меню проводить сцену через чернетку, Стиліста, Літературного редактора й переписування.

**Архітектура:** ланцюжок звичайних запусків. Після кожного запуску `RunCoordinator._loop` викликає `draft_chain.advance`, той приймає правки й ставить наступний запуск. Стан виводиться із запусків та їхніх подій, окремої таблиці немає.

**Стек:** Python, FastAPI, SQLite, pydantic; JS-модулі без збирача; pytest, node.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-29-draft-chain-design.md`

**Виконання:** у цій сесії. Задачі щільно спираються на інтерфейси одна одної. Один PR разом із планом периферії (Playwright, розділ специфікації, довідка), який пишеться після наскрізного рев'ю ядра.

## Спільні обмеження

- Кроки: `draft`, `edit`, `literary`, `rewrite`. `request_id` наступника — `chain:after:{run_id}`.
- Події: `draft_chain_stopped {step, reason, final}`, `draft_chain_done {version_id, notes, unplaced}`.
- Нові поля моделей не записуються, поки порожні. `chain_executors` в API не потрапляє.
- Тексти відмов: «Модель, ліміт або ціну змінено після вашої згоди», «Текст сцени змінено; ланцюжок зупинено». Кожен текст має англійську пару.
- Після старту програми нічого не продовжується само.

## Рішення, яких спека не називає

- `advance` цілком працює під `coordinator.condition` і до очищення `active_id`: «Стоп» потрапляє або до, або після переходу.
- Змінена голова тексту — остаточний стоп (повтор дав би той самий стоп); коментарі до сирої чернетки, роль, тариф і відмова `enqueue` — неостаточний.
- `needs_review` чернетки (злиття пам'яті) — неостаточний стоп; «Продовжити» відновлює цей самий запуск.
- Непередбачений виняток у `advance` — неостаточний стоп і запис у журнал; потік черги живе далі.
- Потік подій SSE запуску ланцюжка не закривається, поки `active_id` — цей запуск, тож сторінка бачить уже поставленого наступника.
- Для Белетриста в `chain_executors` стоїть модель, яка справді пише сцену (варіант для сцен 0–1).

## На що дивитися в рев'ю

- Процес зник між копією прози в чернетку й `draft_chain_done`: «Продовжити» не робить другої копії (задача 2).
- Стиліст нічого не змінив і зауваг немає: чернетка вже дорівнює прозі, нової версії не створюється (задача 2).
- «Стоп» натиснуто на сторінці, яка ще показує попередній запуск: зупиняється поточний (задача 3).
- Повторне натискання «Почати» з тим самим `request_id`: один ланцюжок (задача 3).
- Звичайний запуск із `request_id` `chain:…` не може зайняти місце наступника (задача 1).

---

### Задача 1: дані й автоматичне прийняття

**Файли:** `run_models.py`, `generation/worker.py` (`enqueue`, `cancel_request`), `storage/copyedit_store.py`, `storage/repository.py`, `storage/rewrite_store.py`, `generation/copyedit_review.py`, `generation/rewrite_review.py`; тест `tests/generation/test_draft_chain.py`.

**Дає:**
- `DraftChain(id: str, step: Literal['draft','edit','literary','rewrite'])`; `RunRequest.draft_chain`; `Run.chain_executors: dict | None`.
- `RunCoordinator.enqueue(..., chain_executors=None)`: `draft_chain` і префікс `chain:` без `chain_executors` — `ValueError(CHAIN_INTERNAL)`.
- `select_copyedits(..., mode='manual')`; `apply_selection(..., auto=False)`.

- [ ] Тести: старий запит і запуск серіалізуються без нових полів; крок, що не відповідає режиму, відхиляється (чотири дозволені пари); `enqueue` і `cancel_request` відхиляють `draft_chain` та `chain:x`; рішення мають `mode='auto'` лише за прапорцем, ручне переписування поля не має.
- [ ] Код; тести зелені; коміт.

### Задача 2: перехід між кроками

**Файли:** створити `generation/draft_chain.py`, `generation/draft_chain_plan.py`; `generation/worker.py::_loop`; той самий тест.

**Дає:**
- `draft_chain_plan.executors_now(repo, story_id, scene_id) -> dict`: `{role: {'executor': […], 'rates': {…}|None, 'edit_pass_limit'?: int}}`; `agreed(approved, now, role) -> bool` — той самий виконавець і жодної вищої ставки.
- `draft_chain.chain_runs(repo, run) -> list[Run]` (за порядком створення); `advance(coordinator, run_id) -> None`.

- [ ] Тести за таблицею переходів спеки, рядок за рядком, на підставному шлюзі проби; ще: сцена з прозою; чужа голова між кроками; коментар до сирої чернетки; зміна моделі; вища й нижча ставка; відмова бюджету на третьому кроці; повторний `advance`; зникнення між прийняттям і чергою; обидва випадки копії з «На що дивитися»; `check_integrity(...).ok` наприкінці.
- [ ] Код; тести зелені; коміт.

### Задача 3: перегляд, старт, стоп, продовження

**Файли:** `generation/draft_chain_plan.py`, `generation/draft_chain.py`, `generation/worker.py` (`cancel`, `resume`), створити `web/routes_draft_chain.py`; `web/app.py`, `web/routes_runs.py`; тести `tests/generation/test_draft_chain_control.py`, `tests/web/test_draft_chain_api.py`.

**Дає:**
- `chain_plan(coordinator, scene_id) -> dict`, `continue_plan(coordinator, run_id) -> dict` (ще `retries_step`), `start(coordinator, scene_id, request_id, plan_fingerprint) -> Run`, `continue_chain(coordinator, run_id, plan_fingerprint) -> Run`.
- `chain_state(coordinator, run) -> dict | None`: `{step, total, next_run_id, stopped, can_continue, done}`; у `GET /api/runs/{id}` — ключ `chain`.
- Чотири маршрути спеки; запит моста — 403.

- [ ] Тести: кожна причина відмови перегляду; виклики й межа для відомих тарифів точним числом; 409 на інший відбиток; повтор `request_id`; другий ланцюжок у творі; «Стоп» під час кроку, після завершення кроку, з ID попереднього запуску; `resume` ланцюжка відмовляє; після `recover_interrupted` черга порожня, а «Продовжити» повторює перерваний крок; скасований і замінений новим ланцюжок не продовжується; пропущений `literary` отримує одну нову спробу; `chain_executors` немає в жодній відповіді.
- [ ] Код; тести зелені; коміт.

### Задача 4: вікно й рядок запуску

**Файли:** створити `web/static/draft-chain.js`; `draft-variant.js`, місце дій запуску, `run-connection.js`, `i18n.json`, `index.html`, перегляд рішень; тест `tests/web/js/draft_chain.mjs` і його pytest-обгортка.

- [ ] Тести: дія не змінює `draftVariant`; вікно показує чотири кроки, межу, попередження й причину відмови; «Почати» шле показаний відбиток; `next_run_id` переводить стеження; `can_continue` лишає єдину кнопку «Продовжити вичитку»; кінець відкриває «Чернетку», крім іншої сцени чи незбереженого тексту; «Прийнято автоматично».
- [ ] Код; тести зелені; коміт.
- [ ] Наскрізне рев'ю ядра; потім план периферії.
