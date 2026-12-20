"""BUDGET-001: preview routes refresh a stale official tariff from the catalog first; best effort, negative cache 600 s."""
from datetime import datetime, timedelta
from decimal import Decimal

from storygen.billing.models import Tariff, utcnow
from storygen.billing.stale_refresh import refresh_stale_tariffs
from storygen.providers.models import ProviderSettings
from storygen.storage.repository import Repository
from tests.generation.test_audit_context import auditor
from tests.generation.test_audit_verdict import unchecked_scene

OPENROUTER = 'https://openrouter.ai/api/v1'


class Row:
    def __init__(self, model, prices):
        self.id, self.prices = model, prices

    def model_dump(self):
        return {'id': self.id, 'pricing': {'prompt': self.prices[0], 'completion': self.prices[1], 'request': '0'}}


class Catalog:
    def __init__(self, fail=False, prices=('0.000003', '0.000004')):
        self.fail, self.calls, self.models, self.prices = fail, 0, self, prices

    def list(self, **query):
        self.calls += 1
        if self.fail:
            raise RuntimeError('catalog down')
        return [Row(model, self.prices) for model in ('cloud-model', 'eval-model')]


class Factory:
    def __init__(self, fail=False, prices=('0.000003', '0.000004')):
        self.catalog, self.settings = Catalog(fail, prices), []

    def __call__(self, settings):
        self.settings.append(settings)
        return self.catalog


class Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


def store(repo, provider='openrouter', model='cloud-model', kind='official'):
    """A tariff of $1/$2 stored now, valid for a day."""
    tariff = Tariff(provider=provider, model=model, base_url=OPENROUTER, input_per_million='1', output_per_million='2',
                    source='old', kind=kind, expires_at=(utcnow() + timedelta(days=1)).isoformat())
    repo.billing('tariff_set', tariff=tariff.model_dump(mode='json'))


def store_and_age(repo, monkeypatch, model='cloud-model', kind='official'):
    """The same tariff, then both clocks jump two days ahead: it is stale by one day. Returns the new 'now'."""
    store(repo, model=model, kind=kind)
    return two_days_later(monkeypatch)


def two_days_later(monkeypatch):
    later = utcnow() + timedelta(days=2)
    monkeypatch.setattr('storygen.billing.models.utcnow', lambda: later)
    monkeypatch.setattr('storygen.billing.pricing.utcnow', lambda: later)
    return later


def stored(repo, model='cloud-model'):
    return Tariff.model_validate(repo.billing('tariff_get', provider='openrouter', model=model, base_url=OPENROUTER))


def setup(tmp_path, provider='openrouter', base_url=None):
    repo, story, _ = unchecked_scene(tmp_path)
    auditor(repo, story, provider=ProviderSettings(provider=provider, model='cloud-model', base_url=base_url))
    return repo, story


def run(repo, story, factory, cache, clock):
    refresh_stale_tariffs(repo, story.id, client_factory=factory, now=clock, cache=cache)



def test_stale_official_tariff_gets_catalog_prices_for_24_hours(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    later = store_and_age(repo, monkeypatch)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    tariff = stored(repo)
    assert (tariff.kind, tariff.input_per_million, tariff.output_per_million) == ('official', Decimal('3'), Decimal('4'))
    assert factory.catalog.calls == 1
    assert datetime.fromisoformat(tariff.expires_at) == later + timedelta(hours=24)


def test_missing_tariff_is_fetched(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (stored(repo).input_per_million, factory.catalog.calls) == (Decimal('3'), 1)


def test_current_tariff_is_left_alone(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store(repo)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (stored(repo).input_per_million, factory.catalog.calls, factory.settings) == (Decimal('1'), 0, [])


def test_stale_manual_tariff_is_not_replaced(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch, kind='manual')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (stored(repo).input_per_million, stored(repo).kind, factory.catalog.calls) == (Decimal('1'), 'manual', 0)


def test_direct_provider_is_never_asked(tmp_path):
    repo, story = setup(tmp_path, provider='anthropic')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (factory.catalog.calls, factory.settings) == (0, [])


def test_failure_is_remembered_for_600_seconds(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch)
    factory, cache, clock = Factory(fail=True), {}, Clock()
    run(repo, story, factory, cache, clock)
    assert (factory.catalog.calls, stored(repo).input_per_million) == (1, Decimal('1'))
    clock.value += 599.0
    run(repo, story, factory, cache, clock)
    assert factory.catalog.calls == 1
    clock.value += 1.0
    run(repo, story, factory, cache, clock)
    assert factory.catalog.calls == 2


def test_missing_key_is_a_miss_not_an_error(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)

    def no_key(settings):
        raise RuntimeError('no key')
    cache = {}
    refresh_stale_tariffs(repo, story.id, client_factory=no_key, now=Clock(), cache=cache)
    assert cache == {('openrouter', 'cloud-model', OPENROUTER): 1600.0}


def test_unknown_story_is_ignored(tmp_path):
    repo = Repository(tmp_path)
    factory = Factory()
    refresh_stale_tariffs(repo, 'no-such-story', client_factory=factory, now=Clock(), cache={})
    assert factory.catalog.calls == 0


def test_catalog_client_gets_a_ten_second_timeout(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert [s.timeout for s in factory.settings] == [10]


def test_two_roles_with_one_model_ask_the_catalog_once(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    from storygen.authoring.blueprints import get_role_settings, save_role_settings
    other = get_role_settings(repo, story.id)['auditor']
    save_role_settings(repo, story.id, 'editor', other, repo.get_story(story.id).revision)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert factory.catalog.calls == 1


def save_evaluator(repo, story, policy):
    from storygen.evaluation.models import EvaluatorConfig
    from storygen.evaluation.story_adapter import EvaluationSettings, save_evaluation_settings
    config = EvaluatorConfig(provider='openrouter', model='eval-model', max_input_chars=1000)
    save_evaluation_settings(repo, story.id, EvaluationSettings(config=config, policy=policy))


def test_evaluator_that_is_off_is_not_refreshed(tmp_path):
    repo, story = setup(tmp_path, provider='local')
    save_evaluator(repo, story, 'off')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (factory.settings, factory.catalog.calls) == ([], 0)


def test_enabled_evaluator_gets_its_tariff_from_the_catalog(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, provider='local')
    save_evaluator(repo, story, 'report')
    later = store_and_age(repo, monkeypatch, model='eval-model')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    tariff = stored(repo, model='eval-model')
    assert factory.catalog.calls == 1
    assert [s.model for s in factory.settings] == ['eval-model']
    assert (tariff.kind, tariff.input_per_million, tariff.output_per_million) == ('official', Decimal('3'), Decimal('4'))
    assert datetime.fromisoformat(tariff.expires_at) == later + timedelta(hours=24)
