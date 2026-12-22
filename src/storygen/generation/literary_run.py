"""LITERARY-EDITOR: the queue run `literary` — one call per scene, one for the whole book, or repeats without a model.

The checkpoint (phase `reading`) keeps the steps left (scene ids, then `book`), the versions and the executor of the preview and
a result per step. A scene whose text is not that of the preview is not asked about. An unusable answer, or a scene the author
changed meanwhile, is a line of the summary; a provider, budget or policy failure stops the run, and a resume asks again."""
from pydantic import ValidationError

from ..domain import RevisionConflict
from .context import ContextOverflow
from .extract_run import _Announced, _cancelling, _finish, _save_checkpoint
from .literary_context import build_book_context, build_literary_context
from .literary_material import skip_reason, working_text
from .literary_output import LiteraryResponse
from .literary_plan import BOOK, MODEL_CHANGED, SCENE_CHANGED, executor_of, texts_of, versions_of
from .literary_review import apply_book, apply_repeats, apply_review, request_texts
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


def _unchanged(view, seen: dict[str, str], now: dict[str, str]) -> bool:
    """The texts are those of the preview: the same versions, or the drafts this run copied from them byte for byte."""
    return seen.keys() == now.keys() and all(
        version == seen[scene_id] or view.get_version(version).literary_copy_of == seen[scene_id] for scene_id, version in now.items())


def _settings(coordinator, run):
    settings = literary_role(coordinator.repo, run.story_id)
    if settings is None:
        raise Stopped(NO_ROLE)
    if executor_of(settings) != run.checkpoint['executor']:  # queued behind other work; the author agreed to another price
        raise Stopped(MODEL_CHANGED)
    return settings


def _ask(coordinator, run, context) -> tuple[LiteraryResponse | None, str | None]:
    """(answer, None), or (None, why it cannot be used); (None, None) when the call was cancelled."""
    from .stages import execute_stage
    provider = context.settings.provider
    started = {'stage': STAGE, 'scene_id': context.scene_id, 'model': provider.model, 'provider': provider.provider,
               'estimated_tokens': context.estimated_tokens, 'streaming': False}
    try:
        gateway = _Announced(coordinator.gateway_factory(provider), lambda: coordinator.event(run.id, 'stage_started', started))
        attempt = execute_stage(coordinator.repo, context.scene_id, STAGE, context, gateway, coordinator.cancel_event, lambda _text: None,
                                run.id, task_cursor=run.cursor)
    except ValidationError:
        raise
    except ValueError as error:  # a budget refusal or a model policy block
        raise Stopped(str(error)) from error
    coordinator.event(run.id, 'stage_finished', {'attempt_id': attempt.id, 'state': attempt.state, 'usage': attempt.usage,
                                                 'finish_reason': attempt.finish_reason})
    if attempt.state == 'cancelled':
        return None, None
    if attempt.state != 'completed':
        if attempt.context['literary_failure']['category'] in ANSWER_FAILURES:
            return None, attempt.error
        raise Stopped(attempt.error)
    return LiteraryResponse.model_validate(attempt.context['literary_response']), None


def _line(done) -> dict:
    return {'skipped': None, 'placed': done.placed, 'dropped': done.dropped, 'repeats': done.repeats, 'repeats_dropped': done.repeats_dropped,
            'unplaced': [item.model_dump() for item in done.unplaced], 'scenes': done.scenes}


def _scene_step(coordinator, run, scene_id) -> dict | None:
    repo, request = coordinator.repo, run.request
    with_model = request.literary_scope == 'all'
    settings = _settings(coordinator, run) if with_model else None
    base = {'step': 'scene', 'scene_id': scene_id}
    try:
        notes = repo.get_comment_set(scene_id)  # before the texts: a later save of the author makes the write a conflict
    except KeyError:  # in the trash since the preview
        return {**base, 'skipped': SCENE_CHANGED}
    view = repo.context_view(run.story_id)
    scene = next((item for item in view.list_scenes(run.story_id) if item.id == scene_id), None)
    source, seen = request.literary_source, run.checkpoint['versions']
    skipped = SCENE_CHANGED if scene is None else skip_reason(repo, view, scene, source)
    context = None
    if skipped is None and with_model:
        try:
            context = build_literary_context(repo, scene_id, settings, source=source, view=view)
        except (ContextOverflow, ValueError) as error:
            skipped = str(error)
    if skipped is None:
        # One scene was agreed on with everything it reads; over the book the author goes on working with the other scenes.
        now = versions_of(context) if context is not None and request.scene_id else {scene_id: working_text(view, scene, source).version_id}
        if not _unchanged(view, seen if request.scene_id else {scene_id: seen[scene_id]}, now):
            skipped = SCENE_CHANGED
    if skipped is not None:
        return {**base, 'skipped': skipped}
    try:
        if context is None:
            done = apply_repeats(repo, run.story_id, scene_id, source)
        else:
            answer, failure = _ask(coordinator, run, context)
            if answer is None:
                return {**base, 'skipped': failure} if failure else None
            texts = request_texts(view, texts_of(context))
            # The answer is paid, so it is written even while a cancel is pending.
            done = apply_review(repo, texts[-1], texts, answer.notes, scene_revision=scene.revision,
                                comments_revision=notes.revision if notes else 0, spread=request.scene_id is None)
    except RevisionConflict as error:
        return {**base, 'skipped': str(error)}
    return {**base, **_line(done), 'earlier_dropped': int(context.fragments['literary_dropped']) if context else 0,
            'created_draft': done.created_draft, 'version_id': done.version_id}


def _book_step(coordinator, run) -> dict | None:
    """The whole book as it is now: every scene is compared with this request when the notes are written."""
    repo = coordinator.repo
    settings = _settings(coordinator, run)
    overview = run.checkpoint['reading'] != 'book'
    base = {'step': 'book', 'scene_id': None}
    view = repo.context_view(run.story_id)
    try:
        context = build_book_context(repo, run.story_id, settings, known=overview, view=view)
    except (ContextOverflow, ValueError) as error:
        return {**base, 'skipped': str(error)}
    answer, failure = _ask(coordinator, run, context)
    if answer is None:
        return {**base, 'skipped': failure} if failure else None
    done = apply_book(repo, run.story_id, request_texts(view, texts_of(context)), answer.notes, repeats=not overview)
    return {**base, **_line(done)}


def _step(coordinator, run, step) -> dict | None:
    """The result line of the step; None when the call was cancelled."""
    return _book_step(coordinator, run) if step == BOOK else _scene_step(coordinator, run, step)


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
            result = _step(coordinator, run, run.checkpoint['pending'][0])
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
