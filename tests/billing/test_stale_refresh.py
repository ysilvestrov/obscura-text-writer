"""BUDGET-001: preview routes refresh a stale official tariff from the catalog first; best effort, negative cache 600 s."""
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from storygen.billing.models import Tariff, utcnow
from storygen.billing.stale_refresh import refresh_stale_tariffs
from storygen.authoring.blueprints import save_role_settings
from storygen.providers.models import ClassificationSettings, ProviderSettings, RoleSettings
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
    """The provider catalog: one listing returns every model of the provider at the same prices; one provider serves each."""
    def __init__(self, prices=('0.000003', '0.000004'), served=('0.000005', '0.000006')):
        self.calls, self.queries, self.models, self.prices, self.served = 0, [], self, prices, served
        self.asked = []

    def list(self, **query):
        self.calls += 1
        self.queries.append(query)
        return [Row(model, self.prices) for model in ('cloud-model', 'eval-model', 'other-model')]

    def get(self, path, **options):
        self.asked.append(path)
        return {'data': {'endpoints': [{'pricing': dict(zip(('prompt', 'completion'), self.served))}]}}


class SilentProviders(Catalog):
    """The listing answers, the serving providers cannot be read."""
    def get(self, path, **options):
        self.asked.append(path)
        raise RuntimeError('providers down')


class DeadCatalog(Catalog):
    """A catalog that cannot be reached: every listing fails."""
    def list(self, **query):
        self.calls += 1
        raise RuntimeError('catalog down')


class Factory:
    def __init__(self, catalog=Catalog, prices=('0.000003', '0.000004'), served=('0.000005', '0.000006')):
        self.catalog, self.settings = catalog(prices, served), []

    def __call__(self, settings):
        self.settings.append(settings)
        return self.catalog


class Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


def store(repo, provider='openrouter', model='cloud-model', kind='official'):
    """A tariff of $1/$2 stored now, valid for a day, written as `pricing.refresh` writes it."""
    ceiling = dict(ceiling_input_per_million='1.000000', ceiling_output_per_million='2.000000', ceiling_request_usd='0') if kind == 'official' else {}
    tariff = Tariff(provider=provider, model=model, base_url=OPENROUTER, input_per_million='1.000000', output_per_million='2.000000',
                    source=OPENROUTER + '/models', kind=kind, expires_at=(utcnow() + timedelta(days=1)).isoformat(), **ceiling)
    repo.billing('tariff_set', tariff=tariff.model_dump(mode='json'))


def store_and_age(repo, monkeypatch, model='cloud-model', kind='official'):
    """The same tariff, then both clocks jump two days ahead: it is stale by one day. Returns the new 'now'."""
    store(repo, model=model, kind=kind)
    return two_days_later(monkeypatch)


def store_current_manual(repo):
    """A manual tariff of $7/$8, valid on both the real and the shifted clock."""
    tariff = Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='7', output_per_million='8',
                    source='https://example.test/prices', kind='manual', expires_at=(utcnow() + timedelta(days=30)).isoformat())
    repo.billing('tariff_set', tariff=tariff.model_dump(mode='json'))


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


def test_manual_tariff_saved_during_the_listing_is_kept(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch)

    class SlowCatalog(Catalog):
        """The author saves a manual tariff in another tab while the listing is on its way."""
        def list(self, **query):
            store_current_manual(repo)
            return super().list(**query)
    factory = Factory(SlowCatalog)
    run(repo, story, factory, {}, Clock())
    assert (stored(repo).kind, stored(repo).input_per_million, factory.catalog.calls) == ('manual', Decimal('7'), 1)


def test_classifier_tariff_is_refreshed(tmp_path):
    repo, story = setup(tmp_path, provider='local')
    cloud = ProviderSettings(provider='openrouter', model='other-model', base_url=OPENROUTER)
    editor = RoleSettings(provider=ProviderSettings(model='editor'), classification=ClassificationSettings(provider=cloud))
    save_role_settings(repo, story.id, 'editor', editor, repo.get_story(story.id).revision)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (stored(repo, 'other-model').input_per_million, factory.catalog.calls) == (Decimal('3'), 1)


def test_direct_provider_is_never_asked(tmp_path):
    repo, story = setup(tmp_path, provider='anthropic')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert (factory.catalog.calls, factory.settings) == (0, [])


def test_failure_is_remembered_for_600_seconds(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch)
    factory, cache, clock = Factory(DeadCatalog), {}, Clock()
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


def two_stale_models(tmp_path, monkeypatch, other='other-model'):
    """The auditor on cloud-model and the editor on `other`, one provider and endpoint; both stored tariffs are stale."""
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    from storygen.authoring.blueprints import get_role_settings, save_role_settings
    editor = get_role_settings(repo, story.id)['auditor'].model_copy(deep=True)
    editor.provider.model = other
    save_role_settings(repo, story.id, 'editor', editor, repo.get_story(story.id).revision)
    store(repo, model=other)
    store_and_age(repo, monkeypatch)
    return repo, story


def test_two_stale_models_of_one_provider_list_the_catalog_once(tmp_path, monkeypatch):
    repo, story = two_stale_models(tmp_path, monkeypatch)
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    first, second = stored(repo), stored(repo, model='other-model')
    assert (factory.catalog.calls, len(factory.settings)) == (1, 1)
    assert (first.input_per_million, first.output_per_million) == (Decimal('3'), Decimal('4'))
    assert (second.input_per_million, second.output_per_million) == (Decimal('3'), Decimal('4'))


def test_failed_listing_remembers_every_model_of_the_provider(tmp_path, monkeypatch):
    repo, story = two_stale_models(tmp_path, monkeypatch)
    factory, cache = Factory(DeadCatalog), {}
    run(repo, story, factory, cache, Clock())
    assert factory.catalog.calls == 1
    assert cache == {('openrouter', 'cloud-model', OPENROUTER): 1600.0, ('openrouter', 'other-model', OPENROUTER): 1600.0}


def test_model_missing_from_the_listing_is_a_miss_for_that_model_only(tmp_path, monkeypatch):
    repo, story = two_stale_models(tmp_path, monkeypatch, other='gone-model')
    factory, cache = Factory(), {}
    run(repo, story, factory, cache, Clock())
    assert (factory.catalog.calls, stored(repo).input_per_million) == (1, Decimal('3'))
    assert stored(repo, model='gone-model').input_per_million == Decimal('1')
    assert cache == {('openrouter', 'gone-model', OPENROUTER): 1600.0}


def test_venice_listing_asks_for_text_models(tmp_path):
    repo, story = setup(tmp_path, provider='venice', base_url='https://api.venice.ai/api/v1')
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert factory.catalog.queries == [{'extra_query': {'type': 'text'}}]


def test_failed_staleness_check_is_not_cached_as_a_catalog_miss(tmp_path, caplog):
    import logging
    import sqlite3
    repo, story = setup(tmp_path, base_url=OPENROUTER)

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError('database is locked')
    repo.billing = locked
    factory, cache = Factory(), {}
    with caplog.at_level(logging.INFO, logger='storygen.billing.stale_refresh'):
        run(repo, story, factory, cache, Clock())
    assert (cache, factory.catalog.calls) == ({}, 0)
    assert caplog.messages == ['Не вдалося перевірити тариф openrouter/cloud-model: OperationalError']


def test_failed_save_is_not_cached_as_a_catalog_miss(tmp_path, monkeypatch, caplog):
    import logging
    import sqlite3
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch)

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr('storygen.billing.service.save_tariff', locked)
    factory, cache = Factory(), {}
    with caplog.at_level(logging.INFO, logger='storygen.billing.stale_refresh'):
        run(repo, story, factory, cache, Clock())
    assert (cache, factory.catalog.calls, stored(repo).input_per_million) == ({}, 1, Decimal('1'))
    assert caplog.messages == ['Не вдалося зберегти тариф openrouter/cloud-model: OperationalError']


def test_failure_log_names_the_error_type(tmp_path, monkeypatch, caplog):
    import logging
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    store_and_age(repo, monkeypatch)
    with caplog.at_level(logging.INFO, logger='storygen.billing.stale_refresh'):
        run(repo, story, Factory(DeadCatalog), {}, Clock())
    assert caplog.messages == ['Не вдалося оновити тариф openrouter/cloud-model: RuntimeError']


def ceiling(tariff):
    return tariff.ceiling_input_per_million, tariff.ceiling_output_per_million, tariff.ceiling_request_usd


@pytest.mark.req('BUDGET-001')
def test_a_current_openrouter_tariff_without_a_ceiling_is_refreshed(tmp_path):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    repo.billing('tariff_set', tariff=Tariff(provider='openrouter', model='cloud-model', base_url=OPENROUTER, input_per_million='1',
        output_per_million='2', source='catalog', kind='official', expires_at=(utcnow() + timedelta(days=1)).isoformat()).model_dump(mode='json'))
    factory = Factory()
    run(repo, story, factory, {}, Clock())
    assert ceiling(stored(repo)) == (Decimal('5'), Decimal('6'), Decimal('0'))
    assert (factory.catalog.calls, factory.catalog.asked) == (1, ['/models/cloud-model/endpoints'])


@pytest.mark.req('BUDGET-001')
def test_unread_providers_are_asked_once_and_leave_the_catalog_price_for_an_hour(tmp_path, monkeypatch):
    repo, story = setup(tmp_path, base_url=OPENROUTER)
    save_evaluator(repo, story, 'report')
    later = store_and_age(repo, monkeypatch)
    factory = Factory(SilentProviders)
    run(repo, story, factory, {}, Clock())
    assert (factory.catalog.calls, factory.catalog.asked) == (1, ['/models/cloud-model/endpoints'])
    for model in ('cloud-model', 'eval-model'):
        assert ceiling(stored(repo, model)) == (Decimal('3'), Decimal('4'), Decimal('0'))
        assert datetime.fromisoformat(stored(repo, model).expires_at) == later + timedelta(hours=1)
