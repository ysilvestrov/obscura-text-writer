"""DIRECT-PROVIDERS / MODEL-METADATA / MODEL-RETIREMENT: catalog rows of Anthropic and OpenAI."""
from datetime import date

import pytest

from storygen.providers.catalog import model_option
from storygen.providers.retirement import retirement_from

CAPS = {'structured_outputs': {'supported': True},
    'effort': {'supported': True, 'low': {'supported': True}, 'medium': {'supported': True}, 'high': {'supported': True},
               'xhigh': {'supported': False}, 'max': {'supported': True}}}


def anthropic_row(**fields):
    return {'id': 'claude-sonnet-5-5', 'display_name': 'Claude Sonnet 5.5', 'type': 'model', 'lifecycle': 'active',
        'max_input_tokens': 1000000, 'max_tokens': 128000, 'capabilities': CAPS, **fields}


@pytest.mark.req('DIRECT-PROVIDERS')
def test_anthropic_row_gives_limits_schema_effort_and_no_price():
    option = model_option('anthropic', anthropic_row(retires_at='2027-03-01T00:00:00Z'))
    assert (option.name, option.context_tokens, option.max_output_tokens, option.supports_schema) == ('Claude Sonnet 5.5', 1000000, 128000, True)
    assert option.reasoning.efforts == ['max', 'high', 'medium', 'low']
    assert option.tariff is None and option.uncensored is None
    assert option.retirement.date == date(2027, 3, 1) and option.retirement.replacement is None


@pytest.mark.req('DIRECT-PROVIDERS')
def test_anthropic_unknown_fields_stay_unknown():
    option = model_option('anthropic', {'id': 'claude-x', 'type': 'model'})
    assert (option.context_tokens, option.max_output_tokens, option.supports_schema, option.reasoning, option.retirement) == (None, None, None, None, None)
    assert model_option('anthropic', anthropic_row(capabilities={'structured_outputs': {'supported': False}})).supports_schema is False


@pytest.mark.req('DIRECT-PROVIDERS')
def test_openai_row_has_only_id_and_shutdown_date():
    option = model_option('openai', {'id': 'gpt-5-mini', 'object': 'model', 'created': 0, 'owned_by': 'openai', 'shutdown_date': '2027-01-15'})
    assert (option.context_tokens, option.max_output_tokens, option.supports_schema, option.tariff) == (None, None, None, None)
    assert option.retirement.date == date(2027, 1, 15)
    assert retirement_from('openai', {'id': 'gpt-5'}) is None


@pytest.mark.req('DIRECT-PROVIDERS')
def test_manual_tariff_from_store_is_shown():
    class Repo:
        def billing(self, action, **kw):
            assert (kw['provider'], kw['base_url']) == ('anthropic', 'https://api.anthropic.com')
            return {'provider': 'anthropic', 'model': 'claude-sonnet-5-5', 'base_url': 'https://api.anthropic.com', 'input_per_million': '2',
                'output_per_million': '10', 'request_usd': '0', 'source': 'https://example.test/pricing', 'kind': 'manual',
                'fetched_at': '2026-11-28T00:00:00+00:00', 'expires_at': '2026-12-28T00:00:00+00:00'}
    option = model_option('anthropic', anthropic_row(), Repo())
    assert option.tariff.kind == 'manual' and str(option.tariff.output_per_million) == '10'
