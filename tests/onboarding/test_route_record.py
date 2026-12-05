"""ONBOARDING-ROUTE (spec 2026-12-05 §2): the default route record — what new stories receive, saved with a revision check."""
import pytest

from storygen.domain import RevisionConflict
from storygen.onboarding.route import DefaultRoute, load_route, save_route
from storygen.storage.repository import Repository
from storygen.web import routes_onboarding
from tests.web.test_model_schema_save import client  # noqa: F401 (fixture)


def route(**changes):
    return DefaultRoute(**{'kind': 'openrouter', 'revision': 0, 'profile_id': 'p', 'profile_version': 1,
                           'bundle_id': 'balanced', 'bundle_data_version': 1, **changes})


def test_defaults():
    made = route()
    assert (made.budget_limit_usd, made.run_limit_usd, made.writing_mode) == ('5', '1', 'obscura')
    with pytest.raises(ValueError):
        route(run_limit_usd='6')
    with pytest.raises(ValueError):
        route(budget_limit_usd='0')


def test_route_cas(tmp_path):
    repo = Repository(tmp_path)
    assert load_route(repo) is None
    first = save_route(repo, route(), None)
    assert first.revision == 1 and load_route(repo) == first
    second = save_route(repo, route(profile_version=2), 1)
    assert second.revision == 2
    with pytest.raises(RevisionConflict):
        save_route(repo, route(profile_version=3), 1)
    with pytest.raises(RevisionConflict):
        save_route(repo, route(profile_version=3), None)
    assert load_route(repo).profile_version == 2


def test_route_never_stores_key(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-secret-value')
    repo = Repository(tmp_path)
    save_route(repo, route(), None)
    with repo.db.connection() as db:
        payload = db.execute("SELECT payload FROM app_settings WHERE key='default_route'").fetchone()[0]
    assert 'sk-or' not in payload
    assert set(__import__('json').loads(payload)) == set(DefaultRoute.model_fields)


def put(client, revision=None, **body):
    return client.put('/api/onboarding/route', json={'bundle_id': 'cheap', 'budget_limit_usd': '5', 'run_limit_usd': '1',
                                                     'writing_mode': 'author', 'expected_revision': revision, **body})


def test_route_endpoints(client, monkeypatch):
    calls = []
    monkeypatch.setattr(routes_onboarding, 'materialize', lambda repo, bundle_id, http: calls.append(bundle_id) or ('pid', 3))
    assert client.get('/api/onboarding/route').json() is None
    saved = put(client)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {'kind': 'openrouter', 'revision': 1, 'profile_id': 'pid', 'profile_version': 3,
                            'budget_limit_usd': '5', 'run_limit_usd': '1', 'writing_mode': 'author',
                            'bundle_id': 'cheap', 'bundle_data_version': 1}
    assert calls == ['cheap']
    assert put(client).status_code == 409
    assert put(client, 1, bundle_id='best').json()['revision'] == 2
    assert client.get('/api/onboarding/route').json()['bundle_id'] == 'best'
    assert put(client, 2, bundle_id='unknown').status_code == 422


def test_bundles_endpoint_without_key(client, monkeypatch):
    monkeypatch.setattr('storygen.onboarding.bundles.resolve_key', lambda _name: None)
    response = client.get('/api/onboarding/bundles')
    assert response.status_code == 400 and response.json()['detail'].endswith('Спершу збережіть ключ OpenRouter')


@pytest.mark.parametrize('value', ['99999999999999999999', '5_0', '٥', '1e3', ' 5', '-1', 'NaN'])
def test_route_rejects_limits_billing_cannot_store(value):
    """Final review I-2: a route limit is a plain amount the billing policy accepts, or the route is refused."""
    with pytest.raises(ValueError):
        route(budget_limit_usd=value, run_limit_usd='0.5')


def test_bundles_without_connection_say_so(client, monkeypatch):
    # Wizard polish #5: a catalog that cannot be reached is named as a connection problem, not as a bad endpoint or key.
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')

    def offline(*_args, **_kwargs):
        raise ValueError('Не вдалося отримати список моделей. Перевірте endpoint і серверний ключ.')
    monkeypatch.setattr('storygen.providers.discovery.discover_models', offline)
    response = client.get('/api/onboarding/bundles')
    assert response.status_code == 400 and response.json()['detail'].endswith('Немає з’єднання з OpenRouter; спробуйте ще раз'), response.text
