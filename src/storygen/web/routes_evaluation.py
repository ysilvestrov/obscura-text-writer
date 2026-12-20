import json
from typing import Literal

from fastapi import APIRouter, Depends, Request

from ..domain import DomainModel
from ..evaluation.story_adapter import EvaluationSettings, get_evaluation_settings, require_evaluator, save_evaluation_settings, queue_evaluation, evaluation_calls, install_calibration
from ..evaluation.models import EvaluationOutcome
from ..evaluation.models import EvaluatorConfig

# BUILD-EDITION-001-S11: every evaluator route is refused (400) in an edition without the evaluator, before reading data.
router=APIRouter(dependencies=[Depends(require_evaluator)])


class EvaluateRequest(DomainModel):
    scene_id: str | None = None
    mode: str = 'scene'
    request_id: str


class CalibrationImport(DomainModel):
    outcomes: list[EvaluationOutcome]


class EvaluationPolicy(DomainModel):
    policy: Literal['off','report','pause_on_failure']


class EvaluationSettingsUpdate(EvaluationSettings):
    # Read-only metadata is accepted for GET→PUT compatibility but never trusted.
    block: dict | None = None


@router.put('/api/stories/{id}/evaluator/policy')
def policy(id: str,body: EvaluationPolicy,request: Request):
    repo=request.app.state.repo
    repo.get_story(id)
    try:settings=get_evaluation_settings(repo,id)
    except ValueError:
        settings=EvaluationSettings(config=EvaluatorConfig(provider='codex_cli',max_input_chars=100000),context_tokens=128000,policy='off')
    settings.policy=body.policy
    save_evaluation_settings(repo,id,settings)
    from ..evaluation.blocks import get_block
    return {**settings.model_dump(), 'block': get_block(repo, id, settings.config)}


@router.post('/api/stories/{id}/evaluator/calibration')
def calibration(id: str,body: CalibrationImport,request: Request):
    repo=request.app.state.repo
    settings=get_evaluation_settings(repo,id)
    settings.profile=install_calibration(repo,settings.config,body.outcomes)
    save_evaluation_settings(repo,id,settings)
    return settings


@router.get('/api/stories/{id}/evaluator')
def config(id: str,request: Request):
    from ..evaluation.blocks import get_block
    repo = request.app.state.repo
    settings = get_evaluation_settings(repo, id)
    return {**settings.model_dump(), 'block': get_block(repo, id, settings.config)}


@router.put('/api/stories/{id}/evaluator')
def configure(id: str,body: EvaluationSettingsUpdate,request: Request):
    settings = EvaluationSettings.model_validate(body.model_dump(exclude={'block'}))
    save_evaluation_settings(request.app.state.repo,id,settings)
    return settings


@router.get('/api/stories/{id}/evaluate/readiness')
def evaluate_readiness(id: str,request: Request,mode: Literal['scene','edit_pair','story'],scene_id: str | None = None):
    # BUDGET-001: read-only; the calls the evaluation would make and their upper bound. An evaluation that cannot start
    # (it is off or blocked, nothing to evaluate) is refused here as in the queue, so it has no price.
    from ..billing.stale_refresh import refresh_for_request
    from ..evaluation.blocks import require_available
    from ..generation.audit_cost import evaluator_calls, plan_bound
    refresh_for_request(request,id)
    repo=request.app.state.repo
    settings=get_evaluation_settings(repo,id)
    if settings.policy=='off':raise ValueError('Оцінювання вимкнено')
    require_available(repo,id,settings.config)
    calls=evaluation_calls(repo,id,scene_id,mode,settings.config)
    return {'calls':calls,'evaluator':settings.config.model_dump(include={'provider','model'}),
            'cost':plan_bound(repo,[evaluator_calls(settings.config,calls)])}


@router.post('/api/stories/{id}/evaluate')
def enqueue(id: str,body: EvaluateRequest,request: Request):
    if body.mode not in {'scene','edit_pair','story'}:raise ValueError('Невідомий режим оцінювання')
    settings=get_evaluation_settings(request.app.state.repo,id)
    if settings.policy=='off':raise ValueError('Оцінювання вимкнено')
    return queue_evaluation(request.app.state.coordinator,id,body.scene_id,body.mode,body.request_id)


@router.get('/api/stories/{id}/evaluations')
def reports(id: str,request: Request):
    repo=request.app.state.repo
    repo.get_story(id)
    return {'evaluations':[{'version':ref,'outcome':json.loads(repo.read_text(ref.id))} for ref in repo.list_versions(id,kind='evaluation')]}
