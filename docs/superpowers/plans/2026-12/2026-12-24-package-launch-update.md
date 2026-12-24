# План: Obscura, запущена чатом, не заважає оновленню

Спека: [2026-12-24-package-launch-update-design.md](../../specs/2026-12/2026-12-24-package-launch-update-design.md). Один PR, одне завдання, в одній сесії.

1. **Тести.** `tests/mcp/test_bridge_launch.py`: у пакеті — один запуск з `0x208`; зібраний міст поза пакетом — спершу `0x01000208`; `_in_package()` у процесі pytest — `False`. Перший спершу червоний.
2. **Код.** `src/storygen/mcp/launch.py`: `_in_package()` і вибір прапорців у `start_obscura`.
3. **Специфікація.** STORE-MCP-001: опис запуску, S02, «Відомі обмеження»; матриця S02 і S04. Потім гейт, cross-review, PR.
