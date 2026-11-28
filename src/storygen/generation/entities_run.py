"""MEMORY-ENTITIES-S08: the queue run `memory_entities` marks participants and locations of old memory records in groups.

On start the run takes a fresh plan (`entities_plan`), which must still match the plan the author saw, and keeps a
checkpoint (phase `marking`): the groups still to ask (claim IDs), the records and the catalogue of the plan (Р31, so the
short IDs and texts stay the same between calls and after a restart), the calls bound, the cost and the running totals.
Every call is counted in the checkpoint before it is sent, so the run never makes more than `calls_bound` calls, after a
resume or a restart too (the mechanics of `extract_run`, whose helpers it imports, Р23).

- A failed call (unparseable answer, empty answer, truncated output) is repeated once; a group that fails again is halved;
  a single record that fails again is skipped («модель не дала відповіді»). Any other failure (provider, refusal, budget)
  stops the run `failed`; resuming asks the same group again within the bound.
- The bound spent with groups left completes the run with a partial summary; the rest is skipped with `SKIP_BOUND`.
- Cancel completes the run with a partial summary; pause leaves it `paused` with its checkpoint.
- A group is applied right after its answer (Р18, Р19): `prepare_entity_marks` over the book as it is now (a record that is
  gone, a deleted card or location and an author record are not written; an empty answer never erases a model mark), then
  `apply_entity_marks`. The first `RevisionConflict` is re-read once; the second skips the batch with `SKIP_CONFLICT`.

The summary is published as phase `done` in the checkpoint (`publish`, Р20)."""
from pydantic import ValidationError

from ..characters.extract import SKIP_NO_ANSWER
from ..domain import RevisionConflict
from ..memory.entity_marking import Catalogue, EntityRecord, EntityResponse, resolve_answers
from .entities_context import NO_MEMORY_ROLE, build_entities_context, resolve_marker
from .extract_run import (
    CALL_FAILURES, UNSENT_FAILURES, _Announced, _cancelling, _cost_nanos, _finish, _halve, _save_checkpoint, _unsent)

STAGE = 'memory_entities'
SKIP_BOUND = 'вичерпано ліміт викликів'
ENTITIES_REFUSED = ("Модель ролі «Пам'ять» відмовилася відповідати через зміст. Виберіть іншу модель і продовжте "
                    'розмітку сутностей')


def _start(repo, run) -> dict | str:
    """The checkpoint of a fresh plan, or the reason the run cannot start."""
    from ..authoring.blueprints import get_role_settings
    from .audit_cost import CLOUD, upper_bound
    from .entities_plan import ENTITIES_PLAN_CHANGED, entities_plan, plan_records
    view = repo.context_view(run.story_id)
    plan = entities_plan(repo, run.story_id, view)
    expected = run.request.entities_plan_fingerprint
    if expected is not None and plan['plan_fingerprint'] != expected:
        return ENTITIES_PLAN_CHANGED
    if not plan['ready']:
        return plan['reason']
    marker = resolve_marker(get_role_settings(repo, run.story_id))
    if marker is None:
        return NO_MEMORY_ROLE
    groups, catalogue, memory_ids = plan_records(repo, run.story_id, view)
    if [[r.claim_id for r in group] for group in groups] != plan['groups']:
        return ENTITIES_PLAN_CHANGED  # the book changed between the two calculations
    per_call = upper_bound(repo, marker, 1)['per_call_usd'] if marker.provider.provider in CLOUD else None
    return {'phase': 'marking', 'pending': plan['groups'],
            'records': {r.claim_id: r.to_json() for group in groups for r in group},
            'catalogue': catalogue.to_json(), 'memory_ids': memory_ids, 'calls': 0, 'calls_bound': plan['calls_bound'],
            'retried': False, 'cost_nanos': 0, 'per_call_usd': per_call, 'marked': 0, 'nothing_found': 0,
            'skipped': [[item['claim_id'], item['reason']] for item in plan['skipped']]}


def publish(run, partial: bool, exhausted: bool = False) -> dict:
    """The phase `done` checkpoint with the summary of the groups applied so far (Р20). `exhausted`: the calls bound is
    spent, and the records still to ask are skipped with `SKIP_BOUND`; on cancel they are simply not asked."""
    from .audit_cost import usd
    checkpoint = run.checkpoint
    skipped = [list(pair) for pair in checkpoint['skipped']]
    if exhausted:
        skipped += [[claim_id, SKIP_BOUND] for group in checkpoint['pending'] for claim_id in group]
    return {'phase': 'done', 'summary': {
        'marked': checkpoint['marked'], 'nothing_found': checkpoint['nothing_found'],
        'skipped': [{'claim_id': claim_id, 'reason': reason} for claim_id, reason in skipped],
        'partial': partial, 'calls': checkpoint['calls'], 'cost_usd': usd(checkpoint['cost_nanos'])}}


def _close(coordinator, run, state, partial, exhausted=False):
    run.checkpoint = publish(run, partial, exhausted)
    _finish(coordinator, run, state)


def _apply(repo, story_id: str, resolved, asked: list[str]) -> tuple[int, int, list[tuple[str, str]]]:
    """(marked, nothing_found, skipped) of one answered group. Р19: the sieve runs over the book as it is now; the first
    `RevisionConflict` is re-read once, the second skips the batch; a `ValueError` of the transaction (a race between the
    sieve and the write) skips it with its text."""
    from ..storage.memory_entities import SKIP_CONFLICT, prepare_entity_marks
    for attempt in (1, 2):
        view = repo.context_view(story_id)
        story = view.get_story(story_id)
        prepared = prepare_entity_marks(view, story, resolved, asked)
        skipped = list(prepared.skipped)
        if not prepared.marks:
            return 0, len(prepared.nothing_found), skipped
        try:
            _, applied = repo.apply_entity_marks(story_id, prepared.marks, story.revision)
        except RevisionConflict:
            if attempt == 1:
                continue
            return 0, len(prepared.nothing_found), skipped + [(claim_id, SKIP_CONFLICT) for claim_id in prepared.marks]
        except ValueError as exc:
            return 0, len(prepared.nothing_found), skipped + [(claim_id, str(exc)) for claim_id in prepared.marks]
        return len(applied), len(prepared.nothing_found), skipped
    raise AssertionError('unreachable')


def execute(coordinator, run_id: str) -> None:
    from ..authoring.blueprints import get_role_settings
    from .stages import execute_stage
    repo = coordinator.repo
    with coordinator.condition:
        run = coordinator.get_run(run_id)
        fresh = (run.checkpoint or {}).get('phase') != 'marking'
    if fresh:
        started = _start(repo, run)
        with coordinator.condition:
            current = coordinator.get_run(run_id)
            if isinstance(started, str):
                return _finish(coordinator, current, 'failed', started)
            current.checkpoint = started
            coordinator._save(current)
    while True:
        with coordinator.condition:
            run = coordinator.get_run(run_id)
            if _cancelling(coordinator, run):
                return _close(coordinator, run, 'cancelled', True)
            if run.state in {'pause_requested', 'paused'}:
                return _finish(coordinator, run, 'paused')
            checkpoint = run.checkpoint
            if not checkpoint['pending']:
                return _close(coordinator, run, 'completed', False)
            if checkpoint['calls'] >= checkpoint['calls_bound']:  # the bound is spent; no resume would stay within it
                return _close(coordinator, run, 'completed', True, exhausted=True)
        ids = checkpoint['pending'][0]
        settings = resolve_marker(get_role_settings(repo, run.story_id))
        if settings is None:
            with coordinator.condition:
                return _finish(coordinator, coordinator.get_run(run_id), 'failed', NO_MEMORY_ROLE)
        records = [EntityRecord.from_json(checkpoint['records'][claim_id]) for claim_id in ids]
        catalogue = Catalogue.from_json(checkpoint['catalogue'])
        built = build_entities_context(repo, run.story_id, settings, catalogue, records, checkpoint['memory_ids'])
        if isinstance(built, str):  # the group does not fit now: halve before the call, skip a single record; no call is made
            if len(ids) > 1:
                _halve(checkpoint, ids)
            else:
                _skip(checkpoint, ids, built)
            _save_checkpoint(coordinator, run_id, checkpoint)
            continue
        checkpoint['calls'] += 1  # counted before the call is sent: an interrupted call still spends the bound
        run = _save_checkpoint(coordinator, run_id, checkpoint)
        started_data = {'stage': STAGE, 'scene_id': records[0].scene_id, 'claim_ids': ids, 'model': built.settings.provider.model,
                        'provider': built.settings.provider.provider, 'estimated_tokens': built.estimated_tokens,
                        'streaming': False}
        gateway = None
        try:
            gateway = _Announced(coordinator.gateway_factory(built.settings.provider),
                                 lambda: coordinator.event(run_id, 'stage_started', started_data))
            attempt = execute_stage(repo, records[0].scene_id, STAGE, built, gateway, coordinator.cancel_event,
                                    lambda _text: None, run_id, task_cursor=run.cursor)
        except ValidationError:
            raise
        except ValueError as exc:  # a budget refusal, a model policy block: shown as is; resuming asks the group again
            if _unsent(exc, gateway):  # nothing was sent: the call is given back to the bound
                checkpoint['calls'] -= 1
            with coordinator.condition:
                current = coordinator.get_run(run_id)
                current.checkpoint = checkpoint
                if _cancelling(coordinator, current):
                    return _close(coordinator, current, 'cancelled', True)
                return _finish(coordinator, current, 'failed', str(exc))
        category = (attempt.context.get('entities_failure') or {}).get('category')
        unsent = attempt.state == 'failed' and category in UNSENT_FAILURES
        if not unsent:  # a completion refused before sending costs nothing
            checkpoint['cost_nanos'] += _cost_nanos(attempt, checkpoint['per_call_usd'])
        applied = None
        if attempt.state == 'completed':  # the answer is paid: it is applied even while a cancel is pending
            response = EntityResponse.model_validate(attempt.context['entities_response'])
            applied = _apply(repo, run.story_id, resolve_answers(response, records, catalogue), ids)
        with coordinator.condition:
            current = coordinator.get_run(run_id)
            coordinator.event(run_id, 'stage_finished', {'attempt_id': attempt.id, 'state': attempt.state,
                                                         'usage': attempt.usage, 'finish_reason': attempt.finish_reason})
            current.checkpoint = checkpoint
            if applied is not None:
                marked, nothing_found, skipped = applied
                checkpoint['marked'] += marked
                checkpoint['nothing_found'] += nothing_found
                checkpoint['skipped'] += [list(pair) for pair in skipped]
                checkpoint['pending'].pop(0)
                checkpoint['retried'] = False
            elif attempt.state == 'cancelled' or _cancelling(coordinator, current):
                return _close(coordinator, current, 'cancelled', True)
            elif category in CALL_FAILURES:
                if not checkpoint['retried']:
                    checkpoint['retried'] = True
                elif len(ids) > 1:
                    _halve(checkpoint, ids)
                else:
                    _skip(checkpoint, ids, SKIP_NO_ANSWER)
            else:  # a provider or network error, a refusal: the run stops and can be resumed
                if unsent:
                    checkpoint['calls'] -= 1  # the gateway refused before sending the completion: the call is given back
                coordinator._save(current)
                return _finish(coordinator, current, 'failed', attempt.error)
            coordinator._save(current)


def _skip(checkpoint, ids, reason):
    checkpoint['skipped'].append([ids[0], reason])
    checkpoint['pending'].pop(0)
    checkpoint['retried'] = False
