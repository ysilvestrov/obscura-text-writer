"""CHARACTER-EXTRACT-S17–S19 (ONBOARDING-CLAUDE §3, §3а): the chat runs the character search and the memory of a range."""
from fastapi import APIRouter, Request
from pydantic import Field, model_validator

from ..domain import DomainModel

router = APIRouter()


class ChatSessionOpen(DomainModel):
    from_scene_id: str | None = Field(default=None, min_length=1)
    until_scene_id: str | None = Field(default=None, min_length=1)
    group_words: int | None = Field(default=None, ge=1000, le=20000, strict=True)
    extract_plan_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    restart: bool = False

    @model_validator(mode='after')
    def both_ends(self):
        if (self.from_scene_id is None) != (self.until_scene_id is None):
            from ..run_models import RANGE_BOTH_ENDS
            raise ValueError(RANGE_BOTH_ENDS)
        return self


@router.post('/api/stories/{story_id}/character-extract/chat-session')
def open_chat_session(story_id: str, body: ChatSessionOpen, request: Request):
    """Open the chat search over the plan the author saw, or continue the unfinished one over the same range."""
    from ..application.chat_extract import open_session
    return open_session(request.app.state.repo, story_id, from_scene_id=body.from_scene_id, until_scene_id=body.until_scene_id,
                        group_words=body.group_words, plan_fingerprint=body.extract_plan_fingerprint, restart=body.restart)
