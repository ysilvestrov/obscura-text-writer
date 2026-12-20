"""MEMORY-ENTITIES-S06: author edit of the entity overlay and clearing of the model marks; CAS on the story revision."""
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from ..domain import DomainModel, ExternalOrigin

router=APIRouter()


class MemoryEntitiesChange(DomainModel):
    claim_id: str = Field(min_length=1,max_length=200)
    participant_ids: list[str] = Field(default_factory=list,max_length=200)
    location_ids: list[str] | None = Field(...,max_length=200)  # required: an explicit null deletes the mark (Р6)
    expected_revision: int


class MemoryEntitiesClear(DomainModel):
    expected_revision: int


@router.put('/api/stories/{story_id}/memory-entities')
def put_memory_entities(story_id: str,change: MemoryEntitiesChange,request: Request):
    return request.app.state.repo.update_memory_entities(story_id,change.claim_id,change.participant_ids,change.location_ids,change.expected_revision)


@router.post('/api/stories/{story_id}/memory-entities/clear')
def clear_memory_entities(story_id: str,change: MemoryEntitiesClear,request: Request):
    return request.app.state.repo.clear_entity_marks(story_id,change.expected_revision)


@router.post('/api/stories/{story_id}/memory-entities/preview')
def preview_memory_entities(story_id: str,request: Request):
    from ..generation.entities_plan import readiness
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request,story_id)
    from ..run_models import RunRequest
    return readiness(request.app.state.repo,RunRequest(story_id=story_id,mode='memory_entities'))


class MemoryEntitiesChatResult(DomainModel):
    after: str | None = Field(default=None,max_length=200)
    task_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    text: str = Field(min_length=1)
    external_origin: ExternalOrigin


@router.get('/api/stories/{story_id}/memory-entities/chat-task')
def memory_entities_chat_task(story_id: str,request: Request,after: str | None=Query(default=None,max_length=200),
                              offset: int=Query(default=0,ge=0),max_chars: int=Query(default=20000,ge=1000,le=50000)):
    """MEMORY-ENTITIES-S08: the request of the first group of records after the cursor, as the model of the role «Пам'ять» gets it.
    Every writing mode (Р26): marking writes no text of the book."""
    from ..application.chat_entities import entities_task
    return entities_task(request.app.state.repo,story_id,after,offset,max_chars)


@router.post('/api/stories/{story_id}/memory-entities/chat-result')
def memory_entities_chat_result(story_id: str,body: MemoryEntitiesChatResult,request: Request):
    """MEMORY-ENTITIES-S08: the chat's answer for the group of the task; 409 for a stale task, 422 for a contract violation."""
    from ..application.chat_entities import entities_result
    from ..application.chat_stages import ChatStageRejected
    try:
        return entities_result(request.app.state.repo,story_id,body.after,body.task_fingerprint,body.text,body.external_origin)
    except ChatStageRejected as exc:
        return JSONResponse({'detail':str(exc),**exc.details},status_code=422)
