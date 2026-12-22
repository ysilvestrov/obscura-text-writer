# Літературний редактор: час сцен і погляд читача — план

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans.

**Goal:** під заголовком кожної сцени в запиті Літературного редактора стоїть її час із плану, а вбудовані промпти просять окремо шукати місця, де губиться читач.

**Architecture:** чиста `scene_time` читає рядки плану; `working_text` складає з них `WorkingText.time`; `_block` пише його під заголовком, тож час отримують усі запити й відбитки. Чат отримує час попередніх сцен у `earlier_scenes` і окремою частиною відбитка. Промпти — новими версіями `v2`.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-23-literary-scene-time-design.md`

## Global Constraints

- Час — дослівне значення з плану, без розбору й обрізання.
- Без рядків часу немає ні рядка під заголовком, ні позначки «(спогад)».
- Файли `v1` не змінюються; власний промпт ролі йде байт у байт.
- Виконання — inline (`superpowers:executing-plans`): усі задачі малі.

## Review Focus

- Порожній «Початок:» перед заповненим: береться перший непорожній.
- Позначка «(спогад)» у рядку разом із прапорцем не подвоюється.
- Цитата з рядка часу не стає коментарем.
- Зміна часу попередньої сцени під час роботи чату.

### Task 1: Час сцен у запитах і чаті

**Files:** `src/storygen/scene_plan_template.py`, `src/storygen/generation/literary_material.py`, `src/storygen/generation/literary_context.py`, `src/storygen/application/chat_literary.py`; Test: `tests/generation/test_literary_scene_time.py`, `tests/application/test_chat_literary.py`.

**Interfaces:** `scene_time(beats) -> tuple[str, str] | None`; `WorkingText.time: str = ''`; `chat_literary` — `time` у кожному рядку `earlier_scenes`.

- [ ] Тести зі спеки («Тести», перші чотири пункти); запуск — падають.
- [ ] Код; запуск — проходять. Коміт.

### Task 2: Промпти v2

**Files:** `src/storygen/generation/resources/literary{,_book}_{uk,en}_v2.txt`, `src/storygen/language.py`, `src/storygen/generation/prompts.py`; Test: `tests/generation/test_literary_scene_time.py`.

- [ ] Тест: `v2` = `v1` із двома новими абзацами перед «Прозу не переписуй»; падає.
- [ ] Файли й реєстр; проходить. Коміт.

### Task 3: Спека, матриця, PLAN.md

- [ ] `LITERARY-EDITOR.md`: опис і сценарій S15; матриця; рядок у `PLAN.md`; `scripts/check_docs.py` зелений. Коміт.
