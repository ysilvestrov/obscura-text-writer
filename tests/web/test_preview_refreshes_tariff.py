"""BUDGET-001: the preview routes refresh a stale official tariff before pricing; pricing itself stays offline."""
from datetime import timedelta

from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff, utcnow
from storygen.domain import ContentRating
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.web.app import create_app
from tests.billing.test_stale_refresh import Factory, OPENROUTER, store, two_days_later
from tests.generation.test_audit_verdict import unchecked_scene
from tests.web.test_impact_runs_removed import saved_impact_run

STALE = 'Ціна моделі застаріла; оновіть ціни в налаштуваннях'


def cloud_memory_app(tmp_path, monkeypatch, factory, stale=True):
    repo, story, (scene,) = unchecked_scene(tmp_path)
    repo.update_story_rating(story.id, ContentRating(sexual=0, violence=0, themes=0), repo.get_story(story.id).revision)
    memory = RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model', base_url=OPENROUTER),
                          memory_mode='snapshot', max_input_chars=1000, max_output_tokens=1000)
    save_role_settings(repo, story.id, 'memory', memory, repo.get_story(story.id).revision)
    store(repo, monkeypatch if stale else None)
    app = create_app(AppSettings(data_dir=tmp_path))
    app.state.catalog_client_factory = factory
    return app, story, scene


def preview(client, story, scene, operation):
    return client.get(f'/api/stories/{story.id}/readiness',
                      params={'operation': operation, 'scene_id': scene.id}).json()['operations'][operation]


def test_stale_tariff_is_refreshed_and_the_preview_is_priced(tmp_path, monkeypatch):
    app, story, scene = cloud_memory_app(tmp_path, monkeypatch, Factory())
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        cost = preview(client, story, scene, 'memory')['cost']
    # catalog $3/M in, $4/M out: (1000*4+256)*3/M + 1000*4/M = $0.016768 per call.
    assert cost == {'per_call_usd': '0.0168', 'total_usd': '0.0168', 'reason': None}


def test_dead_catalog_leaves_the_stale_price_reason(tmp_path, monkeypatch):
    app, story, scene = cloud_memory_app(tmp_path, monkeypatch, Factory(fail=True))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        cost = preview(client, story, scene, 'memory')['cost']
    assert cost == {'per_call_usd': None, 'total_usd': None, 'reason': STALE}


def test_rebuild_memory_fingerprint_does_not_move_when_prices_do_not(tmp_path, monkeypatch):
    app, story, scene = cloud_memory_app(tmp_path, monkeypatch, Factory(prices=('0.000001', '0.000002')), stale=False)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        before = preview(client, story, scene, 'rebuild_memory')
        two_days_later(monkeypatch)  # the stored $1/$2 tariff is now stale; the catalog repeats $1/$2
        after = preview(client, story, scene, 'rebuild_memory')
    assert after['plan_fingerprint'] == before['plan_fingerprint']
    assert after['cost'] == before['cost']


def test_run_readiness_refreshes_the_tariff_of_the_runs_story(tmp_path, monkeypatch):
    factory = Factory()
    app, story, scene = cloud_memory_app(tmp_path, monkeypatch, factory)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        run = saved_impact_run(app.state.repo, story, scene)
        assert client.get(f'/api/runs/{run.id}/readiness').status_code == 200
    stored = Tariff.model_validate(app.state.repo.billing('tariff_get', provider='openrouter', model='cloud-model',
                                                          base_url=OPENROUTER))
    assert (str(stored.input_per_million), str(stored.output_per_million), factory.catalog.calls) == ('3.000000', '4.000000', 1)
