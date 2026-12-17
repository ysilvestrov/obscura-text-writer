"""PUBLISH-001/002: the library address, the publication state of a story, publishing and unpublishing.

The token is set and removed through `/api/provider-keys/OBSCURA_LIBRARY_TOKEN`; no route here returns it. Preflight
issues answer 422 `{issues}`, library failures 502 `{error, retry_after}`; an invalid address is a ValueError, which the
app's handler answers with 400.
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from ..domain import DomainModel
from ..library import connection, service
from ..library.client import LibraryClient, LibraryError
from ..library.package import Confirmations

router = APIRouter()


class LibraryConnection(DomainModel):
    url: str = Field(max_length=2048)


class PublishRequest(DomainModel):
    age_neutral_cover: bool = False
    not_erotica: bool = False


def _client_factory(request: Request):
    # Tests put a client over a mock transport here.
    return getattr(request.app.state, 'library_client_factory', LibraryClient)


def _refused(error: service.PreflightFailed) -> JSONResponse:
    return JSONResponse({'issues': error.issues}, status_code=422)


def _failed(error: LibraryError) -> JSONResponse:
    return JSONResponse({'error': error.message, 'retry_after': error.retry_after}, status_code=502)


@router.get('/api/library/connection')
def get_library_connection(request: Request):
    return service.connection_state(request.app.state.repo)


@router.put('/api/library/connection')
def put_library_connection(request: Request, body: LibraryConnection):
    connection.set_url(request.app.state.repo, body.url)
    return service.connection_state(request.app.state.repo)


@router.get('/api/stories/{story_id}/library')
def get_story_library(request: Request, story_id: str):
    return service.library_state(request.app.state.repo, story_id)


@router.post('/api/stories/{story_id}/library')
def publish_story(request: Request, story_id: str, body: PublishRequest):
    confirmations = Confirmations(age_neutral_cover=body.age_neutral_cover, not_erotica=body.not_erotica)
    try:
        return service.publish_story(request.app.state.repo, story_id, confirmations, client_factory=_client_factory(request))
    except service.PreflightFailed as error:
        return _refused(error)
    except LibraryError as error:
        return _failed(error)


@router.delete('/api/stories/{story_id}/library')
def unpublish_story(request: Request, story_id: str):
    repo = request.app.state.repo
    try:
        service.unpublish_story(repo, story_id, client_factory=_client_factory(request))
    except service.PreflightFailed as error:
        return _refused(error)
    except LibraryError as error:
        return _failed(error)
    return service.library_state(repo, story_id)
