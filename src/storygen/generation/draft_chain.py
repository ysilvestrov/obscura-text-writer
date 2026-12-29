"""DRAFT-CHAIN: «Чернетка з вичиткою» — ordinary runs one after another: draft, stylist, literary editor, rewrite.

The worker calls `advance` after each run of a chain; it accepts the edits as the author would accept all of them and queues the
next run. The state is read from the runs and their events: the current run is the last one with the id of the chain, a
successor has `request_id = chain:after:{run id}`, so a run has one successor whatever is repeated. Everything here holds the
coordinator's lock, so «Стоп» falls either before a step is queued or on the queued one. Nothing goes on by itself after a restart."""
import logging

from pydantic import ValidationError

from ..domain import RevisionConflict, new_id
from ..run_models import CHAIN_STEPS, DraftChain, RunRequest
from .draft_chain_plan import ACTIVE, STEP_ROLES, agreed, chain_plan, continue_plan, executors_now

STOPPED, DONE = 'draft_chain_stopped', 'draft_chain_done'
TERMS_CHANGED = 'Модель, ліміт або ціну змінено після вашої згоди'
TEXT_CHANGED = 'Текст сцени змінено; ланцюжок зупинено'
NOTES_ADDED = 'До чернетки додано коментарі чи вказівку; ланцюжок зупинено, щоб їх не втратити'
OUTSIDE = 'Результат не застосовано, бо сцену змінено поза ланцюжком; перегляньте його звичайними кнопками'
NOT_EDITED = 'Ліміт проходів вичерпано, а Стиліст не завершив жодного; ланцюжок зупинено'
UNEXPECTED = 'Не вдалося перейти до наступного кроку'
PAUSED = 'Призупинено автором'
INTERRUPTED = 'Попередню сесію перервано між кроками'
CLOSED = 'Obscura закрито під час кроку; продовжте вичитку'
CANNOT_CONTINUE = 'Цю чернетку з вичиткою не можна продовжити'
CONTINUE_INSTEAD = 'Цей запуск — крок чернетки з вичиткою; скористайтеся дією «Продовжити вичитку»'
PLAN_CHANGED = 'Моделі, ціна або стан сцени змінилися після перегляду; перегляньте план знову'
OTHER_REQUEST = 'request_id уже використано для іншого запиту'


class Stop(Exception):
    def __init__(self, reason: str, final: bool = False):
        super().__init__(reason)
        self.reason, self.final = reason, final


# --- the state of a chain, read from its runs and events


def chain_runs(repo, run) -> list:
    """The runs of the chain in the order they were queued."""
    return [item for item in repo.list_runs(run.story_id)
            if item.request.draft_chain is not None and item.request.draft_chain.id == run.request.draft_chain.id]


def _step(run) -> str:
    return run.request.draft_chain.step


def _last_event(repo, run):
    """The last word of the chain on this run: a stop or the end; None while it has none."""
    events = repo.list_run_events(run.id, types=(STOPPED, DONE))
    return events[-1] if events else None


def _asked(repo, run, state: str) -> bool:
    """The author asked this run for a `pause_requested` or `cancellation_requested` since it was last queued; the end of a step
    may have written another state over the request."""
    states = [event.data['state'] for event in repo.list_run_events(run.id, types=('state',))]
    return state in states[len(states) - states[::-1].index('queued') if 'queued' in states else 0:]


def _closed(repo, run) -> bool:
    """Nothing may follow: the chain ended, or was stopped for good."""
    if run.state in {'cancelled', 'alternative'}:
        return True
    return _ended(repo, run)


def _ended(repo, run) -> bool:
    return any(event.type == DONE or event.data['final'] for event in repo.list_run_events(run.id, types=(STOPPED, DONE)))


def _successor(repo, run):
    return repo.find_run_by_request_id(f'chain:after:{run.id}')


def _replaced(repo, run) -> bool:
    """A later chain was started in the same scene."""
    runs = [item for item in repo.list_runs(run.story_id)
            if item.request.draft_chain is not None and item.request.scene_id == run.request.scene_id]
    return bool(runs) and runs[-1].request.draft_chain.id != run.request.draft_chain.id


def can_continue(coordinator, run) -> bool:
    repo = coordinator.repo
    return (run.request.draft_chain is not None and run.state not in ACTIVE and coordinator.active_id != run.id and not _closed(repo, run)
            and _successor(repo, run) is None and not _replaced(repo, run))


def story_chain_active(coordinator, story_id: str) -> bool:
    return any(run.request.draft_chain is not None and (run.state in ACTIVE or run.id == coordinator.active_id)
               for run in coordinator.list_runs(story_id))


def unfinished_in_scene(coordinator, story_id: str, scene_id: str) -> bool:
    return any(run.request.scene_id == scene_id and can_continue(coordinator, run) for run in coordinator.list_runs(story_id))


def next_move(run) -> tuple[str, list[str]]:
    """How a stopped chain goes on, and the steps that may still call a model: `resume` this run, `retry` a skipped review by
    a new run, or `advance` past a finished one."""
    step = _step(run)
    index = CHAIN_STEPS.index(step)
    waits = run.state == 'needs_review' and (step == 'draft' or step == 'edit' and not (run.editor_loop or {}).get('proposal_attempt_id'))
    if run.state in {'failed', 'interrupted', 'paused'} or waits:
        return 'resume', list(CHAIN_STEPS[index:])
    if step == 'literary':
        result = run.checkpoint['results'][0]
        if result['skipped']:
            return 'retry', ['literary', 'rewrite']
        if not _notes_of(result):
            return 'advance', []
    return 'advance', list(CHAIN_STEPS[index + 1:])


def chain_state(coordinator, run) -> dict | None:
    """The `chain` block of the run for the page."""
    if run.request.draft_chain is None:
        return None
    with coordinator.condition:  # never in the middle of a transition
        return _state(coordinator, coordinator.get_run(run.id))


def _state(coordinator, run) -> dict:
    repo = coordinator.repo
    following = _successor(repo, run)
    state = {'step': CHAIN_STEPS.index(_step(run)) + 1, 'total': len(CHAIN_STEPS), 'next_run_id': following.id if following else None,
             'stopped': None, 'can_continue': False, 'done': None}
    if following is not None or run.state in ACTIVE or coordinator.active_id == run.id:
        return state
    event = _last_event(repo, run)
    if event is not None and event.type == DONE:
        return {**state, 'done': event.data}
    state['can_continue'] = can_continue(coordinator, run)
    reason = event.data['reason'] if event is not None else run.error or (None if run.state in {'cancelled', 'paused'} else INTERRUPTED)
    return {**state, 'stopped': {'step': _step(run), 'reason': reason, 'final': not state['can_continue']}}


def auto_accepted(repo, story_id: str, scene_id: str) -> list[str]:
    """The versions a chain accepted without the author, for the history of the scene."""
    return [decision['result_version_id'] for key in ('copyedit_decisions', 'rewrite_decisions')
            for attempt in repo.list_attempts(story_id, scene_id=scene_id, context_key=key)
            for decision in attempt.context[key] if decision.get('mode') == 'auto']


# --- the steps


def advance(coordinator, run_id: str, by_author: bool = False) -> None:
    """Goes from a finished run of a chain to its next step, or records why not; never raises. `by_author` —
    «Продовжити вичитку»: an earlier pause is over, and a review that was skipped is asked for once more."""
    with coordinator.condition:
        repo = coordinator.repo
        run = coordinator.get_run(run_id)
        if (run.request.draft_chain is None or coordinator.shutdown.is_set() or run.state not in {'completed', 'needs_review', 'alternative'}
                or _successor(repo, run) is not None or _ended(repo, run)):
            return
        try:
            _next(coordinator, run, by_author)
        except Stop as stop:
            _record_stop(coordinator, run, stop.reason, stop.final)
        except (ValidationError, KeyError, OSError):
            logging.getLogger(__name__).exception('Не вдалося перейти до наступного кроку після запуску %s', run_id)
            _record_stop(coordinator, run, UNEXPECTED, False)
        except ValueError as error:  # a refusal of the queue, of the budget or of the acceptance
            _record_stop(coordinator, run, str(error), False)
        except Exception:
            logging.getLogger(__name__).exception('Не вдалося перейти до наступного кроку після запуску %s', run_id)
            _record_stop(coordinator, run, UNEXPECTED, False)


def _record_stop(coordinator, run, reason: str, final: bool) -> None:
    coordinator.event(run.id, STOPPED, {'step': _step(run), 'reason': reason, 'final': final})


def _next(coordinator, run, by_author: bool) -> None:
    if run.state == 'alternative':
        raise Stop(OUTSIDE, final=True)
    {'draft': _after_draft, 'edit': _after_edit, 'literary': _after_literary, 'rewrite': _after_rewrite}[_step(run)](coordinator, run, by_author)


def _enqueue(coordinator, run, step: str, by_author: bool, **fields) -> None:
    repo, request = coordinator.repo, run.request
    if not by_author and _asked(repo, run, 'pause_requested'):
        raise Stop(PAUSED)
    if not agreed(run.chain_executors, executors_now(repo, repo.context_view(run.story_id), request.scene_id), STEP_ROLES[step]):
        raise Stop(TERMS_CHANGED)
    coordinator.enqueue(RunRequest(story_id=run.story_id, scene_id=request.scene_id, draft_chain=DraftChain(id=request.draft_chain.id, step=step), **fields),
                        f'chain:after:{run.id}', chain_executors=run.chain_executors)


def _draft_result(repo, run) -> str | None:
    return next((a.result_version_id for a in reversed(repo.list_attempts(run.story_id, run.id)) if a.stage == 'draft' and a.state == 'completed'), None)


def _after_draft(coordinator, run, by_author) -> None:
    repo = coordinator.repo
    if run.state == 'needs_review':
        raise Stop(run.error or UNEXPECTED)
    version_id = _draft_result(repo, run)
    if version_id is None or repo.get_scene(run.request.scene_id).heads.get('draft') != version_id:
        raise Stop(TEXT_CHANGED, final=True)
    # Pinned: over an old prose of the scene the loop would read that prose.
    _enqueue(coordinator, run, 'edit', by_author, mode='edit_loop', edit_workflow='loop', editor_source_head='draft', editor_source_version_id=version_id,
             edit_pass_limit=run.chain_executors['editor']['edit_pass_limit'])


def _edited_prose(repo, edit_run) -> str:
    """The prose the stylist left; every pass may have been cut short, and then there is none."""
    loop = edit_run.editor_loop or {}
    if loop.get('proposal_attempt_id'):
        decisions = repo.get_attempt(loop['proposal_attempt_id']).context.get('copyedit_decisions', [])
        if not decisions:
            raise Stop(UNEXPECTED)
        return decisions[-1]['result_version_id']
    if not loop.get('no_change_prose_version_id'):
        raise Stop(NOT_EDITED, final=True)
    return loop['no_change_prose_version_id']


def _raw_draft(repo, edit_run) -> str:
    """The draft of the first step, still the head and without notes of the author, which a new draft would leave behind."""
    raw = edit_run.request.editor_source_version_id
    if repo.get_scene(edit_run.request.scene_id).heads.get('draft') != raw:
        raise Stop(TEXT_CHANGED, final=True)
    notes = repo.get_comment_set(edit_run.request.scene_id)
    if notes is not None and notes.source_version_id == raw and (notes.general.strip() or notes.comments):
        raise Stop(NOTES_ADDED)
    return raw


def _as_edited(repo, edit_run) -> None:
    """The scene is as the stylist left it: nothing of the author would be written over by the review."""
    prose, heads = _edited_prose(repo, edit_run), repo.get_scene(edit_run.request.scene_id).heads
    if heads.get('prose') != prose:
        raise Stop(TEXT_CHANGED, final=True)
    # A review whose process went away after its notes were written left a copy of the prose; it may be asked again.
    if heads.get('draft') is None or repo.get_version(heads['draft']).literary_copy_of != prose:
        _raw_draft(repo, edit_run)


def review_refusal(repo, run) -> str | None:
    """Why the literary editor must not read and write the scene now; asked when its step begins, not only when it is queued."""
    try:
        _as_edited(repo, _last_of(repo, run, 'edit'))
    except Stop as stop:
        return stop.reason
    return None


def draft_changed(repo, run) -> bool:
    """The draft is not the one the author agreed to replace."""
    return repo.get_scene(run.request.scene_id).heads.get('draft') != run.chain_executors['scene']['draft']


def step_refusal(repo, run, begun: bool = False) -> str | None:
    """Why the step must not call its model now; the run may have waited behind other work. A step under way (`begun`) keeps the
    rates it began with, and never another model."""
    if not agreed(run.chain_executors, executors_now(repo, repo.context_view(run.story_id), run.request.scene_id), STEP_ROLES[_step(run)], rates=not begun):
        return TERMS_CHANGED
    if _step(run) == 'draft' and draft_changed(repo, run):
        return TEXT_CHANGED
    if _step(run) == 'edit' and not begun and not run.editor_loop:
        # Its edits take the place of the prose the author agreed to replace, and of no later one.
        if repo.get_scene(run.request.scene_id).heads.get('prose') != run.chain_executors['scene']['prose']:
            return TEXT_CHANGED
    return None


def _consent(repo, view, scene_id: str) -> dict:
    """What the author agrees to: the models with their limits and rates, and the texts of the scene the chain may replace."""
    heads = repo.get_scene(scene_id).heads
    return {**executors_now(repo, view, scene_id), 'scene': {kind: heads.get(kind) for kind in ('draft', 'prose')}}


def state_after_close(coordinator, run) -> str:
    """Closing the program stops the call as «Стоп» does, and «Стоп» is final: a run nobody cancelled keeps its place in the
    chain — what its last call left, or `interrupted`."""
    repo = coordinator.repo
    if not coordinator.shutdown.is_set() or _asked(repo, run, 'cancellation_requested'):
        return 'cancelled'
    step = _step(run)
    if step == 'edit' and (run.editor_loop or {}).get('proposal_attempt_id'):
        return 'needs_review'
    if step == 'literary' and not run.checkpoint['pending'] or step == 'draft' and run.cursor >= len(run.tasks):
        return 'completed'
    if step == 'rewrite':
        attempts = repo.list_attempts(run.story_id, run.id)
        if attempts and attempts[-1].state in {'needs_review', 'completed'}:
            return attempts[-1].state
    return 'interrupted'


def _after_edit(coordinator, run, by_author) -> None:
    repo, scene_id = coordinator.repo, run.request.scene_id
    if run.state == 'needs_review':
        from .copyedit_review import copyedit_preview, select_copyedits
        attempt_id = (run.editor_loop or {}).get('proposal_attempt_id')
        if attempt_id is None:
            raise Stop(run.error or UNEXPECTED)
        _raw_draft(repo, run)  # before the acceptance: nothing is written over a scene the author went on with
        offer = copyedit_preview(repo, scene_id, attempt_id)
        if not offer['can_apply']:
            raise Stop(offer['reason'])
        select_copyedits(repo, scene_id, attempt_id, list(range(len(offer['edits']))), offer['expected_revision'], offer['proposal_fingerprint'], mode='auto')
        run = coordinator.get_run(run.id)
    _review(coordinator, run, run, by_author)


def _review(coordinator, run, edit_run, by_author: bool) -> None:
    """Queues the literary editor after `run` over the text the stylist left."""
    from .literary_plan import literary_plan
    repo, scene_id = coordinator.repo, run.request.scene_id
    _as_edited(repo, edit_run)
    plan = literary_plan(repo, run.story_id, scene_id, 'prose')
    if plan['reason']:
        raise Stop(plan['reason'])
    # The author agreed to the bound of the chain, not to this plan: `draft_chain` in the request says so.
    _enqueue(coordinator, run, 'literary', by_author, mode='literary', literary_source='prose', literary_plan_fingerprint=plan['plan_fingerprint'])


def _notes_of(result: dict) -> int:
    return result.get('placed', 0) + result.get('repeats', 0)


def _last_of(repo, run, step: str):
    return next(item for item in reversed(chain_runs(repo, run)) if _step(item) == step)


def _after_literary(coordinator, run, by_author) -> None:
    from ..authoring.comments import comment_fingerprint
    repo, scene_id = coordinator.repo, run.request.scene_id
    result = run.checkpoint['results'][0]
    if result['skipped']:
        _as_edited(repo, _last_of(repo, run, 'edit'))  # a scene the author went on with ends the chain
        if by_author:
            return _review(coordinator, run, _last_of(repo, run, 'edit'), by_author)
        raise Stop(result['skipped'])
    if not _notes_of(result):
        return _finish(coordinator, run, _publish_edited(repo, _last_of(repo, run, 'edit')))
    head, notes = repo.get_scene(scene_id).heads.get('draft'), repo.get_comment_set(scene_id)
    if head != result['version_id'] or notes is None or notes.source_version_id != head:
        raise Stop(TEXT_CHANGED, final=True)
    _enqueue(coordinator, run, 'rewrite', by_author, mode='rewrite', source_version_id=head, comment_set_id=notes.id,
             comment_fingerprint=comment_fingerprint(notes, repo.get_version(head)))


def _publish_edited(repo, edit_run) -> str:
    """Without notes nobody writes the draft again, so it takes the text of the prose; the version that is the draft then."""
    from ..authoring.comments import CommentPayload
    from ..storage.comment_store import LiteraryWrite
    version_id = _edited_prose(repo, edit_run)
    scene = repo.get_scene(edit_run.request.scene_id)
    if scene.heads.get('prose') != version_id:
        raise Stop(TEXT_CHANGED, final=True)
    draft, source = repo.get_version(scene.heads['draft']), repo.get_version(version_id)
    if draft.literary_copy_of == version_id:  # copied before the process went away
        return draft.id
    _raw_draft(repo, edit_run)
    text = repo.read_text(source.id)
    if draft.content_format == source.content_format and repo.read_text(draft.id) == text:
        return draft.id
    notes = repo.get_comment_set(scene.id)
    saved = repo.save_draft_with_comments(scene.id, text, source.content_format, scene.revision, notes.revision if notes else 0,
                                          CommentPayload(general='', comments=[]), expected_source_version_id=draft.id,
                                          literary=LiteraryWrite(copy_of=source.id))
    return saved['version'].id


def _after_rewrite(coordinator, run, by_author) -> None:
    from .rewrite_review import apply_selection, rewrite_preview
    repo, scene_id = coordinator.repo, run.request.scene_id
    attempts = repo.list_attempts(run.story_id, run.id)
    if run.state == 'needs_review':
        attempt = next(a for a in reversed(attempts) if a.context.get('rewrite_proposal'))
        offer = rewrite_preview(repo, scene_id, attempt.id)
        if not offer['can_apply']:
            raise Stop(offer['reason'])
        apply_selection(repo, scene_id, attempt.id, list(range(len(offer['edits']))), offer['expected_revision'], offer['proposal_fingerprint'],
                        offer['expected_comments_revision'], auto=True)
        return _finish(coordinator, run, repo.get_scene(scene_id).heads['draft'])
    decisions = [decision for a in attempts for decision in a.context.get('rewrite_decisions', [])]
    if decisions:  # accepted before the process went away; the author may have gone on with the draft since
        return _finish(coordinator, run, decisions[-1]['result_version_id'] or run.request.source_version_id)
    head = repo.get_scene(scene_id).heads.get('draft')
    if any(a.context.get('rewrite_no_changes') for a in attempts):
        # The rewrite saved nothing, so it did not compare its sources with the scene.
        notes = repo.get_comment_set(scene_id)
        if head != run.request.source_version_id or notes is None or notes.id != run.request.comment_set_id:
            raise Stop(TEXT_CHANGED, final=True)
    _finish(coordinator, run, head)


def _finish(coordinator, run, version_id: str) -> None:
    result = _last_of(coordinator.repo, run, 'literary').checkpoint['results'][0]
    coordinator.event(run.id, DONE, {'version_id': version_id, 'notes': _notes_of(result), 'unplaced': result.get('unplaced', [])})


# --- start, stop, continue


def start(coordinator, scene_id: str, request_id: str, plan_fingerprint: str):
    from ..run_models import CHAIN_INTERNAL
    if request_id.startswith('chain:'):
        raise ValueError(CHAIN_INTERNAL)
    with coordinator.condition:
        repo = coordinator.repo
        existing = repo.find_run_by_request_id(request_id)
        if existing is not None:
            if existing.request.draft_chain is None or existing.request.scene_id != scene_id:
                raise RevisionConflict(OTHER_REQUEST)
            return existing
        plan = _agreed_plan(chain_plan(coordinator, scene_id), plan_fingerprint)
        view = repo.context_view(repo.active_scene_story_id(scene_id))
        return coordinator.enqueue(RunRequest(story_id=view.story.id, scene_id=plan['scene_id'], mode='stage', stage='draft',
                                              draft_chain=DraftChain(id=new_id(), step='draft')),
                                   request_id, chain_executors=_consent(repo, view, scene_id))


def _agreed_plan(plan: dict, fingerprint: str) -> dict:
    if not plan['ready']:
        raise ValueError(plan['reason'])
    if plan['plan_fingerprint'] != fingerprint:
        raise RevisionConflict(PLAN_CHANGED)
    return plan


def stop_between_steps(coordinator, run) -> None:
    """«Стоп» on a chain that has no run to cancel now; the caller holds the lock."""
    if not _closed(coordinator.repo, run):
        _record_stop(coordinator, run, 'Зупинено автором', True)


def continue_chain(coordinator, run_id: str, plan_fingerprint: str):
    """The run that goes on: the resumed one or a new successor; the same run when the next step was refused."""
    with coordinator.condition:
        repo = coordinator.repo
        _agreed_plan(continue_plan(coordinator, run_id), plan_fingerprint)
        run = coordinator.get_run(run_id)
        move, _ = next_move(run)
        run.chain_executors = _consent(repo, repo.context_view(run.story_id), run.request.scene_id)
        repo.save_run(run)
        if move == 'resume':
            return coordinator.resume(run_id, repeat_interrupted=True, chain=True)
        advance(coordinator, run_id, by_author=True)
        return _successor(repo, run) or coordinator.get_run(run_id)
