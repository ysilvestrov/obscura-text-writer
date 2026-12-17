"""Where the library lives and which secret opens it.

The address is kept in `app_settings['library']` as `{url}`. The publishing token is a secret of `providers/secrets.py`
under `TOKEN_NAME`: this module never returns its value; only the library client reads it, through `resolve_key`.
"""
import json
import re
from urllib.parse import urlsplit

from ..storage import library_settings

TOKEN_NAME = 'OBSCURA_LIBRARY_TOKEN'
DEFAULT_URL = 'https://obscurabooks.com'
SETTINGS_KEY = 'library'
_MESSAGE = 'Адреса бібліотеки має бути https://… без шляху'
_LOCAL_HOSTS = {'127.0.0.1', 'localhost'}
_HOST = re.compile(r'[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?')


def normalize_url(value: str) -> str:
    text = value.strip().rstrip('/') if isinstance(value, str) else ''
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ValueError(_MESSAGE) from None
    if '?' in text or '#' in text or parts.path or parts.query or parts.fragment or parts.username is not None or not host or not _HOST.fullmatch(host):
        raise ValueError(_MESSAGE)
    if port == 0:
        raise ValueError(_MESSAGE)
    origin = f'{parts.scheme}://{host}' + (f':{port}' if port is not None else '')
    if parts.scheme == 'https':
        return origin
    if parts.scheme == 'http' and host in _LOCAL_HOSTS and port is not None:
        return origin
    raise ValueError(_MESSAGE)


def get_url(repo) -> str:
    payload = library_settings.read_payload(repo, SETTINGS_KEY)
    return json.loads(payload)['url'] if payload else DEFAULT_URL


def set_url(repo, value: str) -> str:
    """Normalizes and stores the address; an empty value goes back to the default and removes the record."""
    if not value.strip():
        library_settings.delete_payload(repo, SETTINGS_KEY)
        return DEFAULT_URL
    url = normalize_url(value)
    library_settings.write_payload(repo, SETTINGS_KEY, json.dumps({'url': url}))
    return url
