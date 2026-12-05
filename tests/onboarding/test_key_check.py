"""ONBOARDING-KEY (spec 2026-12-05 §4): the free OpenRouter key check — no model call, a key is stored only after a 200."""
import httpx
import pytest

from storygen.onboarding.key_check import KEY_URL, check_key
from tests.web.test_model_schema_save import client  # noqa: F401 (fixture)

KEY = 'sk-or-v1-' + 'a' * 64


@pytest.fixture(autouse=True)
def no_env_key(monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)


def openrouter(status=200, data=None, seen=None, error=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        if error is not None:
            raise error
        body = {'data': {'label': 'sk-or-v1-aaa...aaa', 'limit_remaining': None, 'is_free_tier': False, **(data or {})}}
        return httpx.Response(status, json=body if status == 200 else {'error': {'code': status}})
    return httpx.Client(transport=httpx.MockTransport(handle))


def test_valid_key_saved(secret_store):
    seen = []
    result = check_key(KEY, openrouter(seen=seen))
    assert result.ok is True and result.reason is None and result.source == 'store'
    assert result.key_label == 'sk-or-v1-aaa...aaa' and result.is_free_tier is False
    assert secret_store.items['OPENROUTER_API_KEY'] == KEY
    assert KEY not in result.model_dump_json()
    assert str(seen[0].url) == KEY_URL and seen[0].headers['authorization'] == f'Bearer {KEY}'


def test_invalid_key_not_saved(secret_store):
    secret_store.items['OPENROUTER_API_KEY'] = 'sk-or-v1-working'
    result = check_key(KEY, openrouter(status=401))
    assert (result.ok, result.reason) == (False, 'invalid')
    assert secret_store.items['OPENROUTER_API_KEY'] == 'sk-or-v1-working'


@pytest.mark.parametrize('value', ['', '   ', 'sk-or v1', 'x' * 513])
def test_malformed_key_never_sent(secret_store, value):
    seen = []
    result = check_key(value, openrouter(seen=seen))
    assert (result.ok, result.reason) == (False, 'invalid') and seen == [] and secret_store.items == {}


def test_network_error(secret_store):
    result = check_key(KEY, openrouter(error=httpx.ConnectError('down')))
    assert (result.ok, result.reason) == (False, 'network') and secret_store.items == {}
    assert check_key(KEY, openrouter(status=503)).reason == 'network'


def test_key_limit_exhausted(secret_store):
    result = check_key(KEY, openrouter(data={'limit_remaining': 0}))
    assert (result.ok, result.reason) == (False, 'key_limit') and secret_store.items == {}


def test_free_tier_flag(secret_store):
    result = check_key(KEY, openrouter(data={'is_free_tier': True, 'limit_remaining': 3.5}))
    assert result.ok is True and result.is_free_tier is True


def test_env_key_blocks_replace(client, secret_store, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-from-env')
    refused = client.post('/api/onboarding/openrouter/key', json={'value': KEY})
    assert refused.status_code == 409
    assert refused.json() == {'ok': False, 'reason': 'env_set', 'key_label': None, 'is_free_tier': None, 'source': 'env'}
    assert secret_store.items == {}
    seen = []
    checked = check_key(None, openrouter(seen=seen))
    assert checked.ok is True and checked.source == 'env'
    assert seen[0].headers['authorization'] == 'Bearer sk-or-v1-from-env' and secret_store.items == {}


def test_no_key_at_all(client):
    response = client.post('/api/onboarding/openrouter/key', json={})
    assert response.status_code == 400 and response.json()['detail'].endswith('Вставте ключ OpenRouter')


def test_no_model_call(secret_store):
    seen = []
    check_key(KEY, openrouter(seen=seen))
    check_key(None, openrouter(seen=seen))
    assert [request.url.path for request in seen] == ['/api/v1/key', '/api/v1/key']


def test_pasted_key_is_trimmed(secret_store):
    """Final review I-3: a key pasted with surrounding spaces or a newline is the same key."""
    seen = []
    result = check_key(f'  {KEY}\n', openrouter(seen=seen))
    assert result.ok is True and secret_store.items['OPENROUTER_API_KEY'] == KEY
    assert seen[0].headers['authorization'] == f'Bearer {KEY}'


def test_non_ascii_key_is_invalid(secret_store):
    """Final review I-3: a key with non-ASCII letters is `invalid`, never an encoding error."""
    seen = []
    result = check_key('sk-or-v1-abcсxyz', openrouter(seen=seen))
    assert (result.ok, result.reason) == (False, 'invalid') and seen == [] and secret_store.items == {}
