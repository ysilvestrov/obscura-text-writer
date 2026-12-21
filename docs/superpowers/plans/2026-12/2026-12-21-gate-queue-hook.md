# План: черга гейта (хук Claude Code)

Спека: [2026-12-21-gate-queue-hook-design.md](../../specs/2026-12/2026-12-21-gate-queue-hook-design.md). Один PR, усе виконується в одній сесії: кожне завдання спирається на попереднє.

1. **Розпізнавання.** `.claude/hooks/gate_queue.py`: `split_command`, `split_windows`, `is_full_run`, `command_has_full_run`. Тести S01.
2. **Черга.** Стан під блокуванням (`Store`), перелік процесів (`list_processes`), очікування (`wait_turn`), коди виходу (`main`). Годинник, пауза й перелік — параметри. Тести S02–S08.
3. **Підключення й правила.** `.claude/settings.json` (S09), `DEV-GATE-QUEUE` у SPEC із traceability, `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`.
4. **Живе приймання.** Дві команди з повним прогоном майже водночас; переривання сесії (відоме обмеження спеки). Потім гейт, cross-review, PR.
