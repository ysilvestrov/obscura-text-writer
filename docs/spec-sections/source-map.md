
Шляхи нижче — місця реалізації для перевірки документа; вони не замінюють вимоги.

- Запуск і конфігурація пакета: `pyproject.toml`, `src/storygen/server.py`.
- Домен: `src/storygen/domain.py`, `src/storygen/dependency_models.py`; snapshot/view/freshness: `src/storygen/storage/context_view.py`, `src/storygen/storage/snapshots.py`; авторські операції: `src/storygen/authoring/`; налаштування, контекст і виконання: `src/storygen/application/`, `src/storygen/generation/`; пам’ять: `src/storygen/memory/`; шлюзи провайдерів: `src/storygen/providers/`.
- Репозиторій, SQL і міграції: `src/storygen/storage/` (authoring, settings_store, run_store, invalidation); незалежні моделі запусків: `src/storygen/run_models.py`; авторські рішення: `src/storygen/storage/acceptance.py`; спільна data-only identity Evaluator: `src/storygen/evaluation_identity.py`.
- Відбір пам’яті під бюджет (#60): `src/storygen/memory/selection.py`, `memory_items`/`render_memory` у `src/storygen/memory/projection.py`, `MemorySelector` і `memory_narrower` у `src/storygen/generation/context.py`, `keep` у `memory_catalog_v4` і `src/storygen/memory/wire_v4.py::schema_bounds_v4`, стратегії `product` і `catalog_narrow_v4` у `scripts/memory_bench/strategies.py`.
- Переписування по пам’яті (#55): `src/storygen/authoring/ghost.py`, `src/storygen/web/static/ghost-blocks.js`, `ghost-session.js`, `ghost-mode.js`, маршрут у `src/storygen/web/routes_versions.py`.
- Знайомства героя й підтвердження завдання (#44): `src/storygen/characters/acquaintance.py`, `src/storygen/characters/brief_link.py`, `src/storygen/web/routes_characters.py`, `src/storygen/web/static/brief-link.js`.
- Віковий рейтинг і запобіжник: `src/storygen/rating/`, `src/storygen/characters/age.py`, `src/storygen/web/routes_rating.py`; вікова позначка експорту: `src/storygen/publication/` (book, fb2, epub) і `src/storygen/application/exports.py`; форма рейтингу сцени: `src/storygen/web/static/scene-settings.js`.
- Автоматичне оцінювання, CLI, рубрика, калібрування: `src/storygen/evaluation/`.
- HTTP, шаблони, стан браузера та SSE: `src/storygen/web/`.
- Перевірки інваріантів і регресій: `tests/`; експериментальні прогони: `scripts/`, історичні результати: `docs/`.

Початкові design/plans у `docs/superpowers/`, звіти прогонів та README допоміжні й можуть описувати попередній стан. Якщо архітектурне рішення змінюється, спочатку узгоджують намір, потім одночасно змінюють код, потрібні перевірки та SPEC.MD. Виявлену регресію не узаконюють простим переписуванням вимоги під помилковий код.

