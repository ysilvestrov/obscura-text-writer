"""CONSISTENCY-FIX: a brief the Plotter fixed waits for the author, who accepts or rejects it."""
import json

from ..domain import RevisionConflict, StageAttempt

DECIDED = 'Це завдання вже прийнято або відхилено'


def pending_brief_fix(repo, scene_id: str) -> str | None:
    """The latest fixed brief the author has not decided on, while the brief it was made from is still the current one."""
    with repo.db.connection() as db:
        scene = repo._active_scene(db, scene_id)
        current = [scene.heads.get('brief'), scene.head_revisions.get('brief', 0)]
        rows = db.execute("SELECT json_extract(payload,'$.result_version_id'), json_extract(payload,'$.context.target_cas') FROM stage_attempts "
                          "WHERE scene_id=? AND state='needs_review' AND json_extract(payload,'$.context.fragments.brief_fix_verdict_id') "
                          "IS NOT NULL ORDER BY rowid DESC", (scene_id,)).fetchall()
    targets = [(version_id, json.loads(target)) for version_id, target in rows]
    return next((version_id for version_id, target in targets if [target['version_id'], target['head_revision']] == current), None)


def _decide(repo, db, attempts: list[StageAttempt]) -> None:
    from .run_store import close_run_after_acceptance
    for attempt in attempts:
        attempt.state, attempt.error, attempt.context['brief_fix_rejected'] = 'completed', None, True
        db.execute('UPDATE stage_attempts SET state=?,payload=? WHERE id=?', (attempt.state, attempt.model_dump_json(), attempt.id))
    for attempt in attempts:
        close_run_after_acceptance(repo, attempt.id, db, event='rejected_outside_run')


def _waiting(db, scene_id: str) -> list[StageAttempt]:
    return [StageAttempt.model_validate_json(row[0]) for row in db.execute(
        "SELECT payload FROM stage_attempts WHERE scene_id=? AND state='needs_review' "
        "AND json_extract(payload,'$.context.fragments.brief_fix_verdict_id') IS NOT NULL ORDER BY rowid", (scene_id,))]


def close_other_fixes(repo, db, scene_id: str, version_id: str) -> None:
    """Another brief became current: the fixes of the earlier one no longer wait for the author."""
    _decide(repo, db, [attempt for attempt in _waiting(db, scene_id) if attempt.result_version_id != version_id])


def reject_brief_fix(repo, scene_id: str, version_id: str, expected_revision: int):
    """The current brief stays; every fixed brief of the scene that waits is decided, and their runs are closed."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        scene = repo._active_scene(db, scene_id)
        if scene.revision != expected_revision:
            raise RevisionConflict('Сцену вже змінено. Ваш текст збережіть окремою версією.')
        waiting = _waiting(db, scene_id)
        if version_id not in {attempt.result_version_id for attempt in waiting}:
            raise RevisionConflict(DECIDED)
        _decide(repo, db, waiting)
    return scene
