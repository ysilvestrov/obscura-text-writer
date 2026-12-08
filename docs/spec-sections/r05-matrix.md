
| Контракт | Перевірки |
|---|---|
| STORAGE-BOUNDARY / rollback / event seq | tests/storage/test_storage_boundaries.py, test_authoring_transactions.py, test_run_store.py |
| Snapshot / missing source / atomic read view | tests/storage/test_dependency_snapshots.py |
| Relevant publication / irrelevant edit / target ABA / role change | tests/generation/test_publication_snapshot.py |
| Freshness A→B→A / legacy / fsck / backup | tests/storage/test_freshness.py |
| Preview / acceptance ledger / ownership / race / no automatic memory refresh | tests/storage/test_acceptance.py |
| API/UI / dirty / 409 / fingerprint | tests/web/test_acceptance_api.py, test_acceptance_ui.py, js/acceptance_regressions.mjs |
| Cursor / no repeat / cancellation / refusal guards | tests/generation/test_accepted_resume.py |
| Семисценовий pause/reopen/alternative/accept/continue/memory/evaluation/export | tests/integration/test_prototype_flow.py::test_seven_scenes_accept_alternative_restart_and_export |

