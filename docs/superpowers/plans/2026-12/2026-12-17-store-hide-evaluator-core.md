# План ядра: Оцінювач прихований у збірці Store

Спека: `docs/superpowers/specs/2026-12/2026-12-17-store-hide-evaluator-design.md` (затверджено 2026-12-17).
Один PR. Цей план — ядро (межа на сервері). Інтерфейс і документація — окремий план після рев'ю ядра.
Виконання: вбудовано (`executing-plans`), задачі малі й послідовні.

## Задача 1 — правило видання й межа на сервері

- `build_edition.py`: властивість `BuildEdition.evaluator` → `self.edition != 'store'`.
- `evaluation/story_adapter.py`: `EVALUATOR_UNAVAILABLE`, `require_evaluator()`, `runtime_evaluation_settings(repo, story_id)` (копія з `policy='off'` без запису).
- `web/routes_evaluation.py`: `APIRouter(dependencies=[Depends(require_evaluator)])`.
- `generation/worker.py` (133, 204, 928), `generation/readiness.py` (180, 384), `story_adapter.py` (179, 213): `runtime_evaluation_settings`; у гілці `mode=='evaluate'` спершу `require_evaluator()`.
- `storage/run_store.py:143`: пропустити перевірку блокування, коли `evaluator` хибне.
- `i18n.json`: `evaluation.unavailable_edition` (uk, en).
- Тести: `tests/test_build_edition.py` (три видання), `tests/web/test_evaluation_store.py` (маршрути 400 з точним текстом і незмінний сирий запис; запуск сцени без `evaluate`; готовність без оцінювача; `POST /api/runs` з `mode='evaluate'` → 400; крок `evaluate` збереженого запуску пропущено з подією; контрольна точка `full`).

## Задача 2 — комплекти ролей

- `storage/role_profile_store.py:31`: `has_evaluator` з урахуванням видання.
- `role_profiles.py`: `capture_profile(include_evaluator=True)` → `require_evaluator()`; `preview_profile`/`apply_profile` без `evaluator` ігнорують `doc.evaluator`.
- Тести: збереження з `include_evaluator` → `ValueError` з точним текстом; застосування комплекту з Оцінювачем у Store не змінює запису Оцінювача твору; список → `has_evaluator: false`.

## Задача 3 — специфікація розділів

- `BUILD-EDITION-001`: речення про Оцінювача в `store`, уточнення речення про аналітичні етапи, сценарій S11, рядок технічного опису.
- Трасування сценарію S11 до тестів за правилами `check_docs`.

Рев'ю ядра: прочитати диф задач 1–3 цілком перед планом обв'язки.
