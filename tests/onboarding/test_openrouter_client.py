"""ONBOARDING-WIZARD (steps 2–4): the OpenRouter routes take their HTTP client from `app.state.openrouter_client`, so the
browser fixture serves a fake catalog and key check and nothing reaches the network."""
import httpx
from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.onboarding.bundles import load_bundles
from storygen.web.app import create_app
from tests.onboarding.test_materialize import ALL_MODELS, row


def fake(seen):
    def handle(request):
        seen.append(request.url.path)
        if request.url.path.endswith('/key'):
            return httpx.Response(200, json={'data': {'label': 'test', 'is_free_tier': False, 'limit_remaining': None}})
        return httpx.Response(200, json={'data': [row(model) for model in ALL_MODELS]})
    return lambda: httpx.Client(transport=httpx.MockTransport(handle))


def app_with_fake(tmp_path, monkeypatch, seen):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')
    app = create_app(AppSettings(data_dir=tmp_path / 'data', env_file=tmp_path / 'absent.env'))
    assert app.state.openrouter_client is None  # the real client by default
    app.state.openrouter_client = fake(seen)
    return TestClient(app, base_url='http://127.0.0.1:8765')


def test_routes_use_factory(tmp_path, monkeypatch):
    seen = []
    client = app_with_fake(tmp_path, monkeypatch, seen)
    options = client.get('/api/onboarding/bundles')
    assert options.status_code == 200 and all(option['available'] for option in options.json())
    saved = client.put('/api/onboarding/route', json={'bundle_id': 'cheap', 'expected_revision': None})
    assert saved.status_code == 200, saved.text
    assert client.post('/api/onboarding/openrouter/key', json={}).json()['ok'] is True
    assert seen.count('/api/v1/models') == 2 and seen.count('/api/v1/key') == 1


def test_bundle_names_in_options(tmp_path, monkeypatch):
    client = app_with_fake(tmp_path, monkeypatch, [])
    names = {option['id']: (option['name'], option['description']) for option in client.get('/api/onboarding/bundles').json()}
    for bundle in load_bundles().bundles:
        assert names[bundle.id] == (bundle.name, bundle.description)
