"""Codex wizard requests prepare real chat work before attempting activation."""
from urllib.parse import parse_qs, urlsplit

import pytest

from storygen import build_edition
from storygen.application.chat_extract import read_session
from storygen.application.chat_memory import load_limit
from storygen.onboarding import codex_open
from storygen.onboarding.chat_open import NO_REST
from storygen.onboarding.route import CODEX_UNAVAILABLE
from storygen.web.bridge_marker import BRIDGE_HEADER
from tests.onboarding.helpers import imported_book
from tests.onboarding.test_route_apply import client  # noqa: F401
from tests.onboarding.test_wizard_claude import BOOK


@pytest.fixture
def windows_links(monkeypatch):
    links = []
    monkeypatch.setattr(codex_open, 'registered', lambda: True)
    monkeypatch.setattr(codex_open, 'open_link', links.append)
    return links


@pytest.fixture(autouse=True)
def codex_preview(monkeypatch):
    monkeypatch.setenv('OBSCURA_CODEX_ONBOARDING_PREVIEW', '1')


@pytest.fixture
def book(client):
    client.put('/api/onboarding/route', json={'kind': 'codex_chat', 'writing_mode': 'chat'})
    return imported_book(client.app.state.repo, BOOK, title='Назва рукопису & ?')


def post(client, story_id, action, *, headers=None, **fields):
    return client.post('/api/onboarding/codex/open',
                       json={'story_id': story_id, 'action': action, **fields}, headers=headers)


@pytest.mark.req('ONBOARDING-WIZARD')
@pytest.mark.parametrize(('action', 'first', 'last'), [('extract', 0, 1), ('rest_extract', 2, 2)])
def test_copy_prepares_and_continues_extract(client, book, action, first, last):
    story, scenes = book
    repo = client.app.state.repo
    response = post(client, story.id, action, launch=False)
    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {'activation', 'query', 'session'}
    assert data['activation'] == 'skipped'
    session = read_session(repo, story.id)
    assert (session.from_scene_id, session.until_scene_id) == (scenes[first].id, scenes[last].id)
    again = post(client, story.id, action, launch=False).json()['session']
    assert (again['session_id'], again['continued']) == (data['session']['session_id'], True)


@pytest.mark.req('ONBOARDING-WIZARD')
@pytest.mark.parametrize(('action', 'last'), [('memory', 1), ('rest_memory', None)])
def test_copy_prepares_memory(client, book, action, last):
    story, scenes = book
    response = post(client, story.id, action, launch=False)
    assert response.status_code == 200, response.text
    assert response.json()['limit']['until_scene_id'] == (None if last is None else scenes[last].id)


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_url_contains_only_encoded_fixed_request(client, book, windows_links):
    story, _ = book
    client.cookies.set('obscura_locale', 'en')
    data = post(client, story.id, 'extract').json()
    assert data['activation'] == 'requested'
    [url] = windows_links
    parsed = urlsplit(url)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ('codex', 'threads', '/new')
    assert parse_qs(parsed.query) == {'prompt': [data['query']]}
    assert story.title not in data['query']
    assert all(value in data['query'] for value in (story.id, 'character_extract', 'get_stage_task',
                                                   'save_stage_result', 'task_fingerprint', 'done'))
    client.cookies.clear()
    assert post(client, story.id, 'extract', launch=False).json()['query'] != data['query']


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_refusals_do_not_prepare_work(client, book, windows_links):
    story, _ = book
    repo = client.app.state.repo
    assert post(client, story.id, 'memory', restart=True).status_code == 422
    assert post(client, story.id, 'memory', headers={BRIDGE_HEADER: 'mcp'}).status_code == 403
    assert post(client, 'unknown', 'memory').status_code == 404
    assert load_limit(repo, story.id).revision == 0
    assert windows_links == []


@pytest.mark.req('ONBOARDING-WIZARD')
@pytest.mark.parametrize('action', ['memory', 'extract'])
def test_codex_store_refusal_leaves_work_unprepared(client, book, monkeypatch, windows_links, action):
    story, _ = book
    repo = client.app.state.repo
    monkeypatch.setattr(build_edition, 'current', lambda: build_edition.BuildEdition(edition='store'))

    response = post(client, story.id, action)

    assert response.status_code == 409
    assert response.json()['detail_original'] == CODEX_UNAVAILABLE
    assert load_limit(repo, story.id).revision == 0
    assert read_session(repo, story.id) is None
    assert windows_links == []


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_no_handler_keeps_prepared_work(client, book, monkeypatch, windows_links):
    story, scenes = book
    monkeypatch.setattr(codex_open, 'registered', lambda: False)

    response = post(client, story.id, 'extract')

    assert response.status_code == 200
    data = response.json()
    assert data['activation'] == 'unavailable'
    assert f'story_id={story.id}' in data['query']
    session = read_session(client.app.state.repo, story.id)
    assert (session.from_scene_id, session.until_scene_id) == (scenes[0].id, scenes[1].id)
    assert windows_links == []


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_refuses_memory_in_obscura_mode(client, book, windows_links):
    story, _ = book
    repo = client.app.state.repo
    repo.update_writing_mode(story.id, 'obscura', story.revision)

    response = post(client, story.id, 'memory')

    assert response.status_code == 400
    assert response.json()['detail_original'] == 'Некоректні дані: ' + codex_open.CHAT_MEMORY_OBSCURA
    assert load_limit(repo, story.id).revision == 0
    assert windows_links == []


@pytest.mark.req('ONBOARDING-WIZARD')
@pytest.mark.parametrize('action', ['rest_extract', 'rest_memory'])
def test_codex_refuses_empty_remainder(client, windows_links, action):
    repo = client.app.state.repo
    story, _ = imported_book(repo, BOOK[:1])

    response = post(client, story.id, action)

    assert response.status_code == 400
    assert response.json()['detail_original'] == 'Некоректні дані: ' + NO_REST
    assert read_session(repo, story.id) is None
    assert load_limit(repo, story.id).revision == 0
    assert windows_links == []


@pytest.mark.req('ONBOARDING-WIZARD')
def test_codex_os_failure_keeps_prepared_work(client, book, monkeypatch):
    story, _ = book

    def fail(_):
        raise OSError('Windows refused to launch')

    monkeypatch.setattr(codex_open, 'registered', lambda: True)
    monkeypatch.setattr(codex_open, 'open_link', fail)
    data = post(client, story.id, 'memory').json()
    assert set(data) == {'activation', 'query', 'limit'}
    assert data['activation'] == 'unavailable'
    assert load_limit(client.app.state.repo, story.id).revision == 1
