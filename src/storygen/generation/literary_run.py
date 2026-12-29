"""LITERARY-EDITOR: the queue run `literary` — one call per scene, one for the whole book, or repeats without a model.

The checkpoint (phase `reading`) keeps the steps left (scene ids, then `book`), the versions, the executor and the start snapshot of
the preview and a result per step. A scene whose text is not that of the preview is not asked about. An unusable answer is asked once more
(`retried` — the first step left has spent that); a second one, or a scene the author changed meanwhile, is a line of the
summary; a provider, budget or policy failure stops the run, and a resume asks again. So does an answer cut at the output limit when
reasoning took at least half of it: the same request would most likely end the same way, so the author changes the role first."""
from pydantic import ValidationError

from ..domain import RevisionConflict
from .context import ContextOverflow
from .extract_run import _Announced, _cancelling, _finish, _save_checkpoint
from .literary_context import build_book_context, build_literary_context
from .literary_material import skip_reason, working_text
from .literary_output import REASONING_LIMIT, LiteraryResponse
from .literary_plan import BOOK, MODEL_CHANGED, SCENE_CHANGED, SERIES_CHANGED, executor_of, series_of, texts_of, versions_of
from .literary_review import apply_book, apply_repeats, apply_review, request_texts
from .literary_settings import NO_ROLE, literary_role

STAGE = 'literary'
ANSWER_FAILURES = frozenset({'protocol', 'empty_output', 'output_limit', 'degenerate_output', 'broken_output'})
NO_RETRY = ' Автоматичного повтору немає.'


class Stopped(Exception):
    """The run cannot go on now; the scene stays to be read."""


class Unusable(Exception):
    """The model answered, and the answer cannot be used."""


def publish(run) -> dict:
    return {'phase': 'done', 'pending': [], 'results': run.checkpoint['results']}


def _close(coordinator, run, state):
    if state == 'cancelled' and run.request.draft_chain is not None:  # DRAFT-CHAIN: closing the program is not «Стоп»
        from .draft_chain import state_after_close
        state = state_after_close(coordinator, run)
        if state == 'interrupted':  # the checkpoint keeps the step for «Продовжити вичитку»
            return _finish(coordinator, run, state)
    run.checkpoint = publish(run)
    _finish(coordinator, run, state)


def _unchanged(view, seen: dict[str, str], now: dict[str, str]) -> bool:
    """The texts are those of the preview: the same versions, or the drafts this run copied from them byte for byte."""
    return seen.keys() == now.keys() and all(
        version == seen[scene_id] or view.get_version(version).literary_copy_of == seen[scene_id] for scene_id, version in now.items())


def _settings(coordinator, run):
    if run.request.draft_chain is not None:
        from .draft_chain import step_refusal
        refusal = step_refusal(coordinator.repo, run, begun=bool(run.checkpoint['retried']))
        if refusal is not None:
            raise Stopped(refusal)
    settings = literary_role(coordinator.repo, run.story_id)
    if settings is None:
        raise Stopped(NO_ROLE)
    if executor_of(settings) != run.checkpoint['executor']:  # queued behind other work; the author agreed to another price
        raise Stopped(MODEL_CHANGED)
    return settings


def _same_series(run, story) -> None:
    """The snapshot refreshed behind other work changes what is read and its price; a run of an older version pinned none."""
    if 'series_start' in run.checkpoint and run.checkpoint['series_start'] != story.series_start_version_id:
        raise Stopped(SERIES_CHANGED)


def _reasoning_spent(usage: dict) -> bool:
    """Reasoning took at least half of a cut answer; False when the provider does not say."""
    details = usage.get('completion_tokens_details')
    reasoning, completion = details.get('reasoning_tokens') if isinstance(details, dict) else None, usage.get('completion_tokens')
    return type(reasoning) is int and type(completion) is int and reasoning > 0 and completion > 0 and 2 * reasoning >= completion


def _ask(coordinator, run, context) -> LiteraryResponse | None:
    """The answer of the model; None when the call was cancelled."""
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
        return None
    if attempt.state != 'completed':
        category = attempt.context['literary_failure']['category']
        if category == 'output_limit' and _reasoning_spent(attempt.usage):
            raise Stopped(REASONING_LIMIT)
        if category in ANSWER_FAILURES:
            raise Unusable(attempt.error)
        raise Stopped(attempt.error)
    return LiteraryResponse.model_validate(attempt.context['literary_response'])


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
    if with_model:
        _same_series(run, view.story)
    scene = next((item for item in view.list_scenes(run.story_id) if item.id == scene_id), None)
    source, seen = request.literary_source, run.checkpoint['versions']
    skipped = SCENE_CHANGED if scene is None else skip_reason(repo, view, scene, source)
    if skipped is None and request.draft_chain is not None:  # after the revisions above: a later change is a conflict
        from .draft_chain import review_refusal
        skipped = review_refusal(repo, run)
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
            answer = _ask(coordinator, run, context)
            if answer is None:
                return None
            texts = request_texts(view, texts_of(context))
            # The answer is paid, so it is written even while a cancel is pending.
            done = apply_review(repo, texts[-1], texts, answer.notes, scene_revision=scene.revision,
                                comments_revision=notes.revision if notes else 0, spread=request.scene_id is None)
    except RevisionConflict as error:
        return {**base, 'skipped': str(error)}
    return {**base, **_line(done), 'earlier_dropped': int(context.fragments['literary_dropped']) if context else 0,
            'series': series_of(context), 'created_draft': done.created_draft, 'version_id': done.version_id}


def _book_step(coordinator, run) -> dict | None:
    """The whole book as it is now: every scene is compared with this request when the notes are written."""
    repo = coordinator.repo
    settings = _settings(coordinator, run)
    overview = run.checkpoint['reading'] != 'book'
    base = {'step': 'book', 'scene_id': None}
    view = repo.context_view(run.story_id)
    _same_series(run, view.story)
    try:
        context = build_book_context(repo, run.story_id, settings, known=overview, view=view)
    except (ContextOverflow, ValueError) as error:
        return {**base, 'skipped': str(error)}
    answer = _ask(coordinator, run, context)
    if answer is None:
        return None
    done = apply_book(repo, run.story_id, request_texts(view, texts_of(context)), answer.notes, repeats=not overview)
    return {**base, **_line(done), 'series': series_of(context)}


def _step(coordinator, run, step) -> dict | None:
    """The result line of the step; None when the call was cancelled."""
    return _book_step(coordinator, run) if step == BOOK else _scene_step(coordinator, run, step)


def _unusable_line(step, failure: str, retried: bool) -> dict:
    line = {'step': 'book', 'scene_id': None} if step == BOOK else {'step': 'scene', 'scene_id': step}
    return {**line, 'skipped': failure.removesuffix(NO_RETRY), 'retried': True} if retried else {**line, 'skipped': failure}


def execute(coordinator, run_id: str) -> None:
    while True:
        with coordinator.condition:
            run = coordinator.get_run(run_id)
            if _cancelling(coordinator, run):
                return _close(coordinator, run, 'cancelled')
            if run.state in {'pause_requested', 'paused'} and (run.checkpoint['pending'] or run.request.draft_chain is None):
                return _finish(coordinator, run, 'paused')
            if not run.checkpoint['pending']:
                return _close(coordinator, run, 'completed')
        checkpoint = run.checkpoint
        step, retried = checkpoint['pending'][0], checkpoint.get('retried')  # None: queued by a version without the retry
        try:
            result = _step(coordinator, run, step)
        except Unusable as unusable:
            if retried is False:  # the step starts anew: a cancel, a pause, the model and the texts are checked again
                _save_checkpoint(coordinator, run_id, {**checkpoint, 'retried': True})
                continue
            result = _unusable_line(step, str(unusable), bool(retried))
        except Stopped as stopped:
            with coordinator.condition:
                current = coordinator.get_run(run_id)
                if _cancelling(coordinator, current):
                    return _close(coordinator, current, 'cancelled')
                return _finish(coordinator, current, 'failed', str(stopped))
        if result is None:
            with coordinator.condition:
                return _close(coordinator, coordinator.get_run(run_id), 'cancelled')
        checkpoint['pending'].pop(0)
        checkpoint['results'].append(result)
        if retried is not None:
            checkpoint['retried'] = False
        _save_checkpoint(coordinator, run_id, checkpoint)
