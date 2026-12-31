"""DRAFT-CHAIN: what the author agrees to before «Чернетка з вичиткою» — the models, limits and rates of its steps and the bound."""
import hashlib
import json

from ..run_models import CHAIN_STEPS, RunRequest
from .audit_cost import CLOUD, agreed_cost, plan_bound, role_calls
from .literary_plan import executor_of
from .typical_cost import expected_passes

STEP_ROLES = {'draft': 'writer', 'edit': 'editor', 'literary': 'literary', 'rewrite': 'writer'}
RATES = ('input_per_million', 'output_per_million', 'request_usd')
ACTIVE = frozenset({'queued', 'running', 'pause_requested', 'cancellation_requested'})
SCENE_BUSY = 'У цій сцені вже йде запуск; дочекайтеся його завершення або зупиніть його'
CHAIN_BUSY = 'У цьому творі вже йде чернетка з вичиткою; дочекайтеся її завершення або зупиніть її'
NOT_FOR_BIBLE = 'У книзі світу чернетка з вичиткою недоступна'
IMPORT_WAITS = 'Спершу перегляньте правки редактора з DOCX у цій сцені'
REPLACES_CHAIN = 'У цій сцені є незакінчена вичитка. Після нового запуску продовжити її не можна буде.'

REPLACES_DRAFT = 'Чернетку сцени змінено після початку; крок 1 напише замість неї нову.'


def chain_roles(repo, view, scene_id: str) -> dict:
    """The settings each role of the chain runs this scene with; None for a role that is not set."""
    from ..authoring.blueprints import get_role_settings
    from .literary_settings import literary_role
    from .role_routing import settings_for
    roles = get_role_settings(repo, view.story.id)
    writer = roles.get('writer')
    return {'writer': settings_for(writer, 'writer', view.story, view.get_scene(scene_id)) if writer else None,
            'editor': roles.get('editor'), 'literary': literary_role(repo, view.story.id)}


def _rates(repo, settings) -> dict | None:
    """The stored rates of a cloud model, current or not: an expired tariff is not a dearer one."""
    provider = settings.provider
    if provider.provider not in CLOUD:
        return None
    raw = repo.billing('tariff_get', provider=provider.provider, model=provider.model, base_url=provider.base_url)
    if not raw:
        return None
    # `ceiling_*`: what the bound is counted with; the rate itself when the tariff has no ceiling
    return {**{name: str(raw.get(name) or 0) for name in RATES},
            **{'ceiling_' + name: str(raw.get('ceiling_' + name) or raw.get(name) or 0) for name in RATES}}


def executors_now(repo, view, scene_id: str) -> dict:
    result = {}
    for role, settings in chain_roles(repo, view, scene_id).items():
        if settings is None:
            continue
        result[role] = {'executor': executor_of(settings), 'rates': _rates(repo, settings)}
        if role == 'editor':
            result[role]['edit_pass_limit'] = settings.edit_pass_limit
    return result


def agreed(approved: dict, now: dict, role: str, rates: bool = True) -> bool:
    """The role is the one the author saw, and no rate of it went up (`rates`)."""
    from decimal import Decimal
    before, after = approved.get(role), now.get(role)
    if before is None or after is None or {**before, 'rates': None} != {**after, 'rates': None}:
        return False
    if not rates:
        return True
    if before['rates'] is None or after['rates'] is None:
        return before['rates'] == after['rates']
    return all(Decimal(after['rates'][name]) <= Decimal(before['rates'][name]) for name in before['rates'])


def _refusal(coordinator, view, scene, roles, steps) -> str | None:
    """The first reason the steps cannot run, but for the readiness of the first one."""
    from ..characters.extract_plan import NO_BUDGET_LIMIT
    from ..providers.policy import ModelPolicyBlocked, request_rating
    from ..storage.literary_store import awaits_import
    from ..writing_mode import AUTHOR_WRITES
    from .draft_chain import story_chain_active
    from .literary_plan import RUNNING
    from .literary_settings import NO_ROLE
    from .readiness import _check_model_policy
    repo, story = coordinator.repo, view.story
    if story.series_bible:
        return NOT_FOR_BIBLE
    if story.writing_mode == 'author':
        return AUTHOR_WRITES
    if awaits_import(repo, scene):
        return IMPORT_WAITS
    runs = [run for run in coordinator.list_runs(story.id) if run.state in ACTIVE]
    if story_chain_active(coordinator, story.id):
        return CHAIN_BUSY
    if any(run.request.scene_id == scene.id or any(task.get('scene_id') == scene.id for task in run.tasks[run.cursor:]) for run in runs):
        return SCENE_BUSY
    if any(run.request.mode == 'literary' for run in runs):
        return RUNNING
    for role in dict.fromkeys(STEP_ROLES[step] for step in steps):
        settings = roles[role]
        if settings is None or not settings.provider.model.strip():
            return NO_ROLE if role == 'literary' else 'Роль не налаштовано: ' + role
        try:
            _check_model_policy(repo, role, settings.provider, request_rating(view, story, [scene.id]))
        except ModelPolicyBlocked as blocked:
            return str(blocked)
        if settings.provider.provider in CLOUD and repo.billing('summary', scope='story:' + story.id)['limit_nanos'] is None:
            return NO_BUDGET_LIMIT
    return None


def _plan(coordinator, view, scene, calls: dict[str, int], first_reason, warnings, extra) -> dict:
    """`calls` — the steps left with their greatest number of calls; `first_reason()` — the refusal of the first one."""
    repo = coordinator.repo
    roles = chain_roles(repo, view, scene.id)
    reason = _refusal(coordinator, view, scene, roles, calls) or first_reason()
    known = [(step, roles[STEP_ROLES[step]], count) for step, count in calls.items() if roles[STEP_ROLES[step]] is not None]
    result = {'ready': reason is None, 'reason': reason, 'warnings': warnings,
              'steps': [{'step': step, 'role': STEP_ROLES[step], 'provider': settings.provider.provider, 'model': settings.provider.model,
                         'calls': count} for step, settings, count in known],
              'calls': sum(calls.values()), 'cost': plan_bound(repo, [
                  role_calls(settings, count, stage=step, expected=_expected(step, settings, count)) for step, settings, count in known]),
              'replaces_prose': bool(scene.heads.get('prose')) and bool({'draft', 'edit'} & calls.keys()), **extra}
    payload = {key: result[key] for key in ('steps', 'calls', 'cost', 'replaces_prose', 'warnings', *extra)}
    payload['cost'] = agreed_cost(result['cost'])
    payload['executors'] = executors_now(repo, view, scene.id)
    payload['budget_limit_nanos'] = repo.billing('summary', scope='story:' + view.story.id)['limit_nanos']
    result['plan_fingerprint'] = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return result


def _expected(step: str, settings, count: int) -> int:
    """The calls a usual run makes of a step: no retry, and the usual passes of the editor loop."""
    return expected_passes(settings.edit_pass_limit, count) if step == 'edit' else min(1, count)


def step_calls(step: str, edit_pass_limit: int) -> int:
    """The draft has one automatic retry, the literary editor asks an unusable answer once more."""
    return {'draft': 2, 'edit': edit_pass_limit, 'literary': 2, 'rewrite': 1}[step]


def chain_plan(coordinator, scene_id: str) -> dict:
    """The preview of a new chain; reads only."""
    from .draft_chain import unfinished_in_scene
    from .edit_pass import DEFAULT_LIMIT
    from .readiness import preview
    repo = coordinator.repo
    story_id = repo.active_scene_story_id(scene_id)
    view = repo.context_view(story_id)
    scene = view.get_scene(scene_id)
    editor = chain_roles(repo, view, scene_id)['editor']
    limit = editor.edit_pass_limit if editor else DEFAULT_LIMIT
    warnings = [REPLACES_CHAIN] if unfinished_in_scene(coordinator, story_id, scene_id) else []
    return _plan(coordinator, view, scene, {step: step_calls(step, limit) for step in CHAIN_STEPS},
                 lambda: preview(repo, RunRequest(story_id=story_id, scene_id=scene_id, mode='stage', stage='draft'), view)['reason'],
                 warnings, {'scene_id': scene_id})


def continue_plan(coordinator, run_id: str) -> dict:
    """The preview of the steps left; `retries_step` — the step that failed or was skipped is paid for once more."""
    from .draft_chain import CANNOT_CONTINUE, can_continue, draft_changed, next_move, review_refusal
    from .readiness import pending_preview
    repo = coordinator.repo
    run = coordinator.get_run(run_id)
    if not can_continue(coordinator, run):
        raise ValueError(CANNOT_CONTINUE)
    view = repo.context_view(run.story_id)
    scene = view.get_scene(run.request.scene_id)
    editor = chain_roles(repo, view, scene.id)['editor']
    move, steps = next_move(run)
    calls = {step: step_calls(step, editor.edit_pass_limit if editor else run.request.edit_pass_limit) for step in steps}
    pending = pending_preview(repo, run) if move == 'resume' else None
    if pending is not None:
        calls[steps[0]] = pending['calls']
    retries = move == 'retry' or pending is not None and run.state != 'paused' and pending['calls'] > 0
    warnings = [REPLACES_DRAFT] if steps[:1] == ['draft'] and draft_changed(repo, run) else []

    def first_reason():
        if move == 'retry' or steps[:1] == ['literary'] and move == 'resume' and run.checkpoint['pending']:
            refusal = review_refusal(repo, run)
            if refusal is not None:
                return refusal
        return pending['reason'] if pending is not None else None

    return _plan(coordinator, view, scene, calls, first_reason, warnings,
                 {'run_id': run.id, 'retries_step': steps[0] if retries else None})
