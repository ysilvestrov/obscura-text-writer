# Рішення автора за побаченим станом — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** рішення автора про зв'язок відхиляється, якщо після показу сторінки зв'язок отримав нову подію (#666).

**Architecture:** `links.decision_marker` дає `id` останнього висновку чи інвалідації зв'язку з поточним відбитком; `material_status` віддає його сторінці й мосту, `decide_link` звіряє в транзакції запису.

**Tech Stack:** Python, браузерний JavaScript, pytest, node, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-stale-link-decision-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; завдання малі й кожне спирається на перше.

## Global Constraints

- Поле запиту й перегляду — `decision_marker`; зв'язок без подій — `none`.
- Відмова — 409 «Зв'язок сцени змінився; оновіть сторінку», жодного запису.
- Стан `valid`: позначка не звіряється; `prose_approval` обробляється за чинними правилами.

## Review Focus

- Стара вкладка не надсилає поля: 409, а не 422.
- Нова розбіжність поверх старої (інвалідації немає).
- Подія іншої сцени чи іншого зв'язку рішенню не заважає.
- Стара позначка пам'яті разом із чинною згодою на прозу: прози теж не підтверджено.
- Перегляд, що прийшов під відкритим діалогом, не підмінює позначки дії.

### Task 1: Сервер

**Files:** Modify `storage/links.py`, `storage/material_status.py`, `storage/link_decisions.py`, `web/routes_versions.py`; Test `tests/web/test_link_decisions.py`, `tests/web/test_prose_approval.py`.

**Interfaces:** `decision_marker(view, scene_id: str, link: LinkName) -> str`; `decide_link(repo, scene_id, link, action, fingerprint, marker: str | None, prose=None)`.

- [x] Тести: кожна пара «стан × подія» → 409 без запису; свіжа позначка → 200; без поля → 409; стороння подія; `valid`; `prose_approval`; наявність поля в перегляді. Побачити падіння.
- [x] Реалізація, тести зелені.

### Task 2: Сторінка й чат

**Files:** Modify `static/link-actions.js`, `static/link-decision.js`, `mcp/bridge.py`; Test `tests/web/js/link_decision.mjs`, `tests/web/js/prose_approval.mjs`, `tests/web/browser/scene-audit.spec.mjs`, `tests/mcp/test_bridge_keep_memory.py`.

- [x] Дія `approve` має `marker` зі стану рядка; `decide` надсилає `decision_marker: action.marker`.
- [x] `keep_scene_memory` надсилає `decision_marker` тієї самої відповіді.
- [x] Браузер: дві вкладки, відмова, свіжий стан, повторне рішення.

### Task 3: Прямі виклики

**Files:** Modify `tests/link_helpers.py` (`marker_of(repo, scene_id, link)`), усі тести з `decide_link`, `tests/web/browser/server.py`, `book-validation.spec.mjs`, `scene-audit.spec.mjs`, `scripts/capture_screenshots.py`.

- [x] Кожен виклик передає позначку щойно прочитаного стану; `test_capture_screenshots.py` зелений.

### Task 4: Специфікація

**Files:** Modify `docs/spec-sections/VALID-LINKS.md`, `docs/spec-sections/VALID-MEMORY.md`, `docs/verification/traceability/VALID-LINKS.json`.

- [x] Правило позначки, S08, форма запиту, посилання на тести; `check_docs.py` зелений.
