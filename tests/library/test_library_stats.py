"""LIBRARY-STATS: reading the library's counters through the client and the service."""
import json
import logging
from datetime import date
from uuid import uuid5

import httpx
import pytest

from storygen.library import connection, service, stats
from storygen.library.client import LibraryError
from storygen.publication.book import EDITION_NAMESPACE
from storygen.storage import library_settings
from storygen.storage.repository import Repository
from tests.library.test_library_service import TOKEN, TOKEN_NAME, Server, ready, status, unreachable

TODAY = date(2026, 12, 24)
UNEXPECTED = 'Бібліотека повернула неочікувану відповідь'
ZERO = {'book': 0, 'chapter': 0, 'epub': 0, 'pdf': 0}
COMMON = {'schema': 1, 'since': '2026-12-20', 'from': '2026-12-20', 'to': '2026-12-24', 'totals': {**ZERO, 'book': 3},
          'days': [{'day': '2026-12-21', **ZERO, 'book': 3}],
          'sources': [{'via': 'utm', 'source': 'x', 'campaign': 'post', **ZERO, 'book': 3}], 'sources_omitted': 0}
BOOK = {**COMMON, 'edition_id': 'e1', 'title': 'Маяк', 'chapters': [{'n': 1, 'title': 'Перша', 'count': 0},
                                                                    {'n': 7, 'title': None, 'count': 2}]}
LIBRARY = {**COMMON, 'books': [{'edition_id': 'e1', 'title': 'Маяк', **ZERO, 'book': 3}]}


@pytest.fixture(autouse=True)
def token(secret_store, monkeypatch):
    monkeypatch.delenv(TOKEN_NAME, raising=False)
    secret_store.items[TOKEN_NAME] = TOKEN
    return secret_store


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path)


def story_stats(repo, story, server, days='30'):
    return stats.story_stats(repo, story.id, days, client_factory=server.factory, today=TODAY)


def library_stats(repo, server, days='30'):
    return stats.library_stats(repo, days, client_factory=server.factory, today=TODAY)


@pytest.mark.req('LIBRARY-STATS')
@pytest.mark.parametrize('days,query', [
    ('7', 'from=2026-12-18&to=2026-12-24'),
    ('30', 'from=2026-11-25&to=2026-12-24'),
    ('90', 'from=2026-09-26&to=2026-12-24'),
    ('all', 'to=2026-12-24'),
])
def test_a_period_is_today_and_the_days_before_it(repo, days, query):
    server = Server(status(200, LIBRARY))
    assert library_stats(repo, server, days) == LIBRARY
    request = server.requests[0]
    assert (request.method, str(request.url), request.headers['authorization']) == (
        'GET', f'https://obscurabooks.com/api/stats?{query}', f'Bearer {TOKEN}')
    assert request.extensions['timeout']['read'] == 15


@pytest.mark.req('LIBRARY-STATS')
def test_a_story_is_asked_by_its_edition_id(repo):
    story, _ = ready(repo)
    server = Server(status(200, BOOK))
    assert story_stats(repo, story, server) == BOOK
    assert server.requests[0].url.path == f'/api/stats/{uuid5(EDITION_NAMESPACE, story.id)}'


@pytest.mark.req('LIBRARY-STATS')
def test_a_story_is_asked_from_the_library_it_was_published_to(repo):
    story, _ = ready(repo)
    connection.set_url(repo, 'https://second.example')
    server = Server(status(200, BOOK), status(200, BOOK), status(200, LIBRARY))
    story_stats(repo, story, server)
    library_settings.write_payload(repo, f'library:{story.id}', json.dumps({'library_url': 'https://first.example'}))
    story_stats(repo, story, server)
    library_stats(repo, server)
    assert [request.url.host for request in server.requests] == ['second.example', 'first.example', 'second.example']


@pytest.mark.req('LIBRARY-STATS')
def test_a_book_taken_down_is_named_by_the_local_story(repo):
    story, _ = ready(repo)
    mine = str(uuid5(EDITION_NAMESPACE, story.id))
    rows = [{'edition_id': mine, 'title': None, **ZERO}, {'edition_id': 'gone', 'title': None, **ZERO},
            {'edition_id': 'e1', 'title': 'Маяк', **ZERO}]
    answer = library_stats(repo, Server(status(200, {**LIBRARY, 'books': rows})))
    assert answer['books'] == [{**rows[0], 'local_title': story.title}, {**rows[1], 'local_title': None}, rows[2]]


@pytest.mark.req('LIBRARY-STATS')
def test_an_unknown_story_sends_nothing(repo):
    server = Server()
    with pytest.raises(KeyError):
        stats.story_stats(repo, 'absent', '30', client_factory=server.factory, today=TODAY)
    assert server.requests == []


@pytest.mark.req('LIBRARY-STATS')
def test_without_a_token_nothing_is_sent(repo, token):
    story, _ = ready(repo)
    token.items.clear()
    server = Server()
    with pytest.raises(service.PreflightFailed) as of_story:
        story_stats(repo, story, server)
    with pytest.raises(service.PreflightFailed) as of_library:
        library_stats(repo, server)
    assert (of_story.value.issues, of_library.value.issues, server.requests) == (
        ['Задайте токен публікації'], ['Задайте токен публікації'], [])


@pytest.mark.req('LIBRARY-STATS')
@pytest.mark.parametrize('answer,message', [
    pytest.param(status(404), 'Ця бібліотека ще не підтримує статистики', id='old-server'),
    pytest.param(status(400, {'error': 'range'}), UNEXPECTED, id='400'),
    pytest.param(status(401, {'error': 'unauthorized'}), 'Бібліотека не прийняла токен. Перевірте токен публікації.', id='401'),
    pytest.param(status(503), 'Бібліотека відповіла помилкою (503). Спробуйте пізніше.', id='503'),
    pytest.param(unreachable, "Бібліотека недоступна. Перевірте з'єднання.", id='network'),
    pytest.param(lambda request: httpx.Response(200, text='<html>'), UNEXPECTED, id='not-json'),
    pytest.param(status(200, {**LIBRARY, 'schema': 2}), UNEXPECTED, id='other-schema'),
    pytest.param(status(200, {key: value for key, value in LIBRARY.items() if key != 'books'}), UNEXPECTED, id='no-books'),
    pytest.param(status(200, {**LIBRARY, 'totals': {**ZERO, 'book': '3'}}), UNEXPECTED, id='text-count'),
    pytest.param(status(200, {**LIBRARY, 'totals': {**ZERO, 'book': -1}}), UNEXPECTED, id='negative-count'),
    pytest.param(status(200, {**LIBRARY, 'since': 'вчора'}), UNEXPECTED, id='not-a-day'),
    pytest.param(status(200, {**LIBRARY, 'since': '2026-02-31'}), UNEXPECTED, id='no-such-day'),
    pytest.param(status(200, [LIBRARY]), UNEXPECTED, id='list'),
])
def test_failures_are_named(repo, answer, message, caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(LibraryError) as error:
        library_stats(repo, Server(answer))
    assert error.value.message == message
    assert TOKEN not in caplog.text


@pytest.mark.req('LIBRARY-STATS')
def test_fields_this_version_does_not_know_are_dropped(repo):
    assert library_stats(repo, Server(status(200, {**LIBRARY, 'readers': 5}))) == LIBRARY
