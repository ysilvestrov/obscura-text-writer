# План ядра: один автоматичний повтор на сцену

Спека: `docs/superpowers/specs/2026-12/2026-12-20-stage-auto-retry-design.md` (затверджено 2026-12-20). Гілка `claude/stage-auto-retry`, один PR на всю зміну; цей план — ядро (сервер), окремий план обв'язки (UI, переклади, MCP, довідка) пишеться після рев'ю ядра.

Виконання: `superpowers:subagent-driven-development`; задачі 1–2 не малі (понад два файли, рішення в коді) — диспетчеризуються; задача 3 — inline.

Гейт: `detent.json` → `gate`. Нуль падінь у повному наборі (`CLAUDE.md`).

## Задача 1. Повтор у головному циклі (`worker.py`, `run_models.py`)

Спека §2. Файли: `src/storygen/run_models.py` (поле `Run.auto_retried`), `src/storygen/generation/worker.py` (`_execute`, конструктор координатора), нові тести `tests/generation/test_stage_auto_retry.py`.

- `Run.auto_retried: list[str] = Field(default_factory=list)`.
- Координатор: параметр `retry_wait_s: float = 15.0` у `__init__` (тести передають 0).
- `NO_RETRY = frozenset({'budget','model_policy','configuration','quota','authentication','permission'})` у `worker.py`; функція `_retryable(attempt) -> bool`: `state=='failed'`, категорія `attempt.context.get('generation_failure',{}).get('category')` не в `NO_RETRY` і не `refusal_*`, `attempt.finish_reason!='content_filter'`.
- У гілці `attempt.state!='completed'` головного циклу (не гілка `classify`/`publication_suggest`/`rewrite`/`timeline_summary`, не `editor_loop`, не `evaluate`, не `place_setting`): якщо `_retryable(attempt)` і `key=scene_id or 'prepare'` не в `current.auto_retried` і стан не `pause_requested`/`cancellation_requested` і `cancel_event` не встановлено →
  1. подія `auto_retry_wait` `{scene_id, stage, attempt_id, wait_s}`; запуск лишається `running`, `run.error` не пишеться;
  2. очікування відрізками по 0,5 с до `retry_wait_s`, поза замком, з виходом при `cancel_event` чи стані запуску `pause_requested`/`cancellation_requested`;
  3. якщо перервано — `continue` (верх циклу обробить паузу/скасування; оскільки `cursor` на невдалій спробі, продовження піде через «Повторити перерваний етап»);
  4. інакше під замком: `current.auto_retried.append(key)`, `_save`, подія `auto_retry` `{scene_id, stage}`, `continue`.
- Друга невдача тієї ж цілі (ключ уже в `auto_retried`): `run.error=retry_failed_text(attempt.error)`:
  - закінчується на «Автоматичного повтору немає.» → замінити на «Повтор після паузи теж не вдався.»;
  - містить «; автоматичного повтору немає» → замінити на «; повтор після паузи теж не вдався»;
  - інакше дописати « Повтор після паузи теж не вдався.».
  Невдача без права на повтор (`NO_RETRY`, ціль не витрачала повтор) — `run.error=attempt.error` як зараз.
- Тести (спека §7, без розгалужень у тестах, точні значення): невалідна відповідь → повтор → `completed`, `auto_retried==[scene]`, дві спроби, події `auto_retry_wait` і `auto_retry` по одній; дві невдачі → `failed`, точний текст `run.error`; друга сцена має свій повтор; той самий ключ на іншому етапі — без повтору; категорія `budget`, `model_policy`, `configuration`, `refusal_content`, `finish_reason='content_filter'` → без повтору (параметризовано); `cancelled`/`needs_review`/`alternative` → без повтору; `prepare` → ключ `'prepare'`; скасування під час очікування (через `retry_wait_s>0` і `cancel()` з іншого потоку чи підміна очікування) → `cancelled`, одна спроба, `auto_retried==[]`; пауза під час очікування → `paused`, `auto_retried==[]`, після `resume(repeat_interrupted=True)` і ще однієї невдачі — автоматичний повтор; друга спроба відмовляє бюджетом → `failed`, `run.error` = `retry_failed_text(<текст відмови бюджету>)` (ціль уже витратила повтор, тож правило другої невдачі діє для будь-якої категорії). Фейкові шлюзи — за зразком наявних тестів `tests/generation/test_readiness.py` / `test_memory_build.py` (`gateway_factory`).
- Наявні тести, що очікують зупинку запуску після першої невдачі головного циклу, оновлюються: або дві невдачі поспіль у фейку, або категорія з `NO_RETRY` — що відповідає змістові тесту; не послаблювати твердження.

## Задача 2. Межа викликів (`readiness.py`, `memory_build.py`)

Спека §3. Файли: `src/storygen/generation/readiness.py` (`preview`, `pending_preview`), `src/storygen/generation/memory_build.py` (`memory_cost`), тести `tests/generation/test_readiness.py`, `tests/generation/test_memory_build.py` та інші, що фіксують `calls`.

- `preview` для `stage`, `scene`, `remaining`, `rebuild_memory`, `prepare`: `result['auto_retries']` = кількість цілей з ≥1 модельним етапом головного циклу (`prepare` → 1); `result['calls']+=auto_retries`. Інші режими — `auto_retries=0`.
- `pending_preview`: після обнулення `calls` обнулити `auto_retries` і порахувати цілі задач, що лишилися (ключ `scene_id or 'prepare'`), без ключів з `run.auto_retried`; додати до `calls`.
- `memory_cost`: два виклики на ціль (етап і можливий повтор); `plan_fingerprint` змінюється разом.
- Тести: точні `calls`/`auto_retries` для `stage` (1 ціль), `remaining` (3), `rebuild_memory` (3 → `memory_cost` на 6 викликів), `pending_preview` після витраченого повтору. Оновити наявні тести з `calls` у цих режимах на нові точні значення.

## Задача 3. `CarryRefused` і `reason_code` (inline)

Спека §5 (серверна частина). Файли: `src/storygen/memory/carry.py`, `src/storygen/generation/readiness.py`, тест `tests/memory/test_memory_carry.py`.

- `class CarryRefused(ValueError)` з `code: str` (`'carry_pending'` | `'carry_blocked'`) у `memory/carry.py`; `readiness.py:160` піднімає її замість `ValueError`; обробник (`:286`) додає `reason_code=exc.code` поруч із `reason`.
- Тест: точні `reason_code` для обох випадків у `preview` і `pending_preview`.

## Задача 4. Спека й речення про відсутність повтору

- `grep -rn "втоматичного повтору" SPEC.MD docs/spec-sections`: кожне речення про виклик головного циклу (`MODEL-002`, `MEMORY-004`, `PIPE-006`, `BROKEN-TEXT`, `PLANNER-JSON` та ін.) — уточнити: окремий виклик не повторюється всередині себе; запуск головного циклу має один автоматичний повтор на ціль (посилання на новий розділ).
- Новий розділ спеки (`docs/spec-sections/RUN-AUTO-RETRY.md`, у `SPEC.MD` — за правилами `scripts/check_docs.py`): умови, `NO_RETRY`, ключ цілі, пауза, межа викликів, текст другої невдачі, заявки → докази зі спеки змін; сценарії з ID для `req(...)` у тестах задач 1–3.
- VALID-MEMORY «Відомі обмеження»: речення про кнопку на картці (`carry_pending`, ≤ 2 хв).
- `PYTHONIOENCODING=utf-8 python scripts/check_docs.py` зелений.

## Після ядра

Наскрізне рев'ю ядра (уся гілка проти `origin/main`), потім план обв'язки: `run-readiness.js` (текст згоди з `auto_retries`), `runs.js` (опитування `carry_pending`, рядок `auto_retry_wait`), `localization.py`/`i18n.js`/`i18n.json` (новий суфікс), MCP `get_run` (`auto_retry_pending`), `docs/site/uk/troubleshooting.md`, en-довідка.
