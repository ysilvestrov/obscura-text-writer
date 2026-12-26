# Дати в рядку «Початок:» і підказка — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** програма розуміє дату ISO, дату без години й без коми, а про нерозпізнаний рядок каже над планом (#649).

**Architecture:** нова форма — останній крок `_parse`; `unrecognized_start` рахує підказку для подання твору; модуль `plan-start-hint.js` малює її зі `state.view.scenes`.

**Tech Stack:** Python `datetime`, браузерний JavaScript, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-26-scene-start-dates-design.md`

Спосіб виконання: `executing-plans` у цій сесії, один PR; завдань три, кожне наступне читає попереднє.

## Global Constraints

- Старі форми, їхні ключі й `_relative` не змінюються.
- Тексти підказки — дослівно зі специфікації, українською й англійською.
- `dateutil`, `dateparser` не додаються.

## Review Focus

- Дата, якої немає в календарі, і рік 0000: рядок не розпізнано, помилки немає.
- Текст після дати без години: не розпізнано.
- Рядок із розміткою в значенні: підказка показує його як текст.
- Після збереження поле беруть із нового подання твору, а не з відповіді на збереження.
- Перемикання мови перемальовує видиму підказку.

### Task 1: Розбір і поле в API

**Files:** Modify `src/storygen/memory/story_time.py`, `src/storygen/web/routes_stories.py`; Test `tests/memory/test_scene_start_dates.py`, `tests/web/test_flashback_api.py`.

**Interfaces:** `unrecognized_start(beats) -> str | None`; поле сцени `start_unrecognized: str | null`.

- [ ] Тести §5 специфікації; червоні.
- [ ] Реалізація; зелені; проба застарілості на копії бази зі справжнім розбором; коміт.

### Task 2: Підказка

**Files:** Create `src/storygen/web/static/plan-start-hint.js`; Modify `story.html`, `i18n.json`; Test `tests/web/browser/plan-start-hint.spec.mjs`.

- [ ] Браузерні тести §5; червоні; реалізація; зелені; знімок екрана; коміт.

### Task 3: Специфікація, шаблони, довідка

**Files:** Modify `docs/spec-sections/STORY-TIME.md`, `docs/verification/traceability/STORY-TIME.json`, `docs/verification/manual.md`, `src/storygen/web/static/templates/story-plan{,-en}.md`, `docs/site/{uk,en}/memory.md`.

- [ ] Тексти, матриця, ручна процедура, `check_docs.py`, перевірка сайту; коміт.
