"""ONBOARDING-WIZARD (spec 2026-12-05 §6): the wizard record and the state the `/welcome` page renders.

The step and the next action of step 6 are derived from facts — the route, the key, the wizard's book, its runs, cards,
ages, consent and the memory of the first chapters — so a wizard closed mid-way reopens where the book really is. The
saved record is only a hint (the first steps) and the ids of the wizard's book and runs."""
import logging
from typing import Literal

from .. import build_edition
from ..authoring.blueprints import get_role_settings
from ..characters.extract_accept import current_proposal
from ..domain import DomainModel
from ..generation.memory_build import current_memory_count, memory_build_target
from ..providers.secrets import key_source
from ..storage.scene_cast import view_cards
from .ages import range_ages
from .bundles import KEY_ENV
from .consent import consent_missing, consent_models
from .estimate import expected_usd, extract_calls
from .first_scenes import first_scenes
from .route import RouteKind, readable_route

STEPS = ('way', 'claude', 'codex', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result')
NEXT = ('consent', 'wait', 'topup', 'resume', 'review', 'extract', 'ages', 'build', 'chat', 'done')
ACTIVE = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})
STOPPED = frozenset({'paused', 'failed', 'interrupted', 'needs_review', 'alternative'})  # every state resume accepts
STORY_ABSENT = 'Твір майстра не знайдено або він у кошику'
UNRATED = 'Задайте віковий рейтинг твору'
NO_SCENES = 'У творі немає сцен для обробки'
RUN_FOREIGN = 'Запуск не належить твору майстра'


class WizardRecord(DomainModel):
    revision: int = 0
    step: Literal['way', 'claude', 'codex', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result'] | None = None
    route_kind: RouteKind | None = None
    story_id: str | None = None
    extract_run_id: str | None = None
    memory_run_id: str | None = None
    dismissed_at: str | None = None  # ISO time, as the other app_settings stamps (domain.now)


def load_record(repo) -> WizardRecord:
    raw = repo.onboarding('state_get')
    try:
        return WizardRecord.model_validate(raw) if raw else WizardRecord()
    except ValueError:  # an unreadable record is no record: the facts still give the step
        logging.getLogger(__name__).warning('Запис майстра не прочитано; майстер починає з фактів')
        return WizardRecord(revision=raw.get('revision', 0) if isinstance(raw, dict) else 0)


def save_record(repo, record: WizardRecord, expected_revision: int | None) -> WizardRecord:
    payload = record.model_dump(mode='json', exclude={'revision'})
    return WizardRecord.model_validate(repo.onboarding('state_put', record=payload, expected_revision=expected_revision or 0))


def _active_story(repo, story_id):
    if not story_id:
        return None
    try:
        story = repo.get_story(story_id)
    except KeyError:
        return None
    return story  # get_story refuses a trashed story (KeyError)


def wizard_story(repo, record: WizardRecord):
    """The wizard's book when it is still an active story, else None."""
    return _active_story(repo, record.story_id)


def prune_record(repo, record: WizardRecord) -> WizardRecord:
    """A wizard book trashed or deleted since it was stored is dropped with its runs, so a PUT that never names it is not
    refused for it (final review I-3); a PUT that names a dead book is still refused by `check_record`."""
    if record.story_id and _active_story(repo, record.story_id) is None:
        return record.model_copy(update={'story_id': None, 'extract_run_id': None, 'memory_run_id': None})
    return record


def check_record(repo, record: WizardRecord) -> None:
    """The ids a PUT may store: the wizard's book is an active story, its runs belong to that book."""
    story = _active_story(repo, record.story_id) if record.story_id else None
    if record.story_id and story is None:
        raise ValueError(STORY_ABSENT)
    for run_id in (record.extract_run_id, record.memory_run_id):
        if run_id is None:
            continue
        run = _run(repo, run_id)
        if run is None or story is None or run.story_id != story.id:
            raise ValueError(RUN_FOREIGN)


def entry(repo) -> Literal['welcome', 'invite'] | None:
    """Library entry: the wizard page for a fresh install, an invite for an install with books, nothing otherwise."""
    if load_record(repo).dismissed_at is not None or readable_route(repo) is not None:
        return None
    return 'invite' if any(not story.trashed_at for story in repo.list_stories()) else 'welcome'


def _run(repo, run_id):
    if not run_id:
        return None
    try:
        return repo.get_run(run_id)
    except KeyError:
        return None


def quota_stopped(repo, run) -> bool:
    """The run's last attempt failed on the provider's quota or balance (402; `evaluation.failures.api_failure`)."""
    attempts = repo.list_attempts(run.story_id, run.id)
    failure = attempts[-1].context.get('generation_failure') if attempts else None
    return isinstance(failure, dict) and failure.get('category') == 'quota'


def _latest_run(repo, story_id, mode, *, searches_only=False):
    """The book's newest run of `mode` from the run table (final review I-4): a run whose id the record never stored —
    the window closed before the PUT, a 409, a start from the workspace — still counts. The record's run ids stay
    the page's own memo; the facts never depend on them. LOCATION-ENTRIES §5: a pass over places is a `character_extract`
    run too, but not the wizard's character search: it proposes no cards, so a finished or stopped one is left out. An
    active one counts, because the queue refuses a second search while it runs (`EXTRACT_RUNNING`) and the wizard
    waits. `searches_only` leaves out every pass over places (the accepted search of the rest)."""
    from ..characters.extract_plan import request_scope
    runs = [run for run in repo.list_runs(story_id) if run.request.mode == mode and (
        request_scope(run.request) == 'all' or (not searches_only and run.state in ACTIVE))]
    return runs[-1] if runs else None


def _extract_resumable(repo, run) -> bool:
    """The refusals of `resume` for a character search (worker CHARACTER-EXTRACT 3.7) that no retry lifts: the run is done
    or the prose it priced has changed. Such a search is started anew (wizard polish #23)."""
    from ..generation.extract_run import unread_prose_changed
    if (run.checkpoint or {}).get('phase') == 'done':
        return False
    try:
        return not unread_prose_changed(repo, run)
    except (KeyError, ValueError):
        return False


def _run_fact(repo, run):
    if run is None or run.state == 'cancelled':  # a cancelled run cannot resume: as if it never ran
        return None
    fact = {'run_id': run.id, 'state': run.state, 'quota': run.state in STOPPED and quota_stopped(repo, run)}
    if run.request.mode == 'character_extract' and run.state in STOPPED:
        fact['resumable'] = _extract_resumable(repo, run)
    return fact


def next_action(facts: dict) -> str:
    """The one action step 6 offers, by the spec's order (§6 «Хто веде ланцюжок»). On the Claude route (`facts['chat']`)
    `extract` and `build` mean «open Claude», and `chat` means Claude is working: the search session of the range is open,
    or its memory limit is set and the memory is not current yet."""
    extract, memory = facts['extract'], facts['memory']
    chat = facts.get('chat')
    runs = [run for run in (extract, memory) if run]
    if facts['consent_missing']:
        return 'consent'
    if any(run['state'] in ACTIVE for run in runs):
        return 'wait'
    if any(run['state'] in STOPPED and run['quota'] for run in runs):
        return 'topup'
    if facts['memory_current']:
        return 'done'
    if extract and extract['state'] in STOPPED and facts['cards_count'] == 0:
        return 'resume' if extract.get('resumable', True) else 'extract'
    if facts['proposal_pending']:
        return 'review'
    if facts['cards_count'] == 0 and not (extract and extract['state'] == 'completed'):
        return 'chat' if chat and chat['extract_open'] else 'extract'
    ages = facts['ages']
    if ages and (ages['missing'] or ages['minors'] or ages['empty_cast'] or ages.get('dangling')):
        return 'ages'
    if memory and memory['state'] in STOPPED:
        return 'resume'
    return 'chat' if chat and chat['memory_open'] else 'build'


def _cards_count(view) -> int:
    try:
        return len(view_cards(view))
    except (ValueError, KeyError, OSError):
        return 0


def _prices(repo, role, words: int, scenes: int, language: str = 'uk') -> dict:
    if role is None:
        return {'extract': None, 'memory': None}
    return {'extract': expected_usd(repo, role, words, extract_calls(words), language),
            'memory': expected_usd(repo, role, words, scenes, language)}


def _chat_progress(repo, view, story, scene_ids: list[str], memory_until: str | None,
                   *, accepted_search_id: str | None = None) -> tuple[dict, dict]:
    """ONBOARDING-WIZARD-S14: the chat's progress over the range `scene_ids` (the first chapters or the rest) — the search
    session opened over exactly this range and the scenes with current memory — with the flags `next_action` reads.
    `memory_until` is the memory limit that covers the range: the last first chapter, or None (the end of the book)."""
    from ..application.chat_extract import read_session
    from ..application.chat_memory import load_limit
    session = read_session(repo, story.id)
    limit = load_limit(repo, story.id)
    extract = None
    # LOCATION-ENTRIES §5: a pass over places (from «Локації» or the chat) is not the wizard's character search.
    ours = (session is not None and session.scope == 'all' and bool(scene_ids)
            and (session.from_scene_id, session.until_scene_id) == (scene_ids[0], scene_ids[-1]))
    stale = False
    if ours:
        from ..application.chat_extract import prose_moved
        # A changed unread scene refuses every task of the session: opening Claude again starts a new one.
        stale = not session.done and prose_moved(view, session.checkpoint)
        extract = {'done': session.groups_done, 'total': session.groups_done + len(session.checkpoint['pending']), 'stale': stale}
    # A book in «Obscura writes» mode: the bridge refuses the chat's memory tasks, so Claude cannot be «working» on it.
    writable = story.writing_mode != 'obscura'
    total = len(scene_ids)
    progress = {'extract': extract, 'memory': {'done': current_memory_count(view, scene_ids), 'total': total},
                'memory_writable': writable,
                # Rejections of this range only: the session over it, the limit set to its end.
                'rejected': max(session.rejected_in_row if ours else 0,
                                limit.rejected_in_row if limit.revision > 0 and limit.until_scene_id == memory_until else 0)}
    flags = {'extract_open': extract is not None and not session.done and not stale,
             'extract_accepted': bool(ours and session.done and accepted_search_id and session.run_id == accepted_search_id),
             'memory_open': writable and limit.revision > 0 and limit.until_scene_id in (memory_until, None)}
    return progress, flags


def _first(repo, story, chat_route: bool) -> tuple[dict, dict | None, bool]:
    view = repo.context_view(story.id)
    scenes = sorted((s for s in view.list_scenes(story.id) if not s.trashed_at), key=lambda s: s.position)
    chosen = first_scenes(view)
    by_id = {scene.id: scene for scene in scenes}
    words = sum(by_id[id].target_words for id in chosen)
    until = chosen[-1] if chosen else None
    role = get_role_settings(repo, story.id).get('memory')
    proposal = current_proposal(repo, story.id)
    extract_run = _latest_run(repo, story.id, 'character_extract')
    runs = {'character_extract': _run_fact(repo, extract_run),
            'rebuild_memory': _run_fact(repo, _latest_run(repo, story.id, 'rebuild_memory'))}
    if chat_route:
        runs = {mode: None if fact and fact['state'] in STOPPED else fact for mode, fact in runs.items()}
    chat, flags = _chat_progress(repo, view, story, chosen, chosen[-1] if chosen else None) if chat_route else (None, None)
    facts = {'consent_missing': [] if chat_route else consent_missing(repo, story, chosen), 'extract': runs['character_extract'],
             'memory': runs['rebuild_memory'], 'cards_count': _cards_count(view), 'chat': flags,
             # LOCATION-ENTRIES §5: the wizard reviews a character proposal; one of places is reviewed on «Локації».
             'proposal_pending': proposal is not None and proposal['scope'] == 'all',
             'proposal_scope': None if proposal is None else proposal['scope'],
             'ages': range_ages(view, story, chosen),
             'memory_current': bool(chosen) and memory_build_target(view, until_scene_id=until)[1] == 0}
    first = {**facts, 'consent_models': consent_models(repo, story, facts['consent_missing']), 'scene_ids': chosen, 'titles': [by_id[id].title for id in chosen], 'words': words,
             'until_scene_id': until, 'expected_usd': _prices(repo, role, words, len(chosen), story.language), 'next': next_action(facts),
             'executor': 'chat' if chat_route else 'model', 'chat': chat}
    after = [scene for scene in scenes if scene.id not in set(chosen)]
    rest = None
    rest_memory_pending = False
    if after:
        rest_words = sum(scene.target_words for scene in after)
        after_ids = [scene.id for scene in after]
        # Wizard polish #17: what the runs over the rest will still ask, so step 7 can say so before they stop on it.
        search = _latest_run(repo, story.id, 'character_extract', searches_only=True)
        accepted_search_id = search.id if search and (search.checkpoint or {}).get('accepted_at') else None
        rest_progress, rest_flags = (_chat_progress(repo, view, story, after_ids, None, accepted_search_id=accepted_search_id)
                                     if chat_route else (None, None))
        rest_memory_pending = bool(
            rest_flags and rest_flags['extract_accepted'] and rest_progress['memory']['done'] < len(after)
        )
        rest = {'from_scene_id': after[0].id, 'scene_count': len(after), 'words': rest_words,
                'expected_usd': _prices(repo, role, rest_words, len(after), story.language),
                'consent_missing': [] if chat_route else consent_missing(repo, story, after_ids), 'ages': range_ages(view, story, after_ids),
                'chat': rest_progress, 'memory_open': bool(rest_flags and rest_flags['memory_open'])}
    return first, rest, rest_memory_pending


def wizard_state(repo) -> dict:
    record = load_record(repo)
    route = readable_route(repo)
    source = key_source(KEY_ENV)
    story = _active_story(repo, record.story_id)
    kind = record.route_kind or (route.kind if route else None)
    chat_steps = {'claude_chat': 'claude', 'codex_chat': 'codex'}
    codex_available = build_edition.current().codex_onboarding
    chat_route = kind in chat_steps
    first = rest = blocked = None
    rest_memory_pending = False
    if story is not None:
        first, rest, rest_memory_pending = _first(repo, story, chat_route)
        # Wizard polish #22: a book the runs would refuse stays at the manuscript step with the reason.
        blocked = UNRATED if story.content_rating is None else NO_SCENES if not first['scene_ids'] else None
    # The kind the person chose at step 1 (the record) leads; a route of another kind is the one they are leaving.
    if kind == 'codex_chat' and not codex_available:
        step = 'way'
    elif route is None and record.step in (None, 'way') and kind is None:
        step = 'way'
    elif chat_route and (route is None or route.kind != kind):
        step = chat_steps[kind]
    elif not chat_route and source is None:
        step = 'key'
    elif route is None or route.kind != kind:
        step = 'bundle'
    elif story is None or blocked:
        step = 'manuscript'
    elif first['memory_current'] or (kind == 'codex_chat' and rest_memory_pending):
        step = 'result'
    else:
        step = 'first'
    setup_required = False
    if story is not None and kind == 'openrouter' and route and route.kind == kind:
        from ..billing.service import summary
        roles = get_role_settings(repo, story.id)
        budget = summary(repo, 'story:' + story.id)['policy']
        setup_required = not roles.get('memory') or not budget or budget['default_run_limit_nanos'] is None
    return {'record': record.model_dump(mode='json'), 'step': step, 'kind': kind,
            'codex_available': codex_available, 'model_setup_required': setup_required, 'key': {'present': source is not None, 'source': source},
            'route': route.model_dump(mode='json') if route else None,
            'story': None if story is None else {'id': story.id, 'title': story.title, 'writing_mode': story.writing_mode,
                                                 'revision': story.revision,
                                                 'content_rating': story.content_rating.model_dump() if story.content_rating else None,
                                                 'blocked': blocked},
            'first': first, 'rest': rest}
