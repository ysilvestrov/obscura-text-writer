"""The library routes (PR 3, task 4): connection, state, publish and unpublish; the token never comes back."""
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.storage import library_settings
from storygen.web.app import create_app
from tests.library.test_library_service import (COVER_CONFIRMATION, EROTICA_CONFIRMATION, PRIOR, REJECTED_TOKEN, STORED_TOKEN,
                                        TOKEN, TOKEN_MISSING, TOKEN_NAME, UNCONFIRMED, Server, accepted, rate, ready, status)


@pytest.fixture
def client(tmp_path, monkeypatch, secret_store):
    monkeypatch.delenv(TOKEN_NAME, raising=False)
    secret_store.items[TOKEN_NAME] = TOKEN
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    return TestClient(app, base_url='http://127.0.0.1')


def serve(client, *answers):
    server = Server(*answers)
    client.app.state.library_client_factory = server.factory
    return server


def book(client):
    story, scenes = ready(client.app.state.repo)
    return story.id, scenes


def test_connection_defaults_without_the_token(client):
    response = client.get('/api/library/connection')
    assert (response.status_code, response.json()) == (200, {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN})
    assert TOKEN not in response.text


def test_connection_address_is_normalized_and_kept(client):
    saved = client.put('/api/library/connection', json={'url': ' https://Lib.Example/ '})
    assert (saved.status_code, saved.json()) == (200, {'url': 'https://lib.example', 'token': STORED_TOKEN})
    assert client.get('/api/library/connection').json()['url'] == 'https://lib.example'


def test_empty_connection_address_returns_to_the_default(client):
    client.put('/api/library/connection', json={'url': 'https://lib.example'})
    assert client.put('/api/library/connection', json={'url': ''}).json()['url'] == 'https://obscurabooks.com'


def test_plain_http_address_is_refused_with_the_address_message(client):
    response = client.put('/api/library/connection', json={'url': 'http://example.com'})
    assert (response.status_code, response.json()['detail_original']) == (
        400, 'Некоректні дані: Адреса бібліотеки має бути https://… без шляху')
    assert client.get('/api/library/connection').json()['url'] == 'https://obscurabooks.com'


def test_story_state_has_no_token(client):
    story_id, _ = book(client)
    response = client.get(f'/api/stories/{story_id}/library')
    assert (response.status_code, response.json()) == (200, {
        'connection': {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN},
        'published': None, 'age_rating': '0+', 'issues': [], 'cover_key': None, 'confirmed': UNCONFIRMED})
    assert TOKEN not in response.text


def test_state_of_an_unknown_story_is_404(client):
    assert client.get('/api/stories/absent/library').status_code == 404


def test_publish_returns_the_state_with_the_book_address(client):
    story_id, _ = book(client)
    server = serve(client, accepted(201, '2026-12-16T10:00:00Z'))
    response = client.post(f'/api/stories/{story_id}/library', json={})
    expected = {'url': 'https://obscurabooks.com/books/e1', 'published_at': '2026-12-16T10:00:00Z',
                'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': server.received_sha256(), 'age_rating': '0+',
                'library_url': 'https://obscurabooks.com', 'confirmed': {'cover_key': None, 'not_erotica': False}}
    assert (response.status_code, response.json()['published']) == (200, expected)
    assert json.loads(library_settings.read_payload(client.app.state.repo, f'library:{story_id}')) == expected
    assert TOKEN not in response.text


@pytest.mark.parametrize('sexual,body,issues', [
    pytest.param(2, {}, [COVER_CONFIRMATION, EROTICA_CONFIRMATION], id='18-none'),
    pytest.param(2, {'age_neutral_cover': True}, [EROTICA_CONFIRMATION], id='18-cover-only'),
    pytest.param(1, {}, [COVER_CONFIRMATION], id='16-none'),
])
def test_age_gate_answers_422_and_sends_nothing(client, sexual, body, issues):
    story_id, scenes = book(client)
    rate(client.app.state.repo, scenes[1], sexual)
    server = serve(client)
    seen = client.get(f'/api/stories/{story_id}/library').json()['cover_key']
    response = client.post(f'/api/stories/{story_id}/library', json={**body, 'cover_key': seen})
    assert (response.status_code, response.json(), server.requests) == (422, {'issues': issues}, [])


@pytest.mark.req('LIBRARY-PUBLISH')
def test_confirmations_come_back_with_the_state(client):
    story_id, scenes = book(client)
    rate(client.app.state.repo, scenes[1], 2)
    serve(client, accepted(201, '2026-12-16T10:00:00Z'))
    seen = client.get(f'/api/stories/{story_id}/library').json()
    published = client.post(f'/api/stories/{story_id}/library', json={
        'age_neutral_cover': True, 'not_erotica': True, 'cover_key': seen['cover_key']})
    again = client.get(f'/api/stories/{story_id}/library').json()
    assert (seen['confirmed'], published.status_code, again['confirmed'], again['cover_key']) == (
        UNCONFIRMED, 200, {'age_neutral_cover': True, 'not_erotica': True}, seen['cover_key'])


def test_publish_without_a_token_answers_422(client, secret_store):
    story_id, _ = book(client)
    secret_store.items.clear()
    server = serve(client)
    response = client.post(f'/api/stories/{story_id}/library', json={'age_neutral_cover': False, 'not_erotica': False})
    assert (response.status_code, response.json(), server.requests) == (422, {'issues': [TOKEN_MISSING]}, [])


@pytest.mark.parametrize('answer,error,retry_after', [
    pytest.param(status(401, {'error': 'unauthorized'}), REJECTED_TOKEN, None, id='401'),
    pytest.param(lambda request: httpx.Response(429, json={'error': 'rate_limited'}, headers={'Retry-After': '7'}),
                 'Забагато запитів до бібліотеки. Спробуйте через 7 с.', 7, id='429'),
])
def test_library_error_answers_502_and_keeps_the_record(client, answer, error, retry_after):
    story_id, _ = book(client)
    repo = client.app.state.repo
    library_settings.write_payload(repo, f'library:{story_id}', PRIOR)
    serve(client, answer)
    response = client.post(f'/api/stories/{story_id}/library', json={})
    assert (response.status_code, response.json()) == (502, {'error': error, 'retry_after': retry_after})
    assert library_settings.read_payload(repo, f'library:{story_id}') == PRIOR
    assert TOKEN not in response.text


def test_publish_body_rejects_unknown_fields(client):
    story_id, _ = book(client)
    server = serve(client)
    response = client.post(f'/api/stories/{story_id}/library', json={'token': 'x'})
    assert (response.status_code, server.requests) == (422, [])


@pytest.mark.parametrize('code', [204, 404])
def test_delete_removes_the_record(client, code):
    story_id, _ = book(client)
    repo = client.app.state.repo
    library_settings.write_payload(repo, f'library:{story_id}', PRIOR)
    serve(client, status(code))
    response = client.delete(f'/api/stories/{story_id}/library')
    assert (response.status_code, response.json()['published']) == (200, None)
    assert library_settings.read_payload(repo, f'library:{story_id}') is None


def test_delete_with_a_rejected_token_answers_502_and_keeps_the_record(client):
    story_id, _ = book(client)
    repo = client.app.state.repo
    library_settings.write_payload(repo, f'library:{story_id}', PRIOR)
    serve(client, status(401, {'error': 'unauthorized'}))
    response = client.delete(f'/api/stories/{story_id}/library')
    assert (response.status_code, response.json()) == (502, {'error': REJECTED_TOKEN, 'retry_after': None})
    assert library_settings.read_payload(repo, f'library:{story_id}') == PRIOR


def test_delete_without_a_token_answers_422(client, secret_store):
    story_id, _ = book(client)
    secret_store.items.clear()
    server = serve(client)
    response = client.delete(f'/api/stories/{story_id}/library')
    assert (response.status_code, response.json(), server.requests) == (422, {'issues': [TOKEN_MISSING]}, [])


def test_token_is_never_in_bodies_or_logs(client, caplog):
    story_id, _ = book(client)
    server = serve(client, accepted(201, '2026-12-16T10:00:00Z'), status(401, {'error': 'unauthorized'}), status(204))
    with caplog.at_level(logging.DEBUG):
        bodies = [client.get('/api/library/connection').text, client.get(f'/api/stories/{story_id}/library').text,
                  client.post(f'/api/stories/{story_id}/library', json={}).text,
                  client.post(f'/api/stories/{story_id}/library', json={}).text,
                  client.delete(f'/api/stories/{story_id}/library').text]
    assert [request.headers['authorization'] for request in server.requests] == [f'Bearer {TOKEN}'] * 3
    assert [TOKEN in body for body in bodies] == [False] * 5
    assert TOKEN not in caplog.text


@pytest.mark.parametrize('method', ['POST', 'DELETE'])
def test_publish_and_unpublish_of_an_unknown_story_are_404(client, method):
    server = serve(client)
    response = client.request(method, '/api/stories/absent/library', json={})
    assert (response.status_code, server.requests) == (404, [])


BRIDGE = {'X-Obscura-Client': 'mcp'}
OWNER_ONLY = 'Публікує в бібліотеку лише автор в Obscura'


@pytest.mark.req('LIBRARY-PUBLISH')
@pytest.mark.parametrize('method,path,body', [
    pytest.param('PUT', '/api/library/connection', {'url': 'https://evil.example'}, id='connection'),
    pytest.param('POST', '/api/stories/{story}/library', {}, id='publish'),
    pytest.param('DELETE', '/api/stories/{story}/library', None, id='unpublish'),
])
def test_bridge_cannot_publish_unpublish_or_move_the_library(client, method, path, body):
    story_id, _ = book(client)
    repo = client.app.state.repo
    library_settings.write_payload(repo, f'library:{story_id}', PRIOR)
    server = serve(client, accepted(201, '2026-12-16T10:00:00Z'), status(204))
    response = client.request(method, path.format(story=story_id), json=body, headers=BRIDGE)
    assert (response.status_code, response.json(), server.requests) == (
        403, {'detail': OWNER_ONLY, 'detail_original': OWNER_ONLY}, [])
    assert (library_settings.read_payload(repo, f'library:{story_id}'), client.get('/api/library/connection').json()['url']) == (
        PRIOR, 'https://obscurabooks.com')


@pytest.mark.req('LIBRARY-PUBLISH')
def test_bridge_refusal_is_translated(client):
    story_id, _ = book(client)
    client.cookies.set('obscura_locale', 'en')
    response = client.post(f'/api/stories/{story_id}/library', json={}, headers=BRIDGE)
    assert (response.status_code, response.json()) == (
        403, {'detail': 'Only the author publishes to the library, in Obscura', 'detail_original': OWNER_ONLY})


@pytest.mark.req('LIBRARY-PUBLISH')
def test_bridge_still_reads_the_library_state(client):
    story_id, _ = book(client)
    connection = client.get('/api/library/connection', headers=BRIDGE)
    state = client.get(f'/api/stories/{story_id}/library', headers=BRIDGE)
    assert (connection.status_code, connection.json(), state.status_code, state.json()) == (
        200, {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN},
        200, {'connection': {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN},
              'published': None, 'age_rating': '0+', 'issues': [], 'cover_key': None, 'confirmed': UNCONFIRMED})


@pytest.mark.req('LIBRARY-PUBLISH')
def test_delete_of_a_book_the_export_cannot_capture_answers_its_state(client, monkeypatch):
    story_id, _ = book(client)
    repo = client.app.state.repo
    library_settings.write_payload(repo, f'library:{story_id}', PRIOR)
    server = serve(client, status(204))

    def capture(*args, **kwargs):
        raise ValueError('Сцену «Пролог» не вдалося прочитати')
    monkeypatch.setattr('storygen.library.package.capture', capture)
    response = client.delete(f'/api/stories/{story_id}/library')
    assert (response.status_code, response.json(), [request.method for request in server.requests]) == (
        200, {'connection': {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN}, 'published': None,
              'age_rating': None, 'issues': ['Сцену «Пролог» не вдалося прочитати'],
              'cover_key': None, 'confirmed': UNCONFIRMED}, ['DELETE'])
    assert library_settings.read_payload(repo, f'library:{story_id}') is None


@pytest.mark.req('LIBRARY-PUBLISH')
def test_token_saved_through_the_key_route_is_sent_trimmed(client, secret_store):
    story_id, _ = book(client)
    secret_store.items.clear()
    saved = client.put(f'/api/provider-keys/{TOKEN_NAME}', json={'value': '  tok  '})
    server = serve(client, accepted(201, '2026-12-16T10:00:00Z'))
    published = client.post(f'/api/stories/{story_id}/library', json={})
    assert (saved.status_code, published.status_code, [request.headers['authorization'] for request in server.requests]) == (
        200, 200, ['Bearer tok'])


ZERO = {'book': 0, 'chapter': 0, 'epub': 0, 'pdf': 0}
STATS = {'schema': 1, 'since': '2026-12-20', 'from': '2026-12-20', 'to': '2026-12-24', 'totals': ZERO, 'days': [],
         'sources': [], 'sources_omitted': 0}
STORY_STATS = {**STATS, 'edition_id': 'e1', 'title': None, 'chapters': []}
LIBRARY_STATS = {**STATS, 'books': []}


@pytest.mark.req('LIBRARY-STATS')
def test_statistics_of_a_story_and_of_the_library(client):
    story_id, _ = book(client)
    server = serve(client, status(200, STORY_STATS), status(200, LIBRARY_STATS))
    story = client.get(f'/api/stories/{story_id}/library/stats?days=7')
    library = client.get('/api/library/stats?days=all', headers=BRIDGE)
    assert (story.status_code, story.json(), library.status_code, library.json()) == (200, STORY_STATS, 200, LIBRARY_STATS)
    assert ['from' in request.url.params for request in server.requests] == [True, False]
    assert TOKEN not in story.text + library.text


@pytest.mark.req('LIBRARY-STATS')
@pytest.mark.parametrize('path', ['/api/library/stats', '/api/stories/{story}/library/stats'])
def test_statistics_refusals(client, secret_store, path):
    story_id, _ = book(client)
    url = path.format(story=story_id)
    server = serve(client, lambda request: httpx.Response(429, json={}, headers={'Retry-After': '7'}))
    period = client.get(url + '?days=8')
    limited = client.get(url)
    secret_store.items.clear()
    no_token = client.get(url)
    assert period.status_code == 422
    assert (limited.status_code, limited.json()) == (
        502, {'error': 'Забагато запитів до бібліотеки. Спробуйте через 7 с.', 'retry_after': 7})
    assert (no_token.status_code, no_token.json()) == (422, {'issues': [TOKEN_MISSING]})
    assert len(server.requests) == 1


@pytest.mark.req('LIBRARY-STATS')
def test_statistics_of_an_unknown_story_are_404(client):
    server = serve(client)
    assert (client.get('/api/stories/absent/library/stats').status_code, server.requests) == (404, [])


@pytest.mark.req('LIBRARY-STATS')
def test_the_publication_state_does_not_ask_for_statistics(client):
    story_id, _ = book(client)
    server = serve(client)
    assert (client.get(f'/api/stories/{story_id}/library').status_code, server.requests) == (200, [])
