"""The library address and the token name (PR 3, task 1)."""
import pytest

from storygen.library.connection import DEFAULT_URL, TOKEN_NAME, get_url, normalize_url, set_url
from storygen.providers import secrets
from storygen.storage.repository import Repository

MESSAGE = 'Адреса бібліотеки має бути https://… без шляху'


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path)


def test_token_name_is_a_valid_secret_name():
    assert TOKEN_NAME == 'OBSCURA_LIBRARY_TOKEN'
    assert secrets.valid_name(TOKEN_NAME) is True


def test_default_url():
    assert DEFAULT_URL == 'https://obscurabooks.com'


@pytest.mark.parametrize('value,expected', [
    (' https://obscurabooks.com/ ', 'https://obscurabooks.com'),
    ('https://obscurabooks.com///', 'https://obscurabooks.com'),
    ('https://lib.example:8443', 'https://lib.example:8443'),
    ('http://127.0.0.1:8789', 'http://127.0.0.1:8789'),
    ('http://localhost:8789/', 'http://localhost:8789'),
    ('HTTPS://ObscuraBooks.com/', 'https://obscurabooks.com'),
])
def test_normalize_accepts(value, expected):
    assert normalize_url(value) == expected


@pytest.mark.parametrize('value', [
    'http://obscurabooks.com',
    'http://127.0.0.1',
    'http://localhost.evil.com:80',
    'https://obscurabooks.com/x',
    'https://obscurabooks.com?a=1',
    'https://obscurabooks.com#f',
    'https://obscurabooks.com?',
    'https://obscurabooks.com#',
    'https://obscurabooks.com:0',
    'https://user@obscurabooks.com',
    'https://obscurabooks.com:abc',
    'ftp://x',
    '',
    '   ',
    'https://',
])
def test_normalize_rejects(value):
    with pytest.raises(ValueError) as error:
        normalize_url(value)
    assert str(error.value) == MESSAGE


def test_get_url_without_record_is_default(repo):
    assert get_url(repo) == DEFAULT_URL


def test_set_url_stores_normalized_value(repo):
    assert set_url(repo, ' https://lib.example/ ') == 'https://lib.example'
    assert get_url(repo) == 'https://lib.example'


def test_set_url_empty_returns_to_default_and_removes_record(repo):
    set_url(repo, 'https://lib.example')
    assert set_url(repo, '') == DEFAULT_URL
    assert get_url(repo) == DEFAULT_URL
    with repo.db.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM app_settings WHERE key='library'").fetchone()[0] == 0


def test_set_url_invalid_keeps_previous(repo):
    set_url(repo, 'https://lib.example')
    with pytest.raises(ValueError):
        set_url(repo, 'http://lib.example')
    assert get_url(repo) == 'https://lib.example'
