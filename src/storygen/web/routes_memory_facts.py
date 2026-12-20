"""MEMORY-FACTS: the preview of the stable-facts pass and the author's removal of its records."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from ..domain import DomainModel, RevisionConflict

router = APIRouter()


class MemoryFactsPreview(DomainModel):
    scene_id: str | None = Field(default=None, max_length=200)


@router.post('/api/stories/{story_id}/memory-facts/preview')
def preview_memory_facts(story_id: str, body: MemoryFactsPreview, request: Request):
    from ..generation.facts_plan import readiness
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request, story_id)
    from ..run_models import RunRequest
    return readiness(request.app.state.repo, RunRequest(story_id=story_id, mode='memory_facts', scene_id=body.scene_id))


class MemoryFactChange(DomainModel):
    scene_id: str = Field(min_length=1, max_length=200)
    removed: bool
    expected_revision: int


@router.put('/api/stories/{story_id}/memory-facts/{claim_id}')
def put_memory_fact(story_id: str, claim_id: str, change: MemoryFactChange, request: Request):
    """MEMORY-FACTS-S07: the author removes a record of the layer or brings it back; CAS on the story revision."""
    from ..storage.memory_facts import set_fact_removed
    from .routes_fact_check import _refuse_bridge
    _refuse_bridge(request)
    try:
        return set_fact_removed(request.app.state.repo, story_id, change.scene_id, claim_id, change.removed, change.expected_revision)
    except RevisionConflict:
        raise
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
