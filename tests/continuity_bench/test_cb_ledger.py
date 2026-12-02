import json
import os
from decimal import Decimal

import pytest

from continuity_bench.ledger import BudgetExceeded, CAP_USD, Ledger, Price, PRICES, prices
from continuity_bench.transport import Transport, TransportError, load_env_key


class FakeClient:
    def __init__(self, text='{}', prompt=0, completion=0, finish='stop', error=None):
        self.text, self.finish, self.error = text, finish, error
        self.usage = {'prompt_tokens': prompt, 'completion_tokens': completion} if prompt or completion else {}
        self.calls = 0
        self.bodies = []
        self.accounting = []

    def complete(self, settings, body, accounting, stage):
        self.calls += 1
        self.bodies.append(body)
        self.accounting.append(accounting)
        return self.text, self.finish, dict(self.usage), self.error


class FakeError:
    def __init__(self, category=None, finish=None, usage=None):
        self.failure = {'category': category} if category else None
        self.finish_reason = finish
        self.usage = usage or {}
        self.message = 'boom'


def test_cache_hit_does_not_charge(tmp_path):
    led = Ledger(tmp_path / 'spend.json'); fake = FakeClient(text='{"findings": []}', prompt=1000, completion=100)
    t = Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake, price=Price(Decimal(2), Decimal(10)))
    t.call('memory', 'S', 'U', None, 'x'); spent = led.spent(); t.call('memory', 'S', 'U', None, 'x')
    assert fake.calls == 1 and led.spent() == spent == Decimal('0.003')


def test_ensure_refuses_over_cap(tmp_path):
    led = Ledger(tmp_path / 'spend.json', cap=Decimal('1')); led.record('a', 'm', 0, 0, Decimal('0.9'))
    with pytest.raises(BudgetExceeded):
        led.ensure(Decimal('0.2'))


def test_ledger_persists_and_defaults(tmp_path):
    assert CAP_USD == Decimal('66')
    path = tmp_path / 'spend.json'
    Ledger(path).record('a', 'm', 10, 2, Decimal('0.25'))
    again = Ledger(path)
    assert again.spent() == Decimal('0.25')
    again.ensure(Decimal('49.75'))
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['entries'][0]['label'] == 'a' and data['entries'][0]['usd'] == '0.25'
    assert [p.name for p in tmp_path.iterdir()] == ['spend.json']


def test_prices_table():
    assert PRICES['claude-sonnet-5-5'] == Price(Decimal('2'), Decimal('10'))
    assert PRICES['claude-haiku-5-5'] == Price(Decimal('0.10'), Decimal('0.50'), 100_000, Decimal('0.50'), Decimal('2.50'))
    assert PRICES['claude-opus-5-5'] == Price(Decimal('4'), Decimal('20'))
    assert prices(['claude-haiku-5-5']) == {'claude-haiku-5-5': PRICES['claude-haiku-5-5']}
    with pytest.raises(KeyError):
        prices(['gpt-x'])


def test_transport_uses_table_price_and_product_accounting(tmp_path):
    led = Ledger(tmp_path / 'spend.json'); fake = FakeClient(text='ok', prompt=100_000, completion=0)
    t = Transport('claude-haiku-5-5', led, tmp_path / 'cache', client=fake, billing_dir=tmp_path / 'billing')
    assert t.call('k0', 'S', 'U', None, 'p') == 'ok'
    assert led.spent() == Decimal('0.01') and t.calls == 1  # 100K prompt tokens: still the short tier
    acc = fake.accounting[0]
    assert acc.scope.startswith('cli:') and acc.repo.billing('summary', scope=acc.scope)['limit_nanos'] == 66 * 10**9
    tariff = acc.repo.billing('tariff_get', provider='anthropic', model='claude-haiku-5-5', base_url='https://api.anthropic.com')
    assert tariff['kind'] == 'manual' and Decimal(tariff['input_per_million']) == Decimal('0.10')


def test_transport_restarts_on_same_billing_repo(tmp_path):
    led = Ledger(tmp_path / 'spend.json')
    for _ in range(2):
        Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=FakeClient(), billing_dir=tmp_path / 'billing')


def test_default_billing_dir_is_under_root(tmp_path):
    import continuity_bench.transport as transport
    Transport('claude-sonnet-5-5', Ledger(tmp_path / 'spend.json'), tmp_path / 'cache', client=FakeClient())
    assert (transport.ROOT / 'billing').exists()


def test_bench_stage_schema_goes_into_response_format(tmp_path):
    fake = FakeClient(text='{}', prompt=1, completion=1)
    t = Transport('claude-sonnet-5-5', Ledger(tmp_path / 's.json'), tmp_path / 'cache', client=fake)
    schema = {'type': 'object', 'properties': {}, 'additionalProperties': False}
    t.call('continuity_check', 'S', 'U', schema, 'c')
    body = fake.bodies[0]
    assert body['response_format'] == {'type': 'json_schema', 'json_schema': {'name': 'continuity_check', 'strict': True, 'schema': schema}}
    assert 'temperature' not in body and body['max_tokens'] == 16000


def test_paid_error_is_recorded_and_not_cached(tmp_path):
    led = Ledger(tmp_path / 'spend.json')
    fake = FakeClient(text='partial', prompt=1000, completion=100, finish='length',
                      error=FakeError(finish='length', usage={'prompt_tokens': 1000, 'completion_tokens': 100}))
    t = Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake, price=Price(Decimal(2), Decimal(10)))
    for _ in range(2):
        with pytest.raises(TransportError) as info:
            t.call('judge', 'S', 'U', None, 'j')
        assert info.value.category == 'length'
    assert fake.calls == 2 and led.spent() == Decimal('0.006')


def test_unpaid_error_is_not_recorded(tmp_path):
    led = Ledger(tmp_path / 'spend.json')
    fake = FakeClient(text='', error=FakeError(category='budget'))
    t = Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake)
    with pytest.raises(TransportError) as info:
        t.call('judge', 'S', 'U', None, 'j')
    assert info.value.category == 'budget' and led.spent() == Decimal('0') and led.entries() == []


def test_salt_changes_cache_key(tmp_path):
    fake = FakeClient(text='a', prompt=1, completion=1)
    t = Transport('claude-sonnet-5-5', Ledger(tmp_path / 's.json'), tmp_path / 'cache', client=fake)
    t.call('k0', 'S', 'U', None, 'x'); t.call('k0', 'S', 'U', None, 'x', salt='r2'); t.call('k0', 'S', 'U', None, 'x', salt='r2')
    assert fake.calls == 2 and t.calls == 2


def test_effort_separates_cache(tmp_path):
    fake = FakeClient(text='a', prompt=1, completion=1)
    led = Ledger(tmp_path / 's.json')
    Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake).call('k0', 'S', 'U', None, 'x')
    Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake, effort='low').call('k0', 'S', 'U', None, 'x')
    assert fake.calls == 2


def test_ensure_blocks_call_before_sending(tmp_path):
    led = Ledger(tmp_path / 's.json', cap=Decimal('0.01'))
    fake = FakeClient(text='a', prompt=1, completion=1)
    t = Transport('claude-sonnet-5-5', led, tmp_path / 'cache', client=fake)
    with pytest.raises(BudgetExceeded):
        t.call('k0', 'S', 'U', None, 'x')
    assert fake.calls == 0


def test_load_env_key(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('# c\nOTHER=1\nANTHROPIC_API_KEY="sk-test-123"\n', encoding='utf-8')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    monkeypatch.delenv('OTHER', raising=False)
    assert load_env_key('ANTHROPIC_API_KEY', env) is True
    assert os.environ['ANTHROPIC_API_KEY'] == 'sk-test-123' and 'OTHER' not in os.environ
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'keep')
    load_env_key('ANTHROPIC_API_KEY', env)
    assert os.environ['ANTHROPIC_API_KEY'] == 'keep'


# ---------------------------------------------------------------- final review I3: the Haiku long-context tier

def _tariff(repo):
    return repo.billing('tariff_get', provider='anthropic', model='claude-haiku-5-5', base_url='https://api.anthropic.com')


def test_haiku_long_prompt_tier_prices_the_whole_request():
    haiku = PRICES['claude-haiku-5-5']
    assert haiku.cost(100_000, 1_000) == Decimal('0.0105')            # up to 100K: $0.10 / $0.50
    assert haiku.cost(100_001, 1_000) == Decimal('0.0525005')         # beyond: $0.50 / $2.50 on input AND output
    assert not PRICES['claude-sonnet-5-5'].is_long(10**6)             # Sonnet and Opus 5.5 are flat
    assert PRICES['claude-sonnet-5-5'].cost(200_000, 0) == Decimal('0.4')


def test_transport_saves_the_long_tariff_before_a_long_call_and_records_the_long_cost(tmp_path):
    led = Ledger(tmp_path / 'spend.json')
    seen = []  # the product tariff at the moment of each call (the product reserve snapshots it into the call)

    class Watch(FakeClient):
        def complete(self, settings, body, accounting, stage):
            seen.append(Decimal(_tariff(accounting.repo)['input_per_million']))
            return super().complete(settings, body, accounting, stage)

    fake = Watch(text='ok', prompt=250_000, completion=1_000)
    t = Transport('claude-haiku-5-5', led, tmp_path / 'cache', client=fake, billing_dir=tmp_path / 'billing')
    t.call('k0', 'S', 'x' * 330_000, None, 'long')        # estimated prompt > 100K tokens (chars / 3)
    assert seen == [Decimal('0.50')]
    assert Decimal(led.entries()[0]['usd']) == PRICES['claude-haiku-5-5'].cost(250_000, 1_000) == Decimal('0.1275')
    fake.usage = {'prompt_tokens': 1_000, 'completion_tokens': 100}
    t.call('k0', 'S', 'short', None, 'short')
    assert seen == [Decimal('0.50'), Decimal('0.10')]   # back to the short tariff for a short call
    assert Decimal(led.entries()[1]['usd']) == Decimal('0.00015')


def test_long_call_without_the_long_tariff_is_refused_before_any_spend(tmp_path, monkeypatch):
    led = Ledger(tmp_path / 'spend.json')
    fake = FakeClient(text='ok', prompt=250_000, completion=1_000)
    t = Transport('claude-haiku-5-5', led, tmp_path / 'cache', client=fake, billing_dir=tmp_path / 'billing')
    monkeypatch.setattr(t, '_save_tariff', lambda rates: None)  # the long tariff cannot be saved
    with pytest.raises(TransportError) as info:
        t.call('k0', 'S', 'x' * 330_000, None, 'long')
    assert info.value.category == 'configuration' and fake.calls == 0 and led.entries() == []


def test_estimate_uses_the_tier_of_the_estimated_prompt(tmp_path):
    t = Transport('claude-haiku-5-5', Ledger(tmp_path / 's.json'), tmp_path / 'cache', client=FakeClient(),
                  billing_dir=tmp_path / 'billing')
    body = t._body('k0', 'S', 'x' * 330_000, None, None)
    prompt = t._prompt_estimate(body)
    assert prompt > 100_000
    assert t._estimate(body) == PRICES['claude-haiku-5-5'].cost(prompt, 16000)
    assert t._estimate(body) == (Decimal(prompt) * Decimal('0.50') + 16000 * Decimal('2.50')) / Decimal(10**6)


def test_role_settings_may_differ_from_the_transport_only_in_response_mode(tmp_path):
    from storygen.providers.models import RoleSettings
    fake = FakeClient(text='{}', prompt=1, completion=1)
    t = Transport('claude-sonnet-5-5', Ledger(tmp_path / 's.json'), tmp_path / 'cache', client=fake)
    prompt_json = RoleSettings(provider=t.settings.provider.model_copy(update={'response_mode': 'prompt_json'}))
    t.call('memory', 'S', 'U', None, 'm', settings=prompt_json)
    assert 'response_format' not in fake.bodies[0]
    other_model = RoleSettings(provider=t.settings.provider.model_copy(update={'model': 'claude-haiku-5-5'}))
    with pytest.raises(ValueError):
        t.call('memory', 'S', 'U', None, 'm2', settings=other_model)
