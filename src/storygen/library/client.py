"""HTTP client of the Obscura library: publish and unpublish one edition, read the counters of openings.

The token is sent only in the Authorization header. No message carries the token or the text of an `httpx` exception:
network failures are reduced to one fixed sentence, and the exception chain is cut.
"""
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

UNEXPECTED = 'Бібліотека повернула неочікувану відповідь'
UNAVAILABLE = "Бібліотека недоступна. Перевірте з'єднання."
BAD_TOKEN = 'Токен публікації містить недопустимі символи. Скопіюйте його ще раз.'
NO_STATS = 'Ця бібліотека ще не підтримує статистики'
_REJECTED = 'Бібліотека відхилила пакет: '
_ISSUES_SHOWN = 3
_STATS_TIMEOUT = 15.0


class LibraryError(Exception):
    def __init__(self, message: str, status: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.retry_after = retry_after

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class Published:
    url: str
    updated_at: str
    package_sha256: str
    created: bool


def _json(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _path(path) -> str:
    return '.'.join(str(step) for step in path) if isinstance(path, list) else str(path)


def _issue(item: dict) -> str:
    path = _path(item.get('path', []))
    return f"{path}: {item.get('message', '')}" if path else str(item.get('message', ''))


def _rejected(body) -> str:
    body = body if isinstance(body, dict) else {}
    issues = body.get('issues')
    if body.get('error') == 'manifest' and isinstance(issues, list) and issues:
        shown = [_issue(item) for item in issues[:_ISSUES_SHOWN] if isinstance(item, dict)]
        if shown:
            return _REJECTED + '; '.join(shown)
    if body.get('error') in ('edition_id', 'manifest'):
        return _REJECTED + body['error']
    return _REJECTED + 'невідома помилка'


def _web_address(value: str) -> bool:
    """The book address becomes a link in the interface: only http(s) with a host, never `javascript:` or `data:`."""
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ('http', 'https') and bool(parts.netloc)


def _retry_after(response: httpx.Response) -> int | None:
    value = response.headers.get('Retry-After', '')
    return int(value) if value.isascii() and value.isdigit() and int(value) >= 1 else None


def _error(response: httpx.Response) -> LibraryError:
    status = response.status_code
    body = _json(response)
    if status == 400:
        return LibraryError(_rejected(body), status)
    if status == 401:
        return LibraryError('Бібліотека не прийняла токен. Перевірте токен публікації.', status)
    if status == 413:
        return LibraryError('Твір завеликий для бібліотеки (понад 32 МБ).', status)
    if status == 422:
        field = body.get('field') if isinstance(body, dict) else None
        named = f' ({field})' if isinstance(field, str) and field else ''
        return LibraryError(f'Файл пакета не збігся з маніфестом{named}. Спробуйте ще раз.', status)
    if status == 429:
        seconds = _retry_after(response)
        text = 'Забагато запитів до бібліотеки. Спробуйте пізніше.' if seconds is None else f'Забагато запитів до бібліотеки. Спробуйте через {seconds} с.'
        return LibraryError(text, status, seconds)
    return LibraryError(f'Бібліотека відповіла помилкою ({status}). Спробуйте пізніше.', status)


def _book(edition_id: str) -> str:
    return f'books/{quote(edition_id, safe="")}'


class LibraryClient:
    def __init__(self, base_url: str, token: str, *, transport: httpx.BaseTransport | None = None, timeout: float = 120.0):
        # A header carries only printable ASCII: anything else would fail inside httpx with the token in the exception.
        if not (isinstance(token, str) and token and token.isascii() and token.isprintable()):
            raise LibraryError(BAD_TOKEN)
        self._base_url = base_url
        self._token = token
        self._transport = transport
        self._timeout = timeout

    def _send(self, method: str, path: str, *, timeout: float | None = None, **kwargs) -> httpx.Response:
        url = f'{self._base_url}/api/{path}'
        try:
            with httpx.Client(transport=self._transport, timeout=timeout or self._timeout) as http:
                return http.request(method, url, headers={'Authorization': f'Bearer {self._token}'}, **kwargs)
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            raise LibraryError(UNAVAILABLE) from None

    def publish(self, package) -> Published:
        extension = 'png' if package.cover_mime == 'image/png' else 'jpg'
        files = [
            ('manifest', ('manifest.json', package.manifest, 'application/json')),
            ('epub', ('book.epub', package.epub, 'application/epub+zip')),
            ('pdf', ('book.pdf', package.pdf, 'application/pdf')),
            ('cover', (f'cover.{extension}', package.cover, package.cover_mime)),
        ]
        response = self._send('PUT', _book(package.edition_id), files=files)
        if response.status_code not in (200, 201):
            raise _error(response)
        body = _json(response)
        keys = ('url', 'updated_at', 'package_sha256')
        if not isinstance(body, dict) or not all(isinstance(body.get(key), str) for key in keys) or not _web_address(body['url']):
            raise LibraryError(UNEXPECTED, response.status_code)
        return Published(body['url'], body['updated_at'], body['package_sha256'], created=response.status_code == 201)

    def unpublish(self, edition_id: str) -> bool:
        response = self._send('DELETE', _book(edition_id))
        if response.status_code == 204:
            return True
        if response.status_code == 404:
            return False
        raise _error(response)

    def stats(self, edition_id: str | None, first: str | None, last: str):
        """The counters of one book, or of the whole library (`None`), for the days first..last; no first day means
        everything counted. The answer is returned as it came: its shape is the caller's to check."""
        path = 'stats' if edition_id is None else f'stats/{quote(edition_id, safe="")}'
        params = {'to': last} if first is None else {'from': first, 'to': last}
        response = self._send('GET', path, timeout=_STATS_TIMEOUT, params=params)
        if response.status_code == 404:
            raise LibraryError(NO_STATS, 404)
        if response.status_code == 400:
            raise LibraryError(UNEXPECTED, 400)
        if response.status_code != 200:
            raise _error(response)
        return _json(response)
