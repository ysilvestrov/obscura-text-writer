# План: іконка Ghost Mode на панелі чернетки

> **Для виконавця:** superpowers:executing-plans, у цій сесії; кроки позначаються `- [ ]`.

**Мета:** вхід у Ghost Mode — іконка на панелі чернетки замість кнопки під текстом.

**Підхід:** кнопка в `story.html`, станом керує `syncEntry()` у `ghost-mode.js`; `open()` не змінюється.
Від `#ghost-entry` лишається рядок статистики.

**Специфікація:** `docs/superpowers/specs/2026-12/2026-12-22-ghost-toolbar-icon-design.md`

## Обмеження

- `#workspace-ghost` стоїть безпосередньо перед `#workspace-use-draft`.
- Назви: «Ghost Mode: переписати по пам’яті» / «Ghost Mode: rewrite from memory»; «Ghost Mode:
  продовжити переписування» / «Ghost Mode: continue rewriting».
- Приховування для конспекту стосується лише кнопки: `open()` з основної дії й посилання чату діє.

## Увага рев'ю

- Конспект: іконки немає, а основна дія відкриває режим (задача 1).
- Посилання з чату на конспект і далі відкриває режим (чинні умови `active()`, задача 1).
- Зміна мови оновлює назву й причину (задача 1).
- Перехід між сценами: кнопка неактивна, чужої статистики немає (задача 1).
- Повний екран: кнопка видима й відкриває режим (задача 1).

## Задача 1. Кнопка

**Файли:** `src/storygen/web/templates/story.html`, `static/ghost-mode.js`, `static/i18n.json`;
тести `tests/web/browser/{ghost-mode,toolbar-icons,scene-outline,named-refusals,workspace-transition}.spec.mjs`.

- [ ] Тести: `#ghost-entry .ghost-start` → `#workspace-ghost`; нові перевірки назви, місця, причини за
  незбережених правок, зміни мови, вкладок, історії, конспекту й повного екрана.
- [ ] Запуск цих файлів: нові перевірки падають, бо `#workspace-ghost` немає.
- [ ] Розмітка, `syncEntry()`, ключі `ghost.toolbar_start` і `ghost.toolbar_resume`; `ghost.start` і
  `ghost.resume` вилучити.
- [ ] Ті самі файли зелені; коміт.

## Задача 2. Документи

**Файли:** `docs/spec-sections/{GHOST-REWRITE,R20-WORKSPACE,MCP-BRIDGE,SCENE-OUTLINE,WORKSPACE-TRANSITION}.md`,
`docs/site/{uk,en}/ghost-mode.md`, знімки довідки.

- [ ] Оновити розділи за переліком «Що оновити» специфікації, додати сценарій GHOST-REWRITE.
- [ ] `scripts/check_docs.py` без помилок; перезняти знімки з панеллю чернетки; коміт.

## Завершення

- [ ] Rebase на `origin/main`, повний гейт і повний браузерний набір по черзі, перехресне рев'ю, PR.
