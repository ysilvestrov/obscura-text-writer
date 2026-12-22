"""LITERARY-EDITOR: the preview of a review of one scene — what is read, the model, the cost and the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `literary` run."""
import hashlib
import json

from .context import ContextOverflow
from .literary_context import build_literary_context
from .literary_material import skip_reason
from .literary_settings import NO_ROLE, literary_role

PLAN_CHANGED = 'План літературного редагування змінився; перегляньте знову'
RUNNING = 'Літературне редагування вже виконується'
DONE = 'Літературне редагування завершено; запустіть нове'
SCENE_CHANGED = 'Текст змінено після перегляду; запустіть перевірку знову'
MODEL_CHANGED = 'Модель або ліміт Літературного редактора змінено після вашої згоди; відновіть запуск, щоб погодити нові'
BIBLE = 'Книгу світу Літературний редактор не перевіряє'
TYPICAL_OUTPUT = 20_000


def _cost(repo, context) -> dict:
    """The bound is what the budget reserves for the call (`providers/accounting.py`); local models have no price."""
    from ..token_budget.core import measure
    from .audit_cost import CLOUD, INPUT_OVERHEAD, current_tariff, usd
    result = {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}
    settings = context.settings
    provider = settings.provider
    if provider.provider not in CLOUD:
        return result
    tariff, result['reason'] = current_tariff(repo, settings)
    if tariff is None:
        return result
    body = measure(provider.provider, provider.base_url, context.api_request)['body_bytes']
    bound = tariff.price(body + INPUT_OVERHEAD, settings.max_output_tokens)
    typical = tariff.price(context.estimated_tokens, min(TYPICAL_OUTPUT, settings.max_output_tokens))
    return {**result, 'per_call_usd': usd(bound), 'total_usd': usd(bound), 'typical_usd': usd(min(typical, bound))}


def _refusal(repo, view, story, context) -> str | None:
    from ..characters.extract_plan import NO_BUDGET_LIMIT
    from ..providers.policy import ModelPolicyBlocked, request_rating
    from .audit_cost import CLOUD
    from .readiness import _check_model_policy
    provider = context.settings.provider
    if provider.provider in CLOUD and repo.billing('summary', scope='story:' + story.id)['limit_nanos'] is None:
        return NO_BUDGET_LIMIT
    try:  # MODEL-003/004: the check the call makes, over every scene the request carries
        _check_model_policy(repo, 'literary', provider, request_rating(view, story, [row[0] for row in texts_of(context)]))
    except ModelPolicyBlocked as blocked:
        return str(blocked)
    return None


def texts_of(context) -> list[list]:
    """`[[scene_id, number, version_id]]` of the texts in the request."""
    return json.loads(context.fragments['literary_texts'])


def literary_plan(repo, story_id: str, scene_id: str, source=None, view=None) -> dict:
    from ..characters.extract_plan import _tariff
    view = view if view is not None else repo.context_view(story_id)
    story = view.get_story(story_id)
    settings = literary_role(repo, story_id)
    result = {'ready': False, 'reason': None, 'scenes': [], 'skipped': [], 'model': None, 'calls': 0,
              'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}, 'plan_fingerprint': None}
    if settings is None:
        result['reason'] = NO_ROLE
        return result
    provider = settings.provider
    result['model'] = {'provider': provider.provider, 'model': provider.model}
    scene = next((item for item in view.list_scenes(story_id) if item.id == scene_id), None)
    if scene is None:
        raise KeyError(scene_id)
    reason, context = BIBLE if story.series_bible else skip_reason(repo, view, scene, source), None
    if reason is None:
        try:
            context = build_literary_context(repo, scene_id, settings, source=source, view=view)
        except (ContextOverflow, ValueError) as error:  # over the limits, or the rating of a scene
            reason = str(error)
    if reason is not None:
        result.update(reason=reason, skipped=[{'scene_id': scene_id, 'reason': reason}])
        return result
    texts = texts_of(context)
    head = 'draft' if scene.heads.get('draft') == texts[-1][2] else 'prose'
    result.update(calls=1, cost=_cost(repo, context), reason=_refusal(repo, view, story, context), scenes=[
        {'scene_id': scene_id, 'source': head, 'dropped': int(context.fragments['literary_dropped']), 'texts': texts}])
    result['ready'] = result['reason'] is None
    notes = repo.get_comment_set(scene_id)
    payload = {'request': context.fingerprint, 'comments': notes.revision if notes else 0, 'base_url': provider.base_url,
               'provider': result['model'], 'tariff': _tariff(repo, settings),
               'budget_limit_nanos': repo.billing('summary', scope='story:' + story_id)['limit_nanos']}
    result['plan_fingerprint'] = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, checkpoint=None) -> dict:
    """The readiness shape of the queue over the plan; a resume with nothing left to read only ends the run."""
    plan = literary_plan(repo, request.story_id, request.scene_id, request.literary_source, view)
    if checkpoint is not None and not checkpoint['pending']:
        plan.update(ready=True, reason=None, calls=0)
    return {**plan, 'roles': {'literary': plan['model']} if plan['model'] else {}, 'evaluator': None, 'warnings': []}


def executor_of(settings) -> list:
    """What the author agrees to pay for: the model and the output limit of its price."""
    provider = settings.provider
    return [provider.provider, provider.base_url, provider.model, settings.max_output_tokens]


def first_checkpoint(repo, story_id: str, plan: dict) -> dict:
    """What a queued run pins: the scene to read, the versions the author saw in the preview and the executor."""
    return {'phase': 'reading', 'executor': executor_of(literary_role(repo, story_id)), 'pending': [item['scene_id'] for item in plan['scenes']], 'results': [],
            'texts': {item['scene_id']: item['texts'] for item in plan['scenes']}}
