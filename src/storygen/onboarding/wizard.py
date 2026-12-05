"""ONBOARDING-WIZARD (spec 2026-12-05 §6): the wizard record and the state the `/welcome` page renders.

The step and the next action of step 6 are derived from facts — the route, the key, the wizard's book, its runs, cards,
ages, consent and the memory of the first chapters — so a wizard closed mid-way reopens where the book really is. The
saved record is only a hint (the first steps) and the ids of the wizard's book and runs."""
import logging
from typing import Literal

from ..authoring.blueprints import get_role_settings
from ..characters.extract_accept import current_proposal
from ..domain import DomainModel
from ..generation.memory_build import memory_build_target
from ..providers.secrets import key_source
from ..storage.scene_cast import view_cards
from .ages import range_ages
from .bundles import KEY_ENV
from .consent import consent_missing, consent_models
from .estimate import expected_usd, extract_calls
from .first_scenes import first_scenes
from .route import readable_route

STEPS = ('way', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result')
NEXT = ('consent', 'wait', 'topup', 'resume', 'review', 'extract', 'ages', 'build', 'done')
ACTIVE = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})
STOPPED = frozenset({'paused', 'failed', 'interrupted', 'needs_review', 'alternative'})  # every state resume accepts
STORY_ABSENT = 'Твір майстра не знайдено або він у кошику'
UNRATED = 'Задайте віковий рейтинг твору'
NO_SCENES = 'У творі немає сцен для обробки'
RUN_FOREIGN = 'Запуск не належить твору майстра'


class WizardRecord(DomainModel):
    revision: int = 0
    step: Literal['way', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result'] | None = None
    route_kind: Literal['openrouter'] | None = None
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


def _latest_run(repo, story_id, mode):
    """The book's newest run of `mode` from the run table (final review I-4): a run whose id the record never stored —
    the window closed before the PUT, a 409, a start from the workspace — still counts. The record's run ids stay
    the page's own memo; the facts never depend on them."""
    runs = [run for run in repo.list_runs(story_id) if run.request.mode == mode]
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
    """The one action step 6 offers, by the spec's order (§6 «Хто веде ланцюжок»)."""
    extract, memory = facts['extract'], facts['memory']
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
        return 'extract'
    ages = facts['ages']
    if ages and (ages['missing'] or ages['minors'] or ages['empty_cast'] or ages.get('dangling')):
        return 'ages'
    if memory and memory['state'] in STOPPED:
        return 'resume'
    return 'build'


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


def _first(repo, story, record) -> tuple[dict, dict | None]:
    view = repo.context_view(story.id)
    scenes = sorted((s for s in view.list_scenes(story.id) if not s.trashed_at), key=lambda s: s.position)
    chosen = first_scenes(view)
    by_id = {scene.id: scene for scene in scenes}
    words = sum(by_id[id].target_words for id in chosen)
    until = chosen[-1] if chosen else None
    role = get_role_settings(repo, story.id).get('memory')
    proposal = current_proposal(repo, story.id)
    facts = {'consent_missing': consent_missing(repo, story, chosen), 'extract': _run_fact(repo, _latest_run(repo, story.id, 'character_extract')),
             'memory': _run_fact(repo, _latest_run(repo, story.id, 'rebuild_memory')), 'cards_count': _cards_count(view),
             'proposal_pending': proposal is not None, 'ages': range_ages(view, story, chosen),
             'memory_current': bool(chosen) and memory_build_target(view, until_scene_id=until)[1] == 0}
    first = {**facts, 'consent_models': consent_models(repo, story, facts['consent_missing']), 'scene_ids': chosen, 'titles': [by_id[id].title for id in chosen], 'words': words,
             'until_scene_id': until, 'expected_usd': _prices(repo, role, words, len(chosen), story.language), 'next': next_action(facts)}
    after = [scene for scene in scenes if scene.id not in set(chosen)]
    rest = None
    if after:
        rest_words = sum(scene.target_words for scene in after)
        after_ids = [scene.id for scene in after]
        # Wizard polish #17: what the runs over the rest will still ask, so step 7 can say so before they stop on it.
        rest = {'from_scene_id': after[0].id, 'scene_count': len(after), 'words': rest_words,
                'expected_usd': _prices(repo, role, rest_words, len(after), story.language),
                'consent_missing': consent_missing(repo, story, after_ids), 'ages': range_ages(view, story, after_ids)}
    return first, rest


def wizard_state(repo) -> dict:
    record = load_record(repo)
    route = readable_route(repo)
    source = key_source(KEY_ENV)
    story = _active_story(repo, record.story_id)
    first = rest = blocked = None
    if story is not None:
        first, rest = _first(repo, story, record)
        # Wizard polish #22: a book the runs would refuse stays at the manuscript step with the reason.
        blocked = UNRATED if story.content_rating is None else NO_SCENES if not first['scene_ids'] else None
    if route is None and record.step in (None, 'way'):
        step = 'way'
    elif source is None:
        step = 'key'
    elif route is None:
        step = 'bundle'
    elif story is None or blocked:
        step = 'manuscript'
    elif first['memory_current']:
        step = 'result'
    else:
        step = 'first'
    return {'record': record.model_dump(mode='json'), 'step': step, 'key': {'present': source is not None, 'source': source},
            'route': route.model_dump(mode='json') if route else None,
            'story': None if story is None else {'id': story.id, 'title': story.title, 'writing_mode': story.writing_mode,
                                                 'revision': story.revision,
                                                 'content_rating': story.content_rating.model_dump() if story.content_rating else None,
                                                 'blocked': blocked},
            'first': first, 'rest': rest}
