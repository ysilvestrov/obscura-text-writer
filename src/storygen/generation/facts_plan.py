"""MEMORY-FACTS-S05: the preview of the stable-facts pass — scenes, calls bound, prices and the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `memory_facts` run. The fingerprint
names scenes with their prose, not requests: the run itself changes the overlay of the scenes that follow."""
import hashlib
import json
from math import ceil

from ..authoring.blueprints import get_role_settings
from .facts_context import (
    NO_AUDITOR, NOT_FOR_SCENE, PASS_INPUT_BYTES, PASS_INPUT_TOKENS, PASS_OUTPUT_TOKENS, build_facts_context, pass_effort,
    request_bytes, resolve_facts_model)

FACTS_PLAN_CHANGED = 'План доповнення пам’яті змінився; перегляньте знову'
FACTS_RUNNING = 'Доповнення пам’яті вже виконується'
FACTS_DONE = 'Доповнення пам’яті завершено; запустіть нове'
NOTHING_TO_DO = 'Усі сцени із завершеною прозою вже мають свіже доповнення пам’яті'
CALLS_PER_SCENE = 2
PASS_TYPICAL_OUTPUT = 1200
BYTES_PER_TOKEN = 2.4
MEASURED = {'provider': 'anthropic', 'model': 'claude-sonnet-5-5', 'effort': 'medium'}


def _scope(view, story, scene_id, pending=None):
    """The scenes the run would read: the named one, or every scene with finished prose and no fresh layer, book order."""
    from ..memory.story_time import is_flashback
    from ..storage.memory_facts import scene_facts
    from .memory_build import finished_prose
    scenes = view.list_scenes(story.id)
    if pending is not None:  # a resume reads what its checkpoint still has to ask, whatever else changed in the book
        return [s for s in scenes if s.id in pending]
    if scene_id is not None:
        scene = next((s for s in scenes if s.id == scene_id), None)
        if scene is None:
            raise KeyError(scene_id)
        return [scene]
    return [s for s in scenes if finished_prose(view, s) and not is_flashback(s) and not scene_facts(view, s).fresh]


def call_price(repo, settings) -> tuple[int | None, str | None]:
    """(nanos of one call at its upper bound, None), or (None, why there is no price); (None, None) for a local model."""
    from .audit_cost import CLOUD, current_tariff
    if settings.provider.provider not in CLOUD:
        return None, None
    tariff, reason = current_tariff(repo, settings)
    if tariff is None:
        return None, reason
    return tariff.price(PASS_INPUT_TOKENS, min(PASS_OUTPUT_TOKENS, settings.max_output_tokens)), None


def _cost(repo, settings, sizes: list[int], calls_bound: int) -> dict:
    from .audit_cost import current_tariff, usd
    per_call, reason = call_price(repo, settings)
    if per_call is None:
        return {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': reason}
    tariff, _ = current_tariff(repo, settings)
    output = min(PASS_TYPICAL_OUTPUT, settings.max_output_tokens)
    typical = sum(tariff.price(ceil(size / BYTES_PER_TOKEN), output) for size in sizes)
    return {'per_call_usd': usd(per_call), 'total_usd': usd(per_call * calls_bound), 'typical_usd': usd(typical), 'reason': None}


def facts_plan(repo, story_id: str, scene_id: str | None = None, view=None, pending=None) -> dict:
    from ..characters.extract_plan import NO_BUDGET_LIMIT, _tariff
    from .audit_cost import CLOUD
    view = view if view is not None else repo.context_view(story_id)
    story = view.get_story(story_id)
    settings = resolve_facts_model(get_role_settings(repo, story_id))
    result = {'ready': False, 'reason': None, 'scenes': [], 'skipped': [], 'calls_bound': 0,
              'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}, 'model': None,
              'measured': MEASURED, 'experimental': story.language != 'en', 'plan_fingerprint': None}
    scope = _scope(view, story, scene_id, pending)
    if settings is None:
        result['reason'] = NO_AUDITOR
        return result
    provider = settings.provider
    result['model'] = {'provider': provider.provider, 'model': provider.model, 'effort': pass_effort(settings)}
    if story.series_bible:
        result['reason'] = NOT_FOR_SCENE
        return result
    sizes, sources = [], []
    for scene in scope:
        built = build_facts_context(repo, scene.id, settings, view)
        if isinstance(built, str):
            result['skipped'].append({'scene_id': scene.id, 'reason': built})
            continue
        result['scenes'].append(scene.id)
        sizes.append(request_bytes(built.api_request))
        sources += [scene.id, *(view.peek_version(id).scene_id for id in built.input_refs)]
    result['calls_bound'] = CALLS_PER_SCENE * len(result['scenes'])
    result['cost'] = _cost(repo, settings, sizes, result['calls_bound'])
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if not result['scenes']:
        result['reason'] = result['skipped'][0]['reason'] if result['skipped'] else NOTHING_TO_DO
    elif provider.provider in CLOUD and limit is None:
        result['reason'] = NO_BUDGET_LIMIT
    else:  # MODEL-003/004: the check every call makes, over every scene whose text or facts any request carries
        from ..providers.policy import ModelPolicyBlocked, request_rating
        from .readiness import _check_model_policy
        try:
            _check_model_policy(repo, 'auditor', provider,
                                request_rating(view, story, [id for id in dict.fromkeys(sources) if id]))
        except ModelPolicyBlocked as blocked:
            result['reason'] = str(blocked)
    result['ready'] = result['reason'] is None
    prose = {scene.id: scene.heads.get('prose') for scene in scope}
    payload = {'scenes': [[id, prose[id]] for id in result['scenes']], 'skipped': result['skipped'],
               'executor': {**result['model'], 'base_url': provider.base_url, 'max_input_chars': settings.max_input_chars,
                            'max_output_tokens': settings.max_output_tokens, 'context_tokens': settings.context_tokens},
               'limits': [PASS_INPUT_BYTES, PASS_INPUT_TOKENS, CALLS_PER_SCENE], 'tariff': _tariff(repo, settings),
               'budget_limit_nanos': limit}
    result['plan_fingerprint'] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, pending=None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the pass plan."""
    plan = facts_plan(repo, request.story_id, request.scene_id, view, pending)
    roles = {'auditor': {key: plan['model'][key] for key in ('provider', 'model')}} if plan['model'] else {}
    return {**plan, 'roles': roles, 'calls': plan['calls_bound'], 'evaluator': None, 'warnings': []}
