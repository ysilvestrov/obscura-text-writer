"""ONBOARDING (spec 2026-12-05): bundles against the live OpenRouter catalog and the default route record."""
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from ..domain import DomainModel, RevisionConflict
from ..onboarding.ages import range_ages, write_ages
from ..onboarding.first_scenes import first_scenes
from ..onboarding.key_check import check_key
from ..onboarding.bundles import bundle_options, load_bundles, materialize
from ..onboarding.route import (ROUTE_CHANGED, DefaultRoute, apply_all, apply_all_preview, apply_route, load_route,
                               own_roles, route_failure, save_route)

router = APIRouter()


class RouteUpdate(DomainModel):
    bundle_id: Literal['cheap', 'balanced', 'best']
    budget_limit_usd: str = '5'
    run_limit_usd: str = '1'
    writing_mode: Literal['author', 'obscura'] = 'obscura'
    expected_revision: int | None = Field(default=None, ge=0)


@router.get('/api/onboarding/bundles')
def bundles(request: Request):
    return bundle_options(request.app.state.repo, None)


@router.get('/api/onboarding/route')
def route(request: Request):
    return load_route(request.app.state.repo)


@router.put('/api/onboarding/route')
def put_route(body: RouteUpdate, request: Request):
    repo = request.app.state.repo
    current = load_route(repo)
    # A stale revision fails before the catalog call and the preset write.
    if (current.revision if current else None) != body.expected_revision:
        raise RevisionConflict(ROUTE_CHANGED)
    draft = dict(kind='openrouter', revision=0, profile_id='-', profile_version=1, budget_limit_usd=body.budget_limit_usd,
                 run_limit_usd=body.run_limit_usd, writing_mode=body.writing_mode, bundle_id=body.bundle_id,
                 bundle_data_version=load_bundles().data_version)
    DefaultRoute.model_validate(draft)
    profile_id, version = materialize(repo, body.bundle_id, None)
    return save_route(repo, DefaultRoute.model_validate({**draft, 'profile_id': profile_id, 'profile_version': version}),
                      body.expected_revision)


@router.get('/api/stories/{story_id}/route-status')
def route_status(story_id: str, request: Request):
    repo = request.app.state.repo
    repo.get_story(story_id)
    return {'failed': route_failure(repo, story_id)}


@router.post('/api/stories/{story_id}/route/apply')
def route_apply(story_id: str, request: Request):
    repo = request.app.state.repo
    repo.get_story(story_id)
    if load_route(repo) is None:
        raise ValueError('Типову дорогу ще не збережено')
    if own_roles(repo, story_id):
        raise RevisionConflict('Твір уже має налаштовані ролі; змініть їх у налаштуваннях твору')
    return {'failed': apply_route(repo, story_id)}


class ApplyAll(DomainModel):
    revision_token: str = Field(min_length=64, max_length=64)


@router.post('/api/onboarding/route/apply-all/preview')
def route_apply_all_preview(request: Request):
    return apply_all_preview(request.app.state.repo)


@router.post('/api/onboarding/route/apply-all')
def route_apply_all(body: ApplyAll, request: Request):
    return apply_all(request.app.state.repo, body.revision_token)


class KeyIn(DomainModel):
    value: str | None = Field(default=None, max_length=4096)


@router.post('/api/onboarding/openrouter/key')
def openrouter_key(body: KeyIn, request: Request):
    result = check_key(body.value)
    if result.reason == 'env_set':
        return JSONResponse(result.model_dump(), status_code=409)
    return result


class AgesIn(DomainModel):
    expected_revision: int = Field(ge=0)
    ages: dict[str, str] = Field(min_length=1, max_length=200)


@router.post('/api/stories/{story_id}/onboarding/ages')
def onboarding_ages(story_id: str, body: AgesIn, request: Request):
    """ONBOARDING-WIZARD (step 6.3): the author's ages for the participants of the first chapters."""
    repo = request.app.state.repo
    saved = write_ages(repo, story_id, body.expected_revision, body.ages)
    view = repo.context_view(story_id)
    return {'revision': saved['revision'], 'ages': range_ages(view, view.get_story(story_id), first_scenes(view))}


@router.post('/api/onboarding/consent')
def onboarding_consent(request: Request):
    """ONBOARDING-WIZARD (step 5): MODEL-003 consent for the four models of the route preset."""
    from ..onboarding.consent import grant_route_consent
    return {'roles': grant_route_consent(request.app.state.repo)}


class SampleIn(DomainModel):
    language: Literal['uk', 'en']


@router.post('/api/onboarding/sample')
def onboarding_sample(body: SampleIn, request: Request):
    """ONBOARDING-WIZARD (step 5): «У мене немає рукопису» — the built-in sample as a new book."""
    from ..onboarding.sample import import_sample
    return import_sample(request.app.state.repo, body.language)
