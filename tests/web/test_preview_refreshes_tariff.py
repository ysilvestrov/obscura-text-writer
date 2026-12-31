"""BUDGET-001: the preview routes refresh a stale official tariff before pricing; pricing itself stays offline."""
import re

import pytest

from fastapi.testclient import TestClient

from storygen.application.settings import AppSettings
from storygen.authoring.blueprints import save_role_settings
from storygen.billing.models import Tariff
from storygen.billing.service import set_limit
from storygen.domain import ContentRating
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.web.app import create_app
from storygen.generation.audit_cost import agreed_cost
from tests.billing.test_stale_refresh import DeadCatalog, Factory, OPENROUTER, store, two_days_later
from tests.generation.test_audit_verdict import unchecked_scene
from tests.web.test_impact_runs_removed import saved_impact_run

STALE = 'Ціна моделі застаріла; оновіть ціни в налаштуваннях'


def cloud_memory_app(tmp_path, factory):
    repo, story, (scene,) = unchecked_scene(tmp_path)
    repo.update_story_rating(story.id, ContentRating(sexual=0, violence=0, themes=0), repo.get_story(story.id).revision)
    memory = RoleSettings(provider=ProviderSettings(provider='openrouter', model='cloud-model', base_url=OPENROUTER),
                          memory_mode='snapshot', max_input_chars=4000, max_output_tokens=1000)
    save_role_settings(repo, story.id, 'memory', memory, repo.get_story(story.id).revision)
    set_limit(repo, 'story:' + story.id, '10', 0)
    store(repo)
    app = create_app(AppSettings(data_dir=tmp_path))
    app.state.catalog_client_factory = factory
    return app, story, scene


def preview(client, story, scene, operation):
    return client.get(f'/api/stories/{story.id}/readiness',
                      params={'operation': operation, 'scene_id': scene.id}).json()['operations'][operation]


def test_stale_tariff_is_refreshed_and_the_preview_is_priced(tmp_path, monkeypatch):
    app, story, scene = cloud_memory_app(tmp_path, Factory())
    two_days_later(monkeypatch)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        result = preview(client, story, scene, 'memory')
    # catalog $3/M in, $4/M out, but the provider serves at $5/$6, which is the ceiling:
    # (4000*4+256)*5/M + 1000*6/M = 0.08128 + 0.006 = $0.08728 per call; the memory call and its retry: $0.17456, rounded up.
    assert (result['ready'], result['reason'], agreed_cost(result['cost'])) == (
        True, None, {'per_call_usd': '0.0873', 'total_usd': '0.1746', 'reason': None})


def test_dead_catalog_leaves_the_stale_price_reason(tmp_path, monkeypatch):
    app, story, scene = cloud_memory_app(tmp_path, Factory(DeadCatalog))
    two_days_later(monkeypatch)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        result = preview(client, story, scene, 'memory')
    # the stale price does not refuse the preview; only `cost` names it
    assert (result['ready'], result['reason'], result['cost']) == (
        True, None, {'per_call_usd': None, 'total_usd': None, 'typical_usd': None, 'reason': STALE})


def test_rebuild_memory_fingerprint_does_not_move_when_prices_do_not(tmp_path, monkeypatch):
    factory = Factory(prices=('0.000001', '0.000002'), served=('0.000001', '0.000002'))
    app, story, scene = cloud_memory_app(tmp_path, factory)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        before = preview(client, story, scene, 'rebuild_memory')
        two_days_later(monkeypatch)  # the stored $1/$2 catalog tariff is now stale; the catalog and the provider repeat $1/$2
        after = preview(client, story, scene, 'rebuild_memory')
    # (4000*4+256) * $1/M + 1000 * $2/M = 0.016256 + 0.002 = $0.018256 per call;
    # the memory call of the one scene and its retry: $0.036512, rounded up.
    assert (before['ready'], before['reason'], agreed_cost(before['cost'])) == (
        True, None, {'per_call_usd': '0.0183', 'total_usd': '0.0366', 'calls': 2, 'reason': None})
    assert re.fullmatch('[0-9a-f]{64}', before['plan_fingerprint']) is not None
    assert factory.catalog.calls == 1  # the second preview really refreshed the tariff
    assert (after['ready'], after['plan_fingerprint'], after['cost']) == (True, before['plan_fingerprint'], before['cost'])


def test_run_readiness_refreshes_the_tariff_of_the_runs_story(tmp_path, monkeypatch):
    factory = Factory()
    app, story, scene = cloud_memory_app(tmp_path, factory)
    two_days_later(monkeypatch)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        run = saved_impact_run(app.state.repo, story, scene)
        assert client.get(f'/api/runs/{run.id}/readiness').status_code == 200
    stored = Tariff.model_validate(app.state.repo.billing('tariff_get', provider='openrouter', model='cloud-model',
                                                          base_url=OPENROUTER))
    assert (str(stored.input_per_million), str(stored.output_per_million), factory.catalog.calls) == ('3.000000', '4.000000', 1)


@pytest.mark.parametrize('method,path,body', [
    ('get', '/api/stories/{story}/readiness', None),
    ('post', '/api/stories/{story}/audit/preview', {'scope': 'story'}),
    ('get', '/api/runs/{run}/readiness', None),
    ('post', '/api/stories/{story}/character-extract/preview', {}),
    ('post', '/api/stories/{story}/fact-check/preview', {}),
    ('post', '/api/stories/{story}/place-setting/preview', None),
    ('post', '/api/stories/{story}/memory-entities/preview', None),
    ('post', '/api/stories/{story}/memory-facts/preview', {}),
    ('get', '/api/stories/{story}/literary-review/preview?scene_id={scene}', None),
    ('get', '/api/stories/{story}/publication/suggestions/readiness', None),
    ('get', '/api/stories/{story}/timeline-summaries/readiness?block_key=range:1-10', None),
    ('post', '/api/scenes/{scene}/rewrites/preflight',
     {'source_version_id': 'none', 'comment_set_id': 'none', 'comment_fingerprint': 'none'}),
    ('get', '/api/stories/{story}/evaluate/readiness?mode=story', None),
], ids=['readiness', 'audit', 'run', 'character_extract', 'fact_check', 'place_setting', 'memory_entities',
        'memory_facts', 'literary', 'publication', 'timeline_summary', 'rewrite', 'evaluate'])
def test_every_preview_route_refreshes_the_stale_tariff_first(tmp_path, monkeypatch, method, path, body):
    factory = Factory()
    app, story, scene = cloud_memory_app(tmp_path, factory)
    run = saved_impact_run(app.state.repo, story, scene)
    two_days_later(monkeypatch)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        client.request(method, path.format(story=story.id, run=run.id, scene=scene.id), json=body)
    stored = Tariff.model_validate(app.state.repo.billing('tariff_get', provider='openrouter', model='cloud-model',
                                                          base_url=OPENROUTER))
    assert (factory.catalog.calls, str(stored.input_per_million)) == (1, '3.000000')
