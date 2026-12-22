"""LITERARY-EDITOR: the queue run `literary` — one call per scene, its notes written as comments of the draft.

The checkpoint (phase `reading`) keeps the scenes to read, the versions and the executor of the preview and a result per scene. A scene
whose texts are not those of the preview is not asked about. An unusable answer, or a scene the author changed meanwhile,
is a line of the summary; a provider, budget or policy failure stops the run, and a resume asks the scene again."""
from pydantic import ValidationError

from ..domain import RevisionConflict
from .context import ContextOverflow
from .extract_run import _Announced, _cancelling, _finish, _save_checkpoint
from .literary_context import build_literary_context
from .literary_material import skip_reason
from .literary_output import LiteraryResponse
from .literary_plan import MODEL_CHANGED, SCENE_CHANGED, executor_of, texts_of
from .literary_review import apply_review, request_texts
from .literary_settings import NO_ROLE, literary_role

STAGE = 'literary'
ANSWER_FAILURES = frozenset({'protocol', 'empty_output', 'output_limit', 'degenerate_output', 'broken_output'})


class Stopped(Exception):
    """The run cannot go on now; the scene stays to be read."""


def publish(run) -> dict:
    return {'phase': 'done', 'pending': [], 'results': run.checkpoint['results']}


def _close(coordinator, run, state):
    run.checkpoint = publish(run)
    _finish(coordinator, run, state)


def _review(coordinator, run, scene_id) -> dict | None:
    """The result line of the scene; None when the call was cancelled."""
    from .stages import execute_stage
    repo = coordinator.repo
    settings = literary_role(repo, run.story_id)
    if settings is None:
        raise Stopped(NO_ROLE)
    if executor_of(settings) != run.checkpoint['executor']:  # queued behind other work; the author agreed to another price
        raise Stopped(MODEL_CHANGED)
    notes = repo.get_comment_set(scene_id)  # before the texts: a later save of the author makes the write a conflict
    view = repo.context_view(run.story_id)
    scene = next((item for item in view.list_scenes(run.story_id) if item.id == scene_id), None)
    source = run.request.literary_source
    skipped = SCENE_CHANGED if scene is None else skip_reason(repo, view, scene, source)
    if skipped is None:
        try:
            context = build_literary_context(repo, scene_id, settings, source=source, view=view)
        except (ContextOverflow, ValueError) as error:
            skipped = str(error)
        else:
            if texts_of(context) != run.checkpoint['texts'][scene_id]:
                skipped = SCENE_CHANGED
    if skipped is not None:
        return {'scene_id': scene_id, 'skipped': skipped}
    provider = settings.provider
    started = {'stage': STAGE, 'scene_id': scene_id, 'model': provider.model, 'provider': provider.provider,
               'estimated_tokens': context.estimated_tokens, 'streaming': False}
    try:
        gateway = _Announced(coordinator.gateway_factory(provider), lambda: coordinator.event(run.id, 'stage_started', started))
        attempt = execute_stage(repo, scene_id, STAGE, context, gateway, coordinator.cancel_event, lambda _text: None, run.id,
                                task_cursor=run.cursor)
    except ValidationError:
        raise
    except ValueError as error:  # a budget refusal or a model policy block
        raise Stopped(str(error)) from error
    coordinator.event(run.id, 'stage_finished', {'attempt_id': attempt.id, 'state': attempt.state, 'usage': attempt.usage,
                                                 'finish_reason': attempt.finish_reason})
    if attempt.state == 'cancelled':
        return None
    if attempt.state != 'completed':
        if attempt.context['literary_failure']['category'] in ANSWER_FAILURES:
            return {'scene_id': scene_id, 'skipped': attempt.error}
        raise Stopped(attempt.error)
    texts = request_texts(view, texts_of(context))
    answer = LiteraryResponse.model_validate(attempt.context['literary_response'])
    try:  # the answer is paid, so it is written even while a cancel is pending
        done = apply_review(repo, texts[-1], texts, answer.notes, scene_revision=scene.revision,
                            comments_revision=notes.revision if notes else 0)
    except RevisionConflict as error:
        return {'scene_id': scene_id, 'skipped': str(error)}
    return {'scene_id': scene_id, 'skipped': None, 'placed': done.placed, 'dropped': done.dropped,
            'earlier_dropped': int(context.fragments['literary_dropped']), 'created_draft': done.created_draft,
            'version_id': done.version_id, 'unplaced': [item.model_dump() for item in done.unplaced]}


def execute(coordinator, run_id: str) -> None:
    while True:
        with coordinator.condition:
            run = coordinator.get_run(run_id)
            if _cancelling(coordinator, run):
                return _close(coordinator, run, 'cancelled')
            if run.state in {'pause_requested', 'paused'}:
                return _finish(coordinator, run, 'paused')
            if not run.checkpoint['pending']:
                return _close(coordinator, run, 'completed')
        try:
            result = _review(coordinator, run, run.checkpoint['pending'][0])
        except Stopped as stopped:
            with coordinator.condition:
                current = coordinator.get_run(run_id)
                if _cancelling(coordinator, current):
                    return _close(coordinator, current, 'cancelled')
                return _finish(coordinator, current, 'failed', str(stopped))
        if result is None:
            with coordinator.condition:
                return _close(coordinator, coordinator.get_run(run_id), 'cancelled')
        checkpoint = run.checkpoint
        checkpoint['pending'].pop(0)
        checkpoint['results'].append(result)
        _save_checkpoint(coordinator, run_id, checkpoint)
