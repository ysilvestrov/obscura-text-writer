# Підказка про неподілені картки — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** сторінка «Персонажі» називає старі копії карток і дає оновити знімок на місці (#706).

**Architecture:** новий модуль `characters-unmarked.js` малює обидві підказки й викликає наявний `refreshBook`; `characters.js` дає йому стан буфера й блокує сторінку на час оновлення. Сервер не змінюється.

**Tech Stack:** браузерний JavaScript, Playwright, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-25-unmarked-cards-hint-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; завдання малі й друге описує перше.

## Global Constraints

- Тексти — дослівно зі специфікації, українською й англійською.
- Блокування знімається лише після перечитування карток і стану.

## Review Focus

- Відповідь оновлення втрачено після запису на сервері: сторінка показує поділені картки.
- Правка під час очікування відповіді неможлива.
- Скасування лишає текст перегляду.
- Ім'я з розміткою вставляється як текст.
- Запит про стан серії не вдався: картки працюють далі.

### Task 1: Підказка й оновлення

**Files:** Create `src/storygen/web/static/characters-unmarked.js`; Modify `characters.js`, `characters-state.js`, `characters-page.css`, `i18n.json`; Test `tests/web/browser/series.spec.mjs`, `tests/web/js/characters_find.mjs`.

**Interfaces:** `shortNames(names: string[]) -> string` у `characters-state.js`; `installUnmarkedHint({storyId, buffer, lock, reload}) -> {top, near, read(), sync(busy)}`.

- [x] Тести 1–7 зі специфікації й `shortNames` для одного, п'яти й шести імен; червоні, бо підказки немає.
- [x] Реалізація; зелені; знімок екрана на desktop і mobile; коміт.

### Task 2: Специфікація й довідка

**Files:** Modify `docs/spec-sections/SERIES-001.md`, `docs/verification/traceability/SERIES-001.json`, `docs/verification/manual.md`, `docs/site/{uk,en}/series.md`.

- [x] SERIES-S23, речення в «Стан і оновлення», матриця, ручна процедура, довідка обома мовами, `check_site.py --rehash series`, `check_docs.py`; коміт.
