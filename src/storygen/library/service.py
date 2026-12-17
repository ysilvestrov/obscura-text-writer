"""Publishing a story to the Obscura library and taking it down (PUBLISH-001, PUBLISH-002).

The record `app_settings['library:<story_id>']` = `{url, published_at, updated_at, package_sha256, age_rating}` is
written only after the library accepted the package and echoed the same fingerprint; any failure leaves the earlier
record as it was. The token is read here only to hand it to the client: it is never returned, logged or stored.
"""
import json
import logging
from uuid import uuid5

from ..providers import secrets
from ..publication.book import EDITION_NAMESPACE, capture
from ..storage import library_settings
from . import connection
from .client import LibraryClient, LibraryError
from .package import TOKEN_MISSING, Confirmations, build_package, preflight

logger = logging.getLogger(__name__)

SHA_MISMATCH = 'Бібліотека повернула інший відбиток пакета'
# The interface shows the age checkboxes itself (from `age_rating`), so the state lists every other issue.
_CONFIRMED = Confirmations(age_neutral_cover=True, not_erotica=True)


class PreflightFailed(ValueError):
    """The book cannot be sent yet; `issues` are the preflight messages in their fixed order."""

    def __init__(self, issues: list[str]):
        super().__init__('; '.join(issues))
        self.issues = list(issues)


def _key(story_id: str) -> str:
    return f'library:{story_id}'


def _record(repo, story_id: str) -> dict | None:
    payload = library_settings.read_payload(repo, _key(story_id))
    return json.loads(payload) if payload else None


def _token() -> str | None:
    return secrets.resolve_key(connection.TOKEN_NAME)


def connection_state(repo) -> dict:
    stored, available = secrets.store_state(connection.TOKEN_NAME)
    return {'url': connection.get_url(repo),
            'token': {'source': secrets.key_source(connection.TOKEN_NAME), 'stored': stored, 'store_available': available}}


def library_state(repo, story_id: str) -> dict:
    age_rating = capture(repo, story_id, 'epub', allow_incomplete=True).age_rating
    return {'connection': connection_state(repo), 'published': _record(repo, story_id), 'age_rating': age_rating,
            'issues': preflight(repo, story_id, _CONFIRMED, token_present=_token() is not None)}


def _log(event: str, story_id: str, status, package_sha256, level=logging.INFO) -> None:
    logger.log(level, '%s story_id=%s status=%s package_sha256=%s', event, story_id, status, package_sha256)


def publish_story(repo, story_id: str, confirmations: Confirmations, *, client_factory=LibraryClient) -> dict:
    token = _token()
    issues = preflight(repo, story_id, confirmations, token_present=token is not None)
    if issues:
        raise PreflightFailed(issues)
    client = client_factory(connection.get_url(repo), token)
    package = build_package(repo, story_id)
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
              'published_at': previous['published_at'] if previous else result.updated_at,
              'updated_at': result.updated_at, 'package_sha256': package.package_sha256, 'age_rating': package.age_rating}
    library_settings.write_payload(repo, _key(story_id), json.dumps(record, ensure_ascii=False))
    _log('library_publish', story_id, 201 if result.created else 200, package.package_sha256)
    return library_state(repo, story_id)


def unpublish_story(repo, story_id: str, *, client_factory=LibraryClient) -> None:
    """Sends DELETE even without a record: the book may have been published from another computer."""
    repo.get_story(story_id)
    token = _token()
    if token is None:
        raise PreflightFailed([TOKEN_MISSING])
    client = client_factory(connection.get_url(repo), token)
    previous = _record(repo, story_id)
    package_sha256 = previous['package_sha256'] if previous else None
    try:
        existed = client.unpublish(str(uuid5(EDITION_NAMESPACE, story_id)))
    except LibraryError as error:
        _log('library_unpublish', story_id, error.status, package_sha256, logging.WARNING)
        raise
    library_settings.delete_payload(repo, _key(story_id))
    _log('library_unpublish', story_id, 204 if existed else 404, package_sha256)
