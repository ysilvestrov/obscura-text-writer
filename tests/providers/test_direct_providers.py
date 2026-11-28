"""DIRECT-PROVIDERS: Anthropic and OpenAI called directly with the author's own key (R-53)."""
from datetime import timedelta

import pytest

from storygen.billing.models import BudgetError, Tariff, utcnow
from storygen.billing.pricing import refresh
from storygen.providers.accounting import require_accounting
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.requests import generation_request


def role(provider, **fields):
    model = 'claude-sonnet-5-5' if provider == 'anthropic' else 'gpt-5-mini'
    return RoleSettings(provider=ProviderSettings(provider=provider, model=model, **fields), temperature=0.7, max_output_tokens=900)


@pytest.mark.req('DIRECT-PROVIDERS-S01')
@pytest.mark.parametrize('provider,url,key', [('anthropic', 'https://api.anthropic.com', 'ANTHROPIC_API_KEY'),
                                              ('openai', 'https://api.openai.com/v1', 'OPENAI_API_KEY')])
def test_official_endpoint_and_key_name(provider, url, key):
    settings = role(provider).provider
    assert (settings.base_url, settings.key_env, settings.timeout) == (url, key, 180)
    with pytest.raises(ValueError):
        ProviderSettings(provider=provider, model='m', base_url='https://openrouter.ai/api/v1')


@pytest.mark.req('DIRECT-PROVIDERS-S01')
def test_effort_fields_belong_to_their_provider_and_stay_out_of_empty_dumps():
    with pytest.raises(ValueError):
        ProviderSettings(provider='openai', model='m', anthropic_effort='low')
    with pytest.raises(ValueError):
        ProviderSettings(provider='anthropic', model='m', openai_reasoning_effort='low')
    dumped = role('anthropic').provider.model_dump()
    assert 'anthropic_effort' not in dumped and 'openai_reasoning_effort' not in dumped
    assert role('anthropic', anthropic_effort='low').provider.model_dump()['anthropic_effort'] == 'low'
    # A stored role of another provider dumps exactly as before the fields existed.
    assert set(ProviderSettings(provider='openrouter', model='m').model_dump()) & {'anthropic_effort', 'openai_reasoning_effort'} == set()


@pytest.mark.req('DIRECT-PROVIDERS-S02')
def test_anthropic_body_has_no_temperature():
    body = generation_request('draft', role('anthropic'), 'Система', 'Текст', {})
    assert body['max_tokens'] == 900
    assert 'temperature' not in body and 'stream_options' not in body


@pytest.mark.req('DIRECT-PROVIDERS-S06')
def test_openai_body_uses_completion_cap_usage_and_no_temperature():
    body = generation_request('draft', role('openai'), 'Система', 'Текст', {})
    assert body['max_completion_tokens'] == 900
    assert 'max_tokens' not in body and 'temperature' not in body and 'reasoning_effort' not in body
    assert body['stream_options'] == {'include_usage': True}
    effort = generation_request('draft', role('openai', openai_reasoning_effort='low'), 'Система', 'Текст', {})
    assert effort['reasoning_effort'] == 'low'


@pytest.mark.req('DIRECT-PROVIDERS-S04')
@pytest.mark.parametrize('provider', ['anthropic', 'openai'])
def test_paid_provider_needs_budget_and_a_manual_tariff(provider):
    settings = role(provider).provider
    with pytest.raises(BudgetError):
        require_accounting(settings, None)
    with pytest.raises(BudgetError, match='ручний тариф'):
        refresh(None, settings, None)
    tariff = Tariff(provider=provider, model=settings.model, base_url=settings.base_url, input_per_million='2',
        output_per_million='10', source='https://example.test/pricing', kind='manual', expires_at=(utcnow() + timedelta(days=30)).isoformat())
    assert tariff.price(1_000_000, 100_000) == 3 * 10**9
