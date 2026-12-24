# Шари картки, PR 2 — план

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** автор бачить, що замінено, замінює поле кнопкою, бачить події попередніх книг із героєм; модель бачить, з якої книги знайомство.

**Architecture:** заміни рахує сервер тією самою функцією, що й для запиту; сторінка лише показує. Знайомства читаються зі знімка й шарів картки; показаний текст є залежністю запиту.

**Spec:** `docs/superpowers/specs/2026-12/2026-12-24-series-card-layers-design.md`, розділи 5 і 7.

Спосіб виконання: `executing-plans` у цій сесії.

## Global Constraints

- Книга поза серією та знімок без `acquaintances`: запит і залежності ті самі байт у байт.
- Рядки — українською й англійською; замінене розрізнюване не лише виглядом.

### Task 1: Знайомства в запиті

- [x] `characters/earlier.py::earlier_meetings(view, story, scenes, scene, hero, known) -> {id: текст}`; найраніша подія пари; пізніша книга не дає знайомства; селектор `scene/series_met` лише коли є що показати.

### Task 2: Сторінка

- [x] `layers.py::layer_blocks(card, scenes)`; `characters/earlier.py::since_records(view, story)`; поля `layers` і `since` у відповіді карток.
- [x] Закреслення з написом «замінено», «Замінити» з курсором у кінці, згорнутий «Що сталося відтоді»; браузерний тест і знімок екрана.

### Task 3: Документація

- [x] SERIES-S20 і S22, PLANNER-ACQUAINTANCE, простежуваність, довідка сайту двома мовами, ручна перевірка.
