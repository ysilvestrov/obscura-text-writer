"""ONBOARDING-ROUTE-S06 (spec 2026-12-05 §2): the Claude route gives new stories a writing mode only — no roles, budget,
consent or «apply to all»."""
import pytest

from storygen.domain import ContentRating, StoryCreate
from storygen.onboarding import route as route_module
from storygen.onboarding.consent import consent_missing, consent_models
from storygen.onboarding.route import (CLAUDE_NO_APPLY_ALL, ClaudeChatRoute, DefaultRoute, load_route, own_roles,
                                       readable_route, route_failure)
from tests.onboarding.test_route_apply import client, with_route  # noqa: F401 (fixture)

ZERO = {'sexual': 0, 'violence': 0, 'themes': 0}


def put_claude(client, mode='chat', revision=None):
    return client.put('/api/onboarding/route', json={'kind': 'claude_chat', 'writing_mode': mode, 'expected_revision': revision})


@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_saved_without_preset(client, monkeypatch):
    from storygen.web import routes_onboarding

    def forbidden(*args, **kwargs):
        raise AssertionError('the Claude route materializes no preset')
    monkeypatch.setattr(routes_onboarding, 'materialize', forbidden)
    saved = put_claude(client, 'author')
    assert saved.status_code == 200, saved.text
    assert saved.json() == {'kind': 'claude_chat', 'revision': 1, 'writing_mode': 'author'}
    assert isinstance(load_route(client.app.state.repo), ClaudeChatRoute)


@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_overwrites_openrouter_with_revision(client):
    with_route(client)
    assert put_claude(client, revision=1).json()['revision'] == 2
    assert put_claude(client, revision=1).status_code == 409
    assert client.get('/api/onboarding/route').json() == {'kind': 'claude_chat', 'revision': 2, 'writing_mode': 'chat'}


@pytest.mark.req('ONBOARDING-ROUTE')
@pytest.mark.parametrize('body', [{'kind': 'claude_chat', 'writing_mode': 'obscura'},
                                  {'kind': 'claude_chat', 'writing_mode': 'chat', 'bundle_id': 'cheap'},
                                  {'kind': 'openrouter', 'writing_mode': 'author'},
                                  {'kind': 'openrouter', 'bundle_id': 'cheap', 'writing_mode': 'chat'}])
def test_route_body_must_match_kind(client, body):
    refused = client.put('/api/onboarding/route', json={**body, 'expected_revision': None})
    assert refused.status_code == 422, refused.text
    assert load_route(client.app.state.repo) is None


@pytest.mark.req('ONBOARDING-ROUTE')
def test_new_story_on_claude_route_gets_mode_only(client):
    put_claude(client, 'author')
    created = client.post('/api/stories', json={'title': 'Нова', 'content_rating': ZERO})
    assert created.status_code == 200, created.text
    story_id = created.json()['id']
    repo = client.app.state.repo
    assert repo.get_story(story_id).writing_mode == 'author'
    assert repo.read_role_settings(story_id) == {}
    assert client.get(f'/api/stories/{story_id}/budget').json()['policy'] is None
    assert repo.onboarding('failure_get', story_id=story_id) is None
    assert client.get(f'/api/stories/{story_id}/route-status').json() == {'failed': None}


@pytest.mark.req('ONBOARDING-ROUTE')
def test_library_preselects_chat_mode(client):
    put_claude(client, 'chat')
    page = client.get('/').text
    assert '<option value="chat" selected' in page and '<option value="obscura" selected' not in page


@pytest.mark.req('ONBOARDING-ROUTE')
def test_old_failure_marker_hidden_on_claude_route(client):
    repo = client.app.state.repo
    story = repo.create_story(StoryCreate(title='Стара', content_rating=ContentRating(**ZERO)))
    repo.onboarding('failure_set', story_id=story.id, reason='Пресет типової дороги не знайдено')
    put_claude(client)
    assert route_failure(repo, story.id) is None
    assert client.get(f'/api/stories/{story.id}/route-status').json() == {'failed': None}


@pytest.mark.req('ONBOARDING-ROUTE')
def test_claude_route_has_no_consent_and_no_apply_all(client):
    repo = client.app.state.repo
    with_route(client)
    story = repo.create_story(StoryCreate(title='Відверта', content_rating=ContentRating(sexual=1, violence=0, themes=0)))
    route_module.apply_route(repo, story.id)  # the story carries the OpenRouter preset: its roles are its own on Claude
    assert consent_missing(repo, story)  # on OpenRouter the rating asks consent
    put_claude(client, revision=1)
    assert consent_missing(repo, story) == [] and consent_models(repo, story, ['memory']) == []
    assert own_roles(repo, story.id) is True
    refused = client.post('/api/onboarding/route/apply-all/preview', json={})
    assert refused.status_code == 400 and CLAUDE_NO_APPLY_ALL in refused.text


@pytest.mark.req('ONBOARDING-ROUTE')
def test_old_and_unknown_route_records(client):
    repo = client.app.state.repo
    with_route(client)
    assert type(load_route(repo)) is DefaultRoute
    with repo.write_transaction() as db:
        from storygen.storage.chat_work import write_payload_in_transaction
        from storygen.storage.onboarding_store import ROUTE_KEY
        write_payload_in_transaction(db, ROUTE_KEY, '{"kind": "mystery", "revision": 3}')
    assert readable_route(repo) is None
    assert client.post('/api/stories', json={'title': 'Нова', 'content_rating': ZERO}).status_code == 200
