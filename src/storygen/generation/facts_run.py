"""MEMORY-FACTS-S06: the queue run `memory_facts` reads the stable facts of scenes, one scene per call, in reading order.

On start the run takes a fresh plan (`facts_plan`), which must still match the plan the author saw, and keeps a checkpoint
(phase `reading`): the scenes still to ask, the calls bound, the cost and the running totals. Every call is counted in the
checkpoint before it is sent, so the run never makes more than `calls_bound` calls, after a resume or a restart too (the
mechanics of `extract_run`, whose helpers it imports).

- The request of a scene is built right before its call, so it already shows the facts this run saved for earlier scenes; a
  scene whose request cannot be built is skipped with the reason and no call.
- A rejected, empty, cut or damaged answer is asked again once, then the scene is skipped. Any other failure (provider,
  refusal, budget) stops the run `failed`; resuming asks the same scene again within the bound.
- A scene whose layer is already fresh (saved right before a crash, or by another run when this one reads the book) is not asked.
- A layer is saved only while the prose head is the one the request read; otherwise the answer stays in its attempt. Claims
  the scene's own memory already has are left out. Nothing but the layer is written.
- Cancel completes the run with a partial summary; pause leaves it `paused` with its checkpoint.
- #486: a scene skipped after its two answers names the category of the last one (`SKIP_REASONS`), and a run completed with
  scenes skipped during the run gets a warning (`skipped_warning`); the skips of the plan were shown in the preview."""
from pydantic import ValidationError

from ..characters.extract import SKIP_NO_ANSWER
from ..domain import RevisionConflict
from .entities_run import SKIP_BOUND
from .extract_run import (
    CALL_FAILURES, UNSENT_FAILURES, _Announced, _cancelling, _cost_nanos, _finish, _save_checkpoint, _unsent)
from .facts_context import NO_AUDITOR, build_facts_context, pass_effort, resolve_facts_model

STAGE = 'memory_facts'
RETRIED_FAILURES = CALL_FAILURES | {'broken_output', 'degenerate_output'}
PROSE_CHANGED = 'проза сцени змінилася під час виклику; відповідь збережено у спробі'
SCENE_GONE = 'сцену видалено'
LAYER_CONFLICT = 'твір змінювали під час збереження; відповідь збережено у спробі'
SKIP_OUTPUT_LIMIT = 'вичерпано ліміт відповіді (міркування моделі теж його витрачають)'
SKIP_PROTOCOL = 'відповідь не пройшла перевірку проходу'
SKIP_REASONS = {'output_limit': SKIP_OUTPUT_LIMIT, 'protocol': SKIP_PROTOCOL}
SKIPPED_WARNING = 'Доповнення пам’яті: сцен пропущено під час запуску — {skipped} із {total}'
SKIPPED_REASON = '{reason} — сцен: {count}'


def _start(repo, run) -> dict | str:
    """The checkpoint of a fresh plan, or the reason the run cannot start."""
    from ..authoring.blueprints import get_role_settings
    from .audit_cost import usd
    from .facts_plan import FACTS_PLAN_CHANGED, call_price, facts_plan
    plan = facts_plan(repo, run.story_id, run.request.scene_id)
    expected = run.request.memory_facts_plan_fingerprint
    if expected is not None and plan['plan_fingerprint'] != expected:
        return FACTS_PLAN_CHANGED
    if not plan['ready']:
        return plan['reason']
    settings = resolve_facts_model(get_role_settings(repo, run.story_id))
    if settings is None:
        return NO_AUDITOR
    per_call, _ = call_price(repo, settings)
    return {'phase': 'reading', 'pending': plan['scenes'], 'calls': 0, 'calls_bound': plan['calls_bound'], 'retried': False,
            'cost_nanos': 0, 'per_call_usd': None if per_call is None else usd(per_call), 'done': 0, 'facts': 0,
            'skipped': [[item['scene_id'], item['reason']] for item in plan['skipped']],
            'planned_skips': len(plan['skipped']), 'scenes': len(plan['scenes'])}


def publish(run, partial: bool, exhausted: bool = False) -> dict:
    """The phase `done` checkpoint with the summary of the scenes read so far. `exhausted`: the calls bound is spent, and
    the scenes still to ask are skipped with `SKIP_BOUND`; on cancel they are simply not asked."""
    from .audit_cost import usd
    checkpoint = run.checkpoint
    skipped = [list(pair) for pair in checkpoint['skipped']]
    if exhausted:
        skipped += [[scene_id, SKIP_BOUND] for scene_id in checkpoint['pending']]
    return {'phase': 'done', 'summary': {
        'scenes': checkpoint['done'], 'facts': checkpoint['facts'],
        'skipped': [{'scene_id': scene_id, 'reason': reason} for scene_id, reason in skipped],
        'partial': partial, 'calls': checkpoint['calls'], 'cost_usd': usd(checkpoint['cost_nanos'])}}


def skipped_warning(checkpoint: dict) -> list[str]:
    """The warning lines of a completed run: how many of its scenes were skipped during the run, then one line per reason in
    order of first appearance. None for a checkpoint made before #486: it cannot tell the skips of the plan apart."""
    if 'planned_skips' not in checkpoint:
        return []
    reasons = [reason for _, reason in checkpoint['skipped'][checkpoint['planned_skips']:]]
    if not reasons:
        return []
    counts = {reason: reasons.count(reason) for reason in reasons}
    return [SKIPPED_WARNING.format(skipped=len(reasons), total=checkpoint['scenes']),
            *(SKIPPED_REASON.format(reason=reason, count=count) for reason, count in counts.items())]


def _close(coordinator, run, state, partial, exhausted=False):
    from ..run_models import merge_warnings
    if exhausted:  # the scenes still to ask count as skipped during the run
        run.checkpoint['skipped'] += [[scene_id, SKIP_BOUND] for scene_id in run.checkpoint['pending']]
        run.checkpoint['pending'] = []
    lines = skipped_warning(run.checkpoint) if state == 'completed' else []
    run.checkpoint = publish(run, partial)
    if lines:
        run.warning = merge_warnings(run.warning, lines)
    _finish(coordinator, run, state)


def _active_scene(repo, scene_id):
    try:
        scene = repo.get_scene(scene_id)
    except KeyError:
        return None
    return None if scene.trashed_at else scene


def save_layer(repo, run_id: str, context, attempt) -> int | str:
    """The number of facts saved as the layer of the scene, or why it was not saved."""
    from ..memory.facts_models import FactsSettings, MemoryFacts
    from ..memory.facts_pass import pass_id
    from ..memory.journal import MemoryEvent
    from ..storage.memory_facts import journal_claims, publish_memory_facts
    prose_id = context.fragments['facts_prose_id']
    scene = _active_scene(repo, context.scene_id)
    if scene is None:
        return SCENE_GONE
    if scene.heads.get('prose') != prose_id:
        return PROSE_CHANGED
    view = repo.context_view(context.story_id)
    memory_id = scene.heads.get('memory')
    known = journal_claims(view, memory_id) if memory_id else frozenset()
    events = [MemoryEvent.model_validate(item) for item in attempt.context['memory_facts_events']]
    events = [event for event in events if event.claim_id not in known]
    provider = context.settings.provider
    facts = MemoryFacts(prose_version_id=prose_id, pass_id=pass_id(view.get_story(context.story_id).language), events=events,
                        settings=FactsSettings(provider=provider.provider, model=provider.model, effort=pass_effort(context.settings)))
    version = repo.save_version(context.story_id, scene.id, 'memory_facts', facts.model_dump_json(), [], source_run_id=run_id)
    for _ in range(2):
        try:
            story = publish_memory_facts(repo, context.story_id, scene.id, version.id, prose_id, repo.get_story(context.story_id).revision)
        except RevisionConflict:
            continue
        return PROSE_CHANGED if story is None else len(events)
    return LAYER_CONFLICT


def _read_already(repo, run, scene_id) -> int | None:
    """The facts of a fresh layer that makes the call needless, None when the scene is still to ask: the layer this run saved
    before its checkpoint was lost or, in a run over the book, one another run saved meanwhile (-1: not this run's)."""
    from ..storage.memory_facts import read_facts, scene_facts
    scene = _active_scene(repo, scene_id)
    if scene is None:
        return None
    view = repo.context_view(run.story_id)
    if not scene_facts(view, scene).fresh:
        return None
    version = view.peek_version(view.peek_story(run.story_id).memory_facts_heads[scene_id])
    if version.source_run_id == run.id:
        return len(read_facts(view, version.id).events)
    return -1 if run.request.scene_id is None else None


def _skip(checkpoint, reason):
    checkpoint['skipped'].append([checkpoint['pending'].pop(0), reason])
    checkpoint['retried'] = False


def execute(coordinator, run_id: str) -> None:
    from ..authoring.blueprints import get_role_settings
    from .stages import execute_stage
    repo = coordinator.repo
    with coordinator.condition:
        run = coordinator.get_run(run_id)
        fresh = (run.checkpoint or {}).get('phase') != 'reading'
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
            found = _read_already(repo, run, checkpoint['pending'][0])
            if found is not None:
                checkpoint['pending'].pop(0)
                checkpoint['retried'] = False
                if found >= 0:
                    checkpoint['done'] += 1
                    checkpoint['facts'] += found
                coordinator._save(run)
                continue
            if checkpoint['calls'] >= checkpoint['calls_bound']:  # the bound is spent; no resume would stay within it
                return _close(coordinator, run, 'completed', True, exhausted=True)
        scene_id = checkpoint['pending'][0]
        settings = resolve_facts_model(get_role_settings(repo, run.story_id))
        if settings is None:
            with coordinator.condition:
                return _finish(coordinator, coordinator.get_run(run_id), 'failed', NO_AUDITOR)
        built = SCENE_GONE if _active_scene(repo, scene_id) is None else build_facts_context(repo, scene_id, settings)
        if isinstance(built, str):  # no call is made for a scene whose request cannot be built now
            _skip(checkpoint, built)
            _save_checkpoint(coordinator, run_id, checkpoint)
            continue
        checkpoint['calls'] += 1  # counted before the call is sent: an interrupted call still spends the bound
        run = _save_checkpoint(coordinator, run_id, checkpoint)
        started_data = {'stage': STAGE, 'scene_id': scene_id, 'model': settings.provider.model,
                        'provider': settings.provider.provider, 'estimated_tokens': built.estimated_tokens, 'streaming': False}
        gateway = None
        try:
            gateway = _Announced(coordinator.gateway_factory(settings.provider),
                                 lambda: coordinator.event(run_id, 'stage_started', started_data))
            attempt = execute_stage(repo, scene_id, STAGE, built, gateway, coordinator.cancel_event, lambda _text: None, run_id,
                                    task_cursor=run.cursor)
        except ValidationError:
            raise
        except ValueError as exc:  # a budget refusal, a model policy block: shown as is; resuming asks the scene again
            if _unsent(exc, gateway):  # nothing was sent: the call is given back to the bound
                checkpoint['calls'] -= 1
            with coordinator.condition:
                current = coordinator.get_run(run_id)
                current.checkpoint = checkpoint
                if _cancelling(coordinator, current):
                    return _close(coordinator, current, 'cancelled', True)
                return _finish(coordinator, current, 'failed', str(exc))
        category = (attempt.context.get('memory_facts_failure') or {}).get('category')
        unsent = attempt.state == 'failed' and category in UNSENT_FAILURES
        if unsent:  # the gateway refused before sending the completion: it costs nothing and the call is given back
            checkpoint['calls'] -= 1
        else:
            checkpoint['cost_nanos'] += _cost_nanos(attempt, checkpoint['per_call_usd'])
        _save_checkpoint(coordinator, run_id, checkpoint)  # before the layer: a crash after it must not lose the cost
        saved = None
        if attempt.state == 'completed':  # the answer is paid: it is saved even while a cancel is pending
            saved = save_layer(repo, run_id, built, attempt)
        with coordinator.condition:
            current = coordinator.get_run(run_id)
            coordinator.event(run_id, 'stage_finished', {'attempt_id': attempt.id, 'state': attempt.state,
                                                         'usage': attempt.usage, 'finish_reason': attempt.finish_reason})
            current.checkpoint = checkpoint
            if isinstance(saved, str):
                _skip(checkpoint, saved)
            elif saved is not None:
                checkpoint['done'] += 1
                checkpoint['facts'] += saved
                checkpoint['pending'].pop(0)
                checkpoint['retried'] = False
            elif attempt.state == 'cancelled' or _cancelling(coordinator, current):
                return _close(coordinator, current, 'cancelled', True)
            elif category in RETRIED_FAILURES:
                if checkpoint['retried']:
                    _skip(checkpoint, SKIP_REASONS.get(category, SKIP_NO_ANSWER))
                else:
                    checkpoint['retried'] = True
            else:  # a provider or network error, a refusal: the run stops and can be resumed
                coordinator._save(current)
                return _finish(coordinator, current, 'failed', attempt.error)
            coordinator._save(current)
