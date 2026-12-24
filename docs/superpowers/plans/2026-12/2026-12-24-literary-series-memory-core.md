# Пам'ять серії для літературного редактора, ядро — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** запит літературного редактора в книзі серії завжди містить записи попередніх книг.

**Architecture:** новий `generation/literary_series.py` складає блок зі знімка серії через наявну `memory_projection`. `build_literary_context` і `build_book_context` вкладають його в запит і записують у `fragments['literary_series']`, що сталося.

**Tech Stack:** Python 3.12, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-literary-series-memory-design.md`

Спосіб виконання: `executing-plans` у цій сесії. Чат, перегляд, контрольна точка, діалог, документація й браузер — план обв'язки після наскрізного огляду ядра.

## Global Constraints

- Книга без знімка серії: запити й відбитки ті самі байт у байт; наявні тести літературного редактора не змінюються.
- Запити письма, Ревізора й етапу пам'яті не змінюються.
- Блок стоїть після попередніх сцен, перед відхиленими зауваженнями; у запиті на всю книгу — першим.
- `literary_series`: `block`, `memory`, `left_out`; без знімка або без записів ключа немає.
- Тексти заголовків — зі специфікації, обома мовами, у `context_labels.py`.

## Review Focus

- Автор приховав усі записи знімка: блоку немає, а не порожні заголовки (Task 2).
- Запис приховано посеред книги: він не повертається ні через пам'ять про вилучені сцени (Task 3), ні в запиті на всю книгу (Task 4).
- Перша сцена книги не вміщується з блоком, а без нього вміщується (Task 3).
- Остання сцена книги — спогад (Task 4).
- Пам'ять попередньої сцени застаріла: блок усе одно є (Task 3).

---

### Task 1: Параметри проєкції й секції майбутнього

**Files:** Modify `memory/projection.py`, `generation/context.py`, `memory/series_calendar.py`, `memory/future.py`, `generation/context_labels.py`; Test `tests/series/test_literary_series.py` (новий).

**Interfaces — Produces:**
- `MemoryProjection.records: int = 0` — кількість показаних записів;
- `memory_projection(…, now=None, choices=None)`: `choices` — сцена, чий вибір «передавати далі» діє для записів знімка серії (джерело з номером 0); власні записи книги беруть вибір `scene`, як тепер;
- `SeriesCalendar.block(language, *, whole_book=False)` — заголовок «КАЛЕНДАР СЕРІЇ — ВІДНОСНО ПОЧАТКУ ЦІЄЇ КНИГИ» / «SERIES CALENDAR — RELATIVE TO THE START OF THIS BOOK», без рядка «Ця книга»;
- `future_block(…, now=None)`, `future_section(…, now=None)`.

- [ ] Тести: `records` дорівнює числу рядків «—» і ядра, 0 після приховування всіх; `choices` пізнішої сцени прибирає запис знімка й лишає власний запис книги; блок усієї книги обома мовами; «майбутнє» від `now`.
- [ ] Реалізація. Коміт.

### Task 2: Блок серії

**Files:** Create `generation/literary_series.py`; Modify `generation/context_labels.py`; Test той самий файл.

**Interfaces — Produces:** `SeriesBlock(text: str, future: str, version_id: str)`; `series_block(view, story, scene, *, limit: int) -> SeriesBlock | None`; `book_block(view, story, read, *, limit: int) -> SeriesBlock | None`, де `read` — прочитані сцени. `future` — лише секція майбутнього з реченням, порожня без неї.

- [ ] Тести: повний текст блоку обома мовами; без знімка, без записів, для спогаду короткої прози — `None`; знімок без календаря — без позначок; приквел лише з майбутнім — без абзацу про минуле.
- [ ] Реалізація. Коміт.

### Task 3: Перевірка сцени

**Files:** Modify `generation/literary_context.py`; Test той самий файл.

Порядок спроб — розділ «Перевірка сцени» специфікації. `_memory` передає `choices=now`.

- [ ] Тести: сцени 1 і 3 (місце, `input_refs`, `literary_series`), спільний початок двох сусідніх запитів, застаріла пам'ять, вилучені сцени з пам'яттю (запис серії рівно раз), без пам'яті, `left_out` для першої сцени, приховане пізніше не повертається.
- [ ] Реалізація. Наявні `tests/generation/test_literary_*.py` зелені без правок. Коміт.

### Task 4: Уся книга й огляд

**Files:** Modify `generation/literary_context.py`; Test той самий файл.

- [ ] Тести: блок перший, давність від початку, герої всіх сцен, приховане посеред книги, остання сцена — спогад, `left_out`, огляд із `known=True`.
- [ ] Реалізація. Коміт.
- [x] Наскрізний огляд ядра. Порядок спроб, приховані записи й джерела відповідають специфікації; чотири мутації спіймано тестами. Знайдено прогалини в тестах: пам'ять без знімка, пам'ять, що не вміщується, книга зі спогадом на початку, приквел у запиті на всю книгу — закрито разом з обв'язкою.
