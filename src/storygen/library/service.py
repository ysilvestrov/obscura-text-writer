"""Publishing a story to the Obscura library and taking it down (PUBLISH-001, PUBLISH-002).

The record `app_settings['library:<story_id>']` = `{url, published_at, updated_at, package_sha256, age_rating,
library_url}` is written only after the library accepted the package and echoed the same fingerprint; any failure leaves
the earlier record as it was. `library_url` is the library address the package went to: unpublishing asks that library,
not the address configured since. Publishing and unpublishing of one story run one at a time, remote request and record
together, so a late answer never writes over the other's outcome. The token is read here only to hand it to the client:
it is never returned, logged or stored.
"""
import json
import logging
import threading
from contextlib import contextmanager
from uuid import uuid5

from ..providers import secrets
from ..publication.book import EDITION_NAMESPACE
from ..storage import library_settings
from . import connection
from .client import LibraryClient, LibraryError
from .package import TOKEN_MISSING, Confirmations, issues, package_from, snapshot

logger = logging.getLogger(__name__)

SHA_MISMATCH = 'Бібліотека повернула інший відбиток пакета'
# The interface shows the age checkboxes itself (from `age_rating`), so the state lists every other issue.
_CONFIRMED = Confirmations(age_neutral_cover=True, not_erotica=True)


class PreflightFailed(ValueError):
    """The book cannot be sent yet; `issues` are the preflight messages in their fixed order."""

    def __init__(self, issues: list[str]):
        super().__init__('; '.join(issues))
        self.issues = list(issues)


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


@contextmanager
def _one_at_a_time(story_id: str):
    """Serializes publishing and unpublishing of one story (the routes are sync, so they run in worker threads)."""
    with _locks_guard:
        lock = _locks.setdefault(story_id, threading.Lock())
    with lock:
        yield


def _key(story_id: str) -> str:
    return f'library:{story_id}'


def _record(repo, story_id: str) -> dict | None:
    payload = library_settings.read_payload(repo, _key(story_id))
    record = json.loads(payload) if payload else None
    return record if isinstance(record, dict) else None


def _token() -> str | None:
    return secrets.resolve_key(connection.TOKEN_NAME)


def connection_state(repo) -> dict:
    stored, available = secrets.store_state(connection.TOKEN_NAME)
    return {'url': connection.get_url(repo),
            'token': {'source': secrets.key_source(connection.TOKEN_NAME), 'stored': stored, 'store_available': available}}


def library_state(repo, story_id: str) -> dict:
    """The block's state. A book the export cannot capture lists the export's reason as its one issue, so the record and
    «Зняти з бібліотеки» stay reachable; an unknown story is still a KeyError."""
    state = {'connection': connection_state(repo), 'published': _record(repo, story_id)}
    try:
        book = snapshot(repo, story_id)
    except ValueError as error:
        return {**state, 'age_rating': None, 'issues': [str(error)]}
    return {**state, 'age_rating': book.age_rating, 'issues': issues(book, _CONFIRMED, token_present=_token() is not None)}


def _log(event: str, story_id: str, status, package_sha256, level=logging.INFO) -> None:
    logger.log(level, '%s story_id=%s status=%s package_sha256=%s', event, story_id, status, package_sha256)


def _client(client_factory, url: str, token: str, event: str, story_id: str, package_sha256):
    """The client for the library at `url`; a token it refuses is logged like any failed request."""
    try:
        return client_factory(url, token)
    except LibraryError as error:
        _log(event, story_id, error.status, package_sha256, logging.WARNING)
        raise


def publish_story(repo, story_id: str, confirmations: Confirmations, *, client_factory=LibraryClient) -> dict:
    """Publishes to the configured library. A book published earlier to another address stays there until it is taken
    down before switching: the record then names the new library only."""
    with _one_at_a_time(story_id):
        return _publish(repo, story_id, confirmations, client_factory)


def _publish(repo, story_id: str, confirmations: Confirmations, client_factory) -> dict:
    token = _token()
    # One snapshot is judged and sent: the age gate never passes a book other than the one in the package.
    book = snapshot(repo, story_id)
    found = issues(book, confirmations, token_present=token is not None)
    if found:
        raise PreflightFailed(found)
    library_url = connection.get_url(repo)
    client = _client(client_factory, library_url, token, 'library_publish', story_id, None)
    package = package_from(book)
    try:
        result = client.publish(package)
    except LibraryError as error:
        _log('library_publish', story_id, error.status, package.package_sha256, logging.WARNING)
        raise
    if result.package_sha256 != package.package_sha256:
        _log('library_publish', story_id, 'sha_mismatch', package.package_sha256, logging.WARNING)
        raise LibraryError(SHA_MISMATCH)
    previous = _record(repo, story_id)
    record = {'url': result.url,
              # The library answers only `updated_at`; the first accepted answer is the moment of publication.
              'published_at': (previous or {}).get('published_at') or result.updated_at,
              'updated_at': result.updated_at, 'package_sha256': package.package_sha256, 'age_rating': package.age_rating,
              'library_url': library_url}
    library_settings.write_payload(repo, _key(story_id), json.dumps(record, ensure_ascii=False))
    _log('library_publish', story_id, 201 if result.created else 200, package.package_sha256)
    return library_state(repo, story_id)


def unpublish_story(repo, story_id: str, *, client_factory=LibraryClient) -> None:
    """Sends DELETE to the library the record names, else (no record, or one written before `library_url`) to the
    configured one: the book may have been published from another computer."""
    with _one_at_a_time(story_id):
        _unpublish(repo, story_id, client_factory)


def _unpublish(repo, story_id: str, client_factory) -> None:
    repo.get_story(story_id)
    token = _token()
    if token is None:
        raise PreflightFailed([TOKEN_MISSING])
    previous = _record(repo, story_id)
    package_sha256 = (previous or {}).get('package_sha256')
    library_url = (previous or {}).get('library_url') or connection.get_url(repo)
    client = _client(client_factory, library_url, token, 'library_unpublish', story_id, package_sha256)
    try:
        existed = client.unpublish(str(uuid5(EDITION_NAMESPACE, story_id)))
    except LibraryError as error:
        _log('library_unpublish', story_id, error.status, package_sha256, logging.WARNING)
        raise
    library_settings.delete_payload(repo, _key(story_id))
    _log('library_unpublish', story_id, 204 if existed else 404, package_sha256)
