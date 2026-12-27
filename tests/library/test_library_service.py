"""Publishing to and unpublishing from the Obscura library through the service (PR 3, task 4)."""
import hashlib
import io
import json
import logging
import threading
from uuid import uuid5

import httpx
import pytest
from PIL import Image

from storygen.domain import ContentRating
from storygen.generation.dependencies import save_manual_prose
from storygen.library import service
from storygen.library.client import LibraryClient, LibraryError
from storygen.library.package import Confirmations
from storygen.publication import book as book_module
from storygen.publication.book import EDITION_NAMESPACE
from storygen.publication_models import PublicationData
from storygen.storage import library_settings
from storygen.storage.repository import Repository
from tests.library.test_client import parts_of
from tests.library.test_package import save_card, upload_cover, written

TOKEN = 'tok-LIB-777-synthetic'
TOKEN_NAME = 'OBSCURA_LIBRARY_TOKEN'
BOOK_URL = 'https://obscurabooks.com/books/e1'
PRIOR = ('{"url":"https://obscurabooks.com/books/old","published_at":"2026-01-01T00:00:00Z",'
         '"updated_at":"2026-01-02T00:00:00Z","package_sha256":"old","age_rating":"0+"}')
COVER_CONFIRMATION = 'Підтвердьте, що назва, обкладинка й анотація без вікових обмежень'
EROTICA_CONFIRMATION = 'Підтвердьте, що твір не присвячено еротиці'
TOKEN_MISSING = 'Задайте токен публікації'
REJECTED_TOKEN = 'Бібліотека не прийняла токен. Перевірте токен публікації.'
UNCONFIRMED = {'age_neutral_cover': False, 'not_erotica': False}
NOTHING_CONFIRMED = {'cover_key': None, 'not_erotica': False}
STORED_TOKEN = {'source': 'store', 'stored': True, 'store_available': True}


@pytest.fixture(autouse=True)
def token(secret_store, monkeypatch):
    monkeypatch.delenv(TOKEN_NAME, raising=False)
    secret_store.items[TOKEN_NAME] = TOKEN
    return secret_store


def ready(repo, **fields):
    """A rated flat book of three scenes with a full card: (story, scenes)."""
    story, scenes, _ = written(repo)
    save_card(repo, story, upload_cover(repo, story), **fields)
    return story, scenes


def confirm(repo, story, **ticks):
    """What the block sends: the ticks and the key of the state the author sees."""
    return Confirmations(**ticks, cover_key=service.library_state(repo, story.id)['cover_key'])


def edit_card(repo, story, **fields):
    card = repo.publication('get_card', story_id=story.id).card
    data = PublicationData(**{**card.model_dump(include=set(PublicationData.model_fields)), **fields})
    repo.publication('save_card', story_id=story.id, data=data, expected_revision=card.revision,
                     expected_signature_revisions={author: 0 for author in data.author_ids})


def rate(repo, scene, sexual):
    scene = repo.get_scene(scene.id)
    repo.update_scene_rating(scene.id, ContentRating(sexual=sexual, violence=0, themes=0), scene.revision)


class Server:
    """A library behind a mock transport: answers in order and keeps every request."""

    def __init__(self, *answers):
        self.requests = []
        self.answers = list(answers)

    def handle(self, request):
        self.requests.append(request)
        return self.answers.pop(0)(request)

    def factory(self, url, token):
        return LibraryClient(url, token, transport=httpx.MockTransport(self.handle))

    def received_sha256(self, index=0):
        return hashlib.sha256(parts_of(self.requests[index])[0][3]).hexdigest()


def accepted(status, updated_at, url=BOOK_URL):
    """The server hashes the manifest part it received and echoes the hash, as PUBLISH-001 does."""
    def answer(request):
        manifest = parts_of(request)[0][3]
        return httpx.Response(status, json={'url': url, 'updated_at': updated_at,
                                            'package_sha256': hashlib.sha256(manifest).hexdigest()})
    return answer


def status(code, body=None):
    return lambda request: httpx.Response(code, json=body)


def unreachable(request):
    raise httpx.ConnectError(f'cannot connect with Bearer {TOKEN}')


def record(repo, story):
    return library_settings.read_payload(repo, f'library:{story.id}')


def test_first_publication_records_the_answer(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    server = Server(accepted(201, '2026-12-16T10:00:00Z'))
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    expected = {'url': BOOK_URL, 'published_at': '2026-12-16T10:00:00Z', 'updated_at': '2026-12-16T10:00:00Z',
                'package_sha256': server.received_sha256(), 'age_rating': '0+', 'library_url': 'https://obscurabooks.com',
                'confirmed': NOTHING_CONFIRMED}
    assert state['published'] == expected
    assert json.loads(record(repo, story)) == expected
    request = server.requests[0]
    assert (request.method, request.url.scheme, request.url.host, request.headers['authorization']) == (
        'PUT', 'https', 'obscurabooks.com', f'Bearer {TOKEN}')


def test_publication_goes_to_the_configured_library(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    service.connection.set_url(repo, 'http://127.0.0.1:8787/')
    server = Server(accepted(201, '2026-12-16T10:00:00Z'))
    service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (server.requests[0].url.host, server.requests[0].url.port) == ('127.0.0.1', 8787)


def test_republication_keeps_published_at_and_moves_updated_at(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), accepted(200, '2026-12-17T08:30:00Z'))
    service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert state['published'] == {'url': BOOK_URL, 'published_at': '2026-12-16T10:00:00Z',
                                  'updated_at': '2026-12-17T08:30:00Z', 'package_sha256': server.received_sha256(1),
                                  'age_rating': '0+', 'library_url': 'https://obscurabooks.com',
                                  'confirmed': NOTHING_CONFIRMED}


def test_republication_over_an_earlier_record_keeps_its_published_at(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    server = Server(accepted(200, '2026-12-17T08:30:00Z'))
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (state['published']['published_at'], state['published']['updated_at']) == (
        '2026-01-01T00:00:00Z', '2026-12-17T08:30:00Z')


WRONG_SHA = lambda request: httpx.Response(200, json={'url': BOOK_URL, 'updated_at': '2026-12-17T08:30:00Z',
                                                     'package_sha256': 'f' * 64})


@pytest.mark.parametrize('answer,message,code', [
    pytest.param(unreachable, "Бібліотека недоступна. Перевірте з'єднання.", None, id='network'),
    pytest.param(status(401, {'error': 'unauthorized'}), REJECTED_TOKEN, 401, id='401'),
    pytest.param(status(503, {'error': 'down'}), 'Бібліотека відповіла помилкою (503). Спробуйте пізніше.', 503, id='503'),
    pytest.param(WRONG_SHA, 'Бібліотека повернула інший відбиток пакета', None, id='other-sha'),
])
def test_failed_publication_leaves_the_earlier_record_byte_for_byte(tmp_path, answer, message, code):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    server = Server(answer)
    with pytest.raises(LibraryError) as error:
        service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (error.value.message, error.value.status, len(server.requests)) == (message, code, 1)
    assert record(repo, story) == PRIOR


def test_failed_first_publication_writes_no_record(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    with pytest.raises(LibraryError):
        service.publish_story(repo, story.id, Confirmations(), client_factory=Server(status(401)).factory)
    assert record(repo, story) is None


@pytest.mark.parametrize('sexual,ticks,issues', [
    pytest.param(2, {}, [COVER_CONFIRMATION, EROTICA_CONFIRMATION], id='18-none'),
    pytest.param(2, {'age_neutral_cover': True}, [EROTICA_CONFIRMATION], id='18-cover-only'),
    pytest.param(2, {'not_erotica': True}, [COVER_CONFIRMATION], id='18-erotica-only'),
    pytest.param(1, {}, [COVER_CONFIRMATION], id='16-none'),
])
def test_age_gate_stops_before_any_request(tmp_path, sexual, ticks, issues):
    repo = Repository(tmp_path)
    story, scenes = ready(repo)
    rate(repo, scenes[1], sexual)
    server = Server()
    with pytest.raises(service.PreflightFailed) as error:
        service.publish_story(repo, story.id, confirm(repo, story, **ticks), client_factory=server.factory)
    assert (error.value.issues, server.requests, record(repo, story)) == (issues, [], None)


@pytest.mark.parametrize('sexual,ticks,rating', [
    pytest.param(2, {'age_neutral_cover': True, 'not_erotica': True}, '18+', id='18'),
    pytest.param(1, {'age_neutral_cover': True}, '16+', id='16'),
])
def test_confirmed_adult_book_is_sent_and_recorded_with_its_rating(tmp_path, sexual, ticks, rating):
    repo = Repository(tmp_path)
    story, scenes = ready(repo)
    rate(repo, scenes[1], sexual)
    server = Server(accepted(201, '2026-12-16T10:00:00Z'))
    state = service.publish_story(repo, story.id, confirm(repo, story, **ticks), client_factory=server.factory)
    assert (len(server.requests), state['published']['age_rating'], json.loads(parts_of(server.requests[0])[0][3])['age_rating']) == (
        1, rating, rating)


def test_publication_without_a_token_is_a_preflight_issue(tmp_path, token):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    token.items.clear()
    server = Server()
    with pytest.raises(service.PreflightFailed) as error:
        service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (error.value.issues, server.requests) == ([TOKEN_MISSING], [])


def test_token_from_the_environment_wins(tmp_path, token, monkeypatch):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    monkeypatch.setenv(TOKEN_NAME, 'env-token-1')
    server = Server(accepted(201, '2026-12-16T10:00:00Z'))
    service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert server.requests[0].headers['authorization'] == 'Bearer env-token-1'


def test_token_with_non_ascii_characters_is_refused_before_any_request(tmp_path, token):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    token.items[TOKEN_NAME] = 'токен'
    server = Server()
    with pytest.raises(LibraryError) as error:
        service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (error.value.message, server.requests, record(repo, story)) == (
        'Токен публікації містить недопустимі символи. Скопіюйте його ще раз.', [], PRIOR)


SERVICE_LOGGER = 'storygen.library.service'


def service_records(caplog):
    return [(level, message) for name, level, message in caplog.record_tuples if name == SERVICE_LOGGER]


def test_publication_log_names_story_status_and_fingerprint_only(tmp_path, caplog):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), status(401, {'error': 'unauthorized'}))
    with caplog.at_level(logging.DEBUG):
        service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
        with pytest.raises(LibraryError):
            service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    sent = server.received_sha256(0)
    assert server.requests[1].headers['authorization'] == f'Bearer {TOKEN}'
    assert service_records(caplog) == [
        (logging.INFO, f'library_publish story_id={story.id} status=201 package_sha256={sent}'),
        (logging.WARNING, f'library_publish story_id={story.id} status=401 package_sha256={server.received_sha256(1)}'),
    ]
    assert TOKEN not in caplog.text


def test_state_of_an_unpublished_ready_book(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    state = service.library_state(repo, story.id)
    assert state == {'connection': {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN},
                     'published': None, 'age_rating': '0+', 'issues': [], 'cover_key': None, 'confirmed': UNCONFIRMED}
    assert TOKEN not in json.dumps(state)


def test_state_lists_issues_without_the_confirmations(tmp_path, token):
    repo = Repository(tmp_path)
    story, scenes = ready(repo, annotation='')
    rate(repo, scenes[1], 2)
    token.items.clear()
    state = service.library_state(repo, story.id)
    cover = repo.publication('get_card', story_id=story.id).cover.sha256
    assert state.pop('cover_key') == hashlib.sha256(f'["18+","Публічна назва","","{cover}"]'.encode()).hexdigest()
    assert state == {
        'connection': {'url': 'https://obscurabooks.com', 'token': {'source': None, 'stored': False, 'store_available': True}},
        'published': None, 'age_rating': '18+', 'issues': ['Додайте анотацію', TOKEN_MISSING],
        'confirmed': UNCONFIRMED}


def test_state_shows_the_record(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    assert service.library_state(repo, story.id)['published'] == {
        'url': 'https://obscurabooks.com/books/old', 'published_at': '2026-01-01T00:00:00Z',
        'updated_at': '2026-01-02T00:00:00Z', 'package_sha256': 'old', 'age_rating': '0+'}


def test_state_of_an_unknown_story_is_missing(tmp_path):
    with pytest.raises(KeyError):
        service.library_state(Repository(tmp_path), 'absent')


@pytest.mark.parametrize('code', [204, 404])
def test_unpublish_removes_the_record(tmp_path, code):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    server = Server(status(code))
    assert service.unpublish_story(repo, story.id, client_factory=server.factory) is None
    request = server.requests[0]
    assert (request.method, request.url.path, request.headers['authorization']) == (
        'DELETE', f'/api/books/{uuid5(EDITION_NAMESPACE, story.id)}', f'Bearer {TOKEN}')
    assert record(repo, story) is None


def test_unpublish_without_a_record_still_asks_the_library(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    server = Server(status(204))
    service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert (len(server.requests), record(repo, story)) == (1, None)


@pytest.mark.parametrize('answer,message', [
    pytest.param(status(401, {'error': 'unauthorized'}), REJECTED_TOKEN, id='401'),
    pytest.param(unreachable, "Бібліотека недоступна. Перевірте з'єднання.", id='network'),
])
def test_failed_unpublish_keeps_the_record(tmp_path, answer, message):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    with pytest.raises(LibraryError) as error:
        service.unpublish_story(repo, story.id, client_factory=Server(answer).factory)
    assert (error.value.message, record(repo, story)) == (message, PRIOR)


def test_unpublish_without_a_token_sends_nothing(tmp_path, token):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    token.items.clear()
    server = Server()
    with pytest.raises(service.PreflightFailed) as error:
        service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert (error.value.issues, server.requests, record(repo, story)) == ([TOKEN_MISSING], [], PRIOR)


def test_unpublish_of_an_unknown_story_is_missing(tmp_path):
    server = Server()
    with pytest.raises(KeyError):
        service.unpublish_story(Repository(tmp_path), 'absent', client_factory=server.factory)
    assert server.requests == []


def test_unpublish_log(tmp_path, caplog):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    with caplog.at_level(logging.DEBUG):
        service.unpublish_story(repo, story.id, client_factory=Server(status(404)).factory)
    assert service_records(caplog) == [(logging.INFO, f'library_unpublish story_id={story.id} status=404 package_sha256=old')]
    assert TOKEN not in caplog.text


def counted_captures(monkeypatch, *effects):
    """Replaces the capture in the package and the service; the n-th effect runs right after the n-th capture."""
    calls = []
    real = book_module.capture
    pending = iter(effects)

    def capture(*args, **kwargs):
        result = real(*args, **kwargs)
        calls.append(args[1])
        next(pending, lambda: None)()
        return result
    monkeypatch.setattr('storygen.library.package.capture', capture)
    return calls


def test_publication_judges_and_sends_one_snapshot(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    story, scenes = ready(repo)
    # The book turns 18+ right after the first capture; the judged 0+ snapshot is the one sent. The second capture is
    # the state returned after the publication, which already sees 18+.
    calls = counted_captures(monkeypatch, lambda: rate(repo, scenes[1], 2))
    server = Server(accepted(201, '2026-12-16T10:00:00Z'))
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert (calls, json.loads(parts_of(server.requests[0])[0][3])['age_rating'], state['published']['age_rating'],
            state['age_rating']) == ([story.id, story.id], '0+', '0+', '18+')


def test_state_captures_once(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    calls = counted_captures(monkeypatch)
    service.library_state(repo, story.id)
    assert calls == [story.id]


@pytest.mark.parametrize('action,event,sha', [
    pytest.param(lambda repo, story, factory: service.publish_story(repo, story.id, Confirmations(), client_factory=factory),
                 'library_publish', 'None', id='publish'),
    pytest.param(lambda repo, story, factory: service.unpublish_story(repo, story.id, client_factory=factory),
                 'library_unpublish', 'old', id='unpublish'),
])
def test_refused_token_is_logged(tmp_path, token, caplog, action, event, sha):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    token.items[TOKEN_NAME] = 'токен'
    with caplog.at_level(logging.DEBUG), pytest.raises(LibraryError):
        action(repo, story, Server().factory)
    assert service_records(caplog) == [(logging.WARNING, f'{event} story_id={story.id} status=None package_sha256={sha}')]
    assert 'токен' not in caplog.text


PARTIAL = '{"url":"https://obscurabooks.com/books/old"}'


def test_publication_over_a_partial_record_starts_published_at_again(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PARTIAL)
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=Server(accepted(200, '2026-12-17T08:30:00Z')).factory)
    assert (state['published']['published_at'], state['published']['updated_at']) == ('2026-12-17T08:30:00Z', '2026-12-17T08:30:00Z')


def test_unpublish_over_a_partial_record(tmp_path, caplog):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PARTIAL)
    with caplog.at_level(logging.DEBUG):
        service.unpublish_story(repo, story.id, client_factory=Server(status(204)).factory)
    assert (record(repo, story), service_records(caplog)) == (
        None, [(logging.INFO, f'library_unpublish story_id={story.id} status=204 package_sha256=None')])


BROKEN_SNAPSHOT = 'Сцену «Пролог» не вдалося прочитати'


def broken_capture(monkeypatch):
    """A book the export cannot capture: every capture raises the ValueError the export raises for it."""
    def capture(*args, **kwargs):
        raise ValueError(BROKEN_SNAPSHOT)
    monkeypatch.setattr('storygen.library.package.capture', capture)


def test_state_of_a_book_the_export_cannot_capture_lists_the_reason(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    broken_capture(monkeypatch)
    assert service.library_state(repo, story.id) == {
        'connection': {'url': 'https://obscurabooks.com', 'token': STORED_TOKEN},
        'published': {'url': 'https://obscurabooks.com/books/old', 'published_at': '2026-01-01T00:00:00Z',
                      'updated_at': '2026-01-02T00:00:00Z', 'package_sha256': 'old', 'age_rating': '0+'},
        'age_rating': None, 'issues': [BROKEN_SNAPSHOT], 'cover_key': None, 'confirmed': UNCONFIRMED}


def test_unpublish_of_a_book_the_export_cannot_capture_still_removes_it(tmp_path, monkeypatch):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    broken_capture(monkeypatch)
    server = Server(status(204))
    service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert ([request.method for request in server.requests], record(repo, story)) == (['DELETE'], None)


LIBRARY_A = 'http://127.0.0.1:8787'


def test_unpublish_goes_to_the_library_the_book_was_published_to(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    service.connection.set_url(repo, 'http://127.0.0.1:8787/')
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), status(204))
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    service.connection.set_url(repo, 'https://lib-b.example')
    service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert state['published']['library_url'] == LIBRARY_A
    assert [(request.method, request.url.host, request.url.port) for request in server.requests] == [
        ('PUT', '127.0.0.1', 8787), ('DELETE', '127.0.0.1', 8787)]
    assert record(repo, story) is None


def test_failed_unpublish_from_the_earlier_library_keeps_the_record(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    service.connection.set_url(repo, 'http://127.0.0.1:8787/')
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), unreachable)
    service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    published = record(repo, story)
    service.connection.set_url(repo, 'https://lib-b.example')
    with pytest.raises(LibraryError):
        service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert (server.requests[1].url.host, record(repo, story)) == ('127.0.0.1', published)


def test_unpublish_of_a_record_without_its_library_goes_to_the_current_address(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    library_settings.write_payload(repo, f'library:{story.id}', PRIOR)
    service.connection.set_url(repo, 'https://lib-b.example')
    server = Server(status(204))
    service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert ([(request.method, request.url.host) for request in server.requests], record(repo, story)) == (
        [('DELETE', 'lib-b.example')], None)


def test_republication_after_switching_goes_to_the_current_library_and_moves_the_record(tmp_path):
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    service.connection.set_url(repo, 'http://127.0.0.1:8787/')
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), accepted(201, '2026-12-17T08:30:00Z'))
    service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    service.connection.set_url(repo, 'https://lib-b.example')
    state = service.publish_story(repo, story.id, Confirmations(), client_factory=server.factory)
    assert [request.url.host for request in server.requests] == ['127.0.0.1', 'lib-b.example']
    assert (state['published']['library_url'], json.loads(record(repo, story))['library_url']) == (
        'https://lib-b.example', 'https://lib-b.example')


def test_unpublish_waits_for_a_publication_of_the_same_story_in_flight(tmp_path):
    """The PUT answer is held until the test releases it; without per-story serialization DELETE would go out (and
    clear the record) first, and the late publish answer would then write a record the library no longer has."""
    repo = Repository(tmp_path)
    story, _ = ready(repo)
    put_arrived, release_put, delete_sent = threading.Event(), threading.Event(), threading.Event()
    finished, errors = [], []
    publish_answer = accepted(201, '2026-12-16T10:00:00Z')

    def handle(request):
        if request.method == 'PUT':
            put_arrived.set()
            release_put.wait(timeout=10)
            finished.append('PUT')
            return publish_answer(request)
        delete_sent.set()
        finished.append('DELETE')
        return httpx.Response(204)

    def factory(url, token):
        return LibraryClient(url, token, transport=httpx.MockTransport(handle))

    def run(action):
        try:
            action()
        except Exception as error:  # noqa: BLE001 — the thread hands any failure to the assertion below
            errors.append(error)

    publisher = threading.Thread(target=run, args=(
        lambda: service.publish_story(repo, story.id, Confirmations(), client_factory=factory),))
    remover = threading.Thread(target=run, args=(
        lambda: service.unpublish_story(repo, story.id, client_factory=factory),))
    publisher.start()
    assert put_arrived.wait(timeout=10) is True
    remover.start()
    assert delete_sent.wait(timeout=0.5) is False
    release_put.set()
    publisher.join(timeout=10)
    remover.join(timeout=10)
    assert (finished, errors, record(repo, story)) == (['PUT', 'DELETE'], [], None)


BOTH = {'age_neutral_cover': True, 'not_erotica': True}


def confirmed_book(repo, *answers):
    """An 18+ book published with both confirmations: (story, scenes, server)."""
    story, scenes = ready(repo)
    rate(repo, scenes[1], 2)
    server = Server(accepted(201, '2026-12-16T10:00:00Z'), *answers)
    service.publish_story(repo, story.id, confirm(repo, story, **BOTH), client_factory=server.factory)
    return story, scenes, server


def confirmed(repo, story):
    return service.library_state(repo, story.id)['confirmed']


@pytest.mark.req('LIBRARY-PUBLISH')
def test_confirmations_of_a_published_book_are_remembered(tmp_path):
    repo = Repository(tmp_path)
    story, scenes, _ = confirmed_book(repo)
    assert confirmed(repo, story) == BOTH
    save_manual_prose(repo, scenes[0].id, 'Зовсім інший ранок.', 1, 'plain')
    state = service.library_state(repo, story.id)
    assert (state['age_rating'], state['confirmed']) == ('18+', BOTH)


def other_cover(repo, story):
    image = io.BytesIO()
    Image.new('RGB', (20, 30), 'blue').save(image, format='PNG')
    return repo.publication('upload_cover', story_id=story.id, content=image.getvalue()).id


@pytest.mark.req('LIBRARY-PUBLISH')
@pytest.mark.parametrize('change', [
    pytest.param(lambda repo, story: {'title': 'Інша назва'}, id='title'),
    pytest.param(lambda repo, story: {'annotation': 'Про іншу ніч.'}, id='annotation'),
    pytest.param(lambda repo, story: {'cover_id': other_cover(repo, story)}, id='cover'),
])
def test_changed_card_asks_the_cover_confirmation_again(tmp_path, change):
    repo = Repository(tmp_path)
    story, _, _ = confirmed_book(repo)
    published = repo.publication('get_card', story_id=story.id).card
    edit_card(repo, story, **change(repo, story))
    assert confirmed(repo, story) == {'age_neutral_cover': False, 'not_erotica': True}
    edit_card(repo, story, title=published.title, annotation=published.annotation, cover_id=published.cover_id)
    assert confirmed(repo, story) == BOTH


@pytest.mark.req('LIBRARY-PUBLISH')
def test_only_the_latest_published_card_stays_confirmed(tmp_path):
    repo = Repository(tmp_path)
    story, _, server = confirmed_book(repo, accepted(200, '2026-12-17T08:30:00Z'))
    edit_card(repo, story, annotation='Про іншу ніч.')
    service.publish_story(repo, story.id, confirm(repo, story, **BOTH), client_factory=server.factory)
    assert confirmed(repo, story) == BOTH
    edit_card(repo, story, annotation='Про один день.')
    assert confirmed(repo, story) == {'age_neutral_cover': False, 'not_erotica': True}


@pytest.mark.req('LIBRARY-PUBLISH')
def test_another_rating_asks_both_confirmations_until_it_returns(tmp_path):
    repo = Repository(tmp_path)
    story, scenes, _ = confirmed_book(repo)
    rate(repo, scenes[1], 1)
    state = service.library_state(repo, story.id)
    assert (state['age_rating'], state['confirmed']) == ('16+', UNCONFIRMED)
    rate(repo, scenes[1], 2)
    assert confirmed(repo, story) == BOTH


@pytest.mark.req('LIBRARY-PUBLISH')
def test_sixteen_plus_record_never_confirms_the_erotica_question(tmp_path):
    repo = Repository(tmp_path)
    story, scenes = ready(repo)
    rate(repo, scenes[1], 1)
    state = service.publish_story(repo, story.id, confirm(repo, story, **BOTH),
                                  client_factory=Server(accepted(201, '2026-12-16T10:00:00Z')).factory)
    assert (state['confirmed'], state['published']['confirmed']['not_erotica']) == (
        {'age_neutral_cover': True, 'not_erotica': False}, False)


@pytest.mark.req('LIBRARY-PUBLISH')
def test_confirmation_of_a_card_changed_since_is_refused(tmp_path):
    repo = Repository(tmp_path)
    story, _, server = confirmed_book(repo)
    published, seen = record(repo, story), confirm(repo, story, **BOTH)
    edit_card(repo, story, annotation='Про іншу ніч.')
    with pytest.raises(service.PreflightFailed) as error:
        service.publish_story(repo, story.id, seen, client_factory=server.factory)
    assert (error.value.issues, len(server.requests), record(repo, story)) == ([COVER_CONFIRMATION], 1, published)


@pytest.mark.req('LIBRARY-PUBLISH')
def test_confirmation_without_the_key_is_refused(tmp_path):
    repo = Repository(tmp_path)
    story, _, server = confirmed_book(repo)
    with pytest.raises(service.PreflightFailed) as error:
        service.publish_story(repo, story.id, Confirmations(**BOTH), client_factory=server.factory)
    assert (error.value.issues, len(server.requests)) == ([COVER_CONFIRMATION], 1)


@pytest.mark.req('LIBRARY-PUBLISH')
def test_failed_publication_keeps_the_earlier_confirmations(tmp_path):
    repo = Repository(tmp_path)
    story, _, server = confirmed_book(repo, status(503))
    published = record(repo, story)
    edit_card(repo, story, annotation='Про іншу ніч.')
    with pytest.raises(LibraryError):
        service.publish_story(repo, story.id, confirm(repo, story, **BOTH), client_factory=server.factory)
    assert (record(repo, story), confirmed(repo, story)) == (published, {'age_neutral_cover': False, 'not_erotica': True})


@pytest.mark.req('LIBRARY-PUBLISH')
def test_unpublished_book_has_no_confirmations(tmp_path):
    repo = Repository(tmp_path)
    story, _, server = confirmed_book(repo, status(204))
    service.unpublish_story(repo, story.id, client_factory=server.factory)
    assert confirmed(repo, story) == UNCONFIRMED


@pytest.mark.req('LIBRARY-PUBLISH')
@pytest.mark.parametrize('extra', [
    pytest.param({}, id='older-record'),
    pytest.param({'confirmed': 'yes'}, id='not-an-object'),
    pytest.param({'confirmed': {'cover_key': 1, 'not_erotica': 'yes'}}, id='other-types'),
])
def test_record_without_usable_confirmations_confirms_nothing(tmp_path, extra):
    repo = Repository(tmp_path)
    story, scenes = ready(repo)
    rate(repo, scenes[1], 2)
    library_settings.write_payload(repo, f'library:{story.id}', json.dumps({**json.loads(PRIOR), 'age_rating': '18+', **extra}))
    assert confirmed(repo, story) == UNCONFIRMED
