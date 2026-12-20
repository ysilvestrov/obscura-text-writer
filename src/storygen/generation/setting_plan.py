"""LOCATION-ENTRIES (design §4.1 «Окремий запуск `place_setting`», owner decision 2026-12-19 «Окрема дія»): the preview
of the separate `place_setting` run — the scenes waiting for their setting, the calls, the cost and the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `place_setting` run; the queue
pins its `scene_ids` in the run's checkpoint, and a resume previews only what is left of them (`pending`)."""
import hashlib
import json

from ..authoring.blueprints import get_role_settings

NO_WAITING = 'Немає сцен, що чекають на обстановку'
SETTING_PLAN_CHANGED = 'План обстановки змінився; перегляньте знову'
SETTING_RUNNING = 'Запис обстановки сцен уже виконується'


def waiting_scene_ids(view, story, scene_ids=None) -> list[str]:
    """Active scenes of the book, in book order, whose `place_setting` runs now (`setting_skip` gives None); with
    `scene_ids`, only those of them (a gone or trashed one is left out)."""
    from ..storage.location_setting import setting_skip
    scenes = view.list_scenes(story.id)
    wanted = None if scene_ids is None else set(scene_ids)
    return [s.id for s in scenes if (wanted is None or s.id in wanted) and setting_skip(view, story, s) is None]


def setting_plan(repo, story_id: str, view=None, pending=None) -> dict:
    """`scene_ids` (the waiting scenes, or the waiting ones of `pending` for a resume), `calls`, `cost` (`memory_cost`
    with `setting_calls`), `ready`, `reason` and `plan_fingerprint` (sha256 of the scenes with their stage keys, the
    role «Пам'ять», the tariff, the budget limit and the cost)."""
    from ..characters.extract_plan import NO_BUDGET_LIMIT, _tariff
    from ..storage.location_setting import setting_key
    from .audit_cost import CLOUD
    from .memory_build import memory_cost
    from .readiness import ROLE_NOT_CONFIGURED
    story = repo.get_story(story_id)
    view = view if view is not None else repo.context_view(story_id)
    settings = get_role_settings(repo, story_id).get('memory')
    if settings is not None and not settings.provider.model.strip():
        settings = None
    scene_ids = waiting_scene_ids(view, story, pending)
    result = {'ready': False, 'reason': None, 'scene_ids': scene_ids, 'calls': len(scene_ids),
              'cost': memory_cost(repo, settings, [], setting_calls=len(scene_ids)), 'plan_fingerprint': None}
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if settings is None:
        result['reason'] = ROLE_NOT_CONFIGURED + ': memory'
    elif not scene_ids:
        result['reason'] = None if pending is not None else NO_WAITING  # a resume with nothing left ends the run
    elif settings.provider.provider in CLOUD and limit is None:
        result['reason'] = NO_BUDGET_LIMIT
    else:  # MODEL-003/004: the refusal and consent check every call makes, over the rating of the waiting scenes
        from ..providers.policy import ModelPolicyBlocked, request_rating
        from .readiness import _check_model_policy
        try:
            _check_model_policy(repo, 'memory', settings.provider, request_rating(view, story, scene_ids))
        except ModelPolicyBlocked as blocked:
            result['reason'] = str(blocked)
    result['ready'] = result['reason'] is None
    keys = {s.id: setting_key(s) for s in view.list_scenes(story_id)}
    executor = None if settings is None else {
        'provider': settings.provider.provider, 'model': settings.provider.model, 'base_url': settings.provider.base_url,
        'max_input_chars': settings.max_input_chars, 'max_output_tokens': settings.max_output_tokens,
        'context_tokens': settings.context_tokens, 'temperature': settings.temperature}
    payload = {'scenes': [[id, keys[id]] for id in scene_ids], 'executor': executor,
               'tariff': _tariff(repo, settings) if settings is not None else None, 'budget_limit_nanos': limit,
               'cost': result['cost']}
    result['plan_fingerprint'] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, pending=None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the setting plan."""
    plan = setting_plan(repo, request.story_id, view, pending)
    role = get_role_settings(repo, request.story_id).get('memory')
    roles = {'memory': role.provider.model_dump(include={'provider', 'model'})} if role is not None else {}
    return {**plan, 'roles': roles, 'evaluator': None, 'warnings': []}
