"""LITERARY-EDITOR: the preview of a review of a scene or the book — what is read, the model, the cost, the plan fingerprint.

Read-only: nothing is written and no model is called. The same plan is the readiness of a `literary` run."""
import hashlib
import json
from operator import mul

from .context import ContextOverflow
from .literary_context import build_book_context, build_literary_context
from .literary_material import skip_reason, working_text
from .literary_settings import NO_ROLE, literary_role

PLAN_CHANGED = 'План літературного редагування змінився; перегляньте знову'
RUNNING = 'Літературне редагування вже виконується'
DONE = 'Літературне редагування завершено; запустіть нове'
SCENE_CHANGED = 'Текст змінено після перегляду; запустіть перевірку знову'
MODEL_CHANGED = 'Модель, ліміт або reasoning Літературного редактора змінено після вашої згоди; відновіть запуск, щоб погодити нові'
SERIES_CHANGED = 'Знімок серії змінено після вашої згоди; відновіть запуск, щоб погодити новий'
BIBLE = 'Книгу світу Літературний редактор не перевіряє'
NOTHING = 'У творі немає сцен, які можна перевірити'
BOOK_ADVICE = 'Оберіть читання «По сценах» або збільште межі ролі.'
BOOK = 'book'  # the step of a run that reads the whole book by one request; other steps are scene ids
TYPICAL_OUTPUT = 20_000
CALLS = 2  # per request: an unusable answer is asked once more (`literary_run`)


def _cost(repo, settings, contexts, calls: list[int]) -> dict:
    """The bound is what the budget reserves for the calls (`providers/accounting.py`); local models have no price.

    `calls` — how many of them each request may take; the typical price is that of one call per request."""
    from ..token_budget.core import measure
    from .audit_cost import CLOUD, INPUT_OVERHEAD, current_tariff, usd
    result = {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}
    if settings is None or settings.provider.provider not in CLOUD:
        return result
    provider = settings.provider
    tariff, result['reason'] = current_tariff(repo, settings)
    if tariff is None or not contexts:
        return result
    bounds = [tariff.bound(measure(provider.provider, provider.base_url, context.api_request)['body_bytes'] + INPUT_OVERHEAD,
                           settings.max_output_tokens) for context in contexts]
    typical = [tariff.price(context.estimated_tokens, min(TYPICAL_OUTPUT, settings.max_output_tokens)) for context in contexts]
    return {**result, 'per_call_usd': usd(max(bounds)), 'total_usd': usd(sum(map(mul, bounds, calls))), 'typical_usd': usd(sum(map(min, typical, bounds)))}


def _refusal(repo, view, story, settings, contexts) -> str | None:
    from ..characters.extract_plan import NO_BUDGET_LIMIT
    from ..providers.policy import ModelPolicyBlocked, request_rating
    from .audit_cost import CLOUD
    from .readiness import _check_model_policy
    if settings.provider.provider in CLOUD and repo.billing('summary', scope='story:' + story.id)['limit_nanos'] is None:
        return NO_BUDGET_LIMIT
    read = list(dict.fromkeys(row[0] for context in contexts for row in texts_of(context)))
    try:  # MODEL-003/004: the check the calls make, over every scene the requests carry
        _check_model_policy(repo, 'literary', settings.provider, request_rating(view, story, read))
    except ModelPolicyBlocked as blocked:
        return str(blocked)
    return None


def texts_of(context) -> list[list]:
    """`[[scene_id, number, version_id]]` of the texts in the request."""
    return json.loads(context.fragments['literary_texts'])


def versions_of(context) -> dict[str, str]:
    return {scene_id: version_id for scene_id, _, version_id in texts_of(context)}


def series_of(context) -> str | None:
    """What the request has of the earlier books: `block`, `memory`, `left_out`, or None when there is nothing to have."""
    return context.fragments.get('literary_series') if context else None


def _attempt(build) -> tuple:
    """(context, None), or (None, the reason) over the limits or by the rating of a scene."""
    try:
        return build(), None
    except (ContextOverflow, ValueError) as error:
        return None, str(error)


def literary_plan(repo, story_id: str, scene_id: str | None = None, source=None, *, scope='all', reading=None, overview=False,
                  pending=None, retried=False, view=None) -> dict:
    """The review of a scene, or of the book without `scene_id`. `pending` — only these steps are left of a queued run;
    `retried` — the first of them has already spent its second call.

    `overview` asks for the overview of the book after the scenes; it is included when it is offered and fits."""
    from ..characters.extract_plan import _tariff
    view = view if view is not None else repo.context_view(story_id)
    story = view.get_story(story_id)
    scenes = sorted(view.list_scenes(story_id), key=lambda scene: scene.position)
    chosen = [scene for scene in scenes if scene_id is None or scene.id == scene_id]
    if scene_id is not None and not chosen:
        raise KeyError('Сцена у кошику' if pending is not None else scene_id)
    with_model = scope == 'all'
    settings = literary_role(repo, story_id) if with_model else None
    result = {'ready': False, 'reason': None, 'scope': scope, 'reading': None, 'scenes': [], 'skipped': [], 'model': None, 'calls': 0,
              'series': None, 'overview': {'offered': False, 'included': False, 'reason': None, 'series': None},
              'cost': {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': None}, 'versions': {}, 'plan_fingerprint': None}
    if with_model:
        if settings is None:
            result['reason'] = NO_ROLE
            return result
        result['model'] = {'provider': settings.provider.provider, 'model': settings.provider.model}
        if scene_id is None:
            result['reading'] = reading or settings.literary_reading
    if story.series_bible:
        result.update(reason=BIBLE, skipped=[{'scene_id': scene.id, 'reason': BIBLE} for scene in chosen])
        return result
    whole = result['reading'] == 'book'
    requests = {}  # step -> its request
    for scene in chosen:
        if pending is not None and not whole and scene.id not in pending:
            continue
        reason, context = skip_reason(repo, view, scene, source), None
        if reason is None and with_model and not whole:
            context, reason = _attempt(lambda: build_literary_context(repo, scene.id, settings, source=source, view=view))
        if reason is not None:
            result['skipped'].append({'scene_id': scene.id, 'reason': reason})
            continue
        text = working_text(view, scene, source)
        if context is not None:
            requests[scene.id] = context
        result['scenes'].append({'scene_id': scene.id, 'source': text.head, 'dropped': int(context.fragments['literary_dropped']) if context else 0,
                                 'series': series_of(context)})
        # A review of one scene is agreed on with all it reads; in a run over the book the author may go on with other scenes.
        result['versions'].update(versions_of(context) if context is not None and scene_id is not None else {scene.id: text.version_id})
    if whole and (result['scenes'] or pending):  # a resumed step reads the book even when no scene can take notes now
        context, reason = _attempt(lambda: build_book_context(repo, story_id, settings, view=view))
        if context is not None:
            requests[BOOK] = context
            result['series'] = series_of(context)
        elif result['scenes']:
            result.update(reason=f'{reason} {BOOK_ADVICE}', scenes=[])
            return result
    elif with_model and not whole:
        finished = len(scenes) > 1 and all(working_text(view, scene) for scene in scenes)
        offered = finished and (scene_id is None or scene_id == scenes[-1].id)
        result['overview']['offered'] = offered
        if (offered and overview) if pending is None else BOOK in pending:
            context, result['overview']['reason'] = _attempt(lambda: build_book_context(repo, story_id, settings, known=True, view=view))
            if context is not None:
                result['overview'].update(included=True, series=series_of(context))
                requests[BOOK] = context
    if not result['scenes'] and not (pending is not None and requests):
        result.update(reason=NOTHING if scene_id is None or not result['skipped'] else result['skipped'][0]['reason'], calls=0)
        return result
    contexts, spent = list(requests.values()), pending[0] if pending and retried else None
    calls = [1 if step == spent else CALLS for step in requests]
    result.update(calls=sum(calls), cost=_cost(repo, settings, contexts, calls),
                  reason=_refusal(repo, view, story, settings, contexts) if with_model else None)
    result['ready'] = result['reason'] is None
    comments = {item['scene_id']: notes.revision for item in result['scenes'] if (notes := repo.get_comment_set(item['scene_id']))}
    payload = {'requests': [context.fingerprint for context in contexts], 'versions': result['versions'], 'scope': scope,
               'reading': result['reading'], 'comments': comments}
    if with_model:
        payload.update(calls=result['calls'], base_url=settings.provider.base_url, provider=result['model'], tariff=_tariff(repo, settings),
                       budget_limit_nanos=repo.billing('summary', scope='story:' + story_id)['limit_nanos'])
        if story.series_start_version_id:  # a snapshot whose records do not fit is not in the requests, and the run pins it all the same
            payload['series_start'] = story.series_start_version_id
    result['plan_fingerprint'] = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return result


def readiness(repo, request, view=None, checkpoint=None) -> dict:
    """The readiness shape of the queue over the plan; a resume counts only the steps left, and with none it ends the run."""
    pending = checkpoint['pending'] if checkpoint is not None else None
    plan = literary_plan(repo, request.story_id, request.scene_id, request.literary_source, scope=request.literary_scope,
                         reading=checkpoint['reading'] if checkpoint is not None else request.literary_reading, overview=request.literary_overview, pending=pending,
                         retried=checkpoint is not None and checkpoint.get('retried') is True, view=view)
    # Nothing left that can be read: the run still names the reasons in its summary.
    if checkpoint is not None and (not pending or plan['reason'] == NOTHING):
        plan.update(ready=True, reason=None, calls=0)
    return {**plan, 'roles': {'literary': plan['model']} if plan['model'] else {}, 'evaluator': None, 'warnings': []}


def executor_of(settings) -> list | None:
    """What the author agrees to pay for: the model, the limits its price depends on and its reasoning; None without a model."""
    if settings is None:
        return None
    provider = settings.provider
    return [provider.provider, provider.base_url, provider.model, settings.max_output_tokens, settings.context_tokens, settings.max_input_chars,
            [provider.openrouter_reasoning_effort, provider.venice_reasoning_effort, provider.venice_disable_thinking,
             provider.openai_reasoning_effort, provider.anthropic_effort, provider.local_disable_thinking]]


def executor_now(repo, request) -> list | None:
    return executor_of(literary_role(repo, request.story_id)) if request.literary_scope == 'all' else None


def series_start_now(repo, request) -> str | None:
    """The start snapshot the requests read; None for a run without a model."""
    return repo.get_story(request.story_id).series_start_version_id if request.literary_scope == 'all' else None


def first_checkpoint(repo, request, plan: dict) -> dict:
    """What a queued run pins: its steps, the versions the author saw in the preview, the executor and the start snapshot."""
    steps = [] if plan['reading'] == 'book' else [item['scene_id'] for item in plan['scenes']]
    if plan['reading'] == 'book' or plan['overview']['included']:
        steps.append(BOOK)
    return {'phase': 'reading', 'executor': executor_now(repo, request), 'series_start': series_start_now(repo, request), 'reading': plan['reading'], 'pending': steps,
            'versions': plan['versions'], 'results': [], 'retried': False}
