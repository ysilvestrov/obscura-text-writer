"""FACT-CHECK-S08: the preview and the state of the fact check, the author's dismissals and the confidence threshold."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from ..domain import DomainModel

router = APIRouter()
OWNER_ONLY = 'Знахідки відхиляє й поріг довіри змінює лише автор в Obscura'


class FactCheckPreview(DomainModel):
    scene_id: str | None = Field(default=None, max_length=200)
    again: bool = False


class FindingChange(DomainModel):
    dismissed: bool


class ThresholdChange(DomainModel):
    value: int = Field(ge=1, le=99, strict=True)
    expected_revision: int


def _refuse_bridge(request) -> None:
    from .bridge_marker import BridgeForbidden, from_bridge
    if from_bridge(request):
        raise BridgeForbidden(OWNER_ONLY)


@router.post('/api/stories/{story_id}/fact-check/preview')
def preview_fact_check(story_id: str, body: FactCheckPreview, request: Request):
    from ..generation.fact_check_plan import readiness
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request, story_id)
    from ..run_models import RunRequest
    return readiness(request.app.state.repo, RunRequest(story_id=story_id, mode='fact_check', scene_id=body.scene_id,
                                                        fact_check_again=body.again))


@router.get('/api/stories/{story_id}/fact-check')
def story_fact_check(story_id: str, request: Request):
    from ..generation.fact_check_view import story_state
    repo = request.app.state.repo
    return story_state(repo, repo.context_view(story_id))


@router.get('/api/scenes/{scene_id}/fact-check')
def scene_fact_check(scene_id: str, request: Request):
    from ..generation.fact_check_view import scene_state
    repo = request.app.state.repo
    return scene_state(repo, repo.context_view(repo.active_scene_story_id(scene_id)), scene_id)


@router.put('/api/stories/{story_id}/fact-findings/{key}')
def put_fact_finding(story_id: str, key: str, change: FindingChange, request: Request):
    from ..storage.fact_check import NO_FINDING, set_dismissed
    _refuse_bridge(request)
    try:
        return {'key': key, 'dismissed_at': set_dismissed(request.app.state.repo, story_id, key, change.dismissed).dismissed_at}
    except ValueError as error:
        if str(error) != NO_FINDING:
            raise
        raise HTTPException(404, NO_FINDING) from error


@router.put('/api/stories/{story_id}/fact-threshold')
def put_fact_threshold(story_id: str, change: ThresholdChange, request: Request):
    _refuse_bridge(request)
    story = request.app.state.repo.update_fact_threshold(story_id, change.value, change.expected_revision)
    return {'threshold': story.fact_threshold, 'revision': story.revision}
