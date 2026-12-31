"""LOCATION-ENTRIES (design §4.1 «Окремий запуск `place_setting`», owner decision 2026-12-19 «Окрема дія»): the preview
of the separate `place_setting` run — the scenes waiting for their setting, the calls, the cost and the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `place_setting` run; the queue
pins its `scene_ids` in the run's checkpoint, and a resume previews only what is left of them (`pending`).
`compare_plan` is the same preview of the separate `place_compare` run (LOCATION-ENTRIES-S16)."""
import hashlib
import json

from ..authoring.blueprints import get_role_settings
from ..storage.location_setting import waiting_scene_ids

NO_WAITING = 'Немає сцен, що чекають на обстановку'
SETTING_PLAN_CHANGED = 'План обстановки змінився; перегляньте знову'
SETTING_RUNNING = 'Запис обстановки сцен уже виконується'
NO_MEMORY_ROLE = 'Налаштуйте Архіваріуса: обстановку сцен записує його модель'
NO_COMPARE = 'Немає сцен, що чекають на звірку'
COMPARE_PLAN_CHANGED = 'План звірки змінився; перегляньте знову'
COMPARE_RUNNING = 'Звірка обстановки вже виконується'
NO_COMPARE_ROLE = 'Налаштуйте Архіваріуса: обстановку звіряє його модель'


def setting_plan(repo, story_id: str, view=None, pending=None, scene_id: str | None = None) -> dict:
    """`scene_ids` (the waiting scenes, only `scene_id` when it is given, or the waiting ones of `pending` for a
    resume), `calls` and `cost` (the stage of each scene and one `place_compare` after it, an upper bound), `ready`,
    `reason` and `plan_fingerprint` (sha256 of the scenes with their stage keys, the role «Пам'ять», the tariff, the
    budget limit and the cost)."""
    from ..storage.location_setting import setting_key
    story = repo.get_story(story_id)
    view = view if view is not None else repo.context_view(story_id)
    scene_ids = waiting_scene_ids(view, story, pending if pending is not None or scene_id is None else [scene_id])
    keys = {s.id: setting_key(s) for s in view.list_scenes(story_id)}
    return _plan(repo, view, story, [[id, keys[id]] for id in scene_ids], pending is not None,
                 {'setting_calls': len(scene_ids), 'compare_calls': len(scene_ids)}, NO_MEMORY_ROLE, NO_WAITING)


def compare_plan(repo, story_id: str, view=None, pending=None, scene_id: str | None = None) -> dict:
    """The plan of the separate `place_compare` run, with the fields of `setting_plan` and `pending`: the id of a scene
    once for each call it takes (up to COMPARE_GROUP new texts a call), which the queue pins, so a run never makes more
    calls than were shown. The fingerprint is over the pairs themselves: another text is another plan."""
    from collections import Counter
    from ..place_compare import compare_groups
    from ..storage.place_compare import waiting_compare
    story = repo.get_story(story_id)
    view = view if view is not None else repo.context_view(story_id)
    waiting = waiting_compare(view, story, pending if pending is not None or scene_id is None else [scene_id])
    calls = {id: len(compare_groups(new)) for id, new in waiting.items()}
    if pending is not None:
        left = Counter(pending)
        calls = {id: min(count, left[id]) for id, count in calls.items()}
    plan = _plan(repo, view, story, [[id, [mark for new in waiting[id] for _, _, mark in new.older]] for id in waiting],
                 pending is not None, {'compare_calls': sum(calls.values())}, NO_COMPARE_ROLE, NO_COMPARE)
    return {**plan, 'pending': [id for id, count in calls.items() for _ in range(count)]}


def _plan(repo, view, story, scenes: list[list], resumed: bool, calls: dict[str, int], no_role: str, no_scenes: str) -> dict:
    """`scenes` — [scene id, what its part of the plan is made of] in book order; `calls` — the counts `memory_cost` takes."""
    from ..characters.extract_plan import NO_BUDGET_LIMIT, _tariff
    from .audit_cost import CLOUD, agreed_cost
    from .memory_build import memory_cost
    settings = get_role_settings(repo, story.id).get('memory')
    if settings is not None and not settings.provider.model.strip():
        settings = None
    scene_ids = [id for id, _ in scenes]
    result = {'ready': False, 'reason': None, 'scene_ids': scene_ids, 'calls': sum(calls.values()),
              'cost': memory_cost(repo, settings, [], **calls), 'plan_fingerprint': None}
    limit = repo.billing('summary', scope='story:' + story.id)['limit_nanos']
    if settings is None:
        result['reason'] = no_role  # the page links it to the Archivist's settings, as its sibling previews
    elif not scene_ids:
        result['reason'] = None if resumed else no_scenes  # a resume with nothing left ends the run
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
    executor = None if settings is None else {
        'provider': settings.provider.provider, 'model': settings.provider.model, 'base_url': settings.provider.base_url,
        'max_input_chars': settings.max_input_chars, 'max_output_tokens': settings.max_output_tokens,
        'context_tokens': settings.context_tokens, 'temperature': settings.temperature}
    payload = {'scenes': scenes, 'executor': executor,
               'tariff': _tariff(repo, settings) if settings is not None else None, 'budget_limit_nanos': limit,
               'cost': agreed_cost(result['cost'])}
    result['plan_fingerprint'] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, pending=None) -> dict:
    """The readiness shape of the queue (`generation.readiness.preview`) over the setting plan."""
    return _with_roles(repo, request, setting_plan(repo, request.story_id, view, pending, request.scene_id))


def compare_readiness(repo, request, view=None, pending=None) -> dict:
    """`readiness` over the plan of the `place_compare` run."""
    return _with_roles(repo, request, compare_plan(repo, request.story_id, view, pending, request.scene_id))


def _with_roles(repo, request, plan: dict) -> dict:
    role = get_role_settings(repo, request.story_id).get('memory')
    roles = {'memory': role.provider.model_dump(include={'provider', 'model'})} if role is not None else {}
    return {**plan, 'roles': roles, 'evaluator': None, 'warnings': []}
