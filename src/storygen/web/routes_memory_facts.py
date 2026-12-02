"""MEMORY-FACTS: the preview of the stable-facts pass and the author's removal of its records."""
from fastapi import APIRouter, Request
from pydantic import Field

from ..domain import DomainModel

router = APIRouter()


class MemoryFactsPreview(DomainModel):
    scene_id: str | None = Field(default=None, max_length=200)


@router.post('/api/stories/{story_id}/memory-facts/preview')
def preview_memory_facts(story_id: str, body: MemoryFactsPreview, request: Request):
    from ..generation.facts_plan import readiness
    from ..run_models import RunRequest
    return readiness(request.app.state.repo, RunRequest(story_id=story_id, mode='memory_facts', scene_id=body.scene_id))
