"""DRAFT-CHAIN: the preview, start and continuation of «Чернетка з вичиткою»."""
from fastapi import APIRouter, Request
from pydantic import Field

from ..domain import DomainModel
from .bridge_marker import RUN_OWNER_ONLY, BridgeForbidden, from_bridge

router = APIRouter()
DIGEST = r'^[a-f0-9]{64}$'


class ChainStart(DomainModel):
    request_id: str = Field(min_length=1, max_length=200)
    plan_fingerprint: str = Field(pattern=DIGEST)


class ChainContinue(DomainModel):
    plan_fingerprint: str = Field(pattern=DIGEST)


def _coordinator(request: Request):
    if from_bridge(request):
        raise BridgeForbidden(RUN_OWNER_ONLY)
    return request.app.state.coordinator


def _refresh(request: Request, story_id: str) -> None:
    """The prices of the models, and the window of the model a derived literary role takes from the writer."""
    from ..authoring.blueprints import get_role_settings
    from ..billing.stale_refresh import refresh_for_request
    from ..generation.literary_settings import refresh_model_limits
    state = request.app.state
    roles = get_role_settings(state.repo, story_id)
    if 'literary' not in roles and 'writer' in roles:
        refresh_model_limits(state.repo, roles['writer'].provider, state.catalog_client_factory)
    refresh_for_request(request, story_id)


@router.get('/api/scenes/{scene_id}/draft-chain/preview')
def preview_chain(scene_id: str, request: Request):
    from ..generation.draft_chain_plan import chain_plan
    coordinator = _coordinator(request)
    _refresh(request, coordinator.repo.active_scene_story_id(scene_id))
    return chain_plan(coordinator, scene_id)


@router.post('/api/scenes/{scene_id}/draft-chain')
def start_chain(scene_id: str, body: ChainStart, request: Request):
    from ..generation.draft_chain import start
    from .routes_runs import public_run
    return public_run(start(_coordinator(request), scene_id, body.request_id, body.plan_fingerprint))


@router.get('/api/runs/{run_id}/draft-chain/preview')
def preview_rest(run_id: str, request: Request):
    from ..generation.draft_chain_plan import continue_plan
    coordinator = _coordinator(request)
    _refresh(request, coordinator.get_run(run_id).story_id)
    return continue_plan(coordinator, run_id)


@router.post('/api/runs/{run_id}/draft-chain/continue')
def continue_rest(run_id: str, body: ChainContinue, request: Request):
    from ..generation.draft_chain import continue_chain
    from .routes_runs import public_run
    return public_run(continue_chain(_coordinator(request), run_id, body.plan_fingerprint))
