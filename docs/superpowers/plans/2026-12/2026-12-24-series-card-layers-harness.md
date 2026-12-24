# Шари картки, обв'язка PR 1 — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** автор бачить незмінну частину картки й знає, що треба оновити; знімок уже має знайомства для PR 2.

**Architecture:** стан і відповідь оновлення несуть картки; сторінка «Персонажі» показує успадковані відомості без полів вводу; `book/series.py` записує `acquaintances` у знімок.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-card-layers-design.md`

Спосіб виконання: `executing-plans` у цій сесії. Закреслення, «Замінити», «Що сталося відтоді» й знайомства в запиті — PR 2.

## Global Constraints

- Книга поза серією: сторінка й запити ті самі.
- Нові рядки — українською й англійською.

### Task 1: Стан, оновлення, знайомства у знімку

- [x] `SeriesStatus.unmarked_cards`; відповідь оновлення `cards {changed_ids, names, dependent_scene_ids}`; `acquaintances` у знімку, `save_decisions` їх переносить.
- [ ] Знахідки наскрізного огляду ядра. Коміт.

### Task 2: Сторінка й документація

- [x] Незмінна частина з підписом шару; без знімка поля знову доступні; браузерний тест.
- [x] Тексти оновлення; SERIES-S19–S21, простежуваність, довідка сайту двома мовами, ручна перевірка. Коміт.
