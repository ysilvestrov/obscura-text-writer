"""LITERARY-EDITOR: the preview of a review of one scene. It writes nothing but the model's window from the catalog."""
from typing import Literal

from fastapi import APIRouter, Query, Request

router = APIRouter()


@router.get('/api/stories/{story_id}/literary-review/preview')
def preview_literary(story_id: str, request: Request, scene_id: str = Query(max_length=200),
                     source: Literal['draft', 'prose'] | None = None):
    from ..authoring.blueprints import get_role_settings
    from ..billing.stale_refresh import refresh_for_request
    from ..generation.literary_plan import literary_plan
    from ..generation.literary_settings import refresh_model_limits
    state = request.app.state
    state.repo.get_story(story_id)
    roles = get_role_settings(state.repo, story_id)
    if 'literary' not in roles and 'writer' in roles:  # the derived role takes the window of the writer's model
        refresh_model_limits(state.repo, roles['writer'].provider, state.catalog_client_factory)
    refresh_for_request(request, story_id)
    return literary_plan(state.repo, story_id, scene_id, source)
