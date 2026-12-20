"""CHARACTER-EXTRACT-S17–S19 (ONBOARDING-CLAUDE §3, §3а): the chat runs the character search and the memory of a range."""
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from ..domain import DomainModel, ExternalOrigin

router = APIRouter()


class ChatSessionOpen(DomainModel):
    from_scene_id: str | None = Field(default=None, min_length=1)
    until_scene_id: str | None = Field(default=None, min_length=1)
    group_words: int | None = Field(default=None, ge=1000, le=20000, strict=True)
    extract_plan_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    restart: bool = False
    scope: Literal['all', 'places'] = 'all'  # LOCATION-ENTRIES §5: the pass over places only

    @model_validator(mode='after')
    def both_ends(self):
        if (self.from_scene_id is None) != (self.until_scene_id is None):
            from ..run_models import RANGE_BOTH_ENDS
            raise ValueError(RANGE_BOTH_ENDS)
        return self


@router.post('/api/stories/{story_id}/character-extract/chat-session')
def open_chat_session(story_id: str, body: ChatSessionOpen, request: Request):
    """Open the chat search over the plan the author saw, or continue the unfinished one over the same range and scope."""
    from ..application.chat_extract import open_session
    return open_session(request.app.state.repo, story_id, from_scene_id=body.from_scene_id, until_scene_id=body.until_scene_id,
                        group_words=body.group_words, plan_fingerprint=body.extract_plan_fingerprint, restart=body.restart,
                        scope=body.scope)


class ChatExtractResult(DomainModel):
    task_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    text: str = Field(min_length=1)
    external_origin: ExternalOrigin


@router.get('/api/stories/{story_id}/character-extract/chat-task')
def chat_extract_task(story_id: str, request: Request, offset: int = Query(default=0, ge=0),
                      max_chars: int = Query(default=20000, ge=1000, le=50000)):
    """The first pending group of the chat search; `done` and `run_id` once it is finished; 404 without a session."""
    from ..application.chat_extract import NoChatSession, extract_task
    try:
        return extract_task(request.app.state.repo, story_id, offset, max_chars)
    except NoChatSession as missing:
        return JSONResponse({'detail': str(missing)}, status_code=404)


@router.post('/api/stories/{story_id}/character-extract/chat-result')
def chat_extract_result(story_id: str, body: ChatExtractResult, request: Request):
    """The chat's answer for the group of the task: 422 lists every violation, 409 for a stale task."""
    from ..application.chat_extract import NoChatSession, extract_result
    from ..application.chat_stages import ChatStageRejected
    try:
        return extract_result(request.app.state.repo, story_id, body.task_fingerprint, body.text, body.external_origin)
    except NoChatSession as missing:
        return JSONResponse({'detail': str(missing)}, status_code=404)
    except ChatStageRejected as exc:
        return JSONResponse({'detail': str(exc), **exc.details}, status_code=422)


class ChatMemoryChange(DomainModel):
    until_scene_id: str | None = Field(default=None, min_length=1)
    expected_revision: int = Field(ge=0)


@router.get('/api/stories/{story_id}/chat-memory')
def get_chat_memory(story_id: str, request: Request):
    """The memory limit of the chat (revision 0: none — to the end of the book)."""
    from ..application.chat_memory import load_limit
    repo = request.app.state.repo
    repo.get_story(story_id)
    return load_limit(repo, story_id)


@router.put('/api/stories/{story_id}/chat-memory')
def put_chat_memory(story_id: str, body: ChatMemoryChange, request: Request):
    """Set the limit the chat builds memory to, and fill the scene casts from the names in the prose."""
    from ..application.chat_memory import set_limit
    return set_limit(request.app.state.repo, story_id, body.until_scene_id, body.expected_revision)


@router.get('/api/stories/{story_id}/memory/chat-task')
def chat_memory_task(story_id: str, request: Request, offset: int = Query(default=0, ge=0),
                     max_chars: int = Query(default=20000, ge=1000, le=50000)):
    """The memory task of the next scene up to the limit; the answer goes to `POST /api/scenes/{scene_id}/chat-result/memory`."""
    from ..application.chat_memory import memory_task
    from .bridge_marker import from_bridge, guard_scene_write, require_writable_by_chat
    if from_bridge(request):  # the mode refusal comes before anything the task itself could refuse
        require_writable_by_chat(request.app.state.repo, story_id)
    task = memory_task(request.app.state.repo, story_id, offset, max_chars)
    if not task['done']:
        guard_scene_write(request, task['scene_id'], 'memory')
    return task
