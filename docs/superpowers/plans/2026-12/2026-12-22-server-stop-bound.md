# План: обмежена в часі зупинка сервера

Спека: [2026-12-22-server-stop-bound-design.md](../../specs/2026-12/2026-12-22-server-stop-bound-design.md). Один PR, обидва завдання — в одній сесії.

1. **Тест і межа.** `tests/web/test_startup.py`: параметризований тест справжнього `server.main` (потік; з’єднання, яке `asyncio.Server` досі рахує), спершу червоний. `src/storygen/server.py`: `timeout_graceful_shutdown=desktop.GRACEFUL_SHUTDOWN`.
2. **Специфікація.** RUNTIME-001-S04 і рядок матриці. Потім гейт, cross-review, PR.
