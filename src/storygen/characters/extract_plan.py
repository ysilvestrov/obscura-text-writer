"""CHARACTER-EXTRACT (R-51): the run preview — groups, calls bound, cost and the plan fingerprint (spec 3.1, 3.6).

Read-only: nothing is written and no model is called. The same plan is the readiness of a `character_extract` run."""
import hashlib
import json
from typing import Literal

from ..authoring.blueprints import get_role_settings
from ..storage.link_records import PROSE_KINDS
from .acquaintance import is_protagonist_line
from .extract import ExtractState, SceneProse, plan_groups, short_ids

DEFAULT_GROUP_WORDS = 5000
CATALOGUE_RESERVE_CAP = 4000  # chars; catalogue_reserve = min(5 % of max_input_chars, 4000)
EXTRACT_PLAN_CHANGED = 'План змінився; перегляньте знову'
EXTRACT_RUNNING = 'Пошук персонажів уже виконується'
EXTRACT_PROSE_CHANGED = 'Проза змінилася; запустіть пошук знову'
NO_PROSE = 'Немає сцен із завершеною прозою: пошуку персонажів нічого читати'
NO_BUDGET_LIMIT = 'Спершу задайте явний ліміт бюджету в налаштуваннях'
PROPOSAL_SUPERSEDED = 'Є новіша пропозиція'
PENDING_PROPOSAL = 'Є неприйнята пропозиція персонажів: новий пошук зробить її неприйнятною'
NO_FINISHED_PROSE = 'немає завершеної прози'
UNREADABLE_PROSE = 'не вдалося прочитати прозу сцени'


def _pending_proposal(repo, story_id: str) -> bool:
    """The book has a proposal that can still be accepted (`extract_accept.current_proposal`)."""
    from .extract_accept import current_proposal
    return current_proposal(repo, story_id) is not None


def _tariff(repo, settings):
    from ..generation.audit_cost import CLOUD, current_tariff
    if settings.provider.provider not in CLOUD:
        return None
    tariff, reason = current_tariff(repo, settings)
    if tariff is None:
        return reason
    return {'input_per_million': str(tariff.input_per_million), 'output_per_million': str(tariff.output_per_million),
            'request_usd': str(tariff.request_usd), 'ceiling': [str(rate) for rate in tariff.ceiling], 'kind': tariff.kind, 'source': tariff.source}


def _has_author_protagonist(cards) -> bool:
    from .layers import effective_card
    return any(is_protagonist_line(line) for card in cards for entry in effective_card(card).entries for line in entry.text.splitlines())


def chat_extractor(repo, story_id: str, scope: Literal['all', 'places'] = 'all'):
    """ONBOARDING-CLAUDE §3: the settings a chat search is sized by — the Memory role, or the chat defaults without one."""
    from ..application.chat_stages import chat_role_settings
    from ..generation.extract_context import EXTRACT_TEMPERATURE, resolve_extractor
    role = resolve_extractor(get_role_settings(repo, story_id), scope)
    if role is not None:
        return role
    return chat_role_settings(repo, story_id, 'memory').model_copy(update={'temperature': EXTRACT_TEMPERATURE})


def extract_plan(repo, story_id: str, group_words: int = DEFAULT_GROUP_WORDS, view=None,
                 scene_range: tuple[str, str] | None = None, executor: Literal['model', 'chat'] = 'model',
                 scope: Literal['all', 'places'] = 'all') -> dict:
    """`executor='chat'` (ONBOARDING-CLAUDE §3): the same range, groups and skips, but no Memory role, budget limit or
    model policy is needed, there is no price, and the fingerprint does not depend on the model.

    `scope='places'` (LOCATION-ENTRIES §5) also reads the head `plan` of each scene: a scene with a non-blank plan is read
    without prose too, and the fingerprint adds the scope and the plan version of each scene read."""
    from ..generation.audit_cost import CLOUD, agreed_cost, empty, upper_bound
    from ..generation.extract_context import NO_MEMORY_ROLE, build_extract_context, resolve_extractor
    from ..storage.locations import cards_digest
    from ..storage.scene_cast import view_cards
    story = repo.get_story(story_id)
    view = view if view is not None else repo.context_view(story_id)
    settings = get_role_settings(repo, story_id)
    extractor = chat_extractor(repo, story_id, scope) if executor == 'chat' else resolve_extractor(settings, scope)
    result = {'ready': False, 'reason': None, 'groups': [], 'scenes_count': 0, 'skipped': [], 'calls_bound': 0,
              'cost': empty(), 'cards_count': 0,
              'has_protagonist': False, 'pending_proposal': _pending_proposal(repo, story_id), 'plan_fingerprint': None}
    if extractor is None:
        result['reason'] = NO_MEMORY_ROLE
        return result
    try:
        cards = view_cards(view)
    except (ValueError, KeyError, OSError):  # unreadable cards: no catalogue, the run itself names the problem
        cards = []
    result.update(cards_count=len(cards), has_protagonist=_has_author_protagonist(cards))
    scenes = sorted((s for s in view.list_scenes(story_id) if not s.trashed_at), key=lambda s: s.position)
    if scene_range is not None:  # ONBOARDING (spec 2026-12-05 §5): the first chapters, or the rest of the book
        from ..generation.memory_build import scene_range as cut
        from ..run_models import RANGE_STRANGER, RANGE_TRASHED
        start = next((s for s in scenes if s.id == scene_range[0]), None)
        trashed = {s.id for s in repo.list_scenes(story_id, include_trashed=True) if s.trashed_at}
        try:
            if start is None:
                raise ValueError(RANGE_TRASHED if scene_range[0] in trashed else RANGE_STRANGER)
            if scene_range[1] in trashed:  # wizard polish #12: the chapter is this book's, only in the trash
                raise ValueError(RANGE_TRASHED)
            scenes = cut(scenes, start, scene_range[1])
        except ValueError as error:
            result['reason'] = str(error)
            return result
    prose, skipped = [], []
    for scene in scenes:
        prose_id = scene.heads.get('prose')
        ref = view.peek_version(prose_id) if prose_id else None
        finished = ref is not None and ref.complete and ref.kind in PROSE_KINDS
        plan_id = scene.heads.get('plan') if scope == 'places' else None
        if not finished and plan_id is None:
            skipped.append((scene.id, NO_FINISHED_PROSE))  # spec 3.1: the preview lists scenes without prose
            continue
        try:
            text = view.read_text(ref.id) if finished else ''
            plan = view.read_text(plan_id) if plan_id is not None else ''
        except (ValueError, KeyError, OSError):
            skipped.append((scene.id, UNREADABLE_PROSE))
            continue
        if not plan.strip():  # a blank plan is no plan
            plan_id, plan = None, ''
        if not finished and plan_id is None:
            skipped.append((scene.id, NO_FINISHED_PROSE))
            continue
        prose.append(SceneProse(scene.id, ref.id if finished else None, text, plan_id, plan))
    by_id = {item.scene_id: item for item in prose}
    state = ExtractState(scene_order=[item.scene_id for item in prose])
    reserve = min(int(0.05 * extractor.max_input_chars), CATALOGUE_RESERVE_CAP)

    why = {}  # a single scene that does not fit: input limit or context, as build_extract_context names it

    def fits(ids: list[str]) -> bool:
        group = [by_id[scene_id] for scene_id in ids]
        card_numbers, scene_numbers = short_ids(state, ids)
        built = build_extract_context(repo, story_id, extractor, state, group, scene_numbers, card_numbers, reserve_chars=reserve,
                                      scope=scope)
        if isinstance(built, str) and len(ids) == 1:
            why[ids[0]] = built
        return not isinstance(built, str)

    groups, unfit = plan_groups([(item.scene_id, len(item.text.split()) + len(item.plan.split()),
                                  len(item.text) + len(item.plan)) for item in prose], group_words, fits)
    unfit = [(scene_id, why.get(scene_id, reason)) for scene_id, reason in unfit]
    skipped += unfit
    reading = sum(len(group) for group in groups)
    result.update(groups=groups, scenes_count=reading,
                  skipped=[{'scene_id': scene_id, 'reason': reason} for scene_id, reason in skipped],
                  calls_bound=2 * len(groups) + 2)
    if not groups:
        result['reason'] = unfit[0][1] if unfit else NO_PROSE
    if executor == 'chat':
        result['ready'] = result['reason'] is None
        payload = {'executor_kind': 'chat', 'group_words': group_words, 'groups': groups, 'skipped': result['skipped'],
                   'prose': _prose_digest(view, prose),
                   'cards': view.get_story(story_id).characters_version_id, 'locations': cards_digest(view.locations),
                   'calls_bound': result['calls_bound']}
        result['plan_fingerprint'] = _digest(_scoped(payload, scope, prose))
        return result
    result['cost'] = upper_bound(repo, extractor, result['calls_bound'], {'character_extract': len(groups)}) if groups else result['cost']
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if groups and extractor.provider.provider in CLOUD and limit is None:
        result['reason'] = NO_BUDGET_LIMIT
    elif groups:  # MODEL-003/004: the refusal and consent check every call makes, over the rating of all scenes read
        from ..generation.readiness import _check_model_policy
        from ..providers.policy import ModelPolicyBlocked, request_rating
        try:
            _check_model_policy(repo, 'memory', extractor.provider,
                                request_rating(view, story, [scene_id for group in groups for scene_id in group]))
        except ModelPolicyBlocked as blocked:
            result['reason'] = str(blocked)
    result['ready'] = result['reason'] is None
    payload = {'group_words': group_words, 'groups': groups, 'skipped': result['skipped'],
               'prose': _prose_digest(view, prose),
               'cards': view.get_story(story_id).characters_version_id, 'locations': cards_digest(view.locations),
               'executor': {'provider': extractor.provider.provider, 'model': extractor.provider.model,
                            'base_url': extractor.provider.base_url, 'max_input_chars': extractor.max_input_chars,
                            'max_output_tokens': extractor.max_output_tokens, 'context_tokens': extractor.context_tokens},
               'tariff': _tariff(repo, extractor), 'budget_limit_nanos': limit, 'calls_bound': result['calls_bound'],
               'cost': agreed_cost(result['cost'])}
    result['plan_fingerprint'] = _digest(_scoped(payload, scope, prose))
    return result


def _prose_digest(view, prose: list[SceneProse]) -> dict:
    """The sha256 of the prose of each scene read; None for a scene `places` reads by its plan only."""
    return {item.scene_id: view.peek_version(item.version_id).sha256 if item.version_id is not None else None
            for item in prose}


def _scoped(payload: dict, scope: str, prose: list[SceneProse]) -> dict:
    """The fingerprint payload of the scope: `all` stays the payload of before LOCATION-ENTRIES, `places` adds the scope
    and the plan version each scene is read with."""
    if scope == 'all':
        return payload
    return {**payload, 'scope': scope, 'plans': {item.scene_id: item.plan_version_id for item in prose}}


def _digest(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()


def request_scope(request) -> Literal['all', 'places']:
    """The scope of a `character_extract` request (LOCATION-ENTRIES §5)."""
    return getattr(request, 'extract_scope', 'all')


def request_range(request) -> tuple[str, str] | None:
    """The scene range of a `character_extract` request, or None for the whole book."""
    start, until = getattr(request, 'extract_from_scene_id', None), getattr(request, 'extract_until_scene_id', None)
    return (start, until) if start is not None and until is not None else None


def readiness(repo, request, view=None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the extraction plan."""
    plan = extract_plan(repo, request.story_id, request.group_words or DEFAULT_GROUP_WORDS, view, request_range(request),
                        scope=request_scope(request))
    role = get_role_settings(repo, request.story_id).get('memory')
    roles = {'memory': role.provider.model_dump(include={'provider', 'model'})} if role is not None else {}
    warnings = [PENDING_PROPOSAL] if plan['pending_proposal'] else []
    return {**plan, 'roles': roles, 'calls': plan['calls_bound'], 'evaluator': None, 'warnings': warnings}
