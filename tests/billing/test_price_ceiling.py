"""BUDGET-001: the price ceiling of an OpenRouter tariff and where it comes from."""
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from storygen.billing import pricing
from storygen.billing.models import BudgetError, Tariff, utcnow
from storygen.providers.client import build_openai_client
from storygen.providers.models import ProviderSettings
from storygen.storage.repository import Repository

OPENROUTER = 'https://openrouter.ai/api/v1'
CEILING = dict(ceiling_input_per_million='3', ceiling_output_per_million='8', ceiling_request_usd='0.5')


def tariff(provider='openrouter', kind='official', rates=('1', '2', '0.1'), days=1, **values):
    url = {'openrouter': OPENROUTER, 'venice': 'https://api.venice.ai/api/v1'}[provider]
    return Tariff(provider=provider, model='a/b:tee', base_url=url, input_per_million=rates[0], output_per_million=rates[1],
                  request_usd=rates[2], source='catalog', kind=kind, expires_at=(utcnow() + timedelta(days=days)).isoformat(), **values)


def test_the_usual_price_and_the_bound_use_their_own_rates():
    found = tariff(**CEILING)
    assert (found.price(1_000_000, 1_000_000), found.bound(1_000_000, 1_000_000)) == (3_100_000_000, 11_500_000_000)
    assert found.max_price == {'prompt': 3.0, 'completion': 8.0, 'request': 0.5}


def test_without_a_ceiling_the_bound_is_the_tariff():
    assert tariff().bound(1_000_000, 1_000_000) == 3_100_000_000
    assert tariff(kind='manual', rates=('0', '0', '0')).max_price == {'prompt': 0.0, 'completion': 0.0, 'request': 0.0}
    assert tariff(provider='venice').max_price is None


def test_only_an_official_openrouter_tariff_lacks_a_ceiling():
    found = [tariff(), tariff(**CEILING), tariff(kind='manual'), tariff(provider='venice')]
    assert [item.lacks_ceiling for item in found] == [True, False, False, False]


@pytest.mark.parametrize('values', [{'ceiling_input_per_million': '3'}, {**CEILING, 'ceiling_output_per_million': '1.99'},
                                    {**CEILING, 'ceiling_request_usd': '0.09'}, {**CEILING, 'ceiling_input_per_million': 'NaN'}])
def test_a_partial_low_or_unreadable_ceiling_is_refused(values):
    with pytest.raises(ValueError):
        tariff(**values)


def test_the_saved_format_changes_only_with_a_ceiling():
    assert set(tariff().model_dump(mode='json')) == {'provider', 'model', 'base_url', 'input_per_million', 'output_per_million',
                                                    'request_usd', 'source', 'kind', 'fetched_at', 'expires_at'}
    full = tariff(**CEILING)
    assert Tariff.model_validate(full.model_dump(mode='json')) == full


def provider(prompt, completion, **extra):
    return {'pricing': {'prompt': prompt, 'completion': completion, **extra}}


class Client:
    """The catalog price is $1/$2 per million; `endpoints` is the answer about the serving providers."""
    def __init__(self, endpoints, catalog=True):
        self.endpoints, self.catalog, self.models, self.asked = endpoints, catalog, self, []

    def list(self):
        if not self.catalog:
            raise RuntimeError('catalog down')
        row = {'id': 'a/b:tee', 'pricing': {'prompt': '0.000001', 'completion': '0.000002'}}
        return [SimpleNamespace(id='a/b:tee', model_dump=lambda: row)]

    def get(self, path, cast_to, options):
        self.asked.append((path, options))
        return {'data': {'endpoints': self.endpoints}}


@pytest.mark.req('BUDGET-001')
@pytest.mark.parametrize('endpoints, expected', [
    ([provider('0.0000005', '0.000009')], ('1', '9', '0')),
    ([provider('0.000002', '0.000001'), provider('0.000004', '0.000001'), provider('0.000009', '0.000003')], ('4', '2', '0')),
    ([provider('0.000002', '0.000003', request='0.01'), provider('0.000003', '0.000004', request='0.03')], ('2.5', '3.5', '0.02')),
    ([provider('free', '0.000009'), {'name': 'no prices'}, provider('-1', '1'), provider('0.000006', '0.000007')], ('6', '7', '0')),
    ([], ('1', '2', '0')),
])
def test_the_ceiling_is_the_higher_of_the_catalog_and_the_median(tmp_path, monkeypatch, endpoints, expected):
    at = utcnow()
    monkeypatch.setattr('storygen.billing.pricing.utcnow', lambda: at)
    client = Client(endpoints)
    found = pricing.refresh(Repository(tmp_path), ProviderSettings(provider='openrouter', model='a/b:tee'), client)
    assert (found.input_per_million, found.output_per_million) == (Decimal('1'), Decimal('2'))
    assert found.ceiling == tuple(map(Decimal, expected))
    assert client.asked == [('/models/a/b:tee/endpoints', {'timeout': 10})]
    assert datetime.fromisoformat(found.expires_at) == at + timedelta(hours=24)


@pytest.mark.req('BUDGET-001')
def test_the_providers_are_read_through_the_real_client(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test')
    settings, asked = ProviderSettings(provider='openrouter', model='~a/b:tee'), []
    answers = {'/api/v1/models': {'data': [{'id': '~a/b:tee', 'object': 'model', 'pricing': {'prompt': '0.000001', 'completion': '0.000002'}}]},
               '/api/v1/models/~a/b:tee/endpoints': {'data': {'endpoints': [provider('0.000003', '0.000004')]}}}

    def handler(request):
        asked.append(request.url.path)
        return httpx.Response(200, json=answers[request.url.path])
    with httpx.Client(transport=httpx.MockTransport(handler)) as transport:
        found = pricing.refresh(Repository(tmp_path), settings, build_openai_client(settings, transport))
    assert asked == list(answers)
    assert found.ceiling == (Decimal('3'), Decimal('4'), Decimal('0'))


@pytest.mark.req('BUDGET-001')
def test_an_unreadable_answer_leaves_the_catalog_price_for_an_hour(tmp_path, monkeypatch):
    at = utcnow()
    monkeypatch.setattr('storygen.billing.pricing.utcnow', lambda: at)
    found = pricing.refresh(Repository(tmp_path), ProviderSettings(provider='openrouter', model='a/b:tee'), Client({'not': 'a list'}))
    assert found.ceiling == (Decimal('1'), Decimal('2'), Decimal('0'))
    assert datetime.fromisoformat(found.expires_at) == at + timedelta(hours=1)


@pytest.mark.req('BUDGET-001')
def test_a_current_tariff_without_a_ceiling_still_serves_when_the_catalog_is_down(tmp_path):
    repo, settings = Repository(tmp_path), ProviderSettings(provider='openrouter', model='a/b:tee')
    saved = tariff()
    repo.billing('tariff_set', tariff=saved.model_dump(mode='json'))
    assert pricing.resolve(repo, settings, Client([], catalog=False)) == saved
    assert pricing.resolve(repo, settings, Client([provider('0.000005', '0.000006')])).ceiling == (Decimal('5'), Decimal('6'), Decimal('0'))


def test_an_expired_tariff_without_a_ceiling_blocks_when_the_catalog_is_down(tmp_path, monkeypatch):
    repo, later = Repository(tmp_path), utcnow() + timedelta(days=2)
    repo.billing('tariff_set', tariff=tariff().model_dump(mode='json'))
    monkeypatch.setattr('storygen.billing.models.utcnow', lambda: later)
    with pytest.raises(BudgetError, match='Не вдалося отримати чинний тариф'):
        pricing.resolve(repo, ProviderSettings(provider='openrouter', model='a/b:tee'), Client([], catalog=False))
