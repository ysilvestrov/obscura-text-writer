"""ONBOARDING (spec 2026-12-05): bundles against the live OpenRouter catalog and the default route record."""
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from ..domain import DomainModel, RevisionConflict
from ..onboarding.ages import range_ages, write_ages
from ..onboarding.first_scenes import first_scenes
from ..onboarding.key_check import check_key
from ..onboarding.bundles import bundle_options, load_bundles, materialize
from ..onboarding.route import (ROUTE_CHANGED, ClaudeChatRoute, CodexChatRoute, DefaultRoute, RouteKind, apply_all, apply_all_preview, apply_route, load_route,
                               own_roles, require_codex_onboarding, route_failure, save_route)

router = APIRouter()


def _openrouter(request: Request):
    """A fresh client from `app.state.openrouter_client` (the browser fixture's fake OpenRouter), or None for the real
    one; fresh per call, because catalog discovery closes the client it is given."""
    factory = request.app.state.openrouter_client
    return factory() if factory is not None else None


class RouteUpdate(DomainModel):
    kind: RouteKind = 'openrouter'
    bundle_id: Literal['cheap', 'balanced', 'best'] | None = None
    budget_limit_usd: str = '5'
    run_limit_usd: str = '1'
    writing_mode: Literal['author', 'obscura', 'chat'] = 'obscura'
    expected_revision: int | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def fits_kind(self):
        if self.kind != 'openrouter':
            if self.writing_mode == 'obscura' or self.bundle_id is not None:
                client = 'Codex' if self.kind == 'codex_chat' else 'Claude'
                raise ValueError(f'Дорога {client} має лише режим «пише чат» або «Пишу сам», без комплекту')
        elif self.bundle_id is None or self.writing_mode == 'chat':
            raise ValueError('Дорога OpenRouter потребує комплекту й режиму «пише Obscura» або «Пишу сам»')
        return self


@router.get('/api/onboarding/bundles')
def bundles(request: Request):
    return bundle_options(request.app.state.repo, _openrouter(request))


@router.get('/api/onboarding/route')
def route(request: Request):
    return load_route(request.app.state.repo)


@router.put('/api/onboarding/route')
def put_route(body: RouteUpdate, request: Request):
    repo = request.app.state.repo
    if body.kind == 'codex_chat':
        require_codex_onboarding()
    current = load_route(repo)
    # A stale revision fails before the catalog call and the preset write.
    if (current.revision if current else None) != body.expected_revision:
        raise RevisionConflict(ROUTE_CHANGED)
    if body.kind == 'claude_chat':  # ONBOARDING-ROUTE-S06: no preset, bundle or limits to materialize
        return save_route(repo, ClaudeChatRoute(kind='claude_chat', revision=0, writing_mode=body.writing_mode),
                          body.expected_revision)
    if body.kind == 'codex_chat':
        return save_route(repo, CodexChatRoute(kind='codex_chat', revision=0, writing_mode=body.writing_mode),
                          body.expected_revision)
    draft = dict(kind='openrouter', revision=0, profile_id='-', profile_version=1, budget_limit_usd=body.budget_limit_usd,
                 run_limit_usd=body.run_limit_usd, writing_mode=body.writing_mode, bundle_id=body.bundle_id,
                 bundle_data_version=load_bundles().data_version)
    DefaultRoute.model_validate(draft)
    profile_id, version = materialize(repo, body.bundle_id, _openrouter(request))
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
    client = _openrouter(request)
    try:
        result = check_key(body.value, client)
    finally:
        if client is not None:  # check_key closes only a client it made itself
            client.close()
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
    from ..onboarding.wizard import load_record, wizard_story
    repo = request.app.state.repo
    return {'roles': grant_route_consent(repo, wizard_story(repo, load_record(repo)))}


class SampleIn(DomainModel):
    language: Literal['uk', 'en']


@router.post('/api/onboarding/sample')
def onboarding_sample(body: SampleIn, request: Request):
    """ONBOARDING-WIZARD (step 5): «У мене немає рукопису» — the built-in sample as a new book."""
    from ..onboarding.sample import import_sample
    return import_sample(request.app.state.repo, body.language)


class StateUpdate(DomainModel):
    expected_revision: int = Field(ge=0)
    step: Literal['way', 'claude', 'codex', 'key', 'bundle', 'mode', 'manuscript', 'first', 'result'] | None = None
    route_kind: RouteKind | None = None
    story_id: str | None = Field(default=None, max_length=200)
    extract_run_id: str | None = Field(default=None, max_length=200)
    memory_run_id: str | None = Field(default=None, max_length=200)
    dismissed: bool | None = None


@router.get('/api/onboarding/state')
def onboarding_state(request: Request):
    """ONBOARDING-WIZARD: the step and the next action of step 6, from facts."""
    from ..onboarding.wizard import wizard_state
    return wizard_state(request.app.state.repo)


@router.put('/api/onboarding/state')
def put_onboarding_state(body: StateUpdate, request: Request):
    """Only the fields sent change; a new book clears the run ids of the previous one."""
    from ..domain import now
    from ..onboarding.wizard import check_record, load_record, prune_record, save_record
    repo = request.app.state.repo
    if body.route_kind == 'codex_chat' or body.step == 'codex':
        require_codex_onboarding()
    record = load_record(repo)
    record = prune_record(repo, record)
    changes = body.model_dump(exclude_unset=True, exclude={'expected_revision', 'dismissed'})
    if 'story_id' in changes and changes['story_id'] != record.story_id:
        changes.setdefault('extract_run_id', None)
        changes.setdefault('memory_run_id', None)
    if body.dismissed is not None:
        changes['dismissed_at'] = now() if body.dismissed else None
    updated = record.model_copy(update=changes)
    check_record(repo, updated)
    return save_record(repo, updated, body.expected_revision)


@router.get('/welcome')
def welcome_page(request: Request):
    """ONBOARDING-WIZARD: the wizard page; it opens at the step the facts give."""
    from ..onboarding.wizard import wizard_state
    state = wizard_state(request.app.state.repo)
    return request.app.state.templates.TemplateResponse(request=request, name='welcome.html', context={
        'step': state['step'], 'codex_available': state['codex_available'],
    })


class ClaudeOpen(DomainModel):
    action: Literal['extract', 'memory', 'rest_extract', 'rest_memory']
    story_id: str = Field(min_length=1, max_length=200)
    restart: bool = False


@router.post('/api/onboarding/claude/open')
def onboarding_claude_open(body: ClaudeOpen, request: Request):
    """ONBOARDING-WIZARD-S15: prepare the chat's work and open Claude Desktop with the request; without Claude — 409 with
    `reason: claude_missing` and the request, so the page offers «Copy» (the work is prepared either way)."""
    from ..onboarding import claude_open
    from .localization import diagnostic, request_locale
    repo = request.app.state.repo
    story = repo.get_story(body.story_id)
    prepared = claude_open.prepare(repo, story.id, body.action, body.restart)
    locale = request_locale(request)
    text = claude_open.query(story, body.action, locale)
    payload = {'query': text, 'url': claude_open.link(text), **prepared}
    try:
        if not claude_open.claude_registered():
            raise OSError('claude:// is not registered')
        claude_open.open_link(payload['url'])
    except OSError:
        return JSONResponse({'detail': diagnostic(claude_open.CLAUDE_MISSING, locale), 'detail_original': claude_open.CLAUDE_MISSING,
                             'reason': 'claude_missing', 'opened': False, **payload}, status_code=409)
    return {'opened': True, **payload}


class CodexOpen(ClaudeOpen):
    launch: bool = True

    @model_validator(mode='after')
    def restart_is_search(self):
        if self.restart and not self.action.endswith('extract'):
            raise ValueError('Перезапуск доступний лише для пошуку персонажів')
        return self


@router.post('/api/onboarding/codex/open')
def onboarding_codex_open(body: CodexOpen, request: Request):
    """Prepare a task for local Codex; Windows activation is optional."""
    from ..onboarding import chat_open, codex_open
    from .localization import request_locale

    require_codex_onboarding()
    repo = request.app.state.repo
    story = repo.get_story(body.story_id)
    prepared = chat_open.prepare(repo, story.id, body.action, body.restart,
                                 memory_mode_error=codex_open.CHAT_MEMORY_OBSCURA)
    query = codex_open.query(story.id, body.action, request_locale(request))
    activation = codex_open.activate(query) if body.launch else 'skipped'
    return {'activation': activation, 'query': query, **prepared}
