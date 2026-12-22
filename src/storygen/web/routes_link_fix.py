"""CONSISTENCY-FIX: the preview and the start of «Виправити автоматично» of a link of the scene."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from ..domain import DomainModel
from .bridge_marker import FIX_OWNER_ONLY, BridgeForbidden, from_bridge

router = APIRouter()
DIGEST = r'^[a-f0-9]{64}$'


class FixPreview(DomainModel):
    fingerprint: str = Field(pattern=DIGEST)


class FixStart(DomainModel):
    request_id: str = Field(min_length=1, max_length=200)
    plan_fingerprint: str = Field(pattern=DIGEST)
    selected: list[int] = Field(max_length=20)
    drop_lost_comments: bool = Field(default=False, strict=True)


def _author_only(request: Request) -> None:
    if from_bridge(request):
        raise BridgeForbidden(FIX_OWNER_ONLY)


@router.post('/api/scenes/{scene_id}/links/{link}/fix/preview')
def preview_fix(scene_id: str, link: Literal['brief', 'prose'], body: FixPreview, request: Request):
    from ..billing.stale_refresh import refresh_for_request
    from ..generation.link_fix import fix_plan
    _author_only(request)
    repo = request.app.state.repo
    refresh_for_request(request, repo.get_scene(scene_id).story_id)
    return fix_plan(repo, scene_id, link, body.fingerprint)


@router.post('/api/scenes/{scene_id}/links/{link}/fix')
def fix_link(scene_id: str, link: Literal['brief', 'prose'], body: FixStart, request: Request):
    from ..application.link_fix import start_fix
    from ..generation.link_fix import FixRefused
    _author_only(request)
    state = request.app.state
    try:
        return start_fix(state.repo, state.coordinator, scene_id, link, **body.model_dump())
    except FixRefused as error:
        raise HTTPException(422, str(error)) from error
