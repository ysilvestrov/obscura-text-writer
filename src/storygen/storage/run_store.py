from ..domain import RevisionConflict, StageAttempt
from ..run_models import Run, RunEvent


def get_run(repo, id):
    with repo.db.connection() as db:
        return repo._get(db, 'runs', id, Run)


def list_runs(repo, story_id=None):
    with repo.db.connection() as db:
        if story_id is None:
            rows = db.execute('SELECT payload FROM runs ORDER BY rowid')
        else:
            rows = db.execute('SELECT payload FROM runs WHERE story_id=? ORDER BY rowid', (story_id,))
        return [Run.model_validate_json(row[0]) for row in rows]


def save_run(repo, run):
    with repo.db.connection() as db:
        db.execute('UPDATE runs SET state=?,payload=? WHERE id=?', (run.state, run.model_dump_json(), run.id))
    return run


def story_runs_in_transaction(repo, db, story_id):
    """The runs of a story in creation order, read on the caller's open transaction."""
    return [Run.model_validate_json(row[0]) for row in
            db.execute('SELECT payload FROM runs WHERE story_id=? ORDER BY rowid', (story_id,))]


def save_run_in_transaction(repo, db, run):
    """A finished run's payload (its checkpoint) written on the caller's open write transaction."""
    repo._get(db, 'runs', run.id, Run)
    db.execute('UPDATE runs SET state=?,payload=? WHERE id=?', (run.state, run.model_dump_json(), run.id))
    return run


def insert_run_in_transaction(repo, db, run):
    """A new run written on the caller's open write transaction (a completed chat search, CHARACTER-EXTRACT-S18)."""
    repo._active_story(db, run.story_id)
    db.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (run.id, run.story_id, run.request_id, run.state, run.model_dump_json()))
    return run


def requeue_run(repo, run):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._active_story(db, run.story_id)
        # MEMORY-FACTS, FACT-CHECK: a stopped run of a scene now in the trash ends with its summary and makes no call.
        if run.request.scene_id and run.request.mode not in ('memory_facts', 'fact_check'):
            scene = repo._active_scene(db, run.request.scene_id)
            if scene.story_id != run.story_id:
                raise ValueError('Сцена належить іншому твору')
        db.execute('UPDATE runs SET state=?,payload=? WHERE id=?', (run.state, run.model_dump_json(), run.id))
    return run


def find_run_by_request_id(repo, request_id):
    with repo.db.connection() as db:
        row = db.execute('SELECT payload FROM runs WHERE request_id=?', (request_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None


def enqueue_run(repo, candidate, prose_approval=None):
    """`prose_approval`: the author's agreement on the prose (VALID-LINKS-S16), written with a new run or not at all; a
    replayed request_id writes nothing."""
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        existing = db.execute('SELECT payload FROM runs WHERE request_id=?', (candidate.request_id,)).fetchone()
        if existing:
            run = Run.model_validate_json(existing[0])
            if run.request != candidate.request:
                raise RevisionConflict('request_id уже використано для іншого запиту')
            return run, False
        repo._active_story(db, candidate.story_id)
        if candidate.story_id != candidate.request.story_id:
            raise ValueError('Запит належить іншому твору')
        if candidate.request.scene_id:
            scene = repo._active_scene(db, candidate.request.scene_id)
            if scene.story_id != candidate.story_id:
                raise ValueError('Сцена належить іншому твору')
        if prose_approval is not None:
            from .context_view import ContextView
            from .link_decisions import approve_prose
            approve_prose(db, ContextView(repo, db, candidate.story_id), candidate.request.scene_id, prose_approval)
        db.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (candidate.id, candidate.story_id, candidate.request_id, candidate.state, candidate.model_dump_json()))
        return candidate, True


def append_run_event(repo, run_id, type, data):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        repo._get(db, 'runs', run_id, Run)
        seq = db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM run_events WHERE run_id=?', (run_id,)).fetchone()[0]
        event = RunEvent(run_id=run_id, seq=seq, type=type, data=data)
        db.execute('INSERT INTO run_events VALUES(?,?,?,?)', (run_id, seq, type, event.model_dump_json()))
        return event


def list_run_events(repo, run_id, after_seq=0, types=None):
    with repo.db.connection() as db:
        repo._get(db, 'runs', run_id, Run)
        query, params = 'SELECT payload FROM run_events WHERE run_id=? AND seq>?', [run_id, after_seq]
        if types:
            query += f" AND type IN ({','.join('?' * len(types))})"
            params += list(types)
        return [RunEvent.model_validate_json(row[0]) for row in db.execute(query + ' ORDER BY seq', params)]


def recover_running_attempts(repo):
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        attempts = [StageAttempt.model_validate_json(row[0]) for row in db.execute("SELECT payload FROM stage_attempts WHERE state='running'")]
        for attempt in attempts:
            attempt.state = 'interrupted'
            db.execute('UPDATE stage_attempts SET state=?,payload=? WHERE id=?', (attempt.state, attempt.model_dump_json(), attempt.id))


def continue_after_acceptance(repo, id, version_id, expected_cursor, expected_scene_revision, acceptance_id=None):
    from .context_view import ContextView
    from ..evaluation_identity import block_key
    from types import SimpleNamespace
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        run=repo._get(db,'runs',id,Run)
        if run.state not in {'alternative','needs_review'} or run.cursor!=expected_cursor or run.cursor>=len(run.tasks):
            raise RevisionConflict('Стан або етап запуску змінено')
        task=run.tasks[run.cursor]
        heads={'brief':'brief','draft':'draft','edit':'prose','memory':'memory'}
        kinds={'brief':'brief','draft':'draft','edit':'edited','memory':'memory'}
        if task['stage'] not in heads or not task.get('scene_id'):
            raise ValueError('Цей етап не підтримує продовження після прийняття')
        scene=repo._active_scene(db,task['scene_id'])
        if scene.story_id!=run.story_id or scene.revision!=expected_scene_revision:
            raise RevisionConflict('Сцену змінено після прийняття')
        view=ContextView(repo,db,run.story_id)
        ref=view.get_version(version_id)
        if ref.scene_id!=scene.id or ref.kind!=kinds[task['stage']] or not ref.complete or ref.stale or scene.heads.get(heads[task['stage']])!=ref.id:
            raise ValueError('Потрібен саме актуальний вибраний результат цього етапу')
        view.read_text(ref.id)
        attempts=[StageAttempt.model_validate_json(r[0]) for r in db.execute('SELECT payload FROM stage_attempts WHERE run_id=? ORDER BY rowid',(run.id,))]
        matching=[a for a in attempts if a.scene_id==scene.id and a.stage==task['stage'] and a.context.get('run_cursor')==run.cursor]
        if not matching or matching[-1].result_version_id!=ref.id or matching[-1].state not in {'alternative','needs_review','completed'}:
            raise ValueError('Версія не є результатом зупиненого етапу')
        acceptance=view.acceptances.get(ref.id)
        if (acceptance.id if acceptance else None)!=acceptance_id:
            raise RevisionConflict('Авторське рішення змінилося або не підтверджене')
        # Repeat refusal protection inside the same transaction as cursor publication.
        from .. import build_edition
        evaluation_row=db.execute('SELECT payload FROM app_settings WHERE key=?',('evaluation:'+run.story_id,)).fetchone()
        # BUILD-EDITION-001-S11: without the evaluator its steps are skipped, so its block refuses nothing.
        if evaluation_row and build_edition.current().evaluator:
            import json
            evaluation=json.loads(evaluation_row[0])
            if evaluation['policy']=='pause_on_failure' and any(t['stage']=='evaluate' for t in run.tasks[run.cursor+1:]):
                config=SimpleNamespace(**evaluation['config'])
                row=db.execute('SELECT payload FROM app_settings WHERE key=?',(block_key(run.story_id,config),)).fetchone()
                if row:
                    raise ValueError('Оцінювач заблоковано для цього оповідання після відмови. '+json.loads(row[0])['failure']['message'])
        old_cursor=run.cursor
        run.cursor+=1
        run.state='queued'
        run.error=None
        db.execute('UPDATE runs SET state=?,payload=? WHERE id=?',(run.state,run.model_dump_json(),run.id))
        seq=db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM run_events WHERE run_id=?',(run.id,)).fetchone()[0]
        for offset,(type,data) in enumerate([('continued_after_acceptance',{'version_id':ref.id,'acceptance_id':acceptance_id,'previous_cursor':old_cursor,'cursor':run.cursor}),('state',{'state':run.state})]):
            event=RunEvent(run_id=run.id,seq=seq+offset,type=type,data=data)
            db.execute('INSERT INTO run_events VALUES(?,?,?,?)',(run.id,event.seq,type,event.model_dump_json()))
        return run


def _close_accepted(db, run, attempt, event='accepted_outside_run'):
    """RUN-ACCEPT-CLOSE: the author accepted the result a run waits for at its last task; the run is complete."""
    if run.state != 'needs_review' or run.cursor != len(run.tasks) - 1:
        return None
    task = run.tasks[run.cursor]
    if (attempt.run_id != run.id or attempt.stage != task['stage'] or attempt.scene_id != task.get('scene_id')
            or attempt.context.get('run_cursor', run.cursor) != run.cursor or attempt.state != 'completed' or not attempt.result_version_id):
        return None
    run.state = 'completed'
    run.cursor = len(run.tasks)
    run.error = None
    db.execute('UPDATE runs SET state=?,payload=? WHERE id=?', (run.state, run.model_dump_json(), run.id))
    seq = db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM run_events WHERE run_id=?', (run.id,)).fetchone()[0]
    for offset, (type, data) in enumerate([(event, {'attempt_id': attempt.id, 'version_id': attempt.result_version_id}),
                                           ('state', {'state': run.state})]):
        record = RunEvent(run_id=run.id, seq=seq + offset, type=type, data=data)
        db.execute('INSERT INTO run_events VALUES(?,?,?,?)', (run.id, record.seq, type, record.model_dump_json()))
    return run


def close_run_after_acceptance(repo, attempt_id, db=None, event='accepted_outside_run'):
    """Complete the attempt's run when the accepted attempt was its last waiting task; returns the run or None."""
    if db is None:
        with repo.db.connection() as own:
            own.execute('BEGIN IMMEDIATE')
            return close_run_after_acceptance(repo, attempt_id, own, event)
    attempt = repo._get(db, 'stage_attempts', attempt_id, StageAttempt)
    if not attempt.run_id:
        return None
    return _close_accepted(db, repo._get(db, 'runs', attempt.run_id, Run), attempt, event)


def close_accepted_runs(repo):
    """Startup repair: runs left in needs_review although the author already accepted their last result."""
    closed = []
    with repo.db.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        for row in db.execute("SELECT payload FROM runs WHERE state='needs_review'").fetchall():
            run = Run.model_validate_json(row[0])
            attempts = [StageAttempt.model_validate_json(r[0]) for r in db.execute(
                'SELECT payload FROM stage_attempts WHERE run_id=? ORDER BY rowid', (run.id,))]
            if run.cursor >= len(run.tasks):
                continue
            task = run.tasks[run.cursor]
            matching = [a for a in attempts if a.stage == task['stage'] and a.scene_id == task.get('scene_id')
                        and a.context.get('run_cursor', run.cursor) == run.cursor]
            if matching and _close_accepted(db, run, matching[-1]):
                closed.append(run)
    return closed
