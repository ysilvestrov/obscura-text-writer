"""Codex route persistence, edition fallback and wizard work."""
import pytest

from storygen import build_edition
from storygen.onboarding.route import creation_mode, load_route
from tests.onboarding.helpers import imported_book
from tests.onboarding.test_route_apply import client  # noqa: F401
from tests.onboarding.test_wizard_claude import BOOK


@pytest.fixture(autouse=True)
def codex_preview(monkeypatch):
    monkeypatch.setenv('OBSCURA_CODEX_ONBOARDING_PREVIEW', '1')


def select(client, revision=0, **fields):
    return client.put('/api/onboarding/state', json={
        'expected_revision': revision, 'route_kind': 'codex_chat', 'step': 'codex', **fields})


def save(client, revision=None):
    return client.put('/api/onboarding/route', json={
        'kind': 'codex_chat', 'writing_mode': 'author', 'expected_revision': revision})


@pytest.mark.req('ONBOARDING-ROUTE')
def test_codex_route_writes_only_mode_and_uses_cas(client):
    assert save(client).json() == {'kind': 'codex_chat', 'revision': 1, 'writing_mode': 'author'}
    assert save(client).status_code == 409
    story_id = client.post('/api/stories', json={'title': 'Зразок'}).json()['id']
    repo = client.app.state.repo
    assert repo.get_story(story_id).writing_mode == 'author'
    assert repo.read_role_settings(story_id) == {}
    assert client.get(f'/api/stories/{story_id}/budget').json()['policy'] is None
    assert client.post('/api/onboarding/route/apply-all/preview', json={}).status_code == 400


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_wizard_recovers_route_and_book(client):
    assert select(client).status_code == 200
    assert client.get('/api/onboarding/state').json()['step'] == 'codex'
    assert save(client).status_code == 200
    story, _ = imported_book(client.app.state.repo, BOOK)
    assert select(client, 1, story_id=story.id).status_code == 200
    state = client.get('/api/onboarding/state').json()
    assert state['step'] == 'first'
    assert state['story']['id'] == story.id
    assert state['first']['executor'] == 'chat'
    assert state['first']['consent_missing'] == []
    switched = client.put('/api/onboarding/state', json={'expected_revision': 2, 'route_kind': 'openrouter', 'step': 'key'})
    assert switched.json()['story_id'] == story.id
    assert client.get('/api/onboarding/state').json()['first']['executor'] == 'model'


@pytest.mark.req('ONBOARDING-ROUTE')
def test_unavailable_build_preserves_existing_codex_route(client, monkeypatch):
    assert save(client).status_code == 200
    repo = client.app.state.repo
    monkeypatch.setattr(build_edition, 'current', lambda: build_edition.BuildEdition(edition='store'))
    assert select(client).status_code == 409
    assert save(client, 1).status_code == 409
    assert load_route(repo).model_dump() == {'kind': 'codex_chat', 'revision': 1, 'writing_mode': 'author'}
    state = client.get('/api/onboarding/state').json()
    assert (state['step'], state['codex_available']) == ('way', False)
    assert creation_mode(repo, None) == 'chat'
    assert creation_mode(repo, 'obscura') == 'obscura'
