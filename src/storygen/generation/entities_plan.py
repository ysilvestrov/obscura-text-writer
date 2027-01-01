"""MEMORY-ENTITIES-S08: the preview of entity marking — groups, calls bound, cost and the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `memory_entities` run."""
import hashlib
import json

from ..authoring.blueprints import get_role_settings
from ..memory.entity_marking import Catalogue, EntityRecord, plan_entity_groups

NO_TARGETS = 'Немає записів пам’яті без учасників чи локацій: розмічати нічого'
NO_CATALOGUE = 'У творі немає карток персонажів і локацій: розмічати нічим'
ENTITIES_PLAN_CHANGED = 'План розмітки змінився; перегляньте знову'
CARDS_UNREADABLE = 'Не вдалося прочитати картки персонажів'
ENTITIES_RUNNING = 'Розмітка сутностей пам’яті вже виконується'


def _plan(repo, story_id: str, view, marker):
    """(groups, unfit [(record, reason)], catalogue, memory ids, all targets) of the book as it is now."""
    from ..storage.memory_entities import entity_catalogue, entity_targets
    from .entities_context import build_entities_context
    story = view.get_story(story_id)
    try:
        catalogue = entity_catalogue(view, story)
    except (ValueError, KeyError, OSError):  # unreadable cards: `entities_plan` reports them before this point (`CARDS_UNREADABLE`)
        catalogue = Catalogue((), ())
    if marker is None or not (catalogue.cards or catalogue.locations):
        return [], [], catalogue, [], []
    targets = entity_targets(view, story)
    why = {}

    def fits(group: list[EntityRecord]) -> bool:
        built = build_entities_context(repo, story_id, marker, catalogue, group, targets.memory_ids)
        if isinstance(built, str) and len(group) == 1:
            why[group[0].claim_id] = built
        return not isinstance(built, str)

    groups, unfit = plan_entity_groups(targets.records, fits)
    return groups, [(r, why[r.claim_id]) for r in unfit], catalogue, targets.memory_ids, targets.records


def plan_records(repo, story_id: str, view=None) -> tuple[list[list[EntityRecord]], Catalogue, list[str]]:
    """Groups of records, the catalogue and the memory heads: the same calculation as `entities_plan`, for the run."""
    from .entities_context import resolve_marker
    view = view if view is not None else repo.context_view(story_id)
    groups, _, catalogue, memory_ids, _ = _plan(repo, story_id, view, resolve_marker(get_role_settings(repo, story_id)))
    return groups, catalogue, memory_ids


def entities_plan(repo, story_id: str, view=None) -> dict:
    from ..characters.extract_plan import NO_BUDGET_LIMIT, _tariff
    from ..storage.locations import cards_digest
    from .audit_cost import CLOUD, agreed_cost, empty, upper_bound
    from .entities_context import NO_MEMORY_ROLE, resolve_marker
    story = repo.get_story(story_id)
    view = view if view is not None else repo.context_view(story_id)
    marker = resolve_marker(get_role_settings(repo, story_id))
    result = {'ready': False, 'reason': None, 'records_count': 0, 'groups': [], 'skipped': [], 'calls_bound': 0,
              'cost': empty(), 'cards_count': 0, 'locations_count': 0,
              'memory_ids': [], 'plan_fingerprint': None}
    if marker is None:
        result['reason'] = NO_MEMORY_ROLE
        return result
    from ..storage.memory_entities import entity_catalogue
    try:
        entity_catalogue(view, story)
    except (ValueError, KeyError, OSError) as error:  # not an empty catalogue: the cards exist but cannot be read
        result['reason'] = f'{CARDS_UNREADABLE}: {error}'
        return result
    groups, unfit, catalogue, memory_ids, records = _plan(repo, story_id, view, marker)
    result.update(records_count=sum(len(g) for g in groups), groups=[[r.claim_id for r in g] for g in groups],
                  skipped=[{'claim_id': r.claim_id, 'reason': reason} for r, reason in unfit],
                  calls_bound=2 * len(groups) + 2, cards_count=len(catalogue.cards),
                  locations_count=len(catalogue.locations), memory_ids=memory_ids)
    result['cost'] = upper_bound(repo, marker, result['calls_bound'], {'memory_entities': len(groups)}) if groups else result['cost']
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if not (catalogue.cards or catalogue.locations):
        result['reason'] = NO_CATALOGUE
    elif not groups:
        result['reason'] = unfit[0][1] if unfit else NO_TARGETS
    elif marker.provider.provider in CLOUD and limit is None:
        result['reason'] = NO_BUDGET_LIMIT
    else:  # MODEL-003/004: the refusal and consent check every call makes, over the rating of the origin scenes of all targets
        from ..providers.policy import ModelPolicyBlocked, request_rating
        from .readiness import _check_model_policy
        try:
            _check_model_policy(repo, 'memory', marker.provider,
                                request_rating(view, story, list(dict.fromkeys(r.scene_id for r in records))))
        except ModelPolicyBlocked as blocked:
            result['reason'] = str(blocked)
    result['ready'] = result['reason'] is None
    payload = {'groups': result['groups'], 'skipped': result['skipped'], 'memory_ids': memory_ids,
               'cards': view.get_story(story_id).characters_version_id, 'locations': cards_digest(view.locations),
               'executor': {'provider': marker.provider.provider, 'model': marker.provider.model,
                            'base_url': marker.provider.base_url, 'max_input_chars': marker.max_input_chars,
                            'max_output_tokens': marker.max_output_tokens, 'context_tokens': marker.context_tokens},
               'tariff': _tariff(repo, marker), 'budget_limit_nanos': limit, 'calls_bound': result['calls_bound'],
               'cost': agreed_cost(result['cost'])}
    result['plan_fingerprint'] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the marking plan."""
    plan = entities_plan(repo, request.story_id, view)
    role = get_role_settings(repo, request.story_id).get('memory')
    roles = {'memory': role.provider.model_dump(include={'provider', 'model'})} if role is not None else {}
    return {**plan, 'roles': roles, 'calls': plan['calls_bound'], 'evaluator': None, 'warnings': []}
