# Підтвердження прози в діалозі пам'яті: план

> **Для виконавця:** REQUIRED SUB-SKILL: superpowers:executing-plans. Завдання виконує одна сесія по черзі, бо кожне спирається на інтерфейси попереднього.

**Мета:** згода на побудову нової пам'яті або на попередню пам'ять одразу підтверджує прозу відкритої сцени.

**Підхід:** сервер віддає `prose_approval` у готовності `stage/memory` і приймає його поруч із запитом; висновок пишеться в транзакції, що вставляє запуск або рішення про пам'ять. Сторінка звіряє показану прозу й питає згоди.

**Технології:** Python, FastAPI, pydantic, SQLite; JS без фреймворку, Playwright.

**Спека:** `docs/superpowers/specs/2026-12/2026-12-23-memory-confirms-prose-design.md`

## Загальні обмеження

- `RunRequest` і запуск нового поля не мають. Запити без `prose_approval` працюють, як зараз.
- 409 на розбіжність: «Зв’язок сцени змінився; оновіть сторінку». Міст MCP — 403.
- Тексти діалогу дослівно зі спеки §2 і §5, uk і en.
- Нові тести мають `req('VALID-LINKS')` і місце в матриці: `VALID-LINKS-S16` (побудова), `VALID-LINKS-S17` (попередня пам'ять).

## Review Focus

1. Повтор `request_id` після втраченої відповіді: один запуск, один висновок (завдання 1).
2. Прозу змінено в іншій вкладці, а перегляд твору вже оновився під старим текстом: діалогу й запуску немає (завдання 2).
3. Картку змінено між діалогом і згодою: 409, ні запуску, ні висновку (завдання 1).
4. «Створити пам'ять» попередньої сцени: діалог без речення, запит без поля (завдання 2).
5. Продовження перерваного запуску пам'яті: діалог без речення (завдання 1).

### Завдання 1: сервер

**Файли:** `storage/link_records.py`, `storage/link_decisions.py`, `storage/run_store.py`, `storage/repository.py`, `storage/material_status.py`, `generation/readiness.py`, `generation/worker.py`, `web/routes_runs.py`, `web/routes_versions.py`, `web/bridge_marker.py` (усе в `src/storygen/`); тести `tests/web/test_prose_approval.py`.

**Інтерфейси (дає):**
- `link_records.ProseApproval(DependencyModel)`: `fingerprint: str` (64 hex), `invalidation_marker: int ≥ 0`.
- `link_records.invalidation_marker(view) -> int`; ним користується й `audit_context`.
- `link_decisions.prose_approval(view, scene_id) -> dict | None`: `{fingerprint, prose_version_id, invalidation_marker}` лише для `unchecked`.
- `link_decisions.approve_prose(db, view, scene_id, approval) -> bool`: True, якщо записано; `RevisionConflict` за розбіжності.
- `decide_link(..., prose_approval=None)`, `Repository.enqueue_run(candidate, prose_approval=None)`, `RunCoordinator.enqueue(..., prose_approval=None)`.
- `material_status[scene].links.prose.invalidation_marker` лише для `unchecked`.

- [ ] Тести, що падають:
  - готовність `memory` має поле лише для `unchecked`; `valid`, `discrepancy`, `missing` і операція `edit_loop` — ні; продовження запуску — ні;
  - запуск із полем: один запуск і один `LinkVerdict(source='author', link='prose')`, рядок `valid/author`;
  - повтор `request_id`: той самий запуск, один висновок; вже валідна проза з тим самим відбитком: запуск без нового висновку;
  - нова проза, розбіжність Ревізора, нова інвалідація картки: 409, запусків 0, нових висновків 0;
  - відмова готовності (роль не налаштовано): висновків 0;
  - поле для `stage/draft` і `rebuild_memory`: 422; з мостом: 403; запуск без поля висновку не пише;
  - рішення про пам'ять із полем: два висновки й рівноцінність; застарілий відбиток прози або пам'яті: 409 і жодного запису; для `brief`: 422; з мостом: 403.
- [ ] Реалізація; вибіркові тести зелені; коміт.

### Завдання 2: сторінка

**Файли:** `web/static/prose-approval.js` (новий), `runs.js`, `run-readiness.js`, `link-decision.js`, `i18n.json`; тести `tests/web/js/prose_approval.mjs`, `tests/web/test_prose_approval_ui.py`, `tests/web/browser/link-decision.spec.mjs`.

**Інтерфейси (дає):** `shownProse(state, approval) -> boolean` — `approval.prose_version_id === state.scene.heads.prose` і `approval.fingerprint` дорівнює відбитку `prose` у `state.view.material_status[scene]`. Опція запуску `skip_prose_approval` для `createMemory` іншої сцени.

- [ ] Тести, що падають: основна дія з полем питає й надсилає `{fingerprint, invalidation_marker}`, без поля не питає; скасування не надсилає нічого; речення uk/en; разом із `memory_review` — один діалог; розбіжність версії або відбитка — помилка без діалогу й запиту; інша сцена — без речення й поля; 409 перечитує готовність; після постановки твір перечитано.
- [ ] Браузер: ручна проза → велика кнопка → згода → «узгоджено · ви»; «Залишити попередню пам'ять» → діалог → обидва рядки узгоджено; скасування нічого не змінює.
- [ ] Реалізація; тести зелені; коміт.

### Завдання 3: специфікація й довідка

**Файли:** `docs/spec-sections/VALID-LINKS.md` (правило, S16, S17), `R20-WORKSPACE.md`, `VALID-MEMORY.md`, `docs/verification/traceability/VALID-LINKS.json`, `docs/site/uk/workspace.md`, `docs/site/en/workspace.md`.

- [ ] Тексти; `python scripts/check_docs.py` без зауважень; коміт.

### Завдання 4: завершення

- [ ] `rebase` на `origin/main`, повний гейт і браузерний набір по черзі, рецензія за `detent-cross-review`, PR.
