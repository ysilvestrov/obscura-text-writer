# План: однакова форма шляху від realpath у всьому пакеті

Спек: [2026-12-18-realpath-prefix-everywhere-design](../../specs/2026-12/2026-12-18-realpath-prefix-everywhere-design.md).
Один PR, чотири задачі, виконання inline (`superpowers:executing-plans`): задачі механічні й спільно правлять
тести replay. Окремого like-for-like рефакторингу немає: кожна заміна `.resolve()` змінює поведінку місця за
збою, а не лише структуру.

1. **Ядро.** `src/storygen/paths.py` (`real`, `resolved`: повтор до 3 спроб, паузи 10 і 50 мс), replay-помічник
   `tests/realpath_replay.py` (одноразовий збій, справжня розбіжність, стійка помилка), `tests/test_paths.py`.
2. **Сховище.** `storage/files.py` (без `_plain`/`_resolved`; `test_files.py` на спільному помічнику),
   `integrity.py`, `backup.py`, `database.py`, `repository.py`, `pre_migration.py`; replay-тести на кожен бік
   двобічних місць (`contained_path`, `new_destination`, `_generation_of`, `readonly_database`).
3. **Решта пакета.** `claude_connect.py`, `mcp/bridge.py`, `evaluation/inputs.py`, `evaluation/codex_gateway.py`,
   `application/settings.py`, `application/workspace_bench.py`, `desktop.py`, `server.py`,
   `web/routes_codex_connect.py`, `web/routes_connect.py`; replay-тести `_same_path`, `_is_desktop`,
   `bridge_command`, `contained_file`, `_check_data_dir`, `local_cover_path` (локальний приймається, UNC — ні).
4. **Правило й SPEC.** Тест-сканер (поза `paths.py` немає `.resolve()` і `realpath(`), абзац і сценарій
   `RUNTIME-001-S03` у `docs/spec-sections/RUNTIME-001.md`, рядок у
   `docs/verification/traceability/RUNTIME-001.json`; гейт `scripts/verify.py`.
