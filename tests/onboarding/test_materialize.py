"""ONBOARDING-BUNDLES (spec 2026-12-05 §3): picking a bundle against the live OpenRouter catalog and saving it as a preset."""
import httpx
import pytest

from storygen.billing.models import Tariff
from storygen.billing.pricing import ENDPOINTS
from storygen.onboarding import bundles as bundles_module
from storygen.onboarding.bundles import Bundle, BundleFile, bundle_options, load_bundles, materialize
from storygen.storage.repository import Repository

ALL_MODELS = sorted({c.model for b in load_bundles().bundles for cs in b.roles.values() for c in cs})


def row(model, output=32768, context=131072, **extra):
    return {'id': model, 'name': model, 'context_length': context, 'top_provider': {'max_completion_tokens': output},
            'pricing': {'prompt': '0.0000001', 'completion': '0.0000004'}, **extra}


def catalog(rows):
    # A fresh client per call: discovery closes the client it was given (the OpenAI SDK owns it).
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'data': rows})))


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'sk-or-v1-synthetic')


def option(options, bundle_id):
    return next(o for o in options if o.id == bundle_id)


def one_bundle(monkeypatch, roles):
    data = BundleFile(data_version=7, checked='2026-12-05', bundles=[Bundle(
        id='cheap', name={'uk': 'Тест', 'en': 'Test'}, description={'uk': 'Опис', 'en': 'About'},
        roles={role: [{'model': m, 'max_output_tokens': out, 'context_tokens': 131072} for m, out in cands]
               for role, cands in roles.items()})])
    monkeypatch.setattr(bundles_module, 'load_bundles', lambda: data)


def test_first_available_candidate(tmp_path):
    rows = [row(m) for m in ALL_MODELS if m != 'deepseek/deepseek-v4-flash']
    with catalog(rows) as client:
        cheap = option(bundle_options(Repository(tmp_path), client), 'cheap')
    assert cheap.available is True and cheap.reason is None
    assert cheap.models == {'planner': 'google/gemma-4-26b-a4b-it', 'writer': 'deepseek/deepseek-v4.1-flash',
                            'editor': 'google/gemma-4-31b-it', 'memory': 'google/gemma-4-26b-a4b-it'}
    assert cheap.price_10k_words_usd is not None


def test_retiring_candidate_skipped(tmp_path):
    rows = [row(m, expiration_date='2027-01-15') if m == 'google/gemma-4-31b-it' else row(m) for m in ALL_MODELS]
    with catalog(rows) as client:
        options = bundle_options(Repository(tmp_path), client)
    assert {o.models['editor'] for o in options} == {'qwen/qwen3.8-flash'}


def test_writer_editor_collision(tmp_path, monkeypatch):
    base = {'planner': [('p1', 8192), ('p2', 8192)], 'memory': [('m1', 24000), ('m2', 24000)]}
    one_bundle(monkeypatch, {**base, 'writer': [('w1', 8192), ('shared', 8192)], 'editor': [('shared', 8192), ('e2', 8192)]})
    with catalog([row(m) for m in ('p1', 'm1', 'shared', 'e2')]) as client:
        found = bundle_options(Repository(tmp_path), client)[0]
    assert found.available is True and found.models['writer'] == 'shared' and found.models['editor'] == 'e2'
    with catalog([row(m) for m in ('p1', 'm1', 'shared')]) as client:
        found = bundle_options(Repository(tmp_path), client)[0]
    assert found.available is False
    assert found.reason == 'Немає доступної моделі Стиліста, відмінної від Белетриста'


def test_limits_from_catalog_or_candidate(tmp_path, monkeypatch):
    one_bundle(monkeypatch, {'planner': [('p1', 8192), ('p2', 8192)], 'writer': [('w1', 8192), ('w2', 8192)],
                             'editor': [('e1', 8192), ('e2', 8192)], 'memory': [('m1', 24000), ('m2', 24000)]})
    rows = [row('p1', output=None), row('w1', output=4000, context=65536), row('e1'),
            row('m1', output=16000), row('m2', output=None)]
    repo = Repository(tmp_path)
    assert bundle_options(repo, catalog(rows))[0].models['memory'] == 'm2'
    profile_id, version = materialize(repo, 'cheap', catalog(rows))
    roles = repo.role_profiles('read', profile_id=profile_id, version=version)['document']['roles']
    assert (roles['planner']['settings']['max_output_tokens'], roles['planner']['settings']['context_tokens']) == (8192, 131072)
    assert (roles['writer']['settings']['max_output_tokens'], roles['writer']['settings']['context_tokens']) == (4000, 65536)
    assert roles['memory']['settings']['max_output_tokens'] == 24000


def test_materialize_idempotent(tmp_path):
    repo = Repository(tmp_path)
    rows = [row(m) for m in ALL_MODELS]
    first = materialize(repo, 'balanced', catalog(rows))
    assert materialize(repo, 'balanced', catalog(rows)) == first
    saved = repo.role_profiles('read', profile_id=first[0], version=first[1])['document']
    assert saved['name'] == 'OpenRouter — Збалансований (вбудований, дані 1)'
    settings = saved['roles']['writer']['settings']['provider']
    assert settings['provider'] == 'openrouter' and settings['key_env'] == 'OPENROUTER_API_KEY'
    with catalog([row(m) for m in ALL_MODELS if m != 'deepseek/deepseek-v4.1-flash']) as client:
        changed = materialize(repo, 'balanced', client)
    assert changed == (first[0], first[1] + 1)


def test_materialize_refreshes_tariffs(tmp_path):
    repo = Repository(tmp_path)
    rows = [row(m) for m in ALL_MODELS]
    option_ = option(bundle_options(repo, catalog(rows)), 'best')
    materialize(repo, 'best', catalog(rows))
    for model in set(option_.models.values()):
        raw = repo.billing('tariff_get', provider='openrouter', model=model, base_url=ENDPOINTS['openrouter'])
        assert raw and Tariff.model_validate(raw).current(), model


def test_unavailable_bundle_refused(tmp_path):
    with catalog([row(m) for m in ALL_MODELS if not m.startswith('google/gemma-4-31b') and m != 'qwen/qwen3.8-flash']) as client:
        with pytest.raises(ValueError, match='Немає доступної моделі Стиліста'):
            materialize(Repository(tmp_path), 'cheap', client)


def test_no_key_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(bundles_module, 'resolve_key', lambda _name: None)
    with catalog([]) as client:
        with pytest.raises(ValueError, match='Спершу збережіть ключ OpenRouter'):
            bundle_options(Repository(tmp_path), client)


def test_response_mode_follows_catalog_schema_support(tmp_path, monkeypatch):
    # ONBOARDING-BUNDLES-S03: the picker rule (MODEL-005-S04) for the bundle: a model the catalog confirms for JSON
    # Schema answers in json_schema; unknown or missing support stays prompt_json (live run 05.12.2026: the cheap
    # memory model in prompt_json dropped the empty `change` section and the first build stopped).
    one_bundle(monkeypatch, {'planner': [('p1', 8192), ('p2', 8192)], 'writer': [('w1', 8192), ('w2', 8192)],
                             'editor': [('e1', 8192), ('e2', 8192)], 'memory': [('m1', 24000), ('m2', 24000)]})
    rows = [row('p1', supported_parameters=['response_format']), row('w1'),
            row('e1', supported_parameters=['structured_outputs']), row('m1', supported_parameters=['structured_outputs'])]
    repo = Repository(tmp_path)
    profile_id, version = materialize(repo, 'cheap', catalog(rows))
    roles = repo.role_profiles('read', profile_id=profile_id, version=version)['document']['roles']
    assert {role: roles[role]['settings']['provider']['response_mode'] for role in roles} == {
        'planner': 'prompt_json', 'writer': 'prompt_json', 'editor': 'json_schema', 'memory': 'json_schema'}
