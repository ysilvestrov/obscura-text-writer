"""Local publication card and public signatures; no model dispatch."""
from typing import Literal

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response
from pydantic import Field, field_validator
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser, MultiPartException

from ..domain import DomainModel
from ..publication_models import Identifier, PublicationData
from ..publication_suggestions import SuggestionAcceptance
from ..publication.covers import MAX_BYTES
from ..publication.genres import genre_catalog
from .localization import request_locale

router=APIRouter()


class SignatureCreate(DomainModel):
    display_name: str = Field(min_length=1,max_length=300)


class SignatureUpdate(DomainModel):
    expected_revision: int = Field(ge=0)
    display_name: str | None = Field(default=None,min_length=1,max_length=300)
    archived: bool | None = None


class CoverGenerate(DomainModel):
    palette: Literal['ink','paper','wine','forest']
    title: str = Field(default='',max_length=300)
    cycle_title: str = Field(default='',max_length=300)
    cycle_number: int | None = Field(default=None,ge=1,le=1000000)
    author_ids: list[Identifier] = Field(default_factory=list,max_length=20)
    language: str = Field(default='',max_length=63)

    @field_validator('title','cycle_title','language',mode='before')
    @classmethod
    def strip_text(cls,value):
        # Same order as PublicationData: trailing spaces never trip the length limit.
        return value.strip() if isinstance(value,str) else value


class CardUpdate(DomainModel):
    expected_revision: int = Field(ge=0)
    data: PublicationData
    expected_signature_revisions: dict[str,int] = Field(default_factory=dict)
    suggestion: SuggestionAcceptance | None = None


@router.get('/stories/{story_id}/publication')
def page(story_id: str,request: Request):
    story=request.app.state.repo.get_story(story_id)
    return request.app.state.templates.TemplateResponse(request=request,name='publication.html',
        context={'story':story,'genres':sorted(genre_catalog(request_locale(request)),key=lambda g:g[1])})


@router.get('/api/publication/genres')
def genres(language: Literal['uk','en']='uk'):
    """MCP-BRIDGE: the same FB2 genre catalogue the publication page shows; codes are the same in both languages."""
    return {'genres':[{'code':code,'label':label} for code,label in genre_catalog(language)]}


@router.get('/api/publication-signatures')
def signatures(request: Request,include_archived: bool=False):
    return {'signatures':request.app.state.repo.publication('list_signatures',include_archived=include_archived)}


@router.post('/api/publication-signatures')
def create_signature(body: SignatureCreate,request: Request):
    return request.app.state.repo.publication('create_signature',display_name=body.display_name)


@router.patch('/api/publication-signatures/{id}')
def update_signature(id: str,body: SignatureUpdate,request: Request):
    return request.app.state.repo.publication('update_signature',id=id,**body.model_dump())


@router.get('/api/stories/{story_id}/publication')
def read_card(story_id: str,request: Request):
    # R16-META-S05: the hint is computed on read and never written to the card; PUT has no such field.
    from ..publication.ai_hint import READ_FAILURES, UNKNOWN_HINT, ai_involvement_hint
    repo=request.app.state.repo
    view=repo.publication('get_card',story_id=story_id)
    try:
        hint=ai_involvement_hint(repo,story_id)
    except READ_FAILURES:
        hint=dict(UNKNOWN_HINT,scenes={})
    return {**view.model_dump(mode='json'),'ai_involvement_hint':hint}


@router.put('/api/stories/{story_id}/publication')
def save_card(story_id: str,body: CardUpdate,request: Request):
    return request.app.state.repo.publication('save_card',story_id=story_id,**{
        'data':body.data,'expected_revision':body.expected_revision,
        'expected_signature_revisions':body.expected_signature_revisions,'suggestion':body.suggestion})


@router.get('/api/stories/{story_id}/publication/suggestions')
def suggestions(story_id: str,request: Request):
    from ..generation.publication_metadata import suggestions_state
    return suggestions_state(request.app.state.repo,story_id)


@router.get('/api/stories/{story_id}/publication/suggestions/readiness')
def suggestion_readiness(story_id: str,request: Request):
    from ..generation.publication_metadata import readiness
    from ..billing.stale_refresh import refresh_for_request
    from ..run_models import RunRequest
    refresh_for_request(request,story_id)
    return readiness(request.app.state.repo,RunRequest(story_id=story_id,mode='publication_suggest'),enforce_selection=False)


@router.post('/api/stories/{story_id}/publication/cover')
async def upload_cover(story_id: str,request: Request):
    repo=request.app.state.repo
    repo.get_story(story_id)
    if not request.headers.get('content-type','').lower().startswith('multipart/form-data'):
        raise ValueError('Завантажте файл як multipart/form-data')
    total=0
    async def bounded_stream():
        nonlocal total
        async for chunk in request.stream():
            total+=len(chunk)
            if total>MAX_BYTES+65536:raise MultiPartException('upload_limit')
            yield chunk
    try:
        form=await MultiPartParser(request.headers,bounded_stream(),max_files=1,max_fields=0).parse()
    except MultiPartException as exc:
        if exc.message=='upload_limit':raise HTTPException(413,'Обкладинка має бути до 10 MiB') from None
        raise ValueError('Завантажте один файл обкладинки') from None
    try:
        item=form.get('file')
        if len(form.multi_items())!=1 or not isinstance(item,UploadFile):
            raise ValueError('Оберіть один файл обкладинки')
        content=await item.read(MAX_BYTES+1)
        if len(content)>MAX_BYTES:raise HTTPException(413,'Обкладинка має бути до 10 MiB')
        return repo.publication('upload_cover',story_id=story_id,content=content)
    finally:
        await form.close()


@router.post('/api/stories/{story_id}/publication/cover/generate')
def generate_cover(story_id: str,body: CoverGenerate,request: Request):
    """R16-COVER-S03: a text cover from the passed (possibly unsaved) card fields; the card itself is unchanged."""
    return request.app.state.repo.publication('generate_cover',story_id=story_id,**body.model_dump())


@router.get('/api/stories/{story_id}/publication/covers/{id}')
def cover(story_id: str,id: str,request: Request):
    content,mime=request.app.state.repo.publication('read_cover',story_id=story_id,id=id)
    return Response(content,media_type=mime,headers={'X-Content-Type-Options':'nosniff'})
