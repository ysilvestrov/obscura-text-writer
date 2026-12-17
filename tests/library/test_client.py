"""The library client over a mock transport (PR 3, task 3)."""
import hashlib
from email.parser import BytesParser

import httpx
import pytest

from storygen.library.client import LibraryClient, LibraryError, Published
from storygen.library.package import Package

TOKEN = 'tok-SECRET-123'
BASE = 'https://lib.example'
EDITION = '6f1c2a52-0000-5000-8000-000000000001'
OK_BODY = {'url': 'https://lib.example/b/x', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}


def make_package(mime='image/png'):
    return Package(edition_id=EDITION, manifest='{"title":"Ніч"}'.encode('utf-8'), epub=b'EPUB-BYTES', pdf=b'%PDF-BYTES',
                   cover=b'COVER-BYTES', cover_mime=mime, age_rating='16+', title='Ніч')


def client_for(handler):
    return LibraryClient(BASE, TOKEN, transport=httpx.MockTransport(handler))


def answer(status, body=None, headers=None):
    return lambda request: httpx.Response(status, json=body, headers=headers)


def fail(exc):
    def handler(request):
        raise exc
    return handler


def parts_of(request):
    header = f'Content-Type: {request.headers["content-type"]}\r\n\r\n'.encode('ascii')
    message = BytesParser().parsebytes(header + request.content)
    return [(p.get_param('name', header='content-disposition'), p.get_filename(), p.get_content_type(),
             p.get_payload(decode=True)) for p in message.get_payload()]


def test_publish_sends_exact_manifest_bytes_and_all_parts():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=OK_BODY)

    package = make_package()
    client_for(handler).publish(package)

    request = seen[0]
    assert (request.method, request.url.path, request.url.host) == ('PUT', f'/api/books/{EDITION}', 'lib.example')
    assert request.headers['authorization'] == f'Bearer {TOKEN}'
    parts = parts_of(request)
    assert [(n, f, t) for n, f, t, _ in parts] == [
        ('manifest', 'manifest.json', 'application/json'),
        ('epub', 'book.epub', 'application/epub+zip'),
        ('pdf', 'book.pdf', 'application/pdf'),
        ('cover', 'cover.png', 'image/png'),
    ]
    assert parts[0][3] == package.manifest
    assert hashlib.sha256(parts[0][3]).hexdigest() == package.package_sha256
    assert [p[3] for p in parts[1:]] == [b'EPUB-BYTES', b'%PDF-BYTES', b'COVER-BYTES']


def test_publish_names_a_jpeg_cover():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=OK_BODY)

    client_for(handler).publish(make_package('image/jpeg'))
    assert parts_of(seen[0])[3][1:3] == ('cover.jpg', 'image/jpeg')


@pytest.mark.parametrize('status,created', [(201, True), (200, False)])
def test_publish_success(status, created):
    result = client_for(answer(status, OK_BODY)).publish(make_package())
    assert result == Published(url='https://lib.example/b/x', updated_at='2026-12-16T10:00:00Z',
                               package_sha256='ab' * 32, created=created)


UNEXPECTED = 'Бібліотека повернула неочікувану відповідь'


@pytest.mark.parametrize('status,body', [
    (200, {}),
    (201, {'url': 'u', 'updated_at': 't'}),
    (200, {'url': 'u', 'package_sha256': 'h'}),
    (200, ['not', 'an', 'object']),
    (200, {'url': 1, 'updated_at': 't', 'package_sha256': 'h'}),
    # The book address becomes a link in the interface: only an http(s) address with a host is accepted.
    (201, {'url': 'javascript:alert(1)', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}),
    (200, {'url': 'data:text/html,x', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}),
    (201, {'url': 'https:///b/x', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}),
    (201, {'url': 'http://[x/b', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}),
    (201, {'url': '/books/x', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}),
])
def test_publish_unexpected_success_body(status, body):
    with pytest.raises(LibraryError) as error:
        client_for(answer(status, body)).publish(make_package())
    assert (error.value.message, error.value.status, error.value.retry_after) == (UNEXPECTED, status, None)


def test_publish_accepts_a_plain_http_book_address_of_a_local_library():
    body = {'url': 'http://127.0.0.1:8797/books/x', 'updated_at': '2026-12-16T10:00:00Z', 'package_sha256': 'ab' * 32}
    assert client_for(answer(201, body)).publish(make_package()).url == 'http://127.0.0.1:8797/books/x'


def test_publish_non_json_success_body():
    with pytest.raises(LibraryError) as error:
        client_for(lambda request: httpx.Response(200, content=b'<html>')).publish(make_package())
    assert str(error.value) == UNEXPECTED


UNAVAILABLE = "Бібліотека недоступна. Перевірте з'єднання."
RATE_LIMITED = 'Забагато запитів до бібліотеки. Спробуйте пізніше.'
ISSUES = [{'path': ['title'], 'message': 'Required'}, {'path': ['parts', 0, 'title'], 'message': 'Too long'},
          {'path': ['authors', 1], 'message': 'Empty'}, {'path': ['genres'], 'message': 'Fourth issue'}]

CASES = [
    pytest.param(answer(400, {'error': 'manifest', 'issues': ISSUES}), 400, None,
                 'Бібліотека відхилила пакет: title: Required; parts.0.title: Too long; authors.1: Empty', id='400-manifest'),
    pytest.param(answer(400, {'error': 'manifest', 'issues': [{'path': [], 'message': 'manifest part is missing'}, {'path': ['title'], 'message': 'Required'}]}),
                 400, None, 'Бібліотека відхилила пакет: manifest part is missing; title: Required', id='400-empty-path'),
    pytest.param(answer(400, {'error': 'edition_id'}), 400, None, 'Бібліотека відхилила пакет: edition_id', id='400-edition'),
    pytest.param(answer(400, {'error': 'manifest', 'issues': []}), 400, None, 'Бібліотека відхилила пакет: manifest', id='400-no-issues'),
    pytest.param(lambda r: httpx.Response(400, content=b'oops'), 400, None, 'Бібліотека відхилила пакет: невідома помилка', id='400-garbage'),
    pytest.param(answer(401, {'error': 'unauthorized'}), 401, None, 'Бібліотека не прийняла токен. Перевірте токен публікації.', id='401'),
    pytest.param(answer(413, {'error': 'too_large'}), 413, None, 'Твір завеликий для бібліотеки (понад 32 МБ).', id='413'),
    pytest.param(answer(422, {'error': 'file', 'field': 'epub'}), 422, None,
                 'Файл пакета не збігся з маніфестом (epub). Спробуйте ще раз.', id='422'),
    pytest.param(answer(429, {'error': 'rate_limited'}, {'Retry-After': '7'}), 429, 7, 'Забагато запитів до бібліотеки. Спробуйте через 7 с.', id='429'),
    pytest.param(answer(503, {'error': 'x'}), 503, None, 'Бібліотека відповіла помилкою (503). Спробуйте пізніше.', id='503'),
    pytest.param(answer(500, {'error': 'internal'}), 500, None, 'Бібліотека відповіла помилкою (500). Спробуйте пізніше.', id='500'),
    pytest.param(answer(302, None, {'Location': 'https://evil.example/'}), 302, None,
                 'Бібліотека відповіла помилкою (302). Спробуйте пізніше.', id='redirect'),
    pytest.param(fail(httpx.ConnectError('connect failed')), None, None, UNAVAILABLE, id='connect'),
    pytest.param(fail(httpx.ReadTimeout('timed out')), None, None, UNAVAILABLE, id='timeout'),
]


@pytest.mark.parametrize('handler,status,retry_after,message', CASES)
def test_publish_errors(handler, status, retry_after, message):
    with pytest.raises(LibraryError) as error:
        client_for(handler).publish(make_package())
    assert (error.value.message, error.value.status, error.value.retry_after) == (message, status, retry_after)
    assert str(error.value) == message
    assert TOKEN not in message


def test_network_error_text_with_the_token_never_reaches_the_message():
    with pytest.raises(LibraryError) as error:
        client_for(fail(httpx.ConnectError(f'cannot reach host with Bearer {TOKEN}'))).publish(make_package())
    assert str(error.value) == UNAVAILABLE
    assert TOKEN not in repr(error.value.args)
    assert error.value.__cause__ is None


@pytest.mark.parametrize('headers', [{}, {'Retry-After': 'abc'}, {'Retry-After': '0'}, {'Retry-After': '-3'}, {'Retry-After': '1.5'},
                                     {'Retry-After': 'Wed, 21 Oct 2026 07:28:00 GMT'}, {'Retry-After': ''}])
def test_retry_after_missing_or_invalid(headers):
    with pytest.raises(LibraryError) as error:
        client_for(answer(429, {'error': 'rate_limited'}, headers)).publish(make_package())
    assert (error.value.message, error.value.retry_after) == (RATE_LIMITED, None)


def test_retry_after_one_is_accepted():
    with pytest.raises(LibraryError) as error:
        client_for(answer(429, None, {'Retry-After': '1'})).publish(make_package())
    assert (error.value.message, error.value.retry_after) == ('Забагато запитів до бібліотеки. Спробуйте через 1 с.', 1)


def test_unpublish_sends_delete_with_the_token():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(204)

    client_for(handler).unpublish(EDITION)
    assert (seen[0].method, seen[0].url.path, seen[0].headers['authorization']) == ('DELETE', f'/api/books/{EDITION}', f'Bearer {TOKEN}')


@pytest.mark.parametrize('status,expected', [(204, True), (404, False)])
def test_unpublish_results(status, expected):
    assert client_for(answer(status)).unpublish(EDITION) is expected


@pytest.mark.parametrize('handler,status,message', [
    pytest.param(answer(401, {'error': 'unauthorized'}), 401, 'Бібліотека не прийняла токен. Перевірте токен публікації.', id='401'),
    pytest.param(answer(500, {'error': 'internal'}), 500, 'Бібліотека відповіла помилкою (500). Спробуйте пізніше.', id='500'),
    pytest.param(fail(httpx.ConnectError(f'down {TOKEN}')), None, UNAVAILABLE, id='network'),
])
def test_unpublish_errors(handler, status, message):
    with pytest.raises(LibraryError) as error:
        client_for(handler).unpublish(EDITION)
    assert (error.value.message, error.value.status) == (message, status)


BAD_TOKEN = 'Токен публікації містить недопустимі символи. Скопіюйте його ще раз.'


@pytest.mark.parametrize('token', ['ток', 'tok-123\n', 'tok\t123', ''], ids=['cyrillic', 'newline', 'tab', 'empty'])
def test_token_outside_printable_ascii_is_refused_before_any_request(token):
    seen = []
    with pytest.raises(LibraryError) as error:
        LibraryClient(BASE, token, transport=httpx.MockTransport(seen.append)).publish(make_package())
    assert (error.value.message, error.value.status, seen) == (BAD_TOKEN, None, [])


def test_refused_token_is_not_in_the_error():
    with pytest.raises(LibraryError) as error:
        LibraryClient(BASE, 'секрет-токен')
    assert ('секрет-токен' in repr(error.value.args), error.value.__cause__) == (False, None)


def test_unicode_error_while_sending_is_unavailable():
    with pytest.raises(LibraryError) as error:
        client_for(fail(UnicodeEncodeError('ascii', 'ї', 0, 1, 'ordinal not in range'))).publish(make_package())
    assert (str(error.value), error.value.__cause__) == (UNAVAILABLE, None)


@pytest.mark.parametrize('body', [{'error': 'file'}, {'error': 'file', 'field': ''}, ['epub'], None], ids=['no-field', 'empty-field', 'list', 'no-body'])
def test_422_without_a_field_names_no_field(body):
    with pytest.raises(LibraryError) as error:
        client_for(answer(422, body)).publish(make_package())
    assert (error.value.message, error.value.status) == ('Файл пакета не збігся з маніфестом. Спробуйте ще раз.', 422)


def test_edition_id_is_escaped_in_the_path():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(204)

    client_for(handler).unpublish('a/b')
    assert seen[0].url.raw_path == b'/api/books/a%2Fb'
